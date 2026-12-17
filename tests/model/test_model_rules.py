"""Rules (R3.5): egress, masquerade, portal, internet and interface targets,
ICMP types, categories, derived flows, admin sources, NAT, and their Aerleon terms."""

from __future__ import annotations

import ipaddress
import re

import pytest
import yaml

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
    wireguard_peers,
)
from fundament_model.bindings import bind_cloud_hub_firewall
from fundament_model.entities import Ref
from fundament_model.masquerade import host_rules, tunnel_sources
from fundament_model.policy import Nat
from fundament_model.query import addresses
from fundament_model.sources import ref_sources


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
        "command-diag-agent-spoke1", "command-diag-agent-store",
        "command-inventory-pull-anchor1-store", "command-inventory-pull-desk1-store",
        "command-inventory-pull-dir1-store", "command-inventory-pull-hv1-store",
        "command-inventory-pull-jump-store", "command-inventory-pull-spoke1-store",
        "command-inventory-pull-store-store", "proxy-proxy-handbook",
        "proxy-proxy-login", "idp-federation", "oidc-handbook", "share-homes", "share-scratch",
        "syslog-logs-managed", "directory-directory-directory-client", "forward-logs-office",
        "forward-proxy-any", "forward-pages-partner", "listener-wg-listen",
        "pve-management-hv1-admin-sources", "egress-office",
        "egress-guest"]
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


def test_a_declared_flow_never_takes_a_derived_name(copy):
    copy.append("policy.yml",
                "  dhcp-office-fw: {from: {segment: guest}, to: {service: dhcp}, action: allow}\n")
    fails(copy, "flow dhcp-office-fw: the name of a flow the model derives (dhcp); name it "
                "otherwise")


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
        Nat("dnat", "admin", None, None, "192.0.2.10", "tcp", 16514, "192.0.2.66", 514,
            "logs", ("192.0.2.64/26",), "192.0.2.69")]
    assert [(n.kind, n.service, n.port) for n in nat(site, "fw")] == [
        ("dnat", "proxy", 443), ("dnat", "pages", 8080)]
    assert nat(second, "hv1")[0].source == "192.0.2.0/26"


def test_a_forward_reaches_one_provider(copy):
    copy.replace("services.yml", "  provided_by: {host: store}\n  segments: [office]\n  params: "
                 "{transport: plain-tcp}",
                 "  provided_by: {class: file-server}\n  segments: [office]\n"
                 "  params: {transport: plain-tcp}")
    fails(copy, "service logs: a forward reaches one provider; name the host")


