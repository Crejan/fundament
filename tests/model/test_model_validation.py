"""One test per validation rule: break one thing in a copy of the example site,
expect one ModelError that names where the problem is."""

from __future__ import annotations

import re

import pytest
from fundament_model import ModelError


def fails(copy, expected: str) -> ModelError:
    with pytest.raises(ModelError, match=re.escape(expected)) as caught:
        copy.load()
    return caught.value


def test_unknown_owner(copy):
    copy.append("attachments/office.yml", "30: {owner: ghost}\n")
    fails(copy, "attachments office 30: owner ghost is no host of the site")


def test_unknown_port(copy):
    copy.replace("attachments/office.yml", "20: {owner: desk1}", "20: {owner: desk1, port: eth9}")
    fails(copy, "attachments office 20: port eth9 is not one of desk1's ports")


def test_port_on_an_owner_without_ports(copy):
    copy.replace("attachments/admin.yml", '{owner: ups1, mac:', '{owner: ups1, port: eth0, mac:')
    fails(copy, "attachments admin 40: ups1 has no ports table, yet the row names port eth0")


def test_duplicate_index(copy):
    copy.append("attachments/office.yml", "2: {owner: desk1, port: lan0}\n")
    fails(copy, "key 2 written twice")


def test_one_owner_port_twice_on_a_segment(copy):
    copy.append("attachments/office.yml", "21: {owner: desk1}\n")
    fails(copy, "attachments office 21: desk1:lan0 has a row on office already (index 20)")


def test_duplicate_mac(copy):
    copy.replace("hosts/desk1.yml", "02:00:00:00:03:01", "02:00:00:00:02:01")
    fails(copy, "duplicate mac 02:00:00:00:02:01: machine desk1 port lan0 and "
                "container store port net0")


def test_mac_read_as_a_number(copy):
    copy.replace("hosts/desk1.yml", '"02:00:00:00:03:01"', "12:34:56:12:34:56")
    fails(copy, "host desk1 port lan0: MAC")
    fails(copy, "was read as a number; quote it")


def test_duplicate_name(copy):
    copy.append("hosts/desk1.yml", "names: [{name: files}]\n")
    fails(copy, "duplicate name files.example.org: machine desk1 name files")


def test_index_zero_is_the_network_address(copy):
    copy.replace("attachments/admin.yml", "40: {owner: ups1", "0: {owner: ups1")
    fails(copy, "attachments admin 0: index 0 is the network address of 192.0.2.0/26")


def test_index_at_the_broadcast(copy):
    copy.replace("attachments/admin.yml", "40: {owner: ups1", "63: {owner: ups1")
    fails(copy, "attachments admin 63: index 63 is at or past the broadcast of 192.0.2.0/26")


def test_leased_segment_without_a_mac(copy):
    copy.replace("attachments/admin.yml", ', mac: "02:00:00:00:04:01"', "")
    fails(copy, "attachments admin 40: leased segment, but no MAC for ups1")


def test_unknown_service_type(copy):
    copy.replace("services.yml", "type: nfs", "type: nfsd")
    fails(copy, "service files: unknown service type nfsd")


def test_flow_to_unknown_service(copy):
    copy.replace("policy.yml", "to: {service: files}", "to: {service: printing}")
    fails(copy, "flow staff-to-files to: no such service printing")


def test_class_of_a_service_that_no_host_has(copy):
    copy.replace("hosts/jump.yml", "classes: [bastion]", "classes: [file-server]")
    fails(copy, "service bastion: provided_by class bastion, but no host has that class")


def test_provider_without_an_address_on_the_endpoint_segment(copy):
    copy.replace("services.yml", "provided_by: {host: store}\n  segment: office",
                 "provided_by: {host: store}\n  segment: admin")
    fails(copy, "service files endpoint nfs: provider store holds no address on admin")


def test_unknown_class_on_a_host(copy):
    copy.replace("hosts/desk1.yml", "classes: [workstation]", "classes: [workstation, kiosk]")
    fails(copy, "machine desk1: class kiosk is not in the catalogue")


def test_class_for_another_kind(copy):
    copy.replace("hosts/jump.yml", "classes: [bastion]", "classes: [bastion, hypervisor]")
    fails(copy, "container jump: class hypervisor is for machine, not container")


def test_guest_on_a_host_that_carries_none(copy):
    copy.replace("hosts/store.yml", "parent: hv1", "parent: desk1")
    fails(copy, "container store: parent desk1 is no machine of a class that carries guests")


def test_overlapping_segments(copy):
    copy.replace("segments.yml", "network: 192.0.2.128/26", "network: 192.0.2.64/27")
    fails(copy, "segment office: 192.0.2.64/26 overlaps segment guest's 192.0.2.64/27")


def test_ipv6_needs_a_short_enough_ipv4_network(copy):
    copy.replace("segments.yml", "network: 198.51.100.128/26", "network: 198.51.100.0/23")
    fails(copy, "segment remote: IPv6 by the hex-octet rule needs a /24 or longer")


def test_twin_rebinds_only_known_segments(tmp_path, sites_dir, copy):
    twin = tmp_path / "example-twin"
    twin.mkdir()
    (twin / "site.yml").write_text(
        "name: example-twin\ntwin_of: example\nrebind:\n  lobby: {network: 198.51.100.0/26}\n")
    copy.root = twin
    fails(copy, "rebind lobby: no such segment; a twin moves segments, it does not invent them")


def test_every_problem_is_reported_at_once(copy):
    copy.replace("services.yml", "type: nfs", "type: nfsd")
    copy.append("attachments/office.yml", "30: {owner: ghost}\n")
    error = fails(copy, "2 problem(s)")
    assert len(error.problems) == 2
