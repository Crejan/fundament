"""What the engines share: the rules of a restore, and the automatic leg of
the restore test (`verify`).

A restore reads out of a snapshot and writes into a place that held nothing.
Both halves are checked here, once, for every engine: a typed path that
leaves the snapshot would hand back the LIVE file and call it restored, and a
destination inside a live dataset would be backed up as if it belonged there.

An engine takes one small file out of its target and hands back, per source,
whether it matched the snapshot it was backed up from. This module picks the
sources and the file, and writes the outcome down.

Per source the outcome is one of

  verified  a file came out of the target and matched
  skipped   nothing to compare with: the snapshot is gone from the host, or
            holds no file small enough inside the scan budget
  failed    the target holds no copy, the restore failed, a query did not
            answer, or the checksums differ

The run appends one line to the restore-test log in the format
fundament-restore-test-exporter parses. The operator's manual legs are lines in the
same file, which is why this goes through a file and not straight to a
metric. A run in which nothing could be attempted writes no line and ends
non-zero: an entry would claim a test and disarm the overdue restore-test alert.
"""

import contextlib
import datetime
import hashlib
import logging
import os
import pathlib
import stat

from fundament_host import METRIC_PREFIX, CommandFailed, metric, tool, write_metrics

VERIFIED, SKIPPED, FAILED = "verified", "skipped", "failed"
MAX_FILE_BYTES = 64 << 20  # the proof is one readable file, not a large one
MAX_SCAN_ENTRIES = (
    20000  # a homes snapshot can hold millions of files; stop looking rather than walk it
)

log = logging.getLogger("fundament-backup")
_CHECK = METRIC_PREFIX + "backup_check_"


def relative(path: str, stored: str = "") -> str:
    """`path` as typed, relative to the snapshot's root. An absolute path is
    taken only where the snapshot stores one (`stored`) and it lies under it;
    `..` is refused everywhere."""
    if os.path.isabs(path):
        if not stored or os.path.commonpath([path, stored]) != stored:
            raise CommandFailed(
                [path],
                "is not a path inside the snapshot: give it relative to the snapshot's root",
                answered=True,
            )
        path = os.path.relpath(path, stored)
    if ".." in pathlib.PurePosixPath(path).parts:
        raise CommandFailed([path], "leaves the snapshot: `..` is not followed", answered=True)
    return "" if path == "." else path


def inside(tree: str, path: str) -> str:
    """Where `path` of a snapshot mounted at `tree` is on this host; refused
    when a symlink on the way leads out of the snapshot."""
    full = os.path.join(tree, relative(path))
    if os.path.commonpath(
        [os.path.realpath(os.path.dirname(full)), os.path.realpath(tree)]
    ) != os.path.realpath(tree):
        raise CommandFailed([path], "leads out of the snapshot through a symlink", answered=True)
    return full


def check_metrics(cfg: dict, *, sound: bool, began: float, took: float, errors: int) -> None:
    """What a check of either engine publishes, in one shape: the rule that
    announces a completed check reads these four families and nothing else."""
    labels = {"backup": cfg["name"], "target": cfg["target"]}
    write_metrics(
        cfg["check_file"],
        [
            metric(
                _CHECK + "last_run_timestamp_seconds",
                "Unix time the last check of a backup target ended",
                int(began + took),
                labels,
            ),
            metric(
                _CHECK + "last_success",
                "Whether the last check of a backup target found it sound (1=ok, 0=not)",
                int(sound),
                labels,
            ),
            metric(
                _CHECK + "duration_seconds",
                "How long the last check of a backup target took",
                int(took),
                labels,
            ),
            metric(
                _CHECK + "errors",
                "Error lines the last check of a backup target reported",
                errors,
                labels,
            ),
        ],
    )


def unmount(umount, where: str) -> None:
    """Unmount and drop the directory; a failure is logged by `umount` and the
    next verb tries again."""
    umount.succeeded(where)
    with contextlib.suppress(OSError):
        os.rmdir(where)


@contextlib.contextmanager
def mounted(mount, umount, snapshot: str, where: str):
    """A ZFS snapshot mounted read-only at `where` for the block; CommandFailed
    when the mount did not take."""
    os.makedirs(where, exist_ok=True)
    done = mount.run("-t", "zfs", "-o", "ro", snapshot, where)
    if not done.ok:
        raise CommandFailed.of([mount.binary, snapshot, where], done, timeout=mount.timeout)
    try:
        yield where
    finally:
        unmount(umount, where)


