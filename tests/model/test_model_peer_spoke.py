"""The appliance is a spoke: it dials a Linux hub that gateways the tunnel segment and the
persons' pool, and what lies behind the hub's peer entry is reached through the tunnel."""

from __future__ import annotations

import ipaddress

from fundament_model import flows_between_segments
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
    assert not unpulled_findings(site)
    pulled = [r for r in flows_between_segments(site, own="fw")
              if r.flow == "command-inventory-pull-spoke1-store"]
    assert pulled and all(r.action == "allow" and (
        "198.51.100.138/32" in r.destinations if r.family == 4 else "2001:db8:0:40::138/128"
        in r.destinations) for r in pulled)
    copy.replace("hosts/fw.yml", "allowed: [remote, edge-bridge]", "allowed: [edge-bridge]")
    unrouted = copy.load()
    assert pull_path(unrouted, "store", "spoke1").why
    assert any("spoke1" in line for line in unpulled_findings(unrouted))
