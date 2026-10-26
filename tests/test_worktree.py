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


def with_makefile(git, wt: Path, check_body: str) -> None:
    """A fixture Makefile whose check target runs the given recipe, committed."""
    commit_file(git, wt, "Makefile", f"check:\n\t{check_body}\n", "makefile")


def test_add_creates_branch_and_path(run_in, git, repo: Path):
    r = run_in(repo, "add", "feature-x")
    assert r.returncode == 0, r.stderr
    path = repo / ".claude" / "worktrees" / "feature-x"
    assert path.is_dir() and r.stdout.strip() == str(path)
    assert git(path, "branch", "--show-current") == "agent/feature-x"


def test_add_branches_from_develop(run_in, git, repo: Path):
    git(repo, "worktree", "remove", "--force", str(repo / ".claude/worktrees/task"))
    git(repo, "branch", "-D", "agent/task")
    dev_wt = repo / ".claude" / "worktrees" / "d"
    git(repo, "worktree", "add", "-q", str(dev_wt), "develop")
    commit_file(git, dev_wt, "d.txt", msg="on develop")
    git(repo, "worktree", "remove", "--force", str(dev_wt))
    assert run_in(repo, "add", "f").returncode == 0
    wt = repo / ".claude" / "worktrees" / "f"
    assert git(wt, "rev-parse", "HEAD") == git(repo, "rev-parse", "develop")
    assert git(wt, "rev-parse", "HEAD") != git(repo, "rev-parse", "main")


def test_add_creates_develop_when_missing(run_in, git, repo: Path):
    git(repo, "worktree", "remove", "--force", str(repo / ".claude/worktrees/task"))
    git(repo, "branch", "-D", "agent/task", "develop")
    r = run_in(repo, "add", "f")
    assert r.returncode == 0, r.stderr
    assert "develop" in r.stderr and len(r.stderr.strip().splitlines()) == 1
    assert git(repo, "rev-parse", "develop") == git(repo, "rev-parse", "main")


