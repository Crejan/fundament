"""The mesh's management side from the model: the objects a mesh provider's management would
hold for the site, each by the name that marks it the product's (`fundament:`).

A routed segment (one a `mesh-peer` service of the provider routes) gives a group of its routing
peers and a network with one router on that group; each IPv4 /32 an allow flow from the mesh
reaches on the host firewalls (`flows_to`) is a resource of its segment's network, in the
flow's group; each such flow gives a policy, one rule per protocol, to its group; a `dns`
service a flow admits the mesh to gives a nameserver group for the routed segments' zones and
the service's suffixes. The mesh as a source is the foreign rows of `policy.yml` that hold the
account's range or a peer's address, until the provider states its prefix. The source group
the policies and nameserver groups admit is no model fact yet: it stays unset and uncompared.
"""

from __future__ import annotations

import ipaddress
from typing import Any
from urllib.parse import urlsplit

from .derived import rendered_flows
from .entities import Site, is_resolver
from .errors import ModelError
from .policy import Rule, flows_to
from .query import providers
from .resolve import host_addresses, site_addresses
from .sources import leaves

MARK = "fundament:"
DRIVERS = ("netbird",)
# The vendor's cloud by driver: its domain and its API base. The dashboard's host there serves
# no API (`https://app.netbird.io/api/...` answers 404 with an HTML page), so a `management` in
# that domain is the cloud, whatever host it names.
CLOUD = {"netbird": ("netbird.io", "https://api.netbird.io")}
# Masquerade on (the routed segment sees the routing peer's address, no static route there);
# the vendor's lowest priority as the metric while one router serves a segment.
MASQUERADE = True
METRIC = 9999
# The API takes at most three servers in a nameserver group.
NAMESERVERS = 3
DNS_PORT = 53
PROTOCOLS = {"tcp": "tcp", "udp": "udp", "icmp": "icmp", "any": "all"}


def mesh_provider(site: Site, name: str | None = None) -> str:
    """The mesh provider a play acts on: `name`, or the site's one."""
    meshes = [n for n, p in site.info.providers.items() if p.get("type") == "mesh"]
    if name:
        if name not in meshes:
            raise ModelError([f"{name}: no provider of type mesh in site.yml "
                              f"({', '.join(meshes) or 'none'})"])
        return name
    if len(meshes) != 1:
        raise ModelError([f"site {site.info.name} has {len(meshes)} mesh providers "
                          f"({', '.join(meshes) or 'none'}); name one with -e mesh_provider="])
    return meshes[0]


def _origin(url: Any) -> str:
    parts = urlsplit(str(url or ""))
    return f"{parts.scheme}://{parts.netloc}" if parts.scheme and parts.netloc else ""


def mesh_token_ref(provider: str) -> str:
    """The slot of a mesh provider's management token, which the controller's mesh plays read."""
    return f"site/provider/{provider}/token"


def mesh_api(spec: dict[str, Any]) -> str:
    """A mesh provider's API base: its `api`; else the vendor's cloud API where `management`
    is absent or lies in the vendor's domain; else the `management` URL's origin, a
    self-hosted management that serves its API on the origin the clients enrol at."""
    if spec.get("api"):
        return str(spec["api"]).rstrip("/")
    domain, cloud = CLOUD.get(str(spec.get("driver") or ""), ("", ""))
    origin = _origin(spec.get("management"))
    host = urlsplit(origin).hostname or ""
    if not origin or (domain and (host == domain or host.endswith(f".{domain}"))):
        return cloud
    return origin


def mesh_inputs(site: Site, name: str | None = None) -> dict[str, str]:
    """The provider, its driver, the API base (`mesh_api`) and the ref of the management
    token."""
    provider = mesh_provider(site, name)
    spec = site.info.providers[provider]
    return {"provider": provider, "driver": str(spec.get("driver") or ""),
            "api": mesh_api(spec), "token_ref": mesh_token_ref(provider)}


def _networks(values: list[Any]) -> list[Any]:
    out = []
    for value in values or ():
        try:
            out.append(ipaddress.ip_network(str(value), strict=False))
        except ValueError:
            continue
    return out


