#!/usr/bin/env python3
"""PreToolUse hook on Bash: refuse the git operations no agent may run.

Reads the hook payload on stdin and exits 2 (block, reason on stderr) when
the command would:

- pass --no-verify;
- commit, merge, rebase, reset, switch, checkout, cherry-pick, revert, am,
  apply or stash inside the ROOT checkout, which stays on agent/main, or
  delete or rename a branch there;
- commit, merge, rebase, reset, cherry-pick, revert, am or switch branches
  in any checkout whose current branch is main, or move or delete the main
  ref (update-ref, symbolic-ref, branch -f/-d/-m) from anywhere;
- outside a Gas City session only: push, or add, remove, move, prune, lock or
  unlock a worktree.

`cd <dir> &&` and `VAR=x`/`env` prefixes are followed, and newlines split
commands. Subshells and `sh -c '...'` are not looked into: the guard is a
tripwire, not a wall. A heredoc line that reads like a git command is inspected
too: a false refusal is the safe direction.

A Gas City session (GC_SESSION_ID in the hook's environment) may push and change
worktrees: a polecat works in a worktree of its own and pushes its branch to the
guest-local origin, and the refinery lands it there from a worktree of its own.
Nothing lands in the root checkout. The rest is refused to it too.

Everything else passes, and so does a hook payload that is no JSON: a guard that
blocks on its own confusion wedges the session, and the worst a pass can do here
is what the landing check and the operator catch.

The one exception is git itself: where the guard needs git's answer (is this the
root checkout, which branch is checked out) and gets none (timeout, error, git
missing), it blocks the command and says so, so the person can run it again.
An empty answer is never read as "not this case".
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
BRANCH_DROP = {"-d", "-D", "-m", "-M", "--delete", "--move"}
BRANCH_FORCE = BRANCH_DROP | {"-f", "--force"}
GLOBAL_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace"}
ROOT_ONLY_VERBS = {"commit", "merge", "rebase", "reset", "switch", "checkout",
                   "cherry-pick", "stash", "am", "apply", "revert"}
MAIN_BLOCKED = {"commit", "merge", "rebase", "reset", "cherry-pick", "revert", "am"}
WORKTREE_BLOCKED = {"add", "remove", "move", "prune", "lock", "unlock"}
INTEGRATION = "agent/main"


# A loaded guest answers slowly; the hook's own limit (60 s) is the ceiling, and a
# segment asks git once at most before it is refused.
GIT_TIMEOUT = 30


class NoAnswer(Exception):
    """git gave no answer the guard can read: timeout, git missing, or an error."""


def git(cwd: Path, *args: str, ok: tuple[int, ...] = (0,)) -> subprocess.CompletedProcess:
    """git's answer; an exit code outside `ok` is no answer."""
    try:
        done = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True,
                              text=True, check=False, timeout=GIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        raise NoAnswer(f"git {args[0]} did not answer in {GIT_TIMEOUT} s") from None
    except OSError as e:
        raise NoAnswer(f"git {args[0]} could not run: {e.strerror or e}") from None
    if done.returncode not in ok:
        lines = done.stderr.strip().splitlines()
        raise NoAnswer(f"git {args[0]} failed with {done.returncode}"
                       + (f": {lines[-1]}" if lines else ""))
    return done


def is_root_checkout(cwd: Path) -> bool:
    """True inside the main worktree of a repository (not a linked worktree)."""
    out = git(cwd, "rev-parse", "--path-format=absolute", "--git-dir",
              "--git-common-dir").stdout.split("\n")
    if len(out) < 2 or not out[0]:
        raise NoAnswer("git rev-parse returned no git directory")
    return out[0] == out[1]


def current_branch(cwd: Path) -> str:
    """The checked-out branch; empty on a detached HEAD."""
    return git(cwd, "branch", "--show-current").stdout.strip()


def switches_branch(verb: str, rest: list[str], repo: Path) -> bool:
    """switch always; checkout with -b/-B/--detach or a ref not followed by paths."""
    if verb == "switch":
        return True
    if verb != "checkout":
        return False
    if any(a in ("-b", "-B", "--detach") for a in rest):
        return True
    if "--" in rest:
        k = rest.index("--")
        if rest[k + 1:]:
            return False  # restores paths from a tree-ish
        rest = rest[:k]
    return any(not a.startswith("-") and (a == "-" or is_commit(repo, a)) for a in rest)


