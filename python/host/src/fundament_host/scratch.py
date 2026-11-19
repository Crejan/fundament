"""A NAS scratch dataset on its pool's host: dedup, the per-user quotas and the usage metrics.

The NFS server makes `<export>/<login>` for every person; this host reads the on-disk owner of
each top-level directory and sets `userquota@<uid>` from it. It never resolves a login (a pool
host is often no member of the directory), and an id-shifted container's directory carries the
id ZFS accounts. A uid holding a quota without a directory any more (an offboarded person's) has
it cleared.

Traps:

- An unmounted dataset shows its empty mountpoint: read as "no directories", every quota would
  be cleared. A dataset that is not mounted where the settings say fails, untouched.
- `dedup=on` before OpenZFS 2.3 is the legacy table, which grows without bound and lives in RAM;
  2.3's fast dedup caps it with the pool's `dedup_table_quota`. Older ZFS is refused before
  anything changes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import stat
import sys
import time
from typing import Any

from .metrics import Metric, metric, write_metrics
from .query import CommandFailed, Tool, tool
from .settings import SettingsError, load_settings

SETTINGS = "/etc/fundament/scratch.json"
SCHEMA: dict[str, Any] = {
    # on-host dataset -> {mountpoint, pool, quota (bytes), dedup, dedup_table_quota}
    "datasets": dict,
    "metrics_file": str,
    "zfs_command": (str, "/usr/sbin/zfs"),
    "zpool_command": (str, "/usr/sbin/zpool"),
    "zfs_version_file": (str, "/sys/module/zfs/version"),
    "timeout_sec": (int, 300),
}
FAST_DEDUP = (2, 3)
_VERSION = re.compile(r"(?:zfs-)?(\d+)\.(\d+)")


class Refused(Exception):
    """A dataset the program will not touch; the text says why."""


def zfs_version(text: str) -> tuple[int, int] | None:
    found = _VERSION.match(text.strip())
    return (int(found[1]), int(found[2])) if found else None


def owners(mountpoint: str) -> dict[int, str]:
    """uid -> directory name of each top-level directory; a symlink, a file and root's own
    entries are no person's. Two directories of one uid: the first by name."""
    out: dict[int, str] = {}
    for name in sorted(os.listdir(mountpoint)):
        info = os.lstat(os.path.join(mountpoint, name))
        if stat.S_ISDIR(info.st_mode) and info.st_uid != 0:
            out.setdefault(info.st_uid, name)
    return out


def userspace(zfs: Tool, dataset: str) -> dict[int, tuple[int, int | None]]:
    """uid -> (used bytes, quota bytes or None) of every POSIX user ZFS accounts."""
    out: dict[int, tuple[int, int | None]] = {}
    for line in zfs.lines("userspace", "-Hpn", "-t", "posixuser", "-o", "name,used,quota",
                          dataset):
        uid, used, quota = line.split("\t")
        out[int(uid)] = (int(used), None if quota in ("none", "-", "0") else int(quota))
    return out


def _mounted(zfs: Tool, dataset: str, mountpoint: str) -> None:
    mounted, where = zfs.lines("get", "-H", "-o", "value", "mounted,mountpoint", dataset)
    if mounted != "yes" or where != mountpoint:
        raise Refused(f"{dataset}: not mounted at {mountpoint} (mounted {mounted}, at {where});"
                      " an empty mountpoint would clear every quota")


def plan(dataset: str, spec: dict[str, Any], found: dict[int, str],
         accounted: dict[int, tuple[int, int | None]], dedup: str,
         table_quota: str | None) -> list[tuple[str, list[str]]]:
    """The changes, each a description and the zfs or zpool arguments."""
    out: list[tuple[str, list[str]]] = []
    want = "on" if spec["dedup"] else "off"
    if (dedup != "off") != spec["dedup"]:
        out.append((f"{dataset}: dedup {dedup} -> {want}",
                    ["zfs", "set", f"dedup={want}", dataset]))
    if spec["dedup"] and table_quota != spec["dedup_table_quota"]:
        out.append((f"{spec['pool']}: dedup_table_quota {table_quota} -> "
                    f"{spec['dedup_table_quota']}",
                    ["zpool", "set", f"dedup_table_quota={spec['dedup_table_quota']}",
                     spec["pool"]]))
    for uid, name in sorted(found.items()):
        if accounted.get(uid, (0, None))[1] != spec["quota"]:
            out.append((f"{dataset}: {name} (uid {uid}) quota {spec['quota']}",
                        ["zfs", "set", f"userquota@{uid}={spec['quota']}", dataset]))
    for uid, (_used, quota) in sorted(accounted.items()):
        if quota is not None and uid not in found:
            out.append((f"{dataset}: uid {uid} has no directory; quota cleared",
                        ["zfs", "set", f"userquota@{uid}=none", dataset]))
    return out


