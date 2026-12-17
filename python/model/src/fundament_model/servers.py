"""What a client is handed: search list, resolvers, time servers, DHCP options.

A server is one the model's flows admit: a provider on the client's own segment,
else the provider's address, nearest first, that the first matching rule of the
provider's firewall and, where the traffic crosses it, of the appliance allows. A
pool whose clients reach no server of a type the site runs is refused at load.
"""

from __future__ import annotations

import ipaddress
from collections.abc import Callable
from dataclasses import dataclass

from .derived import SERVER_KINDS, SERVER_TYPES
from .entities import Flow, ServiceType, Site, is_resolver
from .errors import ModelError
from .policy import Rule, flows_between_segments, flows_to, routed_segments
from .query import (
    endpoint_segments,
    gateway,
    providers,
    require_host,
    require_segment,
    resolver_choice,
    serving,
)
from .resolve import Address, host_addresses, router, site_addresses
from .sources import Network


@dataclass(frozen=True)
class DhcpOptions:
    """What a segment's DHCP server hands out, renderer-agnostic."""
    segment: str
    servers: tuple[str, ...]  # the DHCP providers' addresses on the segment
    routers: str | None
    domain_name: str | None
    next_server: str | None  # the boot provider's address on the segment
    boot_files: tuple[tuple[str, str], ...]  # (firmware, file)
    search: tuple[str, ...]  # option 119, the same list resolv.conf carries
    dns: tuple[str, ...]  # the resolvers a client on the segment uses
    ntp: tuple[str, ...]  # the time servers a client on the segment uses


def search_list(site: Site, segment: str) -> tuple[str, ...]:
    """The domains a short name is tried in on the segment: its `search` zones
    (default its own zone), each under the base domain, then the base domain, then
    the site's further `search` domains."""
    require_segment(site, segment)
    seg = site.segments[segment]
    base = site.info.base_domain
    zones = seg.search if seg.search is not None else ((seg.zone,) if seg.zone else ())
    return (*(f"{z}.{base}" for z in zones), base, *site.info.search)


def _first(rules: list[Rule], source: Network, address: str, proto: str,
           port: int) -> Rule | None:
    """The first rule matching the traffic; None: no rule, dropped."""
    target = ipaddress.ip_address(address)
    for r in rules:
        if r.family != source.version or (r.proto != "any" and r.proto != proto):
            continue
        if r.fqdn or r.portal:
            continue  # a name resolves on the appliance, a portal signs in there: unjudged
        if r.ports is not None and not r.ports.first <= port <= r.ports.last:
            continue
        if not any(source.subnet_of(ipaddress.ip_network(n)) for n in r.sources):
            continue
        if r.destinations and not any(target in ipaddress.ip_network(n)
                                      for n in r.destinations):
            continue
        return r
    return None


def verdict(site: Site, source: Network, segment: str, provider: str, address: str,
            address_segment: str, proto: str, port: int,
            flows: tuple[Flow, ...] | None = None) -> str | None:
    """Whether traffic from `source` on `segment` reaches the provider's address: its
    own firewall's rules (port rules, not interface ones) and, where it crosses the
    appliance, the appliance's rules for the ingress segment. An address on another
    segment that no appliance routes is reached by nobody off it: a host-only
    bridge has no route in. None: admitted; else what denied it, the rule's flow or no
    rule at all, or the unrouted segment, and where. `flows`: the subset of the rendered
    flows to judge by; all of them by default."""
    routed = set(routed_segments(site))
    if address_segment != segment and address_segment not in routed:
        return f"{address_segment} is routed from no other segment, {segment} included"
    own = [r for r in flows_to(site, provider, flows) if r.interface is None]
    rule = _first(own, source, address, proto, port)
    if rule is None or rule.action != "allow":
        return (f"no rule on {provider} admits it" if rule is None
                else f"flow {rule.flow} ({rule.action}) on {provider}")
    gate = router(site, site_addresses(site), address_segment)
    if (address_segment != segment and segment in routed and address_segment in routed
            and gate is not None and gate.owner != provider):
        forward = [r for r in flows_between_segments(site, flows)
                   if r.interface in (segment, None)]
        rule = _first(forward, source, address, proto, port)
        if rule is None or rule.action != "allow":
            return (f"no rule on {gate.owner} admits it from {segment}" if rule is None
                    else f"flow {rule.flow} ({rule.action}) on {gate.owner}")
    return None


