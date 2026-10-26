"""Flows as rules: the renderer-agnostic rule sets a host firewall and the
segment appliance render.

A flow says who (a source group, segment or host) may or may not reach what
(a service or a segment). A rule is one flow narrowed to one address family
and one (proto, ports): sources and destinations as prefixes. Rules are
ordered by the flow's order class, then blocking (deny, reject) before allow,
then the order the flows are written in.
"""

from __future__ import annotations

import ipaddress
from collections import defaultdict
from dataclasses import dataclass

from .entities import ICMP_FAMILY, ORDERS, Flow, PortRange, Site
from .errors import ModelError
from .query import endpoint_segments, providers
from .resolve import host_addresses, router, site_addresses
from .sources import Network, Source, ref_sources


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
    destinations: tuple[str, ...]
    service: str | None
    interface: str | None  # between segments: the segment traffic enters on; None: anywhere


@dataclass(frozen=True)
class _Dest:
    segment: str
    network: Network
    ports: PortRange | None
    proto: str
    host: str | None


def _host_dests(site: Site, host: str, segments: list[str] | None, ports: PortRange | None,
                proto: str) -> list[_Dest]:
    out = []
    for rec in host_addresses(site_addresses(site), host):
        if segments is None or rec.segment in segments:
            for addr in (rec.address, rec.address6):
                if addr:
                    out.append(_Dest(rec.segment, ipaddress.ip_network(addr), ports, proto, host))
    return out


def _destinations(site: Site, flow: Flow) -> list[_Dest]:
    if flow.target.kind == "service":
        svc = site.services[flow.target.name]
        addrs = site_addresses(site)
        return [d for host in providers(site, svc.name) for ep in svc.endpoints
                for d in _host_dests(site, host, endpoint_segments(addrs, ep, host),
                                     ep.ports, ep.proto)]
    seg = site.segments[flow.target.name]
    return [_Dest(seg.name, net, None, "any", None)
            for net in (seg.prefix, seg.prefix6) if net is not None]


def _sorted(networks) -> tuple[str, ...]:
    return tuple(str(n) for n in sorted(set(networks)))


def _rules(flow: Flow, sources: list[Source], dests: list[_Dest],
           interface: str | None) -> list[Rule]:
    by_key: dict[tuple[int, str, PortRange | None], list[_Dest]] = defaultdict(list)
    for d in dests:
        # ICMP and ICMPv6 each exist in one family only.
        if ICMP_FAMILY.get(d.proto, d.network.version) == d.network.version:
            by_key[(d.network.version, d.proto, d.ports)].append(d)
    out = []
    for (family, proto, ports), group in by_key.items():
        srcs = [s.network for s in sources if s.network.version == family]
        if not srcs:
            continue  # a family without a source is no rule, never "from anywhere"
        out.append(Rule(
            flow=flow.name, action=flow.action, order=flow.order, log=flow.log, family=family,
            proto=proto, ports=ports, sources=_sorted(srcs),
            destinations=_sorted(d.network for d in group),
            service=flow.target.name if flow.target.kind == "service" else None,
            interface=interface))
    return out


def _ordered(site: Site, rules: list[Rule]) -> list[Rule]:
    position = {f.name: f.position for f in site.flows}
    return sorted(rules, key=lambda r: (
        ORDERS.index(r.order), r.action == "allow", position[r.flow], r.interface or "",
        r.family, r.proto, r.ports or PortRange(0, 0)))


def flows_to(site: Site, host: str) -> list[Rule]:
    """The host's inbound rule set: every flow to a service the host provides
    (narrowed to its endpoints) or to a segment it is on (every port, to its
    address there). The BMC is no part of the host."""
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    rules: list[Rule] = []
    for flow in site.flows:
        if flow.target.kind == "service":
            dests = [d for d in _destinations(site, flow) if d.host == host]
        else:
            dests = _host_dests(site, host, [flow.target.name], None, "any")
        if dests:
            rules += _rules(flow, ref_sources(site, flow.source), dests, None)
    return _ordered(site, rules)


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
    so is a segment the appliance does not gateway."""
    routed = set(routed_segments(site))
    rules: list[Rule] = []
    for flow in site.flows:
        dests = [d for d in _destinations(site, flow) if d.segment in routed]
        by_interface: dict[str | None, list[Source]] = defaultdict(list)
        for src in ref_sources(site, flow.source):
            by_interface[src.segment].append(src)
        for interface, sources in by_interface.items():
            if interface is not None and interface not in routed:
                continue
            crossing = [d for d in dests if d.segment != interface]
            rules += _rules(flow, sources, crossing, interface)
    return _ordered(site, rules)
