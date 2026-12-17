"""step_ca_refuses_a_repository_key_other_than_the_pinned_one: the signer's package repository
is added with the sha256 the role pins for its key, so apt_source refuses any other key. Read
from the role's files, as the incus host's is."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

ROLE = Path(__file__).resolve().parents[2] / (
    "collections/ansible_collections/fundament/identity/roles/step_ca")


def test_step_ca_refuses_a_repository_key_other_than_the_pinned_one():
    tasks = yaml.safe_load((ROLE / "tasks/main.yml").read_text())
    defaults = yaml.safe_load((ROLE / "defaults/main.yml").read_text())
    source = next(t for t in tasks
                  if t.get("ansible.builtin.include_role", {}).get("name")
                  == "fundament.linux.apt_source")
    assert source["vars"]["apt_source_key_sha256"] == "{{ step_ca_apt_key_sha256 }}"
    assert re.fullmatch(r"[0-9a-f]{64}", defaults["step_ca_apt_key_sha256"])
