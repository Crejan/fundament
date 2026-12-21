"""storage.yml and backups.yml: pools, datasets, shares, snapshots, volumes, backup entries."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from ._check import NAME, Check, zpool_name_problem
from ._parse import check_ref, named, ref_of, table
from .datasets import replicas, size_bytes, snapshot_policy, zfs_dataset
from .entities import (
    BACKUP_DEFAULT_KEYS,
    DATASET_PROPERTIES,
    FIXED_POOL_PROPERTIES,
    HOME_PATH,
    NFS_EXPORT_DEFAULTS,
    NFS_SEC,
    OFFSITE_KINDS,
    POOL_KEYS,
    POOL_PROPERTIES,
    SMB_KEYS,
    VDEVS,
    XPRTSEC,
    BackupEntry,
    Backups,
    Dataset,
    PoolClass,
    Repository,
    Scratch,
    Share,
    Site,
    SnapshotPolicy,
    Storage,
    Volume,
    ZfsPool,
)
from .errors import ModelError
from .load_virt import mount_rows
from .mac_backup import BLOCK, block_problems
from .mac_backup import problems as mac_problems
from .params import path_problem
from .people import backend, root_grants
from .query import share_clients

_DATASET = re.compile(r"[a-z0-9][a-z0-9_.-]*(/[a-z0-9][a-z0-9_.-]*)*")
_MODE = re.compile(r"0?[0-7]{3,4}")
# nfs-scratch: a size as ZFS takes it, binary units; and the compression values it knows.
_COMPRESSION = re.compile(r"on|off|lz4|lzjb|zle|gzip(-[1-9])?|zstd(-([1-9]|1[0-9]))?"
                          r"|zstd-fast(-\d+)?")
SNAPSHOT_COUNTS = ("hourly", "daily", "monthly", "yearly")
PRUNE_KEYS = ("schedule", "keep", "max_repack", "timeout", "stale_after")
CHECK_KEYS = ("schedule", "read_groups", "timeout", "stale_after")
VERIFY_KEYS = ("schedule", "datasets", "list_command", "timeout", "stale_after")
COLD_RESTORE_KEYS = ("host", "schedule", "timeout", "stale_after", "sources", "lock_wait")
ENTRY_SETTINGS = ("engine", "timeout", "stale_after", "lock_group", "upload_limit", "runbook")
# The architectures `preserve_release` takes an archive for, as `uname -m` and the host's facts
# name them.
PRESERVE_ARCHES = ("x86_64", "aarch64")
# What an offsite-backup provider of each kind states (backup.md 3.4).
# The offsite fields naming the provider-side account the backup roles log in as.
OFFSITE_LOGINS = ("admin_login", "account")
OFFSITE_FIELDS = {
    "zfs-host": (("host", "admin_login", "dataset"),
                 ("port", "snapshot_ttl", "accounts", "telemetry_command", BLOCK)),
    "sftp-box": (("host",), ("port", "account", BLOCK)),
}


def _properties(c: Check, raw: Any, where: str, allowed: frozenset[str],
                fixed: frozenset[str] = frozenset()) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        c.add(f"{where}: properties is a mapping")
        return {}
    for key in sorted(set(raw) & fixed):
        c.add(f"{where}: property {key} is fixed by the product")
    unknown = sorted(set(raw) - allowed - fixed)
    if unknown:
        c.add(f"{where}: unknown propert(ies) {', '.join(unknown)} "
              f"(a site sets {', '.join(sorted(allowed))})")
    return {k: v for k, v in raw.items() if k in allowed}


def _zpool_name(c: Check, raw: dict, where: str, default: str) -> str:
    """The pool's name on its host, ZFS's grammar (a drive's real pool may carry an
    underscore or upper case); the site key stays a slug."""
    zpool = c.text(raw, "name", where, default=default) or default
    problem = zpool_name_problem(zpool)
    if problem is not None:
        c.add(f"{where}: {problem}")
    return zpool


def _pool(c: Check, name: str, raw: Any) -> ZfsPool | None:
    where = f"pool {name}"
    if not c.mapping(raw, where, ("host", "key"), ("layout", "options", "properties",
                                                    "snapshots", "snapshot_root", "name")):
        return None
    layout = raw.get("layout")
    if layout is not None:
        if c.mapping(layout, f"{where} layout", ("vdev", "drives")):
            vdev = c.text(layout, "vdev", f"{where} layout", choices=VDEVS)
            drives = c.names(layout, "drives", f"{where} layout")
            for drive in drives:
                if not drive.startswith("/dev/disk/by-id/") or "/" in drive[16:]:
                    c.add(f"{where} layout: drive {drive} is not a /dev/disk/by-id/ path")
            layout = {"vdev": vdev, "drives": drives}
        else:
            layout = None
    options = raw.get("options") or {}
    if c.mapping(options, f"{where} options", (), ("ashift",)):
        options = {k: c.integer(options, k, f"{where} options", low=9, high=16)
                   for k in options}
    else:
        options = {}
    return ZfsPool(
        name=name, host=c.text(raw, "host", where, pattern=NAME) or "", layout=layout,
        options=options,
        properties=_properties(c, raw.get("properties"), where, POOL_PROPERTIES,
                               FIXED_POOL_PROPERTIES),
        key=c.text(raw, "key", where, choices=POOL_KEYS) or "file",
        snapshots=c.text(raw, "snapshots", where, default=None, pattern=NAME),
        zpool=_zpool_name(c, raw, where, name),
        snapshot_root=c.flag(raw, "snapshot_root", where))


def _dataset(c: Check, name: str, raw: Any) -> Dataset | None:
    where = f"dataset {name}"
    if not _DATASET.fullmatch(str(name)):
        c.add(f"{where}: not a dataset path")
        return None
    if not c.mapping(raw, where, (), ("quota", "backup", "mounts", "parent", "properties",
                                      "received", "homes", "snapshots", "snapshot_root",
                                      "scratch")):
        return None
    homes = raw.get("homes")
    if homes is not None:
        homes = ({"quota": c.text(homes, "quota", f"{where} homes")}
                 if c.mapping(homes, f"{where} homes", ("quota",)) else None)
        # The converge compares it with the live refquota of each home, in bytes.
        if homes and homes["quota"] and not size_bytes(homes["quota"]):
            c.add(f"{where} homes: quota {homes['quota']!r} is no size such as 50G")
    return Dataset(
        name=name, quota=c.text(raw, "quota", where, default=None),
        backup=c.flag(raw, "backup", where),
        mounts=mount_rows(c, raw.get("mounts"), f"{where} mount"),
        parent=c.flag(raw, "parent", where),
        properties=_properties(c, raw.get("properties"), where, DATASET_PROPERTIES),
        received=c.flag(raw, "received", where), homes=homes,
        snapshots=c.text(raw, "snapshots", where, default=None, pattern=NAME),
        snapshot_root=c.flag(raw, "snapshot_root", where),
        scratch=_scratch(c, raw.get("scratch"), f"{where} scratch"))


def _scratch(c: Check, raw: Any, where: str) -> Scratch | None:
    """nfs-scratch: the per-person quota, the dataset's compression and its dedup, which takes
    the pool's dedup table quota (`auto`, `none` or a size) and nothing without it."""
    if raw is None or not c.mapping(raw, where, ("quota",), ("compression", "dedup",
                                                             "dedup_table_quota")):
        return None
    quota = size_bytes(raw["quota"])
    if not quota:
        c.add(f"{where}: quota {raw['quota']!r} is a size like 50G")
    compression = c.text(raw, "compression", where, default="zstd") or "zstd"
    if not _COMPRESSION.fullmatch(compression):
        c.add(f"{where}: compression {compression!r} is no ZFS compression")
    dedup = c.flag(raw, "dedup", where)
    table = raw.get("dedup_table_quota")
    if table is not None:
        table = str(table) if str(table) in ("auto", "none") else size_bytes(table)
        if table is None:
            c.add(f"{where}: dedup_table_quota is auto, none or a size like 20G")
        elif not dedup:
            c.add(f"{where}: dedup_table_quota without dedup: the pool's table is not this "
                  "dataset's to cap")
    elif dedup:
        c.add(f"{where}: dedup needs dedup_table_quota (auto, none or a size): the table "
              "lives in RAM, and its cap is the pool's")
    return Scratch(quota or 0, compression, dedup,
                   None if table is None else str(table))


