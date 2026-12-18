"""The restic engine of fundament-backup: a source read into a restic repository.

Two locks, both waited for and never skipped:

  repository  every verb, for as long as it works on the target. A backup
              and a prune never meet, and a restore waits for either.
  group       the entry's `lock_group`, shared with whatever else works on
              the same snapshots (the local replica). Held for one dataset at a
              time - newest snapshot, mount, restic, unmount - and given up
              between two datasets, so the other waits for one dataset at most.

A ZFS source is read from each dataset's newest snapshot, mounted read-only at
<mount_root>/<dataset>: the path is what restic groups snapshots by, so it
does not change between runs. A dataset fails, and the run with it, when zfs
did not answer, it has no snapshot, the mount failed or restic ended in
anything but success; the run goes on to the next. No source, or a source
whose listing did not answer, fails the run too: silence is never "nothing to
back up". The repository is never initialised from here.

A tree source is a directory read live, under its own path, same repository
and ledger, no snapshot and no group lock: what is no dataset (a cluster's
configuration, a guest's root filesystem directories). A tree that is a
dataset's mountpoint is refused at load in favour of the dataset.

A dump source is what a service writes on demand, one file from the declared
command's stdout or a directory the command fills (its argument): it is backed
up under the entry's name as its tag, and removed once it is safely in the
repository. An instance whose guard file is missing has never been restored or
bootstrapped, and is not backed up: its empty dump would become the newest
snapshot of a repository that holds the real data.
"""

import contextlib
import datetime
import logging
import os
import shlex
import shutil
import sys
import time

from fundament_host import CommandFailed, backup, lock, restic, tool, zfs
from fundament_host import run as run_command

from . import verify as backup_verify

MOUNTS = "/proc/mounts"
YIELD_SEC = 2  # without the group lock between two datasets: its other taker is woken and takes it

# What the role does not render: where the commands live, how long the short
# ones may take, and the two mount roots (restore procedures name the first).
DEFAULTS = {
    "zfs_command": "/usr/sbin/zfs",
    "restic_command": "restic",
    "mount_command": "mount",
    "umount_command": "umount",
    "command_timeout_sec": 60,
    "repo_timeout_sec": 900,
    "mount_root": "/mnt/restic-snap",
    "browse_root": "/mnt/fundament-backup",
}
# What it renders (fundament_model.backup_plan.backup_settings).
REQUIRED = (
    "source",
    "target",
    "writer",
    "repository",
    "password_file",
    "sftp_command",
    "repo_lock",
    "group_lock",
    "lock_wait_sec",
    "read_lock_wait_sec",
    "dataset_timeout_sec",
    "upload_limit_kib",
    "limit_start_hour",
    "limit_end_hour",
    "ledger_file",
    "check_file",
    "scratch_dir",
    "prune",
    "check",
    "verify",
)

log = logging.getLogger("fundament-backup")


def repo_of(cfg: dict):
    # Typed at a terminal, restic's progress is shown as it comes; under a unit
    # the journal gets its last lines once it has ended.
    return restic.repo(
        cfg["repository"],
        password_file=cfg["password_file"],
        binary=cfg["restic_command"],
        sftp_command=cfg["sftp_command"] or None,
        timeout=cfg["repo_timeout_sec"],
        echo=sys.stderr if sys.stderr.isatty() else None,
    )


def _command(cfg: dict, name: str):
    return tool(cfg[name + "_command"], timeout=cfg["command_timeout_sec"])


def _failed(what: str, done) -> int:
    result = getattr(done, "result", done)
    for line in restic.tail(result).splitlines():
        log.warning("restic: %s", line)
    log.error("%s: restic %s", what, restic.outcome(result))
    return 1


def release_stale_mounts(cfg: dict, umount) -> None:
    """A run that was killed leaves its snapshot mounted; deepest first."""
    root = cfg["mount_root"].rstrip("/") + "/"
    try:
        points = [point for _device, point in _mounts()]
    except OSError as unreadable:
        log.warning("cannot read %s, stale mounts are not released: %s", MOUNTS, unreadable)
        return
    for point in sorted((point for point in points if point.startswith(root)), reverse=True):
        log.warning("unmounting %s, left by a run that did not end", point)
        backup_verify.unmount(umount, point)


