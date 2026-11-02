"""The netplan and interfaces renderers' refusals, the reconcilers and the watchdog's decision."""

from __future__ import annotations

import importlib.util
from dataclasses import replace
from pathlib import Path

import pytest
from ansible_collections.fundament.network.plugins.filter.gate_forward import (
    OWNED_COMMENT,
    gate_forward_reconcile,
    gate_forward_rules,
)
from ansible_collections.fundament.network.plugins.filter.nat_reconcile import nat_reconcile

from fundament_model import ModelError
from fundament_model.entities import Interface
from fundament_model.netconfig import interfaces_file, netplan, pins

BOND = {"mode": "802.3ad"}
ROOT = Path(__file__).resolve().parents[2]
WATCHDOG = ROOT / ("collections/ansible_collections/fundament/network/roles/wg_fallback_ssh/"
                   "files/wg_fallback_ssh.py")


def _swap(site, host, *interfaces):
    hosts = {**site.hosts, host: replace(site.hosts[host], interfaces=interfaces)}
    return replace(site, hosts=hosts, cache={})


def _iface(name, kind="ethernet", **fields):
    base = dict(mac=None, members=(), parent=None, bridge=None, description=None, mtu=None,
                dhcp=False, coalesce=None, match=None, mode=None, primary=None, uplink=False,
                role=None, far_end=None, key=None, listen_port=None, peers=())
    return Interface(name=name, type=kind, **{**base, **fields})


def test_the_uplink_is_critical_and_an_undeclared_port_stays_out(site):
    plan = netplan(site, "desk1", BOND)
    assert plan["ethernets"]["lan0"] == {"dhcp4": True, "dhcp6": True, "critical": True}
    assert "tp0" not in plan["ethernets"]
    assert plan["ethernets"]["cam0"] == {"addresses": ["203.0.113.1/24"], "mtu": 9000,
                                         "optional": True}


def test_a_bond_is_built_and_never_pinned(site):
    bonded = _swap(site, "desk1",
                   _iface("lan0", "bond", members=("m0", "m1"), uplink=True,
                          mac="02:00:00:00:03:01"),
                   _iface("m0", mac="02:00:00:00:03:01"), _iface("m1", mac="02:00:00:00:03:02"))
    plan = netplan(bonded, "desk1", BOND)
    assert plan["bonds"]["lan0"]["critical"] is True
    assert plan["bonds"]["lan0"]["macaddress"] == "02:00:00:00:03:01"
    assert plan["ethernets"] == {"m0": {}, "m1": {}}
    assert set(pins(bonded, "desk1")) == {"m0", "m1"}


def test_the_interfaces_file_needs_the_main_bridge_and_its_address():
    rows = [{"name": "nic0"}, {"name": "vmbr0", "over": "nic0"}]
    with pytest.raises(ModelError, match="no bridge vmbr0"):
        interfaces_file(rows, {}, BOND, "vmbr0")
    text = interfaces_file(rows, {"vmbr0": {"cidr": "192.0.2.2/24", "cidr6": ""}}, BOND, "vmbr0",
                           {"gateway": "192.0.2.1"})
    assert "    gateway 192.0.2.1" in text and "    bridge-ports nic0" in text


def test_a_cabled_uplink_takes_the_route_and_the_port_from_the_main_bridge():
    rows = [{"name": "nic0"}, {"name": "vmbr0", "over": "nic0"}]
    text = interfaces_file(rows, {"vmbr0": {"cidr": "192.0.2.2/24", "cidr6": ""}}, BOND, "vmbr0",
                           {"gateway": "192.0.2.1", "wan_uplink": "nic0"})
    assert "    gateway" not in text and "    bridge-ports none" in text
    assert "allow-hotplug nic0" in text


SAVED = """*nat
-A POSTROUTING -s 10.0.0.0/24 ! -o vmbr10 -m comment --comment "backend-bridge egress" -j MASQUERADE
-A POSTROUTING -s 10.9.0.0/24 -j MASQUERADE
-A POSTROUTING -s 10.1.0.0/24 -m comment --comment "someone else" -j MASQUERADE
"""


def test_only_owned_masquerade_rules_are_retired():
    want = [{"source": "10.0.0.0/24", "out_interface": "!vmbr10",
             "comment": "backend-bridge egress"}]
    plan = nat_reconcile(SAVED, want, ["10.9.0.0/24"])
    assert plan["add"] == []
    assert plan["delete"] == ["-s 10.9.0.0/24 -j MASQUERADE"]


FORWARD = {"sources": ["192.0.2.0/24"], "listen_address": "192.0.2.5/24",
           "listen_interface": "vmbr1", "listen_port": 2222, "target_address": "198.51.100.5",
           "target_port": 22, "target_interface": "vmbr2", "snat_address": "198.51.100.1"}


def test_an_empty_forward_retires_every_rule_it_owns():
    rules = gate_forward_rules(FORWARD)
    assert len(rules) == 3
    saved = (f'*nat\n-A PREROUTING -s 192.0.2.0/24 -m comment --comment "{OWNED_COMMENT}" '
             "-j DNAT --to-destination 198.51.100.5:22\n"
             '-A PREROUTING -s 192.0.2.9/32 -m comment --comment "hand" -j DNAT '
             "--to-destination 198.51.100.5:22\n")
    plan = gate_forward_reconcile(saved, gate_forward_rules({}))
    assert plan["add"] == [] and len(plan["delete"]) == 1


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