def _owner(c: Check, raw: dict, key: str, where: str) -> str | None:
    """A login, or a numeric id: a container's shifted id has no name on the pool host."""
    value = raw.get(key)
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return str(value)
    if isinstance(value, str) and value.isdigit():
        return value
    return c.login(raw, key, where, default=None)


def _share(c: Check, name: str, raw: Any) -> Share | None:
    where = f"share {name}"
    if not c.mapping(raw, where, ("service", "export", "clients"),
                     ("dataset", "binds", "sec", "mount", "options", "owner", "group", "mode",
                      "smb", "xprtsec")):
        return None
    mount = raw.get("mount")
    if mount is not None and not c.mapping(mount, f"{where} mount", ("path", "classes"),
                                           ("options",)):
        return None
    clients = ref_of(c, raw["clients"], f"{where} clients", ("group", "segment"))
    export = c.text(raw, "export", where) or ""
    path = c.text(mount, "path", f"{where} mount") if mount else None
    for value in (export, path):
        if value and not value.startswith("/"):
            c.add(f"{where}: {value} is not an absolute path")
    options = raw.get("options") or {}
    if c.mapping(options, f"{where} options", (), tuple(NFS_EXPORT_DEFAULTS)):
        options = {k: c.flag(options, k, f"{where} options") for k in options}
    else:
        options = {}
    smb = raw.get("smb") or {}
    if not c.mapping(smb, f"{where} smb", (), SMB_KEYS):
        smb = {}
    mode = raw.get("mode")
    if mode is not None and not (isinstance(mode, str) and _MODE.fullmatch(mode)):
        c.add(f"{where}: mode {mode!r} is an octal string like \"0755\"")
    if clients is None:
        return None
    return Share(
        name=name, service=c.text(raw, "service", where) or "",
        dataset=c.text(raw, "dataset", where, default=None), export=export, clients=clients,
        sec=c.text(raw, "sec", where, default=None, choices=NFS_SEC), mount_path=path,
        options=c.names(mount, "options", f"{where} mount") if mount else (),
        classes=c.names(mount, "classes", f"{where} mount") if mount else (),
        binds=mount_rows(c, raw.get("binds"), f"{where} bind"),
        export_options=options, owner=_owner(c, raw, "owner", where),
        group=_owner(c, raw, "group", where),
        mode=mode if isinstance(mode, str) else None, smb=dict(smb),
        xprtsec=c.text(raw, "xprtsec", where, default="none", choices=XPRTSEC) or "none")


