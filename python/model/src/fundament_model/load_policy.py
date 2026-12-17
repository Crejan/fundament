"""policy.yml: source groups and flows, and the segment attributes rules read."""

from __future__ import annotations

from typing import Any

from ._check import NAME, Check
from ._parse import check_ref, named, prefix_of, ref_of, table
from .derived import FIXED_KINDS, KINDS, MODES, check_derived, derive_flows
from .destinations import destinations
from .entities import (
    ACTIONS,
    ADMIN_SOURCES,
    ANY,
    AT_HOST,
    AT_ROUTER,
    CLASS_INTERFACE,
    FENCED,
    FLOW_PLACES,
    ORDERS,
    SITE_CALLERS,
    Flow,
    FlowPort,
    Foreign,
    PolicyModes,
    Ref,
    Site,
    SourceGroup,
)
from .errors import ModelError
from .policy import outbound
from .query import providers
from .relations import NARROWING
from .resolve import Address, router
from .sources import leaves, ref_sources


def policy_of(c: Check, data: Any) -> tuple[dict[str, SourceGroup], tuple[Flow, ...],
                                            dict[str, Ref]]:
    groups: dict[str, SourceGroup] = {}
    flows: list[Flow] = []
    callers: dict[str, Ref] = {}
    if data is None:
        return groups, (), callers
    if not c.mapping(data, "policy.yml", (), ("groups", "flows", "command_callers", "foreign",
                                                   "implicit_off")):
        return groups, (), callers
    for name, raw in table(c, data, "groups", "policy.yml"):
        where = f"source group {name}"
        if name in (ANY, SITE_CALLERS):
            c.add(f"{where}: {name} is reserved")
            continue
        if named(c, name, where) and c.mapping(raw, where, (),
                                               ("segments", "hosts", "groups", "note")):
            groups[name] = SourceGroup(name, c.names(raw, "segments", where),
                                       c.names(raw, "hosts", where), c.names(raw, "groups", where),
                                       c.text(raw, "note", where, default=None))
    for position, (name, raw) in enumerate(table(c, data, "flows", "policy.yml")):
        where = f"flow {name}"
        if not named(c, name, where) or not c.mapping(
                raw, where, ("from", "to", "action"),
                ("log", "order", "description", "category", "at", "ports", "note")):
            continue
        source = ref_of(c, raw["from"], f"{where} from",
                        ("group", "segment", "host", "address", "class", "foreign", "mesh",
                         "portal"))
        to, narrowing = _narrowing(c, raw["to"], f"{where} to")
        target = ref_of(c, to, f"{where} to",
                        ("service", "segment", "class", "internet", "interface", "foreign",
                         "multicast", "fqdn"))
        action = c.text(raw, "action", where, choices=ACTIONS)
        order = c.text(raw, "order", where, default="normal", choices=ORDERS)
        if source and target and action and order:
            flows.append(Flow(name, source, target, action, c.flag(raw, "log", where), order,
                              position, c.text(raw, "description", where, default=None),
                              c.text(raw, "category", where, default=None, pattern=NAME),
                              at=_places(c, raw, where, source),
                              ports=_flow_ports(c, raw, target, where),
                              note=c.text(raw, "note", where, default=None), **narrowing))
            if source.kind == "foreign" and target.kind == "foreign":
                c.add(f"{where}: from a foreign row to a foreign row crosses nothing of the site")
            if flows[-1].at == (AT_HOST,) and target.kind in ("foreign", "multicast", "fqdn"):
                c.add(f"{where}: at host, but no host's firewall sees traffic toward "
                      f"{target.name}; it renders nowhere")
    for name, raw in table(c, data, "command_callers", "policy.yml"):
        ref = ref_of(c, raw, f"policy.yml command_callers {name}", ("group", "segment"))
        if ref is not None:
            callers[name] = ref
    return groups, tuple(flows), callers


def _narrowing(c: Check, to: Any, where: str) -> tuple[Any, dict[str, tuple[str, ...]]]:
    """`to: {service, hosts?, endpoints?, segments?}`: a service narrowed to some of its
    providers, endpoints and the segments it is reached on, as a derived flow's target is."""
    if not (isinstance(to, dict) and "service" in to and set(to) & set(NARROWING)):
        return to, {}
    if not c.mapping(to, where, ("service",), NARROWING):
        return {"service": to["service"]}, {}
    out = {key: c.names(to, key, where) for key in NARROWING if key in to}
    for key, names in out.items():
        if not names:
            c.add(f"{where}: {key} is empty and admits nothing; leave it out to admit all")
    return {"service": to["service"]}, out


def _places(c: Check, raw: dict, where: str, source: Ref | None) -> tuple[str, ...]:
    """`at`, where the flow renders; by default on both the router and the hosts. A
    portal's signed-in clients are a table of the appliance: router only."""
    portal = source is not None and source.kind == "portal"
    if "at" not in raw:
        return (AT_ROUTER,) if portal else FLOW_PLACES
    places = c.names(raw, "at", where)
    bad = [p for p in places if p not in FLOW_PLACES]
    if bad or not places:
        c.add(f"{where}: at is a list of {' and '.join(FLOW_PLACES)}, not {list(places)}")
        return FLOW_PLACES
    if portal and AT_HOST in places:
        c.add(f"{where}: from a portal renders at the router only; no host's firewall knows "
              "who signed in")
    return tuple(p for p in FLOW_PLACES if p in places)


