"""What deleting a declared allow changes in what the rendered rules admit.

A declared allow that holds an implicit flow takes its place (`derived.implicit_flows`), and
one that lies within an implicit flow is a twin finding. Whether deleting the row changes
what is admitted is not read off the atoms: an implicit flow the row stood in for renders
again, narrower or wider than the row, and a place renders an implicit flow differently
than a declared one (nothing derived renders from behind a tunnel peer), and some
admissions follow who a flow's source names, not what it admits (a node tunnel takes the
flows whose source names its segment: a flow from `any` feeds none). So the site is
re-derived without the row, and every rendered admission a flow feeds is compared:

- every host on which a role writes the firewall (`masquerade.host_rules`, sources as they
  arrive; the lock's `host` lines);
- every appliance that gateways a segment: its rule set and its tunnel source NAT (the
  lock's `router` and `snat` lines);
- every forward's DNAT rows (`policy.nat`; an Incus host's limit chain, the appliance's
  forward and the lock's `dnat` lines read them), whose sources arrive through that NAT;
- each estate's node tunnel destinations (`cloud.node_tunnel`), the booked nodes' routes;
- each hub's forward chain (`bindings.hub_forward_paths`).

Read off the flows and compared nowhere, since nothing enforces them as an admission: the
controller's connection paths, the profile and binding switches that ask whether a port is
reached, the findings, the handbook, the Aerleon export (the host and appliance rule sets in
declared terms; on a host no role firewalls nothing applies it) and a cloud provider's
ingress rules (no driver reads them).
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, replace

from .derived import COVERED, implicit_flows, rendered_flows
from .entities import Site
from .relations import Atom, within

# Memoised views that read no flow: kept on the re-derived site, so the derived flows' atoms
# are not computed twice.
_PURE = frozenset({"addresses", "names"})
_PURE_FNS = ("fundament_model.destinations.", "fundament_model.query.",
             "fundament_model.resolve.")
NARROWS, WIDENS = "narrows", "widens"


@dataclass(frozen=True)
class Effect:
    """What deleting the declared flow does: per place (`host <name>`, `appliance <name>`,
    `the DNAT of <host>`) whether what it admits narrows or widens, and the implicit flows
    that render in the row's place (name, kind)."""
    places: tuple[tuple[str, str], ...]
    takers: tuple[tuple[str, str], ...]
    nat: tuple[tuple[str, str], ...] = ()  # (appliance, change) of its tunnel source NAT
    # (place, change, items) of an admission that is a list: an estate's node tunnel (its
    # destinations), a hub's forward chain (its paths); `items` what it loses or gains.
    routes: tuple[tuple[str, str, tuple[str, ...]], ...] = ()

    @property
    def loses(self) -> bool:
        """Deleting the row narrows some admission."""
        return NARROWS in {c for _, c in (*self.places, *self.nat)} | {
            c for _, c, _ in self.routes}


def _keeps(key) -> bool:
    if isinstance(key, str):
        return key in _PURE
    return isinstance(key, tuple) and bool(key) and isinstance(key[0], str) \
        and key[0].startswith(_PURE_FNS)


def without(site: Site, name: str) -> Site:
    """The site re-derived without the declared flow `name`; the derived flows keep their
    positions, so the views that read no flow carry over."""
    from .derived import all_flows

    other = replace(site, flows=tuple(f for f in site.flows if f.name != name))
    other.cache.update({k: v for k, v in site.cache.items() if _keeps(k)})
    other.cache["flows"] = tuple(f for f in all_flows(site) if f.name != name)
    return other


def _admitted(rules) -> list[tuple[str | None, Atom]]:
    """(ingress interface, atom) of each allow rule; no interface matches on every one."""
    out = []
    for r in rules:
        if r.action != "allow":
            continue
        what = str((r.exclude, r.fqdn, r.portal, r.broadcast, r.outbound))
        anywhere = "0.0.0.0/0" if r.family == 4 else "::/0"
        for s in r.sources or (anywhere,):
            for d in r.destinations or (anywhere,):
                out.append((r.interface, (ipaddress.ip_network(s), (what, ipaddress.ip_network(d)),
                                          r.proto, r.ports, r.icmp_types)))
    return out


