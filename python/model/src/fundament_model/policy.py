"""Flows as rules: the renderer-agnostic rule sets a host firewall and the
segment appliance render, and the NAT a gateway host does.

A flow says who (a source group, segment, host or foreign row) may or may not
reach what (a service, a segment, an interface of a host, the internet, or a
foreign row), and where it renders (`at`: the router, the hosts). A rule is
one flow narrowed to one address family and one (proto, ports): sources and
destinations as prefixes. Rules are ordered by the flow's order class, then
blocking (deny, reject) before allow, then the order the flows are written
in, derived flows after declared ones.
"""

from __future__ import annotations

import ipaddress
from collections import defaultdict
from collections.abc import Collection
from dataclasses import dataclass, replace

from .derived import DERIVED_ORDER, rendered_flows
from .destinations import (
    ANY4,
    ANY6,
    Dest,
    class_interfaces,
    destinations,
    flow_sources,
    forward_prefixes,
    host_sources,
    interface_dests,
    names_a_host,
    segment_dests,
)
from .entities import (
    ADMIN_SOURCES,
    ANY,
    AT_HOST,
    AT_ROUTER,
    CLASS_INTERFACE,
    FENCED,
    ICMP_FAMILY,
    INTERNET,
    MULTICAST,
    ORDERS,
    TUNNEL_TYPES,
    Flow,
    Forward,
    PortRange,
    Ref,
    Service,
    Site,
    WireguardPeer,
)
from .errors import ModelError
from .hostnet import default_interface, default_of
from .memo import per_site
from .meshnet import seen_by
from .query import endpoint_segments, expand_classes, providers
from .relations import atoms, within
from .resolve import Address, host_addresses, router, site_addresses
from .sources import (
    Network,
    Source,
    leaf_sources,
    leaves,
    peer_entries,
    peer_networks,
    ref_sources,
)

# DHCPDISCOVER and DHCPREQUEST before a lease: RFC 2131 4.1, the client has no address yet.
UNSPECIFIED = "0.0.0.0/32"
BROADCAST = "255.255.255.255/32"
DHCP_ORIGIN = "dhcp"  # the derived flow whose protocol is DHCPv4 (kea-dhcp4), IPv4 only


@dataclass(frozen=True)
class Rule:
    flow: str
    action: str
    order: str
    log: bool
    family: int
    proto: str  # tcp, udp, icmp, icmpv6 or any
    ports: PortRange | None  # None: every port, or ICMP
    sources: tuple[str, ...]
    destinations: tuple[str, ...]  # empty: any address (an interface without one)
    service: str | None
    # Where traffic enters: between segments the ingress segment; on a host the
    # interface a flow to an interface names. None: anywhere.
    interface: str | None
    icmp_types: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()  # destinations taken out: the site's own prefixes
    category: str | None = None
    origin: str | None = None  # the derived flow's origin; None: declared
    # A DHCPv4 broadcast to the limited broadcast address, matched on the server's
    # interface on the segment (RFC 2131 4.1, 4.4.5): `init`, a client without a lease
    # (from the unspecified address); `rebind`, a client whose lease's server is silent
    # (from its leased address in the segment). None: no broadcast rule.
    broadcast: str | None = None
    # A host name the appliance resolves: `destinations` is empty and means no address of
    # its own, never any (destinations.Dest.fqdn).
    fqdn: str | None = None
    # The segment whose captive portal signed the source in: the appliance matches its
    # table, never the segment's whole prefix in `sources`.
    portal: str | None = None
    # Traffic the appliance originates itself: it enters none of its interfaces, so it is one
    # rule matched leaving the box (`interface` None), never one per ingress interface.
    outbound: bool = False


@dataclass(frozen=True)
class Nat:
    """One NAT a host performs: a backend segment masqueraded out of its default
    route, or an endpoint forwarded from the host's address to its provider."""
    kind: str  # masquerade or dnat
    segment: str  # the masqueraded segment, or the segment a forward is taken on
    source: str | None  # masquerade: the segment's prefix
    out_interface: str | None  # masquerade: the interface the default route leaves by
    address: str | None  # dnat: the host's address that takes the traffic
    proto: str | None
    port: int | None
    to_address: str | None
    to_port: int | None
    service: str | None
    sources: tuple[str, ...] = ()  # dnat: the IPv4 prefixes admitted; empty: from anywhere
    # dnat: the address the forward leaves the via host with where it translates
    # (`masquerade.forwarded_as`): every source arrives at the target as this one address.
    translated: str | None = None


def _sorted(networks) -> tuple[str, ...]:
    return tuple(str(n) for n in sorted(set(networks)))


def _site_prefixes(site: Site, family: int) -> tuple[str, ...]:
    return _sorted(p for s in site.segments.values() for p in (s.prefix, s.prefix6)
                   if p is not None and p.version == family)


