"""home-fix-a2: a zoned extra name, first-label suffixes for every name, an acknowledged
plaintext upstream, the node's wake-on-LAN record."""

from __future__ import annotations

import pytest

from fundament_model import ModelError, names
from fundament_model.bindings import bind_proxmox
from fundament_model.edge import public_records, publications


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError) as caught:
        copy.load()
    assert any(problem in p for p in caught.value.problems), caught.value.problems


def test_a_zoned_extra_name_lands_under_its_segments_zone(copy):
    copy.replace("hosts/store.yml", "  - {name: files}\n", "  - {name: files, zoned: true}\n")
    store = {n.fqdn: n for n in names(copy.load(), "store")}
    assert "files.office.example.org" in store and "files.example.org" not in store
    assert store["files.intra.example"].address == store["files.office.example.org"].address


def test_an_unzoned_extra_name_stays_under_the_base_domain(site):
    # The realm's CA name: the directory's convention, never a zone.
    assert "ipa-ca.example.org" in {n.fqdn for n in names(site, "dir1")}


def test_a_dotted_extra_name_is_relative_and_answers_its_first_label(copy):
    copy.replace("hosts/store.yml", "  - {name: files}\n", "  - {name: pub.docs, at: office}\n")
    store = {n.fqdn for n in names(copy.load(), "store")}
    assert {"pub.docs.example.org", "pub.intra.example"} <= store
    assert not [n for n in store if n.endswith("docs.intra.example")]


def test_a_published_name_answers_its_first_label_under_a_suffix(site):
    jump = {n.fqdn for n in names(site, "jump")}
    assert "wiki.intra.example" in jump


def test_a_zoned_name_needs_a_zone(copy):
    copy.replace("hosts/fw.yml", "{name: vpn, at: uplink, public: true}",
                 "{name: vpn, at: uplink, public: true, zoned: true}")
    fails(copy, "appliance fw name vpn: zoned, but segment uplink has no zone")


def test_a_zoned_public_name_is_the_public_record(copy):
    copy.replace("segments.yml", "  role: public\n", "  role: public\n  zone: edge\n")
    copy.replace("hosts/fw.yml", "{name: vpn, at: uplink, public: true}",
                 "{name: vpn, at: uplink, public: true, zoned: true}")
    records = {(r.name, r.type) for r in public_records(copy.load()).records}
    assert ("vpn.edge", "A") in records and ("vpn", "A") not in records


# --- upstream_tls: plain -----------------------------------------------------------------


def _handbook_on_office(copy, tls: str) -> None:
    copy.replace("services.yml", "static-site\n  provided_by: {host: store}\n  segments: [backend]",
                 "static-site\n  provided_by: {host: store}\n  segments: [office]")
    copy.replace("services.yml", "{names: [handbook], via: proxy, auth: {oidc: {groups: [team]}}, "
                 "rate_limit: general}", "{names: [handbook], via: proxy, auth: {oidc: {groups: "
                 "[team]}}, rate_limit: general" + tls + "}")


def test_a_plain_upstream_off_the_backend_is_refused_unless_acknowledged(copy):
    _handbook_on_office(copy, "")
    fails(copy, "a plain upstream runs on a backend segment or on the proxy itself; say "
                "upstream_tls (plain:")


def test_an_acknowledged_plain_upstream_passes_unchanged(copy):
    _handbook_on_office(copy, ", upstream_tls: plain")
    site = copy.load()
    handbook = next(p for p in publications(site, "proxy") if p.service == "handbook")
    assert handbook.routes[0].upstream == "http://192.0.2.66:8445"


# --- the node's wake-on-LAN record -------------------------------------------------------


def test_the_node_records_the_mac_boot_sets_wake_on_lan_on(site):
    assert bind_proxmox(site, "hv1")["proxmox_wakeonlan_mac"] == "02:00:00:00:01:01"


def test_a_node_without_wol_records_no_mac(copy):
    copy.replace("catalogue/hardware/generic-server.yml", "wol: true\n", "")
    assert bind_proxmox(copy.load(), "hv1")["proxmox_wakeonlan_mac"] == ""