def _inside(item: tuple[str | None, Atom], others: list[tuple[str | None, Atom]]) -> bool:
    iface, atom = item
    return within(atom, [a for i, a in others if i is None or i == iface])


def _compare(before, after) -> set[str]:
    old, new = _admitted(before), _admitted(after)
    gone, came = set(old) - set(new), set(new) - set(old)
    out = set()
    if any(not _inside(a, new) for a in gone):
        out.add(NARROWS)
    if any(not _inside(a, old) for a in came):
        out.add(WIDENS)
    return out


def _appliances(site: Site) -> list[str]:
    from .policy import routed_segments
    from .resolve import router, site_addresses

    addrs = site_addresses(site)
    return sorted({router(site, addrs, s).owner for s in routed_segments(site)})


def deletion_effect(site: Site, name: str) -> Effect:
    """What deleting the declared flow `name` changes in what the rendered rules admit."""
    from .firewalls import firewall_role
    from .masquerade import host_rules, tunnel_sources
    from .policy import flows_between_segments, flows_to

    flow = next(f for f in site.flows if f.name == name)
    other = without(site, name)
    taking = [i.flow for i in implicit_flows(site) if i.state == COVERED and i.by == name]
    takers = tuple((f.name, f.origin) for f in taking)
    rendered = tuple(f for f in rendered_flows(other) if f.name in dict(takers))
    places = []
    for host in sorted(site.hosts):
        if site.hosts[host].kind == "appliance" or firewall_role(site, host) is None:
            continue
        if not flows_to(site, host, (flow,)) and not flows_to(other, host, rendered):
            continue
        for change in sorted(_compare(host_rules(site, host), host_rules(other, host))):
            places.append((f"host {host}", change))
    nat = []
    for box in _appliances(site):
        for change in sorted(_compare(flows_between_segments(site, own=box),
                                      flows_between_segments(other, own=box))):
            places.append((f"appliance {box}", change))
        nat += [(box, change) for change in sorted(_nat_change(
            tunnel_sources(site, box), tunnel_sources(other, box)))]
    for host in sorted({f.via for s in site.services.values() for f in s.forwards}):
        for change in sorted(_dnat_change(_dnats(site, host), _dnats(other, host))):
            places.append((f"the DNAT of {host}", change))
    return Effect(tuple(places), takers, tuple(nat), _routes(site, other))


def _dnats(site: Site, host: str) -> dict[tuple, frozenset]:
    """(service, segment, protocol, port) -> the prefixes each DNAT row of the host takes;
    from anywhere as 0.0.0.0/0."""
    from .policy import nat

    return {(n.service, n.segment, n.proto, n.port): frozenset(
        ipaddress.ip_network(s) for s in n.sources or ("0.0.0.0/0",))
        for n in nat(site, host) if n.kind == "dnat"}


def _dnat_change(before, after) -> set[str]:
    def lost(old, new) -> bool:
        return any(not any(s.subnet_of(t) for t in new.get(key, ()))
                   for key, nets in old.items() for s in nets)

    return {c for c, hit in ((NARROWS, lost(before, after)), (WIDENS, lost(after, before)))
            if hit}


def _routes(site: Site, other: Site) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """What each estate's node tunnel and each hub's forward chain lose or gain."""
    from .bindings import hub_forward_paths
    from .cloud import node_tunnel
    from .firewalls import HUB_WRITER, firewall_role

    def paths(found) -> set[str]:
        return {f"path {s} to {row['dest']}" for row in found for s in row["from"]}

    pairs = [(f"the node tunnel of estate {e}", set(node_tunnel(site, e).destinations),
              set(node_tunnel(other, e).destinations)) for e in sorted(site.cloud.estates)]
    pairs += [(f"the forward chain of hub {h}", paths(hub_forward_paths(site, h)),
               paths(hub_forward_paths(other, h)))
              for h in sorted(site.hosts) if firewall_role(site, h) == HUB_WRITER]
    return tuple((place, change, tuple(sorted(items)))
                 for place, old, new in pairs
                 for change, items in ((NARROWS, old - new), (WIDENS, new - old)) if items)


