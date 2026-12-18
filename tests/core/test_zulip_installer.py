"""zulip_installer_is_verified_before_it_runs: the tarball is fetched against a sha256, and a
version the role holds no sha256 for stops the run before its first change."""

import re
from pathlib import Path

import yaml

ROLE = (Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/edge/roles/zulip")


def load(path: str):
    return yaml.safe_load((ROLE / path).read_text())


def test_zulip_installer_is_verified_before_it_runs():
    tasks = load("tasks/main.yml")
    names = [t["name"] for t in tasks]
    download = tasks[names.index("Download the pinned installer")]
    assert download["ansible.builtin.get_url"]["checksum"].startswith("sha256:")
    # The first task of the role: nothing is installed or written before it.
    assert tasks[0]["ansible.builtin.assert"]["that"].endswith(r'is match("^[0-9a-f]{64}\Z")')
    # The version the role installs by default has its digest, and the input is empty by default.
    pinned = load("vars/main.yml")["zulip_pinned_sha256"]
    defaults = load("defaults/main.yml")
    assert re.fullmatch("[0-9a-f]{64}", pinned[defaults["zulip_version"]])
    assert defaults["zulip_installer_sha256"] == ""