def _rules(site: Site, flow: Flow, sources: list[Source], dests: list[Dest],
           interface: str | None) -> list[Rule]:
    by_key: dict[tuple, list[Dest]] = defaultdict(list)
    meshes = sorted({s.mesh for s in sources if s.mesh})
    for d in dests:
        # ICMP and ICMPv6 each exist in one family only.
        if ICMP_FAMILY.get(d.proto, d.network.version) == d.network.version:
            # A mesh source reads differently toward a segment its routing peers route.
            view = tuple((m, seen_by(site, m, d.segment or "", d.host)) for m in meshes)
            by_key[(d.network.version, d.proto, d.ports, d.icmp_types, view)].append(d)
    out = []
    for (family, proto, ports, icmp_types, view), group in by_key.items():
        seen = dict(view)
        srcs = [s.network for s in sources if s.network.version == family
                and seen.get(s.mesh) is None]
        srcs += [n for nets in seen.values() if nets for n in nets if n.version == family]
        # A segment without this family still has its interface to block a foreign prefix on:
        # no IPv6 of its own does not mean no routed IPv6 from its clients.
        if not srcs and interface and flow.action != "allow" and flow.target.kind == "foreign":
            srcs = [ANY4 if family == 4 else ANY6]
        if not srcs:
            continue  # a family without a source is no rule, never "from anywhere"
        internet = flow.target.kind == "internet"
        fqdn = next((d.fqdn for d in group if d.fqdn), None)
        out.append(Rule(
            flow=flow.name, action=flow.action, order=flow.order, log=flow.log, family=family,
            proto=proto, ports=ports, sources=_sorted(srcs),
            destinations=() if fqdn or any(d.anywhere for d in group) else _sorted(
                d.network for d in group),
            service=flow.target.name if flow.target.kind == "service" else None,
            interface=interface, icmp_types=icmp_types,
            exclude=_site_prefixes(site, family) if internet else (),
            category=flow.category, origin=flow.origin, fqdn=fqdn,
            portal=flow.source.name if flow.source.kind == "portal" else None))
    return out


def _nets(values: tuple[str, ...]) -> list[Network]:
    return [ipaddress.ip_network(v) for v in values]


def _outside(rule: Rule) -> bool:
    """The rule's destination lies outside the site: the internet, or a host name."""
    return bool(rule.exclude) or rule.fqdn is not None


def _destinations_meet(a: Rule, b: Rule, site: Site) -> bool:
    anywhere = [r for r in (a, b) if not r.destinations and not _outside(r)]
    if anywhere:
        return True
    if _outside(a) and _outside(b):
        return True
    if _outside(a) or _outside(b):
        inside, named = (b, a) if _outside(a) else (a, b)
        own = _nets(_site_prefixes(site, named.family))
        return any(not any(n.subnet_of(p) for p in own if p.version == n.version)
                   for n in _nets(inside.destinations))
    return any(x.overlaps(y) for x in _nets(a.destinations) for y in _nets(b.destinations))


def _overlaps(block: Rule, allow: Rule, site: Site) -> bool:
    """Whether some packet matches both rules."""
    if block.family != allow.family:
        return False
    if None not in (block.interface, allow.interface) and block.interface != allow.interface:
        return False
    if "any" not in (block.proto, allow.proto) and block.proto != allow.proto:
        return False
    if block.ports and allow.ports and (block.ports.last < allow.ports.first
                                        or allow.ports.last < block.ports.first):
        return False
    if not any(x.overlaps(y) for x in _nets(block.sources) for y in _nets(allow.sources)):
        return False
    return _destinations_meet(block, allow, site)


def _order_class(rule: Rule, passes: list[Rule], site: Site) -> int:
    """The rule's order class; a late block that overlaps a derived pass is lifted to the
    derived flows' class, where blocks render first: a block a pass shadows blocks nothing."""
    if rule.action != "allow" and rule.order == "late" and any(
            _overlaps(rule, p, site) for p in passes):
        return ORDERS.index(DERIVED_ORDER)
    return ORDERS.index(rule.order)


def _ordered(site: Site, rules: list[Rule]) -> list[Rule]:
    position = {f.name: f.position for f in rendered_flows(site)}
    passes = [r for r in rules if r.origin is not None and r.action == "allow"]
    return sorted(rules, key=lambda r: (
        _order_class(r, passes, site), r.action == "allow", position[r.flow],
        r.interface or "", r.family, r.proto, r.ports or PortRange(0, 0), r.icmp_types))


