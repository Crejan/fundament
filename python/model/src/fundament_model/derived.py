"""Flows the model derives: what a mechanism needs to reach that no site writes down.

DHCP and PXE clients reach their segment's provider; a routed segment pings its
gateway; the metrics server reaches every scrape target; a segment with `egress:
allow` reaches the internet. Each
derived (implicit) flow is an `allow` in the `normal` order class, after every declared
flow, with `origin` (its kind) naming what it came from and its target narrowed to the
providers, endpoints and segments it needs. site.yml `policy` says per kind whether its
flows render (`auto`) or not (`check`, `manual`); policy.yml `implicit_off` switches one
off by name. A declared allow that holds an implicit one takes its place.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass

from .ca import CA_TYPE
from .ca import flows as ca_flows
from .destinations import destinations
from .dns_zone import ZONE_TYPE, resolver_hosts
from .entities import (
    AT_HOST,
    AT_ROUTER,
    FLOW_PLACES,
    ICMP_FAMILY,
    INTERNET,
    Flow,
    FlowPort,
    PortRange,
    Ref,
    Segment,
    Site,
)
from .errors import ModelError
from .idp import gate_services, idp_service, sso_services
from .people import account_hosts, command_blocks, directory_services
from .query import providers, scrape_via, serving, ssh_service
from .resolve import Address, router, site_addresses
from .sources import Network, ref_sources

# The product types whose providers a host is pointed at (resolver, time server).
SERVER_TYPES = ("dns", "ntp")
DERIVED_ORDER = "normal"  # a derived flow's class: after a site's early flows, before late
EGRESS_ALLOW = "allow"  # the segment egress that derives its internet flow
# The product type whose providers scrape the targets the model derives.
SCRAPER_TYPE = "prometheus"
COMMAND_ORIGIN = "command-account"  # a forced-command account's callers: no admin path
# The kinds of implicit flow, each a derived flow's origin, and the modes a kind takes.
KINDS = ("dhcp", "pxe", "dns", "ntp", "gateway-echo", "scrape", COMMAND_ORIGIN, "proxy",
         "idp-federation", "oidc", ZONE_TYPE, CA_TYPE, "egress")
MODES = ("auto", "check", "manual")
# Kinds that render in every mode, and why.
FIXED_KINDS = {
    "dhcp": "its broadcast rules (from 0.0.0.0 and the rebind) follow from the pool, and "
            "no flow can state them",
    "egress": "it renders the segment's own egress: allow, which the site already states",
}

Contributor = Callable[[Site, list[Address]], Iterator[tuple[str, dict]]]


def _closed_gateway(seg: Segment, rec: Address) -> bool:
    """The segment turned its own gateway's unasked access off; this row is that gateway."""
    return not seg.gateway_access and rec.kind == "appliance" and rec.index == seg.gateway


