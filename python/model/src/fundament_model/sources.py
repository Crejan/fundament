"""Source expansion: a source group, segment, host or one host address as the prefixes it
stands for."""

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


def leaves(site: Site, ref: Ref, _stack: tuple[str, ...] = ()) -> list[Ref]:
    """The segments, hosts, foreign rows and portals a source stands for, groups flattened;
    `any` stays a group reference. Declaration order, no repeats."""
    if ref.kind in ("segment", "host", "address", "foreign", "portal"):
        return [ref]
    if ref.kind != "group":
        raise ModelError([f"a source is a group, a segment, a host, a host's address on a "
                          f"segment, a foreign row or a portal, not a {ref.kind}"])
    if ref.name == ANY:
        return [ref]
    if ref.name not in site.groups:
        raise ModelError([f"no source group {ref.name} in site {site.info.name}"])
    if ref.name in _stack:
        raise ModelError([f"source group {ref.name}: groups form a cycle"])
    group = site.groups[ref.name]
    out = [Ref("segment", s) for s in group.segments] + [Ref("host", h) for h in group.hosts]
    for member in group.groups:
        out += leaves(site, Ref("group", member), (*_stack, ref.name))
    return list(dict.fromkeys(out))


def leaf_sources(site: Site, leaf: Ref) -> list[Source]:
    if leaf.kind == "group":  # any
        return [Source(None, ipaddress.ip_network("0.0.0.0/0")),
                Source(None, ipaddress.ip_network("::/0"))]
    if leaf.kind == "foreign":
        return [Source(None, net) for net in site.foreign[leaf.name].prefixes]
    # A portal's signed-in clients are some of the segment's: its prefixes, narrowed by the
    # renderer (Rule.portal) to the portal's table.
    if leaf.kind in ("segment", "portal"):
        seg = site.segments[leaf.name]
        return [Source(seg.name, net) for net in (seg.prefix, seg.prefix6) if net is not None]
    host, _, seg = leaf.name.partition("/")  # `address`: the one on that segment
    out = []
    for rec in host_addresses(site_addresses(site), host):
        if seg and rec.segment != seg:
            continue
        for addr in (rec.address, rec.address6):
            if addr:
                out.append(Source(rec.segment, ipaddress.ip_network(addr)))
    return out


def ref_sources(site: Site, ref: Ref) -> list[Source]:
    """The prefixes a flow's `from` or a share's `clients` stands for."""
    return list(dict.fromkeys(s for leaf in leaves(site, ref) for s in leaf_sources(site, leaf)))
