#!/usr/bin/env python3
"""Agent worktrees: .claude/worktrees/<slug> on branch agent/<slug>.

    worktree.py add <slug> [--base <branch>]
    worktree.py rm <slug> [--force] [--discard]
    worktree.py integrate <slug>

`develop` is the integration branch and the default base of `add`; it is
created from main when missing. `rm` refuses a branch whose commits are not
all on develop (a squash merge counts) unless --force, and a dirty worktree
unless --discard.

`integrate` lands a finished branch on develop: the agent worktree must be
clean; the branch is rebased onto develop (a conflict aborts the rebase and
leaves the branch where it was), `make check` must be green on the rebased
tree (the branch stays rebased when it is not), and the branch is
fast-forwarded into the long-lived worktree .claude/worktrees/develop,
never the root checkout, which is pinned to main. That worktree is created
by `integrate` on first use; the slug `develop` is reserved for it.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(subprocess.check_output(
    ["git", "-C", str(Path(__file__).resolve().parent), "rev-parse",
     "--path-format=absolute", "--git-common-dir"], text=True).strip()).parent
WORKTREES = ROOT / ".claude" / "worktrees"
DEVELOP = "develop"
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")


def git(*args: str, cwd: Path = ROOT, capture: bool = False,
        check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], check=check,
                          text=True, capture_output=capture)


def branch_exists(branch: str) -> bool:
    return git("rev-parse", "--verify", "-q", f"refs/heads/{branch}", capture=True,
               check=False).returncode == 0


def ensure_develop() -> None:
    if not branch_exists(DEVELOP):
        print(f"branch {DEVELOP} did not exist; created from main", file=sys.stderr)
        git("branch", DEVELOP, "main")


def merged(branch: str) -> bool:
    """True when develop holds every change of the branch, squashed or not."""
    if git("branch", "--merged", DEVELOP, "--list", branch,
           capture=True).stdout.strip():
        return True
    base = git("merge-base", DEVELOP, branch, capture=True).stdout.strip()
    tree = git("rev-parse", f"{branch}^{{tree}}", capture=True).stdout.strip()
    squash = git("commit-tree", tree, "-p", base, "-m", "squash probe",
                 capture=True).stdout.strip()
    return git("cherry", DEVELOP, squash, capture=True).stdout.startswith("- ")


def add(slug: str, base: str) -> None:
    path = WORKTREES / slug
    if base == DEVELOP:
        ensure_develop()
    git("worktree", "add", "-q", str(path), "-b", f"agent/{slug}", base)
    print(path)


def rm(slug: str, force: bool, discard: bool) -> None:
    path = WORKTREES / slug
    branch = f"agent/{slug}"
    if not path.is_dir():
        sys.exit(f"no worktree at {path}")
    if git("status", "--porcelain", cwd=path, capture=True).stdout and not discard:
        sys.exit(f"{path} is dirty; DISCARD=1 throws the changes away")
    if not force:
        if not branch_exists(DEVELOP):
            sys.exit(f"no {DEVELOP} branch to compare with; FORCE=1 deletes {branch} anyway")
        if not merged(branch):
            sys.exit(f"{branch} has commits that are not on {DEVELOP}; FORCE=1 deletes them")
    git("worktree", "remove", "--force", str(path))
    git("branch", "-D", branch)


def dirty(path: Path) -> bool:
    return bool(git("status", "--porcelain", cwd=path, capture=True).stdout)


def rebase_in_progress(path: Path) -> bool:
    return any(Path(git("rev-parse", "--path-format=absolute", "--git-path", d, cwd=path,
                        capture=True).stdout.strip()).exists()
               for d in ("rebase-merge", "rebase-apply"))


def integrate(slug: str) -> None:
    path = WORKTREES / slug
    branch = f"agent/{slug}"
    if not path.is_dir():
        sys.exit(f"no worktree at {path}")
    if dirty(path):
        sys.exit(f"{path} is dirty; commit or discard before integrating")
    ensure_develop()
    dev = WORKTREES / DEVELOP
    if not dev.is_dir():
        try:
            git("worktree", "add", "-q", str(dev), DEVELOP, capture=True)
        except subprocess.CalledProcessError:
            sys.exit(f"{DEVELOP} is checked out elsewhere; the develop worktree must be {dev}")
    if git("branch", "--show-current", cwd=dev, capture=True).stdout.strip() != DEVELOP:
        sys.exit(f"{dev} is not on branch {DEVELOP}; switch it back")
    if dirty(dev):
        sys.exit(f"{dev} is dirty; the develop worktree must stay clean")
    tip = git("rev-parse", branch, capture=True).stdout.strip()
    if git("rebase", DEVELOP, cwd=path, capture=True, check=False).returncode != 0:
        files = git("diff", "--name-only", "--diff-filter=U", cwd=path, capture=True,
                    check=False).stdout.split()
        if not files and not rebase_in_progress(path):
            sys.exit(f"rebase of {branch} onto {DEVELOP} was refused; branch untouched")
        git("rebase", "--abort", cwd=path, capture=True, check=False)
        git("reset", "-q", "--hard", tip, cwd=path)
        sys.exit(f"rebase conflict of {branch} onto {DEVELOP} in {', '.join(files)}; "
                 f"rebase aborted, branch restored to {tip[:12]}")
    check = subprocess.run(["make", "-C", str(path), "check"], text=True,
                           capture_output=True, check=False)
    if check.returncode != 0:
        sys.exit(f"make check failed in {path} after the rebase onto {DEVELOP}; "
                 f"the branch stays rebased:\n{check.stdout}{check.stderr}")
    if dirty(path):
        sys.exit(f"make check left {path} dirty (a tracked file changed); "
                 "commit or fix it, then integrate again")
    try:
        git("merge", "--ff-only", "-q", branch, cwd=dev, capture=True)
    except subprocess.CalledProcessError:
        sys.exit(f"{DEVELOP} moved after the rebase; run integrate again")
    print(git("log", "-1", "--format=%h %s", DEVELOP, capture=True).stdout.strip())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("slug")
    a.add_argument("--base", default=DEVELOP)
    r = sub.add_parser("rm")
    r.add_argument("slug")
    r.add_argument("--force", action="store_true")
    r.add_argument("--discard", action="store_true")
    sub.add_parser("integrate").add_argument("slug")
    args = ap.parse_args()
    if not SLUG_RE.fullmatch(args.slug):
        sys.exit("slug: lowercase letters, digits and hyphens, starting with a letter or digit")
    if args.slug == DEVELOP:
        sys.exit(f"slug {DEVELOP} is reserved: integrate creates that worktree")
    if args.cmd == "add":
        add(args.slug, args.base)
    elif args.cmd == "integrate":
        integrate(args.slug)
    else:
        rm(args.slug, args.force, args.discard)


if __name__ == "__main__":
    main()
