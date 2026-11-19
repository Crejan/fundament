"""The appliance's source NAT into a WireGuard tunnel and what it does to the far side: a
spoke routes back only the tunnel segment and what its peer entry for the appliance allows,
so a pass from any other prefix leaves on the appliance's tunnel address, and the
destination's own firewall sees that address, never the source."""

from __future__ import annotations

import ipaddress
from dataclasses import replace
from typing import Any

from .entities import TUNNEL_TYPES, Site
from .memo import per_site
from .policy import Rule, flows_between_segments, flows_to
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
    prefix and its peer's allowed ranges, so the source leaves on the tunnel address."""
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
                    if not any(ipaddress.ip_network(src).subnet_of(p) for p in back)]
    return list(dict.fromkeys(out))


def _tunnel_address(site: Site, host: str, key: str) -> str | None:
    """The appliance's IPv4 address on its interface with that key: a masquerade's source."""
    names = {i.name for i in site.hosts[host].interfaces or () if i.key == key}
    return next((f"{a.address}/32" for a in host_addresses(site_addresses(site), host)
                 if a.interface in names and a.address), None)


@per_site
def host_rules(site: Site, host: str) -> list[Rule]:
    """The host's inbound rule set as its own firewall sees it: `flows_to`, where an
    appliance masquerades a flow's source into a tunnel toward the host, that rule from the
    appliance's tunnel address instead, on exactly the flow's ports."""
    hidden: dict[tuple[str, str], list[tuple[Any, str]]] = {}
    for box in (h.name for h in site.hosts.values() if h.kind == "appliance"):
        for flow, key, source, dest in tunnel_sources(site, box):
            address = _tunnel_address(site, box, key)
            if address is not None:
                hidden.setdefault((flow, source), []).append(
                    (ipaddress.ip_network(dest), address))
    out = []
    for rule in flows_to(site, host):
        if rule.family != 4 or rule.action != "allow":
            out.append(rule)
            continue
        mine = [ipaddress.ip_network(d) for d in rule.destinations]
        sources: set[Any] = set()
        for source in rule.sources:
            masked = {ipaddress.ip_network(via) for dest, via in hidden.get((rule.flow, source), ())
                      if any(d.subnet_of(dest) for d in mine)}
            sources |= masked or {ipaddress.ip_network(source)}
        out.append(replace(rule, sources=tuple(str(n) for n in sorted(sources))))
    return out