def storage_of(c: Check, data: Any) -> Storage:
    pools: dict[str, ZfsPool] = {}
    datasets: dict[str, Dataset] = {}
    shares: dict[str, Share] = {}
    snapshots: dict[str, SnapshotPolicy] = {}
    volumes: dict[str, Volume] = {}
    out = Storage(pools, datasets, shares, snapshots, volumes)
    if data is None or not c.mapping(data, "storage.yml", (), (
            "pools", "datasets", "shares", "snapshots", "volumes")):
        return out
    for name, raw in table(c, data, "pools", "storage.yml"):
        if named(c, name, f"pool {name}") and (pool := _pool(c, name, raw)):
            pools[name] = pool
    for name, raw in table(c, data, "datasets", "storage.yml"):
        if ds := _dataset(c, name, raw):
            datasets[name] = ds
    for name, raw in table(c, data, "shares", "storage.yml"):
        if named(c, name, f"share {name}") and (share := _share(c, name, raw)):
            shares[name] = share
    for name, raw in table(c, data, "snapshots", "storage.yml"):
        where = f"snapshot policy {name}"
        if named(c, name, where) and c.mapping(raw, where, SNAPSHOT_COUNTS, ("offset",)):
            counts = [c.integer(raw, k, where, low=0) for k in SNAPSHOT_COUNTS]
            if None not in counts:
                snapshots[name] = SnapshotPolicy(
                    name, *counts, c.integer(raw, "offset", where, default=None, low=0,
                                             high=59))
    for name, raw in table(c, data, "volumes", "storage.yml"):
        where = f"volume {name}"
        if named(c, name, where) and c.mapping(raw, where, ("host", "mount", "size"),
                                                ("device", "type", "mounts")):
            mount = c.text(raw, "mount", where) or ""
            if mount and not mount.startswith("/"):
                c.add(f"{where}: mount {mount} is not absolute")
            size = c.integer(raw, "size", where, low=1)
            if size:
                volumes[name] = Volume(name, c.text(raw, "host", where, pattern=NAME) or "",
                                       mount, size, c.text(raw, "device", where, default=None),
                                       c.text(raw, "type", where, default=None),
                                       mount_rows(c, raw.get("mounts"), f"{where} mounts"))
    return out


