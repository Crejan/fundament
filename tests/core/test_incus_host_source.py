"""incus_comes_from_the_incus_projects_repository: the runtime is installed from the Incus
project's own package repository, whose signing key the role pins by checksum, and from nothing
else. Read from the role's files: no Debian or Ubuntu host in the guest to install on."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROLE = Path(__file__).resolve().parents[2] / (
    "collections/ansible_collections/fundament/virt/roles/incus_host")


def test_incus_comes_from_the_incus_projects_repository():
    tasks = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
    pinned = yaml.safe_load((ROLE / "vars/main.yml").read_text())
    source = next(i for i, t in enumerate(tasks)
                  if t.get("ansible.builtin.include_role", {}).get("name")
                  == "fundament.linux.apt_source")
    installs = [i for i, t in enumerate(tasks) if "ansible.builtin.apt" in t]
    assert installs and min(installs) > source, "the install precedes the source"
    given = tasks[source]["vars"]
    assert given["apt_source_uris"][0].startswith("{{ incus_host_repository_url }}/")
    assert given["apt_source_key_sha256"] == "{{ incus_host_key_sha256 }}"
    assert given["apt_source_key_url"] == "{{ incus_host_key_url }}"
    assert re.fullmatch(r"https://pkgs\.zabbly\.com/incus", pinned["incus_host_repository_url"])
    assert pinned["incus_host_key_url"].startswith("https://pkgs.zabbly.com/")
    assert re.fullmatch(r"[0-9a-f]{64}", pinned["incus_host_key_sha256"])
