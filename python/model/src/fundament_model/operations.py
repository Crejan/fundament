"""Base and observability per host and site: presence, install layout, tiers and reboot
tiers, the hubs' contributions, monitored units, diag nouns."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from . import backup_plan
from ._check import Check
from .entities import TIERS, Contribution, ServiceType, Site
from .errors import ModelError
from .params import bind
from .people import converged
from .query import active_classes, active_types, expand_classes, services_on

# Host kinds that are installed onto a disk layout of their own.
INSTALLED_KINDS = frozenset({"machine", "vm", "cloud_vm"})


@dataclass(frozen=True)
class Contributions:
    """The active observability blocks, merged; each id with the entries that ship it."""
    collectors: tuple[dict[str, str], ...]
    rules: dict[str, dict[str, Any]]  # rule pack id -> bound params
    dashboards: tuple[str, ...]
    verbs: tuple[str, ...]
    units: tuple[str, ...]
    probes: tuple[dict[str, Any], ...]
    sources: dict[str, tuple[str, ...]] = field(default_factory=dict)  # id -> entries


def _host(site: Site, host: str) -> None:
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])


def contribution_entries(site: Site) -> list[tuple[str, Contribution]]:
    """Each active type's and class's observability block, with its entry."""
    cat = site.catalogue
    out = [(f"service type {t}", cat.service_types[t].observability)
           for t in sorted(active_types(site)) if t in cat.service_types]
    out += [(f"class {c}", cat.classes[c].observability)
            for c in sorted(active_classes(site)) if c in cat.classes]
    return [(entry, block) for entry, block in out if block is not None]


def active_contributions(site: Site) -> list[Contribution]:
    return [block for _, block in contribution_entries(site)]


def observability_contributions(site: Site) -> Contributions:
    """What the hubs render: every active entry's collectors, rule packs (params bound
    from observability.yml), dashboards, verbs, units and probes; nothing of an
    inactive one."""
    collectors, dashboards, verbs, units, probes = [], [], [], [], []
    rules: dict[str, dict[str, Any]] = {}
    sources: dict[str, list[str]] = {}
    for entry, block in contribution_entries(site):
        collectors += [x for x in block.collectors if x not in collectors]
        for pack, specs in block.rules.items():
            c = Check()
            rules[pack] = bind(c, specs, site.observability.packs.get(pack), pack)
            sources.setdefault(pack, []).append(entry)
        for target, values in ((dashboards, block.dashboards), (verbs, block.verbs),
                               (units, block.units)):
            for value in values:
                if value not in target:
                    target.append(value)
                sources.setdefault(value, []).append(entry)
        probes += list(block.probes)
    return Contributions(tuple(collectors), rules, tuple(dashboards), tuple(verbs),
                         tuple(units), tuple(probes),
                         {k: tuple(dict.fromkeys(v)) for k, v in sources.items()})


def presence(site: Site, host: str) -> str:
    """Whether the host is expected up: its own presence, else its classes' (the
    declared ones before the implied), else `always`."""
    _host(site, host)
    h = site.hosts[host]
    if h.presence is not None:
        return h.presence
    cat = site.catalogue
    for classes in (h.classes, sorted(expand_classes(cat, h.classes) - set(h.classes))):
        found = [cat.classes[c].presence for c in classes
                 if c in cat.classes and cat.classes[c].presence]
        if found:
            return found[0]
    return "always"


def install_layout(site: Site, host: str) -> str | None:
    """`encrypted` where a class of the host says so, else `plain`; None for a host
    that is not installed onto a disk of its own (a container, an appliance, a device)."""
    _host(site, host)
    h = site.hosts[host]
    if h.kind not in INSTALLED_KINDS:
        return None
    cat = site.catalogue
    encrypted = any(cat.classes[c].encrypted for c in expand_classes(cat, h.classes)
                    if c in cat.classes)
    return "encrypted" if encrypted else "plain"


def _carries_guests(site: Site, host: str) -> bool:
    return any(h.placement and h.placement.parent == host for h in site.hosts.values())


def hypervisor(site: Site, host: str) -> bool:
    """A host that carries guests or has a class that may: never in a reboot tier."""
    cat = site.catalogue
    return _carries_guests(site, host) or any(
        cat.classes[c].guests for c in expand_classes(cat, site.hosts[host].classes)
        if c in cat.classes)


def type_tier(stype: ServiceType) -> str:
    """Where a type's providers converge: its declared tier, else identity for the
    directory, storage for a type that exports shares, else shared."""
    if stype.tier is not None:
        return stype.tier
    if stype.directory:
        return "identity"
    return "storage" if stype.exports else "shared"


def tier_of(site: Site, host: str) -> str | None:
    """The host's converge tier: appliance by kind, hypervisor by a class that carries
    guests (or guests placed on it), else the earliest tier of the services it provides
    other than `client` (every managed host runs the client agents, ssh and the node
    exporter, which would otherwise rank every hub as a client), else client; None for a
    parked host."""
    _host(site, host)
    h = site.hosts[host]
    if h.parked:
        return None
    if h.kind == "appliance":
        return "appliance"
    if hypervisor(site, host):
        return "hypervisor"
    cat = site.catalogue
    tiers = [type_tier(cat.service_types[site.services[s].type]) for s in services_on(site, host)
             if site.services[s].type in cat.service_types]
    own = [t for t in tiers if t != "client"]
    return min(own, key=TIERS.index) if own else "client"


def reboot_tiers(site: Site) -> tuple[tuple[str, ...], ...]:
    """The order hosts reboot in after updates: the site's declared tiers, else the
    converged hosts grouped by `tier_of` in reverse converge order; the hypervisor tier
    never reboots by the product."""
    m = site.maintenance
    if m is not None and m.tiers is not None:
        return m.tiers
    tiers: dict[str, list[str]] = {}
    for host in sorted(site.hosts):
        tier = tier_of(site, host)
        if converged(site, host) and tier not in (None, "hypervisor"):
            tiers.setdefault(tier, []).append(host)
    return tuple(tuple(tiers[t]) for t in reversed(TIERS) if t in tiers)


def monitored_units(site: Site, host: str) -> tuple[str, ...]:
    """The units the failed-unit alert watches on the host: its services' units, its
    jobs' units (one per schedule), and the units of the contributions of the types it
    provides and the classes it has."""
    _host(site, host)
    out: list[str] = []
    provided = services_on(site, host)
    for svc in provided:
        out += site.services[svc].units
    for job in site.jobs.values():
        if job.host == host:
            out += [f"{job.name}-{s.mode}.service" if s.mode else f"{job.name}.service"
                    for s in job.schedules]
    out += backup_plan.units(site, host)
    for block in _host_blocks(site, host):
        out += block.units
    return tuple(dict.fromkeys(out))


def _host_blocks(site: Site, host: str) -> list[Contribution]:
    """The observability blocks of the types the host provides and the classes it has."""
    cat = site.catalogue
    types = {site.services[s].type for s in services_on(site, host)}
    entries = [cat.service_types[t].observability for t in sorted(types)
               if t in cat.service_types]
    entries += [cat.classes[c].observability
                for c in sorted(expand_classes(cat, site.hosts[host].classes))
                if c in cat.classes]
    return [block for block in entries if block is not None]


def host_collectors(site: Site, host: str) -> dict[str, dict[str, str]]:
    """The textfile collectors of the types the host provides and the classes it has:
    name -> {tier, entry}."""
    _host(site, host)
    return {c["name"]: {"tier": c["tier"], "entry": c["entry"]}
            for block in _host_blocks(site, host) for c in block.collectors}


def diag_nouns(site: Site, host: str | None = None) -> tuple[str, ...]:
    """The nouns of the diag dispatcher: every active contribution's verbs, or the
    verbs of the blocks that apply to one host."""
    if host is None:
        return observability_contributions(site).verbs
    _host(site, host)
    return tuple(dict.fromkeys(v for block in _host_blocks(site, host) for v in block.verbs))


def expected_up(site: Site) -> list[str]:
    """The hosts a missing scrape is an incident for."""
    return [h for h in sorted(site.hosts) if presence(site, h) == "always"
            and site.hosts[h].kind != "device"]
