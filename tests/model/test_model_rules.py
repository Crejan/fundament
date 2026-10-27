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
    reboot_tiers,
    rendered_flows,
)
from fundament_model.policy import Nat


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
     "", None),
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
        "scrape-store-node-metrics", "scrape-store-metrics",
        "command-anchor-sync-anchor1-spoke1", "command-wiki-mirror-jump",
        "command-cert-push-spoke1-acme1", "command-diag-agent-anchor1",
        "command-diag-agent-desk1", "command-diag-agent-hv1", "command-diag-agent-jump",
        "command-diag-agent-spoke1", "command-diag-agent-store", "proxy-proxy-login",
        "idp-federation", "egress-office", "egress-guest"]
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
    # Ruling 13: a group alias of the segment says the same, so it is refused too.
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
    assert admin_sources(second) == ["198.51.100.0/26", "2001:db8:1:10::/64"]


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
    assert nets["flow-dhcp-office-fw"] == {"values": [{"address": "192.0.2.65/32"}]}
    assert export.definitions["services"]["flow-dhcp-office-fw-udp"] == [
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


def test_two_providers_derive_two_flows(copy):
    """A second resolver on a segment gets its own flow and its own sets; one merged
    `flow-dns-office` would admit the cross product of both providers' ports."""
    copy.append("services.yml", "resolver2:\n  type: dns\n  provided_by: {host: jump}\n"
                                "  segments: [office]\n")
    site = copy.load()
    names = [f.name for f in all_flows(site) if f.origin == "dns"]
    assert len(names) == len(set(names))
    assert {"dns-office-fw", "dns-office-jump"} <= set(names)
    nets = aerleon_export(site).definitions["networks"]
    assert nets["flow-dns-office-fw"] != nets["flow-dns-office-jump"]


def test_the_dhcp_flow_renders_the_broadcast_and_the_renewal(site):
    """DHCPDISCOVER and DHCPREQUEST travel from 0.0.0.0 to 255.255.255.255: a term from
    the segment's prefix alone never admits a client without a lease."""
    export = aerleon_export(site)
    nets = export.definitions["networks"]
    assert nets["unspecified"] == {"values": [{"address": "0.0.0.0/32"}]}
    assert nets["broadcast"] == {"values": [{"address": "255.255.255.255/32"}]}
    terms = {t["name"]: t for f in export.policies["host-fw"]["filters"] for t in f["terms"]}
    assert terms["dhcp-office-fw-broadcast-udp"] == {
        "name": "dhcp-office-fw-broadcast-udp",
        "comment": "Clients on office reach their dhcp provider.",
        "source-interface": "vlan20", "source-address": "unspecified",
        "destination-address": "broadcast", "destination-port": "flow-dhcp-office-fw-udp",
        "protocol": "udp", "action": "accept"}
    assert terms["dhcp-office-fw-rebind-udp"] == {
        "name": "dhcp-office-fw-rebind-udp",
        "comment": "Clients on office reach their dhcp provider.",
        "source-interface": "vlan20", "source-address": "segment-office",
        "destination-address": "broadcast", "destination-port": "flow-dhcp-office-fw-udp",
        "protocol": "udp", "action": "accept"}
    assert terms["dhcp-office-fw-udp"] == {
        "name": "dhcp-office-fw-udp", "comment": "Clients on office reach their dhcp provider.",
        "source-address": "segment-office", "destination-address": "flow-dhcp-office-fw",
        "destination-port": "flow-dhcp-office-fw-udp", "protocol": "udp", "action": "accept"}
    assert export.definitions["services"]["flow-dhcp-office-fw-udp"] == [
        {"port": 67, "protocol": "udp"}]
    v6 = export.policies["host-fw"]["filters"][1]
    assert v6["header"]["targets"]["nftables"] == "inet6 input"
    assert not any(t["name"].startswith("dhcp-") for t in v6["terms"])  # DHCPv4 only


@pytest.mark.parametrize("forwards, problem", [
    # hv1 provides sshd (class managed) on its admin address: port 22 is taken.
    ("    - {endpoint: tls, via: hv1, segment: admin, port: 22}\n",
     "service logs forward tls: port 22/tcp on hv1 admin is sshd's endpoint ssh there"),
    ("    - {endpoint: tls, via: hv1, segment: admin, port: 16514}\n"
     "    - {endpoint: plain, via: hv1, segment: admin, port: 16514}\n",
     "service logs forward plain: port 16514/tcp on hv1 admin is taken by logs forward tls"),
])
def test_a_forward_port_never_takes_a_used_port(copy, forwards, problem):
    copy.replace("services.yml", "    - {endpoint: tls, via: hv1, segment: admin, port: 16514}\n",
                 forwards)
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


def test_a_declared_flow_never_repeats_the_egress(copy):
    copy.append("policy.yml", "  office-out: {from: {segment: office}, to: internet, "
                              "action: allow}\n")
    fails(copy, "flow office-out: says what the derived flow egress-office (egress) says; "
                "drop it")


def test_a_broader_declared_flow_loads_and_covers_the_derived_one(site):
    """admin-bastion admits the admin sources to every bastion endpoint (ssh and ICMP);
    the derived caller flows to jump's ssh say less, so they are dropped, and the
    declared flow renders its ICMP terms (review round 1 finding 1)."""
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


def test_a_broader_declared_flow_to_sshd_loads(copy):
    copy.append("policy.yml", "  admin-all-ssh: {from: admin-sources, to: {service: sshd}, "
                              "action: allow}\n")
    names = {f.name for f in rendered_flows(copy.load())}
    assert "admin-all-ssh" in names and not any(n.startswith("command-diag-agent-")
                                                for n in names)


def test_a_dhcp_flow_is_kept_beside_a_broader_declared_one(copy):
    """Its broadcast rule is more than its atoms: never dropped as covered."""
    copy.append("policy.yml", "  leases: {from: {segment: office}, to: {service: dhcp}, "
                              "action: allow}\n")
    assert "dhcp-office-fw" in {f.name for f in rendered_flows(copy.load())}


def test_a_covered_flow_keeps_its_reboot_dependency(copy):
    """Review r5: a broad admin ssh flow covers cert-push's caller flow for rendering,
    but acme1 stays a dependency of spoke1 (the account's caller reaches it)."""
    before = reboot_tiers(copy.load())
    copy.append("policy.yml", "  admin-all-ssh: {from: {segment: admin}, to: {service: sshd}, "
                              "action: allow}\n")
    site = copy.load()
    assert "command-cert-push-spoke1-acme1" not in {f.name for f in rendered_flows(site)}
    assert "command-cert-push-spoke1-acme1" in {f.name for f in all_flows(site)}
    assert reboot_tiers(site) == before  # tiers follow services, never rendered rules


def test_a_late_declared_flow_covers_nothing(copy):
    """A late allow renders after the derived flows, so it never stands in for one."""
    copy.replace("policy.yml", "  admin-bastion: {from: admin-sources, to: {service: bastion}, "
                 "action: allow}", "  admin-bastion: {from: admin-sources, to: {service: "
                 "bastion}, action: allow, order: late}")
    names = {f.name for f in rendered_flows(copy.load())}
    assert {"command-diag-agent-jump", "command-wiki-mirror-jump"} <= names


def test_a_declared_flow_to_a_segment_covers_the_service_flows_inside_it(site):
    """Ruling 4 (second round): `manage` reaches every port on the admin prefix, so the
    derived client flows to fw's and hv1's admin addresses leave rendering; fw's office
    address lies outside it, so the office flow stays."""
    names = {f.name for f in rendered_flows(site)}
    assert not names & {"dns-admin-fw", "ntp-admin-fw", "pxe-admin-hv1"}
    assert {"dns-admin-fw", "ntp-admin-fw", "pxe-admin-hv1"} <= {f.name for f in all_flows(site)}
    assert "dns-office-fw" in names
    manage = [r for r in flows_to(site, "fw") if r.flow == "manage"]
    assert {r.proto for r in manage} == {"any"}


def test_a_declared_flow_narrower_than_a_derived_one_is_refused(copy):
    copy.append("policy.yml", "  desk-out: {from: {host: desk1}, to: internet, action: allow}\n")
    fails(copy, "flow desk-out: says what the derived flow egress-office (egress) says; drop it")


def test_a_declared_flow_spanning_two_derived_ones_covers_both(copy):
    copy.append("policy.yml", "  clients-out: {from: clients, to: internet, action: allow}\n")
    copy.replace("policy.yml", "  visitors: {segments: [guest]}\n",
                 "  visitors: {segments: [guest]}\n  clients: {segments: [office, guest]}\n")
    names = {f.name for f in rendered_flows(copy.load())}
    assert "clients-out" in names and not names & {"egress-office", "egress-guest"}


def test_a_narrowed_icmp_flow_never_covers_every_type(site):
    """Ruling 5: the atoms carry the ICMP types. wiki's echo endpoint admits echo-request
    only, bastion's every type, both on jump's office address; no product derived flow
    targets an ICMP endpoint, so the atoms are compared directly."""
    from fundament_model.derived import _atoms, _subset
    from fundament_model.entities import Flow, Ref

    def flow(service: str) -> Flow:
        return Flow(name=service, source=Ref("group", "staff"), target=Ref("service", service),
                    action="allow", log=False, order="normal", position=0, description=None,
                    endpoints=("echo",))

    narrow, every = _atoms(site, flow("wiki")), _atoms(site, flow("bastion"))
    assert narrow and every
    assert {a[4] for a in narrow} == {("echo-request",)} and {a[4] for a in every} == {()}
    assert not _subset(every, narrow)
    assert _subset(narrow, every)


@pytest.mark.parametrize("extra", ["log: true", "order: early", "order: late, log: true"])
def test_a_narrower_allow_with_another_effect_loads_and_renders(copy, extra):
    """Ruling 10 (second round): a log or another order class is not the derived flow's
    effect, so the site may state it; the derived flow renders beside it."""
    copy.append("policy.yml", f"  desk-out: {{from: {{host: desk1}}, to: internet, "
                              f"action: allow, {extra}}}\n")
    names = {f.name for f in rendered_flows(copy.load())}
    assert {"desk-out", "egress-office"} <= names


def test_an_explicit_normal_class_is_still_a_duplicate(copy):
    copy.append("policy.yml", "  desk-out: {from: {host: desk1}, to: internet, action: allow, "
                              "order: normal}\n")
    fails(copy, "flow desk-out: says what the derived flow egress-office (egress) says; drop it")


def test_an_early_deny_carves_an_exception_from_egress_allow(copy):
    """By design: the deny renders before the derived egress term."""
    copy.append("policy.yml", "  desk-no-out: {from: {host: desk1}, to: internet, "
                              "action: deny, order: early}\n")
    site = copy.load()
    terms = [r.flow for r in flows_between_segments(site) if r.flow in {"desk-no-out",
                                                                       "egress-office"}]
    assert terms.index("desk-no-out") < terms.index("egress-office")
