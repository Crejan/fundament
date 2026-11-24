"""Relations: what an implicit flow admits, whether a declared row holds it, and the row
that would state it.

A flow's effect is a list of atoms, the same destinations the rule layer renders. The cover
helper `holds` says whether one flow's atoms lie within another's: the derived flows'
coverage, the twin finding and the forward finding read it. `proposal` is the one text of the
policy.yml row that admits an implicit flow: the check finding prints it and `fundament
flows` writes it to policy.proposed.yml, which the loader never reads. `share` and `jump`
are relations other files state (a share's clients, a guest's parent), derived here.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass

from .destinations import destinations
from .entities import CLASS_INTERFACE, ICMP_FAMILY, INTERNET, Flow, PortRange, Ref, Site
from .errors import ModelError
from .query import endpoint_segments, ssh_service
from .resolve import Address, host_addresses
from .sources import Network, ref_sources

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
    both hold to the guest's ssh endpoint there, the hop `guests.connection` takes."""
    from .guests import controller_segments  # guests reads the rendered flows

    reached = controller_segments(site)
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
    the narrowing that changes what it admits and drops the rest."""
    if flow.ports or flow.target.kind not in ("service", "segment", "internet"):
        return None
    mine = atoms(site, flow)
    narrowing = {k: getattr(flow, k) for k in NARROWING} if flow.target.kind == "service" \
        else {}

    def stated_as(narrow: dict) -> Flow:
        return Flow(ROW_PREFIX + flow.name, flow.source, flow.target, "allow", False,
                    flow.order, flow.position, flow.description, **narrow)

    def extra(f: Flow) -> list[Atom]:
        return [a for a in atoms(site, f) if not within(a, mine)]

    for key in NARROWING:
        if narrowing.get(key) is not None and not extra(
                stated_as({**narrowing, key: None})):
            narrowing[key] = None
    stated = stated_as(narrowing)
    row = (f"{{from: {ref_text(flow.source)}, to: {_target_text(stated)}, action: allow"
           + (f", description: {json.dumps(flow.description)}" if flow.description else "")
           + "}")
    return Proposal(stated.name, flow, row,
                    tuple(dict.fromkeys(map(_dest_text, extra(stated)))))
