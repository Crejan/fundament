"""What a site that goes live in steps still waits on: the planned hosts' absence, said once
per kind of thing that is not there, not as a failure of a run.

A planned host stays in the model and in every derived set, so the rules other hosts render for
it do not change when it is installed. What it keeps out of is a run: the converge, the play,
and the work an installed host does for another (a scrape, a pull). An installed host that
needs what only planned hosts provide waits for it, which these findings say.
"""

from __future__ import annotations

from collections import defaultdict

from .datasets import source_hosts
from .entities import Site
from .query import providers


def waiting_services(site: Site) -> list[str]:
    """One line per service type whose services have planned providers alone: what an
    installed host needs of the type is not there until one of them is installed."""
    by_type: dict[str, list[str]] = defaultdict(list)
    for name, svc in sorted(site.services.items()):
        found = providers(site, name)
        if found and all(site.hosts[h].planned for h in found):
            by_type[svc.type].append(name)
    return [f"service type {kind}: {', '.join(names)} "
            f"{'has' if len(names) == 1 else 'have'} planned providers only "
            f"({', '.join(sorted({h for n in names for h in providers(site, n)}))}); what an "
            "installed host needs of it waits until one is installed"
            for kind, names in sorted(by_type.items())]


def waiting_backups(site: Site) -> list[str]:
    """One line for the backup entries an installed host would run against a source on
    planned hosts alone: the host runs none of them until the source is installed."""
    held = sorted((e.name, e.host) for e in site.backups.entries.values()
                  if not site.hosts[e.host].planned and (src := source_hosts(site, e))
                  and all(site.hosts[h].planned for h in src))
    if not held:
        return []
    return [f"backup entries {', '.join(n for n, _ in held)}: their source is on planned hosts "
            f"only; {', '.join(sorted({h for _, h in held}))} runs none of them until the "
            "source is installed"]


def planned_findings(site: Site) -> list[str]:
    """The lines of a site with planned hosts, one per kind (`FINDING_SOURCES`)."""
    if not any(h.planned for h in site.hosts.values()):
        return []
    return [*waiting_services(site), *waiting_backups(site)]
