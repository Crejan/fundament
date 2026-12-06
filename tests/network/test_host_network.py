"""The netplan renderer, what its role removes and renders beside it, and the watchdog's
decision."""

from __future__ import annotations

import base64
import configparser
import importlib.util
from dataclasses import replace
from pathlib import Path

import yaml
from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar, trust_as_template

from fundament_model.entities import Interface
from fundament_model.netconfig import netplan, pins
from fundament_model.profile_table import bound_values

BOND = {"mode": "802.3ad"}
ROOT = Path(__file__).resolve().parents[2]
INTERFACES = ROOT / "collections/ansible_collections/fundament/network/roles/network_interfaces"
WATCHDOG = ROOT / ("collections/ansible_collections/fundament/network/roles/wg_fallback_ssh/"
                   "files/wg_fallback_ssh.py")


def _swap(site, host, *interfaces):
    hosts = {**site.hosts, host: replace(site.hosts[host], interfaces=interfaces)}
    return replace(site, hosts=hosts)


def _iface(name, kind="ethernet", **fields):
    base = dict(mac=None, members=(), parent=None, bridge=None, description=None, mtu=None,
                dhcp=False, coalesce=None, match=None, mode=None, primary=None, uplink=False,
                role=None, far_end=None, key=None, listen_port=None, peers=())
    return Interface(name=name, type=kind, **{**base, **fields})


def test_the_uplink_is_critical_and_an_undeclared_port_stays_out(site):
    plan = netplan(site, "desk1", BOND)
    overrides = {"route-metric": 90, "use-domains": True}
    assert plan["ethernets"]["lan0"] == {
        "renderer": "networkd", "dhcp4": True, "dhcp6": True, "critical": True,
        "dhcp-identifier": "mac", "accept-ra": True,
        "dhcp4-overrides": overrides, "dhcp6-overrides": overrides}
    assert "tp0" not in plan["ethernets"]
    assert plan["ethernets"]["cam0"] == {"addresses": ["203.0.113.1/24"], "mtu": 9000,
                                         "optional": True}


def _bonded(site):
    return _swap(site, "desk1",
                 _iface("lan0", "bond", members=("m0", "m1"), uplink=True, mac="02:00:00:00:03:01"),
                 _iface("m0", mac="02:00:00:00:03:01"), _iface("m1", mac="02:00:00:00:03:02"))


def test_a_bond_is_built_and_never_pinned(site):
    bonded = _bonded(site)
    plan = netplan(bonded, "desk1", BOND)
    assert plan["bonds"]["lan0"]["critical"] is True
    assert plan["bonds"]["lan0"]["macaddress"] == "02:00:00:00:03:01"
    assert plan["ethernets"] == {"m0": {"renderer": "networkd"}, "m1": {"renderer": "networkd"}}
    assert set(pins(bonded, "desk1")) == {"m0", "m1"}


def _saved(section, name, port=None, **keys):
    """A file as NetworkManager's netplan backend writes it, one definition."""
    match = {} if port is None else {"match": {"name": port}}
    return yaml.safe_dump({"network": {"version": 2, section: {
        name: {"renderer": "NetworkManager", **match, **keys}}}})


def test_a_users_saved_connection_survives_and_an_installers_file_goes(site):
    saved = {
        "wifi": _saved("wifis", "NM-1", "wl0"),
        "free-port": _saved("ethernets", "NM-2", "tp0"),
        "vpn": _saved("nm-devices", "NM-3"),
        "uplink-changed": _saved("ethernets", "lan0"),  # merges into the uplink's stanza
        "uplink-second": _saved("ethernets", "NM-4", "lan0"),
        "secondary-changed": _saved("ethernets", "cam0"),
        "lab-vlan": _saved("vlans", "cam0.5", link="cam0"),
        "uplink-vlan": _saved("vlans", "lan0.5", link="lan0"),
    }
    files = {f"/etc/netplan/90-NM-{k}.yaml": v for k, v in saved.items()}
    others = [f"/etc/netplan/{n}" for n in ("00-installer-config.yaml", "01-network.yaml",
                                            "01-network-manager-all.yaml", "50-cloud-init.yaml")]
    variables = {"network_interfaces_netplan": netplan(site, "desk1", BOND),
                 "network_interfaces_netplan_files": {
                     "files": [{"path": p} for p in [*others, *files]]}}
    tasks = yaml.safe_load((INTERFACES / "tasks/main.yml").read_text())

    def loop(register):
        task = next(t for t in tasks if t.get("register") == register)
        return Templar(loader=DataLoader(), variables=variables).template(
            trust_as_template(task["loop"]))

    read = loop("network_interfaces_saved")
    assert read == list(files)
    variables["network_interfaces_saved"] = {"results": [
        {"item": p, "content": base64.b64encode(files[p].encode()).decode()} for p in read]}
    assert set(loop("network_interfaces_cleanup")) == {
        "/etc/netplan/00-installer-config.yaml", "/etc/netplan/01-network-manager-all.yaml",
        "/etc/netplan/50-cloud-init.yaml", "/etc/netplan/90-NM-uplink-changed.yaml",
        "/etc/netplan/90-NM-uplink-second.yaml", "/etc/netplan/90-NM-secondary-changed.yaml",
        "/etc/netplan/90-NM-uplink-vlan.yaml"}


def _render(template, variables):
    return Templar(loader=DataLoader(), variables=variables).template(
        trust_as_template((INTERFACES / "templates" / template).read_text()))


def test_a_workstations_uplink_is_not_networkmanagers(site):
    prefix = "fundament.network.network_interfaces."
    for workstation, theirs in ((site, ("lan0",)), (_bonded(site), ("lan0", "m0", "m1"))):
        values, problems = bound_values(workstation, "desk1")
        assert problems == []
        bound = {k.removeprefix(prefix): p.value for k, p in values.items()
                 if k.startswith(prefix)}
        network = yaml.safe_load(_render("netplan.yaml.j2", bound))["network"]
        stanzas = {**network["ethernets"], **network.get("bonds", {})}
        assert {n: stanzas[n].get("renderer") for n in theirs} == dict.fromkeys(theirs, "networkd")

        # NetworkManager lets a client overrule netplan's udev mark, not its own keyfile list;
        # and a file that sets the key instead of appending replaces the list.
        lists = [_render("nm-uplink.conf.j2", bound),
                 (INTERFACES / "files/nm-unmanaged-bmc.conf").read_text()]
        listed = []
        for text in lists:
            conf = configparser.ConfigParser(interpolation=None, delimiters=("=",))
            conf.read_string(text)
            assert "unmanaged-devices" not in conf["keyfile"]
            listed += conf["keyfile"]["unmanaged-devices+"].split(",")
        assert {f"interface-name:={n}" for n in theirs} <= set(listed)

    tasks = (INTERFACES / "tasks/main.yml").read_text()
    assert "system-connections" not in tasks and ".nmconnection" not in tasks


def _watchdog():
    spec = importlib.util.spec_from_file_location("wg_fallback_ssh", WATCHDOG)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_door_follows_the_one_peer_and_is_enforced_every_tick():
    w = _watchdog()
    assert w.decide(None, 900, False) == w.OPEN
    assert w.decide(901, 900, False) == w.OPEN
    assert w.decide(10, 900, True) == w.CLOSE
    assert w.decide(10, 900, False) == w.NONE
    assert w.handshake_age(["other 100", "peer 90"], "peer", 100.0) == 10.0
    assert w.handshake_age(["peer 0"], "peer", 100.0) is None