def admits(site: Site, source: Network, segment: str, provider: str, address: str,
           address_segment: str, proto: str, port: int) -> bool:
    """`verdict` as a yes or no."""
    return verdict(site, source, segment, provider, address, address_segment, proto,
                   port) is None


def _servers(site: Site, type_name: str, segments: list[str],
             sources: list[tuple[Network, str]], only: str | None = None) -> tuple[str, ...]:
    """`only`: the one service the client chose; None: every one of the type."""
    found = _reached(site, SERVER_KINDS[type_name], segments, sources, only)
    return tuple(dict.fromkeys(a.address for a in found))


def _reached(site: Site, kind: Callable[[ServiceType], bool], segments: list[str],
             sources: list[tuple[Network, str]], only: str | None) -> list[Address]:
    """The provider addresses a client reaches, of the services whose type `kind` accepts:
    on its own segments, else the first one per provider the flows admit."""
    addrs = site_addresses(site)
    out: list[Address] = []
    for segment in segments:
        out += [a for name, a in serving(site, addrs, segment, kind)
                if only is None or name == only]
    if out:
        return out
    routed = set(routed_segments(site))
    order = {name: n for n, name in enumerate(site.segments)}
    for svc in site.services.values():
        stype = site.catalogue.service_types.get(svc.type)
        if stype is None or not kind(stype) or (only is not None and svc.name != only):
            continue
        for host in providers(site, svc.name):
            segs = {s for ep in svc.endpoints for s in endpoint_segments(addrs, ep, host)}
            own = sorted((a for a in host_addresses(addrs, host) if a.segment in segs),
                         key=lambda a: (a.segment not in routed, order[a.segment]))
            # Checked on the ports the binding declares, never on a restated one.
            eps = [e for e in svc.endpoints if e.ports is not None]
            hit = next((a for a in own for net, seg in sources for e in eps
                        if a.segment in endpoint_segments(addrs, e, host)
                        and admits(site, net, seg, host, a.address, a.segment, e.proto,
                                   e.ports.first)), None)
            if hit is not None:
                out.append(hit)
    return out


def service_reached(site: Site, host: str, service: str) -> Address | None:
    """The address at which the host reaches the service, whatever its type: a provider's
    address on a segment the host holds, else the first the flows admit; None where it
    reaches none."""
    require_host(site, host)
    sources = _host_sources(site, host)
    stype = site.catalogue.service_types[site.services[service].type]
    found = _reached(site, lambda t: t is stype, list(dict.fromkeys(s for _, s in sources)),
                     sources, service)
    return found[0] if found else None


def _host_sources(site: Site, host: str) -> list[tuple[Network, str]]:
    return [(ipaddress.ip_network(a.address), a.segment)
            for a in host_addresses(site_addresses(site), host)]


def resolvers(site: Site, host: str) -> tuple[str, ...]:
    """The `dns` providers the host asks: on its own segments, else the ones the flows
    admit, nearest first; of the one service the host or its class chose, if any,
    and none where it chose its mesh client's resolver. A host that provides a `dns`
    service and chose none asks that service's `upstreams` and never itself: a
    resolver that needs itself at boot has nothing to ask."""
    require_host(site, host)
    # A chosen mesh resolver is the client's own address, which the model does not
    # hold: nothing to hand out. A chosen `dns` service narrows the rule to that service.
    choice = resolver_choice(site, host)
    if choice is not None and choice.kind == "mesh":
        return ()
    own = [s for s in site.services.values() if is_resolver(site, s)
           and host in providers(site, s.name)]
    if own and choice is None:
        return tuple(dict.fromkeys(str(u) for s in own for u in s.params.get("upstreams", [])))
    sources = _host_sources(site, host)
    return _servers(site, "dns", list(dict.fromkeys(s for _, s in sources)), sources,
                    only=choice.name if choice is not None else None)


