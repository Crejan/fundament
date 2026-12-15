"""The source NAT the model derives and what it does to the far side. A gateway host's
`masquerade` hides its backend segment behind its own address; the appliance's NAT into a
WireGuard tunnel: a spoke routes back only the tunnel segment and what its peer entry for
the appliance allows, so a pass from any other prefix leaves on the appliance's tunnel
address. The destination's own firewall sees the gateway's translated address, never the
source; behind the tunnel NAT, inferred from peer lists the product does not own, it
admits the source and the tunnel address."""

from __future__ import annotations

import ipaddress
from collections.abc import Iterable
from dataclasses import replace
from typing import Any

from .derived import rendered_flows
from .destinations import forward_paths, forward_prefixes
from .entities import ANY, TUNNEL_TYPES, Forward, Ref, Site
from .hostnet import default_of
from .memo import per_site
from .policy import Rule, flows_between_segments, flows_to, gateway_nat
from .query import endpoint_segments, ssh_service
from .relations import FORWARD_INTERNET
from .resolve import host_addresses, router, site_addresses
from .sources import peer_addresses


def tunnel_toward(site: Site, host: str, segment: str, address: Any = None) -> str | None:
    """The key of the appliance's tunnel a segment is reached through: its gateway row on a
    tunnel interface, or a wireguard peer the segment is routed to; with `address`, also a
    peer that allows that one address (`{host, segment}`)."""
    table = {i.name: i for i in site.hosts[host].interfaces or ()}
    rec = router(site, site_addresses(site), segment)
    if rec is not None and rec.owner == host and table[rec.interface or ""].type in TUNNEL_TYPES:
        return table[rec.interface or ""].key
    net = None if address is None else ipaddress.ip_network(address)
    return next((i.key for i in table.values() if i.type == "wireguard" and i.key
                 and any(segment in p.allowed or net in peer_addresses(site, host, i.name, p)
                         for p in i.peers)), None)


def _routed_back(site: Site, host: str, segment: str,
                 destination: str) -> tuple[list[Any], list[Any]] | None:
    """What every spoke a destination behind a WireGuard tunnel reaches routes back into it:
    the prefixes of the tunnel segment and of the destination's, each where the spoke holds an
    address there, and of the segments its peer entry for the appliance allows; and that
    entry's one addresses (`{host, segment}`) no such prefix holds. A spoke is a peer the
    destination is routed to, or the host whose own end of a tunnel the destination is; a
    host behind a peer (a hub's guest) answers through that peer and is none.
    None where the destination is behind no WireGuard tunnel of the appliance."""
    table = {i.name: i for i in site.hosts[host].interfaces or ()}
    tunnel = tunnel_toward(site, host, segment, destination)
    wg = next((i for i in table.values() if i.key == tunnel and i.type == "wireguard"), None)
    if wg is None:
        return None
    net = ipaddress.ip_network(destination)
    star = {a.segment for a in host_addresses(site_addresses(site), host)
            if a.interface == wg.name}
    spokes = {a.owner for a in site_addresses(site) if a.segment == segment and a.owner != host
              and ipaddress.ip_address(a.address) in net
              and (segment in star or a.interface in {
                  i.name for i in site.hosts[a.owner].interfaces or () if i.type == "wireguard"})}
    spokes |= {p.host for p in wg.peers
               if segment in p.allowed or net in peer_addresses(site, host, wg.name, p)}
    if not spokes:
        return None
    covered = None
    ones: dict[str, list[Any]] = {}
    for spoke in spokes:
        mine = {a.segment for a in host_addresses(site_addresses(site), spoke)} & {segment,
                                                                                *star}
        entries = [(i.name, p) for i in site.hosts[spoke].interfaces or ()
                   if i.type == "wireguard" for p in i.peers if p.host == host]
        mine |= {s for _, p in entries for s in p.allowed}
        covered = mine if covered is None else covered & mine
        ones[spoke] = [n for name, p in entries for n in peer_addresses(site, spoke, name, p)
                       if n.version == 4]
    prefixes = [site.segments[s].prefix for s in covered or ()]
    # One address counts where every spoke routes it back, as that address or in a prefix.
    found = [n for n in dict.fromkeys(n for nets in ones.values() for n in nets)
             if not any(n.subnet_of(p) for p in prefixes if p is not None)
             and all(n in nets or any(n.subnet_of(site.segments[s].prefix) for s in covered
                                      or ()) for nets in ones.values())]
    return prefixes, found


