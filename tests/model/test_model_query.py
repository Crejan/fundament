"""Every query on the fixture site, with the exact values the fixture yields."""

from __future__ import annotations

import pytest

from fundament_model import (
    DhcpOptions,
    Export,
    ModelError,
    Mount,
    PortRange,
    ScrapeTarget,
    address,
    addresses,
    containers,
    dhcp_options,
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
    assert address(site, "hv1", "admin", interface="bmc") == "192.0.2.11"
    assert address(site, "fw", "remote", family=6) == "2001:db8:0:40::129"


def test_address_fails_naming_host_and_segment(site):
    with pytest.raises(ModelError, match="desk1 on admin: 0 attachment"):
        address(site, "desk1", "admin")
    with pytest.raises(ModelError, match="store on backend: no IPv6 address"):
        address(site, "store", "backend", family=6)
    with pytest.raises(ModelError, match="no host ghost"):
        address(site, "ghost", "admin")


def test_addresses(site):
    assert [(a.segment, a.index, a.interface, a.address, a.address6, a.mac, a.lease)
            for a in addresses(site, "hv1")] == [
        ("admin", 10, "vmbr0", "192.0.2.10", "2001:db8:0:10::10", "02:00:00:00:01:01", True),
        ("admin", 11, "bmc", "192.0.2.11", "2001:db8:0:10::11", "02:00:00:00:01:02", True),
        ("office", 5, "vmbr2", "192.0.2.69", "2001:db8:0:20::69", "02:00:00:00:01:01", True),
        ("backend", 1, "vmbr1", "198.51.100.1", None, None, False),
    ]
    assert [(a.segment, a.interface, a.mac, a.lease) for a in addresses(site, "ups1")] == [
        ("admin", None, "02:00:00:00:04:01", True)]
    # The gateway is the DHCP server and reserves nothing for itself.
    assert {a.lease for a in addresses(site, "fw")} == {False}


def test_names(site):
    def base(host):
        return [n for n in names(site, host) if n.suffix is None]

    assert [(n.fqdn, n.address, n.address6) for n in base("store")] == [
        ("files.example.org", "192.0.2.66", "2001:db8:0:20::66"),
        ("store.example.org", "192.0.2.66", "2001:db8:0:20::66"),
        ("store.office.example.org", "192.0.2.66", "2001:db8:0:20::66"),
    ]
    assert [n.fqdn for n in base("hv1")] == [
        "hv1-bmc.admin.example.org", "hv1.admin.example.org", "hv1.office.example.org"]
    assert [(n.fqdn, n.address) for n in base("fw")] == [
        ("fw.admin.example.org", "192.0.2.1"), ("fw.guest.example.org", "192.0.2.129"),
        ("fw.office.example.org", "192.0.2.65"),
        ("gw.example.org", "192.0.2.1"), ("vpn.example.org", "198.51.100.194")]


def test_containers(site):
    assert [(h.name, h.placement.vmid) for h in containers(site, "hv1")] == [
        ("store", 201), ("jump", 202), ("dir1", 203), ("acme1", 204), ("vm1", 301)]
    assert containers(site, "desk1") == []


def test_hosts_with_class_follows_implied_classes(site):
    assert hosts_with_class(site, "managed") == ["anchor1", "desk1", "dir1", "hv1", "jump",
                                                 "spoke1", "store"]
    assert hosts_with_class(site, "bastion") == ["jump"]
    # product profiles first, table order
    assert profiles(site, "hv1") == ("base", "storage", "hypervisor", "network-machine",
                                 "observability", "rack")


def test_services_on(site):
    assert services_on(site, "store") == ["files", "handbook", "login", "logs", "metrics",
                                          "node-metrics", "sshd"]
    assert services_on(site, "jump") == ["bastion", "node-metrics", "proxy", "seats", "sshd",
                                         "wiki"]
    assert services_on(site, "fw") == ["dhcp", "resolver", "time", "wg-listen"]
    assert services_on(site, "hv1") == ["netboot", "node-metrics", "sshd"]


def test_providers(site):
    assert providers(site, "files") == ["store"]
    assert providers(site, "bastion") == ["jump"]
    assert providers(site, "node-metrics") == ["anchor1", "desk1", "dir1", "hv1", "jump",
                                               "spoke1", "store"]


def test_endpoints(site):
    assert endpoints(site, "files") == (
        Endpoint("files", "nfs", "tcp", PortRange(2049, 2049), ("office",)),)
    assert endpoints(site, "node-metrics") == (
        Endpoint("node-metrics", "metrics", "tcp", PortRange(9100, 9100), ()),)
    assert endpoints(site, "bastion") == (
        Endpoint("bastion", "ssh", "tcp", PortRange(22, 22), ("office",)),
        Endpoint("bastion", "echo", "icmp", None, ("office",)),
        Endpoint("bastion", "echo6", "icmpv6", None, ("office",)),
    )


def test_dhcp_options_derive_from_the_dhcp_and_boot_services(site):
    assert dhcp_options(site, "admin") == DhcpOptions(
        segment="admin", servers=("192.0.2.1",), routers="192.0.2.1",
        domain_name="admin.example.org", next_server="192.0.2.10",
        boot_files=(("bios", "undionly.kpxe"), ("efi", "shimx64.efi")),
        search=("admin.example.org", "example.org"), dns=("192.0.2.1",), ntp=("192.0.2.1",))
    # No time server on the guest segment: the provider's address the flows admit.
    assert dhcp_options(site, "guest") == DhcpOptions(
        segment="guest", servers=("192.0.2.129",), routers="192.0.2.129",
        domain_name="guest.example.org", next_server=None, boot_files=(),
        search=("guest.example.org", "example.org"), dns=("192.0.2.129",),
        ntp=("192.0.2.65",))
    assert dhcp_options(site, "office").search == ("office.example.org", "admin.example.org",
                                                   "example.org")
    with pytest.raises(ModelError, match="segment backend: has no pool"):
        dhcp_options(site, "backend")


def test_segments_by_role_gateway_and_pool(site):
    assert segments_with_role(site, "vpn") == ["remote"]
    assert segments_with_role(site, "management") == ["admin"]
    assert gateway(site, "office") == ("192.0.2.65", "2001:db8:0:20::65")
    assert gateway(site, "guest") == ("192.0.2.129", None)
    # hv1's static row at index 5 is a gap; a leasing row's reservation stays inside.
    assert dhcp_pool(site, "office") == [("192.0.2.66", "192.0.2.68"),
                                         ("192.0.2.70", "192.0.2.126")]
    assert segments_with_role(site, "public") == ["uplink"]
    with pytest.raises(ModelError, match="segment backend: has no pool"):
        dhcp_pool(site, "backend")


def test_scrape_targets(site):
    T = ScrapeTarget
    desk = ("directory-client", "laptop", "managed", "workstation")
    joined = ("directory-client", "managed")
    # `classes` are the implied-included classes, sorted: the inventory's set.
    assert scrape_targets(site) == [
        T("directory", "ipa-access", "dir1", "office", "192.0.2.68", 9105, "/metrics", "dir1",
          "hv1", ("directory-server", "managed")),
        T("node-metrics", "node", "anchor1", "admin", "192.0.2.20", 9100, "/metrics", "anchor1",
          None, ("managed",)),
        T("node-metrics", "node", "desk1", "office", "192.0.2.84", 9100, "/metrics", "desk1",
          None, desk),
        T("node-metrics", "node", "dir1", "office", "192.0.2.68", 9100, "/metrics", "dir1",
          "hv1", ("directory-server", "managed")),
        T("node-metrics", "node", "hv1", "admin", "192.0.2.10", 9100, "/metrics", "hv1", None,
          ("hypervisor", "managed", "rack-server")),
        T("node-metrics", "node", "jump", "office", "192.0.2.67", 9100, "/metrics", "jump",
          "hv1", ("bastion", *joined)),
        T("node-metrics", "node", "spoke1", "remote", "198.51.100.138", 9100, "/metrics",
          "spoke1", None, ("edge-node", "managed")),
        T("node-metrics", "node", "store", "office", "192.0.2.66", 9100, "/metrics", "store",
          "hv1", ("directory-client", "file-server", "idp-server", "managed")),
        T("metrics", "prometheus", "store", "office", "192.0.2.66", 9090, "/prometheus/metrics",
          "store", "hv1", ("directory-client", "file-server", "idp-server", "managed")),
    ]


def test_shares_for_class(site):
    assert shares_for_class(site, "workstation") == [
        Mount("homes", "store.example.org", "/srv/homes", "/home", "krb5p", ("hard",)),
        Mount("user-scratch", "store.example.org", "/srv/user-scratch", "/scratch", "krb5p",
              ())]
    assert shares_for_class(site, "hypervisor") == [
        Mount("scratch", "store.office.example.org", "/srv/scratch", "/scratch", "sys", ())]


def test_exports_on(site):
    assert exports_on(site, "store") == [Export(
        "homes", "/srv/homes",
        ("192.0.2.0/26", "192.0.2.64/26", "198.51.100.128/26",
         "2001:db8:0:10::/64", "2001:db8:0:20::/64", "2001:db8:0:40::/64"),
        "krb5p", "tank/homes"), Export(
        "scratch", "/srv/scratch", ("192.0.2.64/26", "2001:db8:0:20::/64"), "sys", None), Export(
        "user-scratch", "/srv/user-scratch",
        ("192.0.2.0/26", "192.0.2.64/26", "198.51.100.128/26",
         "2001:db8:0:10::/64", "2001:db8:0:20::/64", "2001:db8:0:40::/64"),
        "krb5p", "nas/scratch")]
    assert exports_on(site, "hv1") == []
