"""nut judges the age of psu.prom by the interval of node_exporter's fast timer: the role's own
tasks up to the install, under the real ansible-playbook, against what `systemctl show` prints.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "collections/ansible_collections/fundament/observability/roles"
UNIT = (ROLES / "node_exporter/templates/node-exporter-collectors-fast.timer.j2").stem
# As systemd 257 prints a timer with OnBootSec and OnUnitActiveSec, which it lists in either order.
SHOWN = ("TimersMonotonic={{ OnBootUSec=1min ; next_elapse=21h 27min 14.117075s }}\n"
         "TimersMonotonic={{ OnUnitActiveUSec={} ; next_elapse=0 }}\n")
# host: (the interval systemd shows or None for no such unit, what the site sets)
HOSTS = {
    "shipped": ("1min", {}),
    "both_changed": ("1min 30s", {"nut_psu_collector_seconds": 90}),
    "timer_changed": ("30s", {}),
    "hours": ("1h 1min", {}),
    "no_timer": (None, {}),
}


def _converge(tmp: Path, *args: str) -> dict[str, str]:
    """Each host's failure, empty where it passed."""
    role = tmp / "roles" / "nut"
    shutil.copytree(ROLES / "nut", role, dirs_exist_ok=True)
    tasks = yaml.safe_load((role / "tasks" / "main.yml").read_text())
    install = next(i for i, task in enumerate(tasks) if "ansible.builtin.apt" in task)
    (role / "tasks" / "main.yml").write_text(yaml.safe_dump(tasks[:install], width=1000))
    # Answers for node_exporter's unit alone; like systemctl, silent for a unit it lacks.
    program = tmp / "bin" / "systemctl"
    program.parent.mkdir(exist_ok=True)
    program.write_text(f'#!/bin/sh\n[ "$*" = "show --property=TimersMonotonic {UNIT}" ] '
                       '|| exit 1\ncat "$SHOWN"\n')
    program.chmod(0o755)
    hosts = {}
    for host, (interval, inputs) in HOSTS.items():
        (tmp / host).write_text(SHOWN.format(interval) if interval else "")
        hosts[host] = {"shown": str(tmp / host), **inputs}
    inventory = tmp / "inventory.yml"
    inventory.write_text(yaml.safe_dump({"all": {"hosts": hosts, "vars": {
        "nut_snmp_host": "192.0.2.10", "nut_snmp_auth_password": "x",
        "nut_snmp_priv_password": "x"}}}))
    play = tmp / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "all", "connection": "local", "gather_facts": False,
        "environment": {"SHOWN": "{{ shown }}"}, "roles": ["nut"]}]))
    (tmp / "home").mkdir(exist_ok=True)
    env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(tmp / "roles"),
           "PATH": f"{program.parent}{os.pathsep}{os.environ['PATH']}"}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", str(inventory), str(play),
         *args], cwd=tmp, capture_output=True, text=True, env=env, check=False)
    said = done.stdout + done.stderr
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude "
                    "lets it")
    assert "PLAY RECAP" in said, said
    failures = dict(re.findall(r"(?ms)^fatal: \[(\w+)\]: FAILED!(.*?)(?=^[A-Za-z]|\Z)", said))
    return {host: failures.get(host, "") for host in HOSTS}


def test_a_ups_host_converges_only_where_the_fast_timer_runs_at_the_assumed_interval(tmp_path):
    failed = _converge(tmp_path)
    assert failed["shipped"] == ""
    assert failed["both_changed"] == ""
    assert "runs at 30s" in failed["timer_changed"]
    assert "runs at 1h 1min" in failed["hours"]
    assert "has no interval on this host" in failed["no_timer"]


def test_a_dry_run_of_a_ups_host_does_not_judge_a_timer_it_has_not_written(tmp_path):
    assert set(_converge(tmp_path, "--check").values()) == {""}
