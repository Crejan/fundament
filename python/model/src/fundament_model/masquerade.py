"""The source NAT the model derives and what it does to the far side. A gateway host's
`masquerade` hides its backend segment behind its own address; the appliance's NAT into a
WireGuard tunnel: a spoke routes back only the tunnel segment and what its peer entry for
the appliance allows, so a pass from any other prefix leaves on the appliance's tunnel
address. The destination's own firewall sees the gateway's translated address, never the
source; behind the tunnel NAT, inferred from peer lists the product does not own, it
admits the source and the tunnel address."""

from __future__ import annotations

import ipaddress
from dataclasses import replace
from typing import Any

from .entities import TUNNEL_TYPES, Site
from .hostnet import default_of
from .memo import per_site
from .policy import Rule, flows_between_segments, flows_to, nat
from .resolve import host_addresses, router, site_addresses


def tunnel_toward(site: Site, host: str, segment: str) -> str | None:
    """The key of the appliance's tunnel a segment is reached through: its gateway row on a
    tunnel interface, or a wireguard peer the segment is routed to."""
    table = {i.name: i for i in site.hosts[host].interfaces or ()}
    rec = router(site, site_addresses(site), segment)
    if rec is not None and rec.owner == host and table[rec.interface or ""].type in TUNNEL_TYPES:
        return table[rec.interface or ""].key
    return next((i.key for i in table.values() if i.type == "wireguard" and i.key
                 and any(segment in p.allowed for p in i.peers)), None)


def _routed_back(site: Site, host: str, segment: str, destination: str) -> list[Any] | None:
    """The prefixes every spoke a destination behind a WireGuard tunnel reaches routes back
    into it: the tunnel segment it sits on, and what its peer entry for the appliance allows.
    None where the destination is behind no WireGuard tunnel of the appliance."""
    table = {i.name: i for i in site.hosts[host].interfaces or ()}
    tunnel = tunnel_toward(site, host, segment)
    wg = next((i for i in table.values() if i.key == tunnel and i.type == "wireguard"), None)
    if wg is None:
        return None
    net = ipaddress.ip_network(destination)
    spokes = {a.owner for a in site_addresses(site) if a.segment == segment and a.owner != host
              and ipaddress.ip_address(a.address) in net}
    spokes |= {p.host for p in wg.peers if segment in p.allowed}
    if not spokes:
        return None
    covered = None
    for spoke in spokes:
        mine = {a.segment for a in host_addresses(site_addresses(site), spoke)} & {segment}
        mine |= {s for i in site.hosts[spoke].interfaces or () if i.type == "wireguard"
                 for p in i.peers if p.host == host for s in p.allowed}
        covered = mine if covered is None else covered & mine
    return [site.segments[s].prefix for s in covered or ()]


def _segment_of(site: Site, network: str) -> str | None:
    net = ipaddress.ip_network(network)
    return next((s.name for s in site.segments.values()
                 if net.version == 4 and net.subnet_of(s.prefix)), None)


@per_site
def tunnel_sources(site: Site, host: str) -> list[tuple[str, str, str, str]]:
    """(flow, tunnel key, source, destination) of every IPv4 pass into a WireGuard tunnel
    whose spokes do not route the source back: the far side knows only the tunnel's
    prefix and its peer's allowed ranges, so the source leaves on the tunnel address.
    A source that covers what the spokes route back (the internet as 0.0.0.0/0) is none: a
    NAT row matched on it would translate the spokes' own traffic too, and the internet does
    not reach a tunnel address through the appliance."""
    out = []
    for rule in flows_between_segments(site, own=host):
        if rule.family != 4 or rule.action != "allow" or rule.portal or not rule.sources:
            continue
        for dest in rule.destinations:
            segment = _segment_of(site, dest)
            back = None if segment is None else _routed_back(site, host, segment, dest)
            if back is None:
                continue
            key = tunnel_toward(site, host, segment) or ""
            out += [(rule.flow, key, src, dest) for src in rule.sources
                    if not any(ipaddress.ip_network(src).overlaps(p) for p in back)]
    return list(dict.fromkeys(out))


