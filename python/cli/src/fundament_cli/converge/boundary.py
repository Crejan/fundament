"""The second boundary as a check (runner brief C1, decision 40): converge runs only merged
code, from the operator's checkout on `main`.

No agent-written code may run in the process that holds the store. That rests on the
workflow (agents work in worktrees and commit on agent branches, the operator merges), and
this check is a guard against the common mistakes, converging an agent's worktree or a dirty
tree, not a proof: a checkout that passes can still hold anything its history holds. There
is no override.

No program the checkout configures runs while it is checked, and none can hold the check:
- git runs in the store's hermetic environment (no GIT_*, no system or global config) with
  core.fsmonitor=false and core.hooksPath=/dev/null (git_config());
- a config that defines a filter driver (filter.*, from any scope or include, as git LFS
  installs) is refused before any ls-files or status, the commands that would run it;
- the settings a local config could use to narrow the status are pinned (CHECK_CONFIG);
- every git call runs in its own process group under GIT_TIMEOUT_SEC; past it the group is
  killed and the check refuses.
The other keys under which git runs a program were checked; see PROGRAM_KEYS.
"""

from __future__ import annotations

import os
import signal
import stat
import subprocess
from pathlib import Path

from fundament_secrets.gitcrypt import git_config, git_env

BRANCH = "main"
WORKTREES = (".claude", "worktrees")
_GUARD = ("the converge runs only merged code from the operator's checkout on main; this "
          "check is a guard, not a proof (the boundary is the workflow, decision 40), and "
          "has no override")


# The checkout's own config could narrow what the check sees; the command line outranks it.
# Every key a local config can set to hide an edit or a file is fixed here, each with why.
# core.ignoreStat (assume-unchanged on add), sparse checkout (skip-worktree) and
# info/exclude are refused instead; git_config() already pins core.excludesFile,
# core.attributesFile and core.fsmonitor; status.showUntrackedFiles and diff.ignoreSubmodules
# are overridden by the status flags. Left alone: core.ignoreCase (names on a
# case-insensitive filesystem, not content; forcing it reports phantom files on macOS),
# core.precomposeUnicode (names), status.* output keys under --porcelain=v1 -z.
CHECK_CONFIG = (
    "core.trustctime=true",  # false: a same-size edit with its mtime put back is clean
    "core.checkStat=default",  # minimal: only mtime seconds and size are compared
    "core.fileMode=true",  # false: a mode change (chmod +x) is invisible
    "core.symlinks=true",  # false: a link compares as a plain file of its target's path
    "core.untrackedCache=false",  # a cache in the index decides which files are new
    "core.autocrlf=false",  # a conversion makes status compare another text than the file
    "status.showUntrackedFiles=all",
)


# One git call of the check gets this long; a call that waits on something (a configured
# program, a lock held elsewhere) is a refusal, never a hang of the runner or the pre-flight.
GIT_TIMEOUT_SEC = 30.0
# After the kill, this long for the output to close: a program that left the process group
# can hold the pipes; the check refuses then all the same, within deadline plus grace.
GIT_GRACE_SEC = 2.0
# Config keys under which `status` or `ls-files` would run a program of the checkout:
# filter drivers (clean, smudge, process, required; git ignores a filter attribute whose
# driver no config defines). Checked and not refused: core.fsmonitor and core.hooksPath
# (pinned off by git_config()), diff.*.textconv and diff.external (status runs no diff
# driver), core.pager and pager.* (porcelain to a pipe starts no pager), core.sshCommand,
# credential.* and core.askPass (no network), alias.* (never invoked by name here).
PROGRAM_KEYS = ("filter.",)


class _Hung(Exception):
    pass


def _git(cwd: str, *args: str) -> subprocess.CompletedProcess:
    pinned = [arg for pair in CHECK_CONFIG for arg in ("-c", pair)]
    argv = ["git", *git_config(), *pinned, *args]
    # Its own process group: a program git started dies with it on the deadline.
    child = subprocess.Popen(argv, cwd=cwd, env=git_env(os.environ), text=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, start_new_session=True)
    try:
        out, err = child.communicate(timeout=GIT_TIMEOUT_SEC)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except OSError:
            pass  # gone meanwhile
        try:
            child.communicate(timeout=GIT_GRACE_SEC)
        except subprocess.TimeoutExpired:
            # Something left the group (its own session) and holds git's output open.
            child.stdout.close()
            child.stderr.close()
            child.wait(timeout=GIT_GRACE_SEC)  # git itself was killed
        raise _Hung(f"git {args[0]} did not finish within {GIT_TIMEOUT_SEC:g} s (a "
                    "program the checkout configures, or a lock held elsewhere)") from None
    return subprocess.CompletedProcess(argv, child.returncode, out, err)


def _programs(path: str) -> str | None:
    """A config key, from any scope or include git reads here, under which the check's
    git would run a program of the checkout; checked before any status."""
    listed = _git(path, "config", "--list", "--show-origin", "-z")
    if listed.returncode != 0:
        return f"git config failed: {listed.stderr.strip()}"
    fields = listed.stdout.split("\0")
    for origin, entry in zip(fields[0::2], fields[1::2], strict=False):
        key = entry.split("\n", 1)[0]
        if key.lower().startswith(PROGRAM_KEYS):
            return (f"its config defines {key} ({origin}), a program git would run on "
                    "the checkout's files while it is checked (a filter driver, as git "
                    "LFS installs); a site with a filter cannot converge")
    return None