@per_site
def flows_to(site: Site, host: str, flows: tuple[Flow, ...] | None = None) -> list[Rule]:
    """The host's inbound rule set: every flow to a service the host provides
    (narrowed to its endpoints), to a segment it is on (every port, to its
    address there), to a class it carries (every address), or to one of its interfaces
    (every port, matched on the interface; `Rule.interface` names it), a class's
    interfaces of a role included. A guest's set is the same. The BMC
    is no part of the host. `flows`: a subset of rendered_flows to read instead."""
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    rules: list[Rule] = []
    for flow in rendered_flows(site) if flows is None else flows:
        interface = None
        if AT_HOST not in flow.at:
            continue
        if flow.target.kind == "service":
            dests = [d for d in destinations(site, flow) if d.host == host]
        elif flow.target.kind == "segment":
            dests = segment_dests(site, flow, host)
        elif flow.target.kind == "interface" and flow.target.name.split("/")[0] == host:
            dests = destinations(site, flow)
            interface = flow.target.name.split("/", 1)[1]
        elif flow.target.kind == "class":
            dests = [d for d in destinations(site, flow) if d.host == host]
        elif flow.target.kind == CLASS_INTERFACE:
            sources = flow_sources(site, flow)
            rules += [r for name in class_interfaces(site, flow.target, host)
                      for r in _rules(site, flow, sources,
                                      interface_dests(site, flow, host, name), name)]
            continue
        else:
            continue
        if not dests:
            continue
        found = _rules(site, flow, flow_sources(site, flow), dests, interface)
        if flow.origin == DHCP_ORIGIN:
            found = [r for r in found if r.family == 4] + _broadcast(site, host, flow, found)
        rules += found
    return _ordered(site, rules)


def outbound(site: Site, host: str) -> str | None:
    """`fenced` where the host's file says so, else where a class it carries does (declared
    before implied); None: its outbound is open."""
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    h = site.hosts[host]
    if h.outbound is not None:
        return h.outbound
    cat = site.catalogue
    return next((cat.classes[c].outbound for c in sorted(expand_classes(cat, h.classes))
                 if c in cat.classes and cat.classes[c].outbound), None)


def fenced_hosts(site: Site) -> list[str]:
    return [h for h in sorted(site.hosts) if outbound(site, h) == FENCED]


def own_sources(site: Site, flow: Flow, host: str, dests: list[Dest]) -> list[Source]:
    """The host's own addresses that a flow's `from` stands for, as a host reaching `dests`
    sends them; none where the flow does not start at the host."""
    mine = host_sources(site, host, dests)
    out: list[Source] = []
    for leaf in leaves(site, flow.source):
        if leaf.kind == "host" and leaf.name == host or leaf.kind == "group":  # any
            out += mine
        elif leaf.kind == "address" and leaf.name.partition("/")[0] == host:
            out += leaf_sources(site, leaf)
        elif leaf.kind == "segment":
            out += [s for s in mine if s.segment == leaf.name]
    return list(dict.fromkeys(out))


@per_site
def flows_from(site: Site, host: str, flows: tuple[Flow, ...] | None = None) -> list[Rule]:
    """The outbound set of a fenced host, the same flows `flows_to` reads from the other end:
    every flow that starts at the host (its own, its class's, its segment's, its group's, `any`)
    toward the destinations it states, with `Rule.sources` the host's own addresses. Left out:
    the segment's egress default (`egress-<segment>`, else its `allow` opens the whole
    internet again), a flow to a host name (no host-side form, `outbound_findings`), a flow
    that renders at the router only, and a destination that is the host itself. An internet
    allow carries the site's prefixes as `exclude`. An unfenced host has none: its outbound is
    open. `flows`: a subset of rendered_flows to read instead."""
    if outbound(site, host) != FENCED:
        return []
    rules: list[Rule] = []
    for flow in rendered_flows(site) if flows is None else flows:
        if AT_HOST not in flow.at or flow.origin == "egress" or names_a_host(flow.target):
            continue
        dests = [d for d in destinations(site, flow) if d.host != host and not d.anywhere]
        sources = own_sources(site, flow, host, dests) if dests else []
        if sources:
            rules += _rules(site, flow, sources, dests, None)
    return _ordered(site, rules)


def _broadcast(site: Site, host: str, flow: Flow, unicast: list[Rule]) -> list[Rule]:
    """The DHCP server's broadcast rules beside the unicast renewal: per interface the
    server has on the flow's segments, on the same ports, an `init` rule from the
    unspecified address and a `rebind` rule from the segment's prefix."""
    recs = [r for r in host_addresses(site_addresses(site), host)
            if r.segment in (flow.segments or ())]
    return [replace(rule, sources=sources, destinations=(BROADCAST,), interface=rec.interface,
                    broadcast=phase)
            for rule in unicast if rule.family == 4
            for rec in recs if f"{rec.address}/32" in rule.destinations
            for phase, sources in (("init", (UNSPECIFIED,)), ("rebind", rule.sources))]


