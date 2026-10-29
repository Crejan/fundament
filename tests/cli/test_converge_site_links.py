"""Decision 48, ruling 5, and decision 49 (no exemption; the refusal names the link
relative to the site directory): no link under the site directory on disk, ignored or
not, `public`
and dot directories included, and none on the way from the checkout's top to it. Real git
repositories, nothing under test patched; the guiding review's L3 ("ignored link public ->
/etc") is the first case.
"""

from __future__ import annotations

import os
import shutil

import pytest
from test_converge_snapshot import commit, repository

from fundament_cli.converge import boundary
from fundament_cli.converge.errors import Refused


@pytest.fixture(params=["", "sites"], ids=["top", "subdirectory"])
def repo(request, tmp_path):
    return repository(tmp_path, request.param)


def refused(site, rule: str) -> None:
    message = boundary.checkout_refusal(site, "site")
    assert message is not None and rule in message, message
    with pytest.raises(Refused, match="refused"):
        boundary.checked_commit(site)


def test_l3_an_ignored_public_link_to_etc_is_refused(repo):
    top, site = repo
    shutil.rmtree(site / "public")  # the fixture's realm CA goes with the directory
    (site / ".gitignore").write_text("public\n")
    commit(top, "ignore public")
    os.symlink("/etc", site / "public")
    assert boundary.checkout_refusal(site, "site") is not None
    refused(site, "the site checkout")
    message = boundary.checkout_refusal(site, "site")
    assert ": public is a link; links are not allowed in a site, ignored or not" in message
    assert str(site / "public") not in message  # named relative to the site directory


def test_an_ignored_link_deep_in_public_is_refused(repo):
    top, site = repo
    (site / ".gitignore").write_text("public/\n")
    commit(top, "ignore public")
    (site / "public" / "host").mkdir(parents=True)
    os.symlink("/etc", site / "public" / "host" / "anchor1")
    refused(site, ": public/host/anchor1 is a link; links are not allowed in a site")


def test_a_dot_directory_link_is_not_exempt(repo):
    top, site = repo
    (site / ".gitignore").write_text(".venv\n")
    commit(top, "ignore venv")
    os.symlink("/usr", site / ".venv")
    refused(site, ": .venv is a link; links are not allowed in a site")


def test_a_link_on_the_way_to_the_site_is_refused(tmp_path):
    top, site = repository(tmp_path, "sites")
    (top / ".gitignore").write_text("alias\n")
    commit(top, "ignore alias")
    os.symlink(top / "sites", top / "alias")
    aliased = top / "alias" / "example"
    refused(aliased, "is not its real path")


def test_the_git_directory_is_not_walked(repo):
    top, site = repo
    os.symlink("/etc", top / ".git" / "a-link-git-itself-may-hold")
    assert boundary.checkout_refusal(site, "site") is None
