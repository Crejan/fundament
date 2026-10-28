"""The second boundary as a check (runner brief C1, decision 40): converge runs only merged
code, from the operator's checkout on `main`.

No agent-written code may run in the process that holds the store. That rests on the
workflow (agents work in worktrees and commit on agent branches, the operator merges), and
this check is a guard against the common mistakes, converging an agent's worktree or a dirty
tree, not a proof: a checkout that passes can still hold anything its history holds. There
is no override. Git runs in the store's hermetic environment, so no configured program of
the checkout runs while it is checked.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

from fundament_secrets.gitcrypt import git_config, git_env

BRANCH = "main"
WORKTREES = (".claude", "worktrees")
_GUARD = ("the converge runs only merged code from the operator's checkout on main; this "
          "check is a guard, not a proof (the boundary is the workflow, decision 40), and "
          "has no override")


def _git(cwd: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *git_config(), *args], cwd=cwd, env=git_env(os.environ),
                          capture_output=True, text=True, check=False)


def _out(cwd: str, *args: str) -> str | None:
    r = _git(cwd, *args)
    return r.stdout.strip() if r.returncode == 0 else None


def _rule(path: str) -> str | None:
    if os.path.realpath(path) != path:
        return (f"it is not its real path ({os.path.realpath(path)}); configure the real "
                "path, so a link cannot point the run at another checkout")
    parts = Path(path).parts
    if any(parts[i:i + 2] == WORKTREES for i in range(len(parts) - 1)):
        return "it lies under .claude/worktrees, where agents work"
    if _out(path, "rev-parse", "--show-toplevel") is None:
        return "it is not inside a git checkout"
    dirs = _out(path, "rev-parse", "--path-format=absolute", "--absolute-git-dir",
                "--git-common-dir")
    lines = (dirs or "").splitlines()
    if len(lines) != 2:
        return "git cannot name its git dir"
    if lines[0] != lines[1]:
        return (f"it is a worktree (git dir {lines[0]}, common dir {lines[1]}); the "
                "operator's checkout is the repository's own")
    head = _out(path, "symbolic-ref", "-q", "HEAD")
    if head != f"refs/heads/{BRANCH}":
        return f"HEAD is {head or 'detached'}, not branch {BRANCH}"
    if _out(path, "rev-parse", "--verify", "-q", "HEAD") != _out(
            path, "rev-parse", "--verify", "-q", f"refs/heads/{BRANCH}"):
        return f"HEAD is not refs/heads/{BRANCH}"
    status = _git(path, "status", "--porcelain", "--untracked-files=all")
    if status.returncode != 0:
        return f"git status failed: {status.stderr.strip()}"
    if status.stdout.strip():
        changed = status.stdout.splitlines()
        return (f"the tree is not clean ({len(changed)} changed or untracked: "
                f"{changed[0].strip()}{', ...' if len(changed) > 1 else ''})")
    return None


def checkout_refusal(path: str | os.PathLike, role: str) -> str | None:
    """Why the `role` checkout (site or product) at `path` may not converge, or None."""
    text = os.fspath(path)
    problem = _rule(text)
    if problem is None:
        return None
    return f"the {role} checkout {text} is refused: {problem}; {_GUARD}"


def head_commit(path: str | os.PathLike) -> str | None:
    """The checkout's HEAD commit, read the same hermetic way; None outside a checkout."""
    return _out(os.fspath(path), "rev-parse", "--verify", "-q", "HEAD")


def toplevel(path: str | os.PathLike) -> str | None:
    """The checkout's top directory, read the same hermetic way."""
    return _out(os.fspath(path), "rev-parse", "--show-toplevel")
