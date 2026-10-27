"""The git-crypt file store: one file per ref in an unlocked checkout, one transaction per write.

Ref `a/b/c` is `<checkout>/a/b/c`, mode 0600. Every write (decision 15) is: lock, clean
tree, push what is pending, `pull --rebase`, write one file, commit `secret: <op> <ref>`,
verify the committed blob is ciphertext, push; never force. Two writers conflict only on
the same ref; the loser's call fails with a clean tree.

Plaintext is kept off the remote by three checks together: the sentinel's git-crypt header
before every operation (a keyless clone still reports the git-crypt attribute), the
attribute of the new path before the write and again after the pull, the committed blob's
header before the push. Plaintext is kept from other local users by the checkout's root
(0700, the caller's); a ref is read and written as a regular file whose real parent lies
inside the checkout, never through a symlink. Reads take the store's lock shared, so they
never see a file a transaction's pull or reset is rewriting in place.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import socket
import stat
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
from .provider import REQUIRED, Provider, Status, outside_sandbox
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
# The user's hooks and signing never run on the store: a hook could print a diff (plaintext
# with diff=git-crypt) into an error message, and a signing prompt hangs an unattended gate.
GIT_CONFIG = ("-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false")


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
                probe = subprocess.run(["git", *GIT_CONFIG, "config", "--get", "core.sshCommand"],
                                       cwd=self.cwd, env=env, capture_output=True, check=False)
                if probe.returncode != 0:
                    env["GIT_SSH_COMMAND"] = BATCH_SSH
            self._env = env
        return self._env

    def run(self, *args: str, check: bool = True, data: bool = False):
        r = subprocess.run(["git", *GIT_CONFIG, *args], cwd=self.cwd, env=self.env,
                           capture_output=True, text=not data, check=False)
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

    def paths(self) -> tuple[Path, ...]:
        return (self.root,) if self.unconfigured() is None else ()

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

    def _private(self) -> None:
        """Git checks files out at the umask's mode (0644): only the root keeps them private."""
        info = os.stat(self.root)
        if stat.S_IMODE(info.st_mode) & 0o077 or info.st_uid != os.getuid():
            raise StoreDenied(
                f"{self.root}: mode {stat.S_IMODE(info.st_mode):04o}, owner uid {info.st_uid}; "
                f"the checkout root must be 0700 and owned by uid {os.getuid()} (files git "
                "checks out are readable by other users otherwise): chmod 700 it")

    def _ready(self) -> tuple[_Git, str]:
        problem = outside_sandbox(self.root)
        if problem:
            raise SettingsError(f"{self.type}.checkout {problem}")
        git = self._git()
        branch = self._branch(git)
        self._sentinel()  # a locked checkout holds ciphertext only: locked, whatever its mode
        self._private()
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
        git, _branch = self._ready()
        with self._shared(git):
            data = _read(self.root, ref)
        if data is None:
            raise SecretMissing(f"{ref}: not in the store")
        if data[:len(HEADER)] == HEADER:
            raise StoreLocked(f"{ref}: ciphertext in the checkout; git-crypt unlock it")
        return data

    def exists(self, ref: Ref) -> bool:
        git, _branch = self._ready()
        with self._shared(git):
            return _regular(self.root, ref)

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

    def _flock(self, git: _Git, mode: int):
        """The store's lock file, flocked in `mode` within the wait, else LockBusy."""
        path = Path(git.out("rev-parse", "--absolute-git-dir")) / LOCK
        handle = open(path, "a+")
        deadline = time.monotonic() + self.settings["lock_wait_sec"]
        while True:
            try:
                fcntl.flock(handle, mode | fcntl.LOCK_NB)
                return handle
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    handle.seek(0)
                    holder = handle.read().strip() or "unknown"
                    handle.close()
                    raise LockBusy(f"{path}: held by {holder}") from None
                time.sleep(_LOCK_POLL_SEC)

    @contextlib.contextmanager
    def _shared(self, git: _Git):
        handle = self._flock(git, fcntl.LOCK_SH)
        try:
            yield
        finally:
            handle.close()

    def _not_ignored(self, git: _Git, ref: Ref) -> None:
        """git add refuses an ignored path, and no rollback removes an ignored file: the
        plaintext would stay in the checkout, served by get and blocking every put."""
        if git.ok("check-ignore", "-q", "--", ref):
            raise StoreDenied(f"{ref}: ignored by the store's .gitignore; refused before "
                              "the write")

    def _lock(self, git: _Git, op: str, ref: Ref):
        handle = self._flock(git, fcntl.LOCK_EX)  # held for the whole transaction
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

    def _pending_encrypted(self, git: _Git) -> None:
        """Every ref a pending commit adds or changes is ciphertext, or nothing is pushed.

        A process killed between its commit and its header check leaves an unverified
        commit; it is checked here, before the push it would otherwise get. Plaintext
        commits at the tip are dropped and pruned; one under a sound later commit is left
        for a person, since dropping it would drop the later value too.
        """
        commits = git.out("rev-list", "--reverse", "@{upstream}..HEAD").split()
        bad: dict[str, list[str]] = {}
        for commit in commits:
            raw = git.run("diff-tree", "-r", "-z", "--no-commit-id", "--raw",
                          "--diff-filter=AM", commit).stdout.split("\0")
            # The output ends in NUL: an odd tail of one empty string.
            for meta, path in zip(raw[0::2], raw[1::2], strict=False):
                if meta.split(" ")[1] not in ("100644", "100755"):
                    continue  # a symlink is never filtered; reads refuse it
                try:
                    ref = parse_ref(path)
                except RefError:
                    continue  # .gitattributes, a README: not secrets
                if not _encrypted(git, commit, ref):
                    bad.setdefault(commit, []).append(ref)
        if not bad:
            return
        refs = ", ".join(r for c in commits for r in bad.get(c, []))
        first = next(i for i, c in enumerate(commits) if c in bad)
        if all(c in bad for c in commits[first:]):
            git.run("reset", "-q", "--hard", f"{commits[first]}^")
            _expunge(git)
            raise StoreDenied(f"{refs}: committed in plaintext and never pushed (is the "
                              "git-crypt filter configured?); those commits are dropped and "
                              "pruned, nothing pushed; create the value(s) again")
        local = git.out("symbolic-ref", "-q", "HEAD")
        dropped = [c for c in reversed(commits) if c in bad]
        steps = "; ".join(f"git rebase --onto {c}^ {c}" for c in dropped)
        blobs = " ".join(git.out("rev-parse", f"{c}:{r}") for c in dropped for r in bad[c])
        raise StoreDenied(f"{refs}: committed in plaintext in {', '.join(dropped)} under later "
                          "unpushed commits; nothing pushed, nothing changed. Drop each, "
                          f"newest first, in {self.root}: {steps}; then git reflog expire "
                          f"--expire=now HEAD {local}; git gc --prune=now; then git cat-file "
                          f"-e <blob> fails for each of {blobs}")

    def _transaction(self, op: str, ref: Ref, data: bytes | None) -> bool:
        git, branch = self._ready()
        if data is not None:
            self._covered(git, ref)
            self._not_ignored(git, ref)
        handle = self._lock(git, op, ref)
        try:
            if git.out("status", "--porcelain"):
                raise TransactionConflict(f"{self.root}: the checkout is not clean; "
                                          "nothing changed")
            if int(git.out("rev-list", "--count", "@{upstream}..HEAD")):
                self._pending_encrypted(git)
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
            if data is not None:
                self._covered(git, ref)  # the pull may have changed .gitattributes
                self._not_ignored(git, ref)  # or .gitignore
                _no_collision(self.root, ref)
            present = _regular(self.root, ref)
            if data is None and not present:
                raise SecretMissing(f"{ref}: not in the store")
            if op == "put" and present:
                raise SecretExists(f"{ref}: exists; create-only")
            start = git.out("rev-parse", "HEAD")
            committed = False
            try:
                if data is None:
                    git.run("rm", "-q", "--", ref)
                else:
                    _atomic_write(self.root, ref, data)
                    git.run("add", "--", ref)
                    if git.ok("diff", "--cached", "--quiet", "--", ref):
                        return False  # identical bytes: git-crypt encrypts deterministically
                git.run("commit", "-q", "-m", f"secret: {op} {ref}")
                committed = True
                # A commit leaves this call only verified: a failure or an interrupt before
                # the header check rolls it back, so no unchecked commit is ever pending.
                if data is not None and not _encrypted(git, "HEAD", ref):
                    raise StoreDenied(f"{ref}: the committed blob is not encrypted (is the "
                                      "git-crypt filter configured?); reset and pruned, "
                                      "nothing pushed")
            except BaseException:
                _rollback(git, start, ref)
                if committed:
                    _expunge(git)
                raise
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