def _nat_change(before, after) -> set[str]:
    """Whether the tunnel source NAT translates less or more: a row (tunnel, source,
    destination) no row of the other side holds."""
    def rows(found):
        return {(key, ipaddress.ip_network(s), ipaddress.ip_network(d))
                for _, key, s, d in found}

    def held(row, others) -> bool:
        key, s, d = row
        return any(k == key and s.subnet_of(t) and d.subnet_of(u) for k, t, u in others)

    old, new = rows(before), rows(after)
    out = set()
    if any(not held(r, new) for r in old - new):
        out.add(NARROWS)
    if any(not held(r, old) for r in new - old):
        out.add(WIDENS)
    return out


def _and(items: list[str]) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} and {items[-1]}"


def _parts(effect: Effect) -> list[str]:
    parts = []
    for change in (NARROWS, WIDENS):
        where = [p for p, c in effect.places if c == change]
        if where:
            parts.append(f"{change} what {_and(where)} admit{'s' if len(where) == 1 else ''}")
        boxes = [b for b, c in effect.nat if c == change]
        if boxes:
            parts.append(f"{change} the tunnel source NAT of appliance {_and(boxes)}")
        verb, way = ("takes", "out of") if change == NARROWS else ("adds", "to")
        parts += [f"{verb} {', '.join(items)} {way} {place}"
                  for place, c, items in effect.routes if c == change]
    return parts


def effect_text(name: str, effect: Effect) -> str:
    """The clause a finding ends in: nothing admitted changes; or, where deleting the row
    loses an admission, to keep it and what it would lose; or what it would only widen. Each
    with the implicit flows that render in its place."""
    parts = _parts(effect)
    if not parts:
        return f"delete {name}; that changes nothing admitted"
    text = " and ".join(parts)
    if effect.takers:
        text += ", as implicit " + _and([f"{n} ({k})" for n, k in effect.takers]) + \
            " renders in its place"
    if effect.loses:
        return f"keep {name}: deleting it {text}"
    return f"deleting {name} {text}; keep {name} if that is not meant"


@dataclass(frozen=True)
class Held:
    """A declared allow that holds implicit flows, so they render nowhere (`implicit_flows`
    state covered), and what deleting it would change (`deletion_effect`)."""
    row: str
    held: tuple[tuple[str, str], ...]  # (implicit flow, kind)
    effect: Effect

    def places(self, change: str) -> list[str]:
        """Where the implicit flows alone would admit less (NARROWS) or more (WIDENS)."""
        return [p for p, c in self.effect.places if c == change] + [
            f"the tunnel source NAT of appliance {b}" for b, c in self.effect.nat if c == change
        ] + [f"{place} ({', '.join(items)})" for place, c, items in self.effect.routes
             if c == change]

    @property
    def text(self) -> str:
        held = _and([f"{n} ({k})" for n, k in self.held])
        less, more = self.places(NARROWS), self.places(WIDENS)
        head = f"flow {self.row} holds implicit {held}; without {self.row}"
        if not less and not more:
            return f"{head} nothing admitted changes"
        return f"{head} " + " and ".join(([f"less is admitted at {_and(less)}"] if less else [])
                                         + ([f"more at {_and(more)}"] if more else []))


def held_rows(site: Site) -> list[Held]:
    """Each declared allow that holds one or more implicit flows, by name: a deliberate wide
    row takes their place silently by rule, so this is information, never a finding."""
    by: dict[str, list[tuple[str, str]]] = {}
    for i in implicit_flows(site):
        if i.state == COVERED and i.by is not None:
            by.setdefault(i.by, []).append((i.flow.name, i.flow.origin))
    return [Held(row, tuple(held), deletion_effect(site, row)) for row, held in sorted(by.items())]
