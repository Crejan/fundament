import json
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def guard(run_tool):
    def call(command: str, cwd: Path, city: str = "") -> subprocess.CompletedProcess:
        payload = json.dumps({"tool_input": {"command": command}, "cwd": str(cwd)})
        return run_tool("guard.py", stdin=payload, env={"GC_SESSION_ID": city})
    return call


@pytest.fixture
def on_main(repo: Path) -> Path:
    """A linked worktree with main checked out (the root is detached)."""
    subprocess.run(["git", "-C", str(repo), "switch", "-q", "--detach"], check=True)
    wt = repo / ".claude" / "worktrees" / "m"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", str(wt), "main"],
                   check=True)
    return wt


def test_push_is_blocked_everywhere(guard, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    for cwd in (repo, wt):
        r = guard("git push origin HEAD", cwd)
        assert r.returncode == 2 and "push" in r.stderr


def test_no_verify_is_blocked(guard, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    r = guard("git commit --no-verify -m x", wt)
    assert r.returncode == 2 and "no-verify" in r.stderr


def test_commit_in_root_is_blocked_and_in_worktree_allowed(guard, repo: Path):
    assert guard("git commit -m x", repo).returncode == 2
    wt = repo / ".claude" / "worktrees" / "task"
    assert guard("git commit -m x", wt).returncode == 0


def test_dash_c_resolves_the_target_repo(guard, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    assert guard(f"git -C {wt} commit -m x", repo).returncode == 0
    assert guard(f"git -C {repo} commit -m x", wt).returncode == 2
    assert guard(f"git -C {repo} switch -c other", wt).returncode == 2


def test_commit_on_main_in_a_worktree_is_blocked(guard, on_main: Path):
    assert guard("git commit -m x", on_main).returncode == 2


def test_worktree_verbs_are_blocked_but_list_passes(guard, repo: Path):
    assert guard("git worktree add ../x", repo).returncode == 2
    assert guard("git worktree remove x", repo).returncode == 2
    assert guard("git worktree list", repo).returncode == 0


def test_a_city_session_pushes_and_changes_worktrees_and_nothing_more(guard, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    for cmd in ("git push origin HEAD", "git worktree add ../x", "git worktree remove x"):
        assert guard(cmd, wt, city="ws-1").returncode == 0, cmd
    assert guard("git commit --no-verify -m x", wt, city="ws-1").returncode == 2
    assert guard("git commit -m x", repo, city="ws-1").returncode == 2
    assert guard("git update-ref refs/heads/main HEAD", wt, city="ws-1").returncode == 2


def test_compound_commands_are_inspected_per_segment(guard, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    assert guard("git status && git push", wt).returncode == 2
    assert guard("git status | head -5; git log --oneline", wt).returncode == 0


def test_read_only_git_and_non_git_pass(guard, repo: Path):
    for cmd in ("git status", "git log --oneline -5", "git diff main...HEAD",
                "make check", "ls -la", "git -C . branch --show-current"):
        assert guard(cmd, repo).returncode == 0, cmd


def test_unreadable_payload_passes(run_tool):
    assert run_tool("guard.py", stdin="not json").returncode == 0


@pytest.mark.parametrize("command", [
    "git commit -m x", "git merge agent/task", "git rebase agent/main",
    "git reset --hard HEAD~1", "git cherry-pick abc", "git switch agent/main",
    "git switch -c other", "git checkout agent/main", "git checkout -b other",
    "git checkout agent/task", "git revert HEAD", "git am x.patch",
    "git checkout agent/main --", "git checkout --detach",
    "git switch --detach",
])
def test_main_is_protected_in_a_linked_worktree(guard, on_main: Path, command: str):
    assert guard(command, on_main).returncode == 2, command


def test_agent_branch_verbs_pass(guard, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    for command in ("git merge agent/main", "git rebase agent/main", "git reset --hard HEAD",
                    "git cherry-pick abc", "git switch -c other", "git checkout agent/main"):
        assert guard(command, wt).returncode == 0, command


def test_root_checkout_stays_closed(guard, repo: Path):
    for command in ("git merge agent/task", "git rebase agent/task", "git reset --hard",
                    "git cherry-pick abc", "git switch main", "git checkout -b x"):
        assert guard(command, repo).returncode == 2, command


def test_root_on_agent_main_admits_only_the_landing_fast_forward(guard, git, repo: Path):
    assert guard("git merge --ff-only agent/task", repo).returncode == 0
    for command in ("git merge agent/task", "git commit -m x",
                    "git merge --ff-only main", "git merge --ff-only agent/task agent/x"):
        assert guard(command, repo).returncode == 2, command
    git(repo, "switch", "-q", "--detach")
    assert guard("git merge --ff-only agent/task", repo).returncode == 2


def test_main_ref_is_protected_from_anywhere(guard, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    for command in ("git update-ref refs/heads/main abc", "git branch -f main abc",
                    "git branch -D main", "git branch -m main old"):
        assert guard(command, wt).returncode == 2, command
    for command in ("git branch -f other main", "git branch -D other",
                    "git update-ref refs/heads/other abc"):
        assert guard(command, wt).returncode == 0, command


def test_cd_prefix_env_and_newlines_are_followed(guard, repo: Path, on_main: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    assert guard(f"cd {on_main} && git commit -m x", wt).returncode == 2
    assert guard(f"cd {repo} && git commit -m x", wt).returncode == 2
    assert guard(f"cd {on_main}\ngit commit -m x", wt).returncode == 2
    assert guard("GIT_AUTHOR_NAME=x git commit -m x", on_main).returncode == 2
    assert guard("env FOO=1 git commit -m x", on_main).returncode == 2
    assert guard(f"cd {wt} && git commit -m x", on_main).returncode == 0


def test_head_moves_on_main_are_refused(guard, repo: Path, on_main: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    assert guard("git update-ref HEAD abc", on_main).returncode == 2
    assert guard("git symbolic-ref HEAD refs/heads/other", on_main).returncode == 2
    assert guard("git update-ref HEAD abc", wt).returncode == 0


@pytest.fixture(params=["missing", "failing"])
def dead_git(request, tmp_path: Path) -> dict:
    """The environment of a guard whose git gives no answer: not on the PATH, or
    exiting with an error. The guard itself runs for real."""
    bin_dir = tmp_path / "dead-git-bin"
    bin_dir.mkdir()
    if request.param == "failing":
        stub = bin_dir / "git"
        stub.write_text("#!/bin/sh\necho 'fatal: stub' >&2\nexit 128\n")
        stub.chmod(0o755)
    return {"PATH": str(bin_dir)}


@pytest.mark.parametrize("command", [
    "git am x.patch", "git commit -m x", "git switch -c other",
    "git branch -D other", "git update-ref HEAD abc",
])
def test_a_guard_that_gets_no_answer_from_git_blocks(run_tool, repo: Path, dead_git: dict,
                                                     command: str):
    payload = json.dumps({"tool_input": {"command": command}, "cwd": str(repo)})
    r = run_tool("guard.py", stdin=payload, env={"GC_SESSION_ID": "", **dead_git})
    assert r.returncode == 2 and "could not ask git" in r.stderr, command


def test_a_command_that_needs_no_answer_from_git_passes_without_it(run_tool, repo: Path,
                                                                   dead_git: dict):
    for command in ("git status", "git log --oneline", "git worktree list", "make check"):
        payload = json.dumps({"tool_input": {"command": command}, "cwd": str(repo)})
        r = run_tool("guard.py", stdin=payload, env={"GC_SESSION_ID": "", **dead_git})
        assert r.returncode == 0, command