def mesh_rows(site: Site, seen: list[Any]) -> list[str]:
    """The foreign rows that stand for the mesh: a prefix overlapping one of `seen`, the
    account's ranges and its peers' addresses as the management reports them."""
    nets = _networks(seen)
    return [row.name for row in site.foreign.values()
            if any(p.version == n.version and p.overlaps(n) for p in row.prefixes for n in nets)]


def _peers(site: Site, provider: str) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for svc in site.services.values():
        if svc.type != "mesh-peer" or svc.params.get("provider") != provider:
            continue
        for host in providers(site, svc.name):
            entry = out.setdefault(host, {"routes": [], "exit_node": False})
            entry["routes"] += [s for s in svc.params.get("routes") or ()
                                if s not in entry["routes"]]
            entry["exit_node"] = entry["exit_node"] or bool(svc.params.get("exit_node"))
    return dict(sorted(out.items()))


def _ports(rules: list[Rule]) -> list[list[int]] | None:
    """The port ranges of one protocol's rules, merged; None: every port."""
    if any(r.ports is None for r in rules):
        return None
    return [list(p) for p in sorted({(r.ports.first, r.ports.last) for r in rules
                                     if r.ports is not None})]


def _admits_dns(rule: Rule) -> bool:
    return rule.proto in ("udp", "any") and (
        rule.ports is None or rule.ports.first <= DNS_PORT <= rule.ports.last)


def mesh_wanted(site: Site, name: str | None, seen: list[Any]) -> dict[str, Any]:
    """What the provider's management would hold: groups, networks with their router and
    resources, policies and nameserver groups, the peers the model names, and notes on what
    the derivation leaves out."""
    provider = mesh_provider(site, name)
    rows = mesh_rows(site, seen)
    peers = _peers(site, provider)
    notes: list[str] = []
    routed: dict[str, list[str]] = {}
    for host, entry in peers.items():
        for seg in entry["routes"]:
            routed.setdefault(seg, []).append(host)
        if entry["exit_node"]:
            notes.append(f"{host} is the mesh's exit node: an exit node needs a route, which "
                         "the model derives none of")
    prefixes = {seg: site.segments[seg].prefix for seg in routed}
    mesh_refs = {("foreign", r) for r in rows}
    flows = [f for f in rendered_flows(site)
             if any((leaf.kind, leaf.name) in mesh_refs for leaf in leaves(site, f.source))]
    if not rows:
        notes.append("no foreign row of policy.yml holds the account's range or a peer's "
                     "address: no flow from the mesh, no policy derives")
    for flow in flows:
        if flow.action != "allow":
            notes.append(f"flow {flow.name} from the mesh is {flow.action}: it renders on the "
                         "hosts only, the mesh's policies allow")
    allowed = {f.name for f in flows if f.action == "allow"}
    rules: dict[str, list[tuple[str, Rule]]] = {f: [] for f in sorted(allowed)}
    for host in sorted(site.hosts):
        for rule in flows_to(site, host):
            if rule.flow in allowed and rule.family == 4:
                rules[rule.flow].append((host, rule))
    addresses = site_addresses(site)
    resources: dict[str, dict[str, dict[str, Any]]] = {seg: {} for seg in routed}
    groups = [{"name": f"{MARK}route-{seg}", "origin": f"the routing peers of segment {seg}",
               "peers": sorted(hosts), "resources": []} for seg, hosts in sorted(routed.items())]
    policies = []
    for flow, found in rules.items():
        group = f"{MARK}{flow}"
        members, reached = set(), set()
        for host, rule in found:
            if host in peers:
                members.add(host)
            for dest in rule.destinations:
                if not dest.endswith("/32"):
                    continue
                ip = ipaddress.ip_network(dest).network_address
                seg = next((s for s, p in prefixes.items() if ip in p), None)
                if seg is None:
                    if host not in peers:
                        notes.append(f"flow {flow} reaches {dest} ({host}) outside every "
                                     "routed segment: no network routes it")
                    continue
                reached.add(dest)
                entry = resources[seg].setdefault(dest, {"host": host, "groups": []})
                if group not in entry["groups"]:
                    entry["groups"].append(group)
        by_proto: dict[str, list[Rule]] = {}
        for _, rule in found:
            if rule.proto not in PROTOCOLS:
                continue
            by_proto.setdefault(PROTOCOLS[rule.proto], []).append(rule)
            if rule.icmp_types:
                notes.append(f"flow {flow}: ICMP types {', '.join(rule.icmp_types)} cannot be "
                             "stated in a policy; its rule admits all of ICMP")
        if not members and not reached:
            notes.append(f"flow {flow} from the mesh reaches nothing the mesh routes: no policy")
            continue
        groups.append({"name": group, "origin": f"flow {flow}", "peers": sorted(members),
                       "resources": sorted(reached, key=ipaddress.ip_network)})
        policies.append({
            "name": group, "flow": flow, "sources": [],
            "rules": [{"protocol": proto,
                       "ports": None if proto in ("all", "icmp") else _ports(found_rules),
                       "destinations": [group], "action": "accept", "bidirectional": False,
                       "enabled": True}
                      for proto, found_rules in sorted(by_proto.items())]})
    networks = []
    for seg, hosts in sorted(routed.items()):
        held = resources[seg]
        names = _resource_names(held)
        networks.append({
            "name": f"{MARK}{seg}", "segment": seg, "prefix": str(prefixes[seg]),
            "routing_peers": sorted(hosts),
            "routers": [{"peer_groups": [f"{MARK}route-{seg}"], "masquerade": MASQUERADE,
                         "metric": METRIC, "enabled": True}],
            "resources": [{"name": names[dest], "address": dest,
                           "groups": sorted(held[dest]["groups"]), "enabled": True}
                          for dest in sorted(held, key=ipaddress.ip_network)]})
    nameservers = _nameservers(site, rules, routed, addresses, notes)
    if policies or nameservers:
        notes.append("the source group the policies and nameserver groups admit is no model "
                     "fact yet (the provider's members): sources are not compared")
    return {"provider": provider,
            "rows": [{"name": r, "prefixes": [str(p) for p in site.foreign[r].prefixes]}
                     for r in rows],
            "peers": peers, "groups": groups, "networks": networks, "policies": policies,
            "nameservers": nameservers, "notes": list(dict.fromkeys(notes))}