def time_servers(site: Site, host: str) -> tuple[str, ...]:
    """The `ntp` providers the host follows: on its own segments, else the admitted ones."""
    require_host(site, host)
    sources = _host_sources(site, host)
    return _servers(site, "ntp", list(dict.fromkeys(s for _, s in sources)), sources)


def _segment_servers(site: Site, type_name: str, segment: str) -> tuple[str, ...]:
    return _servers(site, type_name, [segment], [(site.segments[segment].prefix, segment)])


def segment_resolvers(site: Site, segment: str) -> tuple[str, ...]:
    """The addresses of the DNS servers a client on the segment reaches, leasing or not."""
    return _segment_servers(site, "dns", segment)


def dhcp_options(site: Site, segment: str) -> DhcpOptions:
    """The segment's DHCP options: its servers, router and domain, the next
    server and boot files of the boot service with an endpoint there, the
    search list, and the resolvers and time servers a client there reaches."""
    require_segment(site, segment)
    seg = site.segments[segment]
    if not seg.dhcp:
        raise ModelError([f"segment {segment}: has no pool (dhcp: false)"])
    addrs = site_addresses(site)
    servers = serving(site, addrs, segment, lambda t: t.leases)
    boot = serving(site, addrs, segment, lambda t: bool(t.boot_files))
    files = site.catalogue.service_types[site.services[boot[0][0]].type].boot_files if boot else {}
    return DhcpOptions(
        segment=segment, servers=tuple(a.address for _, a in servers),
        routers=gateway(site, segment)[0],
        domain_name=f"{seg.zone}.{site.info.base_domain}" if seg.zone else None,
        next_server=boot[0][1].address if boot else None,
        boot_files=tuple(sorted(files.items())),
        search=search_list(site, segment), dns=_segment_servers(site, "dns", segment),
        ntp=_segment_servers(site, "ntp", segment))


def check_servers(site: Site) -> list[str]:
    """A pool whose clients reach no server of a type the site runs."""
    types = [site.catalogue.service_types[svc.type] for svc in site.services.values()
             if providers(site, svc.name)]
    running = {kind for kind, accepts in SERVER_KINDS.items() if any(map(accepts, types))}
    problems = []
    for seg in site.segments.values():
        if not seg.dhcp:
            continue
        for type_name in SERVER_TYPES:
            if type_name in running and not _segment_servers(site, type_name, seg.name):
                problems.append(f"segment {seg.name}: no {type_name} provider is admitted "
                                "from it; add a flow or an endpoint there")
    return problems


def check_resolvers(site: Site) -> list[str]:
    """A host's chosen DNS service exists and is reachable from it: a `dns` service
    it does not provide itself and whose providers the rule above admits, or a mesh
    provider with `dns` that the host is a peer of."""
    problems = []
    for name in sorted(site.hosts):
        choice = resolver_choice(site, name)
        if choice is None:
            continue
        where = f"host {name}: resolver {choice.name}"
        spec = site.info.providers.get(choice.name)
        if choice.kind == "service" and spec is not None:
            problems.append(f"{where} names both a service and a provider; rename one")
        elif choice.kind == "service":
            svc = site.services[choice.name]
            if not is_resolver(site, svc):
                problems.append(f"{where} is a {svc.type} service, not a dns one")
            elif name in providers(site, svc.name):
                problems.append(f"{where} is the host's own; a provider asks its upstreams")
            elif not resolvers(site, name):
                problems.append(f"{where} is not reached from the host: no provider on its "
                                "segments and no flow admits it; add a flow or an endpoint")
        elif spec is None:
            problems.append(f"{where} is no dns service and no provider of the site")
        elif spec.get("type") != "mesh" or "dns" not in spec:
            problems.append(f"{where} is a provider that brings no resolver (a mesh provider "
                            "with dns: {domain})")
        elif not any(s.type == "mesh-peer" and s.params.get("provider") == choice.name
                     and name in providers(site, s.name) for s in site.services.values()):
            problems.append(f"{where} is a mesh the host is no peer of; its client is what "
                            "answers")
    return problems