def routed_segments(site: Site) -> list[str]:
    """The segments whose gateway is an appliance's attachment: the ones
    traffic between segments crosses the appliance to reach."""
    addresses = site_addresses(site)
    out = []
    for name in site.segments:
        rec = router(site, addresses, name)
        if rec is not None and rec.kind == "appliance":
            out.append(name)
    return out


def _peer_routes(site: Site) -> list[tuple[str, str, str, WireguardPeer]]:
    """(tunnel segment, appliance, interface, peer) of every peer entry on an appliance's
    WireGuard interface: the tunnel segment the appliance gateways on that interface, or, for
    a peer that gateways the tunnel segment the appliance holds an address on there, that one
    (the appliance is a spoke that dials the hub)."""
    routed = set(routed_segments(site))
    addrs = site_addresses(site)
    out = []
    for box in (h for h in site.hosts.values() if h.kind == "appliance"):
        for iface in box.interfaces or ():
            if iface.type != "wireguard":
                continue
            held = [a for a in addrs if a.owner == box.name and a.interface == iface.name]
            tunnel = next((a.segment for a in held if a.segment in routed
                           and router(site, addrs, a.segment) == a), None)
            for peer in iface.peers:
                where = tunnel or next(
                    (a.segment for a in held if (gate := router(site, addrs, a.segment))
                     is not None and gate.owner == peer.host), None)
                if where is not None:
                    out.append((where, box.name, iface.name, peer))
    return out


def dialled_tunnels(site: Site, own: str | None = None) -> frozenset[str]:
    """The tunnel segments an appliance holds an address on without gatewaying them: its
    WireGuard interface dials the hub that does. Only `own`'s, where given. The appliance
    crosses toward them and takes the sources behind the hub's peer entry on them
    (`peer_routed_segments`) as it does on a tunnel it gateways."""
    routed = set(routed_segments(site))
    return frozenset(t for t, box, _, _ in _peer_routes(site)
                     if t not in routed and (own is None or box == own))


def peer_routed_segments(site: Site) -> dict[str, str]:
    """Segment -> the tunnel segment it lies behind: a segment no appliance gateways that an
    appliance's WireGuard peer entry allows, reached through the tunnel the appliance gateways
    on that interface, or dials (`dialled_tunnels`). The tunnel segment itself is none. A route
    and a NAT hint, never a pass: flows decide what crosses."""
    routed = set(routed_segments(site))
    out: dict[str, str] = {}
    for tunnel, _, _, peer in _peer_routes(site):
        for seg in peer.allowed:
            if seg not in routed and seg != tunnel:
                out.setdefault(seg, tunnel)
    return out


def peer_routed_addresses(site: Site) -> dict[Network, str]:
    """Address -> the tunnel segment it lies behind: a `{host, segment}` entry of an
    appliance's WireGuard peer on a segment that neither an appliance gateways nor a peer
    routes whole (`peer_routed_segments`). Crossed toward like such a segment, and only that
    address; no routed segment, so nothing behind it is a source."""
    routed = set(routed_segments(site)) | set(peer_routed_segments(site))
    out: dict[Network, str] = {}
    for tunnel, box, interface, peer in _peer_routes(site):
        for name, net in peer_entries(site, box, interface, peer):
            if name.partition("/")[2] not in routed:
                out.setdefault(net, tunnel)
    return out