def upload_limit(cfg: dict) -> int:
    """KiB/s inside the daytime window, 0 outside it."""
    inside = int(cfg["limit_start_hour"]) <= time.localtime().tm_hour < int(cfg["limit_end_hour"])
    return int(cfg["upload_limit_kib"]) if inside else 0


def backup_dataset(cfg: dict, repo, commands: dict, dataset: str):
    """Back one dataset up under the group lock. The restic result, or a
    string saying why restic was never reached."""
    where = os.path.join(cfg["mount_root"], dataset)
    held = (
        lock(cfg["group_lock"], wait_sec=float(cfg["lock_wait_sec"]))
        if cfg["group_lock"]
        else contextlib.nullcontext()
    )
    with held, contextlib.ExitStack() as stack:
        try:
            snapshot = zfs.newest_snapshot(commands["zfs"], dataset)
        except CommandFailed as silent:
            return str(silent)
        if snapshot is None:
            return "no snapshot"
        try:
            stack.enter_context(
                backup_verify.mounted(commands["mount"], commands["umount"], snapshot, where)
            )
        except CommandFailed as unmounted:
            return str(unmounted)
        log.info("%s: backing up %s", dataset, snapshot)
        excludes = os.path.join(where, ".backup_excludes")
        # The second tag names the snapshot the copy was read from: `verify` compares against it.
        return repo.backup(
            where,
            tags=[dataset, "snap:" + snapshot.partition("@")[2]],
            exclude_file=excludes if os.path.isfile(excludes) else None,
            limit_upload_kib=upload_limit(cfg),
            timeout=float(cfg["dataset_timeout_sec"]),
        )


def backup_tree(cfg: dict, repo, path: str):
    """Back one live directory up. The restic result, or why restic was never reached."""
    if not os.path.isdir(path):
        return "no such directory"
    excludes = os.path.join(path, ".backup_excludes")
    return repo.backup(
        path,
        tags=[path],
        exclude_file=excludes if os.path.isfile(excludes) else None,
        limit_upload_kib=upload_limit(cfg),
        timeout=float(cfg["dataset_timeout_sec"]),
    )


def _discard(path: str) -> None:
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path)
    else:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(path)


def _is_dump(dump: dict, path: str) -> bool:
    if dump["directory"]:
        return os.path.isdir(path) and bool(os.listdir(path))
    return os.path.isfile(path)


def run_dump(cfg: dict, dump: dict) -> int:
    path, target = dump["path"], cfg["target"]
    pairs = backup.ledger(cfg["ledger_file"])
    pairs.retain(target, [path])
    pairs.drop_targets([target])
    try:
        return _run_dump(cfg, dump, pairs)
    finally:
        pairs.close(
            target, [path], time.time()
        )  # no guard, no repository, a lock not had: each is a failed pair


def _run_dump(cfg: dict, dump: dict, pairs) -> int:
    path, target = dump["path"], cfg["target"]
    if dump.get("guard") and not os.path.exists(dump["guard"]):
        log.error(
            "%s is absent: this instance was never restored or bootstrapped, and is not backed up",
            dump["guard"],
        )
        return 1
    repo = repo_of(cfg)
    with lock(cfg["repo_lock"], wait_sec=float(cfg["lock_wait_sec"])):
        repo.unlock()
        if not repo.exists():
            log.error("no repository at %s: it is never initialised from here", target)
            return 1
        os.makedirs(
            os.path.dirname(path), mode=0o700, exist_ok=True
        )  # a dump is the service's whole data
        _discard(path)  # a stale dump must never be backed up when the command fails quietly
        command = dump["command"] + (" " if dump["directory"] else " > ") + shlex.quote(path)
        dumped = run_command(
            ["sh", "-c", "umask 077; " + command], timeout=float(cfg["dataset_timeout_sec"])
        )
        done = (
            repo.backup(
                path,
                tags=[cfg["name"]],
                limit_upload_kib=upload_limit(cfg),
                timeout=float(cfg["dataset_timeout_sec"]),
            )
            if dumped.ok and _is_dump(dump, path)
            else None
        )
    if done is None or done.outcome != restic.OK:
        if done is None:
            if dumped.ok:
                log.error("the dump command ended well and left no file at %s", path)
            else:
                log.error(
                    "the dump failed: %s",
                    CommandFailed.of(
                        ["sh", "-c", command], dumped, timeout=cfg["dataset_timeout_sec"]
                    ),
                )
            _discard(path)  # what a failed dump left is not a dump
        else:
            _failed(f"backup of {path}", done)
        return 1
    pairs.succeeded(path, target, time.time(), done.added_bytes)
    _discard(path)  # only once it is in the repository
    log.info(
        "%s: snapshot %s, %s bytes added to %s", path, done.snapshot_id, done.added_bytes, target
    )
    return 0


