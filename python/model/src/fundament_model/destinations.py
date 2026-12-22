"""A flow's target as the prefixes, protocols and ports its rules match, and its source as
the prefixes that can reach them: what the rule layer renders and what the subset rule of
derived flows compares."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from .entities import (
    ANY,
    CLASS_INTERFACE,
    FQDN,
    INTERNET,
    MULTICAST,
    TUNNEL_ROLES,
    Flow,
    FlowPort,
    PortRange,
    Ref,
    Site,
)
from .memo import per_site
from .query import endpoint_segments, hosts_with_class, providers
from .resolve import Address, host_addresses, router, site_addresses
from .sources import Network, Source, leaf_sources, leaves, ref_sources

# The segment roles whose addresses a source host always keeps, gateway row or not: a tunnel
# address can be the real source through the tunnel, and a public uplink reaches everything
# through the provider's router, which has no row in the model.
REACHING_ROLES = frozenset({*TUNNEL_ROLES, "public"})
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


def names_a_host(target: Ref) -> bool:
    """A flow target of kind `fqdn` that is a name. The derived flow to the mail relay states
    the relay's host as it is in the row, a name or an address: an address has a host-side form,
    a name has none (only the appliance resolves it)."""
    if target.kind != FQDN:
        return False
    try:
        ipaddress.ip_address(target.name)
    except ValueError:
        return True
    return False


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
    """What a flow to a segment, the internet, a foreign row, a group or a name admits; no
    narrowing is every port."""
    return flow.ports or (FlowPort("any", None),)


def segment_dests(site: Site, flow: Flow, host: str) -> list[Dest]:
    """The host's addresses on the flow's target segment, narrowed to the flow's ports."""
    if flow.hosts is not None and host not in flow.hosts:
        return []
    return [d for p in flow_ports(flow)
            for d in host_dests(site, host, [flow.target.name], p.ports, p.proto, p.icmp_types)]


def interface_dests(site: Site, flow: Flow, host: str, name: str) -> list[Dest]:
    """A host's port narrowed to the flow's ports: its addresses, or the port alone where it
    has none."""
    return [d for p in flow_ports(flow) for d in (
        host_dests(site, host, None, p.ports, p.proto, p.icmp_types, interface=name)
        or [Dest(None, net, p.ports, p.proto, host, p.icmp_types, anywhere=True)
            for net in (ANY4, ANY6)])]


def class_interfaces(site: Site, ref: Ref, host: str) -> list[str]:
    """The host's interfaces a `{interface: {class, role}}` target names: of that role, on a
    host of that class, not sealed."""
    cls, _, role = ref.name.partition("/")
    if host not in hosts_with_class(site, cls):
        return []
    return [i.name for i in site.hosts[host].interfaces or ()
            if i.role == role and not i.sealed]


@dataclass(frozen=True)
class ForwardPath:
    published: Dest  # the via host's address on the forward's segment, on the forward's port
    via: str
    target: Network | None  # the provider's address the DNAT sends it to
    port: int | None  # the endpoint's port there
    # The IPv4 prefixes the forward's `from` states (`forward_prefixes`); empty: from anywhere.
    sources: tuple[Network, ...] = ()


def forward_prefixes(site: Site, refs: tuple[Ref, ...]) -> tuple[Network, ...]:
    """The IPv4 prefixes a forward's `from` states, before any NAT on the way (what the DNAT
    rows take is `masquerade.forward_sources`); none for `any`."""
    if any(r.kind == "group" and r.name == ANY for r in refs):
        return ()
    return tuple(dict.fromkeys(s.network for r in refs for s in ref_sources(site, r)
                               if s.network.version == 4))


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
                            fwd.via, target, ep.ports.first if ep.ports else None,
                            forward_prefixes(site, fwd.sources))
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
    flow's hosts' addresses there), every address of a class's hosts, an interface's
    addresses (or the interface alone; a class's interfaces of a role alone), the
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
        return [Dest(INTERNET, net, p.ports, p.proto, None, p.icmp_types)
                for net in (ANY4, ANY6) for p in flow_ports(flow)]
    if target.kind == "interface":
        host, _, name = target.name.partition("/")
        return interface_dests(site, flow, host, name)
    if target.kind == "class":
        return [d for host in hosts_with_class(site, target.name) for p in flow_ports(flow)
                for d in host_dests(site, host, None, p.ports, p.proto, p.icmp_types)]
    if target.kind == CLASS_INTERFACE:
        return [d for host in hosts_with_class(site, target.name.partition("/")[0])
                for name in class_interfaces(site, target, host)
                for d in interface_dests(site, flow, host, name)]
    if target.kind == FQDN and not names_a_host(target):  # an address a derived flow states
        return [Dest(INTERNET, ipaddress.ip_network(target.name), p.ports, p.proto, None,
                     p.icmp_types) for p in flow_ports(flow)]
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


def _reaches(site: Site, addrs: list[Address], segment: str, dests: list[Dest]) -> bool:
    """A source address on the segment can reach the destinations: the segment has a gateway
    row, is of a role in REACHING_ROLES, or holds one of them; an interface without an address
    and a multicast group count as reachable."""
    seg = site.segments[segment]
    if seg.role in REACHING_ROLES or router(site, addrs, segment) is not None:
        return True
    own = [p for p in (seg.prefix, seg.prefix6) if p is not None]
    return any(d.anywhere or d.segment in (segment, MULTICAST) or any(
        d.network.version == p.version and d.network.subnet_of(p) for p in own)
        for d in dests)


def host_sources(site: Site, host: str, dests: list[Dest]) -> list[Source]:
    """The source addresses of a host for a flow to these destinations: every address of it,
    less one on a segment that cannot reach them (`_reaches`)."""
    addrs = site_addresses(site)
    return [s for s in leaf_sources(site, Ref("host", host))
            if _reaches(site, addrs, s.segment, dests)]


@per_site
def flow_sources(site: Site, flow: Flow) -> list[Source]:
    """The prefixes a flow's `from` stands for toward its destinations: `sources.ref_sources`
    with each source host's addresses as `host_sources` gives them. Every renderer, the
    atoms and the export read this, so they agree."""
    dests = destinations(site, flow)
    out: list[Source] = []
    for leaf in leaves(site, flow.source):
        out += (host_sources(site, leaf.name, dests) if leaf.kind == "host"
                else leaf_sources(site, leaf))
    return list(dict.fromkeys(out))