def test_add_base_overrides(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    commit_file(git, wt, "t.txt")
    assert run_in(repo, "add", "stacked", "--base", "agent/task").returncode == 0
    stacked = repo / ".claude" / "worktrees" / "stacked"
    assert git(stacked, "rev-parse", "HEAD") == git(wt, "rev-parse", "HEAD")


def test_add_refuses_a_bad_slug(run_in, repo: Path):
    assert run_in(repo, "add", "Feature_X").returncode != 0


def test_develop_slug_is_reserved(run_in, repo: Path):
    for cmd in ("add", "rm", "integrate"):
        r = run_in(repo, cmd, "develop")
        assert r.returncode != 0 and "reserved" in r.stderr


def test_rm_refuses_unmerged_then_force_deletes(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    commit_file(git, wt, "x.txt")
    r = run_in(repo, "rm", "task")
    assert r.returncode != 0 and "not on develop" in r.stderr
    assert run_in(repo, "rm", "task", "--force").returncode == 0
    assert not wt.exists()
    assert "agent/task" not in git(repo, "branch", "--list", "agent/task")


def test_rm_ignores_a_merge_into_main_only(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    commit_file(git, wt, "x.txt")
    git(repo, "merge", "-q", "--squash", "agent/task")
    git(repo, "commit", "-q", "-m", "squashed")
    assert run_in(repo, "rm", "task").returncode != 0


def test_rm_accepts_a_branch_merged_into_develop(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    commit_file(git, wt, "x.txt")
    dev = repo / ".claude" / "worktrees" / "develop"
    git(repo, "worktree", "add", "-q", str(dev), "develop")
    git(dev, "merge", "-q", "--ff-only", "agent/task")
    assert run_in(repo, "rm", "task").returncode == 0


def test_rm_accepts_a_squash_merged_branch(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    commit_file(git, wt, "x.txt")
    dev = repo / ".claude" / "worktrees" / "develop"
    git(repo, "worktree", "add", "-q", str(dev), "develop")
    git(dev, "merge", "-q", "--squash", "agent/task")
    git(dev, "commit", "-q", "-m", "squashed")
    assert run_in(repo, "rm", "task").returncode == 0


def test_rm_refuses_dirty_without_discard(run_in, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    (wt / "dirty.txt").write_text("x\n")
    r = run_in(repo, "rm", "task")
    assert r.returncode != 0 and "dirty" in r.stderr
    assert run_in(repo, "rm", "task", "--discard").returncode == 0


def test_integrate_refuses_a_dirty_worktree(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    with_makefile(git, wt, "@echo ok")
    (wt / "dirty.txt").write_text("x\n")
    r = run_in(repo, "integrate", "task")
    assert r.returncode != 0 and "dirty" in r.stderr


def test_integrate_refuses_when_check_fails(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    with_makefile(git, wt, "@echo lint-broke; exit 1")
    tip = git(wt, "rev-parse", "HEAD")
    r = run_in(repo, "integrate", "task")
    assert r.returncode != 0 and "lint-broke" in r.stderr and "stays rebased" in r.stderr
    assert git(repo, "rev-parse", "develop") == git(repo, "rev-parse", "main")
    assert git(wt, "rev-parse", "HEAD") == tip


def test_integrate_fast_forwards_develop_and_prints_the_tip(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    with_makefile(git, wt, "@echo ok")
    other = run_in(repo, "add", "other")
    assert other.returncode == 0
    owt = repo / ".claude" / "worktrees" / "other"
    commit_file(git, owt, "o.txt", msg="other theme")
    assert run_in(repo, "integrate", "other").returncode == 0
    r = run_in(repo, "integrate", "task")
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().endswith("makefile")
    assert git(repo, "rev-parse", "develop") == git(wt, "rev-parse", "HEAD")
    dev = repo / ".claude" / "worktrees" / "develop"
    assert git(dev, "branch", "--show-current") == "develop"
    assert git(dev, "log", "--format=%s", "-3") == "makefile\nother theme\nfixture"
    assert git(repo, "branch", "--show-current") == "main"
    assert git(repo, "rev-parse", "main") == git(dev, "rev-parse", "HEAD~2")


def test_integrate_conflict_aborts_and_restores_the_branch(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    with_makefile(git, wt, "@echo ok")
    commit_file(git, wt, "same.txt", "mine\n", "mine")
    assert run_in(repo, "add", "other").returncode == 0
    owt = repo / ".claude" / "worktrees" / "other"
    commit_file(git, owt, "same.txt", "theirs\n", "theirs")
    assert run_in(repo, "integrate", "other").returncode == 0
    tip = git(wt, "rev-parse", "HEAD")
    develop = git(repo, "rev-parse", "develop")
    r = run_in(repo, "integrate", "task")
    assert r.returncode != 0 and "conflict" in r.stderr and "same.txt" in r.stderr
    assert git(wt, "rev-parse", "HEAD") == tip
    assert git(wt, "branch", "--show-current") == "agent/task"
    assert git(wt, "status", "--porcelain") == ""
    assert not Path(git(wt, "rev-parse", "--path-format=absolute", "--git-path",
                        "rebase-merge")).exists()
    assert git(repo, "rev-parse", "develop") == develop
    assert "hint" not in r.stderr


def test_integrate_checks_the_rebased_tree(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    with_makefile(git, wt, "@test ! -f forbidden.txt")
    assert run_in(repo, "add", "other").returncode == 0
    owt = repo / ".claude" / "worktrees" / "other"
    commit_file(git, owt, "forbidden.txt", msg="forbidden")
    assert run_in(repo, "integrate", "other").returncode == 0
    develop = git(repo, "rev-parse", "develop")
    r = run_in(repo, "integrate", "task")
    assert r.returncode != 0 and "after the rebase" in r.stderr
    assert git(repo, "rev-parse", "develop") == develop
    assert git(wt, "merge-base", "--is-ancestor", "develop", "HEAD") == ""


def test_integrate_refuses_a_develop_worktree_on_another_branch(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    with_makefile(git, wt, "@echo ok")
    assert run_in(repo, "integrate", "task").returncode == 0
    dev = repo / ".claude" / "worktrees" / "develop"
    git(dev, "switch", "-q", "-c", "stray")
    commit_file(git, wt, "more.txt", msg="more")
    r = run_in(repo, "integrate", "task")
    assert r.returncode != 0 and "not on branch develop" in r.stderr


def test_integrate_reports_a_refused_rebase_not_a_conflict(run_in, git, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    with_makefile(git, wt, "@echo ok")
    assert run_in(repo, "add", "other").returncode == 0
    owt = repo / ".claude" / "worktrees" / "other"
    commit_file(git, owt, "o.txt", msg="other theme")
    assert run_in(repo, "integrate", "other").returncode == 0
    (repo / ".git" / "worktrees" / "task" / "index.lock").write_text("")
    r = run_in(repo, "integrate", "task")
    assert r.returncode != 0 and "conflict" not in r.stderr
