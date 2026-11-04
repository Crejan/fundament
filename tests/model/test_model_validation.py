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
    copy.append("attachments/office.yml", "31: {owner: ghost}\n")
    fails(copy, "attachments office 31: owner ghost is no host of the site")


def test_unknown_interface(copy):
    copy.replace("attachments/office.yml", "20: {owner: desk1}",
                 "20: {owner: desk1, interface: eth9}")
    fails(copy, "attachments office 20: interface eth9 is not one of desk1's interfaces")


def test_interface_on_an_owner_without_interfaces(copy):
    copy.replace("attachments/admin.yml", "{owner: ups1, mac:",
                 "{owner: ups1, interface: eth0, mac:")
    fails(copy, "attachments admin 40: ups1 has no interfaces table, yet the row names "
                "interface eth0")


def test_duplicate_index(copy):
    copy.append("attachments/office.yml", "2: {owner: desk1, interface: lan0}\n")
    fails(copy, "key 2 written twice")


def test_one_owner_interface_twice_on_a_segment(copy):
    copy.append("attachments/office.yml", "21: {owner: desk1}\n")
    fails(copy, "attachments office 21: desk1:lan0 has a row on office already (index 20)")


def test_duplicate_mac(copy):
    copy.replace("hosts/desk1.yml", "02:00:00:00:03:01", "02:00:00:00:02:01")
    fails(copy, "duplicate mac 02:00:00:00:02:01: machine desk1 interface lan0 and "
                "container store interface net0")


SHARED = ', shared_mac: true, why: "the licence hostid, one instance per L2 domain"}'


def test_one_mac_on_two_hosts_needs_the_acknowledgement_on_both_and_no_common_segment(copy):
    """lab-fix-a: a licence hostid lives on two hosts of separate L2 domains; both NIC rows say
    `shared_mac` with a `why`, and the hosts share no segment. Anything less is a duplicate."""
    copy.replace("hosts/spoke1.yml", '{name: eth0, type: ethernet, mac: "02:00:00:00:05:01"}',
                 '{name: eth0, type: ethernet, mac: "02:00:00:00:03:01"' + SHARED)
    fails(copy, "duplicate mac 02:00:00:00:03:01: machine desk1 interface lan0 and cloud_vm "
                "spoke1 interface eth0; shared_mac with a why on both rows admits it where the "
                "hosts share no segment")
    copy.replace("hosts/desk1.yml", '{name: lan0, type: ethernet, mac: "02:00:00:00:03:01"}',
                 '{name: lan0, type: ethernet, mac: "02:00:00:00:03:01"' + SHARED)
    site = copy.load()
    assert site.hosts["desk1"].interfaces[0].shared_mac is True
    # The same on a host that shares the office segment with desk1: refused.
    copy.replace("hosts/store.yml", '{name: net0, type: ethernet, mac: "02:00:00:00:02:01"}',
                 '{name: net0, type: ethernet, mac: "02:00:00:00:03:01"' + SHARED)
    fails(copy, "duplicate mac 02:00:00:00:03:01: machine desk1 interface lan0 and container "
                "store interface net0; both carry shared_mac, yet the hosts share segment office")


@pytest.mark.parametrize("old, new, problem", [
    ('mac: "02:00:00:00:03:01"}', 'mac: "02:00:00:00:03:01", shared_mac: true}',
     "interface lan0: shared_mac without why; the operator says what shares it"),
    ('mac: "02:00:00:00:03:01"}', 'mac: "02:00:00:00:03:01", why: because}',
     "interface lan0: why explains shared_mac and nothing else"),
    ("match: {driver: iwlwifi, wireless: true}}",
     "match: {driver: iwlwifi, wireless: true}, shared_mac: true, why: because}",
     "interface wl0: shared_mac on an interface without a MAC of its own"),
])
def test_a_bad_shared_mac_is_refused(copy, old, new, problem):
    copy.replace("hosts/desk1.yml", old, new)
    fails(copy, problem)


def test_mac_read_as_a_number(copy):
    copy.replace("hosts/desk1.yml", '"02:00:00:00:03:01"', "12:34:56:12:34:56")
    fails(copy, "host desk1 interface lan0: MAC")
    fails(copy, "was read as a number; quote it")


def test_vlan_without_parent(copy):
    copy.replace("hosts/fw.yml", "{name: vlan10, type: vlan, parent: lan0,",
                 "{name: vlan10, type: vlan,")
    fails(copy, "host fw interface vlan10: a vlan has a parent, and only a vlan")


def test_bridge_port_of_no_bridge(copy):
    copy.replace("hosts/hv1.yml", "bridge: vmbr0\n", "bridge: bmc\n")
    fails(copy, "host hv1 interface lan0: bridge bmc is a ethernet")


def test_unknown_interface_type(copy):
    copy.replace("hosts/fw.yml", "type: wireguard\n    key", "type: tunnel\n    key")
    fails(copy, "host fw interface wg0: type 'tunnel' is not one of")


def test_chassis_units_are_whole_numbers(copy):
    copy.replace("hosts/store.yml", "memory: 2048", "memory: 2G")
    fails(copy, "host store placement chassis: memory '2G' is not an integer")