def _gateway_echo(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A routed segment's clients ping their gateway, the first thing anybody tries. Its
    resolver and time server come from `_clients`; `gateway_access: false` turns all off."""
    for seg in site.segments.values():
        rec = router(site, addresses, seg.name)
        if rec is None or rec.kind != "appliance" or _closed_gateway(seg, rec):
            continue
        yield f"ping-{seg.name}-{rec.owner}", dict(
            source=Ref("segment", seg.name), target=Ref("segment", seg.name),
            origin="gateway-echo", hosts=(rec.owner,),
            ports=(FlowPort("icmp", None, ("echo-request",)),
                   FlowPort("icmpv6", None, ("echo-request",))),
            description=f"Clients on {seg.name} ping their gateway.")


def _clients(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """Every pool's clients to its DHCP server and its boot provider; every segment's
    hosts to the resolver and time server serving on it. Named
    `<origin>-<segment>-<provider host>`."""
    for seg in site.segments.values():
        kinds = [(t, lambda st, t=t: st.name == t) for t in SERVER_TYPES]
        if seg.dhcp:
            kinds = [("dhcp", lambda t: t.leases), ("pxe", lambda t: bool(t.boot_files)),
                     *kinds]
        for origin, kind in kinds:
            seen: set[tuple[str, str]] = set()
            names: set[str] = set()
            for svc, rec in serving(site, addresses, seg.name, kind):
                if (svc, rec.owner) in seen or (
                        origin in SERVER_TYPES and _closed_gateway(seg, rec)):
                    continue
                seen.add((svc, rec.owner))
                # One flow per provider, so two providers never merge into one set.
                name = f"{origin}-{seg.name}-{rec.owner}"
                name = f"{name}-{svc}" if name in names else name
                names.add(name)
                yield name, dict(
                    source=Ref("segment", seg.name), target=Ref("service", svc), origin=origin,
                    hosts=(rec.owner,), segments=(seg.name,),
                    description=f"Clients on {seg.name} reach their {origin} provider.")


def _scrapes(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """The metrics server to every target `scrape_targets` derives."""
    scrapers = [h for svc in site.services.values() if svc.type == SCRAPER_TYPE
                for h in providers(site, svc.name)]
    for scraper in dict.fromkeys(scrapers):
        for svc in site.services.values():
            if svc.monitoring is None:
                continue
            ep = next(e for e in svc.endpoints if e.name == svc.monitoring.endpoint)
            via = scrape_via(svc, ep)
            yield f"scrape-{scraper}-{svc.name}", dict(
                source=Ref("host", scraper), target=Ref("service", svc.name), origin="scrape",
                endpoints=(ep.name,), segments=tuple(via) or None,
                description=f"The metrics server scrapes {svc.name}.")


def _callers(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A command account's callers to the account's host, on its ssh endpoint."""
    for entry, accounts in command_blocks(site):
        for acct in accounts.values():
            if acct.source.kind != "type":  # the group or segment the site names
                sources = [acct.source]
            else:
                sources = [Ref("host", h) for s in site.services.values()
                           if s.type == acct.source.name for h in providers(site, s.name)]
            for host in account_hosts(site, entry, acct):
                svc = ssh_service(site, host)
                if svc is None:
                    continue  # refused by the identity check
                for source in dict.fromkeys(sources):
                    suffix = f"-{source.name}" if source.kind == "host" else ""
                    yield f"command-{acct.name}-{host}{suffix}", dict(
                        source=source, target=Ref("service", svc), origin=COMMAND_ORIGIN,
                        hosts=(host,), endpoints=("ssh",),
                        description=f"Callers of {acct.name} reach {host}.")


def _proxies(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A proxy to every upstream it publishes."""
    for svc in site.services.values():
        for pub in svc.publish:
            proxy = site.services.get(pub.via)
            if proxy is None or proxy.provider_host is None:
                continue
            upstreams = tuple(h for h in providers(site, svc.name) if h != proxy.provider_host)
            if upstreams:
                yield f"proxy-{pub.via}-{svc.name}", dict(
                    source=Ref("host", proxy.provider_host), target=Ref("service", svc.name),
                    origin="proxy", hosts=upstreams, endpoints=(pub.endpoint or "http",),
                    description=f"The proxy {pub.via} reaches {svc.name}.")


def _egress(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A routed segment with `egress: allow` to the internet; `deny` derives nothing.
    Last, so it follows every declared and derived flow."""
    for seg in site.segments.values():
        if seg.egress == EGRESS_ALLOW:
            yield f"egress-{seg.name}", dict(
                source=Ref("segment", seg.name), target=Ref("internet", INTERNET),
                origin="egress", category="egress",
                description=f"{seg.name} reaches the internet; its egress is allow.")


def _idp(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """The IdP to the directory it federates; every confidential client to the IdP's
    public front (the proxy that publishes it, or the IdP itself)."""
    svc = idp_service(site)
    if svc is None:
        return
    idp_hosts = providers(site, svc.name)
    for directory in directory_services(site):
        servers = tuple(h for h in providers(site, directory) if h not in idp_hosts)
        for host in idp_hosts:
            if servers:
                suffix = f"-{host}" if len(idp_hosts) > 1 else ""
                yield f"idp-federation{suffix}", dict(
                    source=Ref("host", host), target=Ref("service", directory),
                    origin="idp-federation", hosts=servers, endpoints=("ldaps",),
                    description="The IdP reads the directory it federates.")
    pub = next((p for p in svc.publish if p.listen is None), None)
    if pub is None:
        return
    front = svc if pub.via == "self" else site.services.get(pub.via)
    if front is None:
        return
    front_hosts = tuple(providers(site, front.name))
    endpoint = (pub.endpoint or "http") if pub.via == "self" else "https"
    consumers = [(s, providers(site, s)) for s in sso_services(site, confidential=True)]
    consumers += [(p, providers(site, p)) for p in gate_services(site)]
    seen: set[str] = set()  # one flow per consumer host: they all reach the one front
    for consumer, hosts in consumers:
        for host in hosts:
            if host in front_hosts or host in seen:
                continue
            seen.add(host)
            suffix = f"-{host}" if len(hosts) > 1 else ""
            yield f"oidc-{consumer}{suffix}", dict(
                source=Ref("host", host), target=Ref("service", front.name), origin="oidc",
                hosts=front_hosts, endpoints=(endpoint,),
                description=f"{consumer} reaches the IdP's public front.")


def _zones(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """dns-zone: every resolver host to every zone's host on the zone's DNS endpoints."""
    resolvers = resolver_hosts(site)
    for svc in site.services.values():
        if svc.type != ZONE_TYPE or svc.provider_host is None:
            continue
        for host in resolvers:
            if host == svc.provider_host:
                continue  # refused by the zone check
            yield f"{ZONE_TYPE}-{svc.name}-{host}", dict(
                source=Ref("host", host), target=Ref("service", svc.name), origin=ZONE_TYPE,
                hosts=(svc.provider_host,), endpoints=("dns-udp", "dns-tcp"),
                description=f"The resolver on {host} asks {svc.name} for its zone.")


def _signer(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """step-ca: the signer's clients to its https endpoint (ca.flows)."""
    yield from ca_flows(site)


# The egress flows last, so they follow every declared and derived flow.
CONTRIBUTORS: list[Contributor] = [_clients, _gateway_echo, _scrapes, _callers, _proxies, _idp,
                                   _zones, _signer, _egress]


def derive_flows(site: Site, addresses: list[Address]) -> tuple[Flow, ...]:
    out: list[Flow] = []
    for contribute in CONTRIBUTORS:
        for name, spec in contribute(site, addresses):
            out.append(Flow(name=name, action="allow", log=False, order=DERIVED_ORDER,
                            position=len(site.flows) + len(out), **spec))
    return tuple(out)


# Derived flows whose rules hold more than their atoms (the DHCP broadcast, the gateway's
# own address on the clients' segment): never dropped as covered.
KEPT_ORIGINS = frozenset({"dhcp", "gateway-echo"})
# One piece of what a flow admits, in one family: a source prefix, a destination, a
# protocol, its ports and its ICMP types (empty: all). A destination is a kind and a
# prefix: `net` an address or a segment's prefix, `internet` every address outside the
# site's prefixes, `interface:<host>/<name>` an interface without an address.
Atom = tuple[Network, tuple[str, Network], str, PortRange | None, tuple[str, ...]]


def _atoms(site: Site, flow: Flow) -> list[Atom]:
    """The flow's effective rules as atoms, the same destinations the rule layer renders;
    a group alias and its members give the same atoms."""
    try:
        sources = [s.network for s in ref_sources(site, flow.source)]
    except ModelError:
        return []  # an unknown source, refused by the reference checks
    out = []
    for d in destinations(site, flow):
        if ICMP_FAMILY.get(d.proto, d.network.version) != d.network.version:
            continue  # ICMP and ICMPv6 each exist in one family only
        kind = (f"interface:{flow.target.name}" if d.anywhere
                else f"fqdn:{d.fqdn}" if d.fqdn
                else INTERNET if d.segment == INTERNET else "net")
        out += [(net, (kind, d.network), d.proto, d.ports, d.icmp_types)
                for net in sources if net.version == d.network.version]
    return out


def _within(atom: Atom, others: list[Atom]) -> bool:
    net, (kind, dest), proto, ports, types = atom
    return any(kind == k and dest.subnet_of(d) and net.subnet_of(n)
               and (p == "any" or (p == proto and (not t or (types and set(types) <= set(t)))))
               and (r is None or (ports is not None and r.first <= ports.first
                                  and ports.last <= r.last))
               for n, (k, d), p, r, t in others if n.version == net.version)


def _subset(mine: list[Atom], theirs: list[Atom]) -> bool:
    return bool(mine) and all(_within(a, theirs) for a in mine)


def kind_mode(site: Site, kind: str) -> str:
    """The mode of a kind: site.yml `policy kinds`, else `policy mode`; dhcp and egress
    are always auto (FIXED_KINDS)."""
    if kind in FIXED_KINDS:
        return "auto"
    return site.info.policy.kinds.get(kind, site.info.policy.mode)


APPLIED, COVERED, OFF, NOT_APPLIED = "applied", "covered", "off", "not applied"


@dataclass(frozen=True)
class Implicit:
    """A derived flow and what became of it: applied, covered by the declared flow `by`,
    off (policy.yml implicit_off), or not applied (its kind in check or manual).
    `blocked`: a declared block that matches all of an applied flow first."""
    flow: Flow
    mode: str
    state: str
    by: str | None = None
    blocked: str | None = None


def _declared_atoms(site: Site) -> list[tuple[Flow, list[Atom]]]:
    if "declared-atoms" not in site.cache:
        site.cache["declared-atoms"] = [(f, _atoms(site, f)) for f in site.flows]
    return site.cache["declared-atoms"]


def _covers(flow: Flow) -> bool:
    """A declared allow that may stand in for a derived one when it is broader: at both
    places (one place leaves the other without the rule), not after the derived flows."""
    return flow.action == "allow" and flow.order != "late" and flow.at == FLOW_PLACES


def _twin_of(flow: Flow) -> bool:
    """A declared allow with the derived flows' effect: their class, no log, both places."""
    return (flow.action == "allow" and flow.order == DERIVED_ORDER and not flow.log
            and flow.at == FLOW_PLACES)


def _twins(site: Site, derived: list[tuple[Flow, list[Atom]]]
           ) -> dict[str, tuple[Flow, Flow, bool]]:
    """Declared flow -> (it, the derived flow it lies within, whether they are equal). A
    command account's caller flow is never a twin: it admits one forced command, the
    declared flow a session (connection reads only the latter)."""
    out = {}
    for flow, mine in _declared_atoms(site):
        if not _twin_of(flow):
            continue
        for twin, theirs in derived:
            if twin.origin != COMMAND_ORIGIN and _subset(mine, theirs):
                out[flow.name] = (flow, twin, _subset(theirs, mine))
                break
    return out


def _sees_all(block: Flow, flow: Flow) -> bool:
    """The block is matched wherever the derived flow's traffic is: at both places, or at
    the one place all of it passes (a host for a flow to a host, the router to the internet)."""
    if block.at == FLOW_PLACES:
        return True
    return (AT_ROUTER if flow.target.kind == "internet" else AT_HOST) in block.at


def implicit_flows(site: Site) -> tuple[Implicit, ...]:
    """Every derived flow with its kind's mode and its state. In auto a declared allow that
    holds it whole takes its place: a broader one (`_covers`) or an equal twin. In check
    and manual it renders nowhere, unless declared. A declared block is matched before any
    derived allow (policy._ordered), so one that holds all of an applied flow is named."""
    if "implicit" in site.cache:
        return site.cache["implicit"]
    derived = [(f, _atoms(site, f)) for f in all_flows(site) if f.origin is not None]
    declared = _declared_atoms(site)
    equal = {twin.name: flow.name for flow, twin, same in _twins(site, derived).values()
             if same and twin.origin not in KEPT_ORIGINS}
    off = set(site.implicit_off)
    out = []
    for flow, mine in derived:
        mode = kind_mode(site, flow.origin)
        if flow.name in off:
            out.append(Implicit(flow, mode, OFF))
            continue
        holder = None
        if flow.origin not in KEPT_ORIGINS:
            holder = next((d.name for d, theirs in declared if _covers(d) and _subset(
                mine, theirs) and (mode != "auto" or not _subset(theirs, mine))),
                equal.get(flow.name))
        if holder is not None:
            out.append(Implicit(flow, mode, COVERED, by=holder))
        elif mode != "auto":
            out.append(Implicit(flow, mode, NOT_APPLIED))
        else:
            block = next((d.name for d, theirs in declared if d.action != "allow"
                          and _sees_all(d, flow) and _subset(mine, theirs)), None)
            out.append(Implicit(flow, mode, APPLIED, blocked=block))
    site.cache["implicit"] = tuple(out)
    return site.cache["implicit"]


def check_derived(site: Site, derived: tuple[Flow, ...]) -> list[str]:
    """A declared flow named like a derived one is refused: two flows cannot share a name,
    and a same-name replacement would drop a derivation unseen."""
    by_name = {f.name: f for f in derived}
    return [f"flow {flow.name}: the name of a flow the model derives "
            f"({by_name[flow.name].origin}); name it otherwise"
            for flow in site.flows if flow.name in by_name]


def _ref_text(ref: Ref) -> str:
    if ref.kind == "group":
        return ref.name
    if ref.kind == "internet":
        return INTERNET
    if ref.kind == "interface":
        host, _, name = ref.name.partition("/")
        return f"{{interface: {{host: {host}, name: {name}}}}}"
    return f"{{{ref.kind}: {ref.name}}}"


def proposed_row(flow: Flow) -> str | None:
    """The policy.yml flow that would hold a derived flow, named apart from it (a declared
    flow cannot carry a derived name); None where no row can (KEPT_ORIGINS)."""
    if flow.origin in KEPT_ORIGINS:
        return None
    return (f"explicit-{flow.name}: {{from: {_ref_text(flow.source)}, "
            f"to: {_ref_text(flow.target)}, action: allow}}")


def implicit_findings(site: Site) -> list[str]:
    """The check findings of the policy modes: an implicit_off name no derived flow
    carries; a declared allow within an applied derived flow; a declared block that holds
    all of an applied one; per relation without a flow in check, per kind in manual."""
    found = implicit_flows(site)
    names = {i.flow.name for i in found}
    out = [f"policy.yml implicit_off: {name} names no implicit flow; nothing is off"
           for name in site.implicit_off if name not in names]
    derived = [(i.flow, _atoms(site, i.flow)) for i in found
               if i.mode == "auto" and i.state != OFF]
    for flow, twin, same in _twins(site, derived).values():
        verb = "equals" if same else "lies within"
        out.append(f"policy: flow {flow.name} {verb} implicit {twin.name} ({twin.origin}); "
                   f"delete {flow.name}")
    out += [f"policy: flow {i.blocked} blocks all of implicit {i.flow.name} "
            f"({i.flow.origin}); list {i.flow.name} in implicit_off if meant"
            for i in found if i.blocked is not None]
    manual: dict[str, int] = {}
    for i in found:
        if i.state != NOT_APPLIED:
            continue
        if i.mode == "manual":
            manual[i.flow.origin] = manual.get(i.flow.origin, 0) + 1
            continue
        row = proposed_row(i.flow)
        out.append(f"policy: kind {i.flow.origin} is check, implicit {i.flow.name} is not "
                   "applied; " + (f"the row that admits it: {row}" if row else
                                  "no flow states it; set the kind to auto"))
    out += [f"policy: kind {kind} is manual, {n} relations have no flow"
            for kind, n in manual.items()]
    return out


def all_flows(site: Site) -> tuple[Flow, ...]:
    """The declared flows, then every derived one, kept on the site whatever its state:
    what the model says is reached, for every reader but the renderers."""
    if "flows" not in site.cache:
        site.cache["flows"] = site.flows + derive_flows(site, site_addresses(site))
    return site.cache["flows"]


def rendered_flows(site: Site) -> tuple[Flow, ...]:
    """The flows the rule layer renders: all_flows without the derived flows that are not
    applied (covered by a declared allow, off, or of a kind in check or manual)."""
    if "rendered-flows" not in site.cache:
        dropped = {i.flow.name for i in implicit_flows(site) if i.state != APPLIED}
        site.cache["rendered-flows"] = tuple(f for f in all_flows(site)
                                             if f.name not in dropped)
    return site.cache["rendered-flows"]
