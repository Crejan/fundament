"""`fundament part pack --site SITE_DIR/PART [--overwrite NAME]... [--check]`: what a part of a
site travels with, sent before departure, and the record of it.

It sends, from the site to the part and never back: the site's newest full directory
archive, each home of the part's `homes`, each share of its `shares`
(`fundament_model.pack`). One run does it, the play `storage.pack_part` of the part, started
through the play runner as an operator would start it; nothing is transferred here. The run
reads the site and writes the part, so it is bound narrowly: both ends by address and host
key, each from its own load (`converge.play.pack_binding`). It converges nothing and sets
nothing: the node's uplink is its host file's (`roaming_uplink`), and the restore of the
directory is a human's, whose command the pack prints and never runs.

The play refuses before it sends anything: an archive's or a dataset's target that is not a
mounted, unlocked, encrypted dataset; a dataset the part holds without a snapshot of the
site's; a home or a share written on the part since it was last sent, which a pack would
overwrite. `--overwrite home/<login>` or `--overwrite share/<name>` lets it, one name each.

The record is `<state>/pack.json` in the part's run state, by the part's key, never in the
site's directory: what the part holds of its site, by name (`archive`, `home/<login>`,
`share/<name>`), and when it was sent. The play leaves a line per thing it sent
(`<state>/pack.sent`), a failed run's too; the pack takes them into the record. `stale` reads
the record for `fundament check`: what the part's file names and no pack sent, an archive
the site has renewed since, and a record that cannot be read, which is not fresh.

Exit: 0 packed, or checked; the run's own status; 1 a run that ended well and left no line
for something it was to send; 2 usage, a part that does not load, nothing to send.
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fundament_model import ModelError, load_site
from fundament_model import pack as model
from fundament_secrets.errors import SecretError

from .converge import boundary, release, report
from .converge.errors import FAILED, OK, USAGE, ConvergeError
from .converge.play import PACK, agent_refusal
from .converge.settings import load_run_settings

RECORD = "pack.json"
# The lines of one run: what the play sent, a JSON object each.
SENT = "pack.sent"
# The snapshot a pack takes and sends, apart from every schedule's own.
SNAPSHOT = "fundament-pack_"
TIME = "%Y-%m-%dT%H:%M:%SZ"


def _say(line: str) -> None:
    print(report.escaped(line), file=sys.stderr, flush=True)


def _state(site: Any, site_dir: Path, create: bool = True) -> Path:
    """The part's run state: where its converge settings place it, by the part's key, never
    in a checkout."""
    outside = tuple(Path(p) for p in (boundary.toplevel(site_dir), release.product_checkout())
                    if p)
    return load_run_settings(site.info, site_dir, outside=outside, create=create).state


def read(path: Path) -> dict[str, dict[str, Any]]:
    """What the part holds, by name; nothing where no pack ran. OSError or ValueError where
    the file cannot be read as such a record."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
        raise ValueError("no record of what was sent")
    return data


def keep(path: Path, record: dict[str, dict[str, Any]]) -> None:
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _lines(path: Path, keys: Sequence[str]) -> dict[str, dict[str, Any]]:
    """What a run left: its line for each thing it sent, by name."""
    out: dict[str, dict[str, Any]] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get("key") in keys:
            out[entry["key"]] = entry
    return out


def _entry(line: dict[str, Any], plan: model.Plan, when: str) -> dict[str, Any]:
    """A record entry of a run's line. The archive by name and the time it was written, with
    how soon the site writes a newer one; a dataset by the snapshot it was sent at."""
    if line["key"] != model.ARCHIVE:
        return {"snapshot": str(line.get("snapshot", "")), "sent": when}
    written = datetime.fromtimestamp(int(line.get("mtime", 0)), UTC).strftime(TIME)
    entry = {"name": str(line.get("name", "")), "written": written, "sent": when}
    if plan.archive.renewed_seconds is not None:
        entry |= {"renewed_within": plan.archive.renewed_within,
                  "renewed_seconds": plan.archive.renewed_seconds}
    return entry


