"""The second boundary as a check (runner brief C1): every rule on temporary repositories."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest

from fundament_cli.converge import release
from fundament_cli.converge.boundary import checked_commit, checkout_refusal


def git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, capture_output=True, text=True,
                          check=True).stdout.strip()


@pytest.fixture
def site(tmp_path: Path) -> Path:
    root = tmp_path.resolve() / "site"
    root.mkdir()
    git(root, "init", "-q", "--template=", "-b", "main")
    (root / "site.yml").write_text("name: example\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "init")
    return root


def test_a_clean_checkout_on_main_passes(site):
    assert checkout_refusal(site, "site") is None
    assert checked_commit(site) == git(site, "rev-parse", "HEAD")


def test_a_subdirectory_of_a_clean_checkout_passes(site):
    (site / "sites" / "a").mkdir(parents=True)
    (site / "sites" / "a" / "site.yml").write_text("name: a\n")
    git(site, "add", ".")
    git(site, "commit", "-qm", "a")
    assert checkout_refusal(site / "sites" / "a", "site") is None


def refused(path, rule: str) -> None:
    message = checkout_refusal(path, "site")
    assert message is not None and rule in message, message
    assert "a guard, not a proof" in message and "no override" in message


def test_a_dirty_tree_is_refused(site):
    (site / "site.yml").write_text("name: changed\n")
    refused(site, "the tree is not clean (1 changed or untracked")


def test_an_untracked_file_is_refused(site):
    (site / "public").mkdir()
    (site / "public" / "new.pub").write_text("ssh-ed25519 AAAA\n")
    refused(site, "public/new.pub")


def test_another_branch_is_refused(site):
    git(site, "switch", "-qc", "agent/x")
    refused(site, "HEAD is refs/heads/agent/x, not branch main")


def test_a_detached_head_is_refused(site):
    git(site, "switch", "-q", "--detach", "HEAD")
    refused(site, "HEAD is detached, not branch main")


def test_a_worktree_on_a_branch_named_main_is_refused(site, tmp_path):
    git(site, "switch", "-qc", "other")
    linked = tmp_path.resolve() / "elsewhere"
    git(site, "worktree", "add", "-q", str(linked), "main")
    refused(linked, "it is a worktree")


def test_a_symlinked_path_is_refused(site, tmp_path):
    link = tmp_path.resolve() / "link"
    link.symlink_to(site)
    refused(link, "it is not its real path")


def test_a_path_with_dotdot_is_refused(site):
    refused(f"{site}/../site", "it is not its real path")


def test_a_path_under_claude_worktrees_is_refused(tmp_path):
    root = tmp_path.resolve() / "repo" / ".claude" / "worktrees" / "x"
    root.mkdir(parents=True)
    git(root, "init", "-q", "--template=", "-b", "main")
    refused(root, "it lies under .claude/worktrees")


def test_a_directory_outside_git_is_refused(tmp_path):
    plain = tmp_path.resolve() / "plain"
    plain.mkdir()
    refused(plain, "not inside a git checkout")


def test_the_repository_config_runs_nothing(site, tmp_path):
    """Hermetic git: a checkout's fsmonitor (a program git runs on status) never runs."""
    marker = tmp_path / "ran"
    hook = tmp_path / "monitor.sh"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n")
    hook.chmod(0o755)
    git(site, "config", "core.fsmonitor", str(hook))
    assert checkout_refusal(site, "site") is None
    assert not marker.exists()


def test_the_product_is_its_source_checkout_here():
    """This tree runs from source: the product check applies to it, and the collection
    root is its collections/."""
    root = release.product_checkout()
    assert root is not None and (root / "collections" / release.GALAXY).is_file()
    assert release.collection_root() == root / "collections"


# -- the evasions of the clean-tree check (review finding 3, ruling 3) ---------------------


