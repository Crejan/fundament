"""The zfs_send engine of fundament-backup: ZFS datasets replicated with syncoid
into the pools of a class - rotating drives, of which whichever is attached
takes the backup.

The target is the class, not a pool: drives rotate, so freshness is per
dataset and class, and a drive that is away never ages into an alert. A run
succeeds when every source reached at least one attached pool; no attached
pool is a failure.

The pools of the class exist on this host only for the length of a verb.
Every verb imports them, works, and exports them again on every way out,
a signal included: a pool left imported is the one failure this must not
create, and one found imported (a run that was killed) is exported by the
next verb that runs. That is also why every verb takes the class's own lock.
A child that outlives its deadline would hold the pool busy at the export;
fundament_host.run ends the child's whole process group for that reason.

Two locks, both waited for and never skipped:

  class  every verb, for its whole length.
  group  the entry's `lock_group`, shared with the off-site run, which holds
         it for one dataset at a time. Held for the sync and the prune; a
         scrub does not take it, it only reads the pool.

Retention on the pools is sanoid's (its destination template); the prune is
the tail of a run, because the pools are imported only then.
"""

import contextlib
import datetime
import logging
import os
import re
import shlex
import shutil
import time

from fundament_host import (
    CommandFailed,
    backup,
    lock,
    metric,
    parse_metrics,
    tool,
    write_metrics,
    zfs,
)
from fundament_host import run as run_command

from . import verify as backup_verify

DEFAULTS = {
    "zfs_command": "/usr/sbin/zfs",
    "zpool_command": "/usr/sbin/zpool",
    "syncoid_command": "syncoid",
    "sanoid_command": "sanoid",
    "mount_command": "mount",
    "umount_command": "umount",
    "cp_command": "cp",
    "command_timeout_sec": 60,
    "prune_timeout_sec": 300,
}
REQUIRED = (
    "source",
    "target",
    "writer",
    "pool_prefix",
    "pool_lock",
    "group_lock",
    "lock_wait_sec",
    "read_lock_wait_sec",
    "sync_timeout_sec",
    "ledger_file",
    "check_file",
    "scrub_file",
    "scratch_dir",
    "check",
    "verify",
)
SCRUB_DONE = re.compile(
    r"scrub repaired .* with (\d+) errors on (.+)$", re.M
)  # printed for a completed scrub only
# the snapshots both sides keep: syncoid's own sync snapshots are gone from the source by the next
# sync
SANOID_PREFIX = "autosnap_"
# The status collector publishes these families for every other pool, under these HELP texts.
SCRUB_HELP = {
    "zfs_pool_last_scrub_timestamp": (
        "Completion time of the last scrub (0 = never, or a scrub is running)"
    ),
    "zfs_pool_last_scrub_errors": "Unrepairable errors reported by the last completed scrub",
}

log = logging.getLogger("fundament-backup")


def _command(cfg: dict, name: str, timeout=None):
    return tool(cfg[name + "_command"], timeout=timeout or cfg["command_timeout_sec"])


def _class(cfg: dict, zpool, *, or_none: bool = False) -> list:
    """The imported pools of the class. `or_none` on a way out, where a
    listing that failed must not keep the rest of the cleanup from running."""
    listing = ("list", "-H", "-o", "name")
    names = zpool.lines(*listing, default=[]) if or_none else zpool.lines(*listing)
    return [name for name in names if name.startswith(cfg["pool_prefix"])]