def flows_between_segments(site: Site, flows: tuple[Flow, ...] | None = None,
                           own: str | None = None) -> list[Rule]:
    """The appliance's rule set: every flow narrowed to the traffic that
    crosses it, one rule per ingress segment (`interface`), family and port.
    Traffic inside one segment never reaches the appliance and is left out,
    but for `own`: the appliance whose rule set this is also takes what a client
    addresses to it on the client's own segment. An allow toward a segment the
    appliance does not gateway is left out, since the way there is another
    host's; a block renders, since a client's default route still crosses here.
    A segment behind a WireGuard peer (`peer_routed_segments`) is crossed toward like one
    the appliance gateways, and so is one address behind one (`peer_routed_addresses`). A
    source there renders only from a declared flow, entering on
    the tunnel segment's interface; a derived flow from it renders nothing: the route admits
    nothing back.
    A source on a `masquerade` segment a host gateways crosses as the address it leaves that
    host with (`_masqueraded`), on the segment that address lies on.
    With `own`, a flow to the appliance's own service on a segment it does not gateway (an
    uplink's listener) renders on its interface there, or on a client's segment the
    appliance gateways, where the client enters; a flow to a multicast group renders on
    the source's own segment.
    A source that is an appliance's own address on a segment it gateways, or on a tunnel it
    dials, is the box's own traffic: with `own` that appliance, one `outbound` rule per family
    and port, no ingress interface; in any other rule set none, since it crosses no
    interface there.
    A source on or behind a tunnel the appliance dials crosses it only toward the appliance's
    side (`_past_hub`): the hub routes between everything on its own side itself.
    A flow to the internet leaves through it toward every address but the site's
    own; to a foreign row toward its prefixes; a flow to an addressed interface
    crosses it like one to the host's address there. `flows`: a subset of
    rendered_flows to read instead."""
    routed = set(routed_segments(site))
    behind = peer_routed_segments(site)
    one = peer_routed_addresses(site)
    dialled = dialled_tunnels(site, own)
    addrs = site_addresses(site)
    mine = {s for s in routed if own is not None and router(site, addrs, s).owner == own}
    selves = _originated(site, addrs)
    tunnels = set(behind.values()) | _tunnel_segments(site)
    rules: list[Rule] = []
    for flow in rendered_flows(site) if flows is None else flows:
        if AT_ROUTER not in flow.at:
            continue
        found = destinations(site, flow)
        if any(d.anywhere for d in found):
            continue  # a port without an address: only its host's firewall can match it
        # The appliance's own listeners where it gateways nothing (an uplink): matched on its
        # interface there, or on a client's own segment where the client enters.
        listening = [d for d in found if own is not None and d.host == own
                     and d.segment not in mine]
        dests = [d for d in found if d not in listening and (
            d.segment in routed or d.segment in behind or d.segment in dialled
            or d.network in one
            or d.segment == INTERNET
            or (d.segment == MULTICAST and own is not None)
            or (flow.action != "allow" and d.segment not in (None, MULTICAST)))]
        by_interface: dict[str | None, list[Source]] = defaultdict(list)
        outgoing: list[Source] = []
        for src in flow_sources(site, flow):
            box = selves.get((src.segment, src.network))
            if box is None:
                by_interface[src.segment].append(src)
            elif box == own:
                outgoing.append(src)
        if outgoing:
            rules += [replace(r, outbound=True) for r in _rules(
                site, flow, outgoing, [d for d in found if d.host != own], None)]
        for interface, sources in by_interface.items():
            if interface in behind and flow.origin is not None:
                continue  # nothing is derived from behind a peer toward the site
            at: dict[str | None, list[Dest]] = defaultdict(list)
            for d in listening:
                at[interface if interface in mine else d.segment].append(d)
            for where, here in at.items():
                rules += _rules(site, flow, sources, here, where)
            entry = behind.get(interface, interface) if interface is not None else None
            if entry is not None and entry not in routed and entry not in dialled:
                continue
            crossing = _crossing(flow, dests, interface, own)
            if entry in dialled:
                crossing = _past_hub(flow, crossing, entry, own, behind, one)
            if interface in behind and site.segments[interface].masquerade:
                # What the gateway translates never arrives as itself (`_masqueraded`).
                as_sent: dict[tuple[Dest, ...], list[Source]] = defaultdict(list)
                for src in sources:
                    as_sent[tuple(d for d in crossing if gateway_nat(
                        site, own or "", src.network, d.network) == src.network)].append(src)
                for kept, srcs in as_sent.items():
                    rules += _rules(site, flow, srcs, list(kept), entry)
            else:
                rules += _rules(site, flow, sources, crossing, entry)
        rules += _masqueraded(site, flow, by_interface, dests, own, routed, behind, tunnels,
                              dialled, one)
    return _ordered(site, rules)


def flows_from_pools(site: Site, host: str, pools: Collection[str],
                     reach: Collection[str]) -> list[Rule]:
    """The forward rule set of a Linux host that terminates IKEv2 for the vpn segments
    `pools`: every flow from a pool, narrowed to the destinations the host reaches (`reach`,
    the segments it holds an address on or routes into, and the internet), one rule per family
    and port. A destination on a pool, and the host itself, never cross the forward chain: the
    first stays inside the pool, the second is the host's own firewall's. A flow toward a host
    name yields none: only the appliance resolves a name."""
    rules: list[Rule] = []
    for flow in rendered_flows(site):
        if AT_ROUTER not in flow.at:
            continue
        found = destinations(site, flow)
        if any(d.anywhere for d in found):
            continue  # a port without an address: only its host's firewall can match it
        sources = [s for s in flow_sources(site, flow) if s.segment in pools]
        # A host name is the appliance's alone: neither a selector nor a forward row can state it,
        # and a host's firewall renders no flow toward one either.
        dests = [d for d in found if d.host != host and d.segment not in pools and not d.fqdn
                 and (d.segment in reach or d.segment == INTERNET)]
        if sources and dests:
            rules += _rules(site, flow, sources, dests, None)
    return _ordered(site, rules)


