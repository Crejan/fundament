"""Rules (R3.5): egress, masquerade, portal, internet and interface targets,
ICMP types, categories, derived flows, admin sources, NAT, and their Aerleon terms."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    admin_sources,
    aerleon_export,
    all_flows,
    egress,
    flows_between_segments,
    flows_to,
    nat,
)
from fundament_model.policy import Nat


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_segment_rule_attributes(site, second):
    assert [egress(site, s) for s in site.segments] == ["deny", "allow", "allow", None, "deny",
                                                        None]
    assert egress(second, "guest") == "deny"
    assert site.segments["backend"].masquerade and second.segments["backend"].masquerade
    assert site.segments["guest"].portal == {"zone": "visitors", "template": "welcome"}


@pytest.mark.parametrize("old, new, problem", [
    ("  egress: allow\n  role: internal", "  role: internal",
     "segment office: routed by fw; say egress: allow or deny (no product default)"),
    ("  masquerade: true\n", "  masquerade: true\n  egress: allow\n",
     "segment backend: egress is a routed segment's; no appliance gateways this one"),
    ("  egress: deny\n  role: management", "  egress: deny\n  masquerade: true\n"
     "  role: management", "segment admin: masquerade is the NAT of a backend segment"),
    ("  portal: {zone: visitors, template: welcome}\n", "",
     None),
])
def test_segment_refusals(copy, old, new, problem):
    copy.replace("segments.yml", old, new)
    if problem is None:
        copy.load()
        return
    fails(copy, problem)


def test_a_portal_gates_a_guest_segment(copy):
    copy.replace("segments.yml", "  egress: allow\n  role: internal",
                 "  egress: allow\n  portal: {zone: z, template: t}\n  role: internal")
    fails(copy, "segment office: a captive portal gates a guest segment")


def test_masquerade_needs_its_gateway_host(copy):
    copy.replace("segments.yml", "  prefix: 198.51.100.0/26\n  gateway: 1",
                 "  prefix: 198.51.100.0/26\n  gateway: 9")
    fails(copy, "segment backend: masquerade needs the gateway host's row at index 9")


def test_derived_flows_follow_the_declared_ones(site):
    flows = all_flows(site)
    derived = [f for f in flows if f.origin]
    assert [f.name for f in derived] == [
        "dhcp-admin", "pxe-admin", "dns-admin", "ntp-admin", "dhcp-office", "dns-office",
        "ntp-office", "dhcp-guest", "dns-guest", "scrape-store-node-metrics",
        "scrape-store-metrics", "command-wiki-mirror-jump", "command-cert-push-spoke1-acme1"]
    assert all(f.position >= len(site.flows) and f.order == "normal" for f in derived)
    pxe = next(f for f in derived if f.name == "pxe-admin")
    assert (pxe.hosts, pxe.segments, pxe.origin) == (("hv1",), ("admin",), "pxe")


def test_a_derived_flow_narrows_its_target(site):
    dhcp = [r for r in flows_to(site, "fw") if r.flow == "dhcp-office"]
    assert [(r.family, r.proto, str(r.ports), r.destinations) for r in dhcp] == [
        (4, "udp", "67", ("192.0.2.65/32",)), (6, "udp", "67", ("2001:db8:0:20::65/128",))]
    scrape = [r for r in flows_to(site, "hv1") if r.flow == "scrape-store-node-metrics"]
    assert [(r.family, r.sources, r.destinations, r.origin) for r in scrape] == [
        (4, ("192.0.2.66/32", "198.51.100.2/32"), ("192.0.2.10/32", "192.0.2.69/32"), "scrape"),
        (6, ("2001:db8:0:20::66/128",), ("2001:db8:0:10::10/128", "2001:db8:0:20::69/128"),
         "scrape")]


@pytest.mark.parametrize("flow, problem", [
    ("  dhcp-office: {from: {segment: guest}, to: {service: dhcp}, action: allow}\n",
     "flow dhcp-office: the name of a flow the model derives (dhcp); name it otherwise"),
    ("  leases: {from: {segment: office}, to: {service: dhcp}, action: allow}\n",
     "flow leases: says what the derived flow dhcp-office (dhcp) says; drop it"),
])
def test_a_declared_flow_never_repeats_a_derived_one(copy, flow, problem):
    copy.append("policy.yml", flow)
    fails(copy, problem)


def test_a_flow_to_the_internet_crosses_the_appliance_minus_the_site(site):
    (v4, v6) = [r for r in flows_between_segments(site) if r.flow == "admin-updates"]
    assert (v4.interface, v4.destinations, v4.category) == ("admin", ("0.0.0.0/0",), "egress")
    assert "192.0.2.64/26" in v4.exclude and "198.51.100.192/28" in v4.exclude
    assert v6.exclude == ("2001:db8:0:10::/64", "2001:db8:0:20::/64", "2001:db8:0:40::/64")
    assert not any(r.flow == "admin-updates" for h in site.hosts for r in flows_to(site, h))


def test_a_flow_to_an_interface_sets_rule_interface(site):
    rules = [r for r in flows_to(site, "desk1") if r.flow == "fieldbus"]
    assert [(r.family, r.interface, r.destinations, r.sources) for r in rules] == [
        (4, "fb0", (), ("192.0.2.10/32", "192.0.2.69/32", "198.51.100.1/32")),
        (6, "fb0", (), ("2001:db8:0:10::10/128", "2001:db8:0:20::69/128"))]
    assert not any(r.flow == "fieldbus" for r in flows_between_segments(site))


def test_a_flow_to_an_attached_interface_narrows_to_its_addresses(copy):
    copy.append("policy.yml", "  wg-in: {from: {host: spoke1}, to: {interface: {host: fw, "
                              "name: wg0}}, action: allow}\n")
    rules = [r for r in flows_to(copy.load(), "fw") if r.flow == "wg-in"]
    assert [(r.interface, r.destinations) for r in rules] == [
        ("wg0", ("198.51.100.129/32",)), ("wg0", ("2001:db8:0:40::129/128",))]


def test_an_interface_target_names_a_real_interface(copy):
    copy.replace("policy.yml", "name: fb0}", "name: fb9}")
    fails(copy, "flow fieldbus to: desk1 has no interface fb9")


def test_icmp_types_reach_the_rule(site):
    (echo,) = [r for r in flows_to(site, "jump") if r.flow == "ping-wiki" and r.proto == "icmp"]
    assert echo.icmp_types == ("echo-request",)


@pytest.mark.parametrize("old, new, problem", [
    ("icmp_types: [echo-request]", "icmp_types: [knock]", "icmp_types knock not one of"),
    ("echo: {proto: icmp, icmp_types: [echo-request]}",
     "echo: {proto: tcp, port: 7, icmp_types: [echo-request]}",
     "icmp_types belong to an icmp or icmpv6 endpoint"),
])
def test_bad_icmp_types(copy, old, new, problem):
    copy.replace("services.yml", old, new)
    fails(copy, problem)


def test_admin_sources_is_a_reserved_group_of_site_members(site, second):
    assert admin_sources(site) == ["192.0.2.0/26", "198.51.100.128/26", "2001:db8:0:10::/64",
                                   "2001:db8:0:40::/64"]
    assert admin_sources(second) == []


def test_nat(site, second):
    assert nat(site, "hv1") == [
        Nat("masquerade", "backend", "198.51.100.0/26", "vmbr0", None, None, None, None, None,
            None),
        Nat("dnat", "admin", None, None, "192.0.2.10", "tcp", 16514, "192.0.2.66", 6514,
            "logs")]
    assert nat(site, "fw") == []
    assert nat(second, "hv1")[0].source == "192.0.2.0/26"


def test_a_forward_reaches_one_provider(copy):
    copy.replace("services.yml", "  provided_by: {host: store}\n  segments: [office]\n  params: "
                 "{transport: tls}", "  provided_by: {class: file-server}\n  segments: [office]\n"
                 "  params: {transport: tls}")
    fails(copy, "service logs: a forward reaches one provider; name the host")


def test_aerleon_terms_for_the_new_targets(site):
    export = aerleon_export(site)
    nets = export.definitions["networks"]
    assert nets["internet"] == {"values": [{"address": "0.0.0.0/0"}, {"address": "::/0"}]}
    assert {"address": "198.51.100.192/28"} in nets["site"]["values"]
    assert nets["flow-dhcp-office"] == {"values": [{"address": "192.0.2.65/32"},
                                                   {"address": "2001:db8:0:20::65/128"}]}
    assert export.definitions["services"]["flow-dhcp-office-udp"] == [
        {"port": 67, "protocol": "udp"}]
    forward = export.policies["forward-fw"]["filters"][0]["terms"]
    term = next(t for t in forward if t["name"] == "admin-updates-admin")
    assert (term["destination-address"], term["destination-exclude"],
            term["source-interface"]) == ("internet", "site", "vlan10")
    desk = export.policies["host-desk1"]["filters"][0]["terms"]
    field = next(t for t in desk if t["name"] == "fieldbus-fb0")
    assert field["source-interface"] == "fb0" and "destination-address" not in field
    jump = export.policies["host-jump"]["filters"][0]["terms"]
    assert next(t for t in jump if t["name"] == "ping-wiki-icmp")["icmp-type"] == "echo-request"


def test_a_flow_to_an_addressed_interface_crosses_the_appliance(copy):
    copy.append("policy.yml", "  staff-hv1-port: {from: staff, to: {interface: {host: hv1, "
                              "name: vmbr0}}, action: allow}\n")
    site = copy.load()
    forward = [(r.interface, r.family, r.destinations) for r in flows_between_segments(site)
               if r.flow == "staff-hv1-port"]
    assert (("office", 4, ("192.0.2.10/32",)) in forward
            and ("remote", 6, ("2001:db8:0:10::10/128",)) in forward)
    assert not any(r.interface == "admin" for r in flows_between_segments(site)
                   if r.flow == "staff-hv1-port")
    export = aerleon_export(site)
    term = next(t for t in export.policies["forward-fw"]["filters"][0]["terms"]
                if t["name"] == "staff-hv1-port-office")
    assert term["destination-address"] == "interface-hv1-vmbr0"
