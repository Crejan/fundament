"""Base and observability per host and site: presence, install layout, reboot tiers,
the hubs' contributions, monitored units, diag nouns."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ._check import Check
from .derived import all_flows
from .entities import Contribution, Site
from .errors import ModelError
from .params import bind
from .people import backend, converged, realm
from .query import (
    active_classes,
    active_types,
    expand_classes,
    hosts_with_class,
    providers,
    services_on,
)
from .resolve import site_addresses
from .servers import resolvers, time_servers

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


def dependents(site: Site) -> dict[str, set[str]]:
    """Host -> the hosts that depend on it, as far as the model knows consumption: the
    server of a share a host mounts, the directory every converged host joins, the
    resolver and time server a host uses, the target of a flow from a host (a scrape
    is no dependency)."""
    out: dict[str, set[str]] = {h: set() for h in site.hosts}

    def depends(consumer: str, server: str | None) -> None:
        if server is not None and server != consumer:
            out[server].add(consumer)

    for share in site.storage.shares.values():
        server = site.services[share.service].provider_host
        for cls in share.classes:
            for host in hosts_with_class(site, cls):
                depends(host, server)
    if backend(site) == "directory":
        for host in site.hosts:
            if converged(site, host):
                for server in realm(site).servers:
                    depends(host, server)
    owner = {a.address: a.owner for a in site_addresses(site)}
    for host in site.hosts:
        for address in (*resolvers(site, host), *time_servers(site, host)):
            depends(host, owner.get(address))
    for flow in all_flows(site):
        if flow.origin == "scrape" or flow.source.kind != "host":
            continue
        if flow.target.kind == "service":
            for server in providers(site, flow.target.name):
                depends(flow.source.name, server)
    return out


def hypervisor(site: Site, host: str) -> bool:
    """A host that carries guests or has a class that may: never in a reboot tier."""
    cat = site.catalogue
    return _carries_guests(site, host) or any(
        cat.classes[c].guests for c in expand_classes(cat, site.hosts[host].classes)
        if c in cat.classes)


def reboot_tiers(site: Site) -> tuple[tuple[str, ...], ...]:
    """The order hosts reboot in after updates: the site's declared tiers, else
    derived from consumption among the converged hosts that are no hypervisor. Each
    tier holds the hosts whose dependents all reboot in earlier tiers: first those
    nothing depends on, last the ones everything else needs; hosts that depend on
    each other in a cycle share the last tier."""
    m = site.maintenance
    if m is not None and m.tiers is not None:
        return m.tiers
    hosts = [h for h in sorted(site.hosts) if converged(site, h) and not hypervisor(site, h)]
    deps = dependents(site)
    left = set(hosts)
    tiers: list[tuple[str, ...]] = []
    while left:
        tier = tuple(h for h in hosts if h in left and not (deps[h] & left))
        if not tier:
            tier = tuple(h for h in hosts if h in left)
        tiers.append(tier)
        left -= set(tier)
    return tuple(tiers)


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
    cat = site.catalogue
    types = {site.services[s].type for s in provided}
    entries = [cat.service_types[t].observability for t in sorted(types)
               if t in cat.service_types]
    entries += [cat.classes[c].observability
                for c in sorted(expand_classes(cat, site.hosts[host].classes))
                if c in cat.classes]
    for block in entries:
        if block is not None:
            out += block.units
    return tuple(dict.fromkeys(out))


def diag_nouns(site: Site) -> tuple[str, ...]:
    """The nouns of the diag dispatcher: every active contribution's verbs."""
    return observability_contributions(site).verbs


def expected_up(site: Site) -> list[str]:
    """The hosts a missing scrape is an incident for."""
    return [h for h in sorted(site.hosts) if presence(site, h) == "always"
            and site.hosts[h].kind != "device"]