def converge(cfg: dict[str, Any], check: bool) -> list[str]:
    tools = {name: tool(cfg[f"{name}_command"], timeout=cfg["timeout_sec"])
             for name in ("zfs", "zpool")}
    if any(spec["dedup"] for spec in cfg["datasets"].values()):
        with open(cfg["zfs_version_file"], encoding="utf-8") as handle:
            text = handle.read().strip()
        version = zfs_version(text)
        if version is None or version < FAST_DEDUP:
            raise Refused(f"dedup needs OpenZFS {'.'.join(map(str, FAST_DEDUP))} or later "
                          f"(fast dedup, a capped table); this host runs {text or 'unknown'}")
    steps: list[tuple[str, list[str]]] = []
    for dataset, spec in sorted(cfg["datasets"].items()):
        _mounted(tools["zfs"], dataset, spec["mountpoint"])
        dedup = tools["zfs"].one("get", "-H", "-o", "value", "dedup", dataset)
        table_quota = tools["zpool"].one("get", "-Hp", "-o", "value", "dedup_table_quota",
                                         spec["pool"]) if spec["dedup"] else None
        steps += plan(dataset, spec, owners(spec["mountpoint"]),
                      userspace(tools["zfs"], dataset), dedup, table_quota)
    if not check:
        for _what, (name, *args) in steps:
            tools[name].lines(*args)  # raises on a non-zero exit: no change is assumed
    return [what for what, _argv in steps]


def quota_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-scratch-quota", description=__doc__)
    parser.add_argument("--settings", default=SETTINGS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="say what would change")
    mode.add_argument("--apply", action="store_true", help="change it")
    args = parser.parse_args(argv)
    try:
        changed = converge(load_settings(args.settings, SCHEMA), args.check)
    except (Refused, SettingsError, CommandFailed, OSError) as failure:
        print(f"fundament-scratch-quota: {failure}", file=sys.stderr)
        return 2 if isinstance(failure, Refused) else 1
    print(json.dumps({"changed": changed}))
    return 0


def usage(cfg: dict[str, Any]) -> list[Metric]:
    zfs = tool(cfg["zfs_command"], timeout=cfg["timeout_sec"])
    used_help = "Bytes a person's files take in a scratch dataset (zfs userspace)."
    quota_help = "A person's userquota in a scratch dataset, bytes."
    out = [metric("fundament_scratch_exporter_run_timestamp_seconds",
                  "Unix timestamp of the last scratch exporter run.", int(time.time())),
           metric("fundament_scratch_used_bytes", used_help, None),
           metric("fundament_scratch_quota_bytes", quota_help, None)]
    for dataset, spec in sorted(cfg["datasets"].items()):
        try:
            _mounted(zfs, dataset, spec["mountpoint"])
        except Refused:
            continue  # absent series: the alert sees no number rather than an old one
        accounted = userspace(zfs, dataset)
        for uid, name in sorted(owners(spec["mountpoint"]).items()):
            used, quota = accounted.get(uid, (0, None))
            labels = {"dataset": dataset, "user": name}
            out.append(metric("fundament_scratch_used_bytes", used_help, used, labels))
            if quota is not None:
                out.append(metric("fundament_scratch_quota_bytes", quota_help, quota, labels))
    return out


def exporter_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-scratch-exporter", description=__doc__)
    parser.add_argument("--settings", default=SETTINGS)
    args = parser.parse_args(argv)
    cfg = load_settings(args.settings, SCHEMA)
    write_metrics(cfg["metrics_file"], usage(cfg))
    return 0