def run(cfg: dict) -> int:
    if cfg["source"].get("dump"):
        return run_dump(cfg, cfg["source"]["dump"])
    roots, trees = cfg["source"].get("zfs") or [], cfg["source"].get("tree") or []
    if not roots and not trees:
        log.error(
            "%s has no source this engine reads: a run that backs up nothing is not a success",
            cfg["name"],
        )
        return 1
    commands = {name: _command(cfg, name) for name in ("zfs", "mount", "umount")}
    target = cfg["target"]
    failed = backed = 0
    datasets = []
    for root in roots:
        try:
            datasets += zfs.datasets(commands["zfs"], root)
        except CommandFailed as silent:
            log.error("%s", silent)
            failed += 1
    datasets += list(trees)  # a tree is a source like a dataset: one pair, one tag
    pairs = backup.ledger(cfg["ledger_file"])
    if not failed:  # a pair is retired only against a listing that answered in full
        for source, old_target in pairs.retain(target, datasets) + pairs.drop_targets([target]):
            log.info("%s to %s is no longer declared: its pair is retired", source, old_target)
    try:
        repo = repo_of(cfg)
        with lock(cfg["repo_lock"], wait_sec=float(cfg["lock_wait_sec"])):
            release_stale_mounts(
                cfg, commands["umount"]
            )  # first: it must not wait for a repository that cannot be asked
            repo.unlock()  # a run killed at its timeout leaves its repository lock behind
            if not repo.exists():
                log.error("no repository at %s: it is never initialised from here", target)
                return 1
            for index, dataset in enumerate(datasets):
                if index and cfg["group_lock"]:
                    time.sleep(YIELD_SEC)
                began = time.monotonic()
                done = (
                    backup_tree(cfg, repo, dataset)
                    if dataset in trees
                    else backup_dataset(cfg, repo, commands, dataset)
                )
                took = time.monotonic() - began
                if isinstance(done, str) or done.outcome != restic.OK:
                    if not isinstance(done, str):
                        for line in restic.tail(done.result).splitlines():
                            log.warning("%s: restic: %s", dataset, line)
                    log.error(
                        "%s: not backed up after %ds: %s",
                        dataset,
                        took,
                        done if isinstance(done, str) else f"restic {done.outcome}",
                    )
                    pairs.failed(dataset, target, time.time())
                    failed += 1
                else:
                    log.info(
                        "%s: snapshot %s in %ds, %s bytes added, %s files and %s directories "
                        "changed",
                        dataset,
                        done.snapshot_id,
                        took,
                        done.added_bytes,
                        done.files,
                        done.dirs,
                    )
                    pairs.succeeded(dataset, target, time.time(), done.added_bytes)
                    backed += 1
                pairs.write()  # after each dataset: a run killed later keeps what it did
    finally:
        pairs.close(
            target, datasets, time.time()
        )  # no repository, a lock not had, a dataset never reached: each is a failed pair
    log.log(
        logging.ERROR if failed else logging.INFO,
        "%d of %d datasets backed up to %s",
        backed,
        len(datasets),
        target,
    )
    return 1 if failed else 0


