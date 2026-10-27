"""The git-crypt file store: one file per ref in an unlocked checkout, one transaction per write.

Ref `a/b/c` is `<checkout>/a/b/c`, mode 0600. Every write (decision 15) is: lock, clean
tree, push what is pending, `pull --rebase`, write one file, commit `secret: <op> <ref>`,
verify the committed blob is ciphertext, push; never force. Two writers conflict only on
the same ref; the loser's call fails with a clean tree.

Plaintext is kept off the remote by three checks together: the sentinel's git-crypt header
before every operation (a keyless clone still reports the git-crypt attribute), the
attribute of the new path before the write, the committed blob's header before the push.
"""

from __future__ import annotations

import fcntl
import json
import os
import socket
import subprocess
import time
from pathlib import Path

from .errors import (
    LockBusy,
    NotPushed,
    RefError,
    SecretExists,
    SecretMissing,
    SettingsError,
    StoreDenied,
    StoreLocked,
    StoreUnreachable,
    TransactionConflict,
)
from .provider import REQUIRED, Provider, Status
from .refs import Ref, parse_ref

SENTINEL = ".fundament-store"
HEADER = b"\0GITCRYPT\0"
LOCK = "fundament-store.lock"
FORMAT = 1
# A rejected push is rebased and retried; the bound keeps a hot ref from spinning.
PUSH_ATTEMPTS = 3
_LOCK_POLL_SEC = 0.2


# A gate runs unattended: ssh must fail rather than ask for a passphrase or a host key.
BATCH_SSH = "ssh -o BatchMode=yes"


class _Git:
    def __init__(self, cwd: Path) -> None:
        self.cwd = cwd
        self._env: dict[str, str] | None = None

    @property
    def env(self) -> dict[str, str]:
        """Decided at the first git call, which the checkout's existence check precedes."""
        if self._env is None:
            env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
            if not {"GIT_SSH_COMMAND", "GIT_SSH"} & set(env):
                probe = subprocess.run(["git", "config", "--get", "core.sshCommand"],
                                       cwd=self.cwd, env=env, capture_output=True, check=False)
                if probe.returncode != 0:
                    env["GIT_SSH_COMMAND"] = BATCH_SSH
            self._env = env
        return self._env

    def run(self, *args: str, check: bool = True, data: bool = False):
        r = subprocess.run(["git", *args], cwd=self.cwd, env=self.env, capture_output=True,
                           text=not data, check=False)
        if check and r.returncode != 0:
            err = r.stderr if not data else r.stderr.decode(errors="replace")
            raise StoreDenied(f"git {args[0]}: {err.strip()}")
        return r

    def ok(self, *args: str) -> bool:
        return self.run(*args, check=False).returncode == 0

    def out(self, *args: str) -> str:
        return self.run(*args).stdout.strip()