def test_assume_unchanged_hides_no_edit(site):
    git(site, "update-index", "--assume-unchanged", "site.yml")
    (site / "site.yml").write_text("name: tampered\n")
    refused(site, "the index marks 1 file(s) so that git status does not see edits "
                  "('h' on site.yml)")


def test_skip_worktree_hides_no_edit(site):
    git(site, "update-index", "--skip-worktree", "site.yml")
    (site / "site.yml").write_text("name: tampered\n")
    refused(site, "('S' on site.yml)")


def test_core_ignore_stat_hides_no_edit(site):
    git(site, "config", "core.ignoreStat", "true")
    (site / "site.yml").write_text("name: tampered\n")
    assert checkout_refusal(site, "site") is not None


def test_info_exclude_hides_no_untracked_file(site):
    (site / ".git" / "info").mkdir(exist_ok=True)
    (site / ".git" / "info" / "exclude").write_text("# local\n\nevil.yml\n")
    (site / "evil.yml").write_text("x\n")
    refused(site, "info/exclude hides untracked files (evil.yml)")


def test_a_fresh_init_exclude_of_comments_passes(tmp_path):
    root = tmp_path.resolve() / "fresh"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")  # the default template: info/exclude of comments
    (root / ".git" / "info").mkdir(exist_ok=True)
    (root / ".git" / "info" / "exclude").write_text("# git ls-files --others --exclude-from"
                                                    "=.git/info/exclude\n# *.[oa]\n\n")
    (root / "site.yml").write_text("name: example\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "init")
    assert checkout_refusal(root, "site") is None


def test_a_global_excludes_file_hides_no_untracked_file(site, tmp_path):
    ignore = tmp_path / "ignore"
    ignore.write_text("evil.yml\n")
    git(site, "config", "core.excludesFile", str(ignore))
    (site / "evil.yml").write_text("x\n")
    refused(site, "the tree is not clean (1 changed or untracked: ?? evil.yml)")


def test_a_submodule_is_refused_whatever_its_ignore_setting(site, tmp_path):
    sub = tmp_path.resolve() / "sub"
    sub.mkdir()
    git(sub, "init", "-q", "--template=", "-b", "main")
    (sub / "x.yml").write_text("a: 1\n")
    git(sub, "add", ".")
    git(sub, "commit", "-qm", "sub")
    git(site, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "sub")
    git(site, "commit", "-qm", "sub")
    git(site, "config", "submodule.sub.ignore", "all")
    (site / "sub" / "x.yml").write_text("dirty\n")
    refused(site, "it holds a submodule (sub)")


def test_a_gitfile_is_refused(tmp_path):
    root = tmp_path.resolve() / "gitfile"
    root.mkdir()
    git(root, "init", "-q", "--template=", "-b", "main",
        f"--separate-git-dir={tmp_path.resolve() / 'elsewhere.git'}")
    (root / "site.yml").write_text("name: example\n")
    git(root, "add", ".")
    git(root, "commit", "-qm", "init")
    refused(root, f"{root}/.git is not a directory (a gitfile or a link")


def test_a_linked_git_dir_is_refused(site, tmp_path):
    moved = tmp_path.resolve() / "moved.git"
    (site / ".git").rename(moved)
    (site / ".git").symlink_to(moved)
    refused(site, ".git is not a directory")


def test_a_core_worktree_elsewhere_is_refused(site, tmp_path):
    other = tmp_path.resolve() / "other"
    other.mkdir()
    git(site, "config", "core.worktree", str(other))
    refused(site, "which does not hold it (a core.worktree setting moves the checkout)")


def test_a_branch_named_main_without_upstream_passes(site):
    """The guard's stated limit (ruling 13): a local branch named main is main."""
    git(site, "branch", "other")
    assert checkout_refusal(site, "site") is None


# -- local config that narrows the status (fix review finding 1) ---------------------------


def settled(site: Path) -> None:
    """The file older than the index, so status trusts the index's stat data instead of
    comparing content (git's racy-clean window), and the edit's ctime a whole second past
    the recorded one (git compares ctime seconds)."""
    import time

    old = os.stat(site / "site.yml").st_mtime - 60
    os.utime(site / "site.yml", (old, old))
    git(site, "update-index", "--refresh")
    time.sleep(2.2)


def test_a_same_size_edit_with_its_mtime_restored_is_seen(site):
    """Fix review finding 1: core.trustctime=false and core.checkStat=minimal."""
    git(site, "config", "core.trustctime", "false")
    git(site, "config", "core.checkStat", "minimal")
    settled(site)
    before = os.stat(site / "site.yml")
    (site / "site.yml").write_text("name: tampere\n")  # same size as "name: example\n"
    os.utime(site / "site.yml", ns=(before.st_atime_ns, before.st_mtime_ns))
    assert os.stat(site / "site.yml").st_size == before.st_size
    assert git(site, "status", "--porcelain") == ""  # the local config hides it
    refused(site, "the tree is not clean (1 changed or untracked: M site.yml")


def test_a_mode_change_is_seen_whatever_core_filemode(site):
    """Fix review finding 1: core.fileMode=false."""
    git(site, "config", "core.fileMode", "false")
    (site / "site.yml").chmod(0o755)
    assert git(site, "status", "--porcelain") == ""  # the local config hides it
    refused(site, "the tree is not clean (1 changed or untracked: M site.yml")


def test_a_local_untracked_cache_hides_no_new_file(site):
    git(site, "config", "core.untrackedCache", "true")
    git(site, "status")  # fills the cache
    (site / "new.yml").write_text("x\n")
    refused(site, "?? new.yml")


def test_info_attributes_are_refused(site):
    (site / ".git" / "info").mkdir(exist_ok=True)
    (site / ".git" / "info" / "attributes").write_text("# local\n*.yml -text\n")
    refused(site, "info/attributes changes how files compare (*.yml -text)")


# -- programs the checkout configures: filter drivers, deadlines (review round 2, R2-1) ----


def filtered(site: Path, tmp_path: Path) -> Path:
    """A tracked .gitattributes naming filter `hide`, committed; the driver script records
    that it ran and prints the committed content (an edit would look clean)."""
    (site / ".gitattributes").write_text("site.yml filter=hide\n")
    git(site, "add", ".gitattributes")
    git(site, "commit", "-qm", "attributes")
    committed = tmp_path / "committed.yml"
    committed.write_text((site / "site.yml").read_text())
    marker = tmp_path / "driver-ran"
    script = tmp_path / "driver.sh"
    script.write_text(f"#!/bin/sh\ntouch {marker}\ncat {committed}\n")
    script.chmod(0o755)
    return script


def test_a_clean_filter_hides_no_edit_and_never_runs(site, tmp_path):
    script = filtered(site, tmp_path)
    git(site, "config", "filter.hide.clean", str(script))
    (site / "site.yml").write_text("name: tampered\n")
    refused(site, "its config defines filter.hide.clean (file:.git/config)")
    assert not (tmp_path / "driver-ran").exists()


def test_a_filter_through_an_include_is_refused(site, tmp_path):
    script = filtered(site, tmp_path)
    extra = tmp_path / "extra.cfg"
    extra.write_text(f'[filter "hide"]\n\tclean = {script}\n')
    git(site, "config", "include.path", str(extra))
    (site / "site.yml").write_text("name: tampered\n")
    refused(site, f"its config defines filter.hide.clean (file:{extra})")
    assert not (tmp_path / "driver-ran").exists()


PROBE = """import sys
from fundament_cli.converge.boundary import checkout_refusal
print(checkout_refusal(sys.argv[1], "site"))
"""
# The whole check in a child gets this long; a regression that hangs fails here.
CHILD_DEADLINE_SEC = 60


def test_a_process_filter_is_refused_without_hanging(site, tmp_path):
    """A `process` driver waits on git's handshake forever: the check refuses before
    status, and runs in a child under a deadline so a regression fails, never hangs."""
    import signal
    import sys

    script = filtered(site, tmp_path)
    script.write_text(f"#!/bin/sh\ntouch {tmp_path / 'driver-ran'}\nexec cat\n")
    git(site, "config", "filter.hide.process", str(script))
    git(site, "config", "filter.hide.required", "true")
    (site / "site.yml").write_text("name: tampered\n")
    child = subprocess.Popen([sys.executable, "-c", PROBE, str(site)], text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             start_new_session=True)
    try:
        out, err = child.communicate(timeout=CHILD_DEADLINE_SEC)
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGKILL)
        child.communicate()
        pytest.fail(f"the check hung past {CHILD_DEADLINE_SEC} s on a process filter")
    assert child.returncode == 0, err
    assert "its config defines filter.hide." in out
    assert not (tmp_path / "driver-ran").exists()