def test_duplicate_name(copy):
    copy.replace("hosts/desk1.yml", "  - {name: old-desk, retired: true}",
                 "  - {name: old-desk, retired: true}\n  - {name: files}")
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


def test_one_role_per_segment(copy):
    copy.replace("segments.yml", "role: internal", "role: trusted")
    fails(copy, "segment office: role 'trusted' is not one of")


def test_unknown_service_type(copy):
    copy.replace("services.yml", "type: nfs", "type: nfsd")
    fails(copy, "service files: unknown service type nfsd")


def test_port_range_runs_forwards(copy):
    copy.append("services.yml", "relay:\n  type: media-relay\n  provided_by: {host: store}\n"
                "  endpoints:\n    media: {port: 49407-49152}\n")
    fails(copy, "service relay endpoint media: port 49407-49152 is outside 1..65535 "
                "or runs backwards")


def test_icmp_has_no_port(copy):
    copy.replace("services.yml", "  segments: [office]\n  exposure",
                 "  segments: [office]\n  endpoints:\n    echo: {port: 7}\n  exposure")
    fails(copy, "service bastion endpoint echo: icmp has no port")


def test_flow_to_unknown_service(copy):
    copy.replace("policy.yml", "to: {service: files}", "to: {service: printing}")
    fails(copy, "flow staff-to-files to: no such service printing")


def test_class_of_a_service_that_no_host_has(copy):
    copy.replace("hosts/jump.yml", "classes: [bastion]", "classes: [file-server]")
    fails(copy, "service bastion: provided_by class bastion, but no host has that class")


def test_provider_without_an_address_on_the_endpoint_segment(copy):
    copy.replace("services.yml", "provided_by: {host: store}\n  segments: [office]",
                 "provided_by: {host: store}\n  segments: [admin]")
    fails(copy, "service files endpoint nfs: provider store holds no address on admin")


def test_exposure_on_a_public_segment(copy):
    copy.replace("services.yml", "exposure: {segment: uplink, index: 2}",
                 "exposure: {segment: office, index: 3}")
    fails(copy, "service bastion exposure: office is no segment with role public")


def test_pool_without_a_dhcp_provider(copy):
    copy.replace("services.yml", "segments: [admin, office, guest]", "segments: [admin, office]")
    fails(copy, "segment guest: has a pool, but 0 DHCP provider(s) have an endpoint on it")


def test_boot_provider_on_a_segment_without_pool(copy):
    copy.replace("services.yml", "provided_by: {host: hv1}\n  segments: [admin]",
                 "provided_by: {host: hv1}\n  segments: [backend]")
    fails(copy, "segment backend: no pool, yet service netboot boots clients on it")


def test_source_groups_list_segments_only(copy):
    copy.replace("policy.yml", "operators: {segments: [admin, remote]}",
                 "operators: {segments: [admin], pools: [remote]}")
    fails(copy, "source group operators: unknown key(s) pools")


def test_unknown_class_on_a_host(copy):
    copy.replace("hosts/desk1.yml", "classes: [laptop]", "classes: [laptop, lectern]")
    fails(copy, "machine desk1: class lectern is not in the catalogue")


def test_class_for_another_kind(copy):
    copy.replace("hosts/jump.yml", "classes: [bastion]", "classes: [bastion, hypervisor]")
    fails(copy, "container jump: class hypervisor is for machine, not container")


def test_guest_on_a_host_that_carries_none(copy):
    copy.replace("hosts/store.yml", "parent: hv1", "parent: desk1")
    fails(copy, "container store: parent desk1 is no machine or cloud VM of a class that "
          "carries guests")


def test_overlapping_segments(copy):
    copy.replace("segments.yml", "prefix: 192.0.2.128/26", "prefix: 192.0.2.64/27")
    fails(copy, "segment office: 192.0.2.64/26 overlaps segment guest's 192.0.2.64/27")


def test_ipv6_needs_a_short_enough_ipv4_prefix(copy):
    copy.replace("segments.yml", "prefix: 198.51.100.128/26", "prefix: 198.51.100.0/23")
    fails(copy, "segment remote: IPv6 by the hex-octet rule needs a /24 or longer")


def test_names_are_slugs(copy):
    copy.replace("policy.yml", "  scrape: {", "  Scrape_All: {")
    fails(copy, "flow Scrape_All: 'Scrape_All' is not a valid name")


def test_every_problem_is_reported_at_once(copy):
    copy.replace("services.yml", "type: nfs", "type: nfsd")
    copy.append("attachments/office.yml", "31: {owner: ghost}\n")
    error = fails(copy, "2 problem(s)")
    assert len(error.problems) == 2


def test_a_volume_mount_on_a_host_that_is_no_guest_of_its_host(copy):
    copy.replace("storage.yml", "data: {host: spoke1, mount: /srv/data, size: 100, type: ssd}",
                 "data: {host: spoke1, mount: /srv/data, size: 100, type: ssd, "
                 "mounts: [{host: store, path: /data}]}")
    fails(copy, "volume data: mount on store, which is no guest of its host spoke1")
def test_a_certificate_names_one_fqdn(copy):
    copy.replace("identity.yml", "signer: {cn: signer.example.org}", "signer: {cn: signer}")
    fails(copy, "identity certificate signer: cn")

