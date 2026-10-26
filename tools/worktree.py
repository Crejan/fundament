#!/usr/bin/env python3
"""Agent worktrees: .claude/worktrees/<slug> on branch agent/<slug>.

    worktree.py add <slug> [--base <branch>]
    worktree.py rm <slug> [--force] [--discard]

`rm` refuses a branch whose commits are not all on main (a squash merge
counts) unless --force, and a dirty worktree unless --discard.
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
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def git(*args: str, cwd: Path = ROOT, capture: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True,
                          text=True, capture_output=capture)


def merged(branch: str) -> bool:
    """True when main holds every change of the branch, squashed or not."""
    if git("branch", "--merged", "main", "--list", branch,
           capture=True).stdout.strip():
        return True
    base = git("merge-base", "main", branch, capture=True).stdout.strip()
    tree = git("rev-parse", f"{branch}^{{tree}}", capture=True).stdout.strip()
    squash = git("commit-tree", tree, "-p", base, "-m", "squash probe",
                 capture=True).stdout.strip()
    return git("cherry", "main", squash, capture=True).stdout.startswith("- ")


def add(slug: str, base: str) -> None:
    path = WORKTREES / slug
    git("worktree", "add", "-q", str(path), "-b", f"agent/{slug}", base)
    print(path)


def rm(slug: str, force: bool, discard: bool) -> None:
    path = WORKTREES / slug
    branch = f"agent/{slug}"
    if not path.is_dir():
        sys.exit(f"no worktree at {path}")
    if git("status", "--porcelain", cwd=path, capture=True).stdout and not discard:
        sys.exit(f"{path} is dirty; DISCARD=1 throws the changes away")
    if not merged(branch) and not force:
        sys.exit(f"{branch} has commits that are not on main; FORCE=1 deletes them")
    git("worktree", "remove", "--force", str(path))
    git("branch", "-D", branch)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add")
    a.add_argument("slug")
    a.add_argument("--base", default="main")
    r = sub.add_parser("rm")
    r.add_argument("slug")
    r.add_argument("--force", action="store_true")
    r.add_argument("--discard", action="store_true")
    args = ap.parse_args()
    if not SLUG_RE.match(args.slug):
        sys.exit("slug: lowercase letters, digits and hyphens, starting with a letter or digit")
    if args.cmd == "add":
        add(args.slug, args.base)
    else:
        rm(args.slug, args.force, args.discard)


if __name__ == "__main__":
    main()