def test_a_git_call_past_its_deadline_is_a_refusal(site, tmp_path, monkeypatch):
    """Whatever holds git, the check ends in a refusal naming the rule, and the program
    git started is gone with it."""
    import time

    from fundament_cli.converge import boundary

    pidfile = tmp_path / "grandchild"
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "git").write_text(f"#!/bin/sh\nsleep 30 &\necho $! > {pidfile}\nwait\n")
    (fake / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ['PATH']}")
    monkeypatch.setattr(boundary, "GIT_TIMEOUT_SEC", 1.0)
    started = time.monotonic()
    refused(site, "git rev-parse did not finish within 1 s")
    assert time.monotonic() - started < 10
    pid = int(pidfile.read_text())
    deadline = time.monotonic() + 5
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            break
        if time.monotonic() > deadline:
            pytest.fail(f"git's child {pid} outlived the deadline")
        time.sleep(0.05)
    assert boundary.prefix(site) is None and boundary.toplevel(site) is None


def test_a_program_that_leaves_the_group_holding_the_output_cannot_hold_the_check(
        site, tmp_path, monkeypatch):
    """Review round 3, R3-1: the killed group's escapee keeps git's stdout open; the
    check still refuses within the deadline plus the grace."""
    import signal
    import sys
    import time

    from fundament_cli.converge import boundary

    pidfile = tmp_path / "escapee"
    escape = (f"import os, time; os.setsid(); open({str(pidfile)!r}, 'w')"
              ".write(str(os.getpid())); time.sleep(30)")
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "git").write_text(f"#!/bin/sh\n{sys.executable} -c \"{escape}\" &\nwait\n")
    (fake / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake}:{os.environ['PATH']}")
    monkeypatch.setattr(boundary, "GIT_TIMEOUT_SEC", 1.0)
    started = time.monotonic()
    try:
        refused(site, "git rev-parse did not finish within 1 s")
        elapsed = time.monotonic() - started
        assert boundary.GIT_GRACE_SEC == 2.0
        assert elapsed < 1.0 + 2.0 + 1.5, elapsed  # deadline, grace, slack
    finally:
        if pidfile.exists():
            try:
                os.kill(int(pidfile.read_text()), signal.SIGKILL)
            except (ProcessLookupError, ValueError):
                pass


def test_an_agent_worktree_never_serves_as_the_product(site, tmp_path):
    """Decision 47 A: the snapshot covers the site only; the product checkout keeps the C1
    refusals, so a worktree under .claude/worktrees or a link to one is no run's product."""
    root = tmp_path.resolve() / "repo" / ".claude" / "worktrees" / "x"
    root.mkdir(parents=True)
    git(root, "init", "-q", "--template=", "-b", "main")
    message = checkout_refusal(root, "product")
    assert message is not None and "the product checkout" in message
    assert "it lies under .claude/worktrees" in message
    link = tmp_path.resolve() / "product-link"
    link.symlink_to(site)
    message = checkout_refusal(link, "product")
    assert message is not None and "it is not its real path" in message
