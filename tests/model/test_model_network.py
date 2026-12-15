"""The network model: a carried bridge, foreign prefixes, where a flow renders, a flow's ports,
the gateway's own inbound set, a play target's hop, forwards with sources, pool rows."""

from __future__ import annotations

import importlib.util
import pathlib
import re
from dataclasses import replace

import pytest

from fundament_model import ModelError, connection, flows_between_segments, flows_to
from fundament_model.bindings import bind_incus_host, bind_opnsense_converge, bind_proxmox
from fundament_model.guests import guest, reach_hop
from fundament_model.hostnet import carried, in_use
from fundament_model.opnsense import reservations, rules_and_aliases
from fundament_model.query import dhcp_pool
from fundament_model.resolve import site_addresses, site_names
from fundament_model.secret_slots import derive_all
from fundament_model.servers import search_list

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "nat_reconcile",
    ROOT / "collections/ansible_collections/fundament/virt/plugins/filter/nat_reconcile.py")
_nat = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_nat)
_spec = importlib.util.spec_from_file_location(
    "forward_limit",
    ROOT / "collections/ansible_collections/fundament/virt/plugins/filter/forward_limit.py")
_limit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_limit)

BRIDGE = "  - {name: vmbr3, type: bridge, carries: guest}\n"


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def named(rules, flow):
    return [r for r in rules if r.flow == flow]


def flow_row(body: str) -> str:
    return f"  extra: {{{body}}}\n"


def test_a_carried_bridge_gives_the_guest_its_nic_and_the_parent_nothing(site):
    assert carried(site, "hv1") == {"guest": "vmbr3"}
    assert {"vmbr3", "vlan30"} <= in_use(site.hosts["hv1"], site_addresses(site))
    nic = next(n for n in guest(site, "vm1").nics if n.segment == "guest")
    assert nic.bridge == "vmbr3"
    assert not [a for a in site_addresses(site) if a.owner == "hv1" and a.segment == "guest"]
    assert not [n for n in site_names(site) if n.owner == "hv1" and n.segment == "guest"]
    row = next(b for b in bind_proxmox(site, "hv1")["proxmox_network"]["bridges"]
               if b["name"] == "vmbr3")
    assert (row["cidr"], row["ports"], row["accept_ra"]) == ("", ["vlan30"], False)


def test_a_bridge_pins_its_mac_to_a_port_beneath_it(copy):
    """`mac_from` names a port under the bridge, through vlans and bonds; the node's
    bridge stanza carries that MAC, so the address survives a bond failover. Without it the
    kernel chooses."""
    copy.replace("hosts/hv1.yml", "{name: vmbr2, type: bridge,",
                 "{name: vmbr2, type: bridge, mac_from: lan0,")
    bridges = {b["name"]: b for b in bind_proxmox(copy.load(), "hv1")["proxmox_network"]["bridges"]}
    assert bridges["vmbr2"]["mac"] == "02:00:00:00:01:01"  # lan0's, via vlan20 and vmbr0
    assert bridges["vmbr0"]["mac"] == ""


@pytest.mark.parametrize("old, new, problem", [
    ("{name: vmbr2, type: bridge,", "{name: vmbr2, type: bridge, mac_from: bmc,",
     "interface vmbr2: mac_from bmc is no port beneath vmbr2 with a MAC of its own"),
    ("{name: vmbr2, type: bridge,", "{name: vmbr2, type: bridge, mac_from: vlan20,",
     "interface vmbr2: mac_from vlan20 is no port beneath vmbr2 with a MAC of its own"),
    ("{name: vmbr2, type: bridge,",
     '{name: vmbr2, type: bridge, mac: "02:00:00:00:01:01", mac_from: lan0,',
     "interface vmbr2: mac and mac_from; a bridge pins its MAC one way"),
    ("parent: vmbr0, bridge: vmbr2}", "parent: vmbr0, bridge: vmbr2, mac_from: lan0}",
     "interface vlan20: mac_from on a vlan; only a bridge takes a port's MAC"),
])
def test_a_bad_mac_from_is_refused(copy, old, new, problem):
    copy.replace("hosts/hv1.yml", old, new)
    fails(copy, problem)


