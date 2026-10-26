"""The loader on the fixture site, a second independent site, and the keys."""

from __future__ import annotations

from fundament_model import (
    addresses,
    entity_keys,
    key,
    load_catalogue,
    load_site,
    names,
)


def test_the_example_site_loads_every_entity(site):
    assert site.info.name == "example"
    assert site.info.base_domain == "example.org"
    assert site.info.realm == "EXAMPLE.ORG"
    assert site.info.prefix == "fnd"
    assert sorted(site.info.providers) == ["offsite-backup", "public-dns"]
    assert list(site.segments) == ["admin", "office", "guest", "backend", "remote", "uplink"]
    assert [s.role for s in site.segments.values()] == [
        "management", "internal", "guest", "backend", "vpn", "public"]
    assert site.segments["guest"].prefix6 is None
    assert sorted(site.hosts) == ["desk1", "fw", "hv1", "jump", "store", "ups1"]
    assert {h.kind for h in site.hosts.values()} == {"appliance", "machine", "container",
                                                     "device"}
    assert site.hosts["ups1"].interfaces is None
    assert [(i.name, i.type, i.parent) for i in site.hosts["fw"].interfaces][2] == (
        "vlan10", "vlan", "lan0")
    assert site.hosts["store"].placement.chassis == {"memory": 2048, "vcpus": 2, "disk": 8}
    assert sorted(site.services) == ["bastion", "dhcp", "files", "netboot", "node-metrics"]
    assert site.services["bastion"].exposure.segment == "uplink"
    assert sorted(site.groups) == ["operators", "staff", "visitors"]
    assert [f.name for f in site.flows] == ["manage", "visitors-to-bastion", "staff-to-files",
                                           "scrape", "visitors-not-admin"]
    assert site.flows[0].description == "Operators reach everything on the management segment."
    assert sorted(site.identity.groups) == ["admins", "files-users", "staff"]
    assert site.identity.access["workstation"] == ("staff", "admins")
    assert sorted(site.storage.shares) == ["homes"]
    assert sorted(site.jobs) == ["homes-snapshot"]


def test_the_catalogue_carries_manufacturer_model_and_ranges(catalogue_dir):
    catalogue = load_catalogue(catalogue_dir)
    server = catalogue.hardware["generic-server"]
    assert (server.manufacturer, server.model) == ("Example Systems", "ES-1100")
    media = {e.name: e for e in catalogue.service_types["media-relay"].endpoints}
    assert str(media["media"].ports) == "49152-49407"
    echo = {e.name: e for e in catalogue.service_types["ssh-bastion"].endpoints}["echo"]
    assert (echo.proto, echo.ports) == ("icmp", None)


def test_a_loaded_catalogue_is_accepted_in_place_of_its_directory(catalogue_dir, sites_dir):
    catalogue = load_catalogue(catalogue_dir)
    assert load_site(sites_dir / "example", catalogue).catalogue is catalogue


def test_a_second_site_keeps_names_and_indices_and_has_its_own_addresses(site, second):
    def relative(s, host):
        return [n.fqdn.removesuffix("." + s.info.base_domain) for n in names(s, host)]

    assert second.info.base_domain == "example.net"
    for host in site.hosts:
        assert relative(second, host) == relative(site, host)
        assert ([(a.segment, a.index, a.interface) for a in addresses(second, host)]
                == [(a.segment, a.index, a.interface) for a in addresses(site, host)])
    here = {(a.segment, a.index): (a.address, a.address6) for a in addresses(site, "store")}
    there = {(a.segment, a.index): (a.address, a.address6) for a in addresses(second, "store")}
    assert here[("office", 2)] == ("192.0.2.66", "2001:db8:0:20::66")
    assert there[("office", 2)] == ("198.51.100.66", "2001:db8:1:20::66")
    assert there[("backend", 2)] == ("192.0.2.2", None)


def test_every_entity_has_one_site_qualified_key(site, second):
    keys = entity_keys(site)
    assert key(site, "interface", "fw", "vlan10") == "example/interface/fw/vlan10"
    assert keys["example/interface/fw/vlan10"].type == "vlan"
    assert keys["example/attachment/office/2"].owner == "store"
    assert keys["example/endpoint/bastion/echo"].proto == "icmp"
    assert keys["example/dataset/tank/homes"].quota == "200G"
    assert {k.split("/")[1] for k in keys} == {
        "site", "segment", "attachment", "host", "interface", "service", "endpoint",
        "source-group", "flow", "identity-group", "pool", "dataset", "share", "job"}
    assert all(k.startswith("example/") for k in keys)
    assert not set(keys) & set(entity_keys(second))
