"""Source expansion: a source group, segment, host, one host address, a class or a mesh as
the prefixes it stands for."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from .entities import ANY, Ref, Site, WireguardPeer
from .errors import ModelError
from .resolve import host_addresses, site_addresses

Network = ipaddress.IPv4Network | ipaddress.IPv6Network


@dataclass(frozen=True)
class Source:
    segment: str | None  # where the traffic enters; None: anywhere
    network: Network
    mesh: str | None = None  # the mesh provider whose prefix this is (`meshnet.sources_toward`)


def leaves(site: Site, ref: Ref, _stack: tuple[str, ...] = ()) -> list[Ref]:
    """The segments, hosts, foreign rows, meshes and portals a source stands for, groups flattened;
    `any` stays a group reference; a class is its hosts (`query.hosts_with_class`: implied
    classes followed, parked hosts left out). Declaration order, no repeats."""
    if ref.kind in ("segment", "host", "address", "foreign", "mesh", "portal"):
        return [ref]
    if ref.kind == "class":
        from .query import hosts_with_class  # query expands sources

        return [Ref("host", h) for h in hosts_with_class(site, ref.name)]
    if ref.kind != "group":
        raise ModelError([f"a source is a group, a segment, a host, a host's address on a "
                          f"segment, a class, a foreign row, a mesh or a portal, not a {ref.kind}"])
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


def mesh_prefixes(site: Site, provider: str) -> list[Network]:
    """The address ranges a mesh provider states (`prefix`, `prefix6`): what its peers are
    numbered from."""
    spec = site.info.providers.get(provider) or {}
    return [ipaddress.ip_network(str(spec[k]), strict=False) for k in ("prefix", "prefix6")
            if spec.get(k)]


def leaf_sources(site: Site, leaf: Ref) -> list[Source]:
    if leaf.kind == "group":  # any
        return [Source(None, ipaddress.ip_network("0.0.0.0/0")),
                Source(None, ipaddress.ip_network("::/0"))]
    if leaf.kind == "foreign":
        return [Source(None, net) for net in site.foreign[leaf.name].prefixes]
    if leaf.kind == "mesh":
        return [Source(None, net, leaf.name) for net in mesh_prefixes(site, leaf.name)]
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


def _tunnel_families(site: Site, host: str, interface: str) -> set[int]:
    """The address families the tunnel segment of a host's WireGuard interface carries; both
    where the interface holds no attachment."""
    segments = {a.segment for a in host_addresses(site_addresses(site), host)
                if a.interface == interface}
    found = {n.version for s in segments
             for n in (site.segments[s].prefix, site.segments[s].prefix6) if n is not None}
    return found or {4, 6}


def peer_entries(site: Site, host: str, interface: str,
                 peer: WireguardPeer) -> list[tuple[str, Network]]:
    """(entry, address) of the `{host, segment}` entries of a peer on the host's WireGuard
    interface, in the order written: the host's address there as a /32 and a /128, each only
    where the interface's tunnel segment carries that family, since an address of another
    family cannot be routed through it."""
    families = _tunnel_families(site, host, interface)
    return [(name, s.network) for name in peer.addresses
            for s in leaf_sources(site, Ref("address", name)) if s.network.version in families]


def peer_addresses(site: Site, host: str, interface: str, peer: WireguardPeer) -> list[Network]:
    """The addresses of a peer's `{host, segment}` entries (`peer_entries`)."""
    return [n for _, n in peer_entries(site, host, interface, peer)]


def peer_networks(site: Site, host: str, interface: str, peer: WireguardPeer) -> list[Network]:
    """Every prefix a WireGuard peer's `allowed` routes to it: each segment's prefixes, then
    its one-address entries (`peer_addresses`)."""
    return [n for s in peer.allowed for n in (site.segments[s].prefix, site.segments[s].prefix6)
            if n] + peer_addresses(site, host, interface, peer)


def ref_sources(site: Site, ref: Ref) -> list[Source]:
    """The prefixes a flow's `from` or a share's `clients` stands for."""
    return list(dict.fromkeys(s for leaf in leaves(site, ref) for s in leaf_sources(site, leaf)))
