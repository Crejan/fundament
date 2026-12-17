"""A license is signed against one host id, the MAC of a NIC: the role's first task, under the
real ansible-playbook, against the facts a host reports.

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
ROLE = ROOT / "collections/ansible_collections/fundament/workstation/roles/dcv_license_server"
FIRST, SECOND = "00:00:5e:00:53:01", "00:00:5e:00:53:02"
BODY = "ISV nice port=5054\nLICENSE nice dcv 1.0 permanent uncounted sig=x\n"
# host: (the NICs it reports, the first lines of its license)
HOSTS = {
    "signed_for_it": ({"eth0": FIRST}, "HOST placeholder 00005E005301 5053\n"),
    "signed_for_its_second_nic": ({"eth0": FIRST, "eth1": SECOND}, "HOST placeholder 00005e005302 5053\n"),
    "signed_for_another": ({"eth0": FIRST}, "HOST placeholder 00005e005399\n"),
    "no_nic_at_all": ({}, "HOST placeholder 00005e005301 5053\n"),
    "any_host": ({"eth0": FIRST}, "HOST placeholder ANY 5053\n"),
    "no_host_line": ({"eth0": FIRST}, ""),
}


def _converge(tmp: Path, *args: str) -> dict[str, str]:
    """Each host's failure, empty where it passed."""
    role = tmp / "roles" / "dcv_license_server"
    shutil.copytree(ROLE, role)
    tasks = yaml.safe_load((role / "tasks" / "main.yml").read_text())
    # Everything after the refusal needs root and a bundle; what it would install is the point.
    (role / "tasks" / "main.yml").write_text(yaml.safe_dump(tasks[:1], width=1000))
    inventory = tmp / "inventory.yml"
    inventory.write_text(yaml.safe_dump({"all": {"hosts": {
        host: {"nics": nics, "dcv_license_server_license": head + BODY}
        for host, (nics, head) in HOSTS.items()
    }, "vars": {"dcv_license_server_isv_settings": "x", "dcv_license_server_port": 5053}}}))
    play = tmp / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "all", "connection": "local", "gather_facts": False,
        "pre_tasks": [{"ansible.builtin.set_fact": {
            "{{ item.key }}": {"macaddress": "{{ item.value }}"}, "cacheable": True},
            "loop": "{{ nics | dict2items }}"}],
        "roles": ["dcv_license_server"]}]))
    (tmp / "home").mkdir()
    env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(tmp / "roles")}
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


def test_a_licence_for_another_host_is_refused_before_it_is_installed(tmp_path):
    tasks = yaml.safe_load((ROLE / "tasks" / "main.yml").read_text())
    names = [task["name"] for task in tasks]
    assert names.index("Refuse a license that is signed for another host id") < min(
        names.index(name) for name in names if "license" in name.lower() and name.startswith("Deploy"))
    failed = _converge(tmp_path)
    assert {host for host, said in failed.items() if said} == {"signed_for_another", "no_nic_at_all"}
    assert "00005e005399" in failed["signed_for_another"]
    assert FIRST.replace(":", "") in failed["signed_for_another"]
    assert "no MAC" in failed["no_nic_at_all"]


def test_the_license_slots_are_text_the_role_reads_by_lookup():
    """The binding gives the role both slots as lookups, and a lookup refuses a blob."""
    types = yaml.safe_load((ROOT / "python/model/src/fundament_model/catalogue/service-types.yml")
                           .read_text())
    kinds = {s["key"]: s["kind"] for s in types["dcv-license"]["secrets"]}
    assert kinds == {"license-file": "text", "isv-settings": "text"}