@contextlib.contextmanager
def attached(cfg: dict, wait_sec: float, *, readonly: bool = False, stuck: list | None = None):
    """The class's lock, and its pools imported for the block: the names of
    the ONLINE ones. Every ONLINE pool of the class is exported afterwards;
    one that stays imported is named in `stuck`."""
    stuck = [] if stuck is None else stuck
    zpool, prefix = _command(cfg, "zpool"), cfg["pool_prefix"]
    with lock(cfg["pool_lock"], wait_sec=wait_sec):
        try:
            # By name, never `import -a`: a foreign transfer disk is not this host's to import.
            offered = zpool.run(
                "import"
            )  # exits 1 with nothing to import; only silence is a failure
            if offered.timed_out or not offered.started:
                raise CommandFailed.of([zpool.binary, "import"], offered, timeout=zpool.timeout)
            for pool in (
                name
                for name in re.findall(r"^\s*pool: (\S+)", offered.stdout, re.M)
                if name.startswith(prefix)
            ):
                zpool.succeeded("import", "-N", *(["-o", "readonly=on"] if readonly else []), pool)
            here = _class(cfg, zpool)
            online = [
                pool
                for pool in here
                if zpool.one("list", "-H", "-o", "health", pool, default="") == "ONLINE"
            ]
            for pool in sorted(set(here) - set(online)):
                log.warning("%s is attached and not ONLINE: left out", pool)
            for pool in online:
                _command(cfg, "zfs").run("load-key", pool)  # already loaded is its usual answer
            yield online
        finally:
            for pool in _class(cfg, zpool, or_none=True):
                # An export of a suspended pool blocks in the kernel: it is left for a hand.
                if zpool.one("list", "-H", "-o", "health", pool, default="") != "ONLINE":
                    log.error("%s is imported and not ONLINE: not exported", pool)
                    stuck.append(pool)
                elif not zpool.succeeded("export", pool) and not zpool.succeeded(
                    "export", "-f", pool
                ):
                    log.error("%s could not be exported and stays imported", pool)
                    stuck.append(pool)
            if cfg.get("status_exporter_command"):
                # So the pools leave the status collector's file now, not at its next pass.
                tool(cfg["status_exporter_command"], timeout=120).succeeded()


def _copy(dataset: str, root: str, pool: str) -> str:
    """Where syncoid -r puts `dataset` of `root` on `pool`."""
    return pool + "/" + root.rsplit("/", 1)[-1] + dataset[len(root) :]


def run(cfg: dict) -> int:
    target, zfs_bin = cfg["target"], _command(cfg, "zfs")
    syncoid = _command(cfg, "syncoid", cfg["sync_timeout_sec"])
    by_root, failed = {}, 0
    for root in cfg["source"]["zfs"]:
        try:
            by_root[root] = zfs.datasets(zfs_bin, root)
        except CommandFailed as silent:
            log.error("%s", silent)
            failed += 1
    listed = [dataset for datasets in by_root.values() for dataset in datasets]
    pairs = backup.ledger(cfg["ledger_file"])
    if not failed:  # a pair is retired only against a listing that answered in full
        pairs.retain(target, listed)
        pairs.drop_targets([target])
    try:
        with attached(cfg, float(cfg["lock_wait_sec"])) as pools:
            if not pools:
                log.error(
                    "no pool of %s is attached and ONLINE: nothing was backed up",
                    cfg["pool_prefix"],
                )
                return 1
            held = (
                lock(cfg["group_lock"], wait_sec=float(cfg["lock_wait_sec"]))
                if cfg["group_lock"]
                else contextlib.nullcontext()
            )
            with held:
                for root, datasets in by_root.items():
                    took = [
                        pool
                        for pool in pools
                        if syncoid.succeeded(
                            "-r", "--recvoptions=-u", root, _copy(root, root, pool)
                        )
                    ]
                    log.log(
                        logging.INFO if took else logging.ERROR,
                        "%s synced to %s",
                        root,
                        ", ".join(took) or "no pool",
                    )
                    failed += not took
                    for dataset in datasets:
                        # syncoid reports no byte count; 0 keeps the family, the freshness is what
                        # counts
                        pairs.succeeded(dataset, target, time.time(), 0) if took else pairs.failed(
                            dataset, target, time.time()
                        )
                    pairs.write()  # after each root: a run stopped later keeps what reached a drive
                if not _command(cfg, "sanoid", cfg["prune_timeout_sec"]).succeeded(
                    "--prune-snapshots"
                ):
                    log.warning("the destination prune did not finish; the next run tries again")
    finally:
        pairs.close(
            target, listed, time.time()
        )  # no drive, no lock, a root never reached: each is a failed pair
    return 1 if failed or not listed else 0


def prune(cfg: dict, dry_run: bool) -> int:
    """By hand only: the timer's prune is the tail of `run`."""
    if dry_run:
        log.error("sanoid has no dry run for a destination prune")
        return 1
    with attached(cfg, float(cfg["lock_wait_sec"])) as pools:
        return (
            0
            if pools
            and _command(cfg, "sanoid", cfg["prune_timeout_sec"]).succeeded("--prune-snapshots")
            else 1
        )


def _scrubbed(status: str):
    """(completion time, errors) of the last completed scrub, or None."""
    found = SCRUB_DONE.search(status)
    try:
        return found and (
            int(
                time.mktime(time.strptime(" ".join(found.group(2).split()), "%a %b %d %H:%M:%S %Y"))
            ),
            int(found.group(1)),
        )
    except ValueError:
        log.warning("a scrub completed and its date is not one this reads: %r", found.group(2))
        return None