def _encrypted(git: _Git, commit: str, ref: Ref) -> bool:
    blob = git.run("cat-file", "blob", f"{commit}:{ref}", data=True).stdout
    return blob[:len(HEADER)] == HEADER


def _rollback(git: _Git, start: str, ref: Ref) -> None:
    """Back to the transaction's start: index, tree and the new file, so the next write finds
    a clean checkout. Runs on any failure or interrupt from the write to the verified
    commit."""
    git.run("reset", "-q", "--hard", start, check=False)
    git.run("clean", "-fq", "--", ref, check=False)
    _tmp_path(Path(git.cwd) / ref).unlink(missing_ok=True)


def _expunge(git: _Git) -> None:
    """A plaintext blob was committed and reset: drop every reference to it and the object
    itself, so it survives in no reflog and no loose object of this clone.

    Only the reflogs that held the commit are expired, HEAD's and the branch's: every other
    ref and reflog (an operator's stashes) keeps its objects reachable, so gc spares them.
    gc, not prune: an object an automatic gc already packed survives prune.
    """
    git.run("update-ref", "-d", "ORIG_HEAD", check=False)
    local = git.run("symbolic-ref", "-q", "HEAD", check=False).stdout.strip()
    git.run("reflog", "expire", "--expire=now", "--expire-unreachable=now", "HEAD",
            *([local] if local else []), check=False)
    git.run("gc", "-q", "--prune=now", check=False)


