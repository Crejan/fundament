"""Storage and backups per host: pools, datasets, shares, snapshots, volumes, backup entries."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .entities import (
    DATASET_DEFAULTS,
    NFS_EXPORT_DEFAULTS,
    BackupEntry,
    Dataset,
    Host,
    Share,
    Site,
    SnapshotPolicy,
    Volume,
    ZfsPool,
)
from .errors import ModelError
from .guests import prompt_pools


@dataclass(frozen=True)
class Restorable:
    """How a service's state comes back: its backup entry and its type's restore block."""
    service: str
    entry: str
    dump: str
    guard: str | None
    load: str | None


def _host(site: Site, host: str) -> Host:
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    return site.hosts[host]


def pools_on(site: Site, host: str) -> list[ZfsPool]:
    _host(site, host)
    return [p for p in site.storage.pools.values() if p.host == host]


def datasets_on(site: Site, host: str) -> list[Dataset]:
    """The datasets of the host's pools, parents before children."""
    pools = {p.name for p in pools_on(site, host)}
    return sorted((d for d in site.storage.datasets.values() if d.name.split("/")[0] in pools),
                  key=lambda d: d.name)


def dataset_properties(site: Site, dataset: str) -> dict[str, Any]:
    """What the converge sets on a dataset: the product's defaults, `mountpoint`
    `/<dataset>`, its own properties, and its quota as `quota` on a parent whose
    children are capped one by one, `refquota` elsewhere."""
    ds = site.storage.datasets.get(dataset)
    if ds is None:
        raise ModelError([f"no dataset {dataset} in site {site.info.name}"])
    out: dict[str, Any] = {**DATASET_DEFAULTS, "mountpoint": f"/{ds.name}", **ds.properties}
    if ds.quota is not None:
        out["quota" if ds.parent else "refquota"] = ds.quota
    return out


def share_protocol(site: Site, share: Share) -> str:
    """A share's protocol: its service type's `exports`."""
    return site.catalogue.service_types[site.services[share.service].type].exports


def export_options(site: Site, share: Share) -> dict[str, bool]:
    """An NFS share's export options over the product's defaults; none for SMB."""
    if share_protocol(site, share) != "nfs":
        return {}
    return {**NFS_EXPORT_DEFAULTS, **share.export_options}


def shares_on(site: Site, host: str, protocol: str) -> list[Share]:
    """The shares the host serves over `protocol` (nfs or smb)."""
    _host(site, host)
    return sorted((s for s in site.storage.shares.values()
                   if site.services[s.service].provider_host == host
                   and share_protocol(site, s) == protocol), key=lambda s: s.name)


def snapshot_policy(site: Site, dataset: str) -> SnapshotPolicy | None:
    """The dataset's own policy, else the nearest ancestor's, else its pool's. A
    received dataset takes only its own: local snapshots on a receive destination
    would branch it on every sync (zfs.md 3 step 6)."""
    if dataset not in site.storage.datasets:
        raise ModelError([f"no dataset {dataset} in site {site.info.name}"])
    own = site.storage.datasets[dataset]
    if own.received:
        return site.storage.snapshots[own.snapshots] if own.snapshots else None
    parts = dataset.split("/")
    for n in range(len(parts), 1, -1):
        ds = site.storage.datasets.get("/".join(parts[:n]))
        if ds is not None and ds.snapshots:
            return site.storage.snapshots[ds.snapshots]
    pool = site.storage.pools[parts[0]]
    return site.storage.snapshots[pool.snapshots] if pool.snapshots else None


def volumes_on(site: Site, host: str) -> list[Volume]:
    """The host's LUKS volumes; a host with one carries the encrypted-volume marker."""
    _host(site, host)
    return [v for v in site.storage.volumes.values() if v.host == host]


def prompt_guests(site: Site, node: str) -> list[str]:
    """The guests to start once a hand has unlocked the node's passphrase pools, in
    startup order: those whose root or mounts sit on such a pool."""
    _host(site, node)
    guests = [h for h in site.hosts.values()
              if h.placement and h.placement.parent == node and prompt_pools(site, h)]

    def rank(h: Host) -> tuple:
        startup = h.placement.chassis.get("startup") or {}
        order = startup.get("order")
        return (order is None, order or 0, h.placement.vmid)

    return [h.name for h in sorted(guests, key=rank)]


def backups_on(site: Site, host: str) -> list[BackupEntry]:
    _host(site, host)
    return [e for e in site.backups.entries.values() if e.host == host]


def restorable(site: Site, service: str) -> Restorable | None:
    """The service's restore: its entry with a service source and its type's block."""
    svc = site.services.get(service)
    if svc is None:
        raise ModelError([f"no service {service} in site {site.info.name}"])
    restore = site.catalogue.service_types[svc.type].restore
    entry = next((e for e in site.backups.entries.values() if e.source == ("service", service)),
                 None)
    if restore is None or entry is None:
        return None
    return Restorable(service, entry.name, restore["dump"], restore.get("guard"),
                      restore.get("load"))
