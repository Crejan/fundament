"""`fundament-backup cold-restore`: a repository proved from a host that owns nothing of it.

The in-host `verify` restores a file where the source, its snapshot and every secret already
are, and compares it with the source. This restores from a host that holds only the
repository's key, its password and the pinned host key, which is the disaster case: the
source host is gone and a restore has to work from the store's secrets alone. There is no
source to compare with, so the proof is of the repository, not of the source: it opens with
those secrets, the newest snapshot of each chosen source is younger than the entry's
`stale_after`, and one small file (or the dump) comes out with restic's own hash check.

The program reads and never writes the repository: no verb here takes a lock it holds, forgets
or prunes. The key it holds is the writer's, though (an offsite provider's account is one
chroot per source), so the host could write; that is the role's trap, not this program's.

Per source the outcome is one of verified, skipped (no file small enough within the listing
budget) or failed, as `verify` says it. The run appends one line to the host's own log, in the
restore-test log's format, and ends non-zero unless something was verified and nothing
failed: a run that proved nothing is not a pass.
"""

import collections
import contextlib
import datetime
import logging
import os
import shlex
import shutil
import sys
import time

from fundament_host import CommandFailed, restic
from fundament_host import run as run_command

from . import verify as backup_verify

# What the role does not render.
DEFAULTS = {"restic_command": "restic", "repo_timeout_sec": 900, "max_listings": 25}
# What it renders (fundament_model.backup_plan.cold_settings).
REQUIRED = (
    "target",
    "repository",
    "password_file",
    "sftp_command",
    "source",
    "stale_after_sec",
    "sources",
    "timeout_sec",
    "lock_wait_sec",
    "scratch_dir",
    "log_file",
    "list_command",
)

log = logging.getLogger("fundament-backup")


def _candidates(cfg: dict, listed: list) -> dict:
    """Source -> its newest snapshot, for the sources of this entry the repository holds. The
    tags are the ones the backup wrote: a dataset's name, a tree's path, a dump's entry."""
    kind, value = next(iter(cfg["source"].items()))
    if kind == "zfs":

        def mine(tag):
            return any(tag == root or tag.startswith(root + "/") for root in value)
    elif kind == "tree":

        def mine(tag):
            return tag in value
    else:

        def mine(tag):
            return tag == cfg["name"]

    newest: dict = {}
    for found in listed:
        for tag in found.get("tags") or []:
            if mine(tag) and (tag not in newest or restic.when(found) > restic.when(newest[tag])):
                newest[tag] = found
    return newest


def _pick(cfg: dict, repo, found: dict) -> tuple | None:
    """(path, size) of the first regular file within the size cap, looking directory by
    directory from the snapshot's root and giving up after `max_listings` listings: a
    snapshot of millions of files is never listed whole."""
    queue = collections.deque([found["paths"][0]])
    for _ in range(int(cfg["max_listings"])):
        if not queue:
            return None
        here = queue.popleft()
        children = sorted(
            (node for node in repo.ls(found["id"], here) if node["path"] != here),
            key=lambda node: node["name"],
        )
        for node in children:
            size = node.get("size", 0)
            if node["type"] == "file" and 0 < size <= backup_verify.MAX_FILE_BYTES:
                return node["path"], size
        queue.extend(node["path"] for node in children if node["type"] == "dir")
    return None


def _prove_dump(cfg: dict, repo, found: dict, scratch: str) -> tuple:
    dump = cfg["source"]["dump"]
    done = repo.restore(found["id"], scratch, timeout=float(cfg["timeout_sec"]), verify=True)
    restored = os.path.join(scratch, dump["path"].lstrip("/"))
    if restic.outcome(done) != restic.OK:
        return backup_verify.FAILED, f"restic {restic.outcome(done)}: " + restic.tail(
            done
        ).replace("\n", " | ")
    present = (
        os.path.isdir(restored) and bool(os.listdir(restored))
        if dump["directory"]
        else os.path.isfile(restored)
    )
    if not present:
        return backup_verify.FAILED, f"snapshot {found['short_id']} holds no dump at {dump['path']}"
    if cfg["list_command"]:
        listing = shlex.split(cfg["list_command"].replace("{path}", shlex.quote(restored)))
        if not run_command(listing, timeout=float(cfg["timeout_sec"])).ok:
            return (
                backup_verify.FAILED,
                f"snapshot {found['short_id']} restored and could not be read",
            )
    return backup_verify.VERIFIED, f"dump of snapshot {found['short_id']} of {found['time'][:10]}"