def _inside(root: Path, ref: Ref) -> Path:
    """The ref's path, refused when a directory on the way is a symlink or its parent is not
    the real directory it names: either would read or write outside the checkout."""
    path = root / ref
    for parent in reversed(path.relative_to(root).parents[:-1]):
        if (root / parent).is_symlink():
            raise StoreDenied(f"{ref}: {parent.as_posix()} is a symlink in the checkout; "
                              "refused")
    expected = Path(os.path.realpath(root)).joinpath(*ref.split("/")[:-1])
    if Path(os.path.realpath(path.parent)) != expected:
        raise StoreDenied(f"{ref}: its directory resolves outside {root}; refused")
    return path


def _regular(root: Path, ref: Ref) -> bool:
    """True for a regular file at the ref; a symlink there is refused, not followed."""
    path = root / ref
    try:
        info = os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    _inside(root, ref)
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise StoreDenied(f"{ref}: not a regular file in the checkout; refused")
    return True


def _read(root: Path, ref: Ref) -> bytes | None:
    """The ref's bytes, None when absent; opened without following a symlink."""
    path = _inside(root, ref)
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except (FileNotFoundError, NotADirectoryError):
        return None
    except OSError as exc:
        raise StoreDenied(f"{ref}: not a regular file in the checkout ({exc.strerror}); "
                          "refused") from None
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise StoreDenied(f"{ref}: not a regular file in the checkout; refused")
        return handle.read()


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


def _atomic_write(root: Path, ref: Ref, data: bytes) -> None:
    """A private temporary file beside the ref, renamed over it; never through a symlink."""
    path = _inside(root, ref)
    path.parent.mkdir(parents=True, exist_ok=True)
    _inside(root, ref)
    tmp = _tmp_path(path)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            os.fchmod(handle.fileno(), 0o600)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _tmp_path(path: Path) -> Path:
    return path.with_name(f".{path.name}.tmp-{os.getpid()}")