def _crossing(flow: Flow, dests: list[Dest], interface: str | None,
              own: str | None) -> list[Dest]:
    return [d for d in dests if d.segment != interface or (
        own is not None and d.host == own and (
            flow.origin != DHCP_ORIGIN or d.network.version == 4))]


def _masqueraded(site: Site, flow: Flow, by_interface: dict[str | None, list[Source]],
                 dests: list[Dest], own: str | None, routed: set[str],
                 behind: dict[str, str], tunnels: set[str], dialled: frozenset[str],
                 one: dict[Network, str]) -> list[Rule]:
    """A source on a segment no appliance gateways that a gateway host masquerades: it arrives
    as the gateway's address (`gateway_nat`, what the destination host admits too), entering
    on the segment that address lies on, one the appliance gateways or dials; on a dialled
    tunnel only toward the appliance's side (`_past_hub`). Not where that address is already a
    source of the flow there; a derived flow not where it lies on a tunnel segment or its source
    behind a peer, since a tunnel peer's masquerade is a segment behind the peer and the route
    admits nothing back."""
    entered = routed | dialled
    found: dict[str, dict[Dest, set[Source]]] = defaultdict(lambda: defaultdict(set))
    for interface, sources in by_interface.items():
        if interface is None or interface in entered or not site.segments[interface].masquerade \
                or (interface in behind and flow.origin is not None):
            continue
        for src in sources:
            for d in dests:
                at = gateway_nat(site, own or "", src.network, d.network)
                if at == src.network:
                    continue
                seg = next((s for s in entered if site.segments[s].prefix is not None
                            and at.subnet_of(site.segments[s].prefix)), None)
                if seg is None or (flow.origin is not None and seg in tunnels | dialled) or any(
                        at.subnet_of(s.network) for s in by_interface.get(seg, ())
                        if s.network.version == 4):
                    continue
                crossing = _crossing(flow, [d], seg, own)
                if seg in dialled:
                    crossing = _past_hub(flow, crossing, seg, own, behind, one)
                if crossing:
                    found[seg][d].add(Source(seg, at))
    rules = []
    for seg, by_dest in found.items():
        grouped: dict[frozenset[Source], list[Dest]] = defaultdict(list)
        for d, srcs in by_dest.items():
            grouped[frozenset(srcs)].append(d)
        for srcs, here in grouped.items():
            rules += _rules(site, flow, sorted(srcs, key=lambda s: s.network), here, seg)
    return rules


def _past_hub(flow: Flow, dests: list[Dest], tunnel: str, own: str | None,
              behind: dict[str, str], one: dict[Network, str]) -> list[Dest]:
    """What of `dests` a source that enters on the dialled `tunnel` reaches only through the
    appliance. Not the tunnel segment, nor what the entry for the hub routes behind it, a
    segment or one address, which the hub reaches itself; nor the internet, which no entry
    of the hub's can send into the tunnel. The appliance's own address there crosses it."""
    return [d for d in dests if (own is not None and d.host == own) or not (
        flow.target.kind == "internet"
        or tunnel in (d.segment, behind.get(d.segment), one.get(d.network)))]


@per_site
def _tunnel_segments(site: Site) -> frozenset[str]:
    """The segments an appliance gateways on a tunnel interface."""
    addrs = site_addresses(site)
    out = set()
    for name in site.segments:
        rec = router(site, addrs, name)
        if rec is None or rec.kind != "appliance":
            continue
        kinds = {i.name: i.type for i in site.hosts[rec.owner].interfaces or ()}
        if kinds.get(rec.interface or "") in TUNNEL_TYPES:
            out.add(name)
    return frozenset(out)


def _originated(site: Site, addrs) -> dict[tuple[str, Network], str]:
    """(segment, address) -> the appliance whose own address it is on a segment it gateways
    or on a tunnel it dials."""
    out = {}
    for rec in addrs:
        gate = router(site, addrs, rec.segment)
        if (rec.kind != "appliance" or rec.label != rec.owner  # its BMC is another box
                or not ((gate is not None and gate.owner == rec.owner)
                        or rec.segment in dialled_tunnels(site, rec.owner))):
            continue
        for value in (rec.address, rec.address6):
            if value:
                out[(rec.segment, ipaddress.ip_network(value))] = rec.owner
    return out


def egress(site: Site, segment: str) -> str | None:
    """A routed segment's default toward the internet (allow or deny); None
    for a segment no appliance gateways."""
    if segment not in site.segments:
        raise ModelError([f"no segment {segment} in site {site.info.name}"])
    return site.segments[segment].egress


def _masquerades(site: Site, host: str) -> list[Nat]:
    """Every backend segment the host gateways with `masquerade`, out of its default route."""
    addrs = site_addresses(site)
    out_interface = default_interface(site, site.hosts[host], addrs)
    out = []
    for seg in site.segments.values():
        rec = router(site, addrs, seg.name)
        if seg.masquerade and rec is not None and rec.owner == host:
            out.append(Nat("masquerade", seg.name, str(seg.prefix),
                           out_interface, None, None, None, None, None, None))
    return out


