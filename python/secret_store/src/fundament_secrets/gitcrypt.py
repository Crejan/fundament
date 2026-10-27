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
import shlex
import socket
import stat
import subprocess
import time
from collections.abc import Mapping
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
# In the git dir while the store's own pull --rebase runs: a rebase found with it is a dead
# run's, which a write may abort; one without it is the operator's.
REBASING = "fundament-store.rebasing"
# In the git dir: plaintext blobs a failed expunge left; every write re-checks them first.
SURVIVORS = "fundament-store.survivors"
FORMAT = 1
# A rejected push is rebased and retried; the bound keeps a hot ref from spinning.
PUSH_ATTEMPTS = 3
_LOCK_POLL_SEC = 0.2


# A gate runs unattended: ssh must fail rather than ask for a passphrase or a host key.
BATCH_SSH = "ssh -o BatchMode=yes"
# Store git is hermetic (decision 40): no system or global config, no inherited GIT_*, so no
# configured program (fsmonitor, a filter or credential helper, hooks, a signing program)
# runs inside the operator's transaction; the repo config is under the path rule. Auto-gc
# is off so no detached gc races the expunge; the identity is fixed, the lock names the pid.
GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_TERMINAL_PROMPT": "0"}


def git_config() -> tuple[str, ...]:
    # The global ignore and attributes files are no config: their XDG defaults are read
    # unless named away (a global `host/` ignore refused every host ref as ignored).
    pairs = ("core.hooksPath=/dev/null", "commit.gpgsign=false", "core.fsmonitor=false",
             "gc.auto=0", "core.excludesFile=/dev/null", "core.attributesFile=/dev/null",
             "user.name=fundament-secrets",
             f"user.email=secrets@{socket.gethostname()}")
    return tuple(arg for pair in pairs for arg in ("-c", pair))


def git_env(environ: Mapping[str, str]) -> dict[str, str]:
    """The caller's environment without any GIT_* but the ssh command, which is always set:
    git ranks GIT_SSH_COMMAND above core.sshCommand, so the repo's never applies."""
    env = {k: v for k, v in environ.items() if not k.startswith("GIT_")}
    # Kept: it names the option syntax of the caller's ssh wrapper and runs nothing.
    if environ.get("GIT_SSH_VARIANT"):
        env["GIT_SSH_VARIANT"] = environ["GIT_SSH_VARIANT"]
    if environ.get("GIT_SSH_COMMAND"):
        env["GIT_SSH_COMMAND"] = environ["GIT_SSH_COMMAND"]
    elif environ.get("GIT_SSH"):
        env["GIT_SSH_COMMAND"] = shlex.quote(environ["GIT_SSH"])
    else:
        env["GIT_SSH_COMMAND"] = BATCH_SSH
    return {**env, **GIT_ENV}


