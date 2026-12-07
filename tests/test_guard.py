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


@pytest.mark.parametrize("command", [
    "git commit -n -m x", "git commit -nm x", "git commit -anm x", "git commit -qan -mx",
    "git commit -m x -n", "git -C . commit -n", "git commit --no-veri -m x",
    "git commit -m 'one; two' -n", 'git commit -m "one\ntwo" --no-verify',
    "git commit -m 'one && two' -an", "git commit \\\n  -n -m x",
    "git am -n x.patch", "git am -3n x.patch", "git am --no-v x.patch",
    "git merge --no-verify agent/main", "git pull --no-verify", "git rebase --no-verify x",
    "git -c core.hooksPath=/dev/null commit -m x", "git -c CORE.HOOKSPATH= merge x",
    "git -c core.hooksPath=/dev/null cherry-pick abc",
    "git -c core.hooksPath=/dev/null revert HEAD",
    "git -c include.path=/x commit -m x", "git -c includeIf.gitdir:/.path=/x am x.patch",
    "git --config-env=core.hooksPath=V commit -m x",
    "git --config-env core.hooksPath=V commit -m x",
    "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/x git commit -m x",
    "GIT_CONFIG_PARAMETERS=\"'core.hooksPath=/x'\" git commit -m x",
    "env GIT_CONFIG_GLOBAL=/x git merge x", "env -u HOME git commit -n",
    "export GIT_CONFIG_SYSTEM=/x && git commit -m x",
    "git config core.hooksPath /dev/null", "git config set core.hooksPath /x",
    "git config --unset core.hooksPath",
    "cat > f <<EOF\nit's\nEOF\ngit commit -n -m x",
])
def test_the_guard_refuses_every_spelling_that_skips_the_commit_hooks(
        guard, repo: Path, command: str):
    wt = repo / ".claude" / "worktrees" / "task"
    for city in ("", "ws-1"):
        r = guard(command, wt, city=city)
        assert r.returncode == 2 and "skips the hooks" in r.stderr, command


@pytest.mark.parametrize("command", [
    # -n is something else here.
    "git push -n origin agent/task", "git merge -n agent/main", "git pull -n",
    "git rebase -n agent/main", "git cherry-pick -n abc", "git revert -n HEAD",
    "git log -n 3", "git merge --no-verify-signatures x",
    # An n that is a value or text, not a flag.
    "git commit -uno -m x", "git commit -mn", "git commit -m -n", "git commit -F -n",
    "git commit -m 'fix' -m '- not yet'", "git commit --message '-n is refused'",
    "git commit -m 'refuse -n; and more'", "git commit -m x -- -n",
    "git am -p1 x.patch", "git commit -m x 2>&1 | tail -n 3",
    # Settings and variables that leave the hooks alone, and reading the path.
    "git -c user.name=x commit -m x", "git -c core.hooksPath=/dev/null log",
    "GIT_CONFIG_GLOBAL=/dev/null git log", "git config core.hooksPath",
    "git config --get core.hooksPath", "git config user.name x",
])
def test_a_command_that_keeps_the_hooks_passes(guard, repo: Path, command: str):
    wt = repo / ".claude" / "worktrees" / "task"
    r = guard(command, wt, city="ws-1")
    assert r.returncode == 0, (command, r.stderr)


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


@pytest.mark.parametrize("city", ["", "ws-1"])
def test_the_guard_refuses_a_pull_in_the_root_checkout_and_on_main(
        guard, repo: Path, on_main: Path, city: str):
    wt = repo / ".claude" / "worktrees" / "task"
    for command in ("git pull", "git pull --rebase", "git pull --ff-only",
                    "git pull origin agent/main", "git pull origin agent/main:agent/main"):
        for cwd in (repo, on_main):
            assert guard(command, cwd, city=city).returncode == 2, (command, cwd)
        assert guard(f"git -C {repo} {command[4:]}", wt, city=city).returncode == 2, command
        assert guard(f"git -C {on_main} {command[4:]}", wt, city=city).returncode == 2, command
        assert guard(command, wt, city=city).returncode == 0, command