def is_commit(repo: Path, name: str) -> bool:
    """Exit 1 of --quiet is git's answer "no such commit"; any other failure is none."""
    return git(repo, "rev-parse", "--verify", "--quiet", f"{name}^{{commit}}",
               ok=(0, 1)).returncode == 0


def git_segments(command: str, cwd: Path) -> list[tuple[Path, list[str]]]:
    """(cwd, tokens) of every git invocation; a `cd` segment moves later cwds."""
    out = []
    prev = cwd
    for part in (p for line in command.splitlines() for p in SPLIT_RE.split(line.strip())):
        try:
            tokens = shlex.split(part)
        except ValueError:
            tokens = part.split()
        if tokens and tokens[0] == "env":
            tokens.pop(0)
            while tokens and (tokens[0].startswith("-") or "=" in tokens[0]):
                tokens.pop(0)
        while tokens and "=" in tokens[0] and not tokens[0].startswith("-"):
            tokens.pop(0)
        if tokens and tokens[0] == "cd":
            arg = tokens[1] if len(tokens) > 1 else "."
            target = prev if arg == "-" else (cwd / Path(arg).expanduser()).resolve()
            if target.is_dir():  # else keep the cwd: never lose the attribution
                prev, cwd = cwd, target
        elif tokens and os.path.basename(tokens[0]) == "git":
            out.append((cwd, tokens[1:]))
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


def segment_reasons(seg_cwd: Path, args: list[str], city: bool) -> list[str]:
    reasons = []
    repo, verb, rest = parse(args, seg_cwd)
    if verb == "push" and not city:
        reasons.append("git push: only a Gas City session pushes; outside one the "
                       "operator does")
    if "--no-verify" in args:
        reasons.append("--no-verify: the hooks are the contract, fix what they report")
    if verb == "worktree" and rest and rest[0] in WORKTREE_BLOCKED and not city:
        reasons.append(f"git worktree {rest[0]}: only a Gas City session changes "
                       "worktrees; outside one the operator does")
    if verb == "branch" and BRANCH_DROP & set(rest):
        if is_root_checkout(repo):
            reasons.append(f"git branch {rest[0]} in the root checkout: no branch is "
                           "deleted or renamed from there")
    if verb in ("update-ref", "symbolic-ref") and (
            "refs/heads/main" in rest
            or ("HEAD" in rest and current_branch(repo) == "main")):
        reasons.append(f"git {verb} on main: main moves only by the operator's merge")
    if verb == "branch" and BRANCH_FORCE & set(rest):
        names = [a for a in rest if not a.startswith("-")]
        names = names[:1] if {"-f", "--force"} & set(rest) else names
        if "main" in names:
            reasons.append("git branch on main: main moves only by the operator's merge")
    if verb in ROOT_ONLY_VERBS and is_root_checkout(repo):
        reasons.append(f"git {verb} in the root checkout: it stays on {INTEGRATION}; "
                       "work in a worktree on a branch of your own")
    # Only the verbs that move a branch ask which one is checked out: git status and
    # the like never wait on git here.
    elif (verb in MAIN_BLOCKED or verb in ("switch", "checkout")) \
            and current_branch(repo) == "main":
        if verb in MAIN_BLOCKED:
            reasons.append(f"git {verb} on main: main moves only when the operator "
                           f"takes {INTEGRATION} into it; work on a branch of your own")
        elif switches_branch(verb, rest, repo):
            reasons.append(f"git {verb} from main: this checkout stays on main")
    return reasons


def check(command: str, cwd: Path, city: bool = False) -> list[str]:
    reasons = []
    for seg_cwd, args in git_segments(command, cwd):
        try:
            reasons += segment_reasons(seg_cwd, args, city)
        except NoAnswer as e:
            # Stop at the first: one dead git must not cost a timeout per segment.
            reasons.append(f"could not ask git ({e}); refused because the guard "
                           "cannot tell whether this is allowed, run it again")
            break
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
    reasons = check(command, cwd, city=bool(os.environ.get("GC_SESSION_ID")))
    if not reasons:
        return 0
    sys.stderr.write("Blocked:\n" + "\n".join(f"  {r}" for r in reasons) + "\n")
    return 2


if __name__ == "__main__":
    sys.exit(main())
