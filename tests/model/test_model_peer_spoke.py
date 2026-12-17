"""The appliance is a spoke: it dials a Linux hub that gateways the tunnel segment and the
persons' pool, and what lies behind the hub's peer entry is reached through the tunnel."""

from __future__ import annotations

import ipaddress

from fundament_model import addresses, flows_between_segments
from fundament_model.masquerade import host_rules, tunnel_sources
from fundament_model.vulns import pull_path, unpulled_findings

POOL = ipaddress.ip_network("198.51.100.128/26")
STAR = ipaddress.ip_network("198.51.100.208/28")


def _spoke_appliance(copy, allowed: str = "remote, edge-bridge") -> None:
    """The example site with the roles turned round: anchor1 is the hub, gateway of the pool
    `remote` (IKEv2) and of the tunnel `star` and of a bridge with one machine; the appliance
    holds an address on `star`, dials the hub and states what lies behind it."""
    copy.write("hosts/anchor1.yml", {
        "kind": "machine", "os": "debian-12", "classes": ["managed", "cloud-hub"],
        "default_route": "uplink",
        "interfaces": [{"name": "eth0", "type": "ethernet", "mac": "02:00:00:00:0a:01"},
                       {"name": "wgn", "type": "wireguard", "listen_port": 51820},
                       {"name": "wgs", "type": "wireguard", "listen_port": 51821,
                        "peers": [{"host": "fw", "allowed": ["admin", "office"]}]},
                       {"name": "ipsec0", "type": "ipsec"}, {"name": "brx", "type": "bridge"}],
        "names": [{"name": "anchor-gw", "at": "uplink", "public": True}]})
    copy.write("attachments/remote.yml", {
        1: {"owner": "anchor1", "interface": "ipsec0", "static": True},
        10: {"owner": "spoke1", "interface": "wg0", "static": True}})
    copy.append("segments.yml", "star:\n  role: vpn\n  prefix: 198.51.100.208/28\n  gateway: 1\n"
                "edge-bridge:\n  masquerade: true\n  role: backend\n"
                "  prefix: 198.51.100.224/28\n  gateway: 1\n")
    copy.write("attachments/star.yml", {1: {"owner": "anchor1", "interface": "wgs",
                                            "static": True},
                                        2: {"owner": "fw", "interface": "wg0", "static": True}})
    copy.write("attachments/edge-bridge.yml", {
        1: {"owner": "anchor1", "interface": "brx", "static": True},
        10: {"owner": "box1", "static": True}})
    copy.write("attachments/uplink.yml", {2: {"owner": "fw", "interface": "wan0", "static": True},
                                          3: {"owner": "anchor1", "interface": "eth0",
                                              "static": True}})
    copy.write("hosts/box1.yml", {"kind": "machine", "os": "debian-12", "classes": ["managed"],
                                  "interfaces": [{"name": "eth0", "type": "ethernet",
                                                  "mac": "02:00:00:00:0b:01"}]})
    copy.replace("services.yml", "anchor:\n  type: node-anchor",
                 "ike:\n  type: ikev2\n  provided_by: {host: anchor1}\n  segments: [uplink]\n"
                 "anchor:\n  type: node-anchor")
    copy.replace("services.yml", "monitoring: {via: [admin, office, remote]}",
                 "monitoring: {via: [admin, office, remote, edge-bridge]}")
    copy.replace("segments.yml", "  members: admins\n  egress: deny\n  role: vpn",
                 "  members: admins\n  role: vpn")
    copy.replace("hosts/fw.yml", "kind: appliance\n", "kind: appliance\ndefault_route: uplink\n")
    copy.replace("hosts/fw.yml", "    listen_port: 51820\n    peers:\n"
                 "      - {host: spoke1, allowed: [remote]}",
                 "    peers:\n      - {host: anchor1, allowed: [" + allowed + "], "
                 "endpoint: {segment: uplink}, keepalive: 25}")


def _rules(site, interface):
    return [r for r in flows_between_segments(site, own="fw") if r.interface == interface]


def _from_pool(rule) -> bool:
    return any((n := ipaddress.ip_network(s)).version == 4 and n.subnet_of(POOL)
               for s in rule.sources)


def test_a_source_behind_a_peer_is_passed_where_its_flow_says_so(copy):
    _spoke_appliance(copy)
    site = copy.load()
    passes = [r for r in _rules(site, "star") if _from_pool(r)]
    flows = {r.flow for r in passes}
    # The pool is a source of `operators`: what those flows state crosses, entering on the tunnel.
    assert {"manage", "operators-office", "admin-bastion"} <= flows
    assert all(r.action == "allow" for r in passes)
    # A flow whose sources the pool is none of renders nothing for it, and nothing is derived
    # from behind the peer.
    assert "visitors-demo" not in flows and all(r.origin is None for r in passes)
    # The tunnel itself is the hub's: the appliance passes into it, and a source behind the hub
    # is never passed toward another address on it.
    assert not any(r.family == 4 and ipaddress.ip_network(d).subnet_of(STAR)
                   for r in _rules(site, "star") for d in r.destinations)
    # The route alone admits nothing: without it the pool is a source nowhere on the appliance.
    copy.replace("hosts/fw.yml", "allowed: [remote, edge-bridge]", "allowed: [edge-bridge]")
    unrouted = copy.load()
    assert not [r for r in flows_between_segments(unrouted, own="fw") if _from_pool(r)]


