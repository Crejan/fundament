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


# -- the evasions of the clean-tree check ---------------------


# -- local config that narrows the status ---------------------------


# -- programs the checkout configures: filter drivers, deadlines ----


def test_an_agent_worktree_never_serves_as_the_product(site, tmp_path):
    """The snapshot covers the site only; the product checkout keeps the C1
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
