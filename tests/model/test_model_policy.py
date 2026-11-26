"""Flows as rules on the fixture site: per host and between segments."""

from __future__ import annotations

from fundament_model import aerleon_export, flows_between_segments, flows_to, routed_segments
from fundament_model.derived import rendered_flows
from fundament_model.relations import atoms

# The flows of revision 2; the rules revision 3 adds are tested in test_model_rules.py.
REVISION_2 = {"manage", "visitors-to-bastion", "staff-to-files", "scrape", "visitors-not-admin"}


def compact(rules):
    return [(r.flow, r.action, r.interface, r.family, r.proto,
             str(r.ports) if r.ports else None, r.sources, r.destinations) for r in rules
            if r.flow in REVISION_2]


OPERATORS4 = ("192.0.2.0/26", "198.51.100.128/26")
OPERATORS6 = ("2001:db8:0:10::/64", "2001:db8:0:40::/64")


def test_flows_to_a_service_provider(site):
    assert compact(flows_to(site, "store")) == [
        ("staff-to-files", "allow", None, 4, "tcp", "2049",
         ("192.0.2.0/26", "192.0.2.64/26", "198.51.100.128/26"), ("192.0.2.66/32",)),
        ("staff-to-files", "allow", None, 6, "tcp", "2049",
         ("2001:db8:0:10::/64", "2001:db8:0:20::/64", "2001:db8:0:40::/64"),
         ("2001:db8:0:20::66/128",)),
        ("scrape", "allow", None, 4, "tcp", "9100", OPERATORS4,
         ("192.0.2.66/32", "198.51.100.2/32")),
        ("scrape", "allow", None, 6, "tcp", "9100", OPERATORS6, ("2001:db8:0:20::66/128",)),
    ]


def test_icmp_stays_in_its_family_and_a_family_without_sources_has_no_rule(site):
    # Guests have no IPv6: neither the ssh rule nor echo6 exists for them.
    assert compact(flows_to(site, "jump"))[:2] == [
        ("visitors-to-bastion", "allow", None, 4, "icmp", None, ("192.0.2.128/26",),
         ("192.0.2.67/32",)),
        ("visitors-to-bastion", "allow", None, 4, "tcp", "22", ("192.0.2.128/26",),
         ("192.0.2.67/32",)),
    ]
    assert {(r.family, r.proto) for r in flows_to(site, "jump")
            if r.flow == "visitors-to-bastion"} == {(4, "icmp"), (4, "tcp")}


def test_flows_to_a_host_on_a_targeted_segment_puts_the_early_deny_first(site):
    assert compact(flows_to(site, "hv1")) == [
        ("visitors-not-admin", "deny", None, 4, "any", None, ("192.0.2.128/26",),
         ("192.0.2.10/32",)),
        ("manage", "allow", None, 4, "any", None, OPERATORS4, ("192.0.2.10/32",)),
        ("manage", "allow", None, 6, "any", None, OPERATORS6, ("2001:db8:0:10::10/128",)),
        ("scrape", "allow", None, 4, "tcp", "9100", OPERATORS4,
         ("192.0.2.10/32", "192.0.2.69/32", "198.51.100.1/32")),
        ("scrape", "allow", None, 6, "tcp", "9100", OPERATORS6,
         ("2001:db8:0:10::10/128", "2001:db8:0:20::69/128")),
    ]
    assert flows_to(site, "hv1")[0].log is True


def test_flows_to_a_device_carry_only_its_segment_flows(site):
    assert compact(flows_to(site, "ups1")) == [
        ("visitors-not-admin", "deny", None, 4, "any", None, ("192.0.2.128/26",),
         ("192.0.2.40/32",)),
        ("manage", "allow", None, 4, "any", None, OPERATORS4, ("192.0.2.40/32",)),
        ("manage", "allow", None, 6, "any", None, OPERATORS6, ("2001:db8:0:10::40/128",)),
    ]


def test_routed_segments_are_the_ones_an_appliance_gateways(site):
    # backend is gatewayed by the hypervisor, uplink by the provider.
    assert routed_segments(site) == ["admin", "office", "guest", "remote"]