def _flow_ports(c: Check, raw: dict, target: Ref | None, where: str) -> tuple[FlowPort, ...]:
    """`ports`, a flow to a whole segment, a class, an interface, the internet, a foreign
    row, a multicast group or a host name narrowed; a service has its endpoints for that."""
    if "ports" not in raw:
        return ()
    if target is not None and target.kind not in ("segment", "class", "interface",
                                                  CLASS_INTERFACE, "internet", "foreign",
                                                  "multicast", "fqdn"):
        c.add(f"{where}: ports narrow a flow to a segment, a class, an interface, the "
              f"internet, a foreign row, a multicast group or a host name; a {target.kind} "
              "says its own")
        return ()
    rows = raw["ports"]
    if not isinstance(rows, list) or not rows:
        c.add(f"{where}: ports is a list of {{proto, port?, icmp_types?}}")
        return ()
    out = []
    for n, row in enumerate(rows):
        here = f"{where} ports {n}"
        if not c.mapping(row, here, ("proto",), ("port", "icmp_types")):
            continue
        parsed = c.endpoint(row, here)
        if parsed:
            out.append(FlowPort(*parsed, c.icmp_types(row, parsed[0], here)))
    return tuple(out)


def implicit_off_of(c: Check, data: Any) -> tuple[str, ...]:
    """`implicit_off`, derived flows switched off by name; a list, since YAML reads a bare
    `off` as false. A name no derived flow carries is a finding (`implicit_findings`)."""
    if not isinstance(data, dict):
        return ()
    return c.names(data, "implicit_off", "policy.yml")


def modes_of(c: Check, data: Any, where: str) -> PolicyModes:
    """site.yml `policy`: {mode, kinds: {<kind>: <mode>}}; an absent mode leaves every kind
    not listed at its product default."""
    where = f"{where} policy"
    if data is None or not c.mapping(data, where, (), ("mode", "kinds")):
        return PolicyModes()
    mode = c.text(data, "mode", where, default=None, choices=MODES)
    kinds = data.get("kinds") or {}
    if not isinstance(kinds, dict):
        c.add(f"{where}: kinds is a mapping of kind to mode")
        return PolicyModes(mode)
    out = {}
    for kind, value in kinds.items():
        here = f"{where} kinds {kind}"
        if kind not in KINDS:
            c.add(f"{here}: no such kind; the kinds are {', '.join(KINDS)}")
        elif value not in MODES:
            c.add(f"{here}: mode {value!r} is not one of {', '.join(MODES)}")
        elif kind in FIXED_KINDS and value != "auto":
            c.add(f"{here}: {kind} is always auto: {FIXED_KINDS[kind]}")
        else:
            out[kind] = value
    return PolicyModes(mode, out)


def foreign_of(c: Check, data: Any) -> dict[str, Foreign]:
    """`foreign`, prefixes that are no segment. They may overlap one: a foreign plan
    with the site's own uplink segment cut out of it is the usual case."""
    out: dict[str, Foreign] = {}
    if not isinstance(data, dict):
        return out
    for name, raw in table(c, data, "foreign", "policy.yml"):
        where = f"foreign {name}"
        if not named(c, name, where) or not c.mapping(
                raw, where, (), ("prefix", "prefixes", "description")):
            continue
        if ("prefix" in raw) == ("prefixes" in raw):
            c.add(f"{where}: say prefix or prefixes, one of them")
            continue
        values = [raw["prefix"]] if "prefix" in raw else c.names(raw, "prefixes", where)
        nets = [prefix_of(c, v, where, 6 if ":" in str(v) else 4) for v in values]
        if not nets:
            c.add(f"{where}: prefixes is empty")
        out[name] = Foreign(name, tuple(n for n in nets if n is not None),
                            c.text(raw, "description", where, default=None))
    return out


def validate_policy(c: Check, site: Site) -> None:
    for group in site.groups.values():
        where = f"source group {group.name}"
        for seg in group.segments:
            if seg not in site.segments:
                c.add(f"{where}: no such segment {seg}")
        for host in group.hosts:
            if host not in site.hosts:
                c.add(f"{where}: no such host {host}")
        for member in group.groups:
            if member not in site.groups and member != ANY:
                c.add(f"{where}: no such group {member}")

    def cycle(name: str, stack: tuple[str, ...]) -> None:
        if name in stack:
            c.add(f"source group {stack[0]}: groups form a cycle "
                  f"{' -> '.join((*stack[stack.index(name):], name))}")
            return
        for member in site.groups[name].groups if name in site.groups else ():
            cycle(member, (*stack, name))

    for name in site.groups:
        cycle(name, ())
    for flow in site.flows:
        check_ref(c, site, flow.source, f"flow {flow.name} from")
        parked = site.hosts.get(flow.source.name.partition("/")[0]) \
            if flow.source.kind in ("host", "address") else None
        if parked is not None and parked.parked:
            c.add(f"flow {flow.name} from: {parked.name} is parked; a parked host is no "
                  "flow source")
        before = len(c.problems)
        check_ref(c, site, flow.target, f"flow {flow.name} to")
        if len(c.problems) == before:
            _check_narrowing(c, site, flow)
            _check_host_internet(c, site, flow)
    _controller(c, site)
    for name, ref in site.command_callers.items():
        _inside_admin(c, site, ref, f"policy.yml command_callers {name}")


