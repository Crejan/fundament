"""Flows the model derives: what a mechanism needs to reach that no site writes down.

DHCP and PXE clients reach their segment's provider; a routed segment pings its
gateway; the metrics server reaches every scrape target; the relations other files state
(`relations`: a share's clients, a guest's parent, the syslog clients, the realm's members,
a DCV seat's license, a forward's `from`, a public self-publication or one on its own port,
an appliance's listener); a segment with `egress: allow` reaches the internet. Each
derived (implicit) flow is an `allow` in the `normal` order class, after every declared
flow, with `origin` (its kind) naming what it came from and its target narrowed to the
providers, endpoints and segments it needs. site.yml `policy` says per kind whether its
flows render (`auto`) or not (`check`, `manual`); policy.yml `implicit_off` switches one
off by name. A declared allow that holds an implicit one takes its place.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass

from .approvals import agent_services, approval_broker
from .ca import CA_TYPE
from .ca import flows as ca_flows
from .dns_zone import ZONE_TYPE, resolver_hosts
from .entities import (
    ADMIN_SOURCES,
    AT_HOST,
    AT_ROUTER,
    FLOW_PLACES,
    FQDN,
    INTERNET,
    Flow,
    FlowPort,
    PortRange,
    Ref,
    Segment,
    ServiceType,
    Site,
)
from .idp import gate_services, idp_service, sso_services
from .mail_relay import mail_relay, mail_senders
from .people import account_hosts, command_blocks, directory_services
from .query import (
    CLOUD_HUB,
    classes_of,
    hub_tunnel_attachment,
    names_attachment,
    providers,
    scrape_via,
    serving,
    ssh_service,
)
from .relations import (
    FORWARD_INTERNET,
    ROW_PREFIX,
    Atom,
    Proposal,
    atoms,
    directories,
    forwards,
    holds,
    jumps,
    licenses,
    listeners,
    proposal,
    publications,
    shares,
    syslogs,
    unlistened,
)
from .resolve import Address, router, site_addresses
from .sources import ref_sources
from .vulns import INVENTORY_ACCOUNT, pull_path

# The kinds of service whose providers a host is pointed at (resolver, time server): the
# resolver is every type flagged `resolver`, the time server the product's `ntp`.
SERVER_KINDS: dict[str, Callable[[ServiceType], bool]] = {
    "dns": lambda stype: stype.resolver, "ntp": lambda stype: stype.name == "ntp"}
SERVER_TYPES = tuple(SERVER_KINDS)
DERIVED_ORDER = "normal"  # a derived flow's class: after a site's early flows, before late
EGRESS_ALLOW = "allow"  # the segment egress that derives its internet flow
# The product type whose providers scrape the targets the model derives.
SCRAPER_TYPE = "prometheus"
COMMAND_ORIGIN = "command-account"  # a forced-command account's callers: no admin path
CLUSTER_ORIGIN, PVE_MANAGEMENT = "cluster", "pve-management"
# What the members of a Proxmox cluster reach on each other (pvecm, migration, the API's proxying).
CLUSTER_PORTS = (FlowPort("udp", PortRange(5405, 5412)), FlowPort("tcp", PortRange(22, 22)),
                 FlowPort("tcp", PortRange(8006, 8006)))
# What pve-firewall admits from local_network and its `management` IP set whatever the rules say.
PVE_MANAGEMENT_PORTS = (FlowPort("tcp", PortRange(3128, 3128)),
                        FlowPort("tcp", PortRange(5900, 5999)),
                        FlowPort("tcp", PortRange(60000, 60050)))
# What a cloud hub that is a Proxmox node serves its administrators over the tunnel: the web
# interface and the SPICE proxy. Its consoles ride the web interface and it has no peer to
# migrate to, so the rest of PVE_MANAGEMENT_PORTS has no listener there.
HUB_MANAGEMENT_PORTS = (FlowPort("tcp", PortRange(3128, 3128)),
                        FlowPort("tcp", PortRange(8006, 8006)))
NODE_FIREWALL = "fundament.virt.proxmox_firewall"
PROXMOX = "fundament.virt.proxmox"
# The kinds of implicit flow, each a derived flow's origin, with what its flows admit.
ADMITS = {
    "dhcp": "A segment's DHCP clients to the provider that leases on it.",
    "pxe": "A DHCP segment's clients to the boot provider serving on it.",
    "dns": "A segment's hosts to the resolver serving on it.",
    "ntp": "A segment's hosts to the time server serving on it.",
    "gateway-echo": "A routed segment's clients pinging their appliance gateway.",
    "scrape": "The metrics server to every service it scrapes.",
    COMMAND_ORIGIN: "A command account's callers to the account's host on ssh.",
    "proxy": "A proxy to the upstream hosts of every service it publishes.",
    "idp-federation": "The IdP to the directory it federates, on ldaps.",
    "oidc": "Every confidential OIDC client and gate to the IdP's public front.",
    "approval": "Each host that runs a service for agents to the approval broker.",
    ZONE_TYPE: "Every resolver host to each DNS zone's server.",
    CA_TYPE: "The people of the segments that take VPN certificates, and a Linux responder "
    "fetching its revocation list, to the online signer.",
    "share": "A share's clients to the service that exports it.",
    "jump": "A guest's parent to the guest's ssh, where the controller's path does not "
            "route to it; a gateway to its spoke's ssh, where the controller's pool ends on "
            "the gateway.",
    "syslog": "The hosts that run the syslog client to the sink they deliver to.",
    "directory": "The realm's members to each directory service's client endpoints.",
    "license": "A DCV seat's providers to the license service it names.",
    "forward": "Each entry of a forward's `from`, the site's own segments or a group of them, "
               "to the service it publishes.",
    FORWARD_INTERNET: "Each entry of a forward's `from` that holds `any` or a foreign row, all "
                      "of that list, to the service it publishes.",
    "publication": "The internet to a service that publishes itself under a public name; the "
                   "network sources of a publication on its own port to the proxy on that port.",
    "listener": "The internet to an appliance's IKEv2 or WireGuard listener.",
    CLUSTER_ORIGIN: "A cluster's members to each other on its link segment, on corosync (udp "
                    "5405-5412), ssh (tcp 22) and the API (tcp 8006); and to the quorum "
                    "device's qnetd endpoint.",
    PVE_MANAGEMENT: "A Proxmox node's local network, the admin sources and the controller to "
                    "the ports Proxmox's firewall admits from them by itself: the SPICE proxy "
                    "(tcp 3128), the consoles (tcp 5900-5999) and insecure migration (tcp "
                    "60000-60050). At the node only. On a cloud hub that is a Proxmox node: "
                    "the admin sources and the controller to the web interface (tcp 8006) and "
                    "the SPICE proxy (tcp 3128) at its address on the tunnel, the only side "
                    "they listen on.",
    "egress": "A routed segment with `egress: allow` to the internet.",
    "mail": "The hosts that send mail (the chat server, the alert manager) to the site's mail "
            "relay, on its port.",
}
KINDS = tuple(ADMITS)
MODES = ("auto", "check", "manual")
# The mode of a kind where site.yml names neither it nor a `mode`. The internet-facing kinds
# (forward-internet, publication, listener) too: a site sets them to check or off apart.
DEFAULT_MODES = {kind: "auto" for kind in KINDS}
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
        kinds = list(SERVER_KINDS.items())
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


def _pull(site: Site, scanner: str, host: str) -> tuple[str, dict] | None:
    """The inventory pull's flow from a scanner to a host: on the one segment its path lands
    on, from the parent's address there where it hops (`vulns.pull_path`); None without a
    path, so no flow stands that nothing carries."""
    path = pull_path(site, scanner, host)
    if path.address is None:
        return None
    seg = path.address.segment
    if path.jump is None:
        return scanner, dict(source=Ref("host", scanner), segments=(seg,),
                             description=f"Callers of {INVENTORY_ACCOUNT} reach {host}.")
    return path.jump, dict(source=Ref("address", f"{path.jump}/{seg}"), segments=(seg,),
                           description=f"Callers of {INVENTORY_ACCOUNT} reach {host} through "
                                       f"{path.jump}.")


def _callers(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A command account's callers to the account's host, on its ssh endpoint; the inventory
    pull's on its path (`_pull`)."""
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
                found: dict[str, dict] = {}
                for source in dict.fromkeys(sources):
                    suffix = f"-{source.name}" if source.kind == "host" else ""
                    spec = dict(source=source,
                                description=f"Callers of {acct.name} reach {host}.")
                    if acct.name == INVENTORY_ACCOUNT:
                        if (pull := _pull(site, source.name, host)) is None:
                            continue
                        suffix, spec = f"-{pull[0]}", pull[1]
                    found.setdefault(f"command-{acct.name}-{host}{suffix}", spec)
                for name, spec in found.items():
                    yield name, dict(target=Ref("service", svc), origin=COMMAND_ORIGIN,
                                     hosts=(host,), endpoints=("ssh",), **spec)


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


