"""Unbound's first start is the role's, under the profile the role writes. The package starts its
unit at its install under the profile it ships, which the Proxmox kernel refuses; the unit then
sits in systemd's start limit and the role's own start is refused. The real system is a trial
machine's run (tools/trial-host); this reads the role's task order and the program that holds the
package back."""

from __future__ import annotations

import subprocess
from pathlib import Path

import yaml

ROLE = (Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/network/roles/unbound_resolver")


def _names(tasks: list[dict]) -> list[str]:
    """The task names in run order, a block's body, its always section and an import in place."""
    out: list[str] = []
    for task in tasks:
        if "block" in task:
            out += _names(task["block"]) + _names(task.get("always", []))
        elif "ansible.builtin.import_tasks" in task:
            imported = ROLE / "tasks" / task["ansible.builtin.import_tasks"]
            out += _names(yaml.safe_load(imported.read_text()))
        else:
            out.append(task["name"])
    return out


def test_unbound_starts_under_its_profile_at_the_run_that_installs_it():
    names = _names(yaml.safe_load((ROLE / "tasks/main.yml").read_text()))
    held = names.index("Keep the package from starting Unbound at its install")
    install = names.index("Install the package")
    lifted = names.index("Let packages start their services again")
    profile = names.index("Write the profile of Unbound with the ABI line")
    applied = names.index("Apply the profile and the configuration")
    started = names.index("Run Unbound")
    assert held < install < lifted, "the hold is placed before the install and lifted after it"
    assert install < profile < applied < started, "the profile is loaded before any start"

    policy = ROLE / "files/policy-rc.d"
    for service, verdict in (("unbound", 101), ("unbound.service", 101), ("nginx", 104)):
        got = subprocess.run(["sh", str(policy), service, "start"], check=False).returncode
        assert got == verdict, service
