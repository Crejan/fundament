"""The netplan renderer and the watchdog's decision."""

from __future__ import annotations

import importlib.util
from dataclasses import replace
from pathlib import Path

from fundament_model.entities import Interface
from fundament_model.netconfig import netplan, pins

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