def check(cfg: dict) -> int:
    """A scrub of every attached pool, inside the declared time. One that
    does not finish is cancelled, not paused: a paused scrub survives the
    export and nothing resumes it. Its pool keeps the completion it had, so
    it ages into the overdue scrub alert instead of reading as never scrubbed."""
    declared = cfg["check"]
    zpool = _command(cfg, "zpool")
    began, until = time.time(), time.monotonic() + float(declared["timeout_sec"])
    try:
        with open(cfg["scrub_file"], encoding="utf-8") as handle:
            known = {
                (m.name, m.labels.get("pool")): m.value
                for m in parse_metrics(handle.read())
                if m.value is not None
            }
    except (OSError, ValueError):
        known = {}
    results, clean, still = (
        {},
        True,
        [],
    )  # still: a pool that stayed imported is the status collector's to publish
    with attached(cfg, float(declared["lock_wait_sec"]), stuck=still) as pools:
        for pool in pools:
            before = zpool.run("status", pool)
            if (
                not before.ok
                or "scrub in progress" not in before.stdout
                and not zpool.succeeded("scrub", pool)
            ):
                clean = False
                continue
            left = until - time.monotonic()
            if left <= 0 or not tool(cfg["zpool_command"], timeout=left).succeeded(
                "wait", "-t", "scrub", pool
            ):
                log.warning(
                    "the scrub of %s did not finish inside %ss: cancelled so the pool can be "
                    "exported",
                    pool,
                    declared["timeout_sec"],
                )
                zpool.succeeded("scrub", "-s", pool)
                clean = False
                continue
            results[pool] = _scrubbed(zpool.run("status", pool).stdout)
            clean = clean and results[pool] is not None and results[pool][1] == 0
    took = time.time() - began
    scrubs = []
    for index, (family, text) in enumerate(SCRUB_HELP.items()):
        values = {
            **{pool: value for (name, pool), value in known.items() if name == family},
            **{pool: done[index] for pool, done in results.items() if done},
        }
        scrubs += [metric(family, text, None)] + [
            # `target` tells a rotation pool's scrub from the status collector's pools
            metric(family, text, int(value), {"pool": pool, "target": cfg["target"]})
            for pool, value in sorted(values.items())
            if pool not in still
        ]
    write_metrics(cfg["scrub_file"], scrubs)
    sound = clean and bool(results)
    backup_verify.check_metrics(
        cfg,
        sound=sound,
        began=began,
        took=took,
        errors=sum(done[1] for done in results.values() if done),
    )
    log.log(
        logging.INFO if sound else logging.ERROR,
        "scrubbed %s in %ds: %s",
        ", ".join(results) or "no pool",
        took,
        "clean" if sound else "not clean, or not finished",
    )
    return 0 if sound else 1


def _one_pool(pools: list, asked: str) -> str:
    """The pool a read verb works on: the one asked for, or the only one."""
    if asked in pools or (not asked and len(pools) == 1):
        return asked or pools[0]
    raise CommandFailed(
        ["--pool", asked or "?"],
        f"does not name one attached pool; attached: {', '.join(pools) or 'none'}",
        answered=True,
    )


def snapshots(cfg: dict, pool: str) -> int:
    with attached(cfg, float(cfg["read_lock_wait_sec"]), readonly=True) as pools:
        for name in _command(cfg, "zfs").lines(
            "list",
            "-H",
            "-t",
            "snapshot",
            "-o",
            "name",
            "-s",
            "creation",
            "-r",
            _one_pool(pools, pool),
        ):
            print(name)
    return 0


def _mounted(cfg: dict, snapshot: str, where: str):
    return backup_verify.mounted(_command(cfg, "mount"), _command(cfg, "umount"), snapshot, where)


