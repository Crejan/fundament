"""Every query on the fixture site, with the exact values the fixture yields."""

from __future__ import annotations

import pytest
from fundament_model import (
    Export,
    ModelError,
    Mount,
    ScrapeTarget,
    address,
    addresses,
    containers,
    dhcp_pool,
    endpoints,
    exports_on,
    gateway,
    hosts_with_class,
    names,
    profiles,
    providers,
    scrape_targets,
    segments_with_role,
    services_on,
    shares_for_class,
)
from fundament_model.entities import Endpoint


def test_address(site):
    assert address(site, "store", "office") == "192.0.2.66"
    assert address(site, "store", "office", family=6) == "2001:db8:0:20::66"
    assert address(site, "store", "office", cidr=True) == "192.0.2.66/26"
    assert address(site, "jump", "office", family=6) == "2001:db8:0:20::a"
    assert address(site, "hv1", "admin") == "192.0.2.10"
    assert address(site, "hv1", "admin", port="bmc") == "192.0.2.11"
    assert address(site, "fw", "remote", family=6) == "2001:db8:0:40::129"


def test_address_fails_naming_host_and_segment(site):
    with pytest.raises(ModelError, match="desk1 on admin: 0 attachment"):
        address(site, "desk1", "admin")
    with pytest.raises(ModelError, match="store on backend: no IPv6 address"):
        address(site, "store", "backend", family=6)
    with pytest.raises(ModelError, match="no host ghost"):
        address(site, "ghost", "admin")


def test_addresses(site):
    assert [(a.segment, a.index, a.port, a.address, a.address6, a.mac, a.lease)
            for a in addresses(site, "hv1")] == [
        ("admin", 10, "vmbr0", "192.0.2.10", "2001:db8:0:10::10", "02:00:00:00:01:01", True),
        ("admin", 11, "bmc", "192.0.2.11", "2001:db8:0:10::11", "02:00:00:00:01:02", True),
        ("backend", 1, "vmbr1", "198.51.100.1", None, None, False),
    ]
    assert [(a.segment, a.port, a.mac, a.lease) for a in addresses(site, "ups1")] == [
        ("admin", None, "02:00:00:00:04:01", True)]
    # The gateway is the DHCP server and reserves nothing for itself.
    assert {a.lease for a in addresses(site, "fw")} == {False}


def test_names(site):
    assert [(n.fqdn, n.address, n.address6) for n in names(site, "store")] == [
        ("files.example.org", "192.0.2.66", "2001:db8:0:20::66"),
        ("store.example.org", "192.0.2.66", "2001:db8:0:20::66"),
        ("store.office.example.org", "192.0.2.66", "2001:db8:0:20::66"),
    ]
    assert [n.fqdn for n in names(site, "hv1")] == [
        "hv1-bmc.admin.example.org", "hv1.admin.example.org"]
    assert [(n.fqdn, n.address) for n in names(site, "fw")] == [
        ("fw.admin.example.org", "192.0.2.1"), ("fw.guest.example.org", "192.0.2.129"),
        ("fw.office.example.org", "192.0.2.65"), ("gw.example.org", "192.0.2.1")]


def test_containers(site):
    assert [(h.name, h.placement.vmid) for h in containers(site, "hv1")] == [
        ("store", 201), ("jump", 202)]
    assert containers(site, "desk1") == []


def test_hosts_with_class_follows_implied_classes(site):
    assert hosts_with_class(site, "managed") == ["desk1", "hv1", "jump", "store"]
    assert hosts_with_class(site, "bastion") == ["jump"]
    assert profiles(site, "hv1") == ("base", "hypervisor", "zfs")


def test_services_on(site):
    assert services_on(site, "store") == ["files", "node-metrics"]
    assert services_on(site, "jump") == ["bastion", "node-metrics"]
    assert services_on(site, "fw") == []


def test_providers(site):
    assert providers(site, "files") == ["store"]
    assert providers(site, "bastion") == ["jump"]
    assert providers(site, "node-metrics") == ["desk1", "hv1", "jump", "store"]


def test_endpoints(site):
    assert endpoints(site, "files") == (Endpoint("files", "nfs", 2049, "tcp", "office"),)
    assert endpoints(site, "node-metrics") == (
        Endpoint("node-metrics", "metrics", 9100, "tcp", None),)


def test_segments_by_role_gateway_and_pool(site):
    assert segments_with_role(site, "vpn") == ["remote"]
    assert segments_with_role(site, "management") == ["admin"]
    assert gateway(site, "office") == ("192.0.2.65", "2001:db8:0:20::65")
    assert gateway(site, "guest") == ("192.0.2.129", None)
    assert dhcp_pool(site, "office") == [("192.0.2.66", "192.0.2.126")]
    with pytest.raises(ModelError, match="segment backend: not leased"):
        dhcp_pool(site, "backend")


def test_scrape_targets(site):
    assert scrape_targets(site) == [
        ScrapeTarget("node-metrics", "node", "desk1", "office", "192.0.2.84", 9100, "/metrics"),
        ScrapeTarget("node-metrics", "node", "hv1", "admin", "192.0.2.10", 9100, "/metrics"),
        ScrapeTarget("node-metrics", "node", "jump", "office", "192.0.2.67", 9100, "/metrics"),
        ScrapeTarget("node-metrics", "node", "store", "office", "192.0.2.66", 9100, "/metrics"),
    ]


def test_shares_for_class(site):
    assert shares_for_class(site, "workstation") == [
        Mount("homes", "store.office.example.org", "/srv/homes", "/home", "krb5p", ("hard",))]
    assert shares_for_class(site, "hypervisor") == []


def test_exports_on(site):
    assert exports_on(site, "store") == [Export(
        "homes", "/srv/homes",
        ("192.0.2.0/26", "192.0.2.64/26", "198.51.100.128/26",
         "2001:db8:0:10::/64", "2001:db8:0:20::/64", "2001:db8:0:40::/64"),
        "krb5p", "tank/homes")]
    assert exports_on(site, "hv1") == []
