"""zulip_installer_is_verified_where_a_digest_is_held: the tarball is fetched against a sha256 the
role pins for its default version or the site states, a digest that is no sha256 stops the run
before its first change, and a version with none is fetched unchecked, with a warning."""

import re
from pathlib import Path

import yaml

ROLE = (Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/edge/roles/zulip")


def load(path: str):
    return yaml.safe_load((ROLE / path).read_text())


def test_zulip_installer_is_verified_where_a_digest_is_held():
    tasks = load("tasks/main.yml")
    names = [t["name"] for t in tasks]
    download = tasks[names.index("Download the installer")]
    assert "'sha256:' ~ zulip_expected_sha256" in download["ansible.builtin.get_url"]["checksum"]
    assert names.index("Warn that the installer is fetched without a checksum") \
        == names.index("Download the installer") - 1
    # The first task of the role: nothing is installed or written before it.
    assert tasks[0]["ansible.builtin.assert"]["that"].endswith(r'is match("^([0-9a-f]{64})?\Z")')
    # The version the role installs by default has its digest, and the input is empty by default.
    pinned = load("vars/main.yml")["zulip_pinned_sha256"]
    defaults = load("defaults/main.yml")
    assert re.fullmatch("[0-9a-f]{64}", pinned[defaults["zulip_version"]])
    assert defaults["zulip_installer_sha256"] == ""