def pack(site_dir: Path, part: str, overwrite: Sequence[str], check: bool,
         run: Callable[[str, Sequence[str]], int]) -> int:
    """`run` starts a play as `fundament play` takes it (`part.run`)."""
    where, head = str(site_dir / part), f"part {site_dir.name}/{part} pack"
    if refusal := agent_refusal(PACK):  # before anything loads, as the play itself refuses
        _say(f"refused: {refusal}")
        return USAGE
    try:
        site = load_site(site_dir / part)
        plan = model.plan(site, load_site(site_dir))
    except ModelError as exc:
        for problem in exc.problems:
            _say(f"model: {problem}")
        return USAGE
    sendable = [d.key for d in plan.datasets]
    if unknown := sorted(set(overwrite) - set(sendable)):
        _say(f"{head}: --overwrite {', '.join(unknown)}: no home or share this pack sends "
             f"({', '.join(sendable) or 'none'})")
        return USAGE
    for end, verb in ((plan.source, "from"), (plan.target, "to")):
        _say(f"{head}: {verb} {end.what} at {end.address}")
    state = _state(site, site_dir)
    record_path, sent_path = state / RECORD, state / SENT
    try:
        record = read(record_path)
    except (OSError, ValueError) as exc:
        _say(f"{record_path}: the pack's record cannot be read ({exc}); it is written anew")
        record = {}
    sent_path.unlink(missing_ok=True)
    started = datetime.now(UTC)
    args = ["--site", where, PACK, "-e", f"snapshot={SNAPSHOT}{started:%Y-%m-%dT%H-%M-%SZ}",
            "-e", f"result={sent_path}"]
    if overwrite:
        args += ["-e", f"overwrite={','.join(overwrite)}"]
    code = run("play", [*args, *(["--check"] if check else [])])
    sent = _lines(sent_path, plan.keys)
    sent_path.unlink(missing_ok=True)
    if sent:
        when = datetime.now(UTC).strftime(TIME)
        record |= {key: _entry(line, plan, when) for key, line in sent.items()}
        # What the part's file no longer names is no longer what the part is to hold.
        keep(record_path, {key: record[key] for key in plan.keys if key in record})
    for key in plan.keys:
        if key in sent:
            entry = record[key]
            _say(f"  sent: {key}, " + (f"{entry['name']} written {entry['written']}"
                                       if key == model.ARCHIVE else f"at {entry['snapshot']}"))
    if code != OK:
        _say(f"{head}: stopped, exit {code}; the run's report is above, and what it sent "
             f"before is kept ({record_path})")
        return code
    if check:
        _say(f"{head}: checked, nothing sent")
        return OK
    for line in plan.left:
        _say(f"  left to a hand: {line}")
    if missing := [key for key in plan.keys if key not in sent]:
        _say(f"{head}: the run ended well and left no line for {', '.join(missing)}; "
             "nothing says it was sent")
        return FAILED
    _say(f"{head}: packed ({record_path})")
    if plan.archive is not None:
        _say(f"  a human's, never run by a pack: the restore of the directory on "
             f"{plan.archive.copy}, where it does not hold this archive yet:")
        _say(f"    fundament play --site {where} identity.restore_directory -e host="
             f"{plan.archive.copy} -e archive={record[model.ARCHIVE]['name']}")
    return OK


def stale(site: Any, site_dir: Path, now: datetime | None = None) -> list[str]:
    """Why the part `site` is not fresh, a line each: what its file names and no pack sent,
    and an archive older than the time within which its site writes a newer one. A record
    that cannot be read is one line, and the part is not known to be fresh."""
    part = site.part
    wanted = model.wanted(site)
    if not wanted:
        return []
    try:
        record = read(_state(site, site_dir, create=False) / RECORD)
        archive = record.get(model.ARCHIVE, {})
        # No bound where the site states no job that writes full archives.
        within = archive.get("renewed_seconds")
        written = None if within is None else datetime.strptime(
            archive["written"], TIME).replace(tzinfo=UTC)
        within = None if within is None else float(within)
    except (ConvergeError, SecretError, OSError, KeyError, TypeError, ValueError) as exc:
        return [f"part {part.name}: what was sent to it cannot be read "
                f"({type(exc).__name__}: {exc}); it is not known to be fresh"]
    again = f"`fundament part pack --site {site_dir / part.name}` sends it"
    out = [f"{what}: never sent to part {part.name}; {again}"
           for key, what in wanted.items() if key not in record]
    if written is not None and ((now or datetime.now(UTC)) - written).total_seconds() > within:
        out.append(f"the directory archive: part {part.name} holds {archive.get('name')}, "
                   f"written {archive['written']}, and site {part.site} writes a newer one "
                   f"within {archive.get('renewed_within')}; {again}")
    return out