def _out(cwd: str, *args: str) -> str | None:
    r = _git(cwd, *args)
    return r.stdout.strip() if r.returncode == 0 else None


def _rule(path: str) -> str | None:
    if os.path.realpath(path) != path:
        return (f"it is not its real path ({os.path.realpath(path)}); configure the real "
                "path, so a link cannot point the run at another checkout")
    if not os.path.isdir(path):
        return "it is not a directory"
    parts = Path(path).parts
    if any(parts[i:i + 2] == WORKTREES for i in range(len(parts) - 1)):
        return "it lies under .claude/worktrees, where agents work"
    top = _out(path, "rev-parse", "--show-toplevel")
    if top is None:
        return "it is not inside a git checkout"
    # A subdirectory of its checkout is a site directory too; the whole checkout is checked.
    if os.path.realpath(top) != top or not Path(path).is_relative_to(top):
        return (f"git names {top} as its top directory, which does not hold it (a "
                "core.worktree setting moves the checkout)")
    dirs = _out(path, "rev-parse", "--path-format=absolute", "--absolute-git-dir",
                "--git-common-dir")
    lines = (dirs or "").splitlines()
    if len(lines) != 2:
        return "git cannot name its git dir"
    if lines[0] != lines[1]:
        return (f"it is a worktree (git dir {lines[0]}, common dir {lines[1]}); the "
                "operator's checkout is the repository's own")
    dot = os.path.join(top, ".git")
    try:
        mode = os.lstat(dot).st_mode
    except OSError:
        mode = 0
    if not stat.S_ISDIR(mode):
        return (f"{dot} is not a directory (a gitfile or a link puts the repository's "
                "state outside the checkout)")
    if os.path.realpath(lines[0]) != dot:
        return f"its git dir {lines[0]} is not {dot}"
    head = _out(path, "symbolic-ref", "-q", "HEAD")
    if head != f"refs/heads/{BRANCH}":
        return f"HEAD is {head or 'detached'}, not branch {BRANCH}"
    return _tree(path, lines[1])


def _entries(path: str, *args: str) -> list[str] | str:
    r = _git(path, *args)
    if r.returncode != 0:
        return f"git {args[0]} failed: {r.stderr.strip()}"
    return [e for e in r.stdout.split("\0") if e]


def _local_patterns(common: str, name: str) -> list[str]:
    """The patterns of info/<name> (exclude, attributes); `git init` writes comments only."""
    try:
        text = Path(common, "info", name).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return []
    return [line for line in text.splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


def _tree(path: str, common: str) -> str | None:
    """The whole checkout: every index entry plain (no assume-unchanged, skip-worktree or
    other state that hides an edit), no submodule, no repository-local exclude, and a
    status that sees every untracked file and every submodule."""
    if problem := _programs(path):
        return problem
    tagged = _entries(path, "ls-files", "-v", "-z")
    if isinstance(tagged, str):
        return tagged
    hidden = [e for e in tagged if not e.startswith("H ")]
    if hidden:
        return (f"the index marks {len(hidden)} file(s) so that git status does not see "
                f"edits ({hidden[0][:1]!r} on {hidden[0][2:]}); clear the flag with "
                "git update-index --no-assume-unchanged / --no-skip-worktree")
    staged = _entries(path, "ls-files", "-s", "-z")
    if isinstance(staged, str):
        return staged
    links = [e.split("\t", 1)[-1] for e in staged if e.startswith("160000 ")]
    if links:
        return (f"it holds a submodule ({links[0]}), whose content this check cannot "
                "vouch for")
    if patterns := _local_patterns(common, "exclude"):
        return (f"{common}/info/exclude hides untracked files ({patterns[0]}); use the "
                "tracked .gitignore")
    if patterns := _local_patterns(common, "attributes"):
        return (f"{common}/info/attributes changes how files compare ({patterns[0]}); use "
                "the tracked .gitattributes")
    status = _git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all",
                  "--ignore-submodules=none")
    if status.returncode != 0:
        return f"git status failed: {status.stderr.strip()}"
    changed = [e for e in status.stdout.split("\0") if e]
    if changed:
        return (f"the tree is not clean ({len(changed)} changed or untracked: "
                f"{changed[0].strip()}{', ...' if len(changed) > 1 else ''})")
    return None


def checkout_refusal(path: str | os.PathLike, role: str) -> str | None:
    """Why the `role` checkout (site or product) at `path` may not converge, or None."""
    text = os.fspath(path)
    try:
        problem = _rule(text)
    except _Hung as exc:
        problem = str(exc)
    if problem is None:
        return None
    return f"the {role} checkout {text} is refused: {problem}; {_GUARD}"


def head_commit(path: str | os.PathLike) -> str | None:
    """The checkout's HEAD commit, read the same hermetic way; None outside a checkout or
    when git does not answer in time."""
    try:
        return _out(os.fspath(path), "rev-parse", "--verify", "-q", "HEAD")
    except _Hung:
        return None


def toplevel(path: str | os.PathLike) -> str | None:
    """The checkout's top directory, read the same hermetic way; None as head_commit."""
    try:
        return _out(os.fspath(path), "rev-parse", "--show-toplevel")
    except _Hung:
        return None
