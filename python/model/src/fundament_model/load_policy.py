"""policy.yml: source groups and flows, and the segment attributes rules read."""

from __future__ import annotations

from typing import Any

from ._check import NAME, Check
from ._parse import check_ref, named, ref_of, table
from .derived import check_derived, derive_flows
from .entities import (
    ACTIONS,
    ADMIN_SOURCES,
    ANY,
    ORDERS,
    SITE_CALLERS,
    Flow,
    Ref,
    Site,
    SourceGroup,
)
from .errors import ModelError
from .resolve import Address, router
from .sources import ref_sources


def policy_of(c: Check, data: Any) -> tuple[dict[str, SourceGroup], tuple[Flow, ...],
                                            dict[str, Ref]]:
    groups: dict[str, SourceGroup] = {}
    flows: list[Flow] = []
    callers: dict[str, Ref] = {}
    if data is None:
        return groups, (), callers
    if not c.mapping(data, "policy.yml", (), ("groups", "flows", "command_callers")):
        return groups, (), callers
    for name, raw in table(c, data, "groups", "policy.yml"):
        where = f"source group {name}"
        if name in (ANY, SITE_CALLERS):
            c.add(f"{where}: {name} is reserved")
            continue
        if named(c, name, where) and c.mapping(raw, where, (), ("segments", "hosts", "groups")):
            groups[name] = SourceGroup(name, c.names(raw, "segments", where),
                                       c.names(raw, "hosts", where), c.names(raw, "groups", where))
    for position, (name, raw) in enumerate(table(c, data, "flows", "policy.yml")):
        where = f"flow {name}"
        if not named(c, name, where) or not c.mapping(
                raw, where, ("from", "to", "action"),
                ("log", "order", "description", "category")):
            continue
        source = ref_of(c, raw["from"], f"{where} from", ("group", "segment", "host"))
        target = ref_of(c, raw["to"], f"{where} to",
                        ("service", "segment", "internet", "interface"))
        action = c.text(raw, "action", where, choices=ACTIONS)
        order = c.text(raw, "order", where, default="normal", choices=ORDERS)
        if source and target and action and order:
            flows.append(Flow(name, source, target, action, c.flag(raw, "log", where), order,
                              position, c.text(raw, "description", where, default=None),
                              c.text(raw, "category", where, default=None, pattern=NAME)))
    for name, raw in table(c, data, "command_callers", "policy.yml"):
        ref = ref_of(c, raw, f"policy.yml command_callers {name}", ("group", "segment"))
        if ref is not None:
            callers[name] = ref
    return groups, tuple(flows), callers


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
        parked = site.hosts.get(flow.source.name) if flow.source.kind == "host" else None
        if parked is not None and parked.parked:
            c.add(f"flow {flow.name} from: {parked.name} is parked; a parked host is no "
                  "flow source")
        check_ref(c, site, flow.target, f"flow {flow.name} to")
    _controller(c, site)
    for name, ref in site.command_callers.items():
        _inside_admin(c, site, ref, f"policy.yml command_callers {name}")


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