def _prove_file(cfg: dict, repo, found: dict, scratch: str) -> tuple:
    chosen = _pick(cfg, repo, found)
    if chosen is None:
        return backup_verify.SKIPPED, "no file within the size cap inside the listing budget"
    path, size = chosen
    done = repo.restore(
        found["id"], scratch, include=path, timeout=float(cfg["timeout_sec"]), verify=True
    )
    if restic.outcome(done) != restic.OK:
        return backup_verify.FAILED, f"restic {restic.outcome(done)}: " + restic.tail(
            done
        ).replace("\n", " | ")
    restored = os.path.join(scratch, path.lstrip("/"))
    if not os.path.isfile(restored) or os.path.getsize(restored) != size:
        return backup_verify.FAILED, f"{path} did not come out whole"
    return backup_verify.VERIFIED, f"{os.path.basename(path)} of snapshot {found['short_id']}"


def _prove(cfg: dict, repo, scratch: str) -> dict:
    listed = repo.snapshots()  # the secrets open the repository, or this raises
    newest = _candidates(cfg, listed)
    if not newest:
        return {cfg["name"]: (backup_verify.FAILED, "the repository holds no snapshot of it")}
    chosen = backup_verify.quarter_rotation(
        sorted(newest), int(cfg["sources"]), datetime.date.today()
    )
    results = {}
    for source in chosen:
        found = newest[source]
        age = time.time() - restic.when(found)
        if age > float(cfg["stale_after_sec"]):
            results[source] = (
                backup_verify.FAILED,
                f"the newest snapshot, {found['short_id']}, is {int(age // 3600)}h old, "
                f"older than stale_after ({int(cfg['stale_after_sec']) // 3600}h)",
            )
            continue
        shutil.rmtree(scratch, ignore_errors=True)
        os.makedirs(scratch, mode=0o700)
        prove = _prove_dump if "dump" in cfg["source"] else _prove_file
        results[source] = prove(cfg, repo, found, scratch)
    return results


def _conclude(cfg: dict, results: dict, seconds: float) -> int:
    for source, (state, detail) in sorted(results.items()):
        (log.warning if state == backup_verify.FAILED else log.info)(
            "%s: %s - %s", source, state, detail
        )
    by_state = {
        state: sorted(s for s, (found, _) in results.items() if found == state)
        for state in (backup_verify.VERIFIED, backup_verify.FAILED, backup_verify.SKIPPED)
    }
    ok = bool(by_state[backup_verify.VERIFIED]) and not by_state[backup_verify.FAILED]
    notes = (
        f"{len(by_state[backup_verify.VERIFIED])} verified, "
        f"{len(by_state[backup_verify.FAILED])} failed, "
        f"{len(by_state[backup_verify.SKIPPED])} skipped"
    )
    if not by_state[backup_verify.VERIFIED]:
        notes += " - nothing was verified"
    if by_state[backup_verify.FAILED]:
        notes += " - " + "; ".join(
            f"{source}: {results[source][1]}" for source in by_state[backup_verify.FAILED]
        )
    line = (
        f"{datetime.date.today().isoformat()} | cold: restored out of {cfg['target']} from the "
        f"store's secrets alone | {max(1, int(seconds))}s | {'ok' if ok else 'fail'} | "
        f"{' '.join(notes.split())}"
    )
    os.makedirs(os.path.dirname(cfg["log_file"]), exist_ok=True)
    with open(cfg["log_file"], "a", encoding="utf-8") as register:
        register.write(line + "\n")
    return 0 if ok else 1


def cold_restore(cfg: dict) -> int:
    scratch = os.path.join(cfg["scratch_dir"], "cold-" + cfg["name"])
    began = time.monotonic()
    try:
        repo = restic.repo(
            cfg["repository"],
            password_file=cfg["password_file"],
            binary=cfg["restic_command"],
            sftp_command=cfg["sftp_command"] or None,
            timeout=cfg["repo_timeout_sec"],
            retry_lock=float(cfg["lock_wait_sec"]),
            echo=sys.stderr if sys.stderr.isatty() else None,
        )
        results = _prove(cfg, repo, scratch)
    except CommandFailed as broken:  # the repository did not open: the proof failed, loudly
        results = {cfg["name"]: (backup_verify.FAILED, " ".join(str(broken).split()))}
    finally:
        with contextlib.suppress(OSError):
            shutil.rmtree(scratch)
    return _conclude(cfg, results, time.monotonic() - began)