def _segment_of(site: Site, network: str) -> str | None:
    net = ipaddress.ip_network(network)
    return next((s.name for s in site.segments.values()
                 if net.version == 4 and net.subnet_of(s.prefix)), None)


@per_site
def _tunnel_rows(site: Site, host: str) -> list[tuple[str, str, str, str, tuple[Any, ...]]]:
    """(flow, tunnel key, source, destination, kept) of every IPv4 pass into a WireGuard
    tunnel whose spokes do not route the source back; `kept`, the one addresses inside the
    source the spokes do route back, which pass untranslated."""
    out = []
    for rule in flows_between_segments(site, own=host):
        if rule.family != 4 or rule.action != "allow" or rule.portal or not rule.sources:
            continue
        for dest in rule.destinations:
            segment = _segment_of(site, dest)
            back = None if segment is None else _routed_back(site, host, segment, dest)
            if back is None:
                continue
            prefixes, ones = back
            key = tunnel_toward(site, host, segment, dest) or ""
            for src in rule.sources:
                net = ipaddress.ip_network(src)
                if any(net.overlaps(p) for p in prefixes) or any(
                        net.subnet_of(n) for n in ones):
                    continue
                kept = tuple(n for n in ones if n.subnet_of(net))
                out.append((rule.flow, key, src, dest, kept))
    return list(dict.fromkeys(out))


@per_site
def tunnel_sources(site: Site, host: str) -> list[tuple[str, str, str, str]]:
    """(flow, tunnel key, source, destination) of every IPv4 pass into a WireGuard tunnel
    whose spokes do not route the source back: the far side knows only the tunnel's
    prefix and its peer's allowed ranges, so the source leaves on the tunnel address.
    A source that covers what the spokes route back (the internet as 0.0.0.0/0) is none: a
    NAT row matched on it would translate the spokes' own traffic too, and the internet does
    not reach a tunnel address through the appliance. A source that holds a one address
    the spokes route back (`{host, segment}`) is the rest of it, as prefixes."""
    out = []
    for flow, key, src, dest, kept in _tunnel_rows(site, host):
        pieces = [str(n) for n in _minus([ipaddress.ip_network(src)], list(kept))] \
            if kept else [src]
        out += [(flow, key, piece, dest) for piece in pieces]
    return list(dict.fromkeys(out))


def _tunnel_address(site: Site, host: str, key: str) -> str | None:
    """The appliance's IPv4 address on its interface with that key: a masquerade's source."""
    names = {i.name for i in site.hosts[host].interfaces or () if i.key == key}
    return next((f"{a.address}/32" for a in host_addresses(site_addresses(site), host)
                 if a.interface in names and a.address), None)


@per_site
def _tunnel_nat(site: Site) -> list[tuple[Any, Any, Any, tuple[Any, ...]]]:
    """(source, destination, tunnel address, kept) of every appliance's NAT into a tunnel,
    `kept` the one addresses in the source it leaves untranslated. The appliance matches it on
    prefixes, whichever flow the packet passed by."""
    out = []
    for box in (h.name for h in site.hosts.values() if h.kind == "appliance"):
        for _, key, source, dest, kept in _tunnel_rows(site, box):
            address = _tunnel_address(site, box, key)
            if address is not None:
                out.append((*(ipaddress.ip_network(n) for n in (source, dest, address)), kept))
    return list(dict.fromkeys(out))


# The role that masquerades every forward of a hypervisor node toward target and port
# (roles/proxmox/tasks/nat.yml, "Ensure the forwards answer through this host").
NODE_NAT_ROLE = "fundament.virt.proxmox"
HUB_ROLE = "fundament.cloud.cloud_hub_firewall"
FORWARD_KINDS = ("forward", FORWARD_INTERNET)


