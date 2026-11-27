"""Interfaces and hosts (R3.1) and hardware profiles (R3.2): fields, refusals, queries."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    accept_ra,
    address_source,
    default_route,
    routes,
    unattached,
    uplink,
    wireguard_peers,
)
from fundament_model.bindings import proxmox_network
from fundament_model.hostnet import Peer, Route
from fundament_model.opnsense import seed_interfaces, served_segments
from fundament_model.resolve import site_addresses


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_interface_fields(site, second):
    hv1 = {i.name: i for i in site.hosts["hv1"].interfaces}
    assert (hv1["lan0"].mtu, hv1["lan0"].coalesce) == (9000, {"rx_usecs": 50, "tx_usecs": 50})
    assert (hv1["lan0"].far_end.switch, hv1["lan0"].far_end.port) == ("sw1", "1/0/3")
    desk = {i.name: i for i in site.hosts["desk1"].interfaces}
    assert (desk["wl0"].type, desk["wl0"].match) == ("wireless",
                                                     {"driver": "iwlwifi", "wireless": True})
    fw = site.hosts["fw"].interfaces
    assert [i.key for i in fw] == ["lan", "wan", "opt1", "opt2", "opt3", "opt4"]
    assert fw[-1].listen_port == 51820
    bond = {i.name: i for i in second.hosts["hv1"].interfaces}["lan0"]
    assert (bond.mode, bond.primary, bond.members) == ("active-backup", "eth0",
                                                      ("eth0", "eth1"))
    assert bond.members and {i.name: i for i in second.hosts["hv1"].interfaces}[
        "eth0"].far_end.bundle == "po1"
    lab = {i.name: i for i in second.hosts["lab1"].interfaces}
    assert lab["eno9"].match == {"original_name": "enp9s0"} and lab["eno9"].dhcp


def test_host_fields(site, second):
    hv1 = site.hosts["hv1"]
    assert hv1.passthrough == ("0000:41:00.0", "0000:41:00.1")
    assert hv1.kernel_hold == {"series": "6.8", "reason": "the board hangs on the next series"}
    assert hv1.bios == {"virtualization": True, "sriov": False}
    assert (hv1.network_managed, hv1.disposable, site.hosts["fw"].disposable) == (
        True, False, True)
    assert (second.hosts["hv1"].network_managed, second.hosts["hv1"].accept_ra) == (False,
                                                                                    False)
    assert site.segments["remote"].gateway6 == "fe80::1"


def test_a_declared_gateway6_wins_over_the_derived_one(site, copy):
    """fix-17: the declared router is the IPv6 gateway wherever one is rendered; without one,
    the hex-octet address of the gateway index."""
    from fundament_model.query import gateway

    assert gateway(site, "remote") == ("198.51.100.129", "fe80::1")
    assert gateway(site, "office") == ("192.0.2.65", "2001:db8:0:20::65")
    copy.replace("segments.yml", "gateway6: fe80::1", "gateway6: 2001:db8:0:40::fe")
    assert gateway(copy.load(), "remote") == ("198.51.100.129", "2001:db8:0:40::fe")


def test_hardware_profiles_carry_board_facts(site, second):
    server = site.catalogue.hardware["generic-server"]
    assert (server.memory, server.cores, server.wol) == (65536, 16, True)
    assert server.consoles == ("ttyS1", "tty0")
    assert server.bios == {"virtualization": True, "iommu": True}
    assert server.bmc == {"protocol": "redfish", "sensors": True,
                          "serial_field": "ExampleOem/BoardSerial"}
    assert second.catalogue.hardware["generic-server"].consoles == ("ttyS0",)


def test_uplink(site, second):
    assert uplink(site, "desk1") == "lan0"
    assert uplink(second, "lab1") == "lan0"
    with pytest.raises(ModelError, match="hv1: no uplink"):
        uplink(site, "hv1")


def test_routes_and_default_route(site):
    assert routes(site, "hv1") == (Route("203.0.113.0/24", "192.0.2.1"),)
    assert default_route(site, "hv1").segment == "admin"
    # A lease beats a static attachment behind the hypervisor.
    assert default_route(site, "jump").segment == "office"
    assert default_route(site, "fw").segment == "uplink"
    assert default_route(site, "ups1").segment == "admin"


def test_accept_ra_is_the_management_interface_only(site, second):
    assert accept_ra(site, "hv1") == ["vmbr0"]
    assert accept_ra(site, "store") == []
    assert accept_ra(second, "hv1") == []


def test_accept_ra_on_a_slaac_segment(copy):
    """fix-9: a segment whose router announces makes its interfaces accept and autoconfigure;
    the node's bridge on it is no longer turned off. The host switch still wins."""
    copy.replace("segments.yml", "  role: internal\n  vlan: 20\n",
                 "  role: internal\n  vlan: 20\n  slaac: true\n")
    s = copy.load()
    assert accept_ra(s, "hv1") == ["vmbr0", "vmbr2"]
    assert accept_ra(s, "store") == ["net0"]
    bridges = {b["name"]: b["accept_ra"] for b in proxmox_network(s, "hv1")["bridges"]}
    assert (bridges["vmbr1"], bridges["vmbr2"]) == (False, True)
    copy.append("hosts/store.yml", "accept_ra: false\n")
    assert accept_ra(copy.load(), "store") == []


