"""Ansible refuses a playbook whole at load, over a keyword in the last play as much as the
first, and a playbook nobody ran since says nothing about it."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from fundament_cli.converge.ansible_cfg import child_env, write_config
from fundament_cli.converge.release import collection_root
from fundament_cli.converge.targets import write_source

SITE = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example"

# What a play's `hosts` is templated from, which the load needs: a run's variables or `-e`.
NAMED = ("host", "directory", "idp", "fundament_firewall")
TIERS = ("appliance", "hypervisor", "identity", "storage", "shared", "client", "hub")
VARS = {**dict.fromkeys(NAMED, "localhost"),
        "fundament_run": {"tiers": dict.fromkeys(TIERS, "localhost")},
        "fundament_play": {"site_roles": {}, "pack": {"target": {"name": "localhost"}}}}


def test_every_product_playbook_loads_in_ansible(tmp_path):
    root = collection_root()
    books = sorted(root.glob("ansible_collections/fundament/*/playbooks/*.yml"))
    assert books
    write_config(tmp_path, tmp_path, root, shutil.which("ssh") or "/usr/bin/ssh")
    write_source(tmp_path, SITE)
    r = subprocess.run(
        [sys.executable, "-I", "-m", "ansible", "playbook", "--syntax-check",
         "-i", str(tmp_path / "site.fundament.yml"), "-e", json.dumps(VARS),
         *map(str, books)],
        env=child_env(os.environ, tmp_path), cwd=tmp_path, capture_output=True, text=True,
        timeout=300)
    assert r.returncode == 0, r.stderr
    assert r.stdout.count("playbook: ") == len(books)
