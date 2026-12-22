"""The loader on the fixture site, a second independent site, and the keys."""

from __future__ import annotations

import pytest

from fundament_model import ModelError, addresses, entity_keys, key, names
from fundament_model._check import SITE_NAME
from fundament_model.loader import load_site_info


def test_the_example_site_loads_every_entity(site):
    assert site.info.name == "example"
    assert site.info.base_domain == "example.org"
    assert site.info.realm == "EXAMPLE.ORG"
    assert sorted(site.info.providers) == ["certs", "cloudy", "dns-host", "mail-relay",
                                           "vault-box", "webspace"]
    assert list(site.segments) == ["admin", "office", "guest", "backend", "remote", "uplink",
                                   "nodes"]
    assert [s.role for s in site.segments.values()] == [
        "management", "internal", "guest", "backend", "vpn", "public", "node-tunnel"]
    assert site.segments["guest"].prefix6 is None
    assert sorted(site.hosts) == ["acme1", "anchor1", "desk1", "dir1", "fw", "hv1", "jump", "old1",
                                  "robot1", "spoke1", "store", "sw1", "ups1", "vm1"]
    assert {h.kind for h in site.hosts.values()} == {"appliance", "machine", "container",
                                                     "device", "cloud_vm", "vm"}
    assert site.hosts["ups1"].interfaces is None
    assert [(i.name, i.type, i.parent) for i in site.hosts["fw"].interfaces][2] == (
        "vlan10", "vlan", "lan0")
    assert site.hosts["store"].placement.chassis == {
        "memory": 2048, "vcpus": 2, "disk": 8, "swap": 512, "onboot": None,
        "startup": {"order": 1, "up": 30, "down": None}}
    assert sorted(site.services) == ["anchor", "bastion", "booking", "dhcp", "directory",
                                     "files", "handbook", "issuer", "login", "logs", "metrics",
                                     "netboot", "node-metrics", "pages", "proxy", "resolver",
                                     "seats", "sshd", "time", "wg-listen", "wiki"]
    assert site.services["bastion"].exposure.segment == "uplink"
    assert sorted(site.groups) == ["admin-sources", "operators", "ssh-forwarding-closed",
                                   "ssh-forwarding-open", "staff", "visitors"]
    assert [f.name for f in site.flows][:5] == ["manage", "visitors-to-bastion",
                                                "staff-to-files", "scrape", "visitors-not-admin"]
    assert site.flows[0].description == "Operators reach everything on the management segment."
    assert sorted(site.identity.groups) == ["admins", "directory-admins", "ent-cloud",
                                           "ent-network-admin", "ent-realtime-use",
                                           "ent-recovery", "ent-remote",
                                           "files-users", "team"]
    assert site.identity.access["workstation"] == ("team", "admins")
    assert sorted(site.storage.shares) == ["homes", "scratch", "user-scratch"]
    assert sorted(site.jobs) == ["homes-snapshot", "ipa-backup"]


def test_a_second_site_keeps_names_and_indices_and_has_its_own_addresses(site, second):
    published = {n for svc in site.services.values() for pub in svc.publish
                 for n in (*pub.names, *pub.aliases)}
    published |= {n for svc in site.services.values() for n in svc.params.get("redirects", {})}

    def relative(s, host):
        # The names both sites share: no extra suffix, no retired or public extra name.
        return [n.fqdn.removesuffix("." + s.info.base_domain) for n in names(s, host)
                if not (n.suffix or n.retired or n.public)
                and n.fqdn.split(".")[0] not in published and ".realm." not in n.fqdn]

    assert second.info.base_domain == "example.net"
    for host in sorted(set(site.hosts) & set(second.hosts)):
        assert relative(second, host) == relative(site, host)
        # The second site's IKEv2 pool is its own segment, absent from the first.
        assert ([(a.segment, a.index, a.interface) for a in addresses(second, host)
                 if a.segment in site.segments]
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
        "source-group", "flow", "identity-group", "pool", "dataset", "share", "job",
        "pve-storage", "image", "snapshot-policy", "volume", "repository", "pool-class",
        "backup", "grant", "account", "person", "estate", "relying-party", "person-profile"}
    assert entity_keys(second)["example-two/cluster/pair"].master == "hv1"
    assert all(k.startswith("example/") for k in keys)
    assert not set(keys) & set(entity_keys(second))


@pytest.mark.parametrize("name", ["1site", "site-", "a" * 33, "a_b", "Site"])
def test_a_site_name_is_one_a_persons_machine_takes(tmp_path, name):
    """The approval tools' grammar for a site's name, narrower than a slug."""
    (tmp_path / name).mkdir()
    (tmp_path / name / "site.yml").write_text(
        f'name: "{name}"\nbase_domain: example.org\nrealm: EXAMPLE.ORG\nrelease: "0.7.0"\n')
    with pytest.raises(ModelError, match="is no site name"):
        load_site_info(tmp_path / name)
    assert SITE_NAME.fullmatch("a" * 32) and SITE_NAME.fullmatch("a")


def test_a_site_cannot_rename_the_job_the_rule_packs_match(copy):
    assert copy.load().services["node-metrics"].monitoring.exporter == "node"
    copy.replace("services.yml", "monitoring: {via: [admin, office, remote]}",
                 "monitoring: {exporter: hosts, via: [admin, office, remote]}")
    with pytest.raises(ModelError,
                       match=r"service node-metrics monitoring: .*keeps node, not hosts"):
        copy.load()