@per_site
def forwarded_as(site: Site, via: str, target: str) -> Any:
    """The address a connection forwarded by `via` to `target` leaves `via` with, None where
    the source is kept. A hypervisor node (NODE_NAT_ROLE) masquerades every forward: its
    address on the target's segment, else its default route's, the choice `gateway_nat`
    makes. A cloud hub (HUB_ROLE) keeps the source, as an Incus host does: its guests' gateway
    is the hub itself, so the reply returns through its own conntrack. An appliance translates
    only into a tunnel (its `snat-forward` row): its tunnel address. An Incus host's proxy
    device (`nat=true`) keeps the source, and so does a host no role renders the forward on."""
    from .profile_table import role_list  # the profile table reads the bindings, they read us

    host = site.hosts[via]
    addrs = site_addresses(site)
    net = ipaddress.ip_network(target)
    own = host_addresses(addrs, via)
    if any(a.address and ipaddress.ip_network(a.address) == net for a in own):
        return None  # the appliance's remap of its own port
    if host.kind == "appliance":
        segment = _segment_of(site, target)
        key = tunnel_toward(site, via, segment, target) if segment else None
        found = _tunnel_address(site, via, key) if key else None
        return ipaddress.ip_network(found) if found else None
    roles = {r.role for r in role_list(site, via)}
    if NODE_NAT_ROLE not in roles or HUB_ROLE in roles:
        return None
    rec = next((a for a in own if a.address and net.version == 4
                and net.subnet_of(site.segments[a.segment].prefix)), None) \
        or default_of(site, host, addrs)
    return ipaddress.ip_network(f"{rec.address}/32") if rec and rec.address else None


def _arrives(site: Site, host: str, source: Any, dest: Any,
             forwards: tuple[tuple[str, Any, Any], ...] = ()) -> set[Any]:
    """What a source arrives as at a destination address of the host: through its gateway
    host's masquerade, then through an appliance's NAT into a tunnel. The tunnel NAT is
    inferred from peer lists the product renders on neither end, so the address before it
    stays beside the appliance's tunnel address: both arrive only through the tunnel.
    `forwards`, (via host, published address, prefixes its DNAT takes) of the forwards that
    take the packet to this address, adds what it arrives as through each: the via host's own
    address where it translates the forward (`forwarded_as`) and its DNAT takes the source,
    else what it arrives as at the published address, an Incus host's DNAT keeping it."""
    at = gateway_nat(site, host, source, dest)
    hits = {address for src, dst, address, kept in _tunnel_nat(site)
            if at.version == 4 and at.subnet_of(src) and dest.subnet_of(dst)
            and not any(at.subnet_of(k) for k in kept)}
    through = set()
    for via, published, taken in forwards:
        translated = forwarded_as(site, via, str(dest))
        if translated is None:
            through |= _arrives(site, via, source, published)
        elif not taken or any(source.version == t.version and source.overlaps(t)
                              for t in taken):
            through.add(translated)  # only a source the DNAT rows take is translated
    return hits | {at} | through


def arrival(site: Site, host: str, source: Any, dest: Any) -> set[Any]:
    """What an IPv4 source arrives as at the host's address `dest`, no forward on the way
    (`_arrives`): what a key's `from=` must name beside the host's firewall."""
    return _arrives(site, host, source, dest)


def ssh_arrivals(site: Site, host: str, sources: Iterable[str]) -> list[str]:
    """A command account's `from=` prefixes as they arrive at the host's ssh addresses
    (`arrival`), the sources its caller flow's firewall rows admit: behind a gateway host's
    masquerade as that host's address, through the appliance's tunnel NAT as the tunnel address
    beside its own; an IPv6 prefix as it is. Without an ssh address, the prefixes as given:
    an empty from= would admit anyone."""
    svc = ssh_service(site, host)
    ep = next((e for e in site.services[svc].endpoints if e.name == "ssh"), None) if svc else None
    addrs = site_addresses(site)
    segs = endpoint_segments(addrs, ep, host) if ep is not None else []
    dests = [ipaddress.ip_network(a.address) for a in host_addresses(addrs, host)
             if a.segment in segs]
    if not dests:
        return list(sources)
    found: set[Any] = set()
    for prefix in sources:
        net = ipaddress.ip_network(prefix)
        found |= ({n for d in dests for n in arrival(site, host, net, d)} if net.version == 4
                  else {net})
    return [str(n) for n in sorted(found, key=lambda n: (n.version, n))]


@per_site
def forward_arrivals(site: Site, fwd: Forward) -> tuple[tuple[Ref, tuple[Any, ...]], ...]:
    """Per entry of a forward's `from`, the IPv4 addresses it arrives at the via host's
    published address as (`_arrives`, what `host_rules` admits a source as): its own prefixes
    after a gateway host's masquerade, and the appliance's tunnel address where its NAT into a
    tunnel translates it on the way there; none for `any`."""
    if Ref("group", ANY) in fwd.sources:
        return ()
    published = next(ipaddress.ip_network(a.address) for a in host_addresses(
        site_addresses(site), fwd.via) if a.segment == fwd.segment and a.address)
    return tuple((ref, tuple(sorted({n for p in forward_prefixes(site, (ref,))
                                     for n in _arrives(site, fwd.via, p, published)})))
                 for ref in fwd.sources)


