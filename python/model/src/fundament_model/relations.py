"""Relations: what an implicit flow admits, whether a declared row holds it, and the row
that would state it.

A flow's effect is a list of atoms, the same destinations the rule layer renders. The cover
helper `holds` says whether one flow's atoms lie within another's: the derived flows'
coverage, the twin finding and the forward finding read it. `proposal` is the one text of the
policy.yml row that admits an implicit flow: the check finding prints it and `fundament
flows` writes it to policy.proposed.yml, which the loader never reads. The relations other
files state are derived here: a share's clients, a guest's parent, the syslog clients, the
realm's members, a DCV seat's license, a forward's `from`, a public self-publication and an
appliance's listener.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass

from .destinations import destinations, flow_sources
from .entities import (
    ANY,
    AT_HOST,
    CLASS_INTERFACE,
    FLOW_PLACES,
    ICMP_FAMILY,
    INTERNET,
    Flow,
    FlowPort,
    PortRange,
    Ref,
    Site,
)
from .errors import ModelError
from .query import endpoint_segments, hosts_with_class, providers, services_on, ssh_service
from .resolve import Address, host_addresses
from .sources import Network, leaves

# The file `fundament flows --apply` writes beside policy.yml: the rows that would admit what
# is not applied. Named in the loader's layout, never read.
PROPOSED_FILE = "policy.proposed.yml"
# A proposed row's name: the implicit flow's, prefixed, since a declared flow may not carry
# a derived name (derived.check_derived) and a kind set back to auto then makes it a twin
# finding, not a load refusal.
ROW_PREFIX = "explicit-"

# One piece of what a flow admits, in one family: a source prefix, a destination, a
# protocol, its ports and its ICMP types (empty: all). A destination is a kind and a
# prefix: `net` an address or a segment's prefix, `internet` every address outside the
# site's prefixes, `interface:<host>/<name>` an interface without an address.
Atom = tuple[Network, tuple[str, Network], str, PortRange | None, tuple[str, ...]]


def atoms(site: Site, flow: Flow) -> list[Atom]:
    """The flow's effective rules as atoms; a group alias and its members give the same."""
    try:
        sources = [s.network for s in flow_sources(site, flow)]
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


def within(atom: Atom, others: list[Atom]) -> bool:
    net, (kind, dest), proto, ports, types = atom
    return any(kind == k and dest.subnet_of(d) and net.subnet_of(n)
               and (p == "any" or (p == proto and (not t or (types and set(types) <= set(t)))))
               and (r is None or (ports is not None and r.first <= ports.first
                                  and ports.last <= r.last))
               for n, (k, d), p, r, t in others if n.version == net.version)


def holds(theirs: list[Atom], mine: list[Atom]) -> bool:
    """The cover helper: every atom of `mine` lies within `theirs` (equal or broader, source
    and destination, protocol and ports)."""
    return bool(mine) and all(within(a, theirs) for a in mine)


# --- the relations other files state ------------------------------------------------------

