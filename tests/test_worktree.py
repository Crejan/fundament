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


def commit_file(git, wt: Path, name: str, text: str = "x\n", msg: str = "work") -> None:
    (wt / name).write_text(text)
    git(wt, "add", name)
    git(wt, "commit", "-q", "-m", msg)


def test_add_creates_branch_and_path(run_in, git, repo: Path):
    r = run_in(repo, "add", "feature-x")
    assert r.returncode == 0, r.stderr
    path = repo / ".claude" / "worktrees" / "feature-x"
    assert path.is_dir() and r.stdout.strip() == str(path)
    assert git(path, "branch", "--show-current") == "agent/feature-x"


def test_add_branches_from_agent_main(run_in, git, repo: Path):
    commit_file(git, repo, "d.txt", msg="on agent/main")
    assert run_in(repo, "add", "f").returncode == 0
    wt = repo / ".claude" / "worktrees" / "f"
    assert git(wt, "rev-parse", "HEAD") == git(repo, "rev-parse", "agent/main")
    assert git(wt, "rev-parse", "HEAD") != git(repo, "rev-parse", "main")


def test_add_refuses_a_bad_or_reserved_slug(run_in, repo: Path):
    assert run_in(repo, "add", "Feature_X").returncode != 0
    assert run_in(repo, "add", "main").returncode != 0


def test_rm_refuses_unmerged_then_force_deletes(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    commit_file(git, wt, "x.txt")
    r = run_in(repo, "rm", "task")
    assert r.returncode != 0 and "not on agent/main" in r.stderr
    assert run_in(repo, "rm", "task", "--force").returncode == 0
    assert not wt.exists()
    assert "agent/task" not in git(repo, "branch", "--list", "agent/task")


def test_rm_accepts_a_branch_merged_into_agent_main(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    commit_file(git, wt, "x.txt")
    git(repo, "merge", "-q", "--ff-only", "agent/task")
    assert run_in(repo, "rm", "task").returncode == 0


def test_rm_refuses_dirty_without_discard(run_in, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    (wt / "dirty.txt").write_text("x\n")
    r = run_in(repo, "rm", "task")
    assert r.returncode != 0 and "dirty" in r.stderr
    assert run_in(repo, "rm", "task", "--discard").returncode == 0


def test_integrate_refuses_a_dirty_worktree(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    (wt / "dirty.txt").write_text("x\n")
    r = run_in(repo, "integrate", "task")
    assert r.returncode != 0 and "dirty" in r.stderr


def test_integrate_fast_forwards_agent_main_in_the_root_and_prints_the_tip(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    commit_file(git, wt, "t.txt", msg="task theme")
    other = run_in(repo, "add", "other")
    assert other.returncode == 0
    owt = repo / ".claude" / "worktrees" / "other"
    commit_file(git, owt, "o.txt", msg="other theme")
    assert run_in(repo, "integrate", "other").returncode == 0
    r = run_in(repo, "integrate", "task")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().endswith("task theme")
    assert git(repo, "rev-parse", "agent/main") == git(wt, "rev-parse", "HEAD")
    assert git(repo, "branch", "--show-current") == "agent/main"
    assert git(repo, "log", "--format=%s", "-3") == "task theme\nother theme\nfixture"
    assert git(repo, "status", "--porcelain", "--untracked-files=no") == ""
    assert git(repo, "rev-parse", "main") == git(repo, "rev-parse", "HEAD~2")


def test_integrate_conflict_aborts_and_restores_the_branch(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    commit_file(git, wt, "same.txt", "mine\n", "mine")
    assert run_in(repo, "add", "other").returncode == 0
    owt = repo / ".claude" / "worktrees" / "other"
    commit_file(git, owt, "same.txt", "theirs\n", "theirs")
    assert run_in(repo, "integrate", "other").returncode == 0
    tip = git(wt, "rev-parse", "HEAD")
    landed = git(repo, "rev-parse", "agent/main")
    r = run_in(repo, "integrate", "task")
    assert r.returncode != 0 and "conflict" in r.stderr and "same.txt" in r.stderr
    assert git(wt, "rev-parse", "HEAD") == tip
    assert git(wt, "branch", "--show-current") == "agent/task"
    assert git(wt, "status", "--porcelain") == ""
    assert not Path(git(wt, "rev-parse", "--path-format=absolute", "--git-path",
                        "rebase-merge")).exists()
    assert git(repo, "rev-parse", "agent/main") == landed
    assert "hint" not in r.stderr


def test_integrate_and_rm_find_a_worktree_by_its_branch(run_in, git, repo: Path):
    commit_file(git, repo / ".claude" / "worktrees" / "task", "t.txt", msg="task theme")
    assert run_in(repo, "integrate", "task").returncode == 0
    wt = repo / ".claude" / "worktrees" / "agent-0a1b"
    git(repo, "worktree", "add", "-q", str(wt), "-b", "worktree-agent-0a1b", "main")
    git(wt, "switch", "-q", "-c", "agent/x")
    commit_file(git, wt, "x.txt", msg="x theme")
    r = run_in(repo, "integrate", "x")
    assert r.returncode == 0, r.stderr
    assert git(repo, "rev-parse", "agent/main") == git(wt, "rev-parse", "HEAD")
    assert git(repo, "log", "--format=%s", "-2") == "x theme\ntask theme"
    assert run_in(repo, "rm", "x").returncode == 0
    assert not wt.exists()
    assert git(repo, "branch", "--list", "agent/x") == ""
    assert git(repo, "branch", "--list", "worktree-agent-0a1b") != ""