def _block(c: Check, raw: Any, where: str, keys: tuple[str, ...]) -> dict[str, Any] | None:
    if raw is None:
        return None
    return dict(raw) if c.mapping(raw, where, ("schedule",), keys[1:]) else None


def _preserve_release(c: Check, raw: Any) -> dict[str, dict[str, str]]:
    """`preserve_release.<architecture>: {path | url, sha256}`, in shape only: the role takes
    the archive and checks it. The file name is procession's: the commit names the directory
    it is unpacked into, and an archive of another architecture would not run."""
    out: dict[str, dict[str, str]] = {}
    if raw is None or not c.mapping(raw, "backups.yml preserve_release", (), PRESERVE_ARCHES):
        return out
    for arch, pin in raw.items():
        where = f"backups.yml preserve_release {arch}"
        if arch not in PRESERVE_ARCHES or not c.mapping(pin, where, ("sha256",), ("path", "url")):
            continue
        path, url, sha256 = (c.text(pin, k, where, default="") or ""
                             for k in ("path", "url", "sha256"))
        if bool(path) == bool(url):
            c.add(f"{where}: exactly one of path (on the controller) and url")
            continue
        if path and (why := path_problem(path)):
            c.add(f"{where}: path {path!r}: {why}")
        if url and not url.startswith("https://"):
            c.add(f"{where}: url {url!r} is not an https address")
        name = (path or urlsplit(url).path).rsplit("/", 1)[-1]
        if not re.fullmatch(rf"procession-[0-9a-f]{{12}}-{arch}-linux\.tar\.gz", name):
            c.add(f"{where}: {name!r} is not procession-<commit, 12 hex>-{arch}-linux.tar.gz")
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            c.add(f"{where}: sha256 is the archive's digest, 64 lowercase hex digits")
        out[arch] = {"path": path, "url": url, "sha256": sha256}
    return out


def _cold_restore(c: Check, raw: Any, where: str) -> dict[str, Any] | None:
    if raw is None or not c.mapping(raw, where, ("host", "schedule", "timeout", "stale_after"),
                                    COLD_RESTORE_KEYS[4:]):
        return None
    block = dict(raw)
    block["host"] = c.text(raw, "host", where, pattern=NAME) or ""
    if "sources" in raw:
        block["sources"] = c.integer(raw, "sources", where, low=1) or 1
    return block