class _Git:
    def __init__(self, cwd: Path) -> None:
        self.cwd = cwd
        self.env = git_env(os.environ)
        self.config = git_config()

    def run(self, *args: str, check: bool = True, data: bool = False):
        r = subprocess.run(["git", *self.config, *args], cwd=self.cwd, env=self.env,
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
        """The checkout, and its git dir and common dir (the unlocked key, the repo config)
        once the checkout itself passes the rule: git runs in no checkout outside it."""
        if self.unconfigured() is not None:
            return ()
        if outside_sandbox(self.root) or not self.root.is_dir():
            return (self.root,)
        return tuple(dict.fromkeys((self.root, *self._git_dirs(self._git()))))

    def _git(self) -> _Git:
        return _Git(self.root)

    def _branch(self, git: _Git) -> str:
        top = git.run("rev-parse", "--show-toplevel", check=False)
        if top.returncode != 0 or Path(top.stdout.strip()) != self.root:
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

    def _git_dirs(self, git: _Git) -> tuple[Path, ...]:
        """The git dir and the common dir; empty when git finds no repository."""
        r = git.run("rev-parse", "--path-format=absolute", "--absolute-git-dir",
                    "--git-common-dir", check=False)
        lines = r.stdout.splitlines()
        return tuple(Path(line) for line in lines) if r.returncode == 0 and len(lines) == 2 \
            else ()

    def _located(self) -> _Git:
        """The checkout and its git dirs under the path rule (decision 40), one repository."""
        problem = outside_sandbox(self.root)
        if problem:
            raise SettingsError(f"{self.type}.checkout {problem}")
        git = self._git()
        if not self.root.is_dir():
            raise SettingsError(f"{self.type}.checkout {self.root}: no such directory")
        dirs = self._git_dirs(git)
        if not dirs:
            raise SettingsError(f"{self.type}.checkout {self.root}: not a git checkout")
        gitdir, common = dirs
        for name, path in (("git dir", gitdir), ("common dir", common)):
            problem = outside_sandbox(path)
            if problem:
                raise SettingsError(f"{self.type}.checkout {self.root}: its {name} (which "
                                    f"holds the unlocked key and the repo config) {problem}")
        if gitdir != common:
            raise SettingsError(
                f"{self.type}.checkout {self.root}: a worktree (git dir {gitdir}, common dir "
                f"{common}); refused: worktrees take separate locks while sharing the objects "
                "an expunge rewrites; use a clone")
        return git

    def _interrupted(self, git: _Git) -> str | None:
        """`ours` (a rebase the store started and never finished: a run killed inside its
        rebase), `rebase` or `merge` (the operator's), `detached`, or None. A rebase is ours
        only when the marker names the commit and branch the rebase started from."""
        gitdir = Path(git.out("rev-parse", "--absolute-git-dir"))
        for name in ("rebase-merge", "rebase-apply"):
            if os.path.lexists(gitdir / name):
                started = (_read_text(gitdir / name / "orig-head"),
                           _read_text(gitdir / name / "head-name"))
                return "ours" if _marker(gitdir) == started else "rebase"
        if os.path.lexists(gitdir / "MERGE_HEAD"):
            return "merge"
        return None if git.ok("symbolic-ref", "-q", "HEAD") else "detached"

    def _settled(self, git: _Git, *, write: bool) -> None:
        """A write aborts the store's own dead rebase under the exclusive lock and goes on;
        anything else, and every read, is denied naming the repair. The store never merges,
        and a rebase without its marker is the operator's: aborting either would discard a
        person's conflict resolution. A live transaction rebases only under the exclusive
        lock, so a state still seen under the lock is no live run's."""
        if self._interrupted(git) is None:
            self._stale_marker(git, write=write)
            return
        handle = self._flock(git, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        try:
            state = self._interrupted(git)
            if write and state == "ours":
                git.run("rebase", "--abort")
                _unmark(git)
                state = self._interrupted(git)
        finally:
            handle.close()
        if state is None:
            return
        raise StoreDenied(f"{self.root}: " + {
            "ours": "a rebase of the store's is in progress (an interrupted run); run git "
                    "rebase --abort in it, or let the next write abort it",
            "rebase": "a rebase is in progress (not the store's); finish it (git rebase "
                      "--continue) or run git rebase --abort in it",
            "merge": "a merge is in progress (the store never merges); finish it (git "
                     "commit) or run git merge --abort in it",
            "detached": "HEAD is detached; run git switch <the store's branch> in it",
        }[state])

    def _stale_marker(self, git: _Git, *, write: bool) -> None:
        """A marker with no rebase in progress is a run's that died before its rebase began:
        dropped under the lock (no live rebase of the store's runs then), so a later rebase
        of the operator's is never taken for the store's."""
        gitdir = Path(git.out("rev-parse", "--absolute-git-dir"))
        if not os.path.lexists(gitdir / REBASING):
            return
        handle = self._flock(git, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        try:
            if self._interrupted(git) is None:
                _unmark(git)
        finally:
            handle.close()

    def _ready(self, *, write: bool = False) -> tuple[_Git, str]:
        git = self._located()
        self._settled(git, write=write)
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
        except (StoreDenied, LockBusy) as exc:
            return Status("denied", str(exc))
        try:
            _survivors_gone(git, clear=False)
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

    def _rebase(self, git: _Git, branch: str) -> bool:
        """`pull --rebase` as fetch, then a rebase onto the upstream under the store's marker;
        a failure is aborted, never left. The marker is written after the fetch, so a run
        killed in the network leaves none; it stays only when this process dies inside the
        rebase, and the next write knows that rebase is its own and aborts it."""
        if not git.ok("fetch", "-q", self.settings["remote"], branch):
            return False
        _mark(git)
        if git.ok("rebase", "-q"):
            _unmark(git)
            return True
        git.run("rebase", "--abort", check=False)
        _unmark(git)
        return False

    def _pull(self, git: _Git, branch: str) -> bool:
        return self._rebase(git, branch)

    def _push(self, git: _Git, branch: str) -> str:
        """`pushed`, `conflict` (rebase failed), or `unpushed` (remote down or still refusing)."""
        for _ in range(PUSH_ATTEMPTS):
            if git.ok("push", "-q", self.settings["remote"], f"HEAD:{branch}"):
                return "pushed"
            if not self._reachable(git):
                return "unpushed"
            if not self._rebase(git, branch):
                return "conflict"  # aborted: the branch keeps its commits
            self._pending_encrypted(git)  # the rebase rewrote every pending commit
        return "unpushed"

    def _pending_encrypted(self, git: _Git) -> None:
        """Every blob a pending commit brings at a ref path is ciphertext, or nothing is pushed.

        The objects of `rev-list --objects @{upstream}..HEAD` are what a push sends: merge
        commits and type changes included, and a blob a later commit removes still travels.
        A process killed between its commit and its header check leaves an unverified commit;
        it is caught here. On a linear history whose tip commits all carry plaintext they are
        dropped and pruned; otherwise a person rewrites the history, since dropping a commit
        would drop a later value too.
        """
        commits = git.out("rev-list", "--reverse", "--topo-order", "@{upstream}..HEAD").split()
        if not commits:
            return
        sent = {line.split(" ", 1)[0] for line in
                git.out("rev-list", "--objects", "@{upstream}..HEAD").splitlines()}
        trees: dict[str, set[tuple[str, str, str]]] = {}

        def entries(commit: str) -> set[tuple[str, str, str]]:
            if commit not in trees:
                raw = git.run("ls-tree", "-r", "-z", "--full-tree", commit).stdout
                found = set()
                for item in filter(None, raw.split("\0")):
                    meta, path = item.split("\t", 1)
                    mode, _type, sha = meta.split(" ")
                    found.add((path, mode, sha))
                trees[commit] = found
            return trees[commit]

        verdict: dict[str, bool] = {}
        bad: dict[str, list[tuple[str, str]]] = {}
        merges = []
        for commit in commits:
            parents = git.out("rev-list", "--parents", "-n", "1", commit).split()[1:]
            if len(parents) > 1:
                merges.append(commit)
            inherited = set().union(*(entries(p) for p in parents))
            for path, mode, sha in sorted(entries(commit) - inherited):
                if sha not in sent or mode not in ("100644", "100755"):
                    continue  # pushed already; a symlink is never filtered and reads refuse it
                try:
                    ref = parse_ref(path)
                except RefError:
                    continue  # .gitattributes, a README: not secrets
                if sha not in verdict:
                    verdict[sha] = _encrypted(git, sha)
                if not verdict[sha]:
                    bad.setdefault(commit, []).append((ref, sha))
        if not bad:
            return
        refs = ", ".join(dict.fromkeys(r for c in commits for r, _ in bad.get(c, [])))
        blobs = list(dict.fromkeys(b for c in commits for _, b in bad.get(c, [])))
        first = next(i for i, c in enumerate(commits) if c in bad)
        if not merges and all(c in bad for c in commits[first:]):
            git.run("reset", "-q", "--hard", f"{commits[first]}^")
            _expunge(git, blobs)
            raise StoreDenied(f"{refs}: committed in plaintext and never pushed (is the "
                              "git-crypt filter configured?); those commits are dropped and "
                              "pruned, nothing pushed; create the value(s) again")
        local = git.out("symbolic-ref", "-q", "HEAD")
        dropped = [c for c in reversed(commits) if c in bad]
        tail = (f"then git reflog expire --expire=now HEAD {local}; git gc --prune=now; then "
                f"git cat-file -e <blob> fails for each of {' '.join(blobs)}")
        if merges:
            raise StoreDenied(
                f"{refs}: committed in plaintext in {', '.join(dropped)}, among pending "
                f"commits that include the merge(s) {', '.join(merges)}; nothing pushed, "
                f"nothing changed. Rewrite the unpushed history in {self.root} by hand so no "
                f"commit holds those blobs (keep every later value); {tail}")
        steps = "; ".join(f"git rebase --onto {c}^ {c}" for c in dropped)
        raise StoreDenied(f"{refs}: committed in plaintext in {', '.join(dropped)} under later "
                          "unpushed commits; nothing pushed, nothing changed. Drop each, "
                          f"newest first, in {self.root}: {steps}; {tail}")

    def _transaction(self, op: str, ref: Ref, data: bytes | None) -> bool:
        git, branch = self._ready(write=True)
        if data is not None:
            self._covered(git, ref)
            self._not_ignored(git, ref)
        handle = self._lock(git, op, ref)
        try:
            _survivors_gone(git)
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
            staged: list[str] = []
            try:
                if data is None:
                    git.run("rm", "-q", "--", ref)
                else:
                    _atomic_write(self.root, ref, data)
                    git.run("add", "--", ref)
                    staged.append(git.out("rev-parse", f":{ref}"))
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
                    _expunge(git, staged)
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


def _mark(git: _Git) -> None:
    """The commit and branch the store's rebase starts from, which git records as the
    rebase's orig-head and head-name."""
    path = Path(git.out("rev-parse", "--absolute-git-dir")) / REBASING
    path.write_text(f"{git.out('rev-parse', 'HEAD')}\n{git.out('symbolic-ref', 'HEAD')}\n")


def _marker(gitdir: Path) -> tuple[str, str] | None:
    lines = (_read_text(gitdir / REBASING) or "").splitlines()
    return (lines[0], lines[1]) if len(lines) == 2 else None


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def _unmark(git: _Git) -> None:
    (Path(git.out("rev-parse", "--absolute-git-dir")) / REBASING).unlink(missing_ok=True)


def _encrypted(git: _Git, commit: str, ref: Ref | None = None) -> bool:
    """The blob at `commit:ref`, or the blob `commit` itself, starts with the header."""
    blob = git.run("cat-file", "blob", commit if ref is None else f"{commit}:{ref}",
                   data=True).stdout
    return blob[:len(HEADER)] == HEADER


def _rollback(git: _Git, start: str, ref: Ref) -> None:
    """Back to the transaction's start: index, tree and the new file, so the next write finds
    a clean checkout. Runs on any failure or interrupt from the write to the verified
    commit."""
    git.run("reset", "-q", "--hard", start, check=False)
    git.run("clean", "-fq", "--", ref, check=False)
    _tmp_path(Path(git.cwd) / ref).unlink(missing_ok=True)


def _expunge(git: _Git, blobs: list[str]) -> None:
    """A plaintext blob was committed and reset: drop every reference to it and the object
    itself, so it survives in no reflog and no loose object of this clone; then verify.

    Only the reflogs that held the commit are expired, HEAD's and the branch's: every other
    ref and reflog (an operator's stashes) keeps its objects reachable, so gc spares them.
    gc, not prune: an object an automatic gc already packed survives prune. A blob still
    present afterwards raises, naming the manual steps; one that is ciphertext is another
    ref's identical value (git-crypt encrypts deterministically) and stays.
    """
    git.run("update-ref", "-d", "ORIG_HEAD", check=False)
    local = git.run("symbolic-ref", "-q", "HEAD", check=False).stdout.strip()
    git.run("reflog", "expire", "--expire=now", "--expire-unreachable=now", "HEAD",
            *([local] if local else []), check=False)
    gc = git.run("gc", "-q", "--prune=now", check=False)
    survivors = _plaintext_present(git, blobs)
    if survivors:
        record = _survivor_file(git)
        try:
            known = record.read_text().split() if os.path.lexists(record) else []
            record.write_text("".join(f"{b}\n" for b in dict.fromkeys(known + survivors)))
        except OSError as exc:
            survivors.append(f"(not recorded: {record}: {exc.strerror})")
        raise StoreDenied(_survived(git, survivors, local,
                                    (gc.stderr or "").strip() or f"exit {gc.returncode}"))


def _plaintext_present(git: _Git, blobs: list[str]) -> list[str]:
    return [b for b in blobs if git.ok("cat-file", "-e", b) and not _encrypted(git, b)]


def _survivor_file(git: _Git) -> Path:
    return Path(git.out("rev-parse", "--absolute-git-dir")) / SURVIVORS


def _survived(git: _Git, survivors: list[str], local: str, gc: str) -> str:
    gitdir = git.out("rev-parse", "--absolute-git-dir")
    return (f"plaintext object(s) {' '.join(survivors)} survived the expunge in {git.cwd} "
            f"(gc: {gc}); nothing was pushed, and every write refuses until they are gone. "
            f"By hand: wait until no gc runs ({gitdir}/gc.pid); git reflog expire "
            f"--expire=now --expire-unreachable=now HEAD {local}; git gc --prune=now; git "
            "rev-list --all --reflog --objects | grep <blob> names what still reaches one; "
            "until git cat-file -e <blob> fails for each")


def _survivors_gone(git: _Git, *, clear: bool = True) -> None:
    """The blobs a failed expunge left are checked first by every write and by status:
    unreachable, they are still plaintext on this controller's disk, and nothing else would
    look again. A write drops the record once they are gone."""
    record = _survivor_file(git)
    if not os.path.lexists(record):
        return
    try:
        recorded = record.read_text().split()
    except OSError as exc:
        raise StoreDenied(f"{record}: the store's record of surviving plaintext objects is "
                          f"unreadable ({exc.strerror}); remove it once git cat-file -e fails "
                          "for each blob an expunge named") from None
    survivors = _plaintext_present(git, recorded)
    if survivors:
        local = git.run("symbolic-ref", "-q", "HEAD", check=False).stdout.strip()
        raise StoreDenied(_survived(git, survivors, local, f"an earlier expunge, {record}"))
    if clear:
        record.unlink()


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
