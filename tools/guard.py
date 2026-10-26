#!/usr/bin/env python3
"""PreToolUse hook on Bash: refuse the git operations no agent may run.

Reads the hook payload on stdin and exits 2 (block, reason on stderr) when
the command would:

- push anywhere;
- commit with --no-verify;
- add, remove, move or prune a worktree directly (worktrees are created and
  removed through `make worktree/<slug>/add|rm` by the orchestrator);
- commit, merge, rebase, reset, switch, checkout, cherry-pick, stash or
  delete a branch inside the ROOT checkout, which is pinned to main, or
  commit on main anywhere.

Everything else passes. A command the parser cannot read passes too, with a
note: a guard that blocks on its own confusion wedges the session, and the
worst a pass can do here is what the operator's review catches.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

SPLIT_RE = re.compile(r"\s*(?:&&|\|\||;|\|)\s*")
GLOBAL_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
ROOT_ONLY_VERBS = {"commit", "merge", "rebase", "reset", "switch", "checkout",
                   "cherry-pick", "stash", "am", "apply", "revert"}
WORKTREE_BLOCKED = {"add", "remove", "move", "prune", "lock", "unlock"}


def git(cwd: Path, *args: str) -> str:
    try:
        return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True,
                              text=True, check=False, timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def is_root_checkout(cwd: Path) -> bool:
    """True inside the main worktree of a repository (not a linked worktree)."""
    git_dir = git(cwd, "rev-parse", "--path-format=absolute", "--git-dir")
    common = git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return bool(git_dir) and git_dir == common


def current_branch(cwd: Path) -> str:
    return git(cwd, "branch", "--show-current")


def git_segments(command: str) -> list[list[str]]:
    """The token lists of every git invocation in a compound command."""
    out = []
    for part in SPLIT_RE.split(command.strip()):
        try:
            tokens = shlex.split(part)
        except ValueError:
            tokens = part.split()
        while tokens and "=" in tokens[0] and not tokens[0].startswith("-"):
            tokens.pop(0)  # VAR=value prefixes
        if tokens and os.path.basename(tokens[0]) == "git":
            out.append(tokens[1:])
    return out


def parse(args: list[str], cwd: Path) -> tuple[Path, str, list[str]]:
    """(repo dir, verb, verb args) of one git invocation."""
    repo = cwd
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] in GLOBAL_WITH_VALUE and i + 1 < len(args):
            if args[i] == "-C":
                repo = (repo / Path(args[i + 1]).expanduser()).resolve()
            i += 2
        elif args[i].startswith("-C") and len(args[i]) > 2:
            repo = (repo / Path(args[i][2:]).expanduser()).resolve()
            i += 1
        else:
            i += 1
    if i >= len(args):
        return repo, "", []
    return repo, args[i], args[i + 1:]


def check(command: str, cwd: Path) -> list[str]:
    reasons = []
    for args in git_segments(command):
        repo, verb, rest = parse(args, cwd)
        if verb == "push":
            reasons.append("git push: nobody pushes; the operator merges and pushes")
        if "--no-verify" in args:
            reasons.append("--no-verify: the hooks are the contract, fix what they report")
        if verb == "worktree" and rest and rest[0] in WORKTREE_BLOCKED:
            reasons.append(f"git worktree {rest[0]}: use make worktree/<slug>/add or /rm "
                           "from the orchestrator")
        if verb == "branch" and any(a in ("-d", "-D", "-m", "-M") for a in rest):
            if is_root_checkout(repo):
                reasons.append(f"git branch {rest[0]} in the root checkout: branches are "
                               "removed by make worktree/<slug>/rm")
        if verb in ROOT_ONLY_VERBS and is_root_checkout(repo):
            reasons.append(f"git {verb} in the root checkout, which is pinned to main: "
                           "work in the worktree your brief names")
        elif verb == "commit" and current_branch(repo) == "main":
            reasons.append("git commit on main: commit on your agent/<slug> branch")
    return reasons


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return 0
    command = data.get("tool_input", {}).get("command", "")
    if not command or "git" not in command:
        return 0
    cwd = Path(data.get("cwd") or os.getcwd())
    reasons = check(command, cwd)
    if not reasons:
        return 0
    sys.stderr.write("Blocked:\n" + "\n".join(f"  {r}" for r in reasons) + "\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
