"""A flow's target as the prefixes, protocols and ports its rules match: what the rule
layer renders and what the subset rule of derived flows compares."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from .entities import INTERNET, Flow, PortRange, Site
from .query import endpoint_segments, providers
from .resolve import host_addresses, site_addresses
from .sources import Network

ANY4 = ipaddress.ip_network("0.0.0.0/0")
ANY6 = ipaddress.ip_network("::/0")


@dataclass(frozen=True)
class Dest:
    segment: str | None  # INTERNET for the internet; None for an interface
    network: Network
    ports: PortRange | None
    proto: str
    host: str | None
    icmp_types: tuple[str, ...] = ()
    anywhere: bool = False  # an interface without an address: match on the interface alone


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


def destinations(site: Site, flow: Flow) -> list[Dest]:
    """Every destination of the flow, its narrowing (hosts, endpoints, segments) applied:
    a service's provider addresses per endpoint, a segment's prefixes, an interface's
    addresses (or the interface alone), the internet per family."""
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
        return out
    if target.kind == "internet":
        return [Dest(INTERNET, net, None, "any", None) for net in (ANY4, ANY6)]
    if target.kind == "interface":
        host, _, name = target.name.partition("/")
        found = host_dests(site, host, None, None, "any", interface=name)
        return found or [Dest(None, net, None, "any", host, anywhere=True)
                         for net in (ANY4, ANY6)]
    seg = site.segments[target.name]
    return [Dest(seg.name, net, None, "any", None)
            for net in (seg.prefix, seg.prefix6) if net is not None]
