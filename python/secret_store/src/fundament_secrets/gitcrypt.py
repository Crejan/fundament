"""The git-crypt file store: one file per ref in an unlocked checkout, one transaction per write.

Ref `a/b/c` is `<checkout>/a/b/c`, mode 0600. Every write (decision 15) is: lock, clean
tree, push what is pending, `pull --rebase`, write one file, commit `secret: <op> <ref>`,
verify the committed blob is ciphertext, push; never force. Two writers conflict only on
the same ref; the loser's call fails with a clean tree. A run's `refresh` takes the same
lock and pull before it reads, as a fast-forward only.

Plaintext is kept off the remote by three checks together: the sentinel's git-crypt header
before every operation (a keyless clone still reports the git-crypt attribute), the
attribute of the new path before the write and again after the pull, the committed blob's
header before the push. Plaintext is kept from other local users by the checkout's root
(0700, the caller's); a ref is read and written as a regular file whose real parent lies
inside the checkout, never through a symlink. Reads take the store's lock shared, so they
never see a file a transaction's pull or reset is rewriting in place.

Whoever may push to the remote can commit a blob without the key, and git-crypt passes one
that is not encrypted through to the checkout. So a value is read only from a blob that was
encrypted in the commit (`GitCrypt._vouch`), and a refresh looks at what it would bring.
"""

from __future__ import annotations

import contextlib
import fcntl
import functools
import json
import os
import re
import secrets
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from . import custody
from .errors import (
    LockBusy,
    NotPushed,
    RefError,
    SecretExists,
    SecretMissing,
    SecretPlanted,
    SettingsError,
    StoreDenied,
    StoreLocked,
    StoreUnreachable,
    TransactionConflict,
)
from .provider import Provider, Status, Unpushed, agent_session, outside_sandbox
from .refs import Ref, parse_stored

SENTINEL = ".fundament-store"
# The store's key wrapped under a passphrase, at the clone's root and outside git-crypt's
# coverage: a new machine needs the clone and the passphrase, nothing else.
PASSPHRASE_FILE = "key.passphrase.age"
# The clones this process holds open, by checkout.
_HELD: dict[str, custody.Hold] = {}
# The branch init-store creates and the controllers' checkouts track.
BRANCH = "main"
HEADER = b"\0GITCRYPT\0"
# git-crypt's nonce, which follows the header in every ciphertext.
NONCE_BYTES = 12
LOCK = "fundament-store.lock"
# In the git dir while the store's own pull --rebase runs, holding a nonce that the rebase
# writes into its state directory once it has started: a rebase whose state directory holds
# the marker's nonce is a dead run's, which a write may abort; any other is the operator's.
REBASING = "fundament-store.rebasing"
NONCE = "fundament-store.nonce"
# In the git dir: plaintext blobs a failed expunge left; every write re-checks them first.
SURVIVORS = "fundament-store.survivors"
FORMAT = 1
# The oldest git that takes the store's rebase options (--no-update-refs is 2.38's).
MIN_GIT = (2, 38)
# Entries under the git dir walked for links before a store refuses to vouch for it; a
# store's loose objects stay far below it, and git gc packs them.
WALK_LIMIT = 200_000
# A rejected push is rebased and retried; the bound keeps a hot ref from spinning.
PUSH_ATTEMPTS = 3
_LOCK_POLL_SEC = 0.2


# A gate runs unattended: ssh must fail rather than ask for a passphrase or a host key.
BATCH_SSH = "ssh -o BatchMode=yes"
# Store git is hermetic (decision 40): no system or global config, no inherited GIT_*, so no
# configured program (fsmonitor, a filter or credential helper, hooks, a signing program)
# runs inside the operator's transaction; the repo config is a real file under the path
# rule. Auto-gc is off so no detached gc races the expunge; the identity is fixed, the lock
# names the pid. A call to a remote alone takes the account's way there too (`remote_env`).
# GIT_NO_REPLACE_OBJECTS: git reads the objects a commit holds, never a refs/replace/
# substitute, whatever the repository's config says (the store and the converge's check).
GIT_ENV = {"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_TERMINAL_PROMPT": "0", "GIT_NO_REPLACE_OBJECTS": "1"}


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


# What of the account's own configuration says how a remote is reached: where its URL leads
# and which ssh goes there. Hermetic git takes nothing else of it.
REACH_KEYS = r"^(url\..*\.(insteadof|pushinsteadof)|core\.sshcommand|ssh\.variant)$"
# The scopes that are not the account's: the repository's own, which git reads anyway where
# it may. Every other scope counts (Apple's git names a system file of its own `unknown`).
_NOT_THE_ACCOUNTS = ("local", "worktree", "command")


def account_reach(cwd: str | os.PathLike,
                  environ: Mapping[str, str]) -> list[tuple[str, str]]:
    """(key, value) of REACH_KEYS from the account's system and global configuration, as the
    account's git reads them in `cwd` (includes apply); no GIT_* of the caller redirects it."""
    env = {k: v for k, v in environ.items() if not k.startswith("GIT_")}
    r = subprocess.run(["git", "config", "--show-scope", "-z", "--get-regexp", REACH_KEYS],
                       cwd=cwd, env=env, capture_output=True, text=True, check=False)
    if r.returncode not in (0, 1):  # 1: no such key
        raise StoreDenied(f"{cwd}: git cannot read this account's configuration: "
                          f"{r.stderr.strip()}")
    fields = r.stdout.split("\0")
    pairs = (entry.partition("\n") for entry in fields[1::2])
    return [(key, value) for scope, (key, newline, value) in zip(fields[0::2], pairs,
                                                                strict=False)
            if newline and scope not in _NOT_THE_ACCOUNTS]