@pytest.mark.parametrize("forwards, problem", [
    # hv1 provides sshd (class managed) on its admin address: port 22 is taken.
    ("    - {endpoint: plain, via: hv1, segment: admin, port: 22, from: any}\n",
     "service logs forward plain: port 22/tcp on hv1 admin is sshd's endpoint ssh there"),
    ("    - {endpoint: plain, via: hv1, segment: admin, port: 16514, from: any}\n"
     "    - {endpoint: tls, via: hv1, segment: admin, port: 16514, from: any}\n",
     "service logs forward tls: port 16514/tcp on hv1 admin is taken by logs forward plain"),
])
def test_a_forward_port_never_takes_a_used_port(copy, forwards, problem):
    copy.replace("services.yml", "    - {endpoint: plain, via: hv1, segment: admin, port: 16514, "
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




def _scrape_sources(site, host):
    return next(r.sources for r in host_rules(site, host)
                if r.flow == "scrape-store-node-metrics" and r.family == 4)


def test_a_source_behind_a_derived_masquerade_is_admitted_by_the_nat_address(site):
    """store scrapes from its office address and its backend one; hv1 masquerades backend out
    of its admin port, so anchor1 on admin sees hv1's admin address, never the backend one."""
    assert _scrape_sources(site, "anchor1") == ("192.0.2.10/32", "192.0.2.66/32")


def _fw_scrape(site) -> list[tuple]:
    return [(r.interface, r.sources, r.destinations) for r in flows_between_segments(
        site, own="fw") if r.flow == "scrape-store-node-metrics" and r.family == 4]


def test_a_source_behind_a_gateway_hosts_masquerade_crosses_the_appliance_as_its_address(site):
    """store's backend address leaves hv1 as hv1's admin address: the appliance passes that
    address on admin toward spoke1, and spoke1 admits the same address. Toward anchor1, on hv1's
    own admin segment, it crosses nothing; toward dir1 hv1 routes it untranslated through its
    own office port, so nothing is invented for it."""
    assert _fw_scrape(site) == [
        ("admin", ("192.0.2.10/32",), ("198.51.100.138/32",)),
        ("office", ("192.0.2.66/32",), ("192.0.2.10/32", "192.0.2.20/32", "198.51.100.138/32"))]
    assert "192.0.2.10/32" in _scrape_sources(site, "spoke1")


def test_a_masqueraded_source_opens_nothing_in_the_reverse_direction(site):
    """The translated pass carries the flow's own direction only: no appliance rule leads
    toward hv1's admin address from where the scrape goes, or into the backend segment."""
    rules = [r for r in flows_between_segments(site, own="fw") if r.action == "allow"]
    assert {r.flow for r in rules if "192.0.2.10/32" in r.sources} == {
        "scrape-store-node-metrics", "syslog-logs-managed", "command-inventory-pull-spoke1-store"}
    backend = ipaddress.ip_network("198.51.100.0/26")
    assert not [r for r in rules if any(
        (n := ipaddress.ip_network(v)).version == 4 and n.subnet_of(backend)
        for v in r.sources + r.destinations)]
    assert {r.interface for r in rules if r.flow == "scrape-store-node-metrics"} == {
        "admin", "office"}


def test_a_derived_flow_reaches_a_forwards_published_address(copy):
    """A forward of dir1's ldaps on hv1's admin address: the derived federation flow from store
    crosses the appliance toward the published address on the forward's port; hv1's own
    firewall takes no rule (the DNAT passes it). hv1 is a node, whose role masquerades every
    forward: dir1's rule admits, beside what it held, hv1's address on dir1's segment, the one
    the forwarded connection arrives as."""
    before = [r for r in host_rules(copy.load(), "dir1") if r.flow == "idp-federation"]
    copy.replace("services.yml", "  provided_by: {host: dir1}\n  segments: [office]\n",
                 "  provided_by: {host: dir1}\n  segments: [office]\n  forwards:\n"
                 "    - {endpoint: ldaps, via: hv1, segment: admin, port: 10636, "
                 "from: {segment: office}}\n")
    forwarded = copy.load()
    assert [(r.interface, r.sources, r.destinations, str(r.ports))
            for r in flows_between_segments(forwarded, own="fw")
            if r.flow == "idp-federation"] == [
        ("office", ("192.0.2.66/32",), ("192.0.2.10/32",), "10636")]
    assert not [r for r in flows_to(forwarded, "hv1") if r.flow == "idp-federation"]
    after = [r for r in host_rules(forwarded, "dir1") if r.flow == "idp-federation"]
    assert [(r.family, set(r.sources) - set(b.sources)) for r, b in zip(after, before,
                                                                        strict=True)] == [
        (4, {"192.0.2.69/32"}), (6, set())]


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
        "  lab-remote: {from: {foreign: lab}, to: {segment: remote}, action: allow}\n"))
    copy_two.replace("policy.yml", "flows:\n", "foreign:\n  anywhere: {prefixes: [0.0.0.0/0]}\n"
                     "  lab: {prefixes: [203.0.113.0/24]}\nflows:\n")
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


WIDE = "  roam-remote: {from: roamers, to: {segment: remote}, action: allow, at: [router]}\n"


@pytest.mark.parametrize("flow, peers, finding", [
    (WIDE, "[admin]", True),
    (WIDE.replace("}\n", ", ports: [{proto: tcp, port: 443}]}\n"), "[admin]", False),
    (WIDE, "[admin, roam]", False),
])
def test_a_source_nat_into_a_tunnel_that_hides_senders_a_port_is_not_given_is_a_finding(
        copy_two, flow, peers, finding):
    """probe admits the appliance's tunnel address on 9100 for the client pools; a router flow
    from roam to the whole tunnel segment leaves on that address too, so roam reaches 9100.
    Narrowed to another port, or routed back by the spoke (no NAT), it does not."""
    copy_two.append("policy.yml", flow)
    copy_two.replace("hosts/probe.yml", "allowed: [admin]", f"allowed: {peers}")
    two = copy_two.load()
    tunnel = next(f"{a.address}/32" for a in addresses(two, "fw") if a.segment == "remote")
    lines = [f for f in two.findings if "source NAT into the tunnel" in f]
    assert lines == ([
        f"host probe tcp/9100 admits {tunnel}, the appliance's source NAT into the tunnel; "
        "behind it flow roam-remote passes roam (192.0.2.128/27) to this port, which no flow "
        "to it gives; narrow roam-remote or state the port"] if finding else [])