def shares(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A share's clients to the service that exports it, on its provider; shares with the
    same clients on one service are one flow, named after the first."""
    found: dict[tuple[Ref, str], list[str]] = {}
    for share in site.storage.shares.values():
        svc = site.services.get(share.service)
        if svc is not None and svc.provider_host is not None:
            found.setdefault((share.clients, svc.name), []).append(share.name)
    for (clients, svc), names in found.items():
        server = site.services[svc].provider_host
        yield f"share-{names[0]}", dict(
            source=clients, target=Ref("service", svc), origin="share", hosts=(server,),
            description=f"The clients of {', '.join(names)} mount from {server}.")


def jumps(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A guest the controller's path does not route to: its parent's address on a segment
    both hold to the guest's ssh endpoint there, the hop `guests.connection` takes. And a
    spoke behind the gateway of the controller's pool: the gateway's address on their tunnel
    segment, the hop a run takes while the gateway's responder is down (`guests.spoke_of`)."""
    from .guests import controller_segments, spoke_of  # guests reads the rendered flows

    reached = controller_segments(site)
    for host in site.hosts.values():
        if (found := spoke_of(site, host.name, addresses)) is not None:
            gateway, seg = found
            yield f"jump-{gateway}-{host.name}", dict(
                source=Ref("address", f"{gateway}/{seg}"),
                target=Ref("service", ssh_service(site, host.name)),
                origin="jump", hosts=(host.name,), endpoints=("ssh",), segments=(seg,),
                description=f"The controller reaches {host.name} by ssh through {gateway} while "
                            f"{gateway}'s responder is down.")
    for host in site.hosts.values():
        if host.placement is None or host.login is not None:
            continue
        own = host_addresses(addresses, host.name)
        svc = ssh_service(site, host.name)
        if not own or svc is None or {a.segment for a in own} & reached:
            continue
        parent = host.placement.parent
        ep = next(e for e in site.services[svc].endpoints if e.name == "ssh")
        segs = endpoint_segments(addresses, ep, host.name)
        carrier = {a.segment for a in host_addresses(addresses, parent)}
        seg = next((a.segment for a in own if a.segment in carrier and a.segment in segs),
                   None)
        if seg is None:
            continue
        yield f"jump-{parent}-{host.name}", dict(
            source=Ref("address", f"{parent}/{seg}"), target=Ref("service", svc),
            origin="jump", hosts=(host.name,), endpoints=("ssh",), segments=(seg,),
            description=f"The controller reaches {host.name} by ssh through {parent}.")


SYSLOG_TYPE = "syslog"
SYSLOG_CLIENT_ROLE = "fundament.observability.syslog_client"
# The sink's endpoint per transport; with `pull` the sink fetches (a command account's flow).
SYSLOG_ENDPOINTS = {"plain-tcp": "plain"}
DCV_TYPE, DCV_LICENSE_TYPE = "dcv", "dcv-license"
LISTENER_TYPES = ("wireguard", "ikev2")  # the appliance's own listeners on an uplink
FORWARD_INTERNET = "forward-internet"  # a forward from `any` or a foreign row


def _widest(site: Site, classes: list[str]) -> list[str]:
    """The classes whose hosts no other class of the list holds as well (equal sets: the
    first by name), so one flow per distinct client set."""
    found = {c: set(hosts_with_class(site, c)) for c in classes}
    return [c for c in sorted(found) if found[c] and not any(
        d != c and (found[c] < found[d] or (found[c] == found[d] and d < c)) for d in found)]


def role_classes(site: Site, role: str) -> list[str]:
    """The classes whose profiles run the role: where its clients are, as a flow source."""
    cat = site.catalogue
    profiles = {p for p, rows in cat.profiles.items() if any(r.role == role for r in rows)}
    return _widest(site, [c for c, spec in cat.classes.items() if profiles & {
        *spec.profiles, *(p for ps in spec.os_profiles.values() for p in ps)}])


def syslogs(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """The hosts that run the syslog client, by their class, to the sink they deliver to (the
    first syslog service with a provider, as the client's binding reads it) on the endpoint
    of its transport."""
    sink = next((s for s in site.services.values()
                 if s.type == SYSLOG_TYPE and providers(site, s.name)), None)
    endpoint = SYSLOG_ENDPOINTS.get(sink.params.get("transport")) if sink else None
    if sink is None or endpoint is None:
        return
    server = providers(site, sink.name)[0]
    for cls in role_classes(site, SYSLOG_CLIENT_ROLE):
        yield f"syslog-{sink.name}-{cls}", dict(
            source=Ref("class", cls), target=Ref("service", sink.name), origin="syslog",
            hosts=(server,), endpoints=(endpoint,),
            description=f"The {cls} hosts deliver their logs to {sink.name}.")


def directories(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """The realm's members, by their class (`realm: true`), to each directory service on the
    endpoints its type names for clients (`client_endpoints`; none named: every one)."""
    from .people import directory_services, without_directory_client
    cat = site.catalogue
    members = _widest(site, [c for c, spec in cat.classes.items() if spec.realm])
    sources: dict[str, Ref] = {}
    for cls in members:
        hosts = hosts_with_class(site, cls)
        joined = [h for h in hosts if not without_directory_client(site, h)]
        if len(joined) == len(hosts):
            sources[cls] = Ref("class", cls)
        else:  # a class source would open the directory to a host without the client
            sources |= {h: Ref("host", h) for h in joined}
    for svc in directory_services(site):
        endpoints = cat.service_types[site.services[svc].type].client_endpoints
        for name, source in sources.items():
            yield f"directory-{svc}-{name}", dict(
                source=source, target=Ref("service", svc), origin="directory",
                hosts=tuple(providers(site, svc)), endpoints=endpoints,
                description=f"The realm members of {name} reach the directory {svc}.")


def licenses(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A DCV seat's providers (its class or host) to the license service it names."""
    seen: set[str] = set()
    for svc in site.services.values():
        name = svc.params.get("license") if svc.type == DCV_TYPE else None
        lic = site.services.get(name) if name else None
        if lic is None or lic.type != DCV_LICENSE_TYPE or not providers(site, lic.name):
            continue  # refused by the seat's binding
        source = Ref("host", svc.provider_host) if svc.provider_host is not None \
            else Ref("class", svc.provider_class)
        flow = f"license-{lic.name}-{source.name}"
        if flow in seen:
            continue
        seen.add(flow)
        yield flow, dict(
            source=source, target=Ref("service", lic.name), origin="license",
            hosts=tuple(providers(site, lic.name)),
            description=f"The DCV seats of {source.name} check out from {lic.name}.")


def from_outside(site: Site, source: Ref) -> bool:
    """A source that holds `any` or a foreign row: what comes from beyond the site."""
    return any(leaf == Ref("group", ANY) or leaf.kind == "foreign"
               for leaf in leaves(site, source))


def forwards(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A forward's `from` to the service it publishes, on the forwarded endpoints of its
    provider; one flow per service and source, a forward from a list giving one per entry.
    Through an appliance it renders on the provider's firewall alone, since the appliance's
    forward passes it; an appliance's own port remap has no firewall to open. A forward
    whose `from` holds `any` or a foreign row is `forward-internet` as a whole, every entry
    of its list included; else `forward`."""
    found: dict[tuple[str, Ref, tuple[str, ...], str], list[str]] = {}
    for svc in site.services.values():
        provider = site.hosts.get(svc.provider_host or "")
        if provider is None or provider.kind == "appliance":
            continue  # no provider: refused by the forward check
        for fwd in svc.forwards:
            at = (AT_HOST,) if site.hosts[fwd.via].kind == "appliance" else FLOW_PLACES
            outside = any(from_outside(site, s) for s in fwd.sources)
            kind = FORWARD_INTERNET if outside else "forward"
            for source in fwd.sources:
                found.setdefault((svc.name, source, at, kind), []).append(fwd.endpoint)
    names: set[str] = set()
    for (svc, source, at, kind), endpoints in found.items():
        name = f"forward-{svc}-{source.name}"
        name = f"{name}-{'-'.join(at)}" if name in names else name
        names.add(name)
        yield name, dict(
            source=source, target=Ref("service", svc), origin=kind,
            hosts=(site.services[svc].provider_host,), endpoints=tuple(dict.fromkeys(endpoints)),
            at=at, description=f"The forward of {svc} admits {source.name}.")


def publications(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """A service that publishes itself (`via: self`, no `listen`) under a public name of its
    provider: the internet to the published endpoint, on that host's firewall alone (its
    public address may be its provider's, never crossing the appliance). A publication
    through a proxy on a port of its own: each source its `auth: network` names to the
    proxy's `listen` address on that port, one flow per source."""
    for svc in site.services.values():
        for n, pub in enumerate(p for p in svc.publish if p.via == "self" and p.listen is None):
            hosts = tuple(h for h in providers(site, svc.name) if any(
                extra.public and not extra.retired and extra.name in pub.names
                for extra in site.hosts[h].names))
            if hosts:
                yield f"publication-{svc.name}" + (f"-{n}" if n else ""), dict(
                    source=Ref("group", ANY), target=Ref("service", svc.name),
                    origin="publication", hosts=hosts, endpoints=(pub.endpoint or "http",),
                    at=(AT_HOST,),
                    description=f"{svc.name} is public under {pub.names[0]}.")
        for pub in svc.publish:
            proxy = site.services.get(pub.via)
            if pub.port is None or proxy is None or proxy.provider_host is None or (
                    pub.listen is None or pub.auth[0] != "network"):
                continue  # refused at load
            auth = pub.auth[1]
            for source in (*(Ref("segment", s) for s in auth.segments),
                           *(Ref("foreign", f) for f in auth.foreign),
                           *(Ref("mesh", m) for m in auth.mesh)):
                yield f"publication-{svc.name}-{pub.names[0]}-{source.name}", dict(
                    source=source, target=Ref("segment", pub.listen), origin="publication",
                    hosts=(proxy.provider_host,),
                    ports=(FlowPort("tcp", PortRange(pub.port, pub.port)),),
                    description=f"{source.name} reaches {pub.names[0]} on port {pub.port}.")


def listeners(site: Site, addresses: list[Address]) -> Iterator[tuple[str, dict]]:
    """The internet to an appliance's IKEv2 or WireGuard listener service."""
    for svc in site.services.values():
        if svc.type in LISTENER_TYPES and providers(site, svc.name):
            yield f"listener-{svc.name}", dict(
                source=Ref("group", ANY), target=Ref("service", svc.name),
                origin="listener", description=f"The internet reaches {svc.name}.")


def unlistened(site: Site) -> list[str]:
    """The check findings of an appliance's WireGuard interface with a listen port and no
    `wireguard` service on the appliance: no listener flow can state it."""
    out = []
    for host in sorted((h for h in site.hosts.values() if h.kind == "appliance"),
                       key=lambda h: h.name):
        if any(site.services[s].type == "wireguard" for s in services_on(site, host.name)):
            continue
        out += [f"host {host.name}: interface {i.name} listens on udp {i.listen_port} and no "
                f"service of type wireguard runs on {host.name}; no listener flow states it "
                "until one does" for i in host.interfaces or ()
                if i.type == "wireguard" and i.listen_port]
    return out


# --- the row that states an implicit flow ---------------------------------------------------

def ref_text(ref: Ref) -> str:
    """A flow end in policy.yml's grammar."""
    if ref.kind == "group":
        return ref.name
    if ref.kind == "internet":
        return INTERNET
    if ref.kind == "interface":
        host, _, name = ref.name.partition("/")
        return f"{{interface: {{host: {host}, name: {name}}}}}"
    if ref.kind == "address":
        host, _, seg = ref.name.partition("/")
        return f"{{host: {host}, segment: {seg}}}"
    if ref.kind == CLASS_INTERFACE:
        cls, _, role = ref.name.partition("/")
        return f"{{interface: {{class: {cls}, role: {role}}}}}"
    return f"{{{ref.kind}: {ref.name}}}"


@dataclass(frozen=True)
class Proposal:
    """The policy.yml row that admits an implicit flow. `wider`: what the row admits beyond
    the flow; empty where the row says exactly the flow."""
    name: str
    flow: Flow
    row: str  # the flow mapping, YAML flow style
    wider: tuple[str, ...]

    @property
    def text(self) -> str:
        return f"{self.name}: {self.row}"

    @property
    def comment(self) -> str:
        out = f"implicit {self.flow.name} ({self.flow.origin})"
        if self.wider:
            out += f"; wider than it, also admits {', '.join(self.wider)}"
        return out


def _dest_text(atom: Atom) -> str:
    _, (_, dest), proto, ports, types = atom
    what = proto if ports is None else f"{proto}/{ports}"
    return f"{dest} {what}" + (f" {','.join(types)}" if types else "")


NARROWING = ("hosts", "endpoints", "segments")


def _target_text(flow: Flow) -> str:
    """The target with the narrowing a service carries: `{service, hosts, endpoints,
    segments}`."""
    keys = [k for k in NARROWING if getattr(flow, k) is not None]
    if flow.target.kind != "service" or not keys:
        return ref_text(flow.target)
    return "{" + ", ".join([f"service: {flow.target.name}"] + [
        f"{k}: [{', '.join(getattr(flow, k))}]" for k in keys]) + "}"


def proposal(site: Site, flow: Flow) -> Proposal | None:
    """The row for a derived flow; None where its rules hold more than any row can state
    (ports on a segment: the gateway echo; the DHCP broadcast). A flow to a service keeps
    the narrowing that changes what it admits and drops the rest; one kept to a place says
    `at`."""
    if flow.ports or flow.target.kind not in ("service", "segment", "internet"):
        return None
    mine = atoms(site, flow)
    narrowing = {k: getattr(flow, k) for k in NARROWING} if flow.target.kind == "service" \
        else {}

    def stated_as(narrow: dict) -> Flow:
        return Flow(ROW_PREFIX + flow.name, flow.source, flow.target, "allow", False,
                    flow.order, flow.position, flow.description, at=flow.at, **narrow)

    def extra(f: Flow) -> list[Atom]:
        return [a for a in atoms(site, f) if not within(a, mine)]

    for key in NARROWING:
        if narrowing.get(key) is not None and not extra(
                stated_as({**narrowing, key: None})):
            narrowing[key] = None
    stated = stated_as(narrowing)
    row = (f"{{from: {ref_text(flow.source)}, to: {_target_text(stated)}, action: allow"
           + (f", at: [{', '.join(flow.at)}]" if flow.at != FLOW_PLACES else "")
           + (f", description: {json.dumps(flow.description)}" if flow.description else "")
           + "}")
    return Proposal(stated.name, flow, row,
                    tuple(dict.fromkeys(map(_dest_text, extra(stated)))))