def test_slaac_is_a_flag(copy):
    copy.replace("segments.yml", "  role: internal\n  vlan: 20\n",
                 "  role: internal\n  vlan: 20\n  slaac: maybe\n")
    fails(copy, "segment office")


def test_an_interface_without_a_known_address_says_how_it_gets_one(site, second):
    assert address_source(site, "spoke1") == {"eth0": "provider"}
    assert address_source(second, "lab1") == {"eno9": "dhcp"}
    assert address_source(site, "fw") == {}


def test_unattached(site):
    assert [i.name for i in unattached(site, "desk1")] == ["wl0", "fb0", "tp0"]
    assert [i.name for i in unattached(site, "desk1", role="field")] == ["fb0"]
    assert unattached(site, "fw") == []
    assert [i.name for i in unattached(site, "spoke1")] == ["eth0"]


def test_wireguard_peers(site):
    assert wireguard_peers(site, "fw", "wg0") == [
        Peer("spoke1", "wg0", ("198.51.100.128/26", "2001:db8:0:40::/64"), None, None, None)]
    assert wireguard_peers(site, "spoke1", "wg0") == [
        Peer("fw", "wg0", ("192.0.2.0/26", "2001:db8:0:10::/64", "192.0.2.64/26",
                           "2001:db8:0:20::/64"), "198.51.100.194", 51820, 25)]
    with pytest.raises(ModelError, match="fw: no wireguard interface lan0"):
        wireguard_peers(site, "fw", "lan0")