def _check_host_internet(c: Check, site: Site, flow: Flow) -> None:
    """`at: [host]` toward the internet renders at the outbound rules of a fenced source, so
    some host the flow starts at is fenced."""
    if flow.at != (AT_HOST,) or flow.target.kind != "internet":
        return
    try:
        starts = [leaf.name.partition("/")[0] for leaf in leaves(site, flow.source)
                  if leaf.kind in ("host", "address")]
    except ModelError:
        return  # a group cycle, reported above
    if not any(h in site.hosts and outbound(site, h) == FENCED for h in starts):
        c.add(f"flow {flow.name}: at host toward the internet renders only at a fenced "
              "source's outbound rules; no host it starts at states outbound: fenced")


def _check_narrowing(c: Check, site: Site, flow: Flow) -> None:
    """A narrowed service names its own providers, endpoints and existing segments, and
    still reaches something."""
    if flow.target.kind != "service" or (flow.hosts, flow.endpoints, flow.segments) == (
            None, None, None):
        return
    where = f"flow {flow.name} to"
    svc = site.services[flow.target.name]
    serving = providers(site, svc.name)
    known = [(flow.hosts, serving, f"{svc.name} is not provided on"),
             (flow.endpoints, [e.name for e in svc.endpoints], f"{svc.name} has no endpoint"),
             (flow.segments, list(site.segments), "no such segment")]
    bad = False
    for given, allowed, what in known:
        for name in given or ():
            if name not in allowed:
                c.add(f"{where}: {what} {name}")
                bad = True
    try:
        empty = not bad and not destinations(site, flow)
    except ModelError:
        return  # the address plan's own problem, reported with the others
    if empty:
        c.add(f"{where}: {svc.name} narrowed to hosts, endpoints and segments that meet "
              "nowhere; it admits nothing")


def _controller(c: Check, site: Site) -> None:
    """Declared once while `admin-sources` has members, and inside them."""
    where = f"site {site.info.name} controller"
    admin = site.groups.get(ADMIN_SOURCES)
    ref = site.info.controller
    if ref is None:
        if admin is not None and (admin.segments or admin.hosts or admin.groups):
            c.add(f"{where}: {ADMIN_SOURCES} has members, so site.yml names the controller's "
                  "source (a segment or group inside them)")
        return
    _inside_admin(c, site, ref, where)


def _inside_admin(c: Check, site: Site, ref: Ref, where: str) -> None:
    """A source the product admits for administration (the controller, a command
    account's callers) exists and lies inside `admin-sources`."""
    admin = site.groups.get(ADMIN_SOURCES)
    before = len(c.problems)
    check_ref(c, site, ref, where)
    if admin is None:
        c.add(f"{where}: the site has no {ADMIN_SOURCES} group to sit inside")
    if len(c.problems) > before or admin is None:
        return
    try:
        inside = [s.network for s in ref_sources(site, Ref("group", ADMIN_SOURCES))]
        mine = ref_sources(site, ref)
    except ModelError:
        return  # a group cycle, reported above
    outside = [str(s.network) for s in mine
               if not any(s.network.version == n.version and s.network.subnet_of(n)
                          for n in inside)]
    if outside:
        c.add(f"{where}: {', '.join(outside)} lies outside {ADMIN_SOURCES}")


def check_rules(site: Site, addresses: list[Address]) -> list[str]:
    """Egress on exactly the routed segments, a gateway host for every
    masquerade, one provider behind every forward, no declared flow the
    model derives."""
    problems = []
    for seg in site.segments.values():
        rec = router(site, addresses, seg.name)
        routed = rec is not None and rec.kind == "appliance"
        if not seg.gateway_access and not routed:
            problems.append(f"segment {seg.name}: gateway_access is a routed segment's; no "
                            "appliance gateways this one")
        if routed and seg.egress is None:
            problems.append(f"segment {seg.name}: routed by {rec.owner}; say egress: allow or "
                            "deny (no product default)")
        if not routed and seg.egress is not None:
            problems.append(f"segment {seg.name}: egress is a routed segment's; no appliance "
                            "gateways this one")
        if seg.masquerade and rec is None:
            problems.append(f"segment {seg.name}: masquerade needs the gateway host's row at "
                            f"index {seg.gateway}")
    for svc in site.services.values():
        if svc.forwards and svc.provider_host is None:
            problems.append(f"service {svc.name}: a forward reaches one provider; name the host")
    problems += check_derived(site, derive_flows(site, addresses))
    return problems