def _mail(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """mail: every host that sends mail to the relay's host and port. A relay that is a name
    renders at the appliance only: a fenced host has no form for a name (the load says so)."""
    relay = mail_relay(site)
    if relay is None:
        return
    port = FlowPort("tcp", PortRange(relay.port, relay.port))
    for host in mail_senders(site):
        yield f"mail-{host}", dict(
            source=Ref("host", host), target=Ref(FQDN, relay.host), origin="mail",
            ports=(port,), description=f"{host} sends mail through the relay {relay.name}.")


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


def _approvals(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """approval: each provider of a service for agents to the broker's https endpoint, where
    the service enters itself in the broker's list and the broker asks it nothing back."""
    broker = approval_broker(site)
    if broker is None:
        return
    broker_hosts = tuple(providers(site, broker.name))
    for agent in agent_services(site):
        if agent.host in broker_hosts:
            continue
        yield f"approval-{agent.host}-{agent.service}", dict(
            source=Ref("host", agent.host), target=Ref("service", broker.name),
            origin="approval", hosts=broker_hosts, endpoints=("https",),
            description=f"{agent.service} reaches the approval broker.")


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


def _cluster(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """Each member of a cluster from each other at its link address, on CLUSTER_PORTS; each
    member to the quorum device's qnetd endpoint on the link. Named
    `cluster-<cluster>-<source>-<target>`."""
    for c in site.virt.clusters.values():
        for member in c.members:
            for peer in (m for m in c.members if m != member):
                yield f"cluster-{c.name}-{peer}-{member}", dict(
                    source=Ref("address", f"{peer}/{c.link}"), target=Ref("segment", c.link),
                    origin=CLUSTER_ORIGIN, hosts=(member,), ports=CLUSTER_PORTS,
                    description=f"{peer} reaches {member} as a member of cluster {c.name}.")
        device = c.quorum_device
        svc = None if device is None else next(
            (s.name for s in site.services.values()
             if s.type == "qnetd" and device in providers(site, s.name)), None)
        if svc is None:
            continue  # no device; one without a qnetd service is refused by the cluster check
        for member in c.members:
            yield f"cluster-{c.name}-{member}-{device}", dict(
                source=Ref("address", f"{member}/{c.link}"), target=Ref("service", svc),
                origin=CLUSTER_ORIGIN, hosts=(device,), endpoints=("qnetd",),
                segments=(c.link,),
                description=f"{member} votes through the quorum device of cluster {c.name}.")


def _uncovered(site: Site, refs: list[Ref]) -> list[Ref]:
    """The sources none of the others' prefixes contain: a flow whose sources lie wholly inside
    another's adds a line to the lock and a rule to host.fw and admits nothing more. Of two
    that cover each other the first stays."""
    nets = [[s.network for s in ref_sources(site, r)] for r in refs]

    def inside(a: int, b: int) -> bool:
        return all(any(n.version == m.version and n.subnet_of(m) for m in nets[b]) for n in nets[a])

    return [r for i, r in enumerate(refs)
            if not any(j != i and inside(i, j) and (not inside(j, i) or j < i)
                       for j in range(len(refs)))]


def _hub_management(site: Site, host: str) -> Iterator[tuple[str, dict]]:
    """A cloud hub that is a Proxmox node has no local network its administrators sit on: they
    come through the tunnel. The admin sources and the controller to HUB_MANAGEMENT_PORTS at
    the host's own address on its tunnel, where the management daemons are bound
    (`fundament.virt.proxmox_listeners`) and the hub's firewall admits them."""
    rec = hub_tunnel_attachment(site, host)
    if rec is None:
        return
    sources = [Ref("group", ADMIN_SOURCES)] if ADMIN_SOURCES in site.groups else []
    sources += [site.info.controller] if site.info.controller is not None else []
    for ref in _uncovered(site, list(dict.fromkeys(sources))):
        yield f"{PVE_MANAGEMENT}-{host}-{ref.name.replace('/', '-')}", dict(
            source=ref, target=Ref("segment", rec.segment), origin=PVE_MANAGEMENT,
            hosts=(host,), ports=HUB_MANAGEMENT_PORTS, at=(AT_HOST,),
            description=f"{ref.name} reaches the management of the hub {host} over the tunnel.")


def _pve_management(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """Every node the node firewall role runs on: its local network (`names_attachment`'s
    segment), the admin sources and the controller to PVE_MANAGEMENT_PORTS on its address
    there, at the node only: what pve-firewall admits by itself, so the lock says it. Named
    `pve-management-<node>-<source>`; a source inside another's prefixes gets no flow of its own
    (`_uncovered`). A cloud hub's are `_hub_management`'s."""
    from .profile_table import runs_row  # the profile table reads the bindings, they read us

    for host in sorted(site.hosts):
        if CLOUD_HUB in classes_of(site, host) and runs_row(site, host, PROXMOX):
            yield from _hub_management(site, host)
            continue
        rec = names_attachment(site, host) if runs_row(site, host, NODE_FIREWALL) else None
        if rec is None:
            continue
        sources = [Ref("segment", rec.segment)]
        sources += [Ref("group", ADMIN_SOURCES)] if ADMIN_SOURCES in site.groups else []
        sources += [site.info.controller] if site.info.controller is not None else []
        for ref in _uncovered(site, list(dict.fromkeys(sources))):
            yield f"{PVE_MANAGEMENT}-{host}-{ref.name.replace('/', '-')}", dict(
                source=ref, target=Ref("segment", rec.segment), origin=PVE_MANAGEMENT,
                hosts=(host,), ports=PVE_MANAGEMENT_PORTS, at=(AT_HOST,),
                description=f"Proxmox admits {ref.name} to its own ports on {host}.")


# The egress flows last, so they follow every declared and derived flow.
CONTRIBUTORS: list[Contributor] = [_clients, _gateway_echo, _scrapes, _callers, _proxies, _idp,
                                   _approvals, _zones, _signer, shares, jumps, syslogs, directories,
                                   licenses, forwards, publications, listeners, _cluster,
                                   _pve_management, _mail, _egress]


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
def kind_mode(site: Site, kind: str) -> str:
    """The mode of a kind: site.yml `policy kinds`, else `policy mode`, else the kind's
    default (DEFAULT_MODES); dhcp and egress are always auto (FIXED_KINDS)."""
    if kind in FIXED_KINDS:
        return "auto"
    policy = site.info.policy
    return policy.kinds.get(kind) or policy.mode or DEFAULT_MODES[kind]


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
        site.cache["declared-atoms"] = [(f, atoms(site, f)) for f in site.flows]
    return site.cache["declared-atoms"]


def _covers(flow: Flow, derived: Flow) -> bool:
    """A declared allow that may stand in for a derived one when it is broader: at every
    place the derived one renders (a missing place would lose the rule), not after the
    derived flows."""
    return flow.action == "allow" and flow.order != "late" and set(derived.at) <= set(flow.at)


def _twin_of(flow: Flow, derived: Flow) -> bool:
    """A declared allow with a derived flow's effect: its class, no log, its places."""
    return (flow.action == "allow" and flow.order == DERIVED_ORDER and not flow.log
            and flow.at == derived.at)


def _twins(site: Site, derived: list[tuple[Flow, list[Atom]]]
           ) -> dict[str, list[tuple[Flow, Flow, bool]]]:
    """Declared flow -> every (it, a derived flow it lies within, whether they are equal),
    the equal ones first. A command account's caller flow is never a twin: it admits one
    forced command, the declared flow a session (connection reads only the latter)."""
    out = {}
    for flow, mine in _declared_atoms(site):
        found = [(flow, twin, holds(mine, theirs)) for twin, theirs in derived
                 if twin.origin != COMMAND_ORIGIN and _twin_of(flow, twin)
                 and holds(theirs, mine)]
        if found:
            out[flow.name] = sorted(found, key=lambda t: not t[2])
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
    derived = [(f, atoms(site, f)) for f in all_flows(site) if f.origin is not None]
    declared = _declared_atoms(site)
    # Two shares with the same clients derive two equal flows: one declared row equals both.
    equal = {twin.name: flow.name for found in _twins(site, derived).values()
             for flow, twin, same in found if same and twin.origin not in KEPT_ORIGINS}
    off = set(site.implicit_off)
    out = []
    for flow, mine in derived:
        mode = kind_mode(site, flow.origin)
        if flow.name in off:
            out.append(Implicit(flow, mode, OFF))
            continue
        holder = None
        if flow.origin not in KEPT_ORIGINS:
            holder = next((d.name for d, theirs in declared if _covers(d, flow) and holds(
                theirs, mine) and (mode != "auto" or not holds(mine, theirs))),
                equal.get(flow.name))
        if holder is not None:
            out.append(Implicit(flow, mode, COVERED, by=holder))
        elif mode != "auto":
            out.append(Implicit(flow, mode, NOT_APPLIED))
        else:
            block = next((d.name for d, theirs in declared if d.action != "allow"
                          and _sees_all(d, flow) and holds(theirs, mine)), None)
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


def proposed(site: Site) -> list[Proposal]:
    """The rows that would admit every implicit flow not applied (its kind in check or
    manual), by name: the content of policy.proposed.yml. A flow no row can state has none."""
    found = (proposal(site, i.flow) for i in implicit_flows(site) if i.state == NOT_APPLIED
             and i.flow.origin not in KEPT_ORIGINS)
    return sorted((p for p in found if p is not None), key=lambda p: p.name)


def implicit_findings(site: Site) -> list[str]:
    """The check findings of the policy modes: an appliance's WireGuard listener no service
    states (`relations.unlistened`); an implicit_off name no derived flow carries;
    an accepted row (`explicit-<name>`) whose implicit flow is gone; a declared allow within
    an applied derived flow; a declared block that holds all of an applied one; per relation
    without a flow in check, per kind in manual."""
    found = implicit_flows(site)
    names = {i.flow.name for i in found}
    out = unlistened(site)
    out += [f"policy.yml implicit_off: {name} names no implicit flow; nothing is off"
           for name in site.implicit_off if name not in names]
    out += [f"policy: flow {f.name} stands for implicit {f.name[len(ROW_PREFIX):]}, which "
            f"the model no longer derives; delete it" for f in site.flows
            if f.name.startswith(ROW_PREFIX) and f.name[len(ROW_PREFIX):] not in names]
    derived = [(i.flow, atoms(site, i.flow)) for i in found
               if i.mode == "auto" and i.state != OFF]
    from .holders import deletion_effect, effect_text  # holders re-derives through here

    for (flow, twin, same), *_ in _twins(site, derived).values():
        verb = "equals" if same else "lies within"
        out.append(f"policy: flow {flow.name} {verb} implicit {twin.name} ({twin.origin}); "
                   + effect_text(flow.name, deletion_effect(site, flow.name)))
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
        row = None if i.flow.origin in KEPT_ORIGINS else proposal(site, i.flow)
        out.append(f"policy: kind {i.flow.origin} is check, implicit {i.flow.name} is not "
                   "applied; " + (f"the row that admits it: {row.text}" + (
                       f" (wider than it, also admits {', '.join(row.wider)})"
                       if row.wider else "") if row else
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