def test_the_scanners_reach_follows_a_route_through_a_peer(copy):
    """spoke1 lies on the pool, behind the hub's peer entry: the scanner `store` has a path to it
    and the appliance passes the pull; with the route taken out, it has none."""
    _spoke_appliance(copy)
    site = copy.load()
    path = pull_path(site, "store", "spoke1")
    assert not path.why and path.address.segment == "remote"
    assert not [f for f in unpulled_findings(site) if "committed host key half" not in f]
    pulled = [r for r in flows_between_segments(site, own="fw")
              if r.flow == "command-inventory-pull-spoke1-store"]
    assert pulled and all(r.action == "allow" and (
        "198.51.100.138/32" in r.destinations if r.family == 4 else "2001:db8:0:40::138/128"
        in r.destinations) for r in pulled)
    copy.replace("hosts/fw.yml", "allowed: [remote, edge-bridge]", "allowed: [edge-bridge]")
    unrouted = copy.load()
    assert pull_path(unrouted, "store", "spoke1").why
    assert any("spoke1" in line for line in unpulled_findings(unrouted))


def test_a_spoke_appliance_passes_nothing_that_stays_behind_its_hub(copy):
    """Flows from the pool and from the hub toward the tunnel segment, the hub's bridge, the
    pool and the internet are the hub's to carry: none renders on the appliance, and no source
    NAT row comes with it. The same sources still cross toward the appliance's side, and the
    appliance's own address on the tunnel is its own traffic."""
    _spoke_appliance(copy)
    copy.append("policy.yml",
                "  pool-bridge: {from: {segment: remote}, to: {segment: edge-bridge}, "
                "action: allow}\n"
                "  pool-star: {from: {segment: remote}, to: {segment: star}, action: allow}\n"
                "  pool-out: {from: {segment: remote}, to: internet, action: allow, "
                "category: egress}\n"
                "  hub-pool: {from: {host: anchor1, segment: star}, to: {segment: remote}, "
                "action: allow}\n"
                "  fw-asks: {from: {host: fw, segment: star}, to: {segment: edge-bridge}, "
                "action: allow}\n")
    site = copy.load()
    hub_side = [n for s in ("star", "remote", "edge-bridge")
                for n in (site.segments[s].prefix, site.segments[s].prefix6) if n is not None]
    own = {ipaddress.ip_network(a.address) for a in addresses(site, "fw") if a.address}

    def stays(value: str) -> bool:
        net = ipaddress.ip_network(value)
        return net not in own and any(net.version == p.version and net.subnet_of(p)
                                      for p in hub_side)

    rules = flows_between_segments(site, own="fw")
    entering = [r for r in rules if r.interface == "star" and not r.outbound]
    assert any(r.flow == "manage" and _from_pool(r) for r in entering)
    # No destinations at all is the internet.
    assert not [r for r in entering if not r.destinations or any(map(stays, r.destinations))]
    assert not [row for row in tunnel_sources(site, "fw") if stays(row[2]) and stays(row[3])]
    asked = [r for r in rules if r.flow == "fw-asks"]
    assert asked and all(r.outbound for r in asked)


def test_a_source_is_translated_only_where_the_far_side_cannot_route_it_back(copy):
    """box1 is a guest on the hub's bridge: it answers through the hub, so what the hub's entry
    for the appliance routes back reaches it as itself, as does the appliance's own address on
    the tunnel. What the entry does not route back leaves on the tunnel address."""
    _spoke_appliance(copy)
    copy.append("policy.yml",
                "  office-box: {from: {segment: office}, to: {segment: edge-bridge}, "
                "action: allow}\n"
                "  fw-asks: {from: {host: fw, segment: star}, to: {segment: edge-bridge}, "
                "action: allow}\n")
    routed = copy.load()
    tunnel = next(f"{a.address}/32" for a in addresses(routed, "fw") if a.segment == "star")
    office = str(routed.segments["office"].prefix)
    bridge = routed.segments["edge-bridge"].prefix

    def toward_bridge(site, flow):
        return [s for f, _, s, d in tunnel_sources(site, "fw")
                if f == flow and ipaddress.ip_network(d).subnet_of(bridge)]

    def admitted(site):
        return {s for r in host_rules(site, "box1") if r.flow == "office-box" and r.family == 4
                for s in r.sources}

    assert not toward_bridge(routed, "office-box") and not toward_bridge(routed, "fw-asks")
    assert admitted(routed) == {office}
    copy.replace("hosts/anchor1.yml", "- admin\n    - office\n", "- admin\n")
    unrouted = copy.load()
    assert toward_bridge(unrouted, "office-box") == [office]
    assert admitted(unrouted) == {office, tunnel}


def test_the_scanners_reach_follows_one_address_behind_a_peer(copy):
    """The appliance's entry for the hub routes spoke1's one address on the pool, not the pool:
    the scanner has a path to that address and the appliance passes the pull."""
    _spoke_appliance(copy, "edge-bridge, {host: spoke1, segment: remote}")
    site = copy.load()
    path = pull_path(site, "store", "spoke1")
    assert not path.why and path.address.segment == "remote"
    pulled = [r for r in flows_between_segments(site, own="fw")
              if r.flow == "command-inventory-pull-spoke1-store"]
    assert {d for r in pulled for d in r.destinations} == {"198.51.100.138/32"}
    assert all(r.action == "allow" for r in pulled)
