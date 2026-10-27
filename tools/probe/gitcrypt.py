#!/usr/bin/env python3
"""git-crypt transaction probe: decision 15 against a local bare remote.

Stdlib only; subprocess to git and git-crypt. Builds a bare remote and two
unlocked clones under --work (wiped first, so it must lie under this
checkout's `.cache`), runs the transaction cases and prints
"case <id>: <name> -> PASS/FAIL <evidence>" for each. The transaction here is
the probe's model of the design, not the product's code; it takes the same
flock on the same lock file as the product, so the two exclude each other.
"""

from __future__ import annotations

import argparse
import fcntl
import os
import re
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

SENTINEL = ".fundament-store"
HEADER = b"\0GITCRYPT\0"
# The product's lock file, flocked as the product does; the file itself stays behind.
LOCK = "fundament-store.lock"
# A non-fast-forward rejection is retried after a rebase; a bound keeps a hot ref from spinning.
PUSH_ATTEMPTS = 3
ATTRIBUTES = """\
** filter=git-crypt diff=git-crypt
.gitattributes !filter !diff
README !filter !diff
public/** !filter !diff
"""
# The product's minimum: its rebase takes --no-update-refs, git 2.38's.
MIN_GIT = (2, 38)
# --work is removed recursively: only a directory inside this checkout's scratch directory.
SCRATCH = Path(__file__).resolve().parents[2] / ".cache"
DEFAULT_WORK = SCRATCH / "probe-gitcrypt"


class Failed(Exception):
    """A transaction that failed; `state` says what the caller is left with."""

    def __init__(self, state: str, detail: str = "") -> None:
        super().__init__(f"{state}: {detail}" if detail else state)
        self.state = state


# --clone runs against the operator's real store, so its git is as hermetic as the
# product's (decision 40): no system or global config, no inherited GIT_* but the ssh ones,
# no configured program. A copy of fundament_secrets.gitcrypt's git_env and git_config,
# since tools/ import nothing from the product; keep the two in step.
BATCH_SSH = "ssh -o BatchMode=yes"


