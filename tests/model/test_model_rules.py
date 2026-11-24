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
    rendered_flows,
)
from fundament_model.masquerade import host_rules
from fundament_model.policy import Nat
from fundament_model.query import addresses


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_segment_rule_attributes(site, second):
    assert [egress(site, s) for s in site.segments] == ["deny", "allow", "allow", None, "deny",
                                                        None, None]
    assert egress(second, "guest") == "deny"
    assert site.segments["backend"].masquerade and second.segments["backend"].masquerade
    assert site.segments["guest"].portal == {
        "zone": "visitors", "template": "welcome",
        "sso": {"origin": "https://portal.example.org",
                "logout_return": "https://portal.example.org/bye"}}


@pytest.mark.parametrize("old, new, problem", [
    ("  egress: allow\n  role: internal", "  role: internal",
     "segment office: routed by fw; say egress: allow or deny (no product default)"),
    ("  masquerade: true\n", "  masquerade: true\n  egress: allow\n",
     "segment backend: egress is a routed segment's; no appliance gateways this one"),
    ("  egress: deny\n  role: management", "  egress: deny\n  masquerade: true\n"
     "  role: management", "segment admin: masquerade is the NAT of a backend segment"),
    ("  portal: {zone: visitors, template: welcome,\n           sso: {origin: "
     "\"https://portal.example.org\", logout_return: \"https://portal.example.org/bye\"}}\n",
     "", "flow portal-wiki from: segment guest has no captive portal"),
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
        "dhcp-admin-fw", "pxe-admin-hv1", "dns-admin-fw", "ntp-admin-fw", "dhcp-office-fw",
        "dns-office-fw", "ntp-office-fw", "dhcp-guest-fw", "dns-guest-fw",
        "ping-admin-fw", "ping-office-fw", "ping-guest-fw", "ping-remote-fw",
        "scrape-store-node-metrics", "scrape-store-metrics", "scrape-store-directory",
        "command-cert-push-spoke1-acme1", "command-anchor-sync-anchor1-spoke1",
        "command-wiki-mirror-jump", "command-diag-agent-anchor1",
        "command-diag-agent-desk1", "command-diag-agent-dir1", "command-diag-agent-hv1",
        "command-diag-agent-jump",
        "command-diag-agent-spoke1", "command-diag-agent-store", "proxy-proxy-handbook",
        "proxy-proxy-login", "idp-federation", "oidc-handbook", "egress-office", "egress-guest"]
    assert all(f.position >= len(site.flows) and f.order == "normal" for f in derived)
    pxe = next(f for f in derived if f.name == "pxe-admin-hv1")
    assert (pxe.hosts, pxe.segments, pxe.origin) == (("hv1",), ("admin",), "pxe")


def test_a_derived_flow_narrows_its_target(site):
    dhcp = [r for r in flows_to(site, "fw") if r.flow == "dhcp-office-fw"]
    # DHCPv4: the unicast renewal, the broadcast of a client without a lease, and the
    # broadcast of a rebinding client.
    assert [(r.family, r.proto, str(r.ports), r.sources, r.destinations, r.interface,
             r.broadcast) for r in dhcp] == [
        (4, "udp", "67", ("192.0.2.64/26",), ("192.0.2.65/32",), None, None),
        (4, "udp", "67", ("0.0.0.0/32",), ("255.255.255.255/32",), "vlan20", "init"),
        (4, "udp", "67", ("192.0.2.64/26",), ("255.255.255.255/32",), "vlan20", "rebind")]
    scrape = [r for r in flows_to(site, "hv1") if r.flow == "scrape-store-node-metrics"]
    assert [(r.family, r.sources, r.destinations, r.origin) for r in scrape] == [
        (4, ("192.0.2.66/32", "198.51.100.2/32"), ("192.0.2.10/32", "192.0.2.69/32"), "scrape"),
        (6, ("2001:db8:0:20::66/128",), ("2001:db8:0:10::10/128", "2001:db8:0:20::69/128"),
         "scrape")]


@pytest.mark.parametrize("flow, problem", [
    ("  dhcp-office-fw: {from: {segment: guest}, to: {service: dhcp}, action: allow}\n",
     "flow dhcp-office-fw: the name of a flow the model derives (dhcp); name it otherwise"),
    # a group alias of the segment says the same, so it is refused too.
    ("  guests-out: {from: visitors, to: internet, action: allow}\n",
     "flow guests-out: says what the derived flow egress-guest (egress) says; drop it"),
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


def test_an_interface_target_names_a_real_interface(copy):
    copy.replace("policy.yml", "name: fb0}", "name: fb9}")
    fails(copy, "flow fieldbus to: desk1 has no interface fb9")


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
    assert admin_sources(second) == ["198.51.100.0/26", "2001:db8:1:10::/64"]


def test_nat(site, second):
    assert nat(site, "hv1") == [
        Nat("masquerade", "backend", "198.51.100.0/26", "vmbr0", None, None, None, None, None,
            None),
        Nat("dnat", "admin", None, None, "192.0.2.10", "tcp", 16514, "192.0.2.66", 6514,
            "logs", ("192.0.2.64/26",))]
    assert [(n.kind, n.service, n.port) for n in nat(site, "fw")] == [
        ("dnat", "proxy", 443), ("dnat", "pages", 8080)]
    assert nat(second, "hv1")[0].source == "192.0.2.0/26"


def test_a_forward_reaches_one_provider(copy):
    copy.replace("services.yml", "  provided_by: {host: store}\n  segments: [office]\n  params: "
                 "{transport: tls}", "  provided_by: {class: file-server}\n  segments: [office]\n"
                 "  params: {transport: tls}")
    fails(copy, "service logs: a forward reaches one provider; name the host")


@pytest.mark.parametrize("forwards, problem", [
    # hv1 provides sshd (class managed) on its admin address: port 22 is taken.
    ("    - {endpoint: tls, via: hv1, segment: admin, port: 22, from: any}\n",
     "service logs forward tls: port 22/tcp on hv1 admin is sshd's endpoint ssh there"),
    ("    - {endpoint: tls, via: hv1, segment: admin, port: 16514, from: any}\n"
     "    - {endpoint: plain, via: hv1, segment: admin, port: 16514, from: any}\n",
     "service logs forward plain: port 16514/tcp on hv1 admin is taken by logs forward tls"),
])
def test_a_forward_port_never_takes_a_used_port(copy, forwards, problem):
    copy.replace("services.yml", "    - {endpoint: tls, via: hv1, segment: admin, port: 16514, "
                 "from: {segment: office}}\n", forwards)
    fails(copy, problem)


def test_egress_allow_renders_the_internet_term(site):
    """`egress: allow` is consumed: office and guest get their internet term after every
    other flow; admin (deny) gets none beyond its declared admin-updates."""
    forward = aerleon_export(site).policies["forward-fw"]["filters"][0]["terms"]
    names = [t["name"] for t in forward]
    assert names[-2:] == ["egress-office", "egress-guest"]
    assert not any(n.startswith("egress-admin") for n in names)
    assert forward[-2] == {
        "name": "egress-office", "comment": "office reaches the internet; its egress is allow.",
        "source-interface": "vlan20", "source-address": "segment-office",
        "destination-address": "internet", "destination-exclude": "site", "action": "accept"}


def test_a_broader_declared_flow_loads_and_covers_the_derived_one(site):
    """admin-bastion admits the admin sources to every bastion endpoint (ssh and ICMP);
    the derived caller flows to jump's ssh say less, so they are dropped, and the
    declared flow renders its ICMP terms."""
    names = {f.name for f in rendered_flows(site)}
    assert "admin-bastion" in names
    assert not names & {"command-diag-agent-jump", "command-wiki-mirror-jump"}
    # Covering is a rendering choice: the model keeps the derived flows.
    assert {"command-diag-agent-jump", "command-wiki-mirror-jump"} <= {
        f.name for f in all_flows(site)}
    jump = [t["name"] for f in aerleon_export(site).policies["host-jump"]["filters"]
            for t in f["terms"]]
    assert {"admin-bastion-tcp", "admin-bastion-icmp", "admin-bastion-icmpv6"} <= set(jump)
    forward = [t["name"] for f in aerleon_export(site).policies["forward-fw"]["filters"]
               for t in f["terms"]]
    assert {"admin-bastion-admin-icmp", "admin-bastion-remote-icmp",
            "admin-bastion-admin-icmpv6", "admin-bastion-remote-icmpv6"} <= set(forward)


def test_a_declared_flow_narrower_than_a_derived_one_is_refused(copy):
    copy.append("policy.yml", "  desk-out: {from: {host: desk1}, to: internet, action: allow}\n")
    fails(copy, "flow desk-out: says what the derived flow egress-office (egress) says; drop it")




def _scrape_sources(site, host):
    return next(r.sources for r in host_rules(site, host)
                if r.flow == "scrape-store-node-metrics" and r.family == 4)


def test_a_source_behind_a_derived_masquerade_is_admitted_by_the_nat_address(site):
    """store scrapes from its office address and its backend one; hv1 masquerades backend out
    of its admin port, so anchor1 on admin sees hv1's admin address, never the backend one."""
    assert _scrape_sources(site, "anchor1") == ("192.0.2.10/32", "192.0.2.66/32")


@pytest.mark.parametrize("at", ["", ", at: [host]"])
def test_a_service_published_on_the_hosts_own_address_admits_its_declared_source(
        copy_two, at):
    """probe sits behind the appliance's tunnel and publishes board itself: the internet
    reaches it on probe's own address, never through the appliance, whether the flow renders
    at the router or not; a remote prefix the appliance does route into the tunnel is admitted
    as itself and as the tunnel address, and the internet swallows no other source toward
    probe."""
    copy_two.append("services.yml", (
        "board:\n  type: dashboards\n  provided_by: {host: probe}\n  segments: [remote]\n"
        "  publish:\n    - {names: [board], via: self, endpoint: http, auth: none}\n"))
    copy_two.append("policy.yml", (
        f"  public-board: {{from: {{foreign: anywhere}}, to: {{service: board}}, "
        f"action: allow{at}}}\n"
        "  lab-board: {from: {foreign: lab}, to: {service: board}, action: allow}\n"
        "  lab-remote: {from: {foreign: lab}, to: {segment: remote}, action: allow}\n"
        "foreign:\n  anywhere: {prefixes: [0.0.0.0/0]}\n  lab: {prefixes: [203.0.113.0/24]}\n"))
    two = copy_two.load()
    tunnel = next(f"{a.address}/32" for a in addresses(two, "fw") if a.segment == "remote")
    rules = {r.flow: r.sources for r in host_rules(two, "probe") if r.family == 4}
    assert rules["public-board"] == ("0.0.0.0/0",)
    assert rules["lab-remote"] == (tunnel, "203.0.113.0/24")
    assert rules["lab-board"] == (tunnel, "203.0.113.0/24")
    assert rules["admin-metrics"] == ("198.51.100.0/26",)
    assert rules["clients-metrics"] == (tunnel, "198.51.100.64/26", "198.51.100.128/26")


def test_a_source_the_appliance_may_translate_into_a_tunnel_is_admitted_as_both(second):
    """The spokes route back only the tunnel segment, so the model infers the appliance's NAT
    of the client pools into the tunnel; the product renders neither the peers nor, on every
    site, the NAT, so probe admits each pool beside the appliance's tunnel address."""
    tunnel = next(f"{a.address}/32" for a in addresses(second, "fw") if a.segment == "remote")
    rules = {r.flow: r.sources for r in host_rules(second, "probe") if r.family == 4}
    assert rules["clients-metrics"] == (tunnel, "198.51.100.64/26", "198.51.100.128/26")


def test_a_source_the_gateway_does_not_translate_keeps_its_address(site):
    # desk1's office is hv1's own port, not the masquerade's out interface; hv1 is the gateway.
    assert _scrape_sources(site, "desk1") == ("192.0.2.66/32", "198.51.100.2/32")
    assert _scrape_sources(site, "hv1") == ("192.0.2.66/32", "198.51.100.2/32")
