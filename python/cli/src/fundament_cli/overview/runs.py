"""The converge reports a controller keeps (`<output>/<run-id>/report.json`), read for what
they say of each host: its last check, its last run, and whether it is in step.

In step is claimed only from a check that changed nothing, came through to the host's last
role (it ended with exit 0, or with exit 1 for something else and says the host's roles ran to
the end), was not narrowed by --tags, ran a role on the host, is of the commit shown and has
no run after it. Everything short of that is named, never rounded up.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..converge import errors

REPORT = "report.json"
COUNTS = ("ok", "changed", "failures", "unreachable")

# A host's state, in the order the page sorts its summary: what asks for a person first.
FAILED = "check failed"
UNREACHABLE = "unreachable"
DIFFERS = "differs"
UNKNOWN = "not known"
UNCHECKED = "never checked"
ELSEWHERE = "unchanged at another commit"
IN_STEP = "in step"
STATES = (FAILED, UNREACHABLE, DIFFERS, UNKNOWN, UNCHECKED, ELSEWHERE, IN_STEP)


@dataclass(frozen=True)
class Run:
    """One converge report."""
    id: str
    when: datetime
    commit: str | None
    check: bool
    exit: int
    targets: frozenset[str]  # converged in full; a hub added to a limit is not one
    tags: str | None
    stopped: bool  # in phase 0, whose one failure the recap books on the first host
    recap: dict[str, dict[str, int]]
    reached: frozenset[str] | None  # None: the report does not say, nor which --tags
    tasks: dict[str, dict[str, list[str]]]
    completed: frozenset[str]  # every role the run had for them ran to its end


@dataclass
class Reports:
    runs: list[Run] = field(default_factory=list)  # the oldest first
    problems: list[str] = field(default_factory=list)  # what could not be read


@dataclass(frozen=True)
class State:
    word: str
    why: str


def parse(data: dict[str, Any]) -> Run:
    """KeyError, TypeError, ValueError or AttributeError where `data` is no converge
    report of a run that started."""
    play = data.get("play") or {}
    recap = {host: {k: int(counts.get(k, 0)) for k in COUNTS}
             for host, counts in (play.get("recap") or {}).items()}
    told = "tags" in data and "reached" in play
    return Run(
        id=str(data["run_id"]),
        when=datetime.strptime(str(data["run_id"]).split("-")[0],
                               "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC),
        commit=data.get("commit"), check=bool(data.get("check")), exit=int(data["exit"]),
        targets=frozenset(data.get("targets") or ()), tags=data.get("tags"), recap=recap,
        stopped=any((play.get(phase) or {}).get("failed") for phase in ("preflight", "gate")),
        reached=frozenset(play["reached"]) if told else None,
        completed=frozenset(play.get("completed") or ()),
        tasks={host: {k: [str(n) for n in v] for k, v in kinds.items()}
               for host, kinds in (play.get("tasks") or {}).items()})


def read(folder: Path, site: str) -> Reports:
    """The converge reports of `site` under `folder`. Reports of other verbs are none of
    these; whatever cannot be read is a problem the page shows."""
    out = Reports()
    try:
        names = sorted(os.listdir(folder))
    except FileNotFoundError:
        out.problems.append(f"{folder} does not exist: no run of this site has left a report "
                            "there")
        return out
    except OSError as exc:
        out.problems.append(f"{folder} cannot be read: {exc.strerror}")
        return out
    silent = []
    for name in names:
        path = folder / name / REPORT
        if not (folder / name).is_dir():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("verb") != "converge":
                continue
            if data.get("site") != site:
                out.problems.append(f"{path}: a report of site {data.get('site')}, left out")
                continue
            out.runs.append(parse(data))
        except FileNotFoundError:
            silent.append(name)
        except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
            out.problems.append(f"{path} cannot be read as a run report: "
                                f"{type(exc).__name__}")
    if silent:
        out.problems.append(f"no {REPORT} in {', '.join(silent)} (a run still going, or one "
                            "killed before it reported)")
    out.runs.sort(key=lambda r: r.id)
    return out


def last(runs: Iterable[Run], host: str, check: bool) -> Run | None:
    """The newest check, or the newest run, that had `host` among its targets."""
    return next((r for r in reversed(list(runs)) if r.check == check and host in r.targets),
                None)


def state(host: str, checked: Run | None, ran: Run | None, shown: str | None) -> State:
    """`shown`: the commit the model on the page is exactly, or None."""
    if checked is None:
        return State(UNCHECKED, "no report of a check names the host")
    if ran is not None and ran.id > checked.id:
        return State(UNKNOWN, "a run followed the last check; check again")
    if checked.stopped:
        return State(UNKNOWN, "the check stopped in the pre-flight or the secret gate, before "
                              f"any role; report.txt of run {checked.id} says why")
    counts = checked.recap.get(host)
    if counts is None:
        return State(UNKNOWN, f"the check ended with exit {checked.exit} and no result for "
                              "the host")
    if counts["unreachable"]:
        return State(UNREACHABLE, "the check did not reach the host")
    if counts["failures"]:
        return State(FAILED, f"{counts['failures']} task(s) failed in the check")
    if counts["changed"]:
        return State(DIFFERS, f"a run would change {counts['changed']} task(s)")
    if checked.reached is None:
        return State(UNKNOWN, "nothing changed, but the report is of a release that does not "
                              "say which hosts its roles came to, or its --tags")
    if host not in checked.reached:
        return State(UNKNOWN, "no role came to the host (left out of the run, or --tags "
                              "selects none of its roles)")
    if checked.tags:
        return State(UNKNOWN, f"nothing changed, but only --tags {checked.tags} was checked")
    finished = checked.exit == errors.OK or (checked.exit == errors.FAILED
                                             and host in checked.completed)
    if not finished:
        return State(UNKNOWN, f"nothing changed, but the check ended with exit {checked.exit} "
                              "and may have stopped before the host's last role")
    if shown is None:
        return State(ELSEWHERE, "the model shown is no commit to compare the check's with")
    if checked.commit != shown:
        return State(ELSEWHERE, "the check was of another commit than the model shown")
    return State(IN_STEP, "the last check changed nothing")