def test_flows_between_segments(site):
    # The hypervisor's office address (.69) joined with revision 3 (guest bridges).
    office4 = ("192.0.2.66/32", "192.0.2.67/32", "192.0.2.68/32", "192.0.2.69/32",
               "192.0.2.84/32")
    office6 = ("2001:db8:0:20::a/128", "2001:db8:0:20::66/128", "2001:db8:0:20::68/128",
               "2001:db8:0:20::69/128", "2001:db8:0:20::84/128")
    assert compact(flows_between_segments(site)) == [
        ("visitors-not-admin", "deny", "guest", 4, "any", None,
         ("192.0.2.128/26",), ("192.0.2.0/26",)),
        ("manage", "allow", "remote", 4, "any", None, ("198.51.100.128/26",), ("192.0.2.0/26",)),
        ("manage", "allow", "remote", 6, "any", None,
         ("2001:db8:0:40::/64",), ("2001:db8:0:10::/64",)),
        ("visitors-to-bastion", "allow", "guest", 4, "icmp", None,
         ("192.0.2.128/26",), ("192.0.2.67/32",)),
        ("visitors-to-bastion", "allow", "guest", 4, "tcp", "22",
         ("192.0.2.128/26",), ("192.0.2.67/32",)),
        ("staff-to-files", "allow", "admin", 4, "tcp", "2049", ("192.0.2.0/26",),
         ("192.0.2.66/32",)),
        ("staff-to-files", "allow", "admin", 6, "tcp", "2049",
         ("2001:db8:0:10::/64",), ("2001:db8:0:20::66/128",)),
        ("staff-to-files", "allow", "remote", 4, "tcp", "2049",
         ("198.51.100.128/26",), ("192.0.2.66/32",)),
        ("staff-to-files", "allow", "remote", 6, "tcp", "2049",
         ("2001:db8:0:40::/64",), ("2001:db8:0:20::66/128",)),
        # spoke1 (remote) is a node-metrics provider since its class implies managed.
        ("scrape", "allow", "admin", 4, "tcp", "9100", ("192.0.2.0/26",),
         (*office4, "198.51.100.138/32")),
        ("scrape", "allow", "admin", 6, "tcp", "9100", ("2001:db8:0:10::/64",),
         (*office6, "2001:db8:0:40::138/128")),
        ("scrape", "allow", "remote", 4, "tcp", "9100", ("198.51.100.128/26",),
         ("192.0.2.10/32", "192.0.2.20/32", *office4)),
        ("scrape", "allow", "remote", 6, "tcp", "9100", ("2001:db8:0:40::/64",),
         ("2001:db8:0:10::10/128", "2001:db8:0:10::20/128", *office6)),
    ]


def test_reject_blocks_before_allow(copy):
    copy.replace("policy.yml", "action: deny", "action: reject")
    site = copy.load()
    first = flows_between_segments(site)[0]
    assert (first.flow, first.action) == ("visitors-not-admin", "reject")


def test_a_source_address_that_cannot_reach_the_target_is_left_out(copy):
    """A class's host on a segment without a gateway row admits that address only toward a
    destination on the segment; a tunnel address and a public uplink's stay. Host rules, router rules, atoms and
    the export read one expansion (`destinations.flow_sources`)."""
    copy.append("segments.yml", "fieldbus: {role: internal, prefix: 203.0.113.64/26}\n")
    copy.write("attachments/fieldbus.yml", {5: {"owner": "desk1", "interface": "eb0",
                                                "static": True}})
    copy.replace("hosts/desk1.yml", "  - {name: wl0,",
                 '  - {name: eb0, type: ethernet, mac: "02:00:00:00:03:05"}\n  - {name: wl0,')
    copy.append("policy.yml", "  bus-tools: {from: {class: managed}, to: {segment: fieldbus}, "
                              "ports: [{proto: tcp, port: 4840}], action: allow}\n"
                              "  fw-logs: {from: {host: fw}, to: {service: logs}, "
                              "action: allow}\n")
    site = copy.load()
    field, tunnel = "203.0.113.69/32", "198.51.100.65/32"
    sink = {s for r in flows_to(site, "store") if r.flow == "syslog-logs-managed"
            for s in r.sources}
    assert tunnel in sink and field not in sink
    assert not any(field in r.sources for r in flows_between_segments(site))
    syslog = next(f for f in rendered_flows(site) if f.name == "syslog-logs-managed")
    assert not any(str(a[0]) == field for a in atoms(site, syslog))
    assert any(field in r.sources for r in flows_to(site, "desk1") if r.flow == "bus-tools")
    values = aerleon_export(site).definitions["networks"]["from-syslog-logs-managed"]["values"]
    assert {"address": field} not in values and {"address": tunnel} in values
    # The uplink's gateway is the provider's router, which has no row: its address stays.
    uplink = {s for r in flows_to(site, "store") if r.flow == "fw-logs" for s in r.sources}
    assert "198.51.100.194/32" in uplink
