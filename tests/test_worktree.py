import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def run_in(root: Path):
    """worktree.py locates its repository from its own path, so copy it in."""
    def call(repo: Path, *args: str) -> subprocess.CompletedProcess:
        tools = repo / "tools"
        tools.mkdir(exist_ok=True)
        shutil.copy(root / "tools" / "worktree.py", tools / "worktree.py")
        return subprocess.run(["python3", "-B", str(tools / "worktree.py"), *args],
                              capture_output=True, text=True, check=False)
    return call


def test_add_creates_branch_and_path(run_in, git, repo: Path):
    r = run_in(repo, "add", "feature-x")
    assert r.returncode == 0, r.stderr
    path = repo / ".claude" / "worktrees" / "feature-x"
    assert path.is_dir() and r.stdout.strip() == str(path)
    assert git(path, "branch", "--show-current") == "agent/feature-x"


def test_add_refuses_a_bad_slug(run_in, repo: Path):
    assert run_in(repo, "add", "Feature_X").returncode != 0


def test_rm_refuses_unmerged_then_force_deletes(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    (wt / "x.txt").write_text("x\n")
    git(wt, "add", "x.txt")
    git(wt, "commit", "-q", "-m", "work")
    r = run_in(repo, "rm", "task")
    assert r.returncode != 0 and "not on main" in r.stderr
    assert run_in(repo, "rm", "task", "--force").returncode == 0
    assert not wt.exists()
    assert "agent/task" not in git(repo, "branch", "--list", "agent/task")


def test_rm_accepts_a_squash_merged_branch(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    (wt / "x.txt").write_text("x\n")
    git(wt, "add", "x.txt")
    git(wt, "commit", "-q", "-m", "work")
    git(repo, "merge", "-q", "--squash", "agent/task")
    git(repo, "commit", "-q", "-m", "squashed")
    assert run_in(repo, "rm", "task").returncode == 0


def test_rm_refuses_dirty_without_discard(run_in, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    (wt / "dirty.txt").write_text("x\n")
    r = run_in(repo, "rm", "task")
    assert r.returncode != 0 and "dirty" in r.stderr
    assert run_in(repo, "rm", "task", "--discard").returncode == 0