@pytest.mark.parametrize("areas, finding", [
    (None, False),
    ("[rule, alias]", True),
    ("[rule, outbound]", False),
])
def test_a_tunnel_source_nat_no_converge_area_writes_is_a_finding(copy_two, areas, finding):
    """fw gets tunnel NAT rows derived; with its converge narrowed so the outbound area is
    out, nothing configures them and the model says so."""
    if areas:
        fw = copy_two.data("hosts/fw.yml")
        fw["params"]["fundament.network.opnsense_converge.opnsense_converge_areas"] = (
            yaml.safe_load(areas))
        copy_two.write("hosts/fw.yml", fw)
    two = copy_two.load()
    assert tunnel_sources(two, "fw")
    lines = [f for f in two.findings if "tunnel source NAT rows" in f]
    assert len(lines) == finding
    assert all(f.startswith("host fw: ") and "leaves the outbound area out" in f for f in lines)


def test_one_address_a_spoke_routes_back_passes_the_tunnel_untranslated(copy_two):
    """probe's peer entry for the appliance allows store's one address on office: store's
    scrape is then routed back, so the appliance derives no NAT row for it and probe admits
    it as itself, and the address is in probe's AllowedIPs; the rest of office is still
    translated, so the clients' flow keeps the tunnel address."""
    copy_two.append("policy.yml", "  store-metrics: {from: {host: store, segment: office}, "
                                  "to: {service: spoke-metrics}, action: allow}\n")
    copy_two.replace("hosts/probe.yml", "allowed: [admin]",
                     "allowed: [admin, {host: store, segment: office}]")
    two = copy_two.load()
    tunnel = next(f"{a.address}/32" for a in addresses(two, "fw") if a.segment == "remote")
    store, office = "198.51.100.66/32", ipaddress.ip_network("198.51.100.64/26")
    rows = [(f, s) for f, _, s, _ in tunnel_sources(two, "fw")]
    assert not any(f == "store-metrics" for f, _ in rows)
    clients = [ipaddress.ip_network(s) for f, s in rows if f == "clients-metrics"
               and ipaddress.ip_network(s).subnet_of(office)]
    assert list(ipaddress.collapse_addresses([*clients, ipaddress.ip_network(store)])) == [office]
    rules = {r.flow: r.sources for r in host_rules(two, "probe") if r.family == 4}
    assert rules["store-metrics"] == (store,)
    assert rules["clients-metrics"] == (tunnel, "198.51.100.64/26", "198.51.100.128/26")
    allowed = wireguard_peers(two, "probe", "wg0")[0].allowed
    assert store in allowed and allowed[0] == str(two.segments["admin"].prefix)


def test_a_peer_address_follows_the_families_the_tunnel_carries(copy, copy_two):
    """store has both families on office. Behind probe's IPv4-only tunnel its entry routes the
    /32 alone; behind spoke1's dual-stack tunnel the /32 and the /128."""
    entry = "{host: store, segment: office}"
    copy_two.replace("hosts/probe.yml", "allowed: [admin]", f"allowed: [admin, {entry}]")
    copy.replace("hosts/spoke1.yml", "allowed: [admin, office]", f"allowed: [admin, {entry}]")
    for site, host in ((copy_two.load(), "probe"), (copy.load(), "spoke1")):
        store = {str(s.network) for s in ref_sources(site, Ref("address", "store/office"))}
        tunnel = site.segments["remote"]
        carried = {n.version for n in (tunnel.prefix, tunnel.prefix6) if n is not None}
        mine = set(wireguard_peers(site, host, "wg0")[0].allowed) & store
        assert len(store) == 2 and mine == {
            n for n in store if ipaddress.ip_network(n).version in carried}
        assert len(mine) == len(carried)