@pytest.mark.parametrize("rel, old, new, problem", [
    ("hosts/desk1.yml", "match: {driver: iwlwifi, wireless: true}",
     'mac: "02:00:00:00:03:09", match: {driver: iwlwifi}',
     "interface wl0: match is for an interface without a MAC to pin by; not both"),
    ("hosts/desk1.yml", "{name: wl0, type: wireless, match: {driver: iwlwifi, wireless: true}}",
     "{name: wl0, type: wireless}", "interface wl0: a radio is pinned by its MAC"),
    ("hosts/desk1.yml", "role: field", "role: sensor", "role 'sensor' is not one of"),
    ("hosts/fw.yml", "key: opt3", "key: opt2", "interface key opt2 written twice"),
    ("hosts/fw.yml", "key: opt4", "key: dmz", "key 'dmz' is wan, lan or opt<N>"),
    ("hosts/hv1.yml", "mtu: 9000", "mtu: 9000\n    key: lan",
     "interface lan0: an interface key belongs to an appliance"),
    ("hosts/hv1.yml", "switch: sw1", "switch: desk1",
     "far_end switch desk1 is no device or appliance"),
    ("hosts/hv1.yml", "mtu: 9000", "mtu: 9000\n    listen_port: 51820",
     "listen_port and peers belong to a wireguard interface"),
    ("hosts/hv1.yml", "mtu: 9000", "mtu: 9000\n    mode: active-backup",
     "mode and primary belong to a bond"),
    ("hosts/hv1.yml", "gateway: 192.0.2.1}", "gateway: 198.51.100.65}",
     "route 203.0.113.0/24 via 198.51.100.65, which is on none of its segments"),
    ("hosts/hv1.yml", '"41:00.1"', '"41:00"', "passthrough '41:00' is not a PCI address"),
    ("hosts/hv1.yml", "sriov: false", "iommu: false",
     "bios iommu False contradicts hardware generic-server, which requires True"),
    ("hosts/hv1.yml", "sriov: false", "fan_curve: quiet", "bios: unknown key(s) fan_curve"),
    ("hosts/fw.yml", "{host: spoke1, allowed: [remote]}", "{host: desk1, allowed: [remote]}",
     "peer desk1 is no host with a wireguard interface"),
    # lab-fix-b: a tunnel has no NIC behind it
    ("hosts/fw.yml", "type: wireguard\n    key: opt4",
     'type: wireguard\n    mac: "02:00:00:00:0f:04"\n    key: opt4',
     "interface wg0: a tunnel (wireguard) has no NIC and no MAC of its own"),
    ("hosts/spoke1.yml", "{name: wgb, type: wireguard}",
     '{name: wgb, type: ipsec, mac: "02:00:00:00:0f:05"}',
     "interface wgb: a tunnel (ipsec) has no NIC and no MAC of its own"),
    ("hosts/spoke1.yml", "{name: wgb, type: wireguard}",
     "{name: wgb, type: ipsec, listen_port: 500}",
     "listen_port and peers belong to a wireguard interface"),
    ("hosts/spoke1.yml", "endpoint: {segment: uplink}", "endpoint: {segment: backend}",
     "peer fw holds no address on backend to be dialled on"),
    ("segments.yml", "gateway6: fe80::1", "gateway6: 2001:db8::1",
     "gateway6 2001:db8::1 is neither link-local nor in prefix6 2001:db8:0:40::/64"),
])
def test_network_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_a_ports_role_is_independent_of_how_it_is_addressed(copy):
    """lab-fix-a: a field port with a static address, or one with an attachment, keeps its
    role; lldp leaves every port with a role out, `unattached` lists the address-less ones."""
    from fundament_model.bindings import bind_lldp

    copy.replace("hosts/desk1.yml", "static: 203.0.113.1/24, mtu: 9000}",
                 "static: 203.0.113.1/24, mtu: 9000, role: field}")
    copy.append("attachments/backend.yml", '4: {owner: desk1, interface: fb0, static: true}\n')
    site = copy.load()
    assert bind_lldp(site, "desk1")["lldp_interface_pattern"] == "*,!fb0,!cam0,!tp0"
    assert [i.name for i in unattached(site, "desk1", role="field")] == []


def test_two_static_gateways_need_a_default_route(copy):
    copy.replace("hosts/hv1.yml", "default_route: admin\n", "")
    fails(copy, "machine hv1: static attachments on admin, office each have a gateway; say "
                "default_route")
    copy.append("hosts/hv1.yml", "default_route: office\n")
    assert default_route(copy.load(), "hv1").segment == "office"


def test_a_default_route_needs_an_address_behind_a_gateway(copy):
    copy.replace("hosts/hv1.yml", "default_route: admin", "default_route: backend")
    fails(copy, "machine hv1: default_route backend is no segment the host holds an address "
                "on behind a gateway")


def test_two_leases_need_an_uplink(copy):
    copy.append("attachments/guest.yml", '20: {owner: desk1, interface: fb0}\n')
    copy.replace("hosts/desk1.yml", "role: field, ", "")
    fails(copy, "machine desk1: leases on two segments; mark the uplink interface")


def test_a_bios_policy_needs_a_hardware_profile(copy):
    copy.append("hosts/store.yml", "bios: {sriov: true}\n")
    fails(copy, "container store: a BIOS policy needs the host's hardware profile")


# lab-fix-b: the appliance terminates a VPN on an interface with no NIC

def test_an_appliance_gateways_a_vpn_segment_on_a_tunnel_interface_without_a_nic(copy):
    copy.replace("hosts/fw.yml", "names:\n", "  - {name: ipsec0, type: ipsec, key: opt5}\nnames:\n")
    copy.replace("attachments/remote.yml", "1: {owner: fw, interface: wg0, static: true}",
                 "1: {owner: fw, interface: ipsec0, static: true}")
    site = copy.load()
    rec = next(a for a in site_addresses(site) if a.owner == "fw" and a.segment == "remote")
    assert (rec.interface, rec.mac) == ("ipsec0", None)
    assert served_segments(site, "fw")["remote"] == "opt5"
    # The seed carries the cabled ports alone; the tunnel is the converge's or the export's.
    assert "opt5" not in [i["name"] for i in seed_interfaces(site, "fw")]