@pytest.mark.parametrize("rel, old, new, problem", [
    ("hosts/hv1.yml", BRIDGE, "  - {name: vmbr3, type: bridge, carries: nowhere}\n",
     "interface vmbr3: carries nowhere, which is no segment"),
    ("hosts/hv1.yml", "parent: vmbr0, bridge: vmbr3}",
     "parent: vmbr0, bridge: vmbr3, carries: guest}", "only a bridge carries a segment"),
    ("hosts/hv1.yml", BRIDGE, "  - {name: vmbr3, type: bridge, carries: guest, dhcp: true}\n",
     "holds no address and has no role"),
    ("hosts/hv1.yml", BRIDGE, BRIDGE + "  - {name: vmbr4, type: bridge, carries: guest}\n",
     "guest is carried by vmbr3 already"),
    ("hosts/hv1.yml", BRIDGE, "  - {name: vmbr3, type: bridge, carries: remote}\n",
     "carries remote, which no guest uses"),
    ("hosts/hv1.yml", BRIDGE, "  - {name: vmbr3, type: bridge, carries: office}\n",
     "carries office, where it holds an address at index 5"),
    ("hosts/hv1.yml", BRIDGE, "  - {name: vmbr3, type: bridge}\n",
     "vm vm1: on segment guest, where parent hv1 holds no address and carries no bridge"),
])
def test_a_carried_bridge_is_refused(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_only_a_parent_carries(copy):
    copy.replace("hosts/store.yml", "interfaces:\n",
                 "interfaces:\n  - {name: br9, type: bridge, carries: guest}\n")
    fails(copy, "only a parent bridges for guests")


def _fw_rule(site, label):
    rules, _ = rules_and_aliases(site, "fw", "tag", "p-")
    return [r["fields"] for r in rules if r["description"].startswith(f"tag {label}")]


def test_clients_reach_their_gateway_without_a_flow_row(site):
    dns = _fw_rule(site, "dns-guest-fw guest")
    assert {f["destination_net"] for f in dns} == {"192.0.2.129/32"}
    ping = _fw_rule(site, "ping-guest-fw guest")
    assert [(f["protocol"], f["icmptype"], f["destination_net"]) for f in ping] == [
        ("ICMP", "echoreq", "192.0.2.129/32")]
    # The crossing set a client's verdict reads stays the crossing set.
    assert not named(flows_between_segments(site), "ping-guest-fw")


def test_one_flag_closes_a_segments_gateway(copy):
    copy.replace("segments.yml", "  role: guest\n", "  role: guest\n  gateway_access: false\n")
    site = copy.load()
    assert not _fw_rule(site, "dns-guest-fw") and not _fw_rule(site, "ping-guest-fw")
    assert _fw_rule(site, "dns-office-fw office")


def test_the_flag_is_a_routed_segments(copy):
    copy.replace("segments.yml", "  role: backend\n  prefix: 198.51.100.0/26",
                 "  role: backend\n  gateway_access: false\n  prefix: 198.51.100.0/26")
    fails(copy, "segment backend: gateway_access is a routed segment's")


def test_a_deny_to_a_foreign_row_is_a_logged_rule_in_every_family(site):
    rules = named(flows_between_segments(site), "visitors-not-partner")
    assert [(r.interface, r.family, r.sources, r.destinations, r.log) for r in rules] == [
        ("guest", 4, ("192.0.2.128/26",), ("203.0.113.128/25",), True),
        # The segment has no IPv6 prefix, and is blocked on its interface all the same.
        ("guest", 6, ("::/0",), ("2001:db8:ff::/48",), True)]
    assert all(r.exclude == () for r in rules)


def test_only_a_block_reaches_a_segment_the_appliance_does_not_gateway(copy):
    copy.append("policy.yml", "  no-backend: {from: visitors, to: {segment: backend}, "
                "action: deny}\n  yes-backend: {from: staff, to: {segment: backend}, "
                "action: allow}\n")
    site = copy.load()
    rules = flows_between_segments(site)
    assert [r.destinations for r in named(rules, "no-backend")] == [("198.51.100.0/26",)]
    assert not named(rules, "yes-backend")


def test_a_foreign_row_is_a_source(copy):
    copy.append("policy.yml", "  in-from-partner: {from: {foreign: partner}, "
                "to: {service: bastion}, action: allow}\n")
    site = copy.load()
    (rule,) = [r for r in named(flows_between_segments(site), "in-from-partner")
               if r.family == 4][:1]
    assert rule.interface is None and rule.sources == ("203.0.113.128/25",)
    assert named(flows_to(site, "jump"), "in-from-partner")


@pytest.mark.parametrize("row, problem", [
    ("{prefix: 203.0.113.0/25, prefixes: [203.0.113.128/25]}", "say prefix or prefixes"),
    ("{description: none}", "say prefix or prefixes"),
    ("{prefix: 203.0.113.1/25}", "has host bits set"),
])
def test_a_foreign_row_is_refused(copy, row, problem):
    copy.replace("policy.yml", "foreign:\n", f"foreign:\n  bad: {row}\n")
    fails(copy, problem)


@pytest.mark.parametrize("body, problem", [
    ("from: staff, to: {foreign: nobody}, action: deny", "no such foreign nobody"),
    ("from: {foreign: partner}, to: {foreign: partner}, action: deny", "crosses nothing"),
    ("from: staff, to: {segment: admin}, action: allow, at: [moon]", "at is a list of"),
    ("from: staff, to: {foreign: partner}, action: deny, at: [host]", "it renders nowhere"),
    ("from: staff, to: {service: wiki}, action: allow, ports: [{proto: tcp, port: 1}]",
     "ports narrow a flow to a segment, a class, an interface, a foreign row"),
    ("from: staff, to: {segment: admin}, action: allow, ports: [{proto: tcp}]", "extra ports 0"),
    # opnsense-rules
    ("from: staff, to: {multicast: 192.0.2.1}, action: allow", "is no multicast group"),
    ("from: staff, to: {fqdn: mirror}, action: deny", "is no host name with a domain"),
    ("from: staff, to: {multicast: 224.0.0.251}, action: allow, at: [host]", "renders nowhere"),
    ("from: {portal: guest}, to: {service: wiki}, action: allow, at: [host]",
     "from a portal renders at the router only"),
    ("from: {portal: office}, to: {service: wiki}, action: allow", "office has no captive portal"),
    ("from: staff, to: {segment: admin}, action: allow, ports: [{proto: esp, port: 50}]",
     "esp has no port"),
])
def test_a_flow_is_refused(copy, body, problem):
    copy.append("policy.yml", flow_row(body))
    fails(copy, problem)


def test_a_flow_renders_where_it_says(site, copy):
    # at: [router]: the appliance passes it, no host's firewall opens for it.
    assert named(flows_between_segments(site), "operators-office")
    assert not named(flows_to(site, "jump"), "operators-office")
    copy.append("policy.yml", flow_row("from: staff, to: {segment: backend}, action: deny, "
                                       "at: [host]"))
    other = copy.load()
    assert not named(flows_between_segments(other), "extra")
    assert named(flows_to(other, "jump"), "extra")


def test_a_flow_at_one_place_covers_no_derived_flow(copy):
    copy.append("policy.yml", flow_row("from: {segment: guest}, to: {service: resolver}, "
                                       "action: allow, at: [router]"))
    site = copy.load()  # no twin refusal: one place is another effect
    assert named(flows_to(site, "fw"), "dns-guest-fw")


def test_a_flow_to_a_port_on_a_segment(site):
    between = named(flows_between_segments(site), "visitors-demo")
    assert [(r.interface, r.proto, str(r.ports), r.destinations) for r in between] == [
        ("guest", "tcp", "8443", ("192.0.2.64/26",))]
    (on_host,) = named(flows_to(site, "jump"), "visitors-demo")[:1]
    assert (on_host.proto, str(on_host.ports)) == ("tcp", "8443")


def test_the_hop_is_on_the_default_route_for_the_seed_and_the_connection(copy):
    """Two segments shared with the carrier, the default route's second in site order."""
    copy.replace("hosts/robot1.yml", "reach: {via: jump}", "reach: {via: hv1}")
    copy.replace("hosts/robot1.yml", "kind: machine\n", "kind: machine\ndefault_route: backend\n")
    copy.append("attachments/admin.yml", '50: {owner: robot1, mac: "02:00:00:00:09:02"}\n')
    site = copy.load()
    target, carrier = reach_hop(site, "robot1")
    assert (target.segment, carrier.segment) == ("backend", "backend")
    assert connection(site, "robot1").address == target.address


def test_search_domains_follow_the_zones(copy):
    copy.append("site.yml", "search: [intra.example.org]\n")
    site = copy.load()
    assert search_list(site, "guest") == ("guest.example.org", "example.org", "intra.example.org")


def test_a_forward_names_its_sources(copy):
    copy.replace("services.yml", ", from: {segment: office}}", "}")
    fails(copy, "forward 0")


@pytest.mark.parametrize("source, problem", [
    ("[any, {segment: office}]", "from: any stands alone, not in a list"),
    ("[]", "from: an empty list admits nobody"),
    ("{foreign: nobody}", "no such foreign nobody"),
    ("{host: jump}", "forward 0 from: expected"),
])
def test_a_forwards_sources_are_refused(copy, source, problem):
    copy.replace("services.yml", "from: {segment: office}}", f"from: {source}}}")
    fails(copy, problem)


def test_a_forward_from_a_list_admits_each_source_and_is_internet_facing_as_a_whole(copy):
    """One published port, several sources: the DNAT takes their union, one row per prefix
    on the node, and every source arrives as the node's one address; each source has its
    implicit flow, and a foreign row in the list makes every one `forward-internet`. Through a
    host that keeps the source, an entry's flow off is a prefix the finding names."""
    from fundament_model import all_flows
    from fundament_model.policy import nat

    copy.replace("services.yml", "port: 16514, from: {segment: office}}",
                 "port: 16514, from: [{segment: office}, visitors, {foreign: partner}]}")
    site = copy.load()
    (dnat,) = [n for n in nat(site, "hv1") if n.kind == "dnat"]
    assert dnat.sources == ("192.0.2.64/26", "192.0.2.128/26", "203.0.113.128/25")
    assert dnat.translated == "192.0.2.69"
    assert [r["source"] for r in bind_proxmox(site, "hv1")["proxmox_nat"]["forwards"]] == [
        "192.0.2.64/26", "192.0.2.128/26", "203.0.113.128/25"]
    assert {f.name: f.origin for f in all_flows(site) if f.name.startswith("forward-logs")} == {
        "forward-logs-office": "forward-internet", "forward-logs-visitors": "forward-internet",
        "forward-logs-partner": "forward-internet"}
    assert not [f for f in site.findings if "its source is not admitted to" in f]
    copy.replace("hosts/anchor1.yml", "classes: [managed]", "classes: [managed, incus-host]")
    copy.replace("services.yml", "via: hv1, segment: admin, port: 16514,",
                 "via: anchor1, segment: admin, port: 16514,")
    copy.replace("policy.yml", "implicit_off: [share-homes]",
                 "implicit_off: [share-homes, forward-logs-partner]")
    assert [f for f in copy.load().findings if "its source is not admitted to" in f] == [
        "service logs: forward plain via anchor1 port 16514: no flow from segment office, group "
        "visitors, foreign partner reaches service logs plain (203.0.113.128/25 not admitted on "
        "store); the forward publishes a port its source is not admitted to"]


def test_a_forward_from_a_foreign_row_without_ipv4_is_refused(copy):
    copy.replace("policy.yml", "foreign:\n", 'foreign:\n  six: {prefix: "2001:db8:ee::/48"}\n')
    copy.replace("services.yml", "from: {segment: office}}", "from: {foreign: six}}")
    fails(copy, "from six holds no IPv4 prefix")


WANT = {"source": "192.0.2.64/26", "address": "192.0.2.10", "proto": "tcp", "port": 16514,
        "to_address": "192.0.2.66", "to_port": 514, "comment": "fundament forward logs",
        "translate": True}
SAVED = """*nat
-A PREROUTING -s 192.0.2.64/26 -d 192.0.2.10/32 -p tcp -m tcp --dport 16514 -m comment --comment "fundament forward logs" -j DNAT --to-destination 192.0.2.66:514
-A POSTROUTING -d 192.0.2.66/32 -p tcp -m tcp --dport 514 -m comment --comment "fundament forward logs" -j MASQUERADE
COMMIT
"""  # noqa: E501


def test_the_binding_writes_one_forward_per_source(site):
    (row,) = bind_proxmox(site, "hv1")["proxmox_nat"]["forwards"]
    assert row == WANT


def through_incus(copy, source: str = "{segment: office}"):
    copy.replace("hosts/anchor1.yml", "classes: [managed]", "classes: [managed, incus-host]")
    copy.replace("services.yml", "via: hv1, segment: admin, port: 16514, from: {segment: office}",
                 f"via: anchor1, segment: admin, port: 16514, from: {source}")
    return bind_incus_host(copy.load(), "anchor1")["incus_host_forward_limits"]


def test_a_limit_through_an_incus_host_admits_only_its_sources(copy):
    """A proxy device takes no source, so the host drops everyone else before its DNAT; the
    office's IPv6 prefix is left out, as the listener is IPv4."""
    limits = through_incus(copy)
    assert limits == [{"address": "192.0.2.20", "proto": "tcp", "port": 16514,
                       "sources": ["192.0.2.64/26"]}]
    match = "-d 192.0.2.20/32 -p tcp -m tcp --dport 16514"
    assert _limit.forward_limit_rules(limits) == [
        f"-A fundament-forward -s 192.0.2.64/26 {match} -j RETURN",
        f"-A fundament-forward {match} -j DROP"]


def test_a_limited_forward_no_flow_covers_is_a_finding(copy):
    """Through a host that keeps the source (an Incus host), each prefix of a limited forward
    is tested at the provider: a flow from one office host covers part of the office only,
    and a forward from any is never one. The kind `forward` in check, so its implicit flow
    does not admit the source itself."""
    def unadmitted() -> list[str]:
        return [f for f in copy.load().findings if "its source is not admitted to" in f]
    copy.replace("hosts/anchor1.yml", "classes: [managed]", "classes: [managed, incus-host]")
    copy.replace("services.yml", "via: hv1, segment: admin, port: 16514,",
                 "via: anchor1, segment: admin, port: 16514,")
    copy.append("site.yml", "policy: {kinds: {forward: check}}\n")
    assert unadmitted() == []
    copy.replace("policy.yml", "  office-logs:\n    from: {segment: office}\n",
                 "  office-logs:\n    from: {host: desk1}\n")
    assert unadmitted() == [
        "service logs: forward plain via anchor1 port 16514: no flow from segment office reaches "
        "service logs plain (192.0.2.64/26 not admitted on store); the forward publishes a port "
        "its source is not admitted to"]
    copy.replace("services.yml", "port: 16514, from: {segment: office}}", "port: 16514, from: any}")
    assert unadmitted() == []


def test_a_forward_from_any_through_an_incus_host_writes_no_limit(copy):
    assert through_incus(copy, "any") == []
    assert not _limit.forward_limit_plan("", _limit.forward_limit_rules([]))["changed"]


def test_a_forward_in_place_stays_and_a_changed_one_is_replaced():
    assert _nat.forward_reconcile(SAVED, [WANT]) == {"add": [], "delete": []}
    for changed in ({**WANT, "source": ""}, {**WANT, "port": 2222}):
        plan = _nat.forward_reconcile(SAVED, [changed])
        assert plan["add"] == [changed]
        assert [line.split()[0] for line in plan["delete"]] == ["PREROUTING"]


def test_a_static_row_is_a_reservation_outside_the_pool(site):
    # vm1 at index 30 of the guest segment: static, with a MAC.
    assert dhcp_pool(site, "guest") == [("192.0.2.130", "192.0.2.157"),
                                        ("192.0.2.159", "192.0.2.190")]
    assert [r["fields"]["ip_address"] for r in reservations(site, "fw", "tag", "p-")
            if r["description"] == "tag vm1"] == ["192.0.2.94", "192.0.2.158"]


def test_a_delivered_appliance_takes_its_subscription_slot_and_is_listed_without_a_mirror(copy):
    """The stated mirror stands for the key, since `check` reads no store; a router VM's key
    is its build's. The slot's kind is one the secret lookup returns."""
    slot, mirror = "host/fw/firmware-subscription", "opnsense_converge_firmware_mirror"
    bare = copy.load()
    assert bind_opnsense_converge(bare, "fw")["opnsense_converge_subscription_slot"] == slot
    assert [s.slot.kind for s in derive_all(bare)[0] if s.ref == slot] == ["text"]
    [line] = [f for f in bare.findings if slot in f]
    assert line.startswith(f"slot {slot} (class firewall): without a business key")
    copy.append("hosts/fw.yml", "params:\n  fundament.network.opnsense_converge."
                f"{mirror}: https://mirror.example.org\n")
    assert not [f for f in copy.load().findings if slot in f]
    # A router VM, by the one fact the binding asks: it has a placement.
    placed = next(h.placement for h in bare.hosts.values() if h.placement is not None)
    vm = replace(bare, hosts=bare.hosts | {"fw": replace(bare.hosts["fw"], placement=placed)})
    assert bind_opnsense_converge(vm, "fw")["opnsense_converge_subscription_slot"] == ""


def test_a_delivered_appliance_holds_root_s_password_and_a_router_vm_the_hash_of_it(site):
    """Two slots, so a stored hash is never sent to a box as the password."""
    def roots(model):
        return {str(s.ref): s.slot.kind for s in derive_all(model)[0]
                if str(s.ref).startswith("host/fw/root-")}

    def bound(model):
        return bind_opnsense_converge(model, "fw")["opnsense_converge_root_password_slot"]

    assert roots(site) == {"host/fw/root-password": "text"}
    assert bound(site) == "host/fw/root-password"
    assert not [f for f in site.findings if "host/fw/root-" in f]
    placed = next(h.placement for h in site.hosts.values() if h.placement is not None)
    vm = replace(site, hosts=site.hosts | {"fw": replace(site.hosts["fw"], placement=placed)})
    assert roots(vm) == {"host/fw/root-password-hash": "hash"}
    assert bound(vm) == ""
