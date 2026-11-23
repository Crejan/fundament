"""Constraint resolution: a request becomes an ordered set of (type, region).

Two questions, deliberately kept apart. *Can this request ever be served?* is
answered from the type and location catalogs and the template map, at submission
time. *Can it be served right now?* is answered from availability, later, by the
scheduler; a resolvable request that nothing currently offers waits.

A pair we have no template for never enters the candidate set: a job holding one
would wait, win a race for scarce hardware, and only then fail for want of an
image. The same goes for a template that turned out not to be an OS volume.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .clones import TemplateFact
from .errors import RequestError
from .model import BookingConfig
from .request import BookingRequest

# A Verda type id is <count><FAMILY>.<size>, e.g. 1RTXPRO6000.30V. A user may
# leave out the count, the .NN suffix, or both; what is left out is a wildcard.
_COUNT_RE = re.compile(r"^\d+(?=[A-Za-z])")


def gpu_family(instance_type: str) -> str:
    """The type id with its leading GPU count removed. `CPU.4V.16G` is unchanged."""
    return _COUNT_RE.sub("", instance_type or "")


def _forms(instance_type: str) -> set[str]:
    no_count = gpu_family(instance_type)
    return {
        instance_type,
        no_count,
        instance_type.partition(".")[0],
        no_count.partition(".")[0],
    }


def expand_hardware(token: str, known_types) -> str:
    """Resolve a possibly-shorthand type id to exactly one concrete type.

    Equality against the four forms, not a prefix test, so `A100` cannot pick up
    `A100X`. The alphabetically first match wins, which is the lowest GPU count.
    """
    matches = sorted(t for t in known_types if token in _forms(t))
    if not matches:
        raise RequestError(
            f"instance_type {token!r} matches no Verda type; "
            f"available: {sorted(known_types)}"
        )
    return matches[0]


@dataclass(frozen=True, order=True)
class Candidate:
    """One acceptable (type, region) pair. `preference` is the [[hardware]] index."""

    preference: int
    instance_type: str
    location_code: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.instance_type, self.location_code)


@dataclass(frozen=True)
class Catalog:
    """A snapshot of what Verda sells and what is free, taken at one moment."""

    instance_types: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    available: frozenset[tuple[str, str]] = frozenset()

    @classmethod
    def build(cls, types: list[str], locations: list[str],
              availability: list[dict]) -> Catalog:
        known_locations = set(locations)
        free: set[tuple[str, str]] = set()
        for entry in availability or []:
            code = entry.get("location_code")
            if not code:
                continue
            # A location that reports availability exists, whatever /locations said.
            known_locations.add(code)
            for itype in entry.get("availabilities") or []:
                free.add((itype, code))
        return cls(
            instance_types=tuple(sorted(set(types))),
            locations=tuple(sorted(known_locations)),
            available=frozenset(free),
        )


def template_for(config: BookingConfig, instance_type: str, region: str) -> str | None:
    """The template NAME this (type, region) boots, or None.

    No fallback: a type with no entry is refused at submission. The stock-image
    path died with the clone redesign - a create without a template volume has
    no SSH keys, no enrollment and no identity projection, so it never yields a
    machine the requester can log into.
    """
    # The model spells a family as a lowercase name, the provider its types in
    # capitals. A prefix starts at the type id or after its GPU count, so `b300`
    # does not match `1GB300`.
    folded = instance_type.casefold()
    family = gpu_family(instance_type).casefold()
    matching = [
        e for e in config.template
        if (not e.region or e.region == region)
        and (folded.startswith(e.prefix.casefold())
             or family.startswith(e.prefix.casefold()))
    ]
    if matching:
        # Region-specific beats region-agnostic, then longest prefix wins.
        return max(matching, key=lambda e: (1 if e.region else 0, len(e.prefix))).name
    return None


def bootable(config: BookingConfig, templates: dict[str, TemplateFact],
             instance_type: str, region: str) -> str:
    """Why this (type, region) cannot be booted, or "" if it can.

    Everything a submission can know is decided here, so a job never queues on a
    pair that was doomed from the start.
    """
    name = template_for(config, instance_type, region)
    if not name:
        return "no template is configured for it"
    fact = templates.get(name)
    if fact is None:
        return f"template {name!r} has not been checked against the account yet"
    if fact.problem:
        return f"template {name!r} is unusable: {fact.problem}"
    return ""


def resolve(request: BookingRequest, catalog: Catalog, config: BookingConfig,
            templates: dict[str, TemplateFact] | None = None,
            pinned_region: str = "") -> list[Candidate]:
    """Expand a request into candidates in preference order, or raise."""
    templates = templates or {}
    if not catalog.instance_types:
        raise RequestError(
            "the Verda instance-type catalog came back empty; refusing to judge "
            "the request against it - try again shortly"
        )

    known = set(catalog.instance_types)
    concrete = [
        alt.instance_type if alt.instance_type in known
        else expand_hardware(alt.instance_type, known)
        for alt in request.hardware
    ]

    if request.regions:
        unknown = [r for r in request.regions if r not in set(catalog.locations)]
        if unknown:
            raise RequestError(
                f"region(s) {unknown} do not exist; "
                f"available: {sorted(catalog.locations)}"
            )
        allowed = [r for r in catalog.locations if r in set(request.regions)]
    else:
        allowed = list(catalog.locations)
    if pinned_region:
        # An attached volume can only be attached in its own region, so a
        # request that names one has exactly one region left. op_put has already
        # refused a pin the user's `regions` contradicts.
        allowed = [r for r in allowed if r == pinned_region]
    if not allowed:
        raise RequestError("no Verda region is known; refusing the request")

    candidates: list[Candidate] = []
    # reason -> the pairs it dropped, so one bad template is reported once
    # instead of once per region.
    dropped: dict[str, list[str]] = {}
    seen: set[tuple[str, str]] = set()
    for i, instance_type in enumerate(concrete):
        for region in allowed:
            if (instance_type, region) in seen:
                continue
            seen.add((instance_type, region))
            why = bootable(config, templates, instance_type, region)
            if why:
                dropped.setdefault(why, []).append(f"{instance_type} in {region}")
            else:
                candidates.append(Candidate(i, instance_type, region))

    if not candidates:
        if dropped:
            raise RequestError(
                "none of the requested (hardware, region) pairs can be booted:\n  "
                + "\n  ".join(f"{', '.join(pairs)}: {why}"
                              for why, pairs in sorted(dropped.items()))
            )
        raise RequestError(
            "no (instance_type, region) pair satisfies the request; widen "
            "`regions` or add a [[hardware]] alternative"
        )
    return sorted(candidates)


def free_candidates(candidates: list[Candidate],
                    available: frozenset) -> list[Candidate]:
    """Candidates that are free now, most-preferred first."""
    return [c for c in candidates if c.key in available]