def prune(cfg: dict, dry_run: bool) -> int:
    policy = cfg["prune"] or {}
    if not policy.get("keep"):
        log.error("%s declares no retention policy: forget is not called without one", cfg["name"])
        return 1
    repo = repo_of(cfg)
    with lock(cfg["repo_lock"], wait_sec=float(policy["lock_wait_sec"])):
        if not dry_run:  # a dry run changes nothing, a stale lock included
            repo.unlock()
        done = repo.forget(
            keep=policy["keep"],
            dry_run=dry_run,
            max_repack=policy.get("max_repack"),
            timeout=float(policy["timeout_sec"]),
        )
    lines = done.stdout.splitlines()
    for line in lines if dry_run else lines[-40:]:
        log.info("%s", line)
    return 0 if restic.outcome(done) == restic.OK else _failed("forget --prune", done)


def check(cfg: dict) -> int:
    """Read the repository back and publish how that went: the rule that
    announces a completed check reads these, and nothing else announces it."""
    declared = cfg["check"]
    if not declared:
        log.error("%s declares no check", cfg["name"])
        return 1
    repo = repo_of(cfg)
    # restic's n/t reads group n of t, always the same packs. Rotated by month,
    # t checks read the repository whole; a fixed n would read one share for ever.
    groups, today = int(declared.get("read_groups") or 0), datetime.date.today()
    subset = f"{(today.year * 12 + today.month) % groups + 1}/{groups}" if groups else None
    with lock(cfg["repo_lock"], wait_sec=float(declared["lock_wait_sec"])):
        began = time.time()
        done = repo.check(read_subset=subset, timeout=float(declared["timeout_sec"]))
        took = time.time() - began
    ok = restic.outcome(done) == restic.OK
    errors = sum(
        1 for line in done.stderr.splitlines() if line.lower().startswith(("error", "fatal"))
    )
    backup_verify.check_metrics(cfg, sound=ok, began=began, took=took, errors=errors)
    if not ok:
        return _failed(f"check of {cfg['target']}", done)
    log.info("%s is sound: checked in %ds (read subset %s)", cfg["target"], took, subset or "none")
    return 0


def _verify_dataset(cfg: dict, repo, zfs_bin, dataset: str, stored, scratch: str) -> tuple:
    if stored is None:
        return backup_verify.FAILED, "the target holds no snapshot of it"
    name = next((tag[5:] for tag in stored.get("tags") or [] if tag.startswith("snap:")), None)
    if name is None:
        return backup_verify.SKIPPED, "backed up before the target recorded which snapshot it read"
    try:
        root = backup_verify.snapshot_dir(zfs_bin, f"{dataset}@{name}")
    except CommandFailed as silent:  # a query that did not answer is not evidence about the dataset
        return backup_verify.FAILED, str(silent)
    source = root and backup_verify.pick_file(root)
    if not source:
        return (
            backup_verify.SKIPPED,
            f"{name} is gone from this host, or holds no file within the scan budget",
        )
    inside = os.path.join(stored["paths"][0], os.path.relpath(source, root))
    done = repo.restore(
        stored["id"], scratch, include=inside, timeout=float(cfg["verify"]["timeout_sec"])
    )
    restored = os.path.join(scratch, inside.lstrip("/"))
    state = restic.outcome(done)
    if (
        state == restic.OK
        and not os.path.isfile(restored)
        and os.path.isfile(os.path.join(root, ".backup_excludes"))
    ):
        return (
            backup_verify.SKIPPED,
            "the file picked is not in the backup, and the dataset has a .backup_excludes",
        )
    if state != restic.OK or not os.path.isfile(restored):
        return backup_verify.FAILED, f"restic {state}: " + restic.tail(done).replace("\n", " | ")
    try:
        same = backup_verify.sha256(source) == backup_verify.sha256(restored)
    except OSError as unreadable:
        return backup_verify.FAILED, f"read failed: {unreadable}"
    return (
        (backup_verify.VERIFIED, os.path.relpath(source, root))
        if same
        else (backup_verify.FAILED, "checksum mismatch")
    )


