"""A flow's target as the prefixes, protocols and ports its rules match: what the rule
layer renders and what the subset rule of derived flows compares."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from .entities import FQDN, INTERNET, MULTICAST, Flow, FlowPort, PortRange, Site
from .memo import per_site
from .query import endpoint_segments, providers
from .resolve import host_addresses, site_addresses
from .sources import Network

ANY4 = ipaddress.ip_network("0.0.0.0/0")
ANY6 = ipaddress.ip_network("::/0")


@dataclass(frozen=True)
class Dest:
    segment: str | None  # INTERNET for anything outside the site; None for an interface
    network: Network
    ports: PortRange | None
    proto: str
    host: str | None
    icmp_types: tuple[str, ...] = ()
    anywhere: bool = False  # an interface without an address: match on the interface alone
    fqdn: str | None = None  # a host name the appliance resolves; `network` is its family


@per_site
def host_dests(site: Site, host: str, segments: list[str] | None, ports: PortRange | None,
               proto: str, icmp_types: tuple[str, ...] = (),
               interface: str | None = None) -> list[Dest]:
    out = []
    for rec in host_addresses(site_addresses(site), host):
        if (segments is None or rec.segment in segments) and (
                interface is None or rec.interface == interface):
            for addr in (rec.address, rec.address6):
                if addr:
                    out.append(Dest(rec.segment, ipaddress.ip_network(addr), ports, proto,
                                    host, icmp_types))
    return out


def flow_ports(flow: Flow) -> tuple[FlowPort, ...]:
    """What a flow to a segment, a foreign row, a group or a name admits; no narrowing is
    every port."""
    return flow.ports or (FlowPort("any", None),)


def segment_dests(site: Site, flow: Flow, host: str) -> list[Dest]:
    """The host's addresses on the flow's target segment, narrowed to the flow's ports."""
    if flow.hosts is not None and host not in flow.hosts:
        return []
    return [d for p in flow_ports(flow)
            for d in host_dests(site, host, [flow.target.name], p.ports, p.proto, p.icmp_types)]


@dataclass(frozen=True)
class ForwardPath:
    published: Dest  # the via host's address on the forward's segment, on the forward's port
    via: str
    target: Network | None  # the provider's address the DNAT sends it to
    port: int | None  # the endpoint's port there


def forward_paths(site: Site, flow: Flow) -> list[ForwardPath]:
    """net-rest: a flow to a service, declared or derived, reaches it where a forward
    publishes it too: the via host's address on the forward's segment, on the forward's port.
    Not the via host's own firewall (no `host`), since the DNAT takes the traffic past it; not
    an appliance's forward, whose `pass` lets it through."""
    svc = site.services[flow.target.name]
    serving = providers(site, svc.name)
    addrs = site_addresses(site)
    out = []
    for fwd in svc.forwards:
        if site.hosts[fwd.via].kind == "appliance" or (
                flow.endpoints is not None and fwd.endpoint not in flow.endpoints) or (
                flow.segments is not None and fwd.segment not in flow.segments) or (
                flow.hosts is not None and not set(serving) & set(flow.hosts)):
            continue
        ep = next(e for e in svc.endpoints if e.name == fwd.endpoint)
        target = next((ipaddress.ip_network(a.address) for p in serving[:1]
                       for a in host_addresses(addrs, p)
                       if a.segment in endpoint_segments(addrs, ep, p) and a.address), None)
        out += [ForwardPath(Dest(fwd.segment, ipaddress.ip_network(rec.address),
                                 PortRange(fwd.port, fwd.port), ep.proto, None),
                            fwd.via, target, ep.ports.first if ep.ports else None)
                for rec in host_addresses(addrs, fwd.via)
                if rec.segment == fwd.segment and rec.address]
    return out


def _forwarded(site: Site, flow: Flow) -> list[Dest]:
    return [p.published for p in forward_paths(site, flow)]


@per_site
def destinations(site: Site, flow: Flow) -> list[Dest]:
    """Every destination of the flow, its narrowing (hosts, endpoints, segments, ports)
    applied: a service's provider addresses per endpoint and its non-appliance forwards' published
    addresses, a segment's prefixes (a narrowed
    flow's hosts' addresses there), an interface's addresses (or the interface alone), the
    internet per family, a foreign row's prefixes, a multicast group, a host name per family
    (outside the site, its addresses the appliance's to resolve)."""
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
                out += host_dests(site, host, segs, ep.ports, ep.proto, ep.icmp_types)
        return out + _forwarded(site, flow)
    if target.kind == "internet":
        return [Dest(INTERNET, net, None, "any", None) for net in (ANY4, ANY6)]
    if target.kind == "interface":
        host, _, name = target.name.partition("/")
        found = host_dests(site, host, None, None, "any", interface=name)
        return found or [Dest(None, net, None, "any", host, anywhere=True)
                         for net in (ANY4, ANY6)]
    if target.kind == FQDN:
        return [Dest(INTERNET, net, p.ports, p.proto, None, p.icmp_types, fqdn=target.name)
                for net in (ANY4, ANY6) for p in flow_ports(flow)]
    if target.kind == MULTICAST:
        return [Dest(MULTICAST, ipaddress.ip_network(target.name), p.ports, p.proto, None,
                     p.icmp_types) for p in flow_ports(flow)]
    if target.kind == "foreign":
        return [Dest(INTERNET, net, p.ports, p.proto, None, p.icmp_types)
                for net in site.foreign[target.name].prefixes for p in flow_ports(flow)]
    if flow.hosts is not None:
        return [d for host in flow.hosts for d in segment_dests(site, flow, host)]
    seg = site.segments[target.name]
    return [Dest(seg.name, net, p.ports, p.proto, None, p.icmp_types)
            for net in (seg.prefix, seg.prefix6) if net is not None for p in flow_ports(flow)]
