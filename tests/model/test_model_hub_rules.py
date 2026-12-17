"""What a cloud hub's firewall does with the IPv6 of its host, and what the files its boot restores
hold: the role's own tasks, and the proxmox role's save of the nat table, against real iptables in
a user and network namespace."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COLLECTIONS = ROOT / "collections"
FIREWALL = COLLECTIONS / "ansible_collections/fundament/cloud/roles/cloud_hub_firewall"
NAT = COLLECTIONS / "ansible_collections/fundament/virt/roles/proxmox/tasks/nat.yml"
INSIDE = Path(__file__).with_name("hub_rules_namespace.py")
ANSIBLE_PLAYBOOK = Path(sys.executable).with_name("ansible-playbook")
PATH = os.pathsep.join([os.environ["PATH"], "/usr/sbin", "/sbin"])
SAVE_NAT = ("Read the rule file the boot restores",
            "Read the NAT table as it stands, for the rule file", "Persist the whole rule set")
# Every order the two writers can meet in, whichever of them has something to change: the firewall's
# save that never ran, the nat save before the firewall's rules stood, the firewall alone.
SCENARIOS = {
    "the_firewall_saved_nothing_before_the_nat_saves": ["rules", "nat_add", "nat_save", "persist"],
    "the_nat_saves_before_the_firewall_stands": ["nat_add", "nat_save", "rules", "persist"],
    "the_firewall_alone_after_a_save": ["nat_save", "rules", "nat_save", "persist"],
    "the_usual_order": ["rules", "persist", "nat_add", "nat_save", "persist"],
}


def _unavailable() -> str | None:
    for tool in ("unshare", "ip", "ping", "iptables", "ip6tables", "iptables-save"):
        if shutil.which(tool, path=PATH) is None:
            return f"no {tool} on PATH"
    if not ANSIBLE_PLAYBOOK.exists():
        return "no ansible-playbook beside the interpreter"
    probe = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "ip", "link", "add",
                            "x0", "type", "dummy"], capture_output=True, env={**os.environ,
                                                                              "PATH": PATH})
    return None if probe.returncode == 0 else "no user and network namespaces to create"


def _play(path: Path, tasks: list, variables: dict) -> str:
    path.write_text(yaml.safe_dump([{"hosts": "localhost", "connection": "local",
                                     "gather_facts": False, "vars": variables, "tasks": tasks}]))
    return str(path)


@pytest.fixture(scope="module")
def hub(tmp_path_factory) -> dict:
    """The role's iptables tasks, its save, and the nat save of the proxmox role as they are, with
    the rule files in a directory of the test; one run in a namespace of the host."""
    if (why := _unavailable()) is not None:
        pytest.skip(why)
    scratch = tmp_path_factory.mktemp("hub")
    files = scratch / "etc-iptables"
    inputs = {**yaml.safe_load((FIREWALL / "defaults/main.yml").read_text()),
              "cloud_hub_firewall_wg_ports": ["51820"], "cloud_hub_firewall_ssh_interface": "lo",
              "cloud_hub_firewall_spoke_subnet": "10.99.0.0/24", "proxmox_nat_persist_whole": True,
              "cloud_hub_firewall_management": [{"proto": "tcp", "port": 8006,
                                                 "from": ["198.51.100.0/26"]}]}
    persist = (FIREWALL / "tasks/persist.yml").read_text().replace("/etc/iptables", str(files))
    (scratch / "persist.yml").write_text(persist)
    rules = [t for t in yaml.safe_load((FIREWALL / "tasks/main.yml").read_text())
             if "iptables" in yaml.safe_dump(t)]
    nat = [t for t in yaml.safe_load(NAT.read_text().replace("/etc/iptables", str(files)))
           if t.get("name") in SAVE_NAT]
    assert len(nat) == len(SAVE_NAT)
    steps = {
        "rules": rules,
        "persist": [{"ansible.builtin.include_tasks": str(scratch / "persist.yml")}],
        "nat_add": [{"ansible.builtin.iptables": {
            "table": "nat", "chain": "POSTROUTING", "source": "198.51.100.0/26",
            "jump": "MASQUERADE"}}],
        "nat_save": nat}
    plan = {
        "rules": _play(scratch / "rules.yml", rules, inputs),
        "scenarios": [{"name": name, "playbook": _play(
            scratch / f"{name}.yml", [t for step in order for t in steps[step]], inputs)}
            for name, order in SCENARIOS.items()],
        "scratch": str(scratch), "files": str(files), "ansible_playbook": str(ANSIBLE_PLAYBOOK)}
    (scratch / "plan.json").write_text(json.dumps(plan))
    env = {**os.environ, "PATH": PATH, "ANSIBLE_COLLECTIONS_PATH": str(COLLECTIONS)}
    run = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "--mount",
                          sys.executable, "-I", str(INSIDE), str(scratch / "plan.json")],
                         capture_output=True, text=True, timeout=300, env=env)
    assert run.returncode == 0, run.stdout + run.stderr
    return json.loads(run.stdout.splitlines()[-1])


def test_a_cloud_hub_drops_ipv6_it_does_not_serve_and_its_default_drop_stands_after_a_reboot(hub):
    """One test, so that one worker pays the 37 s of the namespace run: a fixture the tests of
    several workers share runs once on each of them.

    A neighbour on the host's link reaches every listener on `[::]` before the firewall runs
    and none after; the host still answers its neighbour discovery, so it keeps its address and
    route; the policies of `INPUT` and `FORWARD` are DROP, and a second run changes nothing.

    The files the boot restores hold the default drop of both families whichever order the
    firewall's save and the proxmox role's save of the nat table ran in, and whichever of them had
    something to change."""
    assert hub["reached_before"] == [True, True]
    assert hub["reached_after"] == [False, False]
    assert hub["neighbour_resolved"]
    assert hub["policies"] == {"INPUT": "DROP", "FORWARD": "DROP"}
    assert hub["changed"] == 0
    for scenario in SCENARIOS:
        assert hub["saved"][scenario] == {"rules.v4": ["INPUT"],
                                          "rules.v6": ["FORWARD", "INPUT"]}, scenario
