#!/usr/bin/env python3
"""Agent branches agent/<slug> and their worktrees, landed on agent/main.

    worktree.py add <slug> [--base <branch>]
    worktree.py rm <slug> [--force] [--discard]
    worktree.py integrate <slug>

agent/main is the integration branch, checked out in the root checkout; the
tool never creates it. `add` creates .claude/worktrees/<slug> on agent/<slug>
from agent/main. `rm` and `integrate` find the worktree by the branch it has
checked out, wherever it lies: a harness-made worktree switches to
agent/<slug> after the fact.

`rm` refuses a branch whose commits are not all on agent/main (a squash
merge counts) unless --force, and a dirty worktree unless --discard; it
removes the worktree that holds the branch, if any, and deletes the branch.

`integrate` lands a finished branch: the root checkout must be on agent/main
and clean, the branch's worktree clean. A branch behind agent/main is rebased
onto it in its worktree (a conflict aborts the rebase and leaves the branch
where it was); then agent/main is fast-forwarded in the root checkout. The
slug `main` is reserved.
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
INTEGRATION = "agent/main"
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")


def git(*args: str, cwd: Path = ROOT, capture: bool = False,
        check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], check=check,
                          text=True, capture_output=capture)


def branch_exists(branch: str) -> bool:
    return git("rev-parse", "--verify", "-q", f"refs/heads/{branch}", capture=True,
               check=False).returncode == 0


def require_integration() -> None:
    if not branch_exists(INTEGRATION):
        sys.exit(f"branch {INTEGRATION} is missing; the operator creates it")


def worktree_of(branch: str) -> Path | None:
    path = None
    for line in git("worktree", "list", "--porcelain", capture=True).stdout.splitlines():
        if line.startswith("worktree "):
            path = Path(line[len("worktree "):])
        elif line == f"branch refs/heads/{branch}":
            return path
    return None


def dirty(path: Path, untracked: bool = True) -> bool:
    mode = "--untracked-files=normal" if untracked else "--untracked-files=no"
    return bool(git("status", "--porcelain", mode, cwd=path, capture=True).stdout)


def merged(branch: str) -> bool:
    """True when agent/main holds every change of the branch, squashed or not."""
    if git("branch", "--merged", INTEGRATION, "--list", branch,
           capture=True).stdout.strip():
        return True
    base = git("merge-base", INTEGRATION, branch, capture=True).stdout.strip()
    tree = git("rev-parse", f"{branch}^{{tree}}", capture=True).stdout.strip()
    squash = git("commit-tree", tree, "-p", base, "-m", "squash probe",
                 capture=True).stdout.strip()
    return git("cherry", INTEGRATION, squash, capture=True).stdout.startswith("- ")


def add(slug: str, base: str) -> None:
    path = WORKTREES / slug
    if base == INTEGRATION:
        require_integration()
    git("worktree", "add", "-q", str(path), "-b", f"agent/{slug}", base)
    print(path)


def rm(slug: str, force: bool, discard: bool) -> None:
    branch = f"agent/{slug}"
    if not branch_exists(branch):
        sys.exit(f"no branch {branch}")
    path = worktree_of(branch)
    if path and dirty(path) and not discard:
        sys.exit(f"{path} is dirty; DISCARD=1 throws the changes away")
    if not force:
        if not branch_exists(INTEGRATION):
            sys.exit(f"no {INTEGRATION} branch to compare with; FORCE=1 deletes {branch} anyway")
        if not merged(branch):
            sys.exit(f"{branch} has commits that are not on {INTEGRATION}; FORCE=1 deletes them")
    if path:
        git("worktree", "remove", "--force", str(path))
    git("branch", "-D", branch)


def rebase_in_progress(path: Path) -> bool:
    return any(Path(git("rev-parse", "--path-format=absolute", "--git-path", d, cwd=path,
                        capture=True).stdout.strip()).exists()
               for d in ("rebase-merge", "rebase-apply"))


def rebase(branch: str, path: Path) -> None:
    tip = git("rev-parse", branch, capture=True).stdout.strip()
    if git("rebase", INTEGRATION, cwd=path, capture=True, check=False).returncode == 0:
        return
    files = git("diff", "--name-only", "--diff-filter=U", cwd=path, capture=True,
                check=False).stdout.split()
    if not files and not rebase_in_progress(path):
        sys.exit(f"rebase of {branch} onto {INTEGRATION} was refused; branch untouched")
    git("rebase", "--abort", cwd=path, capture=True, check=False)
    git("reset", "-q", "--hard", tip, cwd=path)
    sys.exit(f"rebase conflict of {branch} onto {INTEGRATION} in {', '.join(files)}; "
             f"rebase aborted, branch restored to {tip[:12]}")


def integrate(slug: str) -> None:
    branch = f"agent/{slug}"
    if not branch_exists(branch):
        sys.exit(f"no branch {branch}")
    require_integration()
    current = git("branch", "--show-current", capture=True).stdout.strip()
    if current != INTEGRATION:
        sys.exit(f"the root checkout {ROOT} is on {current or 'a detached HEAD'}, "
                 f"not {INTEGRATION}; switch it back")
    if dirty(ROOT, untracked=False):
        sys.exit(f"the root checkout {ROOT} has uncommitted changes; it must stay clean")
    path = worktree_of(branch)
    if path and dirty(path):
        sys.exit(f"{path} is dirty; commit or discard before integrating")
    if git("merge-base", "--is-ancestor", INTEGRATION, branch, check=False).returncode:
        if not path:
            sys.exit(f"{branch} is behind {INTEGRATION} and no worktree holds it; "
                     "rebase it in a worktree first")
        rebase(branch, path)
    try:
        git("merge", "--ff-only", "-q", branch, capture=True)
    except subprocess.CalledProcessError as e:
        sys.exit(f"fast-forward of {INTEGRATION} to {branch} failed: {e.stderr.strip()}")
    print(git("log", "-1", "--format=%h %s", INTEGRATION, capture=True).stdout.strip())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("slug")
    a.add_argument("--base", default=INTEGRATION)
    r = sub.add_parser("rm")
    r.add_argument("slug")
    r.add_argument("--force", action="store_true")
    r.add_argument("--discard", action="store_true")
    sub.add_parser("integrate").add_argument("slug")
    args = ap.parse_args()
    if not SLUG_RE.fullmatch(args.slug):
        sys.exit("slug: lowercase letters, digits and hyphens, starting with a letter or digit")
    if args.slug == "main":
        sys.exit(f"slug main is reserved: {INTEGRATION} is the integration branch")
    if args.cmd == "add":
        add(args.slug, args.base)
    elif args.cmd == "integrate":
        integrate(args.slug)
    else:
        rm(args.slug, args.force, args.discard)


if __name__ == "__main__":
    main()