def forward_sources(site: Site, fwd: Forward) -> tuple[Any, ...]:
    """The IPv4 prefixes a forward is taken from at its via host, every entry of its `from` as
    it arrives there (`forward_arrivals`): the DNAT rows, an Incus host's limit chain and the
    lock's `dnat` line read this. Empty: from anywhere."""
    return tuple(sorted({n for _, nets in forward_arrivals(site, fwd) for n in nets}))


def _forward_arrivals(site: Site, rule: Rule, dest: Any) -> set[Any] | None:
    """What an implicit forward flow's source arrives as at the provider where every forward
    it stands for translates (`forwarded_as`): those addresses alone, since the flow exists
    for the forwarded path. None where one keeps the source or the rule is no forward's."""
    flow = next(f for f in rendered_flows(site) if f.name == rule.flow)
    if flow.origin not in FORWARD_KINDS or rule.service is None:
        return None
    svc = site.services[rule.service]
    ports = {e.name: e for e in svc.endpoints}
    found = [forwarded_as(site, f.via, str(dest)) for f in svc.forwards
             if flow.source in f.sources and ports[f.endpoint].proto == rule.proto
             and ports[f.endpoint].ports == rule.ports]
    return set(found) if found and all(found) else None


def _forwards_to(site: Site, rule: Rule, dest: Any) -> tuple[tuple[str, Any, Any], ...]:
    """(via host, published address, prefixes its DNAT takes) of the forwards the rule's flow
    reaches its service through that end at this address of the provider, on the rule's
    protocol and port."""
    if rule.service is None:
        return ()
    flow = next(f for f in rendered_flows(site) if f.name == rule.flow)
    return tuple((p.via, p.published.network, p.sources) for p in forward_paths(site, flow)
                 if p.target == dest and p.published.proto == rule.proto and (
                     rule.ports is None or p.port is not None
                     and rule.ports.first <= p.port <= rule.ports.last))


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
    appliance's tunnel NAT as both; through a forward as the via host's address where it
    translates, else as it arrives at the forward's published address), on exactly the flow's
    ports. An implicit forward flow whose forwards all translate admits those addresses alone
    (`_forward_arrivals`). A source that reaches one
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
        sources = set()
        for d in mine:
            forwarded = _forward_arrivals(site, rule, d)
            through = _forwards_to(site, rule, d)
            sources |= forwarded if forwarded is not None else {
                n for s in declared for n in _arrives(site, host, s, d, through)}
        if _self_published(site, rule.service):
            sources |= {s for s in declared if _outside(site, s)}
        out.append(replace(rule, sources=tuple(str(n) for n in sorted(sources))))
    return out


def _port(rule: Rule) -> str:
    if rule.ports is None:
        return f"{rule.proto} every port"
    first, last = rule.ports.first, rule.ports.last
    return f"{rule.proto}/{first}" if first == last else f"{rule.proto}/{first}-{last}"


def _gives(rule: Rule, port: Rule) -> bool:
    """The rule carries the port's protocol and every port of it."""
    return rule.proto in (port.proto, "any") and (rule.ports is None or (
        port.ports is not None and rule.ports.first <= port.ports.first
        and port.ports.last <= rule.ports.last))


def _reaches(rule: Rule, port: Rule) -> bool:
    """The rule carries the port's protocol and some port of it."""
    return (rule.proto == "any" or port.proto in (rule.proto, "any")) and (
        rule.ports is None or port.ports is None or (
            rule.ports.first <= port.ports.last and port.ports.first <= rule.ports.last))


def _minus(nets: list[Any], cut: list[Any]) -> list[Any]:
    """What of `nets` no prefix of `cut` covers, as prefixes."""
    left = list(ipaddress.collapse_addresses(nets))
    for c in ipaddress.collapse_addresses(cut):
        left = [p for n in left for p in (
            () if n.subnet_of(c) else n.address_exclude(c) if c.subnet_of(n) else (n,))]
    return list(ipaddress.collapse_addresses(left))