def _resource_names(held: dict[str, dict[str, Any]]) -> dict[str, str]:
    """`fundament:<host>`, with the address where the host has several in the segment."""
    count: dict[str, int] = {}
    for entry in held.values():
        count[entry["host"]] = count.get(entry["host"], 0) + 1
    return {dest: f"{MARK}{e['host']}" + (f"-{dest.split('/')[0]}" if count[e["host"]] > 1
                                          else "")
            for dest, e in held.items()}


def _nameservers(site: Site, rules: dict[str, list[tuple[str, Rule]]],
                 routed: dict[str, list[str]], addresses, notes: list[str]
                 ) -> list[dict[str, Any]]:
    """A nameserver group per resolver service with a provider address on a routed segment that
    an allow flow from the mesh admits the mesh to."""
    out = []
    zones = [f"{site.segments[s].zone}.{site.info.base_domain}" for s in sorted(routed)
             if site.segments[s].zone]
    for svc in site.services.values():
        if not is_resolver(site, svc):
            continue
        servers = [a.address for h in providers(site, svc.name)
                   for a in host_addresses(addresses, h) if a.segment in routed]
        if not servers:
            continue
        targets = {f"{ip}/32" for ip in servers}
        if not any(rule.service == svc.name or (
                _admits_dns(rule) and targets & set(rule.destinations))
                for found in rules.values() for _, rule in found):
            continue
        domains = list(dict.fromkeys(
            [*zones, *(str(x) for x in svc.params.get("suffixes") or ())]))
        if not domains:
            notes.append(f"dns service {svc.name}: no routed segment has a zone and the "
                         "service no suffix: no nameserver group")
            continue
        if len(servers) > NAMESERVERS:
            notes.append(f"dns service {svc.name}: {len(servers)} provider addresses on "
                         f"routed segments, the nameserver group takes the first {NAMESERVERS}")
        out.append({"name": f"{MARK}{svc.name}", "service": svc.name,
                    "nameservers": [{"ip": ip, "ns_type": "udp", "port": DNS_PORT}
                                    for ip in servers[:NAMESERVERS]],
                    "domains": domains, "groups": [], "primary": False,
                    "search_domains_enabled": True, "enabled": True})
    return out
