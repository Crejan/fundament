"""A Proxmox node's firewall (proxmox_firewall): host.fw holds the model's rules; the role never
switches the node level on without a NIC-wide ssh allow or the hand check's date; its preflight
names a dormant guest firewall and the command that shows it; it never overwrites a firewall
file it did not write without the site's take-over; and the proxmox role's boot restore holds
the nat table alone. Each task as Ansible's own loader reads it, each condition
and template through its templar; the node's answers are stand-ins."""

from __future__ import annotations

import ipaddress
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
VIRT = ROOT / "collections/ansible_collections/fundament/virt/roles"
ROLE = VIRT / "proxmox_firewall"
SITES = ROOT / "tests/model/fixtures/sites"
ON = {"proxmox_firewall_enable": "node", "proxmox_firewall_hand_check": "2026-12-01",
      "proxmox_firewall_datacenter": True}


def _tasks(path: Path) -> list:
    from ansible.inventory.manager import InventoryManager
    from ansible.parsing.dataloader import DataLoader
    from ansible.playbook.helpers import load_list_of_blocks
    from ansible.playbook.play import Play
    from ansible.vars.manager import VariableManager
    from collection_loader import init_collections

    init_collections()
    loader = DataLoader()
    manager = VariableManager(loader=loader, inventory=InventoryManager(loader=loader,
                                                                        sources="localhost,"))
    play = Play.load({"hosts": "all", "gather_facts": False}, variable_manager=manager,
                     loader=loader)
    data = loader.load_from_file(str(path), trusted_as_template=True)
    return [t for b in load_list_of_blocks(data, play=play, variable_manager=manager,
                                           loader=loader) for t in b.get_tasks()]


@pytest.fixture(scope="module")
def tasks() -> list:
    return _tasks(ROLE / "tasks/main.yml")


def _task(tasks: list, name: str):
    found = [t for t in tasks if str(t.name) == name]
    assert len(found) == 1, name
    return found[0]


def _templar(variables: dict):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    return Templar(loader=DataLoader(), variables=variables)


def _holds(task, variables: dict) -> bool:
    """The assert's every condition, with the task's own vars."""
    templar = _templar(variables)
    scoped = {**variables, **{k: templar.template(v) for k, v in (task.vars or {}).items()}}
    templar = _templar(scoped)
    that = task.args["that"]
    return all(templar.evaluate_conditional(c) for c in (that if isinstance(that, list)
                                                         else [that]))


def _bound(site, host: str) -> dict:
    from fundament_model import load_site
    from fundament_model.bindings import bind_proxmox_firewall

    return bind_proxmox_firewall(load_site(site) if isinstance(site, Path) else site, host)


def _host_fw(rules: list) -> str:
    from ansible.template import trust_as_template

    text = (ROLE / "templates/host.fw.j2").read_text()
    return _templar({"proxmox_firewall_rules": rules, "_proxmox_firewall_on": True,
                     "proxmox_firewall_conntrack_allow_invalid": False}).template(
        trust_as_template(text))


DENY = "  office-not-admin: {from: {segment: office}, to: {segment: admin}, action: deny}\n"


def test_node_rules_are_the_models_rules(tmp_path):
    """host.fw holds one line per rule of `host_rules`, per ICMP type, in its order (so a deny
    before the allows of its order class), with its sources, protocol, ports and interface,
    IPv6 included."""
    import shutil

    from fundament_model import load_site
    from fundament_model.masquerade import host_rules

    shutil.copytree(SITES / "example", tmp_path / "example")
    with (tmp_path / "example" / "policy.yml").open("a") as handle:
        handle.write(DENY)
    site = load_site(tmp_path / "example")
    lines = [line for line in _host_fw(_bound(site, "hv1")["proxmox_firewall_rules"])
             .splitlines() if line.startswith("IN ")]
    expected = [(rule, kind) for rule in host_rules(site, "hv1")
                for kind in rule.icmp_types or ("",)]
    assert len(lines) == len(expected) > 0
    for line, (rule, kind) in zip(lines, expected, strict=True):
        words, _, comment = line.partition(" # ")
        words = words.split()
        opts = dict(zip(words[2::2], words[3::2], strict=True))
        assert words[1] == {"allow": "ACCEPT", "deny": "DROP", "reject": "REJECT"}[rule.action]
        assert comment == f"flow {rule.flow}"
        assert opts["-source"].split(",") == list(rule.sources)
        assert opts.get("-p", "any") == {"icmpv6": "ipv6-icmp"}.get(rule.proto, rule.proto)
        assert opts.get("-dport") == (None if rule.ports is None else
                                      str(rule.ports).replace("-", ":"))
        assert opts.get("-icmp-type", "") == kind
        assert opts.get("-i") == rule.interface
    assert {ipaddress.ip_network(s).version for r, _ in expected for s in r.sources} == {4, 6}
    denied = [i for i, (r, _) in enumerate(expected) if r.flow == "office-not-admin"]
    assert denied and all(lines[i].startswith("IN DROP ") for i in denied)
    assert not [r for r, _ in expected[:denied[0]] if r.order == expected[denied[0]][0].order
                and r.action == "allow"]


