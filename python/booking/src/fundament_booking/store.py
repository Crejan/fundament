"""The state on disk: an index file plus one file per job.

Persistence only - what the records mean is model.py's business. The split
exists because a job carries its whole request, so one file grew into megabytes
that every change rewrote.
"""

from __future__ import annotations

import logging
import os
import re

import yaml
from pydantic import ValidationError

from .model import Job, NotifyPrefs, State, VolumeMove

log = logging.getLogger("fundament-booking")


def _dropped_instance_id(record: object) -> str:
    inst = record.get("instance") if isinstance(record, dict) else None
    return str(inst.get("instance_id") or "") if isinstance(inst, dict) else ""


# Job ids are digits, but the index is a file an operator can edit: refuse
# anything that is not a plain name before it becomes a path.
_JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def jobs_dir(path: str) -> str:
    return os.path.join(os.path.dirname(path) or ".", "jobs")


def _job_path(path: str, job_id: str) -> str:
    return os.path.join(jobs_dir(path), f"{job_id}.yaml")


def prefs_path(path: str) -> str:
    return os.path.join(os.path.dirname(path) or ".", "notify-prefs.yaml")


def _write_atomic(path: str, text: str) -> None:
    """fsync the file AND its directory: os.replace makes the rename atomic,
    not the data - without this a power loss can leave a zero-length file."""
    tmp = f"{path}.tmp"
    with open(tmp, "w") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    dirfd = os.open(os.path.dirname(path) or ".", os.O_RDONLY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)


def _load_jobs(path: str, ids: list, state: State) -> None:
    """Read each job named by the index. A job file that does not validate is
    dropped and its instance quarantined, exactly as an inline record was: a
    record we cannot read is not proof its running instance is unwanted."""
    for job_id in ids:
        job_id = str(job_id)
        if not _JOB_ID_RE.match(job_id):
            log.error("event=state-job-id-rejected id=%.60r", job_id)
            continue
        try:
            with open(_job_path(path, job_id)) as fh:
                raw = fh.read()
        except FileNotFoundError:
            # The index names it, its file is gone: nothing to quarantine,
            # since a job with no record has no instance we know of.
            log.error("event=state-job-missing job=%s", job_id)
            continue
        record = yaml.safe_load(raw) or {}
        try:
            state.jobs.append(Job.model_validate(record))
            # What is actually on disk, so the first save after a restart
            # rewrites nothing. A file that did NOT load stays unrecorded and
            # is therefore never pruned: it is the only evidence of what could
            # not be read.
            state._on_disk[job_id] = raw
        except ValidationError as exc:
            iid = _dropped_instance_id(record)
            if iid:
                state.quarantined.append(iid)
            log.error("event=state-record-dropped kind=jobs job=%s instance=%s "
                      "error=%s", job_id, iid or "-", exc)


def load_state(path: str) -> State:
    """Read the world back: the index, then the job file each id names.

    A record that does not validate must not take the service down
    (Restart=always would loop forever with the socket never bound), so a bad
    job file is dropped on its own and its instance QUARANTINED, and a
    malformed index is kept as `<path>.invalid` while everything readable in it
    survives.

    A state file written before jobs were split carries them inline under
    `jobs:`; that is read as-is and lands in the split layout on the next save,
    so the upgrade needs no migration step.
    """
    try:
        with open(path) as fh:
            raw = fh.read()
    except FileNotFoundError:
        return State()
    data = yaml.safe_load(raw) or {}
    index = data.get("job_ids")
    salvaged = False
    try:
        state = State.model_validate({**data, "jobs": []})
    except ValidationError as exc:
        log.error("event=state-invalid path=%s error=%s", path, exc)
        with open(f"{path}.invalid", "w") as fh:
            fh.write(raw)
        salvaged = True
        state = State()
        try:
            state.next_seq = max(1, int(data.get("next_seq") or 1))
        except (TypeError, ValueError):
            pass
        for record in (data.get("moves") if isinstance(data.get("moves"), list)
                       else []):
            try:
                state.moves.append(VolumeMove.model_validate(record))
            except ValidationError as exc:
                log.error("event=state-record-dropped kind=moves "
                          "record=%.120r error=%s", record, exc)

    if isinstance(index, list):
        _load_jobs(path, index, state)
    else:
        _load_jobs_inline(data.get("jobs"), state)

    if salvaged:
        log.error("event=state-salvaged path=%s kept_jobs=%d kept_moves=%d "
                  "quarantined=%s backup=%s.invalid", path, len(state.jobs),
                  len(state.moves), state.quarantined or "-", path)
    return state


def _load_jobs_inline(records: object, state: State) -> None:
    """The pre-split layout: jobs in the index file itself."""
    for record in (records if isinstance(records, list) else []):
        try:
            state.jobs.append(Job.model_validate(record))
        except ValidationError as exc:
            iid = _dropped_instance_id(record)
            if iid:
                state.quarantined.append(iid)
            log.error("event=state-record-dropped kind=jobs instance=%s "
                      "record=%.120r error=%s", iid or "-", record, exc)


def save_state(path: str, state: State) -> None:
    """One file per job, then the index that names them, then the prune.

    That order is the crash contract: the index is the authority on which jobs
    exist, so an interrupted save can leave a job file nothing references (it
    is pruned on the next save) but never an index entry with no file behind
    it. Only jobs whose YAML actually changed are rewritten - the whole reason
    for splitting them out.
    """
    directory = jobs_dir(path)
    os.makedirs(directory, exist_ok=True)
    wanted = {}
    for job in state.jobs:
        job_id = str(job.job_id)
        if not _JOB_ID_RE.match(job_id):
            raise ValueError(f"job id {job_id!r} is not a usable file name")
        wanted[job_id] = yaml.safe_dump(job.model_dump(mode="json"),
                                        sort_keys=False)
    for job_id, text in wanted.items():
        if state._on_disk.get(job_id) != text:
            _write_atomic(_job_path(path, job_id), text)

    index = state.model_dump(mode="json", exclude={"jobs"})
    index["job_ids"] = list(wanted)
    _write_atomic(path, yaml.safe_dump(index, sort_keys=False))

    for job_id in list(state._on_disk):
        if job_id not in wanted:
            try:
                os.unlink(_job_path(path, job_id))
            except FileNotFoundError:
                pass
    state._on_disk.clear()
    state._on_disk.update(wanted)


def load_prefs(path: str) -> dict[str, NotifyPrefs]:
    """Every user's notification settings. One small file, not the per-file
    split `jobs/` uses: a preference set is a handful of scalars, and rewriting
    all of them costs less than the directory would.

    A record that does not validate is dropped with its user named, never
    fatal: a preference nobody can read must fall back to the shipped default,
    not stop the service from booking.
    """
    try:
        with open(prefs_path(path)) as fh:
            data = yaml.safe_load(fh.read()) or {}
    except FileNotFoundError:
        return {}
    out: dict[str, NotifyPrefs] = {}
    for user, record in (data.items() if isinstance(data, dict) else []):
        try:
            out[str(user)] = NotifyPrefs.model_validate(record or {})
        except ValidationError as exc:
            log.error("event=prefs-record-dropped user=%s error=%s", user, exc)
    return out


def save_prefs(path: str, prefs: dict[str, NotifyPrefs]) -> None:
    target = prefs_path(path)
    os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
    _write_atomic(target, yaml.safe_dump(
        {user: prefs[user].model_dump(mode="json") for user in sorted(prefs)},
        sort_keys=False))