def test_a_source_the_gateway_does_not_translate_keeps_its_address(site):
    # desk1's office is hv1's own port, not the masquerade's out interface; hv1 is the gateway.
    assert _scrape_sources(site, "desk1") == ("192.0.2.66/32", "198.51.100.2/32")
    assert _scrape_sources(site, "hv1") == ("192.0.2.66/32", "198.51.100.2/32")


def _path_behind_spoke(site, box: str) -> tuple:
    """The scrape of `box` as each hop renders it: the appliance's passes, its tunnel NAT rows,
    spoke1's forward row, the guest's own rule."""
    passes = [(r.interface, r.sources) for r in flows_between_segments(site, own="fw")
              if r.flow == "scrape-store-node-metrics" and box in r.destinations]
    rows = [(s, d) for flow, key, s, d in tunnel_sources(site, "fw")
            if flow == "scrape-store-node-metrics" and d == box and key == "opt4"]
    hub = [p["from"] for p in bind_cloud_hub_firewall(site, "spoke1")[
        "cloud_hub_firewall_forward_allow"] if p["dest"] == box.removesuffix("/32")]
    guest = next(r.sources for r in host_rules(site, "box1")
                 if r.flow == "scrape-store-node-metrics" and r.family == 4)
    return passes, rows, hub, guest


def _admits_from(site, bridge) -> tuple[list, set]:
    """(the appliance's passes, the hosts' allow rules) whose source lies in the bridge."""
    def inside(r):
        return r.action == "allow" and any((n := ipaddress.ip_network(s)).version == 4
                                           and n.subnet_of(bridge) for s in r.sources)
    return ([r for r in flows_between_segments(site, own="fw") if inside(r)],
            {(h, r) for h in site.hosts for r in host_rules(site, h) if inside(r)})


def test_a_segment_behind_a_tunnel_peer_is_reached_by_flows_and_opens_nothing_back(copy):
    """A bridge behind the spoke spoke1 with one scraped machine. The appliance's peer entry
    for spoke1 routes the bridge: the derived scrape then crosses the appliance into the
    tunnel, passes the spoke's forward chain and is admitted at the guest, as itself where
    spoke1 routes it back and on the appliance's tunnel address too where it does not. With
    the route or without, nothing admits the bridge back."""
    copy.append("segments.yml", "edge-bridge:\n  masquerade: true\n  role: backend\n"
                "  prefix: 198.51.100.224/28\n  gateway: 1\n")
    copy.write("attachments/edge-bridge.yml", {
        1: {"owner": "spoke1", "interface": "brx", "static": True},
        10: {"owner": "box1", "static": True}})
    copy.replace("hosts/spoke1.yml", "  - {name: wgb, type: wireguard}\n",
                 "  - {name: wgb, type: wireguard}\n  - {name: brx, type: bridge}\n")
    copy.replace("hosts/spoke1.yml", "classes: [edge-node]", "classes: [edge-node, cloud-hub]")
    copy.write("hosts/box1.yml", {"kind": "machine", "os": "debian-12", "classes": ["managed"],
                                  "interfaces": [{"name": "eth0", "type": "ethernet",
                                                  "mac": "02:00:00:00:0b:01"}]})
    copy.replace("services.yml", "monitoring: {via: [admin, office, remote]}",
                 "monitoring: {via: [admin, office, remote, edge-bridge]}")
    bridge = ipaddress.ip_network("198.51.100.224/28")
    # store scrapes from office and, behind hv1's masquerade, as hv1's admin address.
    store, nat, box = "192.0.2.66/32", "192.0.2.10/32", "198.51.100.234/32"
    unrouted = copy.load()
    assert _path_behind_spoke(unrouted, box) == ([], [], [], (nat, store))
    passes, hosts = _admits_from(unrouted, bridge)
    assert not passes
    copy.replace("hosts/fw.yml", "{host: spoke1, allowed: [remote]}",
                 "{host: spoke1, allowed: [remote, edge-bridge]}")
    routed = copy.load()
    tunnel = next(f"{a.address}/32" for a in addresses(routed, "fw") if a.segment == "remote")
    passes, rows, hub, guest = _path_behind_spoke(routed, box)
    # store's backend address crosses as hv1's admin address, behind hv1's masquerade.
    assert passes == [("admin", (nat,)), ("office", (store,))]
    assert rows == []
    assert len(hub) == 1 and store in hub[0] and tunnel not in hub[0]
    assert not any(ipaddress.ip_network(s).overlaps(bridge) for s in hub[0])
    assert set(guest) == {nat, store}
    # spoke1's own bridge address stays a source of its derived command at anchor1, as before
    # the route; the appliance renders nothing from the bridge.
    assert _admits_from(routed, bridge) == ([], hosts)
    copy.replace("hosts/spoke1.yml", "allowed: [admin, office]", "allowed: [admin]")
    _, rows, hub, guest = _path_behind_spoke(copy.load(), box)
    assert rows == [(store, box)]
    assert {store, tunnel} <= set(hub[0])
    assert set(guest) == {nat, store, tunnel}