def test_node_firewall_never_enables_without_controller_ssh(tasks):
    """The node level is refused without the hand check's date beside the switch, and without
    a NIC-wide allow of tcp 22; an interface-scoped or a dropping rule does not count. Both
    refusals stand before the first write."""
    dated = _task(tasks, "Refuse a switch without the recorded hand check, or one its cluster "
                         "disagrees with")
    ssh = _task(tasks, "Refuse to switch the node level on without a NIC-wide SSH rule")
    rules = _bound(SITES / "example", "hv1")["proxmox_firewall_rules"]
    assert _holds(dated, ON)
    assert not _holds(dated, {**ON, "proxmox_firewall_hand_check": ""})
    assert not _holds(dated, {**ON, "proxmox_firewall_datacenter": False})
    assert _holds(ssh, {**ON, "proxmox_firewall_rules": rules})
    row = {"action": "ACCEPT", "iface": "", "source": "192.0.2.0/26", "proto": "tcp",
           "dport": "22", "icmp_type": "", "log": False, "flow": "f"}
    assert _holds(ssh, {**ON, "proxmox_firewall_rules": [row]})
    for other in ({"iface": "vmbr0"}, {"action": "DROP"}, {"dport": "2222"}, {"proto": "udp"}):
        assert not _holds(ssh, {**ON, "proxmox_firewall_rules": [{**row, **other}]}), other
    names = [str(t.name) for t in tasks]
    first_write = min(i for i, t in enumerate(tasks) if t.action == "ansible.builtin.template")
    assert names.index(str(dated.name)) < first_write and names.index(str(ssh.name)) < first_write


def test_a_dormant_guest_firewall_is_refused_by_name(tasks):
    """A guest file with enable 1 or a NIC with the flag refuses the switch, naming each and
    the commands that show them."""
    refuse = _task(tasks, "Refuse to switch on while a guest firewall lies dormant")
    files = {"files": [{"path": "/etc/pve/firewall/105.fw"}]}
    nics = {"files": [{"path": "/etc/pve/nodes/n1/qemu-server/107.conf"}]}
    none = {"files": []}
    variables = {"_proxmox_firewall_guest_files": files, "_proxmox_firewall_guest_nics": nics}
    assert not _holds(refuse, variables)
    assert _holds(refuse, {"_proxmox_firewall_guest_files": none,
                           "_proxmox_firewall_guest_nics": none})
    message = _templar(variables).template(refuse.args["fail_msg"])
    assert "/etc/pve/firewall/105.fw has enable 1" in message
    assert "/etc/pve/nodes/n1/qemu-server/107.conf has a NIC with firewall=1" in message
    assert "grep -l 'enable: *1' /etc/pve/firewall/*.fw" in message
    assert "grep -l 'firewall=1' /etc/pve/nodes/*/lxc/*.conf /etc/pve/nodes/*/qemu-server/*.conf" \
        in " ".join(message.split())


CLUSTER_FW, HOST_FW = "/etc/pve/firewall/cluster.fw", "/etc/pve/local/host.fw"
FACTS = ("Read which levels are on", "Decide which level the run switches on",
         "Read which firewall files are not the product's")