def hermetic_env(environ: dict[str, str]) -> dict[str, str]:
    env = {k: v for k, v in environ.items() if not k.startswith("GIT_")}
    if environ.get("GIT_SSH_VARIANT"):
        env["GIT_SSH_VARIANT"] = environ["GIT_SSH_VARIANT"]
    if environ.get("GIT_SSH_COMMAND"):
        env["GIT_SSH_COMMAND"] = environ["GIT_SSH_COMMAND"]
    elif environ.get("GIT_SSH"):
        env["GIT_SSH_COMMAND"] = shlex.quote(environ["GIT_SSH"])
    else:
        env["GIT_SSH_COMMAND"] = BATCH_SSH
    return {**env, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_TERMINAL_PROMPT": "0"}


def hermetic_config() -> tuple[str, ...]:
    pairs = ("core.hooksPath=/dev/null", "commit.gpgsign=false", "core.fsmonitor=false",
             "gc.auto=0", "core.excludesFile=/dev/null", "core.attributesFile=/dev/null",
             "user.name=fundament-secrets", f"user.email=secrets@{socket.gethostname()}")
    return tuple(arg for pair in pairs for arg in ("-c", pair))


# The remote's programs on the command line, as the product names them: a `-c` default loses
# to the repo config's remote.<r>.receivepack and uploadpack, since git keeps the first.
REMOTE_PROGRAMS = {"push": "--receive-pack=git-receive-pack",
                   "fetch": "--upload-pack=git-upload-pack",
                   "pull": "--upload-pack=git-upload-pack",
                   "ls-remote": "--upload-pack=git-upload-pack"}


@dataclass
class Env:
    work: Path
    remote: Path
    key: Path
    env: dict[str, str]
    config: tuple[str, ...] = ()

    def run(self, cwd: Path, *argv: str, check: bool = True) -> subprocess.CompletedProcess:
        r = subprocess.run(list(argv), cwd=str(cwd), env=self.env, capture_output=True,
                           text=True, check=False)
        if check and r.returncode != 0:
            raise RuntimeError(f"{' '.join(argv)}: {r.stderr.strip() or r.stdout.strip()}")
        return r

    def git(self, cwd: Path, *argv: str, check: bool = True) -> subprocess.CompletedProcess:
        if argv and argv[0] in REMOTE_PROGRAMS:
            argv = (argv[0], REMOTE_PROGRAMS[argv[0]], *argv[1:])
        return self.run(cwd, "git", *self.config, *argv, check=check)

    def out(self, cwd: Path, *argv: str) -> str:
        return self.git(cwd, *argv).stdout.strip()

    def clone(self, name: str) -> Path:
        # The git dir sits beside the tree: a sandbox may refuse writes to any */.git/config.
        path = self.work / name
        self.git(self.work, "clone", "-q", f"--separate-git-dir={self.work / name}.gitdir",
                 str(self.remote), str(path))
        return path


def git_version() -> tuple[int, int] | None:
    r = subprocess.run(["git", "--version"], capture_output=True, text=True, check=False)
    found = re.search(r"(\d+)\.(\d+)", r.stdout) if r.returncode == 0 else None
    return (int(found[1]), int(found[2])) if found else None


def scratch(work: Path) -> Path:
    work, root = work.resolve(), SCRATCH.resolve()
    if work == root or not work.is_relative_to(root):
        raise ValueError(f"--work {work}: wiped recursively, so it must lie inside {root}")
    return work


def setup(work: Path) -> tuple[Env, Path, Path]:
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    # An empty template: no sample hooks copied (a sandbox may refuse writes under */.git/).
    template = work / "template"
    template.mkdir()
    gitconfig = work / "gitconfig"
    gitconfig.write_text("[user]\n\tname = Probe\n\temail = probe@example.org\n"
                         f"[init]\n\tdefaultBranch = main\n\ttemplateDir = {template}\n"
                         "[pull]\n\trebase = true\n")
    env = {**os.environ, "GIT_CONFIG_GLOBAL": str(gitconfig), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_TERMINAL_PROMPT": "0"}
    e = Env(work, work / "remote.git", work / "store.key", env)
    e.git(work, "init", "-q", "--bare", str(e.remote))
    # The remote refuses a history rewrite outright, so no case can pass by forcing.
    e.git(work, "--git-dir", str(e.remote), "config", "receive.denyNonFastForwards", "true")
    a = e.clone("a")
    e.run(a, "git-crypt", "init")
    (a / ".gitattributes").write_text(ATTRIBUTES)
    (a / "README").write_text("probe store\n")
    (a / SENTINEL).write_text("fundament store sentinel\n")
    e.git(a, "add", ".gitattributes", "README", SENTINEL)
    e.git(a, "commit", "-q", "-m", "store: init")
    e.git(a, "push", "-q", "origin", "HEAD:main")
    e.git(a, "branch", "-q", "--set-upstream-to=origin/main")
    e.run(a, "git-crypt", "export-key", str(e.key))
    b = e.clone("b")
    e.run(b, "git-crypt", "unlock", str(e.key))
    return e, a, b


def covered(e: Env, clone: Path, ref: str) -> bool:
    line = e.out(clone, "check-attr", "filter", "--", ref)
    return line.rsplit(": ", 1)[-1] == "git-crypt"


def locked(clone: Path) -> bool:
    return (clone / SENTINEL).read_bytes()[:10] == HEADER


def reachable(e: Env, clone: Path) -> bool:
    return e.git(clone, "ls-remote", "-q", "origin", check=False).returncode == 0


def ahead(e: Env, clone: Path) -> int:
    return int(e.out(clone, "rev-list", "--count", "@{upstream}..HEAD"))


def push(e: Env, clone: Path) -> None:
    """Push HEAD; on a rejection rebase and retry; an unreachable remote keeps the commit."""
    for _ in range(PUSH_ATTEMPTS):
        if e.git(clone, "push", "-q", "origin", "HEAD:main", check=False).returncode == 0:
            e.git(clone, "fetch", "-q", "origin")
            return
        if not reachable(e, clone):
            raise Failed("committed, not pushed", "remote unreachable")
        if e.git(clone, "pull", "-q", "--rebase", check=False).returncode != 0:
            raise Failed("conflict")
    raise Failed("committed, not pushed", f"rejected {PUSH_ATTEMPTS} times")


def transaction(e: Env, clone: Path, ref: str, value: str, replace: bool = False,
                before_push: Callable[[], None] | None = None, cover: bool = True,
                pending_ok: bool = True) -> str:
    if ref.startswith("/") or ".." in ref.split("/") or ref.split("/")[0] in (".git", SENTINEL):
        raise Failed("refused", f"invalid ref {ref}")
    # A keyless clone still reports the git-crypt attribute but has no filter: it would
    # commit plaintext. The sentinel's header is the only test that sees it.
    if locked(clone):
        raise Failed("locked", "sentinel is ciphertext; unlock the clone")
    if cover and not covered(e, clone, ref):
        raise Failed("refused", f"{ref} outside git-crypt coverage")
    lock = Path(e.out(clone, "rev-parse", "--absolute-git-dir")) / LOCK
    held = open(lock, "a+")
    try:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        held.close()
        raise Failed("locked", f"{lock} is held") from None
    try:
        if not pending_ok and ahead(e, clone):
            # The probe checks no pending blob for plaintext, as the product does before a
            # push: a real store's unverified commit (a killed run's) is left to the product.
            raise Failed("refused", f"the clone is {ahead(e, clone)} commit(s) ahead of its "
                         "upstream; let a product write push them (it checks each blob "
                         "first), then run the probe")
        if e.git(clone, "pull", "-q", "--rebase", check=False).returncode != 0:
            raise Failed("unreachable", "pull failed, nothing changed")
        if ahead(e, clone):
            push(e, clone)
        path = clone / ref
        if path.exists() and not replace:
            raise Failed("exists", ref)
        start = e.out(clone, "rev-parse", "HEAD")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value)
        path.chmod(0o600)
        e.git(clone, "add", "--", ref)
        e.git(clone, "commit", "-q", "-m", f"secret: {'put' if replace else 'init'} {ref}")
        # The attribute can claim coverage the filter does not give (decision 10): the
        # committed blob's header is the last word before anything leaves the clone.
        blob = subprocess.run(["git", *e.config, "cat-file", "blob", f"HEAD:{ref}"],
                              cwd=str(clone), env=e.env, capture_output=True,
                              check=False).stdout
        if blob[:len(HEADER)] != HEADER:
            e.git(clone, "reset", "-q", "--hard", start)
            raise Failed("refused", f"{ref}: committed blob is not encrypted; reset")
        if before_push:
            before_push()
        try:
            push(e, clone)
        except Failed as f:
            if f.state != "conflict":
                raise
            # Same ref written elsewhere: drop only this commit, then catch up.
            e.git(clone, "rebase", "--abort", check=False)
            e.git(clone, "reset", "-q", "--hard", start)
            if e.git(clone, "pull", "-q", "--rebase", check=False).returncode != 0:
                e.git(clone, "rebase", "--abort", check=False)
                e.git(clone, "reset", "-q", "--hard", start)
            raise Failed("conflict", f"{ref} written concurrently; tree reset") from None
        return "pushed"
    finally:
        held.close()


def gate(e: Env, clone: Path) -> None:
    if not reachable(e, clone):
        raise Failed("unreachable", "ls-remote failed; generate gate stops")


def clean(e: Env, clone: Path) -> bool:
    return e.out(clone, "status", "--porcelain") == ""


def tip(e: Env) -> str:
    return e.out(e.work, "--git-dir", str(e.remote), "rev-parse", "main")


def remote_log(e: Env) -> list[str]:
    return e.out(e.work, "--git-dir", str(e.remote), "log", "--format=%s", "main").splitlines()


def fast_forward(e: Env, old: str) -> bool:
    return e.git(e.work, "--git-dir", str(e.remote), "merge-base", "--is-ancestor", old,
                 "main", check=False).returncode == 0


def case_a(e: Env, a: Path, b: Path) -> tuple[bool, str]:
    old = tip(e)
    transaction(e, a, "host/one/password", "probe-a",
                before_push=lambda: transaction(e, b, "host/two/password", "probe-b"))
    for c in (a, b):
        e.git(c, "pull", "-q", "--rebase")
    log = remote_log(e)
    both = all((c / r).exists() for c in (a, b) for r in ("host/one/password",
                                                           "host/two/password"))
    ok = both and "secret: init host/one/password" in log and \
        "secret: init host/two/password" in log and fast_forward(e, old)
    return ok, (f"remote log {log[:2]}, both files in both clones {both}, "
                f"remote moved fast-forward only {fast_forward(e, old)}")


def case_b(e: Env, a: Path, b: Path) -> tuple[bool, str]:
    try:
        transaction(e, a, "host/three/password", "probe-a",
                    before_push=lambda: transaction(e, b, "host/three/password", "probe-b"))
    except Failed as f:
        lost = f.state
    else:
        return False, "both inits on one ref succeeded"
    winner = (b / "host/three/password").read_text()
    loser = (a / "host/three/password").read_text()
    head = e.out(a, "rev-parse", "HEAD")
    ok = lost == "conflict" and clean(e, a) and head == tip(e) and loser == winner
    return ok, (f"loser state {lost!r}, loser tree clean {clean(e, a)}, "
                f"loser HEAD == remote tip {head == tip(e)}, "
                f"value is the winner's {loser == winner}")


def case_c(e: Env, a: Path, b: Path) -> tuple[bool, str]:
    before = e.out(a, "rev-parse", "HEAD")
    moved = e.remote.with_suffix(".down")
    e.remote.rename(moved)
    try:
        try:
            gate(e, a)
            stopped = False
        except Failed:
            stopped = True
        ran = False
        if not stopped:
            transaction(e, a, "host/four/password", "probe-a")
            ran = True
    finally:
        moved.rename(e.remote)
    head = e.out(a, "rev-parse", "HEAD")
    ok = stopped and not ran and head == before and clean(e, a)
    return ok, f"gate stopped {stopped}, no commit {head == before}, tree clean {clean(e, a)}"


def case_d(e: Env, a: Path, b: Path) -> tuple[bool, str]:
    moved = e.remote.with_suffix(".down")
    try:
        transaction(e, a, "host/five/password", "probe-a",
                    before_push=lambda: e.remote.rename(moved))
        state = "pushed"
    except Failed as f:
        state = f.state
    finally:
        if moved.exists():
            moved.rename(e.remote)
    pending = ahead(e, a)
    before = remote_log(e)
    transaction(e, a, "host/six/password", "probe-a")
    after = remote_log(e)
    order = after[:2] == ["secret: init host/six/password", "secret: init host/five/password"]
    ok = state == "committed, not pushed" and pending == 1 and \
        "secret: init host/five/password" not in before and order and ahead(e, a) == 0
    return ok, (f"first call {state!r} with {pending} pending, next call pushed "
                f"{after[:2]}, nothing pending {ahead(e, a) == 0}")


def case_e(e: Env, a: Path, b: Path) -> tuple[bool, str]:
    c = e.clone("c")
    before = tip(e)
    attr = covered(e, c, "host/eight/password")
    try:
        transaction(e, c, "host/eight/password", "probe-c")
        state = "pushed"
    except Failed as f:
        state = f.state
    ok = locked(c) and not locked(a) and state == "locked" and tip(e) == before and clean(e, c)
    return ok, (f"keyless clone locked {locked(c)}, unlocked clone plain {not locked(a)}, "
                f"write {state!r} (attribute still says git-crypt: {attr}), "
                f"remote unchanged {tip(e) == before}")


def case_f(e: Env, a: Path, b: Path) -> tuple[bool, str]:
    before = e.out(a, "rev-parse", "HEAD")
    refused = []
    for ref in ("public/host/one.pub", "README"):
        try:
            transaction(e, a, ref, "probe-a", replace=True)
        except Failed as f:
            if f.state == "refused":
                refused.append(ref)
    head = e.out(a, "rev-parse", "HEAD")
    ok = len(refused) == 2 and head == before and clean(e, a) and \
        not (a / "public").exists()
    return ok, f"refused {refused}, no commit {head == before}, tree clean {clean(e, a)}"


def case_g(e: Env, a: Path, b: Path) -> tuple[bool, str]:
    before, remote = e.out(a, "rev-parse", "HEAD"), tip(e)
    try:
        transaction(e, a, "public/host/two.pub", "probe-a", cover=False)
        state = "pushed"
    except Failed as f:
        state = f.state
    head = e.out(a, "rev-parse", "HEAD")
    ok = state == "refused" and head == before and tip(e) == remote and clean(e, a)
    return ok, (f"with the attribute check skipped: {state!r}, no commit {head == before}, "
                f"remote unchanged {tip(e) == remote}, tree clean {clean(e, a)}")


CASES = [
    ("a", "concurrent inits on different refs", case_a),
    ("b", "same ref from two clones", case_b),
    ("c", "remote down before a generate gate", case_c),
    ("d", "push failure after commit", case_d),
    ("e", "clone without the key", case_e),
    ("f", "path outside git-crypt coverage", case_f),
    ("g", "plaintext blob caught after commit", case_g),
]


def real_txn(args: argparse.Namespace) -> int:
    """One gated transaction in an existing unlocked clone, for the real-remote cases."""
    clone = args.clone.resolve()
    e = Env(clone, clone, clone, hermetic_env(dict(os.environ)), hermetic_config())
    hold = (lambda: time.sleep(args.hold)) if args.hold else None
    try:
        gate(e, clone)
        # A fresh random value, never printed: the probe tests the transaction, not a secret.
        state = transaction(e, clone, args.ref, secrets.token_hex(16), before_push=hold,
                            pending_ok=False)
    except Failed as f:
        state = str(f)
    except RuntimeError as exc:
        state = f"error: {exc}"
    pending = ahead(e, clone)
    print(f"txn: {args.ref} -> {state}; pending {pending}, tree clean {clean(e, clone)}, "
          f"HEAD {e.out(clone, 'rev-parse', '--short', 'HEAD')}", flush=True)
    return 0 if state == "pushed" else 1


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--work", type=Path, default=DEFAULT_WORK,
                   help="wiped and recreated, inside this checkout's .cache (default: "
                        ".cache/probe-gitcrypt)")
    p.add_argument("--clone", type=Path,
                   help="instead of the cases: one init in this existing unlocked clone")
    p.add_argument("--commit-random-value", action="store_true",
                   help="with --clone: confirm that a random value is committed and pushed "
                        "under --ref in that store (remove the ref afterwards)")
    p.add_argument("--ref", help="with --clone: the ref to init")
    p.add_argument("--hold", type=float, default=0,
                   help="with --clone: seconds between commit and push, to widen the race")
    args = p.parse_args(argv)
    if not shutil.which("git-crypt"):
        print("gitcrypt probe: git-crypt not on PATH", file=sys.stderr)
        return 2
    found = git_version()
    if found is None or found < MIN_GIT:
        print(f"gitcrypt probe: git {'.'.join(map(str, MIN_GIT))} or later is needed, found "
              f"{'.'.join(map(str, found)) if found else 'no readable git --version'}",
              file=sys.stderr)
        return 2
    if args.clone:
        if not args.ref:
            p.error("--clone needs --ref")
        if not args.commit_random_value:
            p.error("--clone commits and pushes a random value under --ref into that store; "
                    "say so with --commit-random-value")
        return real_txn(args)
    try:
        work = scratch(args.work)
    except ValueError as exc:
        p.error(str(exc))
    try:
        e, a, b = setup(work)
    except RuntimeError as exc:
        print(f"gitcrypt probe: setup failed: {exc}", file=sys.stderr)
        return 2
    failed = 0
    for cid, name, fn in CASES:
        try:
            ok, evidence = fn(e, a, b)
        except (Failed, RuntimeError) as exc:
            ok, evidence = False, f"raised {exc}"
        failed += not ok
        print(f"case {cid}: {name} -> {'PASS' if ok else 'FAIL'} {evidence}", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