def empty_target(cfg: dict, into: str) -> None:
    """Refuse a restore target that is not a new or an empty directory, that
    is a symlink, or that lies in a dataset this entry backs up."""
    if (
        not into
        or os.path.islink(into)
        or os.path.lexists(into)
        and (not os.path.isdir(into) or os.listdir(into))
    ):
        raise CommandFailed(
            ["--into", into],
            "is not a new or an empty directory: a restore never writes over what is there",
            answered=True,
        )
    roots = cfg["source"].get("zfs") or []
    zfs = tool(cfg["zfs_command"], timeout=cfg["command_timeout_sec"]) if roots else None
    for root in roots:
        mountpoint = zfs.one("get", "-H", "-o", "value", "mountpoint", root, default="")
        if (
            mountpoint.startswith("/")
            and os.path.commonpath([os.path.realpath(into), mountpoint]) == mountpoint
        ):
            raise CommandFailed(
                ["--into", into],
                f"lies in {root}, a dataset this backup reads: restore beside it and move by hand",
                answered=True,
            )


def sha256(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def snapshot_dir(zfs, snapshot: str) -> str | None:
    """Where `dataset@name` can be read on this host, or None. The .zfs
    directory is the only read path used: nothing here can touch the dataset."""
    dataset, _, name = snapshot.partition("@")
    mountpoint = zfs.one("get", "-H", "-o", "value", "mountpoint", dataset, default="")
    if mountpoint in ("", "-", "none", "legacy"):
        return None
    path = os.path.join(mountpoint, ".zfs", "snapshot", name)
    return path if os.path.isdir(path) else None


def pick_file(root: str) -> str | None:
    """First regular file within the size cap, inside the scan budget."""
    seen = 0
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda _: None):
        dirnames.sort()
        for name in sorted(filenames):
            seen += 1
            if seen > MAX_SCAN_ENTRIES:
                return None
            full = os.path.join(dirpath, name)
            try:
                found = os.lstat(full)
            except OSError:
                continue
            if stat.S_ISREG(found.st_mode) and 0 < found.st_size <= MAX_FILE_BYTES:
                return full
    return None


def quarter_rotation(names: list, limit: int, today: datetime.date) -> list:
    """`limit` sources, starting where this quarter left off: a fixed prefix
    would test the same ones forever, and this keeps no state."""
    if len(names) <= limit:
        return names
    start = ((today.year * 4) + ((today.month - 1) // 3)) % len(names)
    return (names + names)[start : start + limit]


def conclude(cfg: dict, results: dict, seconds: float, dry_run: bool) -> int:
    """Log every source, append the one line, refresh the collector."""
    declared = cfg["verify"]
    for source, (state, detail) in sorted(results.items()):
        (log.warning if state == FAILED else log.info)("%s: %s - %s", source, state, detail)
    by_state = {
        state: sorted(s for s, (found, _) in results.items() if found == state)
        for state in (VERIFIED, FAILED, SKIPPED)
    }
    ok = (
        bool(by_state[VERIFIED]) and not by_state[FAILED]
    )  # nothing verified is not a pass: nothing was proved
    notes = (
        f"{len(by_state[VERIFIED])} verified, {len(by_state[FAILED])} failed, "
        f"{len(by_state[SKIPPED])} skipped"
    )
    if not by_state[VERIFIED]:
        notes += " - nothing was verified"
    if by_state[FAILED]:
        notes += " - " + "; ".join(f"{source}: {results[source][1]}" for source in by_state[FAILED])
    # One entry per line: a detail that carried a newline would be a second, malformed one.
    how = "restored and listed" if cfg["source"].get("dump") else "sha256 round-trip"
    entry = (
        f"{datetime.date.today().isoformat()} | auto: {how} out of {cfg['target']} | "
        f"{max(1, int(seconds))}s | {'ok' if ok else 'fail'} | {' '.join(notes.split())}"
    )
    if dry_run:
        print(entry)
    else:
        with open(
            declared["log_file"], "a", encoding="utf-8"
        ) as register:  # appended: the manual legs are lines here too
            register.write(entry + "\n")
        if declared.get("exporter_command"):
            tool(
                declared["exporter_command"], timeout=cfg["command_timeout_sec"]
            ).succeeded()  # so the metric does not lag the log
    return 0 if ok else 1
