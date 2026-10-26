"""Source expansion: a source group, segment or host as the networks it stands for."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from .entities import ANY, Ref, Site
from .errors import ModelError
from .resolve import host_addresses, site_addresses

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True)
class Source:
    segment: str | None  # where the traffic enters; None: anywhere
    network: Network


def _segment_sources(site: Site, name: str) -> list[Source]:
    seg = site.segments[name]
    return [Source(name, seg.network)] + ([Source(name, seg.network6)] if seg.network6 else [])


def _host_sources(site: Site, name: str) -> list[Source]:
    out = []
    for rec in host_addresses(site_addresses(site), name):
        out.append(Source(rec.segment, ipaddress.ip_network(rec.address)))
        if rec.address6:
            out.append(Source(rec.segment, ipaddress.ip_network(rec.address6)))
    return out


def group_sources(site: Site, name: str, _stack: tuple[str, ...] = ()) -> list[Source]:
    if name == ANY:
        return [Source(None, ipaddress.ip_network("0.0.0.0/0")),
                Source(None, ipaddress.ip_network("::/0"))]
    if name not in site.groups:
        raise ModelError([f"no source group {name} in site {site.info.name}"])
    if name in _stack:
        raise ModelError([f"source group {name}: groups form a cycle"])
    group = site.groups[name]
    out: list[Source] = []
    for seg in (*group.segments, *group.pools):
        out += _segment_sources(site, seg)
    for host in group.hosts:
        out += _host_sources(site, host)
    for member in group.groups:
        out += group_sources(site, member, (*_stack, name))
    return list(dict.fromkeys(out))


def ref_sources(site: Site, ref: Ref) -> list[Source]:
    """The networks a flow's `from` or a share's `clients` stands for."""
    if ref.kind == "group":
        return group_sources(site, ref.name)
    if ref.kind == "segment":
        return _segment_sources(site, ref.name)
    if ref.kind == "host":
        return _host_sources(site, ref.name)
    raise ModelError([f"a source is a group, a segment or a host, not a {ref.kind}"])
