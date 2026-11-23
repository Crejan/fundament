"""What a listing SAYS, apart from how it is drawn.

A reply from the service goes in, a Listing comes out: the column headers, the
rows, the sentence for an empty result and any lines that belong under the
table. Nothing here renders.

The one consumer is cli.py - the chat frontend runs the CLI rather than
rendering anything itself, so it inherits these columns by construction. The
separation earns its keep anyway: what a listing says is then testable without
a terminal, and the columns are in one place rather than spread across
twenty-odd command functions.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .model import JobState, JobView
from .wire import HardwareRow, VerdaInstance, VerdaVolume


@dataclass
class Listing:
    headers: list[str]
    rows: list[list] = field(default_factory=list)
    empty: str = ""
    # Lines that belong under the table: what a listing left out, a login line
    # to paste. Both frontends print them, neither decides them.
    notes: list[str] = field(default_factory=list)


def _hidden_note(reply: dict, what: str) -> list[str]:
    """What the default listing left out. Without this a volume that is simply
    not attributed to you reads as deleted rather than hidden."""
    n = int(reply.get("hidden") or 0)
    return [f"{n} {what} not attributed to you are hidden; "
            "-a shows everything."] if n else []


_MACHINE_STATES = (JobState.READY, JobState.PAUSED)


def jobs(reply: dict, all_: bool = False, finished: bool = False) -> Listing:
    """Bookings without a machine as a table; each booking WITH one as a
    two-line block below it - the facts, then the login line unbroken, which
    a table cell would fold into pieces nobody can paste."""
    views = [JobView.model_validate(j) for j in reply.get("jobs", [])]
    rows = []
    blocks = []
    for job in views:
        instance = job.instance
        if finished or job.state not in _MACHINE_STATES or not instance:
            rows.append([job.job_id, job.name, job.owner, job.state,
                         ", ".join(job.hardware), ", ".join(job.regions),
                         job.message])
            continue
        # A machine exists: the hardware is what was booked, not asked for.
        facts = [job.job_id, job.name] + ([job.owner] if all_ else []) + [
            job.state, instance.instance_type or ", ".join(job.hardware),
            ", ".join(job.regions), instance.hostname, instance.ip]
        if job.state == JobState.PAUSED:
            action = f"paused, no login; `fundament-booking job resume {job.job_id}`"
        else:
            action = job.message or (job.login or f"ssh -P atticus {job.owner}@{instance.ip}")
        blocks.append("  ".join(facts) + "\n       " + action)
    kind = "finished" if finished else "open"
    whose = "" if all_ else " of yours"
    notes = ["machines:"] + blocks if blocks else []
    return Listing(
        headers=["id", "name", "owner", "state", "hardware", "regions", "note"],
        rows=rows, notes=notes,
        empty="" if blocks else f"There are no {kind} bookings{whose}.")


def hardware(reply: dict) -> Listing:
    rows = [HardwareRow.model_validate(r) for r in reply.get("hardware", [])]
    return Listing(
        headers=["type", "count", "processor", "free in"],
        rows=[[r.instance_type, r.count or "-", r.processor or "-",
               ", ".join(r.free_in) or "-"] for r in rows],
        empty="Verda reports no instance types.")


def instances(reply: dict, all_: bool = False) -> Listing:
    rows = [VerdaInstance.model_validate(i)
            for i in reply.get("instances", [])]
    return Listing(
        headers=["name", "type", "region", "status", "ip", "id"],
        rows=[[i.name, i.instance_type, i.region, i.status, i.ip, i.id]
              for i in rows],
        empty=("The lab account holds no instances." if all_
               else "You have no instances."),
        notes=_hidden_note(reply, "instances"))


def storage(reply: dict, noun: str, all_: bool = False) -> Listing:
    key = "volumes" if noun == "vol" else "shares"
    vols = [VerdaVolume.model_validate(v) for v in reply.get(key, [])]
    # An attached volume names the INSTANCE, not its id: the id says nothing to
    # the person reading, and the reply carries the instances to resolve it.
    names = {i["id"]: i["name"] for i in reply.get("instances", [])
             if isinstance(i, dict)}

    def row(v: VerdaVolume) -> list:
        if v.moving_to:
            return [v.name, f"{v.region} -> {v.moving_to}", v.size, "moving",
                    v.id]
        # An attached volume names its instance; otherwise Verda's own status
        # (`detached` = free), for shares always.
        state = (v.status if v.is_share
                 else names.get(v.attached_to, v.attached_to) or v.status)
        return [v.name, v.region, v.size, state, v.id]

    what = "block volumes" if noun == "vol" else "NFS shares"
    return Listing(
        headers=["name", "region", "size", "state", "id"],
        rows=[row(v) for v in vols],
        empty=f"{'There are no' if all_ else 'You have no'} {what}.",
        notes=_hidden_note(reply, what))


def _interval(minutes: int) -> str:
    if not minutes:
        return "off"
    if minutes % 1440 == 0:
        return f"{minutes // 1440}d"
    if minutes % 60 == 0:
        return f"{minutes // 60}h"
    return f"{minutes}m"


def notify_prefs(reply: dict) -> Listing:
    """What reaches this user, and what would if they asked. The forced line is
    part of the answer, not a footnote: a settings screen that lists only what
    can be turned off reads as a promise that everything else can be too."""
    prefs = reply.get("prefs") or {}
    percent = int(prefs.get("expiry_percent") or 0)
    rows = [
        ["states", ", ".join(prefs.get("states") or []) or "-",
         "job state changes that notify"],
        ["heartbeat", _interval(int(prefs.get("heartbeat_minutes") or 0)),
         "reminder while bookings are queued"],
        ["digest", _interval(int(prefs.get("digest_minutes") or 0)),
         "your open bookings and their age"],
        ["expiry-warn", f"{percent}%" if percent else "off",
         "warn a queued booking this far into its max_wait"],
        ["stall", _interval(int(prefs.get("stall_minutes") or 0)),
         "warn once when preparing takes this long"],
    ]
    forced = ", ".join(reply.get("forced") or [])
    return Listing(
        headers=["setting", "value", "what it does"], rows=rows,
        notes=[f"Selectable states: {', '.join(reply.get('selectable') or [])}.",
               f"Always sent whatever this says: {forced}, and every failed "
               "action (a silenced failure leaves an instance billing).",
               "Change them with e.g. `fundament-booking notify set --states "
               "ready,failed,paused --digest 24h --heartbeat off`."])