@pytest.mark.parametrize("city", ["", "ws-1"])
def test_root_checkout_stays_closed(guard, repo: Path, city: str):
    for command in ("git merge agent/task", "git merge --ff-only agent/task",
                    "git rebase agent/task", "git reset --hard", "git cherry-pick abc",
                    "git switch main", "git checkout -b x", "git branch -d agent/task",
                    "git branch --delete agent/task", "git branch --move agent/task x",
                    "git branch -f agent/task HEAD", "git branch -C agent/task x",
                    "git update-ref HEAD abc", "git update-ref refs/heads/agent/main abc",
                    "git symbolic-ref HEAD refs/heads/agent/task",
                    "git fetch . agent/task:other", "git filter-branch"):
        assert guard(command, repo, city=city).returncode == 2, command
    for command in ("git symbolic-ref --short HEAD", "git fetch origin",
                    "git fetch origin +refs/heads/agent/main:refs/remotes/origin/agent/main"):
        assert guard(command, repo, city=city).returncode == 0, command


def test_main_ref_is_protected_from_anywhere(guard, repo: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    for command in ("git update-ref refs/heads/main abc", "git branch -f main abc",
                    "git branch -D main", "git branch -m main old",
                    "git branch -qf main abc", "git branch -m -f other main",
                    "git branch -C other main", "git checkout -B main abc",
                    "git checkout -Bmain abc", "git switch -C main abc",
                    "git switch --force-create=main abc", "git worktree add -B main ../x",
                    "git fetch . agent/task:main", "git pull . agent/task:main",
                    "git fetch origin +refs/heads/*:refs/heads/*",
                    "git update-ref --stdin"):
        for city in ("", "ws-1"):
            assert guard(command, wt, city=city).returncode == 2, command
    for command in ("git branch -f other main", "git branch -D other",
                    "git branch -C main other", "git checkout -B other main",
                    "git update-ref refs/heads/other abc", "git fetch . main:other"):
        assert guard(command, wt).returncode == 0, command


def test_a_city_session_pushes_branches_and_never_onto_main(guard, repo: Path,
                                                            on_main: Path):
    wt = repo / ".claude" / "worktrees" / "task"
    for command in ("git push . agent/task:main", "git push origin HEAD:refs/heads/main",
                    "git push origin main 2>&1", "git push origin --delete main",
                    "git push origin :main", "git push --mirror origin"):
        assert guard(command, wt, city="ws-1").returncode == 2, command
    for command in ("git push", "git push origin HEAD 2>&1"):
        assert guard(command, on_main, city="ws-1").returncode == 2, command
    # What the polecat's and the refinery's formulas push.
    for command in ("git push", "git push origin HEAD 2>&1", "git push origin HEAD:agent/main",
                    "git push origin HEAD:agent/task --force-with-lease",
                    "git push origin --delete agent/task"):
        assert guard(command, wt, city="ws-1").returncode == 0, command


@pytest.fixture
def operators_refs(repo: Path) -> Path:
    """A task worktree beside a tag `v1`, a local `wip/here` and a remote's `wip/far`."""
    for args in (("tag", "v1"), ("branch", "wip/here"),
                 ("update-ref", "refs/remotes/origin/wip/far", "HEAD")):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    return repo / ".claude" / "worktrees" / "task"


@pytest.mark.parametrize("command", [
    # Tags.
    "git tag v2", "git tag -a -m x v2", "git tag -f v1 HEAD", "git tag -d v1",
    "git tag --delete v1", "git tag --sort=refname v2", "git tag -i v2",
    "git update-ref refs/tags/v2 HEAD", "git update-ref -d refs/tags/v1",
    "git symbolic-ref refs/tags/v2 refs/heads/agent/task",
    "git fetch . HEAD:refs/tags/v2", "git fetch . HEAD:tags/v2",
    "git fetch --prune --prune-tags origin", "git fetch -pP origin",
    "git push origin v1", "git push origin tag v2", "git push --tags origin",
    "git push --follow-tags origin HEAD", "git push origin v1:v2",
    "git push origin HEAD:v1", "git push origin --delete v1", "git push origin :v1",
    "git push origin HEAD:refs/tags/v2", "git push origin 'refs/tags/*'",
    # Release branches.
    "git branch release/1.0", "git branch release-1.0 HEAD", "git branch release",
    "git branch -D release/1.0", "git branch -m agent/task release/1.0",
    "git branch -c agent/task release-1", "git switch -c release/1.0",
    "git switch --create=release-1", "git checkout -b release/1.0",
    "git checkout -qBrelease-1", "git checkout --orphan release/2",
    "git worktree add -b release/1.0 ../x", "git worktree add ../release-1.0",
    "git push origin HEAD:release/1.0", "git push origin --delete release-1.0",
    "git fetch . HEAD:release/1.0",
    # wip/*.
    "git branch wip/new", "git branch -t wip/new origin/agent/main",
    "git branch --format=x wip/new", "git branch -f wip/here HEAD", "git branch -d wip/here",
    "git switch wip/far", "git checkout wip/far", "git checkout -t origin/wip/far",
    "git switch --track origin/wip/far", "git worktree add ../x wip/far",
    "git checkout -qt origin/wip/far", "git switch --crea wip/new",
    "git fetch --prune --prune-tag origin",
    "git stash branch wip/new", "git rebase agent/main wip/here",
    "git rebase --onto agent/main agent/task wip/here",
    "git update-ref refs/heads/wip/here HEAD",
    "git symbolic-ref HEAD refs/heads/wip/here",
    "git pull . agent/task:wip/here", "git fetch origin '+refs/heads/*:refs/heads/*'",
    "git push origin wip/here", "git push -u origin HEAD:wip/new",
    "git push origin +refs/heads/wip/here", "git push origin :wip/far",
    # main, where a command names the branch it creates or moves.
    "git rebase agent/main main", "git branch main origin/main", "git checkout -b main",
    "git switch -c main", "git worktree add -b main ../x", "git checkout -t origin/main",
    "git stash branch main",
])
def test_in_a_city_session_the_guard_refuses_the_operators_refs(
        guard, operators_refs: Path, command: str):
    r = guard(command, operators_refs, city="ws-1")
    assert r.returncode == 2 and "are the operator's; no agent" in r.stderr, command
    assert "are the operator's; no agent" not in guard(command, operators_refs).stderr


@pytest.mark.parametrize("command", [
    "git commit -m x", "git merge agent/main", "git rebase agent/main", "git reset --hard",
    "git cherry-pick abc", "git update-ref HEAD abc", "git push", "git push origin HEAD",
    "git push origin @",
])
def test_in_a_city_session_an_operators_branch_that_is_checked_out_does_not_move(
        guard, operators_refs: Path, command: str):
    subprocess.run(["git", "-C", str(operators_refs), "switch", "-q", "wip/here"], check=True)
    r = guard(command, operators_refs, city="ws-1")
    assert r.returncode == 2 and "are the operator's; no agent" in r.stderr, command
    assert "are the operator's; no agent" not in guard(command, operators_refs).stderr


def test_in_a_city_session_the_operators_refs_are_still_read(guard, operators_refs: Path):
    for command in (
            "git tag", "git tag -l 'v*'", "git tag -ln5 'v*'", "git tag -n1 v1",
            "git tag -v v1", "git tag --contains HEAD", "git tag --points-at HEAD",
            "git tag --sort refname", "git branch --list 'wip/*'", "git branch -a",
            "git branch --contains HEAD 'wip/*'", "git branch -u origin/agent/main wip/here",
            "git branch mine wip/here", "git branch -dr origin/wip/far",
            "git log wip/here v1", "git switch wip/here", "git checkout v1",
            "git checkout origin/wip/far", "git checkout release-notes.md",
            "git switch -c mine v1", "git rebase wip/here", "git rebase --onto v1 agent/main",
            "git merge v1", "git worktree add ../x v1", "git worktree add --detach ../release-1",
            "git fetch --tags origin", "git fetch origin tag v1",
            "git fetch --prune origin", "git push origin v1^{commit}:refs/heads/mine",
            "git push origin HEAD", "git push -u origin agent/releases",
            "git update-ref refs/heads/mine refs/tags/v1", "git symbolic-ref --short HEAD"):
        r = guard(command, operators_refs, city="ws-1")
        assert r.returncode == 0, (command, r.stderr)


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