class GitCrypt(Provider):
    type = "git-crypt"
    settings_schema = {
        "checkout": (str, REQUIRED),
        "remote": (str, "origin"),
        "lock_wait_sec": (int, 60),
        # Empty: the default key; else the name given to `git-crypt init -k`.
        "key_name": (str, ""),
    }

    # -- checkout and sentinel ----------------------------------------------------------

    @property
    def root(self) -> Path:
        self.require()
        root = Path(self.settings["checkout"])
        if not root.is_absolute():
            raise SettingsError(f"{self.type}.checkout {root}: not an absolute path")
        return root

    def _git(self) -> _Git:
        return _Git(self.root)

    def _branch(self, git: _Git) -> str:
        if not self.root.is_dir():
            raise SettingsError(f"{self.type}.checkout {self.root}: no such directory")
        top = git.run("rev-parse", "--show-toplevel", check=False)
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != self.root.resolve():
            raise SettingsError(f"{self.type}.checkout {self.root}: not the top of a checkout")
        upstream = git.run("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{upstream}",
                           check=False).stdout.strip()
        remote = self.settings["remote"]
        if not upstream.startswith(remote + "/"):
            raise SettingsError(f"{self.type}.checkout {self.root}: the branch tracks "
                                f"{upstream or 'nothing'}, not a branch of {remote}")
        return upstream[len(remote) + 1:]

    def _sentinel(self) -> None:
        """Header first: ciphertext means locked, whatever the attributes claim."""
        path = self.root / SENTINEL
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            raise StoreDenied(f"{path}: no sentinel; not a fundament store") from None
        except OSError as exc:
            raise StoreDenied(f"{path}: unreadable: {exc.strerror}") from None
        if raw[:len(HEADER)] == HEADER:
            raise StoreLocked(f"{self.root}: locked (the sentinel is ciphertext); "
                              "git-crypt unlock the checkout")
        try:
            data = json.loads(raw)
        except ValueError:
            raise StoreDenied(f"{path}: unreadable sentinel") from None
        if not isinstance(data, dict) or data.get("format") != FORMAT:
            raise StoreDenied(f"{path}: sentinel format is not {FORMAT}")
        if data.get("site") != self.site:
            raise StoreDenied(f"{path}: the store belongs to site {data.get('site')!r}, "
                              f"not {self.site}")

    def _ready(self) -> tuple[_Git, str]:
        git = self._git()
        branch = self._branch(git)
        self._sentinel()
        return git, branch

    def status(self, *, remote: bool = False) -> Status:
        if (missing := self.unconfigured()) is not None:
            return missing
        try:
            git, _branch = self._ready()
        except SettingsError as exc:
            return Status("unconfigured", str(exc))
        except StoreLocked as exc:
            return Status("locked", str(exc))
        except StoreDenied as exc:
            return Status("denied", str(exc))
        if remote and not git.ok("ls-remote", "-q", self.settings["remote"]):
            return Status("unreachable", f"git ls-remote {self.settings['remote']} failed")
        return Status("usable", str(self.root))

    # -- reads --------------------------------------------------------------------------

    def get(self, ref: Ref) -> bytes:
        self._ready()
        try:
            data = (self.root / ref).read_bytes()
        except (FileNotFoundError, NotADirectoryError):
            raise SecretMissing(f"{ref}: not in the store") from None
        if data[:len(HEADER)] == HEADER:
            raise StoreLocked(f"{ref}: ciphertext in the checkout; git-crypt unlock it")
        return data

    def exists(self, ref: Ref) -> bool:
        self._ready()
        return (self.root / ref).is_file()

    def list(self, prefix: str = "") -> list[Ref]:
        git, _branch = self._ready()
        refs = []
        for path in git.run("ls-files", "-z").stdout.split("\0"):
            try:
                refs.append(parse_ref(path))
            except RefError:
                continue  # the sentinel, .gitattributes, a README
        return sorted(refs)

    # -- writes -------------------------------------------------------------------------

    def put(self, ref: Ref, data: bytes, *, replace: bool = False) -> bool:
        return self._transaction("replace" if replace else "put", ref, data)

    def delete(self, ref: Ref) -> None:
        self._transaction("delete", ref, None)

    def _covered(self, git: _Git, ref: Ref) -> None:
        want = "git-crypt" + (f"-{self.settings['key_name']}" if self.settings["key_name"] else "")
        line = git.out("check-attr", "filter", "--", ref)
        if line.rsplit(": ", 1)[-1] != want:
            raise StoreDenied(f"{ref}: outside git-crypt coverage ({line}); "
                              "fix .gitattributes")

    def _lock(self, git: _Git, op: str, ref: Ref):
        path = Path(git.out("rev-parse", "--absolute-git-dir")) / LOCK
        handle = open(path, "a+")  # held, and so locked, for the whole transaction
        deadline = time.monotonic() + self.settings["lock_wait_sec"]
        while True:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    handle.seek(0)
                    holder = handle.read().strip() or "unknown"
                    handle.close()
                    raise LockBusy(f"{path}: held by {holder}") from None
                time.sleep(_LOCK_POLL_SEC)
        handle.seek(0)
        handle.truncate()
        handle.write(f"pid {os.getpid()} on {socket.gethostname()}: {op} {ref}\n")
        handle.flush()
        return handle

    def _reachable(self, git: _Git) -> bool:
        return git.ok("ls-remote", "-q", self.settings["remote"])

    def _pull(self, git: _Git, branch: str) -> bool:
        if git.ok("pull", "-q", "--rebase", self.settings["remote"], branch):
            return True
        git.run("rebase", "--abort", check=False)
        return False

    def _push(self, git: _Git, branch: str) -> str:
        """`pushed`, `conflict` (rebase failed), or `unpushed` (remote down or still refusing)."""
        for _ in range(PUSH_ATTEMPTS):
            if git.ok("push", "-q", self.settings["remote"], f"HEAD:{branch}"):
                return "pushed"
            if not self._reachable(git):
                return "unpushed"
            if not git.ok("pull", "-q", "--rebase", self.settings["remote"], branch):
                # Never leave the checkout mid-rebase: the branch keeps its commits.
                git.run("rebase", "--abort", check=False)
                return "conflict"
        return "unpushed"

    def _transaction(self, op: str, ref: Ref, data: bytes | None) -> bool:
        git, branch = self._ready()
        if data is not None:
            self._covered(git, ref)
        handle = self._lock(git, op, ref)
        try:
            if git.out("status", "--porcelain"):
                raise TransactionConflict(f"{self.root}: the checkout is not clean; "
                                          "nothing changed")
            if int(git.out("rev-list", "--count", "@{upstream}..HEAD")):
                outcome = self._push(git, branch)
                if outcome == "conflict":
                    # A pending commit may hold a minted value whose old one is already void
                    # (decision 15): it is kept, and a person resolves the conflict.
                    pending = git.out("log", "--format=%s", "@{upstream}..HEAD").splitlines()
                    refs = ", ".join(s.split(" ", 2)[-1] for s in pending)
                    raise NotPushed(
                        f"{self.root}: the unpushed commit(s) for {refs} conflict with the "
                        "remote; resolve by hand (pull --rebase, keep the minted value, "
                        "push); every write fails until then; nothing changed",
                        committed=False)
                if outcome != "pushed":
                    raise NotPushed(f"{self.root}: earlier commits are not pushed; "
                                    "nothing changed", committed=False)
            if not self._pull(git, branch):
                if not self._reachable(git):
                    raise StoreUnreachable(f"{self.settings['remote']}: pull failed; "
                                           "nothing changed")
                raise TransactionConflict(f"{self.root}: pull --rebase failed; nothing changed")
            self._sentinel()
            path = self.root / ref
            if data is not None:
                _no_collision(self.root, ref)
            if data is None and not path.is_file():
                raise SecretMissing(f"{ref}: not in the store")
            if op == "put" and path.exists():
                raise SecretExists(f"{ref}: exists; create-only")
            start = git.out("rev-parse", "HEAD")
            if data is None:
                git.run("rm", "-q", "--", ref)
            else:
                _atomic_write(path, data)
                git.run("add", "--", ref)
                if git.ok("diff", "--cached", "--quiet", "--", ref):
                    return False  # identical bytes: git-crypt encrypts deterministically
            git.run("commit", "-q", "-m", f"secret: {op} {ref}")
            if data is not None:
                blob = git.run("cat-file", "blob", f"HEAD:{ref}", data=True).stdout
                if blob[:len(HEADER)] != HEADER:
                    git.run("reset", "-q", "--hard", start)
                    raise StoreDenied(f"{ref}: the committed blob is not encrypted (is the "
                                      "git-crypt filter configured?); reset, nothing pushed")
            outcome = self._push(git, branch)
            if outcome == "conflict":
                git.run("reset", "-q", "--hard", start)
                # Catch up so the loser stands at the remote's tip; best effort.
                self._pull(git, branch)
                raise TransactionConflict(f"{ref}: written concurrently elsewhere; "
                                          "this write was dropped, the tree is clean")
            if outcome == "unpushed":
                raise NotPushed(f"{ref}: committed, not pushed; the next write pushes it",
                                committed=True)
            return True
        finally:
            handle.close()


def _no_collision(root: Path, ref: Ref) -> None:
    """`a` and `a/b` cannot both be files: refuse before the write, naming the other."""
    path = root / ref
    if path.is_dir():
        inner = sorted(p.relative_to(root).as_posix() for p in path.rglob("*") if p.is_file())
        raise RefError(f"{ref}: collides with {inner[0] if inner else ref + '/'}; a ref "
                       "cannot be a prefix of another")
    for parent in path.parents:
        if parent == root:
            break
        if parent.is_file():
            raise RefError(f"{ref}: collides with {parent.relative_to(root).as_posix()}; a "
                           "ref cannot be a prefix of another")


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp-{os.getpid()}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    os.chmod(path, 0o600)