GUARD = "Refuse to replace a firewall file the product did not write"
OFF = {"proxmox_firewall_enable": "none", "proxmox_firewall_hand_check": "",
       "proxmox_firewall_datacenter": False, "proxmox_firewall_take_over": ""}


def _product(name: str, on: bool) -> str:
    """The file as the role writes it, with that enable."""
    from ansible.template import trust_as_template

    return _templar({"proxmox_firewall_rules": [], "proxmox_firewall_management": [],
                     "_proxmox_firewall_on": on,
                     "proxmox_firewall_conntrack_allow_invalid": False}).template(
        trust_as_template((ROLE / "templates" / name).read_text()))


def _guarded(tasks: list, files: dict, **switch) -> tuple[bool, str]:
    """The guard on the node's files as they stand (path -> text; absent: no file): whether it
    lets the run write, and its message."""
    import base64

    variables = {**OFF, **switch,
                 "_proxmox_firewall_local": {"stat": {"exists": True, "lnk_target": "nodes/n1"}},
                 "_proxmox_firewall_live": {"results": [
                     {"item": {"item": p},
                      **({"content": base64.b64encode(files[p].encode()).decode()}
                         if p in files else {})} for p in (CLUSTER_FW, HOST_FW)]}}
    for name in FACTS:
        task = _task(tasks, name)
        templar = _templar(variables)
        scoped = {**variables, **{k: templar.template(v) for k, v in (task.vars or {}).items()}}
        variables |= {k: _templar(scoped).template(v) for k, v in task.args.items()}
    guard = _task(tasks, GUARD)
    return _holds(guard, variables), _templar(variables).template(guard.args["fail_msg"])


def test_hand_made_node_firewall_files_are_never_overwritten(tasks):
    """A cluster.fw or host.fw without the product's first line, whatever its enable, is
    refused before any write, naming it and the command that shows it; the site's take-over
    date lets the run replace it. The product's own files pass whatever their enable, so the
    model switches a level off again; no file passes too."""
    names = [str(t.name) for t in tasks]
    first_write = min(i for i, t in enumerate(tasks)
                      if t.action in ("ansible.builtin.template", "ansible.builtin.file"))
    assert names.index(GUARD) < first_write
    product = {CLUSTER_FW: _product("cluster.fw.j2", False),
               HOST_FW: _product("host.fw.j2", False)}
    switched = {CLUSTER_FW: _product("cluster.fw.j2", True), HOST_FW: _product("host.fw.j2", True)}
    assert _guarded(tasks, {})[0]
    assert _guarded(tasks, product)[0]
    assert _guarded(tasks, switched, **ON)[0]
    assert _guarded(tasks, switched)[0]  # node back to none
    by_hand = "[OPTIONS]\n\nenable: 1\n\n[group fence]\n\nOUT DROP\n"
    unmarked = switched[CLUSTER_FW].split("\n", 1)[1]  # the GUI or pvesh dropped the line
    for files, shown in (({**product, CLUSTER_FW: by_hand}, "cat /etc/pve/firewall/cluster.fw"),
                         ({**product, HOST_FW: "[OPTIONS]\n\nenable: 0\n"},
                          "cat /etc/pve/nodes/n1/host.fw"),
                         ({**switched, CLUSTER_FW: unmarked}, "cat /etc/pve/firewall/cluster.fw")):
        written, message = _guarded(tasks, files)
        assert not written and shown in message, files
        assert "proxmox_firewall_take_over" in message
        assert _guarded(tasks, files, proxmox_firewall_take_over="2026-12-02")[0]


def test_node_boot_restore_holds_only_nat():
    """rules.v4 is written from `iptables-save -t nat` alone: pve-firewall's chains never reach
    the boot restore."""
    tasks = _tasks(VIRT / "proxmox/tasks/nat.yml")
    persist = next(t for t in tasks if t.args.get("dest") == "/etc/iptables/rules.v4")
    register = str(persist.args["content"]).split("{{")[1].split(".")[0].strip()
    read = next(t for t in tasks if register in (t.register or {}))
    assert read.args["argv"] == ["iptables-save", "-t", "nat"]