def backups_of(c: Check, data: Any) -> Backups:
    out = Backups({}, {}, {}, {})
    if data is None or not c.mapping(data, "backups.yml", (), (
            "defaults", "repositories", "pool_classes", "entries", "preserve_release")):
        return out
    out.preserve_release.update(_preserve_release(c, data.get("preserve_release")))
    defaults = data.get("defaults") or {}
    if c.mapping(defaults, "backups.yml defaults", (), BACKUP_DEFAULT_KEYS):
        out.defaults.update(defaults)
    for name, raw in table(c, data, "repositories", "backups.yml"):
        where = f"repository {name}"
        if named(c, name, where) and c.mapping(raw, where, ("provider", "path"),
                                                ("known_hosts", "account")):
            out.repositories[name] = Repository(
                name, c.text(raw, "provider", where, pattern=NAME) or "",
                c.text(raw, "path", where) or "", c.names(raw, "known_hosts", where),
                c.offsite_login(raw, "account", where, default=None))
    for name, raw in table(c, data, "pool_classes", "backups.yml"):
        where = f"pool class {name}"
        if named(c, name, where) and c.mapping(raw, where, ("prefix", "numbers", "retention")):
            numbers = raw.get("numbers")
            if not isinstance(numbers, list) or not all(
                    isinstance(n, int) and not isinstance(n, bool) for n in numbers):
                c.add(f"{where}: numbers is a list of integers")
                numbers = []
            retention = raw.get("retention")
            if not c.mapping(retention, f"{where} retention", (), SNAPSHOT_COUNTS):
                retention = {}
            out.pool_classes[name] = PoolClass(name, c.text(raw, "prefix", where) or "",
                                               tuple(numbers), dict(retention))
    for name, raw in table(c, data, "entries", "backups.yml"):
        where = f"backup {name}"
        if not named(c, name, where) or not c.mapping(
                raw, where, ("host", "source", "target", "schedule"),
                (*ENTRY_SETTINGS, "prune", "check", "verify", "cold_restore")):
            continue
        source = raw["source"]
        if not (isinstance(source, dict) and len(source) == 1
                and next(iter(source)) in ("zfs", "service", "tree")):
            c.add(f"{where}: source is {{zfs: [roots]}}, {{service: <name>}} or "
                  "{tree: [paths]}")
            continue
        ((kind, value),) = source.items()
        if kind == "service":
            value = c.text(source, "service", where, pattern=NAME)
        else:
            value = c.names(source, kind, where)
        target = raw["target"]
        if not (isinstance(target, dict) and len(target) == 1
                and next(iter(target)) in ("restic", "zpool_class")):
            c.add(f"{where}: target is {{restic: <repository>}} or {{zpool_class: <class>}}")
            continue
        ((tkind, tvalue),) = target.items()
        out.entries[name] = BackupEntry(
            name=name, host=c.text(raw, "host", where, pattern=NAME) or "",
            source=(kind, value), target=(tkind, str(tvalue)),
            schedule=str(raw["schedule"]),
            settings={k: raw[k] for k in ENTRY_SETTINGS if k in raw},
            prune=_block(c, raw.get("prune"), f"{where} prune", PRUNE_KEYS),
            check=_block(c, raw.get("check"), f"{where} check", CHECK_KEYS),
            verify=_block(c, raw.get("verify"), f"{where} verify", VERIFY_KEYS),
            cold_restore=_cold_restore(c, raw.get("cold_restore"), f"{where} cold_restore"))
    return out


def offsite_problems(site: Site) -> list[str]:
    """An offsite-backup provider states its kind and that kind's fields."""
    problems = []
    for name, spec in site.info.providers.items():
        if spec.get("type") != "offsite-backup":
            continue
        where = f"site {site.info.name} provider {name}"
        kind = spec.get("kind")
        if kind not in OFFSITE_KINDS:
            problems.append(f"{where}: kind is one of {', '.join(sorted(OFFSITE_KINDS))}")
            continue
        required, optional = OFFSITE_FIELDS[kind]
        keys = set(spec) - {"type", "kind"}
        missing = [k for k in required if spec.get(k) in (None, "")]
        unknown = sorted(keys - set(required) - set(optional))
        if missing:
            problems.append(f"{where}: missing {', '.join(missing)}")
        if unknown:
            problems.append(f"{where}: unknown key(s) {', '.join(unknown)} (a {kind} states "
                            f"{', '.join((*required, *optional))})")
        c = Check()
        c.integer(spec, "port", where, default=None, low=1, high=65535)
        for key in OFFSITE_LOGINS:
            c.offsite_login(spec, key, where, default=None)
        problems += c.problems
        problems += block_problems(where, spec)
    return problems


def _under(dataset: str, roots: tuple[str, ...]) -> bool:
    return any(dataset == r or dataset.startswith(r + "/") for r in roots)


