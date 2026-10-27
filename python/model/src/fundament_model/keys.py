"""Stable identifiers: one site-qualified key per declared entity.

`<site>/<kind>/<name>[/<name>]`: what an export to an inventory (NetBox,
Infrahub) keys its objects on, so a re-export updates instead of
duplicating. Every part is a validated slug except a dataset path, which
is the last part and keeps its slashes. Each site is one namespace.
"""

from __future__ import annotations

from typing import Any

from .entities import Site


def key(site: Site, kind: str, *parts: str | int) -> str:
    return "/".join((site.info.name, kind, *(str(p) for p in parts)))


def entity_keys(site: Site) -> dict[str, Any]:
    """Every declared entity of the site under its key."""
    out: dict[str, Any] = {key(site, "site"): site.info}
    out.update({key(site, "segment", s.name): s for s in site.segments.values()})
    out.update({key(site, "attachment", r.segment, r.index): r for r in site.rows})
    for host in site.hosts.values():
        out[key(site, "host", host.name)] = host
        out.update({key(site, "interface", host.name, i.name): i
                    for i in host.interfaces or ()})
    for svc in site.services.values():
        out[key(site, "service", svc.name)] = svc
        out.update({key(site, "endpoint", svc.name, e.name): e for e in svc.endpoints})
    out.update({key(site, "source-group", g.name): g for g in site.groups.values()})
    out.update({key(site, "flow", f.name): f for f in site.flows})
    out.update({key(site, "identity-group", g.name): g
                for g in site.identity.groups.values()})
    out.update({key(site, "grant", g.name): g for g in site.identity.grants.values()})
    out.update({key(site, "account", a.name): a for a in site.identity.accounts.values()})
    out.update({key(site, "person", p.login): p for p in site.persons.values()})
    out.update({key(site, "pool", p.name): p for p in site.storage.pools.values()})
    out.update({key(site, "dataset", d.name): d for d in site.storage.datasets.values()})
    out.update({key(site, "share", s.name): s for s in site.storage.shares.values()})
    out.update({key(site, "job", j.name): j for j in site.jobs.values()})
    out.update({key(site, "snapshot-policy", p.name): p
                for p in site.storage.snapshots.values()})
    out.update({key(site, "volume", v.name): v for v in site.storage.volumes.values()})
    out.update({key(site, "repository", r.name): r for r in site.backups.repositories.values()})
    out.update({key(site, "pool-class", p.name): p for p in site.backups.pool_classes.values()})
    out.update({key(site, "backup", e.name): e for e in site.backups.entries.values()})
    out.update({key(site, "pve-storage", s.name): s for s in site.virt.storages.values()})
    out.update({key(site, "image", i.name): i for i in site.virt.images.values()})
    out.update({key(site, "cluster", c.name): c for c in site.virt.clusters.values()})
    out.update({key(site, "estate", e.name): e for e in site.cloud.estates.values()})
    out.update({key(site, "relying-party", r.name): r
                for r in site.identity.relying_parties.values()})
    out.update({key(site, "person-profile", p.name): p
                for p in site.people.profiles.values()})
    return out