def tunnel_nat_surplus(site: Site) -> list[str]:
    """The check findings of a host port that admits an appliance's tunnel address (the source
    NAT into the tunnel, `host_rules`) where the appliance's passes it translates to that
    address carry senders no flow to that port gives: behind the NAT the host cannot tell
    them apart, so the appliance's pass is the admission. Intended: the declared sources of the
    flows that give the port (`flows_to`), after their gateway's masquerade. Passed: the
    sources of the appliance's allow rules toward that destination and some port of it that
    arrive there as the tunnel address. A prefix partly intended counts for its rest. TCP, UDP
    and `any` rules only; ICMP has no port to separate."""
    hidden = {address for _, _, address, _ in _tunnel_nat(site)}
    if not hidden:
        return []
    boxes = [h.name for h in site.hosts.values() if h.kind == "appliance"]
    passes = [r for box in boxes for r in flows_between_segments(site, own=box)
              if r.family == 4 and r.action == "allow" and r.sources and r.destinations]
    behind = [dst for _, dst, _, _ in _tunnel_nat(site)]
    # (host, port, tunnel address) -> passed source -> (its flows, its surplus prefixes)
    found: dict[tuple[str, str, str], dict[Any, tuple[list[str], list[Any]]]] = {}
    for host in sorted(site.hosts):
        if not any(ipaddress.ip_address(a.address) in dst for a in host_addresses(
                site_addresses(site), host) if a.address for dst in behind):
            continue
        declared = flows_to(site, host)
        for rule in host_rules(site, host):
            if (rule.family != 4 or rule.action != "allow" or not rule.destinations
                    or rule.proto not in ("tcp", "udp", "any")):
                continue
            for tunnel in hidden & {ipaddress.ip_network(s) for s in rule.sources}:
                for d in (ipaddress.ip_network(n) for n in rule.destinations):
                    intended = [gateway_nat(site, host, ipaddress.ip_network(s), d)
                                for r in declared if r.family == 4 and r.action == "allow"
                                and _gives(r, rule) and _toward(r, d) for s in r.sources]
                    for p in passes:
                        if not _reaches(p, rule) or not _toward(p, d):
                            continue
                        for s in _nets(p.sources):
                            rest = _minus([s], intended)
                            if not rest or tunnel not in _arrives(site, host, s, d):
                                continue
                            flows, left = found.setdefault(
                                (host, _port(rule), str(tunnel)), {}).setdefault(s, ([], []))
                            flows += [] if p.flow in flows else [p.flow]
                            left += rest
    out = []
    for (host, port, tunnel), surplus in found.items():
        parts = [f"flow {', '.join(flows)} passes {_named(site, s, left)}"
                 for s, (flows, left) in sorted(surplus.items())]
        names = sorted({f for flows, _ in surplus.values() for f in flows})
        out.append(f"host {host} {port} admits {tunnel}, the appliance's source NAT into the "
                   f"tunnel; behind it {'; '.join(parts)} to this port, which no flow to it "
                   f"gives; narrow {', '.join(names)} or state the port")
    return out


def _nets(values: tuple[str, ...]) -> list[Any]:
    return [ipaddress.ip_network(v) for v in values]


def _toward(rule: Rule, dest: Any) -> bool:
    """The rule's destinations hold the address and its exclusions do not."""
    return (not rule.destinations or any(dest.subnet_of(n) for n in _nets(rule.destinations))
            ) and not any(dest.subnet_of(n) for n in _nets(rule.exclude))


def _named(site: Site, source: Any, left: list[Any]) -> str:
    """The passed source by its segment (else its prefix), less what flows to the port give."""
    given = ", ".join(str(n) for n in _minus([source], left))
    prefix = f"{source} less {given}" if given else str(source)
    segment = _segment_of(site, str(source))
    return f"{segment} ({prefix})" if segment is not None else prefix


def tunnel_nat_unconfigured(site: Site) -> list[str]:
    """The check findings of an appliance whose tunnel source NAT rows the model derives, and
    the host rules and passes into the tunnel rest on, where its converge does not write the
    `outbound` area, or runs no role that configures NAT: the rows exist in the model only. It
    changes no rule and refuses nothing."""
    from .profile_table import converge_areas  # it imports the catalogue, which imports us

    out = []
    for box in sorted(h.name for h in site.hosts.values() if h.kind == "appliance"):
        areas = converge_areas(site, box)
        rows = len(tunnel_sources(site, box))
        if not rows or (areas is not None and "outbound" in areas):
            continue
        cause, cure = (("its converge runs no role that configures NAT", "") if areas is None else
                       ("its converge leaves the outbound area out", "state the area, or "))
        out.append(f"host {box}: the model derives {rows} tunnel source NAT rows and {cause}; "
                   f"nothing configures them: {cure}the rules that admit {box}'s tunnel "
                   "address rest on a hand-made state")
    return out