def check_storage(c: Check, site: Site) -> None:
    storage = site.storage
    cat = site.catalogue
    on_host: dict[tuple[str, str], str] = {}
    for pool in storage.pools.values():
        if pool.host not in site.hosts:
            c.add(f"pool {pool.name}: no such host {pool.host}")
        other = on_host.setdefault((pool.host, pool.zpool), pool.name)
        if other != pool.name:
            c.add(f"pool {pool.name}: {pool.host} has a pool named {pool.zpool} already "
                  f"({other})")
        if pool.snapshots and pool.snapshots not in storage.snapshots:
            c.add(f"pool {pool.name}: no snapshot policy {pool.snapshots}")
    for pool in storage.pools.values():
        if pool.snapshot_root and not pool.snapshots:
            c.add(f"pool {pool.name}: snapshot_root without a snapshot policy")
    homes_on: dict[str, str] = {}
    for ds in storage.datasets.values():
        pool = storage.pools.get(ds.name.split("/")[0])
        if pool is None:
            c.add(f"dataset {ds.name}: no pool {ds.name.split('/')[0]}")
            continue
        if ds.snapshots and ds.snapshots not in storage.snapshots:
            c.add(f"dataset {ds.name}: no snapshot policy {ds.snapshots}")
        elif ds.snapshot_root:
            try:
                policy = None if ds.received else snapshot_policy(site, ds.name)
            except KeyError:  # an unknown policy above, refused there
                policy = True
            if policy is None:
                c.add(f"dataset {ds.name}: snapshot_root without a snapshot policy")
        if ds.scratch is not None:
            _check_scratch(c, site, ds)
        if ds.homes is not None:
            other = homes_on.setdefault(pool.host, ds.name)
            if other != ds.name:
                c.add(f"dataset {ds.name}: {pool.host} has a homes parent already ({other})")
        for mount in ds.mounts:
            host = site.hosts.get(mount.host)
            if host is None:
                c.add(f"dataset {ds.name}: mount on {mount.host}, which is no host")
            elif host.kind == "vm":
                c.add(f"dataset {ds.name}: mount on {host.name}, a vm; mount slots are a "
                      "container's")
            elif host.name == pool.host:
                c.add(f"dataset {ds.name}: mount on {host.name}, the pool's own host, where "
                      f"it is native at {zfs_dataset(site, ds.name).mountpoint}; no mount row")
            elif host.placement is None or host.placement.parent != pool.host:
                c.add(f"dataset {ds.name}: mount on {host.name}, which does not run on "
                      f"the pool's host {pool.host}")
    for vol in storage.volumes.values():
        if vol.host not in site.hosts:
            c.add(f"volume {vol.name}: no such host {vol.host}")
        for row in vol.mounts:
            guest = site.hosts.get(row.host)
            if guest is None or guest.placement is None or guest.placement.parent != vol.host:
                c.add(f"volume {vol.name}: mount on {row.host}, which is no guest of its host "
                      f"{vol.host}")
    for share in storage.shares.values():
        where = f"share {share.name}"
        check_ref(c, site, share.clients, f"{where} clients")
        for cls in share.classes:
            if cls not in cat.classes:
                c.add(f"{where}: class {cls} is not in the catalogue")
        parent = storage.datasets.get(share.dataset or "")
        homes = parent is not None and parent.homes is not None
        if share.mount_path == HOME_PATH and not homes:
            c.add(f"{where}: mounted at {HOME_PATH} and names no homes parent; its dataset is "
                  "one with a homes block, and each home a dataset of it")
        if homes and share.export_options.get("crossmnt") is False:
            c.add(f"{where}: a share of a homes parent exports every home's dataset; without "
                  "crossmnt a client sees the empty directory beneath each")
        svc = site.services.get(share.service)
        if svc is None:
            c.add(f"{where}: no such service {share.service}")
            continue
        stype = cat.service_types.get(svc.type)
        if stype is None:
            continue  # reported with the service
        if stype.exports is None:
            c.add(f"{where}: service {svc.name} is a {svc.type}, which exports no share")
            continue
        if stype.exports == "nfs" and (share.sec is None or share.smb):
            c.add(f"{where}: an nfs share states sec and no smb block")
        if stype.exports == "smb" and (share.sec is not None or share.binds):
            c.add(f"{where}: an smb share has no sec and no binds")
        if stype.exports == "smb" and share.export_options:
            c.add(f"{where}: an smb share takes no nfs options")
        _check_xprtsec(c, site, share, stype.exports)
        if svc.provider_host is None:
            c.add(f"{where}: service {svc.name} is provided by a class; a share needs one host")
            continue
        if not svc.endpoints or not svc.endpoints[0].segments:
            c.add(f"{where}: service {svc.name} names no segment its clients mount from")
        if share.dataset is not None:
            ds = storage.datasets.get(share.dataset)
            pool = storage.pools.get(share.dataset.split("/")[0]) if ds else None
            if ds is None:
                c.add(f"{where}: no dataset {share.dataset}")
            elif pool is not None and pool.host == svc.provider_host:
                # Served by the pool's own host: the native mount is the export.
                native = zfs_dataset(site, ds.name).mountpoint
                if share.export != native:
                    c.add(f"{where}: dataset {share.dataset} is native on {svc.provider_host} "
                          f"at {native}; the export is that path")
            elif not any(m.host == svc.provider_host and m.path == share.export
                         and (ds.homes is None or m.subdir is None) for m in ds.mounts):
                c.add(f"{where}: dataset {share.dataset} is not mounted at {share.export} "
                      f"on {svc.provider_host}"
                      f"{', whole and not a subdirectory of it' if ds.homes else ''}")
    _check_backups(c, site)