def test_a_provider_behind_a_forward_admits_the_source_as_the_tunnel_delivers_it(copy):
    """box1 on spoke1's bridge serves depot, which spoke1 forwards from its tunnel address.
    spoke1 routes office back no more, so the appliance translates office into the tunnel;
    the forward keeps the source, so box1 admits office and the tunnel address. The
    appliance's pass and spoke1's own rules stay what they were."""
    copy.append("segments.yml", "edge-bridge:\n  masquerade: true\n  role: backend\n"
                "  prefix: 198.51.100.224/28\n  gateway: 1\n")
    copy.write("attachments/edge-bridge.yml", {
        1: {"owner": "spoke1", "interface": "brx", "static": True},
        10: {"owner": "box1", "static": True}})
    copy.replace("hosts/spoke1.yml", "  - {name: wgb, type: wireguard}\n",
                 "  - {name: wgb, type: wireguard}\n  - {name: brx, type: bridge}\n")
    copy.replace("hosts/spoke1.yml", "classes: [edge-node]", "classes: [edge-node, cloud-hub]")
    copy.replace("hosts/spoke1.yml", "allowed: [admin, office]", "allowed: [admin]")
    copy.write("hosts/box1.yml", {"kind": "machine", "os": "debian-12", "classes": ["managed"],
                                  "interfaces": [{"name": "eth0", "type": "ethernet",
                                                  "mac": "02:00:00:00:0b:01"}]})
    copy.replace("services.yml", "monitoring: {via: [admin, office, remote]}",
                 "monitoring: {via: [admin, office, remote, edge-bridge]}")
    copy.append("policy.yml", "  office-depot: {from: {segment: office}, to: {service: depot},"
                " action: allow}\n")
    copy.append("services.yml", "depot:\n  type: static-site\n  provided_by: {host: box1}\n"
                "  segments: [edge-bridge]\n")
    direct = copy.load()
    copy.replace("services.yml", "  segments: [edge-bridge]\n", "  segments: [edge-bridge]\n"
                 "  forwards:\n    - {endpoint: http, via: spoke1, segment: remote, port: 8081, "
                 "from: {segment: office}}\n")
    forwarded = copy.load()
    tunnel = next(f"{a.address}/32" for a in addresses(forwarded, "fw") if a.segment == "remote")
    office = str(forwarded.segments["office"].prefix)

    def depot(site, host):
        return [set(r.sources) for r in host_rules(site, host)
                if r.flow == "office-depot" and r.family == 4]

    assert depot(direct, "box1") == [{office}]
    assert depot(forwarded, "box1") == [{office, tunnel}]
    assert not depot(forwarded, "spoke1")
    passes = [r.sources for r in flows_between_segments(forwarded, own="fw")
              if r.flow == "office-depot" and r.family == 4]
    assert passes == [(office,)]


def _without_office_logs(copy) -> None:
    """The fixture's office-logs covers the forward's implicit flow; without it the flow
    renders on store."""
    copy.replace("policy.yml", "  office-logs:\n    from: {segment: office}\n    to: {service: "
                 "logs}\n    action: allow\n    description: Office hosts ship their logs, "
                 "through the forward on hv1 too.\n", "")


def _forwarded(site) -> list[tuple[str, ...]]:
    return [r.sources for r in host_rules(site, "store")
            if r.flow == "forward-logs-office" and r.family == 4]


def test_a_forward_through_a_node_is_admitted_as_the_nodes_address(copy):
    """hv1 runs the node role, which masquerades every forward toward target and port: the
    office arrives at store as hv1's address on store's segment, and only as that; the lock's
    dnat line says so."""
    from fundament_model.policy_lock import lock_lines

    _without_office_logs(copy)
    site = copy.load()
    assert _forwarded(site) == [("192.0.2.69/32",)]
    assert [line for line in lock_lines(site) if line.startswith("dnat hv1")] == [
        "dnat hv1 on admin tcp/16514 from 192.0.2.64/26 to 192.0.2.10 forward 192.0.2.66:514 "
        "service logs as 192.0.2.69"]


