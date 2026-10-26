import shutil
import subprocess
from pathlib import Path

from conftest import ROOT, git


def run_in(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """worktree.py locates its repository from its own path, so copy it in."""
    tools = repo / "tools"
    tools.mkdir(exist_ok=True)
    shutil.copy(ROOT / "tools" / "worktree.py", tools / "worktree.py")
    return subprocess.run(["python3", "-B", str(tools / "worktree.py"), *args],
                          capture_output=True, text=True, check=False)


def test_add_creates_branch_and_path(repo: Path):
    r = run_in(repo, "add", "feature-x")
    assert r.returncode == 0, r.stderr
    path = repo / ".claude" / "worktrees" / "feature-x"
    assert path.is_dir() and r.stdout.strip() == str(path)
    assert git(path, "branch", "--show-current") == "agent/feature-x"


def test_add_refuses_a_bad_slug(repo: Path):
    assert run_in(repo, "add", "Feature_X").returncode != 0


def test_rm_refuses_unmerged_then_force_deletes(repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    (wt / "x.txt").write_text("x\n")
    git(wt, "add", "x.txt")
    git(wt, "commit", "-q", "-m", "work")
    r = run_in(repo, "rm", "task")
    assert r.returncode != 0 and "not on main" in r.stderr
    assert run_in(repo, "rm", "task", "--force").returncode == 0
    assert not wt.exists()
    assert "agent/task" not in git(repo, "branch", "--list", "agent/task")


def test_rm_accepts_a_squash_merged_branch(repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    (wt / "x.txt").write_text("x\n")
    git(wt, "add", "x.txt")
    git(wt, "commit", "-q", "-m", "work")
    git(repo, "merge", "-q", "--squash", "agent/task")
    git(repo, "commit", "-q", "-m", "squashed")
    assert run_in(repo, "rm", "task").returncode == 0


def test_rm_refuses_dirty_without_discard(repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    (wt / "dirty.txt").write_text("x\n")
    r = run_in(repo, "rm", "task")
    assert r.returncode != 0 and "dirty" in r.stderr
    assert run_in(repo, "rm", "task", "--discard").returncode == 0
