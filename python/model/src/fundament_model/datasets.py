"""Storage and backups per host: pools, datasets, shares, snapshots, volumes, backup entries."""

from __future__ import annotations

import re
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


_SIZE = re.compile(r"(\d+)([KMGTP]?)")


def size_bytes(value: Any) -> int | None:
    """`10G` and the like in bytes, binary units as ZFS reads them; None if not a size."""
    found = _SIZE.fullmatch(str(value))
    if not found:
        return None
    return int(found[1]) * 1024 ** " KMGTP".index(found[2] or " ")


def _host(site: Site, host: str) -> Host:
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    return site.hosts[host]


def pools_on(site: Site, host: str) -> list[ZfsPool]:
    _host(site, host)
    return [p for p in site.storage.pools.values() if p.host == host]


@dataclass(frozen=True)
class ZfsDataset:
    """A dataset as its host knows it: datasets are keyed by the pool's site-unique key,
    the host names the pool by its own name."""
    key: str  # <pool key>/<path>, as storage.yml writes it; a pool root its key alone
    host: str
    name: str  # <pool name on the host>/<path>
    mountpoint: str


def zfs_dataset(site: Site, dataset: str) -> ZfsDataset:
    """A dataset's, or a pool root's (its key alone), name and mountpoint on its host:
    the one query every host-facing renderer reads, backup and replica sources too."""
    ds = site.storage.datasets.get(dataset)
    key, _, path = dataset.partition("/")
    pool = site.storage.pools.get(key)
    if ds is None and not (pool is not None and not path):
        raise ModelError([f"no dataset or pool {dataset} in site {site.info.name}"])
    name = f"{pool.zpool}/{path}" if path else pool.zpool
    props = ds.properties if ds is not None else {}
    return ZfsDataset(dataset, pool.host, name, props.get("mountpoint") or _inherited(
        site, dataset) or f"/{name}")


def _inherited(site: Site, dataset: str) -> str | None:
    """Below the nearest ancestor that sets a mountpoint, as ZFS inherits it; a received
    dataset takes it too, since no converge sets its own."""
    parts = dataset.split("/")
    for n in range(len(parts) - 1, 1, -1):
        above = site.storage.datasets.get("/".join(parts[:n]))
        mountpoint = above.properties.get("mountpoint") if above is not None else None
        if mountpoint:
            return "/".join([mountpoint.rstrip("/"), *parts[n:]])
    return None


def datasets_on(site: Site, host: str) -> list[Dataset]:
    """The datasets of the host's pools, parents before children by their name there."""
    pools = {p.name for p in pools_on(site, host)}
    return sorted((d for d in site.storage.datasets.values() if d.name.split("/")[0] in pools),
                  key=lambda d: zfs_dataset(site, d.name).name)


def dataset_properties(site: Site, dataset: str) -> dict[str, Any]:
    """What the converge sets on a dataset: the product's defaults, `mountpoint`
    `/<its name on the host>`, its own properties, and its quota as `quota` on a parent
    whose children are capped one by one, `refquota` elsewhere."""
    zfs = zfs_dataset(site, dataset)
    ds = site.storage.datasets[dataset]
    # nfs-scratch: the scratch block's compression; dedup is the scratch role's, after its
    # version check.
    scratch = {"compression": ds.scratch.compression} if ds.scratch else {}
    out: dict[str, Any] = {**DATASET_DEFAULTS, **scratch, **ds.properties,
                           "mountpoint": zfs.mountpoint}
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
    parent = site.storage.datasets.get(share.dataset or "")
    # Every home is a dataset below the export; without crossmnt a client sees, and writes
    # into, the directory beneath it.
    crossed = {"crossmnt": True} if parent is not None and parent.homes is not None else {}
    return {**NFS_EXPORT_DEFAULTS, **share.export_options, **crossed}


def shares_on(site: Site, host: str, protocol: str) -> list[Share]:
    """The shares the host serves over `protocol` (nfs or smb)."""
    _host(site, host)
    return sorted((s for s in site.storage.shares.values()
                   if site.services[s.service].provider_host == host
                   and share_protocol(site, s) == protocol), key=lambda s: s.name)


def scratch_datasets_on(site: Site, host: str) -> list[Dataset]:
    """nfs-scratch: the scratch datasets on the host's pools."""
    return [d for d in datasets_on(site, host) if d.scratch is not None]


def scratch_shares_on(site: Site, host: str) -> list[Share]:
    """nfs-scratch: the NFS shares the host serves whose dataset is a scratch dataset."""
    return [s for s in shares_on(site, host, "nfs")
            if (ds := site.storage.datasets.get(s.dataset or "")) and ds.scratch is not None]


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


def source_hosts(site: Site, entry: BackupEntry) -> set[str]:
    """The hosts the entry's source is on: the owners of its pools, the providers of its
    service."""
    kind, value = entry.source
    if kind == "service":
        from .query import providers

        return set(providers(site, value))
    names = {root.split("/")[0] for root in value}
    return {p.host for p in site.storage.pools.values() if p.name in names}


def backups_on(site: Site, host: str) -> list[BackupEntry]:
    """The entries the host runs: not those whose source is only on planned hosts, where the
    host would pull from what is not installed (`planned.waiting_backups` says so)."""
    _host(site, host)
    return [e for e in site.backups.entries.values() if e.host == host
            and not ((src := source_hosts(site, e)) and all(site.hosts[h].planned for h in src))]


def cold_restores_on(site: Site, host: str) -> list[BackupEntry]:
    """The entries another host runs whose repository the host proves from the store's secrets
    alone (`cold_restore`): only those the owner's host actually runs."""
    _host(site, host)
    return [e for e in site.backups.entries.values()
            if e.cold_restore and e.cold_restore["host"] == host
            and e in backups_on(site, e.host)]


def snapshot_roots_on(site: Site, host: str) -> list[str]:
    """The pools and datasets of the host marked `snapshot_root`: trees sanoid snapshots whole,
    backed up or not."""
    return [*(p.name for p in pools_on(site, host) if p.snapshot_root),
            *(d.name for d in datasets_on(site, host) if d.snapshot_root)]


def runs_sanoid(site: Site, host: str) -> bool:
    """sanoid runs where a ZFS entry reads the host's datasets or the host states a tree
    snapshotted whole."""
    return bool(snapshot_roots_on(site, host)
                or any(e.source[0] == "zfs" for e in backups_on(site, host)))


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


@dataclass(frozen=True)
class Replica:
    """A declared rotation pool and the pool whose file key it shares (storage question
    13): the replica receives the source's encrypted datasets, so it opens with that key."""
    pool: str  # <prefix><number> of the pool class
    entry: str  # the backup entry that targets the class
    source: str | None  # the entry's one source pool; None: its roots span several or none


def replicas(site: Site) -> list[Replica]:
    """Every declared pool named like a pool class an entry targets, with its source."""
    out = []
    for entry in site.backups.entries.values():
        kind, name = entry.target
        cls = site.backups.pool_classes.get(name) if kind == "zpool_class" else None
        if cls is None:
            continue
        roots = entry.source[1] if entry.source[0] == "zfs" else ()
        sources = {r.split("/")[0] for r in roots}
        source = next(iter(sources)) if len(sources) == 1 else None
        for number in cls.numbers:
            pool = f"{cls.prefix}{number}"
            if pool in site.storage.pools:
                out.append(Replica(pool, entry.name, source))
    return out

