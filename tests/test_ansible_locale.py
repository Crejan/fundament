"""A caller in the C locale: the collections install and the runner's child start all the same."""

from __future__ import annotations

import importlib.util
import json
import subprocess
from pathlib import Path

from fundament_cli.converge import ansible_cfg as cfg
from fundament_cli.converge.release import collection_root

TOOL = Path(__file__).resolve().parents[1] / "tools" / "vendor_collections.py"


def test_ansible_starts_whatever_the_callers_locale(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LC_ALL", "C")

    spec = importlib.util.spec_from_file_location("vendor_collections_in_c_locale", TOOL)
    vendor = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(vendor)
    locked = {r["name"]: r["version"] for r in json.loads(vendor.LOCK.read_text())["collections"]}
    assert vendor.installed(vendor.COLLECTIONS) == locked

    cfg.write_config(tmp_path, tmp_path, collection_root(), "/usr/bin/ssh")
    argv = cfg.playbook_argv(tmp_path, "fundament.core.converge")
    env = cfg.child_env({"PATH": "/usr/bin:/bin", "HOME": str(tmp_path), "LC_ALL": "C"}, tmp_path)
    child = subprocess.run([*argv[:5], "--version"], env=env, cwd=tmp_path, capture_output=True,
                           text=True, timeout=120)
    assert child.returncode == 0, child.stderr
