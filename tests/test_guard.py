import json
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def guard(run_tool):
    def call(command: str, cwd: Path) -> subprocess.CompletedProcess:
        payload = json.dumps({"tool_input": {"command": command}, "cwd": str(cwd)})
        return run_tool("guard.py", stdin=payload)
    return call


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


def test_commit_on_main_in_a_worktree_is_blocked(guard, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    subprocess.run(["git", "-C", str(repo), "switch", "-q", "--detach"], check=True)
    subprocess.run(["git", "-C", str(wt), "switch", "-q", "main"], check=True)
    assert guard("git commit -m x", wt).returncode == 2


def test_worktree_verbs_are_blocked_but_list_passes(guard, repo: Path):
    assert guard("git worktree add ../x", repo).returncode == 2
    assert guard("git worktree remove x", repo).returncode == 2
    assert guard("git worktree list", repo).returncode == 0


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