def remote_env(cwd: str | os.PathLike, environ: Mapping[str, str]) -> dict[str, str]:
    """What a git call in `cwd` that contacts a remote, or names the URL it would contact,
    adds to `git_env(environ)`, so that it reaches the remote as the account's git does: the
    account's URL rewrites, and its ssh command where the caller's environment names none."""
    reach = account_reach(cwd, environ)
    carried = [(key, value) for key, value in reach if key != "core.sshcommand"]
    env = {"GIT_CONFIG_COUNT": str(len(carried))}
    for n, (key, value) in enumerate(carried):
        env[f"GIT_CONFIG_KEY_{n}"] = key
        env[f"GIT_CONFIG_VALUE_{n}"] = value
    commands = [value for key, value in reach if key == "core.sshcommand"]
    if commands and commands[-1] and not environ.get("GIT_SSH_COMMAND"):
        env["GIT_SSH_COMMAND"] = commands[-1]
    return env


# The remote's programs named on the command line: the repo config's remote.<r>.receivepack
# and uploadpack would run them locally for a path remote, and git keeps the first value
# of either, so a `-c` default loses to the repo config.
RECEIVE_PACK = "--receive-pack=git-receive-pack"
UPLOAD_PACK = "--upload-pack=git-upload-pack"


class _Git:
    def __init__(self, cwd: Path) -> None:
        self.cwd = cwd
        self.env = git_env(os.environ)
        self.config = git_config()

    def run(self, *args: str, check: bool = True, data: bool = False,
            env: Mapping[str, str] | None = None, stdin: str | bytes | None = None):
        r = subprocess.run(["git", *self.config, *args], cwd=self.cwd,
                           env={**self.env, **(env or {})}, input=stdin,
                           capture_output=True, text=not data, check=False)
        if check and r.returncode != 0:
            err = r.stderr if not data else r.stderr.decode(errors="replace")
            raise StoreDenied(f"git {args[0]}: {err.strip()}")
        return r

    def remote(self, *args: str) -> subprocess.CompletedProcess:
        """A call that contacts a remote or names its URL, unchecked (`remote_env`)."""
        return self.run(*args, check=False, env=remote_env(self.cwd, os.environ))

    def ok(self, *args: str, env: Mapping[str, str] | None = None) -> bool:
        return self.run(*args, check=False, env=env).returncode == 0

    def out(self, *args: str) -> str:
        return self.run(*args).stdout.strip()

    @functools.cached_property
    def gitdir(self) -> Path:
        """Asked once per operation: each one locates its checkout anew (`_located`)."""
        return Path(self.out("rev-parse", "--absolute-git-dir"))


def default_checkout(key: str) -> Path:
    """Where a controller's store checkout lies when its settings name none:
    `~/.config/fundament/secrets/<key>` under the real passwd home, beside the settings
    file and under the path rule (cli-iface). A named `checkout` wins."""
    from .settings import settings_path

    return settings_path(key).parent / key


