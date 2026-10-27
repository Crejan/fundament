"""Flows as rules: the renderer-agnostic rule sets a host firewall and the
segment appliance render, and the NAT a gateway host does.

A flow says who (a source group, segment or host) may or may not reach what
(a service, a segment, an interface of a host, or the internet). A rule is
one flow narrowed to one address family and one (proto, ports): sources and
destinations as prefixes. Rules are ordered by the flow's order class, then
blocking (deny, reject) before allow, then the order the flows are written
in, derived flows after declared ones.
"""

from __future__ import annotations

import ipaddress
from collections import defaultdict
from dataclasses import dataclass, replace

from .derived import rendered_flows
from .entities import ADMIN_SOURCES, ICMP_FAMILY, INTERNET, ORDERS, Flow, PortRange, Ref, Site
from .errors import ModelError
from .hostnet import default_of
from .query import endpoint_segments, providers
from .resolve import host_addresses, router, site_addresses
from .sources import Network, Source, ref_sources

_ANY4 = ipaddress.ip_network("0.0.0.0/0")
_ANY6 = ipaddress.ip_network("::/0")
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


@dataclass(frozen=True)
class Nat:
    """One NAT a host performs: a backend segment masqueraded out of its default
    route, or an endpoint forwarded from the host's address to its provider."""
    kind: str  # masquerade or dnat
    segment: str  # the masqueraded segment, or the segment of the forwarded address
    source: str | None  # masquerade: the segment's prefix
    out_interface: str | None  # masquerade: the interface the default route leaves by
    address: str | None  # dnat: the host's address that takes the traffic
    proto: str | None
    port: int | None
    to_address: str | None
    to_port: int | None
    service: str | None


@dataclass(frozen=True)
class _Dest:
    segment: str | None  # INTERNET for the internet; None for an interface
    network: Network
    ports: PortRange | None
    proto: str
    host: str | None
    icmp_types: tuple[str, ...] = ()
    anywhere: bool = False  # an interface without an address: match on the interface alone


def _host_dests(site: Site, host: str, segments: list[str] | None, ports: PortRange | None,
                proto: str, icmp_types: tuple[str, ...] = (),
                interface: str | None = None) -> list[_Dest]:
    out = []
    for rec in host_addresses(site_addresses(site), host):
        if (segments is None or rec.segment in segments) and (
                interface is None or rec.interface == interface):
            for addr in (rec.address, rec.address6):
                if addr:
                    out.append(_Dest(rec.segment, ipaddress.ip_network(addr), ports, proto,
                                     host, icmp_types))
    return out


def _destinations(site: Site, flow: Flow) -> list[_Dest]:
    target = flow.target
    if target.kind == "service":
        svc = site.services[target.name]
        addrs = site_addresses(site)
        out = []
        for host in providers(site, svc.name):
            if flow.hosts is not None and host not in flow.hosts:
                continue
            for ep in svc.endpoints:
                if flow.endpoints is not None and ep.name not in flow.endpoints:
                    continue
                segs = [s for s in endpoint_segments(addrs, ep, host)
                        if flow.segments is None or s in flow.segments]
                out += _host_dests(site, host, segs, ep.ports, ep.proto, ep.icmp_types)
        return out
    if target.kind == "internet":
        return [_Dest(INTERNET, net, None, "any", None) for net in (_ANY4, _ANY6)]
    if target.kind == "interface":
        host, _, name = target.name.partition("/")
        found = _host_dests(site, host, None, None, "any", interface=name)
        return found or [_Dest(None, net, None, "any", host, anywhere=True)
                         for net in (_ANY4, _ANY6)]
    seg = site.segments[target.name]
    return [_Dest(seg.name, net, None, "any", None)
            for net in (seg.prefix, seg.prefix6) if net is not None]


def _sorted(networks) -> tuple[str, ...]:
    return tuple(str(n) for n in sorted(set(networks)))


def _site_prefixes(site: Site, family: int) -> tuple[str, ...]:
    return _sorted(p for s in site.segments.values() for p in (s.prefix, s.prefix6)
                   if p is not None and p.version == family)


def _rules(site: Site, flow: Flow, sources: list[Source], dests: list[_Dest],
           interface: str | None) -> list[Rule]:
    by_key: dict[tuple, list[_Dest]] = defaultdict(list)
    for d in dests:
        # ICMP and ICMPv6 each exist in one family only.
        if ICMP_FAMILY.get(d.proto, d.network.version) == d.network.version:
            by_key[(d.network.version, d.proto, d.ports, d.icmp_types)].append(d)
    out = []
    for (family, proto, ports, icmp_types), group in by_key.items():
        srcs = [s.network for s in sources if s.network.version == family]
        if not srcs:
            continue  # a family without a source is no rule, never "from anywhere"
        internet = flow.target.kind == "internet"
        out.append(Rule(
            flow=flow.name, action=flow.action, order=flow.order, log=flow.log, family=family,
            proto=proto, ports=ports, sources=_sorted(srcs),
            destinations=() if any(d.anywhere for d in group) else _sorted(
                d.network for d in group),
            service=flow.target.name if flow.target.kind == "service" else None,
            interface=interface, icmp_types=icmp_types,
            exclude=_site_prefixes(site, family) if internet else (),
            category=flow.category, origin=flow.origin))
    return out