def _tunnel_address(site: Site, host: str, key: str) -> str | None:
    """The appliance's IPv4 address on its interface with that key: a masquerade's source."""
    names = {i.name for i in site.hosts[host].interfaces or () if i.key == key}
    return next((f"{a.address}/32" for a in host_addresses(site_addresses(site), host)
                 if a.interface in names and a.address), None)


@per_site
def _tunnel_nat(site: Site) -> list[tuple[Any, Any, Any]]:
    """(source, destination, tunnel address) of every appliance's NAT into a tunnel. The
    appliance matches it on prefixes, whichever flow the packet passed by."""
    out = []
    for box in (h.name for h in site.hosts.values() if h.kind == "appliance"):
        for _, key, source, dest in tunnel_sources(site, box):
            address = _tunnel_address(site, box, key)
            if address is not None:
                out.append(tuple(ipaddress.ip_network(n) for n in (source, dest, address)))
    return list(dict.fromkeys(out))


def _gateway_nat(site: Site, host: str, source: Any, dest: Any) -> Any:
    """The address a source on a `masquerade` segment leaves its gateway host with toward
    a destination: the gateway's address on the interface the packet leaves by (attached to
    the destination's segment, else its default route) where the masquerade's out interface
    is that one. The source itself where it is not translated: the destination on the same
    segment or the gateway itself."""
    addrs = site_addresses(site)
    seg = next((s for s in site.segments.values() if s.masquerade
                and source.version == 4 and source.subnet_of(s.prefix)), None)
    rec = None if seg is None or dest.subnet_of(seg.prefix) else router(site, addrs, seg.name)
    if rec is None or rec.owner == host:
        return source
    gate = rec.owner
    own = host_addresses(addrs, gate)
    leaving = next((a for a in own if a.address
                    and dest.subnet_of(site.segments[a.segment].prefix)), None) \
        or default_of(site, site.hosts[gate], addrs)
    outs = [n.out_interface for n in nat(site, gate)
            if n.kind == "masquerade" and n.segment == seg.name]
    if leaving is None or not leaving.address or not any(
            o in (None, leaving.interface) for o in outs):
        return source
    return ipaddress.ip_network(f"{leaving.address}/32")


def _arrives(site: Site, host: str, source: Any, dest: Any) -> set[Any]:
    """What a source arrives as at a destination address of the host: through its gateway
    host's masquerade, then through an appliance's NAT into a tunnel. The tunnel NAT is
    inferred from peer lists the product renders on neither end, so the address before it
    stays beside the appliance's tunnel address: both arrive only through the tunnel."""
    at = _gateway_nat(site, host, source, dest)
    hits = {address for src, dst, address in _tunnel_nat(site)
            if at.version == 4 and at.subnet_of(src) and dest.subnet_of(dst)}
    return hits | {at}


def _outside(site: Site, source: Any) -> bool:
    """The source lies in none of the site's own IPv4 prefixes: the internet or a remote one."""
    return not any(source.subnet_of(s.prefix) for s in site.segments.values()
                   if s.prefix is not None and source.version == 4)


def _self_published(site: Site, service: str | None) -> bool:
    svc = site.services.get(service) if service is not None else None
    return svc is not None and any(p.via == "self" for p in svc.publish)


@per_site
def host_rules(site: Site, host: str) -> list[Rule]:
    """The host's inbound rule set as its own firewall sees it: `flows_to`, each IPv4 source
    replaced by what it arrives as at each of the rule's destinations, a source the model
    derives a source NAT for on the way as the translated address (`_arrives`; through the
    appliance's tunnel NAT as both), on exactly the flow's ports. A source that reaches one
    destination translated and another not keeps both. A service the host publishes itself
    (`via: self`) is reached on the host's own public address, which no NAT of the model
    sits in front of: a source outside the site's prefixes keeps its declared prefix beside
    what it arrives as through the appliance."""
    out = []
    for rule in flows_to(site, host):
        if rule.family != 4 or rule.action != "allow" or not rule.destinations:
            out.append(rule)
            continue
        mine = [ipaddress.ip_network(d) for d in rule.destinations]
        declared = [ipaddress.ip_network(s) for s in rule.sources]
        sources = {n for s in declared for d in mine for n in _arrives(site, host, s, d)}
        if _self_published(site, rule.service):
            sources |= {s for s in declared if _outside(site, s)}
        out.append(replace(rule, sources=tuple(str(n) for n in sorted(sources))))
    return out