def nat(site: Site, host: str) -> list[Nat]:
    """The NAT the host performs: every backend segment it gateways with
    `masquerade`, out of its default route; every forward that names it, the
    appliance's own port remap included, once per segment it is taken on, from its sources
    as they arrive at the host (`masquerade.forward_sources`), with the address the forward
    arrives at its target as where the host translates it."""
    from .masquerade import forward_sources, forwarded_as  # masquerade reads the rule layer

    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    out = _masquerades(site, host)
    for svc in site.services.values():
        for fwd in svc.forwards:
            if fwd.via != host:
                continue
            ep, own, _, target = _forward_ends(site, svc, fwd)
            sources = tuple(str(n) for n in forward_sources(site, fwd))
            translated = forwarded_as(site, host, target.address)
            # net-rest: on each further segment the appliance takes the same address, on that
            # segment's interface, so its clients reach the listener as the first segment's do.
            out += [Nat("dnat", seg, None, None, own.address, ep.proto, fwd.port,
                        target.address, ep.ports.first, svc.name, sources,
                        str(translated.network_address) if translated else None)
                    for seg in (fwd.segment, *fwd.entries)]
    return out


# The role whose bridge NAT (`ipv4.nat`) translates what leaves the bridge's prefix by any
# interface.
INCUS_ROLE = "fundament.virt.incus_host"


def _tunnel_out(site: Site, host: str, own: list[Address], dest: Network) -> Address | None:
    """The host's address on the WireGuard interface a peer's `allowed` routes `dest` into."""
    names = {i.name for i in site.hosts[host].interfaces or () if i.type == "wireguard"
             for peer in i.peers
             if any(n.version == dest.version and dest.subnet_of(n)
                    for n in peer_networks(site, host, i.name, peer))}
    return next((a for a in own if a.address and a.interface in names), None)


@per_site
def gateway_nat(site: Site, host: str, source: Network, dest: Network) -> Network:
    """The address a source on a `masquerade` segment leaves its gateway host with toward
    a destination: the gateway's address on the interface the packet leaves by (attached to
    the destination's segment, else the WireGuard interface whose peer routes it, else its
    default route) where the masquerade's out interface is that one; an Incus host's bridge
    NAT matches no out interface. The source itself where it is not translated: the
    destination on the same segment or the gateway itself."""
    from .profile_table import role_list  # the profile table reads the bindings, they read us

    addrs = site_addresses(site)
    seg = next((s for s in site.segments.values() if s.masquerade
                and source.version == 4 and source.subnet_of(s.prefix)), None)
    if seg is None or dest.version != 4 or dest.subnet_of(seg.prefix):
        return source
    rec = router(site, addrs, seg.name)
    if rec is None or rec.owner == host:
        return source
    gate = rec.owner
    own = host_addresses(addrs, gate)
    leaving = next((a for a in own if a.address
                    and dest.subnet_of(site.segments[a.segment].prefix)), None) \
        or _tunnel_out(site, gate, own, dest) or default_of(site, site.hosts[gate], addrs)
    # The masquerades alone: a forward's sources are read through this function.
    outs = [n.out_interface for n in _masquerades(site, gate) if n.segment == seg.name]
    if leaving is None or not leaving.address or not outs or not (
            any(o in (None, leaving.interface) for o in outs)
            or INCUS_ROLE in {r.role for r in role_list(site, gate)}):
        return source
    return ipaddress.ip_network(f"{leaving.address}/32")


def _forward_ends(site: Site, svc: Service, fwd: Forward):
    """A forward's endpoint, the via host's address it is taken on, the provider and the
    provider's address it goes to."""
    addrs = site_addresses(site)
    ep = next(e for e in svc.endpoints if e.name == fwd.endpoint)
    own = next(a for a in host_addresses(addrs, fwd.via) if a.segment == fwd.segment)
    (provider,) = providers(site, svc.name)
    segs = endpoint_segments(addrs, ep, provider)
    # The appliance remapping a port of its own: to its own address on the segment.
    target = own if provider == fwd.via else next(
        a for a in host_addresses(addrs, provider) if a.segment in segs)
    return ep, own, provider, target


def _sources_text(fwd: Forward) -> str:
    return ", ".join(f"{r.kind} {r.name}" for r in fwd.sources)


