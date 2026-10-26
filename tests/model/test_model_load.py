"""The loader on the fixture site, and the twin that rebinds its networks."""

from __future__ import annotations

from fundament_model import (
    addresses,
    flows_between_segments,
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
    assert list(site.segments) == ["admin", "office", "guest", "backend", "remote"]
    assert site.segments["remote"].roles == ("vpn",)
    assert site.segments["guest"].network6 is None
    assert sorted(site.hosts) == ["desk1", "fw", "hv1", "jump", "store", "ups1"]
    assert {h.kind for h in site.hosts.values()} == {"appliance", "machine", "container",
                                                     "device"}
    assert site.hosts["ups1"].ports is None
    assert site.hosts["store"].placement.vmid == 201
    assert sorted(site.services) == ["bastion", "files", "node-metrics"]
    assert sorted(site.groups) == ["operators", "staff", "visitors"]
    assert [f.name for f in site.flows] == ["manage", "visitors-to-bastion", "staff-to-files",
                                           "scrape", "visitors-not-admin"]
    assert sorted(site.identity.groups) == ["admins", "files-users", "staff"]
    assert site.identity.access["workstation"] == ("staff", "admins")
    assert sorted(site.storage.shares) == ["homes"]
    assert sorted(site.jobs) == ["homes-snapshot"]


def test_a_loaded_catalogue_is_accepted_in_place_of_its_directory(catalogue_dir, sites_dir):
    catalogue = load_catalogue(catalogue_dir)
    assert "nfs" in catalogue.service_types
    assert load_site(sites_dir / "example", catalogue).catalogue is catalogue


def test_the_twin_keeps_names_and_indices_and_moves_addresses(site, twin):
    assert twin.info.name == "example-twin"
    assert twin.info.base_domain == site.info.base_domain
    for host in site.hosts:
        assert [n.fqdn for n in names(twin, host)] == [n.fqdn for n in names(site, host)]
        assert ([(a.segment, a.index, a.port) for a in addresses(twin, host)]
                == [(a.segment, a.index, a.port) for a in addresses(site, host)])
    here = {(a.segment, a.index): (a.address, a.address6) for a in addresses(site, "store")}
    there = {(a.segment, a.index): (a.address, a.address6) for a in addresses(twin, "store")}
    assert here[("office", 2)] == ("192.0.2.66", "2001:db8:0:20::66")
    assert there[("office", 2)] == ("198.51.100.66", "2001:db8:1:20::66")
    assert there[("backend", 2)] == ("192.0.2.2", None)
    fw_remote = [a for a in addresses(twin, "fw") if a.segment == "remote"]
    assert [(a.address, a.address6) for a in fw_remote] == [("192.0.2.129", None)]


def test_the_twin_renders_its_own_networks_into_the_rules(twin):
    first = flows_between_segments(twin)[0]
    assert (first.flow, first.interface, first.sources, first.destinations) == (
        "visitors-not-admin", "guest", ("198.51.100.128/26",), ("198.51.100.0/26",))