def _ordered(site: Site, rules: list[Rule]) -> list[Rule]:
    position = {f.name: f.position for f in rendered_flows(site)}
    return sorted(rules, key=lambda r: (
        ORDERS.index(r.order), r.action == "allow", position[r.flow], r.interface or "",
        r.family, r.proto, r.ports or PortRange(0, 0), r.icmp_types))


def flows_to(site: Site, host: str) -> list[Rule]:
    """The host's inbound rule set: every flow to a service the host provides
    (narrowed to its endpoints), to a segment it is on (every port, to its
    address there) or to one of its interfaces (every port, matched on the
    interface; `Rule.interface` names it). A guest's set is the same. The BMC
    is no part of the host."""
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    rules: list[Rule] = []
    for flow in rendered_flows(site):
        interface = None
        if flow.target.kind == "service":
            dests = [d for d in _destinations(site, flow) if d.host == host]
        elif flow.target.kind == "segment":
            dests = _host_dests(site, host, [flow.target.name], None, "any")
        elif flow.target.kind == "interface" and flow.target.name.split("/")[0] == host:
            dests = _destinations(site, flow)
            interface = flow.target.name.split("/", 1)[1]
        else:
            continue
        if not dests:
            continue
        found = _rules(site, flow, ref_sources(site, flow.source), dests, interface)
        if flow.origin == DHCP_ORIGIN:
            found = [r for r in found if r.family == 4] + _broadcast(site, host, flow, found)
        rules += found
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


def flows_between_segments(site: Site) -> list[Rule]:
    """The appliance's rule set: every flow narrowed to the traffic that
    crosses it, one rule per ingress segment (`interface`), family and port.
    Traffic inside one segment never reaches the appliance and is left out;
    so is a segment the appliance does not gateway. A flow to the internet
    leaves through it toward every address but the site's own; a flow to an
    addressed interface crosses it like one to the host's address there."""
    routed = set(routed_segments(site))
    rules: list[Rule] = []
    for flow in rendered_flows(site):
        found = _destinations(site, flow)
        if any(d.anywhere for d in found):
            continue  # a port without an address: only its host's firewall can match it
        dests = [d for d in found if d.segment in routed or d.segment == INTERNET]
        by_interface: dict[str | None, list[Source]] = defaultdict(list)
        for src in ref_sources(site, flow.source):
            by_interface[src.segment].append(src)
        for interface, sources in by_interface.items():
            if interface is not None and interface not in routed:
                continue
            crossing = [d for d in dests if d.segment != interface]
            rules += _rules(site, flow, sources, crossing, interface)
    return _ordered(site, rules)


def egress(site: Site, segment: str) -> str | None:
    """A routed segment's default toward the internet (allow or deny); None
    for a segment no appliance gateways."""
    if segment not in site.segments:
        raise ModelError([f"no segment {segment} in site {site.info.name}"])
    return site.segments[segment].egress


def nat(site: Site, host: str) -> list[Nat]:
    """The NAT the host performs: every backend segment it gateways with
    `masquerade`, out of its default route; every forward that names it."""
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    addrs = site_addresses(site)
    out: list[Nat] = []
    out_rec = default_of(site, site.hosts[host], addrs)
    for seg in site.segments.values():
        rec = router(site, addrs, seg.name)
        if seg.masquerade and rec is not None and rec.owner == host:
            out.append(Nat("masquerade", seg.name, str(seg.prefix),
                           out_rec.interface if out_rec else None,
                           None, None, None, None, None, None))
    for svc in site.services.values():
        for fwd in svc.forwards:
            if fwd.via != host:
                continue
            ep = next(e for e in svc.endpoints if e.name == fwd.endpoint)
            own = next(a for a in host_addresses(addrs, host) if a.segment == fwd.segment)
            (provider,) = providers(site, svc.name)
            segs = endpoint_segments(addrs, ep, provider)
            target = next(a for a in host_addresses(addrs, provider) if a.segment in segs)
            out.append(Nat("dnat", fwd.segment, None, None, own.address, ep.proto, fwd.port,
                           target.address, ep.ports.first, svc.name))
    return out


def admin_sources(site: Site) -> list[str]:
    """The prefixes of the reserved group `admin-sources`; none where the site has not
    declared it."""
    if ADMIN_SOURCES not in site.groups:
        return []
    nets = {s.network for s in ref_sources(site, Ref("group", ADMIN_SOURCES))}
    return [str(n) for n in sorted(nets, key=lambda n: (n.version, n))]