def verify_dump(cfg: dict, dump: dict, dry_run: bool) -> int:
    """The newest dump out of the repository, and proof that it can be read:
    there is no original to compare with, so the declared command lists it."""
    declared, repo = cfg["verify"], repo_of(cfg)
    scratch = os.path.join(declared["scratch_dir"], "verify-" + cfg["name"])
    restored = os.path.join(scratch, dump["path"].lstrip("/"))
    began = time.monotonic()
    with lock(cfg["repo_lock"], wait_sec=float(declared["lock_wait_sec"])):
        stored = max(
            (one for one in repo.snapshots() if cfg["name"] in (one.get("tags") or [])),
            key=restic.when,
            default=None,
        )
        try:
            shutil.rmtree(scratch, ignore_errors=True)
            os.makedirs(scratch, mode=0o700)
            if stored is None:
                result = backup_verify.FAILED, "the target holds no snapshot of it"
            else:
                done = repo.restore(stored["id"], scratch, timeout=float(declared["timeout_sec"]))
                listing = shlex.split(
                    declared["list_command"].replace("{path}", shlex.quote(restored))
                )
                if restic.outcome(done) != restic.OK or not _is_dump(dump, restored):
                    result = (
                        backup_verify.FAILED,
                        f"restic {restic.outcome(done)}: " + restic.tail(done).replace("\n", " | "),
                    )
                elif not run_command(listing, timeout=float(declared["timeout_sec"])).ok:
                    result = (
                        backup_verify.FAILED,
                        f"snapshot {stored['short_id']} restored and could not be read",
                    )
                else:
                    result = (
                        backup_verify.VERIFIED,
                        f"snapshot {stored['short_id']} of {stored['time'][:10]}",
                    )
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    return backup_verify.conclude(cfg, {dump["path"]: result}, time.monotonic() - began, dry_run)


def verify(cfg: dict, dry_run: bool) -> int:
    """One file per dataset out of the repository, against the snapshot the
    backup read. The datasets rotate by quarter."""
    declared, roots = cfg["verify"], cfg["source"].get("zfs")
    if declared and cfg["source"].get("dump"):
        return verify_dump(cfg, cfg["source"]["dump"], dry_run)
    if not declared or not roots:
        # A tree is read live: nothing fixed to compare a restore with, so no verify.
        log.error(
            "%s declares no verify, or has no ZFS source to compare a restore with", cfg["name"]
        )
        return 1
    repo, zfs_bin = repo_of(cfg), _command(cfg, "zfs")
    datasets = sorted({dataset for root in roots for dataset in zfs.datasets(zfs_bin, root)})
    chosen = backup_verify.quarter_rotation(
        datasets, int(declared["datasets"]), datetime.date.today()
    )
    scratch = os.path.join(
        declared["scratch_dir"], "verify-" + cfg["name"]
    )  # this program's own, on the root filesystem
    began, results = time.monotonic(), {}
    with lock(cfg["repo_lock"], wait_sec=float(declared["lock_wait_sec"])):
        newest = {}
        for found in repo.snapshots():
            for tag in found.get("tags") or []:
                if tag in chosen and (
                    tag not in newest or restic.when(found) > restic.when(newest[tag])
                ):
                    newest[tag] = found
        try:
            for dataset in chosen:
                shutil.rmtree(scratch, ignore_errors=True)
                os.makedirs(scratch, mode=0o700)
                results[dataset] = _verify_dataset(
                    cfg, repo, zfs_bin, dataset, newest.get(dataset), scratch
                )
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
    return backup_verify.conclude(cfg, results, time.monotonic() - began, dry_run)


def snapshots(cfg: dict) -> int:
    repo = repo_of(cfg)
    with lock(cfg["repo_lock"], wait_sec=float(cfg["read_lock_wait_sec"])):
        listed = repo.snapshots()
    # size and added out of the snapshot's own summary (restic 0.17+); `-` where the writer was
    # older
    for found in listed:
        summary = found.get("summary") or {}
        size, added = (
            restic.human(summary[key]) if key in summary else "-"
            for key in ("total_bytes_processed", "data_added")
        )
        print(
            found["short_id"],
            found["time"][:19],
            found["hostname"],  # the name a prune selects by
            f"{size:>9} {added:>9}",
            ",".join(found.get("tags") or []) or "-",
            " ".join(found["paths"]),
        )
    return 0