def _check_scratch(c: Check, site: Site, ds: Dataset) -> None:
    """nfs-scratch: rebuildable state, never kept: no snapshots, no backup, no home or
    receive; and no zfs backup root above it, whose every run would read it."""
    where = f"dataset {ds.name}"
    for flag, why in ((ds.backup, "backup"), (ds.snapshots, "snapshots"),
                      (ds.snapshot_root, "snapshot_root"), (ds.homes, "homes"),
                      (ds.received, "received"), (ds.parent, "parent")):
        if flag:
            c.add(f"{where}: a scratch dataset holds rebuildable state only; no {why}")
    for entry in site.backups.entries.values():
        if entry.source[0] == "zfs":
            for root in entry.source[1]:
                if ds.name.startswith(root + "/"):
                    c.add(f"{where}: under root {root} of backup {entry.name}, which would read "
                          "it on every run; place the scratch dataset outside the backup roots")
    for share in site.storage.shares.values():
        svc = site.services.get(share.service)
        stype = site.catalogue.service_types.get(svc.type) if svc else None
        if share.dataset == ds.name and stype is not None and stype.exports != "nfs":
            c.add(f"share {share.name}: dataset {ds.name} is a scratch dataset, served over "
                  "nfs only")


def _check_xprtsec(c: Check, site: Site, share: Share, protocol: str) -> None:
    """site-ca: an NFS share's transport security, from the site CA. Without a realm there is
    no Kerberos, so `sec=sys` with TLS is acceptable only inside mutual TLS, where the client's
    certificate admits it and the uid it sends is trusted because no person has root on a
    client that they lack on the server. A plain share (`xprtsec: none`) always loads, so a
    site can move its shares to mtls one at a time; `open_nfs_shares` lists each plain
    `sec=sys` one as a finding."""
    where = f"share {share.name}"
    if share.xprtsec == "none":
        return
    if protocol != "nfs":
        c.add(f"{where}: an smb share takes no xprtsec")
        return
    if share.sec == "sys" and share.xprtsec != "mtls" and backend(site) != "directory":
        c.add(f"{where}: sec sys on a site without Kerberos needs xprtsec mtls, not "
              f"{share.xprtsec}")
    if share.xprtsec == "mtls":
        server = site.services[share.service].provider_host if share.service in \
            site.services else None
        for host in sorted(share_clients(site, share)):
            if grants := root_grants(site, host, server=server):
                c.add(f"{where}: {host} mounts it, but grant {grants[0]} gives a person root "
                      "there that the server does not; a host where a person has root is no "
                      "AUTH_SYS client")


def open_nfs_shares(site: Site) -> list[str]:
    """The check findings of plain `sec=sys` NFS shares on a site without Kerberos: allowed
    there, and never silent; each names what closes it."""
    if backend(site) == "directory":
        return []
    cat = site.catalogue
    return [f"share {s.name}: unauthenticated, unencrypted NFS: any host on the client set "
            "may mount as any uid; xprtsec mtls closes it"
            for s in sorted(site.storage.shares.values(), key=lambda s: s.name)
            if s.sec == "sys" and s.xprtsec == "none" and s.service in site.services
            and (t := cat.service_types.get(site.services[s.service].type)) is not None
            and t.exports == "nfs"]


def _check_cold_restore(c: Check, site: Site, entry: BackupEntry) -> None:
    """A second host proves a restic repository the entry's own host writes: one the kit's restic
    engine writes, and a host whose own backup role keeps restic and the kit's program."""
    from .backup_plan import ENGINE_OF_TARGET, seconds

    where = f"backup {entry.name} cold_restore"
    host = entry.cold_restore["host"]
    if host not in site.hosts:
        c.add(f"{where}: no such host {host}")
    elif host == entry.host:
        c.add(f"{where}: host {host} owns the entry; the proof is of a host that does not "
              "(verify is the entry's own)")
    else:
        foreign = sorted(e.name for e in site.backups.entries.values() if e.host == host
                         and e.settings.get("engine", ENGINE_OF_TARGET[e.target[0]]) != "restic")
        if foreign:
            c.add(f"{where}: host {host} runs backup {', '.join(foreign)} on another engine than "
                  "restic, and the backup role would remove the restic and the program this "
                  "host's cold restore needs; name a host without them")
    if entry.target[0] != "restic" or entry.settings.get("engine", "restic") != "restic":
        c.add(f"{where}: only an entry the restic engine writes to a restic repository takes it")
    for key in ("timeout", "stale_after", "lock_wait"):
        if key in entry.cold_restore:
            try:
                seconds(entry.cold_restore[key], f"{where} {key}")
            except ModelError as exc:
                c.problems += exc.problems


