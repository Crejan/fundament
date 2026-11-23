"""Warm template clones: bookkeeping and the desired-state arithmetic.

A golden template is an OS volume and a volume attaches to exactly one instance,
so a booking cannot boot a template it shares with others - it boots its own copy.
The service keeps one warm copy ready per (template, region); this module computes
which to make.

Identity is the volume NAME, not an id: every copy of a template carries the same
name (the id is unique per volume, so copies need no unique name) and they are
fully interchangeable. The hardware map configures a template by name. There is no
permanent seed - ANY copy may be handed out, as long as more than one copy of that
name still exists; the LAST copy of a name is held back until a fresh clone of it
exists again, so a name is never handed out to zero copies (nothing left to clone
from). A restart re-finds a name's copies by that name and count, never duplicating.

The copy's own `location` is the authority on where it is, never its name.
Everything here is pure; the API calls live in the service.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .wire import VerdaVolume

# verda.constants.VolumeStatus. Spelled out rather than imported so a pinned SDK
# without one of these names cannot stop the service from starting.
READY_STATUS = "detached"
PENDING_STATUS = ("ordered", "creating", "cloning")


@dataclass(frozen=True)
class TemplateFact:
    """What the account says about one configured template, keyed by its name."""

    name: str
    regions: tuple[str, ...] = field(default_factory=tuple)
    problem: str = ""


def check_templates(names: list[str],
                    volumes: list[VerdaVolume]) -> dict[str, TemplateFact]:
    """Resolve every configured template name against the account's volumes.

    A name with no volume, or none that is an OS volume, is refused here with the
    reason. Left to the create call it comes back as `SSH keys must be provided if
    image is not an OS volume`, after a job has queued and burned its candidates.
    """
    facts = {}
    for name in names:
        members = [v for v in volumes if v.name == name]
        if not members:
            facts[name] = TemplateFact(name, problem=(
                "no volume in the Verda account has this name; the hardware map "
                "wants a golden-template volume NAME - bake it or fix the map"))
        elif not any(v.is_os_volume for v in members):
            facts[name] = TemplateFact(name, problem=(
                f"no volume named {name!r} is an OS volume, so no instance can "
                "boot from a copy of it"))
        else:
            facts[name] = TemplateFact(name, regions=tuple(sorted(
                {v.region for v in members if v.region})))
    return facts


def classify(volumes: list[VerdaVolume], names: list[str],
             consumed: set[str]) -> tuple[dict, dict]:
    """Sort the account's volumes into this service's warm copies.

    Every unattached, unconsumed volume of a configured name is a pool member -
    there is no permanent seed to exclude. Returns (ready, pending), each mapping
    (name, region) to a list of volume ids, keyed by the region the volume REPORTS.
    """
    wanted = set(names)
    ready: dict[tuple[str, str], list] = {}
    pending: dict[tuple[str, str], list] = {}
    for vol in volumes:
        if vol.name not in wanted or vol.attached_to or vol.id in consumed:
            continue
        key = (vol.name, vol.region)
        if vol.status == READY_STATUS:
            ready.setdefault(key, []).append(vol.id)
        elif vol.status in PENDING_STATUS:
            pending.setdefault(key, []).append(vol.id)
    return ready, pending


def plan(want: set, ready: dict, pending: dict, unsupplied: set,
         sources: dict, cap: int) -> list[tuple[str, str, str]]:
    """The copies to create now, as (source volume id, region, name).

    One warm copy per wanted (name, region); a new copy is cloned from any current
    volume of that name (`sources[name]`) and given the same name so a restart
    re-finds it. `cap` bounds the TOTAL warm copies - storage is money - and stays
    a hard limit, so the caller logs when it bites.
    """
    total = sum(len(v) for v in ready.values()) + sum(len(v) for v in pending.values())
    out = []
    for key in want:
        if key in unsupplied:
            continue
        have = len(ready.get(key, [])) + len(pending.get(key, []))
        if have >= 1:
            continue
        if total >= cap:
            break
        source = sources.get(key[0])
        if not source:
            continue
        out.append((source, key[1], key[0]))
        total += 1
    return out


def available(counts: dict, name: str) -> int:
    """How many copies of a name are ready or pending across all regions - the
    count the last-of-its-kind guard checks before a copy may be handed out."""
    return sum(len(ids) for (nm, _region), ids in counts.items() if nm == name)