def unadmitted_forwards(site: Site) -> list[str]:
    """The check findings of a forward limited to a source (not `any`) whose IPv4 prefixes
    no rendered allow flow at the provider's own firewall holds (`relations.within`: to the
    service or to the provider's segment) on the forwarded endpoint. Where the via host
    translates the forward (`masquerade.forwarded_as`), every source arrives as that one
    address: one test of it against the provider's rules as they arrive (`host_rules`)."""
    from .masquerade import forwarded_as, host_rules  # masquerade reads the rule layer

    admitting = [a for f in rendered_flows(site) if f.action == "allow" and AT_HOST in f.at
                 for a in atoms(site, f)]
    out = []
    for svc in sorted(site.services.values(), key=lambda s: s.name):
        for fwd in svc.forwards:
            if Ref("group", ANY) in fwd.sources:
                continue
            ep, _, provider, target = _forward_ends(site, svc, fwd)
            to = ("net", ipaddress.ip_network(f"{target.address}/32"))
            port = PortRange(ep.ports.first, ep.ports.first)
            translated = forwarded_as(site, fwd.via, target.address)
            if translated is not None:
                if not any(_admits(r, translated, to[1], ep.proto, ep.ports.first)
                           for r in host_rules(site, provider)):
                    out.append(f"service {svc.name}: forward {fwd.endpoint} via {fwd.via} port "
                               f"{fwd.port}: every source arrives as {translated}, which no "
                               f"flow admits to service {svc.name} {fwd.endpoint} on "
                               f"{provider}; the forward publishes a port its source is not "
                               "admitted to")
                continue
            missing = [str(p) for p in sorted(set(forward_prefixes(site, fwd.sources)))
                       if not within((p, to, ep.proto, port, ()), admitting)]
            if missing:
                out.append(f"service {svc.name}: forward {fwd.endpoint} via {fwd.via} port "
                           f"{fwd.port}: no flow from {_sources_text(fwd)} "
                           f"reaches service {svc.name} {fwd.endpoint} ({', '.join(missing)} "
                           "not admitted on "
                           f"{provider}); the forward publishes a port its source is not "
                           "admitted to")
    return out


def _admits(rule: Rule, source: Network, dest: Network, proto: str, port: int) -> bool:
    """The allow rule passes the source to the destination address on the protocol and port."""
    return (rule.action == "allow" and rule.proto in (proto, "any")
            and (rule.ports is None or rule.ports.first <= port <= rule.ports.last)
            and any(dest.subnet_of(ipaddress.ip_network(d)) for d in rule.destinations)
            and any(source.version == ipaddress.ip_network(s).version
                    and source.subnet_of(ipaddress.ip_network(s)) for s in rule.sources))


def _idle(nets: list[Network], reached: list[Network]) -> bool:
    return not any(d.overlaps(n) for d in reached for n in nets if d.version == n.version)


def idle_peer_routes(site: Site) -> list[str]:
    """The check findings of a segment or one address (`{host, segment}`) an appliance's
    WireGuard peer routes toward that no allow rule of that appliance crosses into: a route
    with nothing to carry. An address entry on a segment the appliance reaches otherwise
    (gatewayed or routed whole) routes nothing of its own and is not judged here."""
    behind = peer_routed_segments(site)
    one = peer_routed_addresses(site)
    out = []
    for box in sorted(h.name for h in site.hosts.values() if h.kind == "appliance"):
        reached = [ipaddress.ip_network(d) for r in flows_between_segments(site, own=box)
                   if r.action == "allow" for d in r.destinations]
        for iface in site.hosts[box].interfaces or ():
            for peer in iface.peers if iface.type == "wireguard" else ():
                for seg in peer.allowed:
                    nets = [p for p in (site.segments[seg].prefix, site.segments[seg].prefix6)
                            if p is not None]
                    if seg in behind and _idle(nets, reached):
                        out.append(f"host {box}: interface {iface.name} peer {peer.host} "
                                   f"allowed: {seg}, which no flow reaches through {box}; a "
                                   "route with nothing to carry")
                for name in peer.addresses:
                    nets = [n for entry, n in peer_entries(site, box, iface.name, peer)
                            if entry == name]
                    host, _, seg = name.partition("/")
                    if nets and all(n in one for n in nets) and _idle(nets, reached):
                        out.append(f"host {box}: interface {iface.name} peer {peer.host} "
                                   f"allowed: {{host: {host}, segment: {seg}}}, which no flow "
                                   f"reaches through {box}; a route with nothing to carry")
    return out


def group_prefixes(site: Site, group: str) -> list[str]:
    """The prefixes of a reserved group; none where the site has not declared it."""
    if group not in site.groups:
        return []
    nets = {s.network for s in ref_sources(site, Ref("group", group))}
    return [str(n) for n in sorted(nets, key=lambda n: (n.version, n))]


def admin_sources(site: Site) -> list[str]:
    """The prefixes of the reserved group `admin-sources`."""
    return group_prefixes(site, ADMIN_SOURCES)