class GitCrypt(Provider):
    type = "git-crypt"
    settings_schema = {
        # Empty: `default_checkout`, beside the settings file (cli-iface); a named one wins.
        "checkout": (str, ""),
        "remote": (str, "origin"),
        "lock_wait_sec": (int, 60),
        # Empty: the default key; else the name given to `git-crypt init -k`.
        "key_name": (str, ""),
        # The store is closed between runs where either is set: an argv (no shell) whose
        # standard output is the exported key, run once when a run opens the store. The
        # fallback runs when `unlock` fails; where it is empty and the clone holds
        # PASSPHRASE_FILE, it is `age -d` of that file.
        "unlock": (list, []),
        "unlock_fallback": (list, []),
        "unlock_timeout_sec": (int, 120),
    }

    # -- checkout and sentinel ----------------------------------------------------------

    @property
    def root(self) -> Path:
        self.require()
        root = Path(self.settings["checkout"] or default_checkout(self.key))
        if not root.is_absolute():
            raise SettingsError(f"{self.type}.checkout {root}: not an absolute path")
        return root

    def paths(self) -> tuple[Path, ...]:
        """The checkout, its git dir and common dir, and what in them holds the unlocked key,
        the repo config and the objects; each level once the one above passes the rule: git
        runs in no checkout outside it, and contents are moot under a git dir outside it."""
        if self.unconfigured() is not None:
            return ()
        if not self.settings["checkout"] and not os.path.lexists(self.root):
            return ()  # no store yet at the default: init-store makes one
        if outside_sandbox(self.root) or not self.root.is_dir():
            return (self.root,)
        dirs = self._git_dirs(self._git())
        if not dirs or any(outside_sandbox(d) for d in dirs):
            return tuple(dict.fromkeys((self.root, *dirs)))
        return tuple(dict.fromkeys((self.root, *dirs, *_contents(dirs[-1]))))

    def present(self) -> bool:
        """A checkout there, or anything in its place; an empty directory is init-store's."""
        try:
            return bool(os.listdir(self.settings["checkout"] or default_checkout(self.key)))
        except FileNotFoundError:
            return False
        except OSError:
            return True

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

    def walk_warning(self) -> str | None:
        """The git dir at or past half the walk bound, while every operation still works:
        past the bound the store refuses itself until `git gc` packs the loose objects."""
        dirs = self._git_dirs(self._git()) if self.root.is_dir() else ()
        if not dirs:
            return None  # status and check name a missing checkout
        count = walk_entries(dirs[1], WALK_LIMIT)
        if count < WALK_LIMIT // 2:
            return None
        return (f"{self.type}.checkout {self.root}: its git dir holds {count} entries, the "
                f"bound is {WALK_LIMIT} (past it the store refuses to vouch for the git dir); "
                f"run `git gc` in {self.root}")

    def _located(self) -> _Git:
        """The checkout, its git dirs and their contents under the path rule (decision 40),
        one repository, read by a git that takes the store's options. A path outside the
        rule is a boundary violation: StoreDenied."""
        # Nothing there is no store, whatever the path (no git runs for it): the rule's
        # on-disk reading of the default's parents would otherwise name a missing ~/.config.
        if not os.path.lexists(self.root):
            raise SettingsError(f"{self.type}.checkout {self.root}: no such directory; "
                                "`fundament secret init-store`, run in the site directory or "
                                "with its --site, creates a store there")
        problem = outside_sandbox(self.root)
        if problem:
            raise StoreDenied(f"{self.type}.checkout {problem}")
        found = git_version()
        if found is None or found < MIN_GIT:
            raise SettingsError(f"{self.type}: git {'.'.join(map(str, MIN_GIT))} or later is "
                                f"needed, found {version_text(found)}")
        git = self._git()
        if not self.root.is_dir():
            raise SettingsError(f"{self.type}.checkout {self.root}: not a directory")
        dirs = self._git_dirs(git)
        if not dirs:
            raise SettingsError(f"{self.type}.checkout {self.root}: not a git checkout")
        gitdir, common = dirs
        for name, path in (("git dir", gitdir), ("common dir", common)):
            problem = outside_sandbox(path)
            if problem:
                raise StoreDenied(f"{self.type}.checkout {self.root}: its {name} (which "
                                  f"holds the unlocked key and the repo config) {problem}")
        if gitdir != common:
            raise SettingsError(
                f"{self.type}.checkout {self.root}: a worktree (git dir {gitdir}, common dir "
                f"{common}); refused: worktrees take separate locks while sharing the objects "
                "an expunge rewrites; use a clone")
        for problem in (_linked(gitdir), *map(outside_sandbox, _contents(gitdir))):
            if problem:
                raise StoreDenied(
                    f"{self.type}.checkout {self.root}: in or named by its git dir {gitdir}, "
                    f"{problem}; the key, the repo config (which names the filter programs), "
                    "the refs and the objects must be real paths under the rule, not links "
                    "out of it")
        self._config_origins(git, gitdir)
        return git

    def _config_origins(self, git: _Git, gitdir: Path) -> None:
        """The store's git reads its own `-c` pairs and the repo config file, nothing else:
        an include pulls a file from outside the rule, whose filter program sees plaintext."""
        raw = git.run("config", "--list", "--show-origin", "-z").stdout.split("\0")
        own = os.path.realpath(gitdir / "config")
        for origin, entry in zip(raw[0::2], raw[1::2], strict=False):
            key = entry.split("\n", 1)[0].lower()
            if key.startswith(("include.", "includeif.")):
                raise StoreDenied(f"{self.type}.checkout {self.root}: its repo config sets "
                                  f"{key}, which reads a file the rule does not hold; remove "
                                  "the include from the store's config")
            if origin == "command line:":
                continue
            if not origin.startswith("file:") or \
                    os.path.realpath(self.root / origin[len("file:"):]) != own:
                raise StoreDenied(f"{self.type}.checkout {self.root}: the store's git reads "
                                  f"{key} from {origin}, not from {own}; only the repo "
                                  "config, under the rule, may configure the store")

    def _interrupted(self, git: _Git) -> str | None:
        """`ours` (a rebase the store started and never finished: a run killed inside its
        rebase), `rebase` or `merge` (the operator's), `detached`, or None. A rebase is ours
        only when its state directory holds the marker's nonce: one the operator starts
        after a hand abort left the marker has none. `unbound`: a marker, and a rebase
        without its nonce, which is never aborted and never named for --continue: the
        operator's, or the store's killed before its editor ran."""
        gitdir = git.gitdir
        for name in ("rebase-merge", "rebase-apply"):
            if os.path.lexists(gitdir / name):
                nonce = _marker(gitdir)
                if nonce is None:
                    return "rebase"
                return "ours" if _read_text(gitdir / name / NONCE) == nonce else "unbound"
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
        marker = Path(git.out("rev-parse", "--absolute-git-dir")) / REBASING
        raise StoreDenied(f"{self.root}: " + {
            "ours": "a rebase of the store's is in progress (an interrupted run); run git "
                    f"rebase --abort in it and rm {marker}, or let the next write do both",
            "rebase": "a rebase is in progress (not the store's); finish it (git rebase "
                      "--continue) or run git rebase --abort in it",
            "unbound": "a rebase is in progress without the store's nonce while its marker "
                       f"{marker} is present: a store run killed as its rebase began leaves "
                       f"this; run git rebase --abort in it and rm {marker}; if you started "
                       f"this rebase yourself, rm {marker} and carry on with it",
            "merge": "a merge is in progress (the store never merges); finish it (git "
                     "commit) or run git merge --abort in it",
            "detached": f"HEAD is detached; run git switch {BRANCH} in it",
        }[state])

    def _stale_marker(self, git: _Git, *, write: bool) -> None:
        """A marker with no rebase in progress is a run's that died before its rebase began:
        dropped under the lock (no live rebase of the store's runs then), so a later rebase
        of the operator's is never taken for the store's."""
        if not os.path.lexists(git.gitdir / REBASING):
            return
        handle = self._flock(git, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        try:
            if self._interrupted(git) is None:
                _unmark(git)
        finally:
            handle.close()

    def _ready(self, *, write: bool = False) -> tuple[_Git, str]:
        git = self._located()
        self._open(git)
        self._settled(git, write=write)
        branch = self._branch(git)
        self._sentinel()  # a locked checkout holds ciphertext only: locked, whatever its mode
        self._private()
        return git, branch

    # -- closed between runs ------------------------------------------------------------

    def _argv(self, key: str) -> list[str]:
        argv = self.settings[key]
        if not all(isinstance(word, str) and word for word in argv):
            raise SettingsError(f"{self.type}.{key}: a list of non-empty words (an argv, run "
                                "without a shell)")
        return list(argv)

    def _unlock_commands(self) -> tuple[list[str], list[str]]:
        """(the unlock command, the fallback), each empty where there is none."""
        fallback = self._argv("unlock_fallback")
        wrapped = self.root / PASSPHRASE_FILE
        if not fallback and wrapped.is_file():
            fallback = ["age", "-d", str(wrapped)]
        return self._argv("unlock"), fallback

    def closes_between_runs(self) -> bool:
        return any(self._unlock_commands())

    def _open(self, git: _Git) -> None:
        """The first act of every operation: a store that closes between runs is unlocked
        for this process and held until it ends or `release`; one that does not is left as
        it is. A process holds a clone once, however many providers it opens."""
        if not self.closes_between_runs():
            return
        held = _HELD.get(str(self.root))
        if held is not None and not held.done:
            return
        if agent_session():
            raise StoreLocked(f"{self.root}: closed; an agent's session never opens the store")
        _HELD[str(self.root)] = custody.begin(
            git.gitdir, self.root, wait=self.settings["lock_wait_sec"],
            unlock=self._unlock, note=lambda line: print(f"fundament: {line}", file=sys.stderr))

    def programs(self) -> list[tuple[str, list[str]]]:
        """(what names it, the argv) of every program this store's settings, its clone and the
        account's git configuration name; the clone's filters are there while it is open, with
        the path git-crypt wrote at the unlock."""
        unlock, fallback = self._unlock_commands()
        named = [(what, argv) for what, argv in (("unlock command", unlock),
                                                 ("unlock fallback", fallback)) if argv]
        git = self._git()
        listed = git.run("config", "--local", "-z", "--get-regexp",
                         r"^(filter\..*\.(clean|smudge|process)|diff\..*\.textconv)$",
                         check=False).stdout
        found = [("store filter", entry.partition("\n")[2]) for entry in listed.split("\0")]
        found += [("git's core.sshCommand", value)
                  for key, value in account_reach(self.root, os.environ)
                  if key == "core.sshcommand"]
        for what, command in found:
            try:
                words = shlex.split(command)
            except ValueError:
                words = [command]  # an unbalanced quote: named as it stands, found nowhere
            if words and (what, words[:1]) not in named:
                named.append((what, words[:1]))
        return named

    def hold(self) -> None:
        self._ready()

    def at_rest(self) -> str:
        if not self.closes_between_runs():
            return "the git-crypt store is left open between runs"
        state = {"closed": "closed", "none": "not readable"}.get(
            custody.state(self.root), "still open (another run holds it, or a line above says why)")
        return f"the git-crypt store is {state}"

    def release(self) -> None:
        """Close the store now if this was the last process holding it; a command that holds
        it for a part of its run (a session that stays) says where."""
        held = _HELD.get(str(self.root))
        if held is not None:
            held.release()

    def _unlock(self) -> None:
        """The command's output to `git-crypt unlock -`, the key never in an argument, a
        message or a file. The fallback is tried when the command fails, with a line saying
        so, and only where there is a terminal for the passphrase."""
        command, fallback = self._unlock_commands()
        key = self._key(command, "unlock") if command else None
        if key is None:
            if not fallback:
                raise StoreLocked(f"{self.root}: closed, and the unlock command failed")
            if command:
                if not _terminal():
                    raise StoreLocked(f"{self.root}: closed; the unlock command failed and "
                                      "there is no terminal to type the passphrase on")
                print("fundament: the unlock command failed; the passphrase opens the store "
                      "instead, or press Ctrl-C", file=sys.stderr)
            key = self._key(fallback, "unlock_fallback")
            if key is None:
                raise StoreLocked(f"{self.root}: closed; the fallback failed too")
        done = subprocess.run(["git-crypt", "unlock", "-"], cwd=self.root,
                              env=git_env(os.environ), input=key, capture_output=True,
                              check=False)
        if done.returncode != 0:
            why = " ".join(done.stderr.decode(errors="replace").split())
            raise StoreDenied(f"{self.root}: git-crypt unlock refused the key ({why}); it is "
                              "not this store's key, or the tree is not clean")
        self._sentinel()  # opened, or refused by name

    def _key(self, argv: list[str], setting: str) -> bytes | None:
        """What the command printed, None where it failed; its own stderr is the operator's."""
        # A terminal on standard input goes to the command: age asks there where the account
        # cannot open /dev/tty (another account's terminal, after sudo). A pipe or a file is
        # what the run was given to read, so the command gets nothing of it.
        stdin = None if os.isatty(0) else subprocess.DEVNULL
        try:
            done = subprocess.run(argv, stdin=stdin, stdout=subprocess.PIPE,
                                  timeout=self.settings["unlock_timeout_sec"], check=False)
        except FileNotFoundError:
            raise SettingsError(f"{self.type}.{setting}: {argv[0]}: no such program") from None
        except subprocess.TimeoutExpired:
            print(f"fundament: {setting}: no answer in {self.settings['unlock_timeout_sec']}s",
                  file=sys.stderr)
            return None
        return done.stdout if done.returncode == 0 and done.stdout.strip() else None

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
            clear = _in_clear(git, _refs(git, "HEAD"))
        except StoreDenied as exc:
            return Status("denied", str(exc))
        if clear:
            return Status("denied", self._in_the_clear(git, clear, "HEAD"))
        if remote and not self._reachable(git):
            return Status("unreachable", f"git ls-remote {self.settings['remote']} failed")
        between = "closed" if self.closes_between_runs() else "left open"
        return Status("usable", f"{self.root}; {between} between runs")

    def position(self) -> tuple[str, str, str]:
        """(the remote's URL, the upstream, this clone against the remote's tip: `relation`)
        from the clone's own configuration and one ls-remote; reads, fetches nothing."""
        git, branch = self._ready()
        remote = self.settings["remote"]
        url = git.remote("remote", "get-url", remote).stdout.strip() or "no URL"
        listed = git.remote("ls-remote", "-q", UPLOAD_PACK, remote, f"refs/heads/{branch}")
        if listed.returncode != 0:
            where = f"unknown, git ls-remote failed: {listed.stderr.strip()}"
        elif not listed.stdout.split():
            where = f"the remote has no branch {branch}"
        else:
            where = relation(lambda *args: git.run(*args, check=False),
                             git.out("rev-parse", "HEAD"), listed.stdout.split()[0])
        return url, f"{remote}/{branch}", where

    # -- creating a store (cli-iface) ---------------------------------------------------

    def init_store(self, remote_url: str | None = None) -> str:
        """A new store at `root`: the directory private, `git init`, `git-crypt init`, the
        attributes putting everything under the filter, the sentinel, one commit whose
        blob is verified ciphertext; with `remote_url`, the remote added and pushed with
        the branch tracking it, since every operation needs the upstream. Refused
        (SettingsError) off the path rule, without git-crypt, and on a directory that is
        not empty: an existing store is opened, never re-initialised. Returns what was done."""
        root = self.root
        # The rule reads every existing component down to the secrets segment: the default's
        # parents (beside the settings file, under the passwd home) are made first; a named
        # checkout's parent is the operator's layout.
        if not self.settings["checkout"]:
            root.parent.mkdir(parents=True, exist_ok=True)
        if problem := outside_sandbox(root):
            raise SettingsError(f"{self.type}.checkout {problem}")
        if shutil.which("git-crypt") is None:
            raise SettingsError("git-crypt is not installed on this controller; install the "
                                "package git-crypt (apt, dnf, brew), then init-store again")
        found = git_version()
        if found is None or found < MIN_GIT:
            raise SettingsError(f"{self.type}: git {'.'.join(map(str, MIN_GIT))} or later is "
                                f"needed, found {version_text(found)}")
        if os.path.lexists(root):
            if root.is_symlink() or not root.is_dir():
                raise SettingsError(f"{root}: exists and is not a directory")
            if os.listdir(root):
                raise SettingsError(f"{root}: exists and is not empty; init-store creates a "
                                    "store in an empty directory only (an existing store is "
                                    "opened as it is, a clone is made with git)")
        else:
            root.mkdir(0o700)
        root.chmod(0o700)
        git = _Git(root)
        name = self.settings["key_name"]
        attribute = "git-crypt" + (f"-{name}" if name else "")
        try:
            git.run("init", "-q", "-b", BRANCH)
            r = subprocess.run(["git-crypt", "init", *(["-k", name] if name else [])], cwd=root,
                               env=git.env, capture_output=True, text=True, check=False)
            if r.returncode != 0:
                raise StoreDenied(f"git-crypt init: {r.stderr.strip()}")
            (root / ".gitattributes").write_text(
                f"** filter={attribute} diff={attribute}\n.gitattributes !filter !diff\n")
            sentinel = root / SENTINEL
            sentinel.write_text(json.dumps({"format": FORMAT, "site": self.site}) + "\n")
            sentinel.chmod(0o600)
            git.run("add", "-A")
            git.run("commit", "-q", "-m", f"store: init {self.site}")
            if not _encrypted(git, f"HEAD:{SENTINEL}"):
                raise StoreDenied(f"{root}: the sentinel was committed in clear; git-crypt "
                                  "did not take the filter")
        except BaseException:
            shutil.rmtree(root, ignore_errors=True)  # the directory was empty: nothing lost
            raise
        remote = self.settings["remote"]
        if remote_url is None:
            return (f"created {root} without a remote; every operation needs its branch to "
                    f"track one. First git -C {root} remote add {remote}, with the URL of the "
                    "empty repository made for the store as its last argument; then git -C "
                    f"{root} push -u {remote} {BRANCH}")
        git.run("remote", "add", remote, remote_url)
        pushed = git.remote("push", "-q", "-u", RECEIVE_PACK, remote, f"HEAD:{BRANCH}")
        if pushed.returncode != 0:
            raise StoreUnreachable(f"created {root} with remote {remote} = {remote_url}, but "
                                   f"the push failed: {pushed.stderr.strip()}; push by hand: "
                                   f"git -C {root} push -u {remote} {BRANCH}")
        return f"created {root}, pushed to {remote} ({remote_url})"

    # -- reads --------------------------------------------------------------------------

    def get(self, ref: Ref) -> bytes:
        git, _branch = self._ready()
        with self._shared(git):
            data = _read(self.root, ref)
            if data is None:
                raise SecretMissing(f"{ref}: not in the store")
            if data[:len(HEADER)] == HEADER:
                raise StoreLocked(f"{ref}: ciphertext in the checkout; git-crypt unlock it")
            self._vouch(git, ref, data)
        return data

    def _vouch(self, git: _Git, ref: Ref, data: bytes) -> None:
        """`data`, the file at the ref, is what the ciphertext in the checkout's commit
        decrypts to, else SecretPlanted. The committed blob's header alone does not say so,
        and neither way around it needs the key: a `working-tree-encoding` in .gitattributes
        turns a blob with the header into text that git-crypt passes through, and where the
        file system folds case another path of the commit is written to the ref's file."""
        blob = git.run("cat-file", "blob", f"HEAD:{ref}", check=False, data=True)
        if blob.returncode != 0:
            raise SecretPlanted(
                f"{ref}: the checkout has a file there, its commit "
                f"{git.out('rev-parse', 'HEAD')} has none (untracked, or only staged; git: "
                f"{blob.stderr.decode(errors='replace').strip()}): not read, nothing changed. "
                f"Look where it came from: git -C {self.root} status")
        if not _ciphertext(blob.stdout):
            raise SecretPlanted(self._in_the_clear(git, [ref], "HEAD"))
        if self._decrypted(git, blob.stdout) != data:
            raise SecretPlanted(
                f"{ref} (commit {_changed(git, ref, 'HEAD')}): the file in the checkout is not "
                "what the encrypted blob of its commit decrypts to: edited by hand, or brought "
                "by a commit that changes .gitattributes or holds a path the file system takes "
                f"for this one; not read, nothing changed. Look at git -C {self.root} status "
                f"and git -C {self.root} log --stat")

    def _in_the_clear(self, git: _Git, refs: Iterable[Ref], commit: str) -> str:
        refs = list(refs)
        named = ", ".join(f"{ref} (commit {_changed(git, ref, commit)})" for ref in refs)
        return (f"{named}: not encrypted in {commit} of {self.root}, so whoever may push to the "
                "store's remote can have chosen it, without the key; not read, nothing changed. "
                f"Compare git -C {self.root} log {commit} -- {' '.join(map(str, refs))} with "
                "who has push access; "
                "putting the right value back is yours")

    def _decrypted(self, git: _Git, blob: bytes) -> bytes | None:
        """What git-crypt makes of a ciphertext with the store's key, None when it was
        tampered with. The key by its file: by name, git-crypt asks git where that is."""
        name = self.settings["key_name"]
        key = git.gitdir / "git-crypt" / "keys" / (name or "default")
        if not key.is_file():
            raise SettingsError(f"{self.type}.key_name {name!r}: the checkout holds no git-crypt "
                                f"key {key}")
        try:
            r = subprocess.run(["git-crypt", "smudge", f"--key-file={key}"], cwd=self.root,
                               env=git.env, input=blob, capture_output=True, check=False)
        except FileNotFoundError:
            raise SettingsError("git-crypt is not on PATH; a value is read with it") from None
        return r.stdout if r.returncode == 0 else None

    def planted(self) -> dict[Ref, str]:
        git, _branch = self._ready()
        return {ref: self._in_the_clear(git, [ref], "HEAD")
                for ref in _in_clear(git, _refs(git, "HEAD"))}

    def exists(self, ref: Ref) -> bool:
        git, _branch = self._ready()
        with self._shared(git):
            return _regular(self.root, ref)

    def list(self, prefix: str = "") -> list[Ref]:
        git, _branch = self._ready()
        refs = []
        for path in git.run("ls-files", "-z").stdout.split("\0"):
            try:
                refs.append(parse_stored(path))
            except RefError:
                continue  # the sentinel, .gitattributes, a README
        return sorted(refs)

    # -- writes -------------------------------------------------------------------------

    def prepare_write(self) -> None:
        self._ready(write=True)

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
        path = git.gitdir / LOCK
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
        return git.remote("ls-remote", "-q", UPLOAD_PACK, self.settings["remote"]).returncode == 0

    def _rebase(self, git: _Git, branch: str) -> bool:
        """`pull --rebase` as fetch, then a rebase onto the upstream (`_replay`)."""
        return self._fetch(git, branch).returncode == 0 and self._replay(git)

    def _fetch(self, git: _Git, branch: str) -> subprocess.CompletedProcess:
        return git.remote("fetch", "-q", UPLOAD_PACK, self.settings["remote"], branch)

    def _replay(self, git: _Git) -> bool:
        """The rebase onto the fetched upstream under the store's marker; a failure is
        aborted, never left. The marker is written after the fetch, so a run killed in the
        network leaves none; it stays only when this process dies inside the rebase, and the
        next write knows that rebase is its own by the nonce and aborts it.

        The rebase is interactive only to run the store's own sequence editor, which leaves
        the list untouched and writes the nonce into the state directory: it runs once the
        rebase has started and before the first pick. The options keep the list what a plain
        rebase would replay whatever the repo config says."""
        nonce = _mark(git)
        state = Path(git.out("rev-parse", "--absolute-git-dir")) / "rebase-merge" / NONCE
        editor = f"printf '%s\\n' {nonce} > {shlex.quote(str(state))} && :"
        if git.ok("rebase", "-q", "-i", "--empty=drop", "--no-autosquash", "--no-update-refs",
                  env={"GIT_SEQUENCE_EDITOR": editor}):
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
            if git.remote("push", "-q", RECEIVE_PACK, self.settings["remote"],
                          f"HEAD:{branch}").returncode == 0:
                return "pushed"
            if not self._reachable(git):
                return "unpushed"
            if not self._rebase(git, branch):
                return "conflict"  # aborted: the branch keeps its commits
            self._pending_encrypted(git)  # the rebase rewrote every pending commit
        return "unpushed"

    def _pending_encrypted(self, git: _Git) -> None:
        """Every blob a pending commit brings at a ref path, or at any path the attributes
        route to git-crypt (an editor's copy, a mistyped ref), is ciphertext, or nothing is
        pushed.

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

        merges = []
        new: list[tuple[str, str, str]] = []
        for commit in commits:
            parents = git.out("rev-list", "--parents", "-n", "1", commit).split()[1:]
            if len(parents) > 1:
                merges.append(commit)
            inherited = set().union(*(entries(p) for p in parents))
            # Pushed already, or not a regular file: a symlink is never filtered and reads
            # refuse it.
            new += [(commit, path, sha) for path, mode, sha in sorted(entries(commit) - inherited)
                    if sha in sent and mode in ("100644", "100755")]
        routed = _routed(git, {path for _c, path, _s in new})
        verdict: dict[str, bool] = {}
        bad: dict[str, list[tuple[str, str]]] = {}
        for commit, path, sha in new:
            if path not in routed and not _ref_shaped(path):
                continue  # .gitattributes, a README: neither secret nor filtered
            if sha not in verdict:
                verdict[sha] = _encrypted(git, sha)
            if not verdict[sha]:
                bad.setdefault(commit, []).append((path, sha))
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
                f"each of these fails: {_still_there(blobs)}")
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

    def refresh(self) -> str:
        """The clone brought to its remote's tip before a run reads it (G5): the
        transaction's lock, clean tree and pull, which on a clone without commits of its own
        is a fast-forward. A clone only ahead of its remote (a write whose push failed) holds
        all the remote has and passes, unpushed: the next write pushes it. A clone that
        diverged is refused naming both commits, never merged or reset; a fetch that fails
        is StoreUnreachable, naming the remote. A ref the clone's commit or the remote's tip
        does not hold encrypted is SecretPlanted, the checkout as it was. Returns what was
        done."""
        git, branch = self._ready(write=True)
        remote = self.settings["remote"]
        handle = self._lock(git, "refresh", branch)
        try:
            _survivors_gone(git)
            held = _refs(git, "HEAD")
            if clear := _in_clear(git, held):  # a hand pull's; a gate counts it as present
                raise SecretPlanted(self._in_the_clear(git, clear, "HEAD"))
            if git.out("status", "--porcelain"):
                raise TransactionConflict(f"{self.root}: the checkout is not clean; nothing "
                                          "changed")
            fetched = self._fetch(git, branch)
            if fetched.returncode != 0:
                url = git.remote("remote", "get-url", remote).stdout.strip()
                raise StoreUnreachable(f"the store's remote {remote} ({url or 'no URL'}): git "
                                       f"fetch failed: {fetched.stderr.strip()}")
            head, tip = git.out("rev-parse", "HEAD"), git.out("rev-parse", "@{upstream}")
            if head == tip:
                return f"{remote}/{branch} at {tip[:12]}, nothing to pull"
            if git.ok("merge-base", "--is-ancestor", "@{upstream}", "HEAD"):
                ahead = git.out("rev-list", "--count", "@{upstream}..HEAD")
                return (f"the clone holds {ahead} commit(s) its remote lacks; the next store "
                        "write pushes them")
            if not git.ok("merge-base", "--is-ancestor", "HEAD", "@{upstream}"):
                raise TransactionConflict(
                    f"{self.root}: HEAD {head} and {remote}/{branch} {tip} have diverged, each "
                    "holds commits the other lacks; the refresh fast-forwards only, never "
                    f"merges or resets. Resolve by hand in {self.root} (git pull --rebase, "
                    "then git push); nothing changed")
            if clear := _in_clear(git, {ref: blob for ref, blob in _refs(git, tip).items()
                                        if held.get(ref) != blob}):
                raise SecretPlanted(self._in_the_clear(git, clear, tip))
            if not self._replay(git):
                raise TransactionConflict(f"{self.root}: the fast-forward to {remote}/{branch} "
                                          f"{tip} failed; nothing changed")
            self._sentinel()
            return f"{remote}/{branch} fast-forwarded from {head[:12]} to {tip[:12]}"
        finally:
            handle.close()

    def unpushed(self) -> Unpushed | None:
        if not self.present():
            return None
        git, _branch = self._ready()
        with self._shared(git):
            commits = git.out("log", "--reverse", "--abbrev=12", "--format=%h %s",
                              "@{upstream}..HEAD").splitlines()
        if not commits:
            return None
        return Unpushed(str(self.root), self.settings["remote"], tuple(commits))

    def push(self) -> int:
        git, branch = self._ready(write=True)
        handle = self._lock(git, "push", branch)
        try:
            _survivors_gone(git)
            if git.out("status", "--porcelain"):
                raise TransactionConflict(f"{self.root}: the checkout is not clean; "
                                          "nothing pushed")
            count = int(git.out("rev-list", "--count", "@{upstream}..HEAD"))
            if count:
                self._push_pending(git, branch)
            return count
        finally:
            handle.close()

    def _push_pending(self, git: _Git, branch: str) -> None:
        """The commits an earlier call left, checked and pushed; under the store's lock."""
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
                self._push_pending(git, branch)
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
                    # Plumbing: `git diff` compares what the store's textconv prints, and
                    # git-crypt 0.7.0 prints nothing for a value of up to 22 bytes.
                    if git.ok("diff-index", "--cached", "--quiet", "HEAD", "--", ref):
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


def _mark(git: _Git) -> str:
    """A fresh nonce in the marker, which the store's rebase copies into its state directory."""
    nonce = secrets.token_hex(16)
    (Path(git.out("rev-parse", "--absolute-git-dir")) / REBASING).write_text(f"{nonce}\n")
    return nonce


def _marker(gitdir: Path) -> str | None:
    """The marker's nonce; None for no marker or a partial one, which counts as the
    operator's rebase (fail closed)."""
    nonce = _read_text(gitdir / REBASING) or ""
    return nonce if len(nonce) == 32 and nonce.isalnum() else None


@functools.cache
def git_version() -> tuple[int, int] | None:
    r = subprocess.run(["git", "--version"], capture_output=True, text=True, check=False)
    found = re.search(r"(\d+)\.(\d+)", r.stdout) if r.returncode == 0 else None
    return (int(found[1]), int(found[2])) if found else None


def version_text(found: tuple[int, int] | None) -> str:
    return ".".join(map(str, found)) if found else "no readable git --version"


def relation(git: Callable[..., subprocess.CompletedProcess], head: str, tip: str) -> str:
    """Where the commit `head` stands against `tip`, a remote's branch tip `ls-remote` named:
    `fresh`, `behind N`, `ahead N`, `diverged`, or `behind` alone when the clone lacks the tip
    (nothing fetched it yet). `git` runs one git call in the clone, unchecked."""
    if head == tip:
        return "fresh"
    if git("cat-file", "-e", f"{tip}^{{commit}}").returncode != 0:
        return f"behind (the remote's tip {tip[:12]} is not in this clone)"

    def count(span: str) -> str:
        return git("rev-list", "--count", span).stdout.strip()

    if git("merge-base", "--is-ancestor", tip, head).returncode == 0:
        return f"ahead {count(f'{tip}..{head}')}"
    if git("merge-base", "--is-ancestor", head, tip).returncode == 0:
        return f"behind {count(f'{head}..{tip}')}"
    return f"diverged from the remote's tip {tip[:12]}"


def _entries(gitdir: Path):
    """Every entry under the git dir, depth first; links are yielded, never followed."""
    pending = [gitdir]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                yield entry
                if entry.is_dir(follow_symlinks=False):
                    pending.append(Path(entry.path))


def walk_entries(gitdir: Path, limit: int) -> int:
    """The entries under the git dir, counted up to `limit`."""
    seen = 0
    for _entry in _entries(gitdir):
        seen += 1
        if seen >= limit:
            break
    return seen


def _linked(gitdir: Path) -> str | None:
    """The first symlink anywhere under the git dir, named as a problem; links are never
    followed. A tree past WALK_LIMIT entries is refused rather than half checked."""
    for seen, entry in enumerate(_entries(gitdir), 1):
        if seen > WALK_LIMIT:
            return (f"{gitdir} holds more than {WALK_LIMIT} entries, too many to "
                    "check for links; run git gc in the store")
        if entry.is_symlink():
            return (f"{entry.path} is a symlink to {os.readlink(entry.path)}; a link "
                    "lets whoever can change its target change the store")
    return None


def _contents(gitdir: Path) -> list[Path]:
    """What in the git dir `check` lists and the rule holds by path: the config (git-crypt's
    filter programs and the remote's), the key tree, the objects and their info, the info
    directory; plus every object store an alternates file adds, and theirs. Links anywhere
    in the git dir are refused by `_linked`."""
    found = [gitdir / "config", gitdir / "info", gitdir / "git-crypt"]
    if os.path.isdir(found[-1]) and not os.path.islink(found[-1]):
        for top, dirs, files in os.walk(found[-1]):
            found += [Path(top, name) for name in sorted(dirs + files)]
    stores, seen = [gitdir / "objects"], set()
    while stores:
        objects = stores.pop(0)
        if objects in seen:
            continue
        seen.add(objects)
        alternates = objects / "info" / "alternates"
        found += [objects, objects / "info", alternates]
        if os.path.islink(alternates) or not os.path.isfile(alternates):
            continue  # a link is refused as one; it is not followed
        for line in (_read_text(alternates) or "").splitlines():
            if line.strip() and not line.startswith("#"):
                target = Path(os.path.normpath(os.path.join(objects, line.strip())))
                found.append(target)
                stores.append(target)
    return [p for p in dict.fromkeys(found) if os.path.lexists(p)]


def _routed(git: _Git, paths: set[str]) -> set[str]:
    """The paths whose `filter` attribute names a git-crypt key."""
    if not paths:
        return set()
    out = git.run("check-attr", "-z", "--stdin", "filter", stdin="\0".join(sorted(paths)) + "\0")
    fields = out.stdout.split("\0")
    return {fields[i] for i in range(0, len(fields) - 2, 3)
            if fields[i + 2] == "git-crypt" or fields[i + 2].startswith("git-crypt-")}


def _ref_shaped(path: str) -> bool:
    try:
        parse_stored(path)
    except RefError:
        return False
    return True


def _read_text(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except OSError:
        return None


def _unmark(git: _Git) -> None:
    (Path(git.out("rev-parse", "--absolute-git-dir")) / REBASING).unlink(missing_ok=True)


def _terminal() -> bool:
    """A terminal to ask on, looked for as age does: the controlling one, else standard input."""
    try:
        os.close(os.open("/dev/tty", os.O_RDWR))
    except OSError:
        return os.isatty(0)
    return True


def _ciphertext(blob: bytes) -> bool:
    """Header and nonce in full. git-crypt 0.7.0 smudges anything shorter to nothing and
    exits 0: an empty value for whoever may push."""
    return blob.startswith(HEADER) and len(blob) >= len(HEADER) + NONCE_BYTES


def _encrypted(git: _Git, commit: str, ref: Ref | None = None) -> bool:
    """The blob at `commit:ref`, or the object `commit` itself names, is ciphertext."""
    return _ciphertext(git.run("cat-file", "blob",
                               commit if ref is None else f"{commit}:{ref}", data=True).stdout)


def _refs(git: _Git, commit: str) -> dict[Ref, str]:
    """The refs a commit holds and their objects, links included: no value is read of one."""
    found = {}
    raw = git.run("ls-tree", "-r", "-z", "--full-tree", commit, data=True).stdout
    for item in filter(None, raw.decode(errors="surrogateescape").split("\0")):
        meta, path = item.split("\t", 1)
        if _ref_shaped(path):
            found[parse_stored(path)] = meta.split(" ")[2]
    return found


def _in_clear(git: _Git, blobs: Mapping[Ref, str]) -> list[Ref]:
    """The refs whose object is no ciphertext, asked of one git process."""
    if not blobs:
        return []
    raw = git.run("cat-file", "--batch", data=True,
                  stdin="".join(f"{blob}\n" for blob in blobs.values()).encode()).stdout
    clear, at = [], 0
    for ref in blobs:
        end = raw.index(b"\n", at)
        kind, *size = raw[at:end].split()[1:]  # `<id> <type> <size>`, or `<id> missing`
        at = end + 1
        stop = at + int(size[0]) if size else at
        if kind != b"blob" or not _ciphertext(raw[at:stop]):
            clear.append(ref)
        at = stop + 1 if size else at
    return clear


def _changed(git: _Git, ref: Ref, commit: str) -> str:
    """The commit that last changed the ref; by rev-list, which no log.* setting reaches."""
    return git.out("rev-list", "-1", commit, "--", ref) or "unknown"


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


def _still_there(blobs: list[str]) -> str:
    """The commands that fail once the blobs are gone."""
    return "; ".join(f"git cat-file -e {blob}" for blob in blobs)


def _survived(git: _Git, survivors: list[str], local: str, gc: str) -> str:
    gitdir = git.out("rev-parse", "--absolute-git-dir")
    blobs = [s for s in survivors if not s.startswith("(")]  # the note of an unwritten record
    named = " ".join(f"-e {blob}" for blob in blobs)
    return (f"plaintext object(s) {' '.join(survivors)} survived the expunge in {git.cwd} "
            f"(gc: {gc}); nothing was pushed, and every write refuses until they are gone. "
            f"By hand: wait until no gc runs ({gitdir}/gc.pid); git reflog expire "
            f"--expire=now --expire-unreachable=now HEAD {local}; git gc --prune=now; git "
            f"rev-list --all --reflog --objects | grep {named} names what still reaches one; "
            f"until each of these fails: {_still_there(blobs)}")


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