def _check_backups(c: Check, site: Site) -> None:
    from .backup_plan import writer_problems

    backups = site.backups
    providers = site.info.providers
    c.problems += writer_problems(site)
    c.problems += offsite_problems(site)
    c.problems += mac_problems(site)
    for repo in backups.repositories.values():
        if providers.get(repo.provider, {}).get("type") != "offsite-backup":
            c.add(f"repository {repo.name}: provider {repo.provider} is no offsite-backup "
                  "provider of site.yml")
    for entry in backups.entries.values():
        where = f"backup {entry.name}"
        if entry.host not in site.hosts:
            c.add(f"{where}: no such host {entry.host}")
        kind, value = entry.source
        if kind == "zfs":
            for root in value:
                pool = site.storage.pools.get(root.split("/")[0])
                if pool is None:
                    c.add(f"{where}: root {root} is on no pool")
                elif pool.host != entry.host:
                    c.add(f"{where}: root {root} is on {pool.host}, not on {entry.host}")
        elif kind == "service":
            svc = site.services.get(value)
            stype = site.catalogue.service_types.get(svc.type) if svc else None
            if svc is None:
                c.add(f"{where}: no such service {value}")
            elif stype is not None and stype.restore is None:
                c.add(f"{where}: service {value} is a {svc.type}, whose type declares no "
                      "restore")
        elif kind == "tree":
            # A tree is read live, a dataset from its snapshot: the modelled one wins.
            mounted = {zfs_dataset(site, d.name).mountpoint: d.name
                       for d in site.storage.datasets.values()
                       if site.storage.pools.get(d.name.split("/")[0]) is not None
                       and site.storage.pools[d.name.split("/")[0]].host == entry.host}
            for path in value:
                if not path.startswith("/"):
                    c.add(f"{where}: tree {path} is not an absolute path")
                elif path.rstrip("/") in mounted:
                    c.add(f"{where}: tree {path} is the mountpoint of dataset "
                          f"{mounted[path.rstrip('/')]}; back the dataset up from its snapshot "
                          "(source zfs)")
        tkind, tvalue = entry.target
        if tkind == "restic" and tvalue not in backups.repositories:
            c.add(f"{where}: no repository {tvalue}")
        if tkind == "zpool_class" and tvalue not in backups.pool_classes:
            c.add(f"{where}: no pool class {tvalue}")
        if entry.cold_restore:
            _check_cold_restore(c, site, entry)
    for rep in replicas(site):
        where = f"pool {rep.pool}"
        pool = site.storage.pools[rep.pool]
        source = site.storage.pools.get(rep.source or "")
        if source is None:
            c.add(f"{where}: a replica of entry {rep.entry}, whose zfs roots name no one "
                  "source pool to share the key of")
        elif pool.key != "file" or source.key != "file":
            c.add(f"{where}: a replica of {source.name} (entry {rep.entry}) opens with its "
                  f"file key; both say key: file (here {pool.key}, {source.name} {source.key})")
    roots = tuple(r for e in backups.entries.values() if e.source[0] == "zfs"
                  for r in e.source[1])
    for ds in site.storage.datasets.values():
        if ds.backup and not _under(ds.name, roots):
            c.add(f"dataset {ds.name}: backup is set, but no backup entry's zfs roots hold it")
    for svc in site.services.values():
        if svc.backup is None:
            continue
        entry = backups.entries.get(svc.backup)
        if entry is None:
            c.add(f"service {svc.name}: backup {svc.backup} is no entry of backups.yml")
        elif entry.source != ("service", svc.name):
            c.add(f"service {svc.name}: backup {svc.backup} does not take the service as its "
                  "source")
