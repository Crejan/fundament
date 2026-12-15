"""A cloud hub that is a Proxmox node: its management is reachable over the tunnel alone."""

from __future__ import annotations

import ipaddress

from fundament_model.bindings import (
    bind_cloud_hub_firewall,
    bind_cloud_hub_listener_check,
    bind_proxmox_listeners,
)
from fundament_model.masquerade import host_rules
from fundament_model.profile_table import role_list
from fundament_model.resolve import site_addresses


def _hub(copy):
    host = copy.data("hosts/anchor1.yml")
    host["classes"] = ["managed", "cloud-hub", "hypervisor"]
    copy.write("hosts/anchor1.yml", host)
    return copy.load()


def test_a_cloud_hubs_management_is_reachable_only_over_the_vpn(copy):
    """The web interface and the SPICE proxy are admitted to the admin sources at the hub's
    address on the tunnel, on the tunnel interface only; the daemons bind that address; and no
    management port is in the set the check lets listen on a public address."""
    site = _hub(copy)
    tunnel = next(a for a in site_addresses(site) if a.owner == "anchor1" and a.interface == "wgn")
    admin = {str(site.segments[s].prefix) for s in site.groups["admin-sources"].segments}

    rules = [r for r in host_rules(site, "anchor1") if r.origin == "pve-management"]
    assert {(r.proto, r.ports.first) for r in rules} == {("tcp", 3128), ("tcp", 8006)}
    assert {d for r in rules for d in r.destinations} == {f"{tunnel.address}/32"}
    sources = {s for r in rules for s in r.sources}
    assert sources and all(
        any(ipaddress.ip_network(s).subnet_of(ipaddress.ip_network(a)) for a in admin)
        or s == str(site.info.controller) for s in sources), sources

    firewall = bind_cloud_hub_firewall(site, "anchor1")
    assert {row["port"] for row in firewall["cloud_hub_firewall_management"]} == {"3128", "8006"}
    assert firewall["cloud_hub_firewall_ssh_interface"] == "wgn"

    bound = bind_proxmox_listeners(site, "anchor1")
    assert bound["proxmox_listeners_address"] == tunnel.address
    assert bound["proxmox_listeners_tunnel_unit"] == "wg-quick@wgn.service"

    check = bind_cloud_hub_listener_check(site, "anchor1")
    assert tunnel.address in check["cloud_hub_listener_check_private"]
    assert not {"tcp/8006", "tcp/3128", "tcp/111", "tcp/25"} & set(
        check["cloud_hub_listener_check_public"])
    assert {"fundament.virt.proxmox_listeners", "fundament.cloud.cloud_hub_listener_check"} <= {
        r.role for r in role_list(site, "anchor1")}