def restore(cfg: dict, snapshot: str, path: str, into: str, as_dataset: str, hours: float) -> int:
    """`snapshot` as `snapshots` prints it (pool/dataset@name). Files are
    copied out of it into an empty directory; --as-dataset sends the whole
    dataset back as a NEW dataset, outside every dataset this entry backs
    up. Swapping either in is by hand."""
    zfs_bin, deadline = _command(cfg, "zfs"), hours * 3600
    if bool(into) == bool(as_dataset):
        log.error("name one of --into <dir> and --as-dataset <name>")
        return 1
    if into:
        backup_verify.empty_target(cfg, into)
    elif zfs_bin.run("list", "-H", "-o", "name", as_dataset).ok:
        log.error(
            "%s exists: a dataset comes back as a new one, and is swapped in by hand", as_dataset
        )
        return 1
    elif any(
        as_dataset == root or as_dataset.startswith(root + "/") for root in cfg["source"]["zfs"]
    ):
        log.error(
            "%s would be a child of a dataset this backup reads, snapshotted and backed up "
            "with it: name one beside it",
            as_dataset,
        )
        return 1
    with attached(cfg, float(cfg["read_lock_wait_sec"]), readonly=True) as pools:
        _one_pool(pools, snapshot.split("/", 1)[0])
        if as_dataset:
            done = run_command(
                [
                    "sh",
                    "-c",
                    f"{shlex.quote(cfg['zfs_command'])} send {shlex.quote(snapshot)} | "
                    f"{shlex.quote(cfg['zfs_command'])} receive -u {shlex.quote(as_dataset)}",
                ],
                timeout=deadline,
            )
        else:
            os.makedirs(into, exist_ok=True)
            with _mounted(
                cfg, snapshot, os.path.join(cfg["scratch_dir"], "restore-" + cfg["name"])
            ) as tree:
                source = backup_verify.inside(tree, path) if path else tree + "/."
                done = _command(cfg, "cp", deadline).run("-a", source, into)
    where = as_dataset or into
    if done.timed_out:
        log.error(
            "the deadline of %gh ended the restore: %s holds a part of it; remove that and run "
            "again with a longer --hours",
            hours,
            where,
        )
    elif not done.ok:
        log.error(
            "%s of %s was NOT restored: %s",
            path or "all",
            snapshot,
            " ".join(done.stderr.split())[:300],
        )
    else:
        log.info(
            "%s of %s is in %s%s",
            path or "all",
            snapshot,
            where,
            " (unmounted)" if as_dataset else "",
        )
    return 0 if done.ok else 1


def verify(cfg: dict, dry_run: bool) -> int:
    """One file per dataset out of an attached pool's copy, against the same
    snapshot on the source: syncoid replicates snapshots by name."""
    declared, zfs_bin = cfg["verify"], _command(cfg, "zfs")
    by_root = {
        dataset: root for root in cfg["source"]["zfs"] for dataset in zfs.datasets(zfs_bin, root)
    }
    chosen = backup_verify.quarter_rotation(
        sorted(by_root), int(declared["datasets"]), datetime.date.today()
    )
    scratch = os.path.join(cfg["scratch_dir"], "verify-" + cfg["name"])
    began, results = time.monotonic(), {}
    with attached(cfg, float(declared["lock_wait_sec"]), readonly=True) as pools:
        if not pools:
            raise CommandFailed(
                [cfg["zpool_command"], "import"],
                why=f"offers no pool of {cfg['pool_prefix']}: nothing to verify",
            )
        for dataset in chosen:
            copy = _copy(dataset, by_root[dataset], pools[0])
            try:
                held = zfs.newest_snapshot(zfs_bin, copy, prefix=SANOID_PREFIX, default=[])
                root = held and backup_verify.snapshot_dir(
                    zfs_bin, dataset + "@" + held.partition("@")[2]
                )
                source = root and backup_verify.pick_file(root)
                if not held:
                    results[dataset] = backup_verify.FAILED, f"{pools[0]} holds no snapshot of it"
                elif not source:
                    results[dataset] = (
                        backup_verify.SKIPPED,
                        "its snapshot is gone from the source, or holds no file within the "
                        "scan budget",
                    )
                else:
                    with _mounted(cfg, held, scratch) as tree:
                        same = backup_verify.sha256(source) == backup_verify.sha256(
                            backup_verify.inside(tree, os.path.relpath(source, root))
                        )
                    results[dataset] = (
                        (backup_verify.VERIFIED, os.path.relpath(source, root))
                        if same
                        else (backup_verify.FAILED, "checksum mismatch")
                    )
            except (CommandFailed, OSError) as broken:
                results[dataset] = backup_verify.FAILED, str(broken)
    shutil.rmtree(scratch, ignore_errors=True)
    return backup_verify.conclude(cfg, results, time.monotonic() - began, dry_run)


def mount(cfg: dict) -> int:
    log.error(
        "%s is a pool class: `snapshots` and `restore` reach it; there is no tree to mount",
        cfg["target"],
    )
    return 1


def unlock(cfg: dict) -> int:
    log.error(
        "%s is a pool class and holds no restic lock; a pool left imported is exported by the "
        "next verb that runs",
        cfg["target"],
    )
    return 1


unmount = mount