def test_a_forward_through_an_incus_host_keeps_the_source(copy):
    """An Incus host's proxy device is a DNAT alone: the office arrives at store as itself."""
    _without_office_logs(copy)
    copy.replace("hosts/anchor1.yml", "classes: [managed]", "classes: [managed, incus-host]")
    copy.replace("services.yml", "via: hv1, segment: admin, port: 16514,",
                 "via: anchor1, segment: admin, port: 16514,")
    site = copy.load()
    assert all("192.0.2.64/26" in sources for sources in _forwarded(site))
    assert [n.translated for n in nat(site, "anchor1") if n.kind == "dnat"] == [None]


def test_forward_admits_its_sources_as_they_arrive_at_the_forwarding_host(copy_two):
    """The licence forward on an Incus spoke's tunnel address, from a group of desks and the
    management segment. The appliance passes the desks into the tunnel and translates them to
    its tunnel address; the spoke routes the management segment back, so that arrives as
    itself. The spoke's DNAT rows, its limit chain and the lock's dnat line take what arrives
    there, the desks before the tunnel NAT beside their tunnel address as every host rule does
    (host-admits-source-and-tunnel-address); the appliance's pass admits the desks alone."""
    from fundament_model.bindings import bind_incus_host
    from fundament_model.masquerade import forward_arrivals
    from fundament_model.policy_lock import lock_lines

    copy_two.replace("policy.yml", "  roamers: {segments: [roam]}\n",
                     "  roamers: {segments: [roam]}\n  desks: {hosts: [desk1, lab1]}\n")
    for endpoint in ("rlm", "isv"):
        copy_two.replace("services.yml", f"{{endpoint: {endpoint}, via: probe, segment: remote, "
                         "from: any}", f"{{endpoint: {endpoint}, via: probe, segment: remote, "
                         "from: [desks, {segment: admin}]}")
    copy_two.replace("hosts/probe.yml", "hardware: generic-server",
                     "hardware: generic-server\nclasses: [incus-host]")
    site = copy_two.load()
    desks = ("198.51.100.84/32", "198.51.100.94/32", "198.51.100.158/32")
    tunnel = "192.0.2.65/32"
    fwd = site.services["cloud-license"].forwards[0]
    assert {ref.name: [str(n) for n in nets] for ref, nets in forward_arrivals(site, fwd)} == {
        "desks": [tunnel, *desks], "admin": ["198.51.100.0/26"]}
    assert {s for r in flows_between_segments(site, own="fw")
            if r.flow == "forward-cloud-license-desks" for s in r.sources} == set(desks)
    limits = bind_incus_host(site, "probe")["incus_host_forward_limits"]
    assert [row["sources"] for row in limits] == [[tunnel, "198.51.100.0/26", *desks]] * 2
    assert [line.split(" to ")[0] for line in lock_lines(site) if line.startswith("dnat probe")] \
        == [f"dnat probe on remote tcp/{port} from {tunnel},198.51.100.0/26,{','.join(desks)}"
            for port in (5053, 5054)]


def test_a_forward_admitted_as_translated_is_no_finding(copy):
    """Through the node every source arrives as hv1's address, so the check tests that one
    address: with no flow from the office to the sink (office-logs gone, the forward's kind in
    check), the syslog clients' flow admits hv1 to its plain endpoint, so the forward is no
    finding; without that flow it is."""
    def unadmitted() -> list[str]:
        return [f for f in copy.load().findings if "its source is not admitted to" in f]
    copy.append("site.yml", "policy: {kinds: {forward: check}}\n")
    _without_office_logs(copy)
    assert unadmitted() == []
    copy.replace("policy.yml", "implicit_off: [share-homes]",
                 "implicit_off: [share-homes, syslog-logs-managed]")
    assert unadmitted() == [
        "service logs: forward plain via hv1 port 16514: every source arrives as 192.0.2.69/32, "
        "which no flow admits to service logs plain on store; the forward publishes a port its "
        "source is not admitted to"]