def restore(cfg: dict, snapshot: str, path: str, into: str, hours: float) -> int:
    backup_verify.empty_target(cfg, into)
    repo = repo_of(cfg)
    with lock(cfg["repo_lock"], wait_sec=float(cfg["read_lock_wait_sec"])):
        found = [one for one in repo.snapshots() if one["id"].startswith(snapshot)]
        if len(found) != 1:
            log.error(
                "%r names %d snapshots of %s; `fundament-backup snapshots %s` lists them",
                snapshot,
                len(found),
                cfg["target"],
                cfg["name"],
            )
            return 1
        # A path is taken as the snapshot stores it, or relative to the tree it holds; never out
        # of it.
        stored = found[0]["paths"][0]
        include = (
            os.path.join(stored, backup_verify.relative(path, stored)).rstrip("/")
            if path
            else stored
        )
        os.makedirs(into, exist_ok=True)
        done = repo.restore(found[0]["id"], into, include=include, timeout=hours * 3600)
    where = os.path.join(into, include.lstrip("/"))
    if restic.outcome(done) == restic.TIMED_OUT:
        log.error(
            "the deadline of %gh ended the restore: %s holds a part of it; remove that and run "
            "again with a longer --hours",
            hours,
            into,
        )
        return 1
    if restic.outcome(done) != restic.OK:
        return _failed(f"restore of {snapshot}", done)
    if not os.path.lexists(where):  # restic ends well when the path matched nothing
        log.error("%s is not in snapshot %s: nothing was restored", include, found[0]["short_id"])
        return 1
    log.info("restored under %s", where)
    return 0


def unlock(cfg: dict) -> int:
    """What every run and prune does first, by hand: restic's own stale locks
    out of the target - a killed restic leaves one, and a dry run and the
    read verbs do not remove it. Under the local lock, so it never meets a
    run that is working on the target; restic keeps a live holder's lock."""
    repo = repo_of(cfg)
    with lock(cfg["repo_lock"], wait_sec=float(cfg["read_lock_wait_sec"])):
        done = repo.run("unlock")
    for line in done.stdout.splitlines() + restic.tail(done).splitlines():
        log.info("restic: %s", line)
    if not done.ok:
        log.error("restic unlock %s", restic.outcome(done))
        return 1
    log.info("no stale lock is left in %s", cfg["target"])
    return 0


def _mounts() -> list:
    """(device, mountpoint) of everything mounted."""
    with open(MOUNTS, encoding="utf-8") as handle:
        return [(fields[0], fields[1]) for fields in map(str.split, handle) if len(fields) > 1]


def mount(cfg: dict, at: str, hours: float) -> int:
    """The repository as a tree, in the foreground. It holds the repository
    lock, so its lifetime is bounded: no run waits for a forgotten mount."""
    if at:
        backup_verify.empty_target(
            {"source": {}}, at
        )  # over a directory that holds something, the mount would hide it
    at = os.path.normpath(
        at or os.path.join(cfg["browse_root"], cfg["name"])
    )  # as the mount table spells it
    repo = repo_of(cfg)
    with lock(cfg["repo_lock"], wait_sec=float(cfg["read_lock_wait_sec"])):
        os.makedirs(at, exist_ok=True)
        log.info(
            "%s at %s for %gh, or until `fundament-backup unmount %s`",
            cfg["target"],
            at,
            hours,
            cfg["name"],
        )
        try:
            done = repo.run("mount", at, timeout=hours * 3600)
        finally:
            # Asked of the mount table, not of the path: a FUSE endpoint whose
            # restic was killed answers no stat, and would read as not mounted.
            if any(point == at for _device, point in _mounts()):
                backup_verify.unmount(_command(cfg, "umount"), at)
    if not done.ok and not done.timed_out:
        log.error("restic mount: %s", restic.tail(done).replace("\n", " | ") or done.returncode)
        return 1
    return 0


def unmount(cfg: dict, at: str) -> int:
    """Only what restic mounted: this is `umount` as root of a typed path."""
    at = os.path.normpath(at or os.path.join(cfg["browse_root"], cfg["name"]))
    if ("restic", at) not in _mounts():
        log.error("%s is not a restic mount", at)
        return 1
    return 0 if _command(cfg, "umount").succeeded(at) else 1
