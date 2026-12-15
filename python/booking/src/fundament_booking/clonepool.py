"""The template clones a booking boots from.

A booking never boots a template: a volume attaches to one instance, so the
template itself could be used once and never again. This module owns the copies
- which templates are usable, which clones exist and are ready, which are still
being made, and the rule that a source volume serves ONE clone at a time
because Verda handles concurrent copies of one volume badly.

It holds the service to reach the shared state (the volume listing each poll
refreshes, the lock, the job list).
"""

from __future__ import annotations

import logging
import time

from . import client as vc
from . import clones
from .errors import CloneBusy
from .logfmt import fields
from .model import CloneInFlight, Job, JobState
from .resolve import Candidate, template_for

log = logging.getLogger("fundament-booking")

# A fresh on-demand/override clone is not immediately bootable - a create
# refuses an OS volume that is not yet "detached". Poll it until it is.
CLONE_READY_TIMEOUT = 600
CLONE_POLL_SECONDS = 5
# How long an asked-for clone may stay absent from the volume listing before it
# is written off. It holds its source until then: releasing it early is what
# would let a second copy start from the same source.
CLONE_UNSEEN_GRACE = 300


class ClonePool:
    def __init__(self, svc) -> None:
        self.svc = svc

    def check_templates(self) -> None:
        """Resolve every configured template name against the account's volumes.

        Cheap (the listing is already in hand) and done every cycle, so a
        template that is deleted or replaced under us is caught within a poll
        rather than by a create failing after a job has queued.
        """
        names = sorted({e.name for e in self.svc.config.template if e.name})
        self.svc.templates = clones.check_templates(names, self.svc.volumes)
        problems = "; ".join(f"{f.name}: {f.problem}"
                             for f in self.svc.templates.values() if f.problem)
        if problems == self.svc.template_problems:
            return
        self.svc.template_problems = problems
        if problems:
            log.error(fields(event="template-unusable", detail=problems))
        else:
            log.info(fields(event="templates-ok", detail="; ".join(
                f"{f.name} in {', '.join(f.regions) or '?'}"
                for f in self.svc.templates.values())))

    def index_clones(self) -> None:
        self.svc.consumed &= {v.id for v in self.svc.volumes if not v.attached_to}
        usable = [f.name for f in self.svc.templates.values() if not f.problem]
        self.svc.ready_clones, self.svc.pending_clones = clones.classify(
            self.svc.volumes, usable, self.svc.consumed)
        self.release_finished_clones()

    def release_finished_clones(self) -> None:
        """Drop the in-flight records whose clone has landed or vanished.

        Landed means no longer copying: a clone booted at once (on demand) is
        listed attached, never detached, and must not hold its source for the
        life of the instance.

        A clone just asked for is not in the listing yet, so an unseen one is
        held for a grace period rather than released immediately - releasing it
        would let a second clone start from the same source, which is the whole
        thing this prevents. One that stays unseen past the grace is gone (a
        failed create, a delete) and waiting on it forever would wedge the
        source.
        """
        by_id = {v.id: v for v in self.svc.volumes}
        grace = max(CLONE_UNSEEN_GRACE, 3 * self.svc.config.poll_interval)
        now = time.time()
        keep = []
        for rec in self.svc.state.cloning:
            vol = by_id.get(rec.clone_id)
            if vol is None:
                if now - rec.started_at < grace:
                    keep.append(rec)
                else:
                    log.warning(fields(event="clone-vanished",
                                        clone=rec.clone_id,
                                        source=rec.source_id))
                continue
            if vol.status in clones.PENDING_STATUS:
                keep.append(rec)
            else:
                log.info(fields(event="clone-landed", clone=rec.clone_id,
                                 source=rec.source_id,
                                 took=round(now - rec.started_at)))
        if len(keep) != len(self.svc.state.cloning):
            with self.svc.lock:
                self.svc.state.cloning = keep
                self.svc.save()

    def source_busy(self, source_id: str) -> bool:
        """Whether a clone from this source is still being copied."""
        return any(c.source_id == source_id for c in self.svc.state.cloning)

    def clone_from(self, source_id: str, name: str, region: str):
        """The one way this service clones a volume.

        Verda chokes when a single source is asked for several copies at once,
        so a source serves one clone at a time. Every caller goes through here,
        which is also what serialises the warm-pool plan: it may want the same
        template in several regions, and those become one clone per cycle.
        """
        if self.source_busy(source_id):
            raise CloneBusy(f"volume {source_id} is already being copied; "
                            "one copy of a source at a time")
        clone = self.svc.client.clone_volume(source_id, name, region)
        with self.svc.lock:
            self.svc.state.cloning.append(CloneInFlight(
                clone_id=clone.id, source_id=source_id, started_at=time.time()))
            self.svc.save()
        return clone

    def clone_plan(self) -> list[tuple[str, str, str]]:
        """Warm clones to create: one per (usable template, region).

        Every usable template keeps one copy ready in EVERY region - the REST
        clone action takes a target location - so any region books without
        waiting out a clone. Those idle copies bill continuously, so
        `max_warm_clones` stays the hard bound (cover templates x regions).

        On-demand mode (warm_cache false) warms nothing: book() clones the
        template per booking instead, trading a clone's wait for zero idle cost.
        """
        if not self.svc.config.warm_cache:
            return []
        want: set[tuple[str, str]] = {
            (fact.name, region)
            for fact in self.svc.templates.values() if not fact.problem
            for region in (self.svc.catalog.locations or fact.regions)
        }
        for job in self.svc.state.jobs:
            if job.state != JobState.QUEUED:
                continue
            for cand in job.candidates:
                region = cand["location_code"]
                name = template_for(self.svc.config, cand["instance_type"], region)
                fact = self.svc.templates.get(name or "")
                if fact and not fact.problem:
                    want.add((name, region))
        # Clone a wanted name from any current volume that carries it.
        sources: dict[str, str] = {}
        for vol in self.svc.volumes:
            fact = self.svc.templates.get(vol.name)
            if fact and not fact.problem and not vol.attached_to:
                sources.setdefault(vol.name, vol.id)
        return clones.plan(want, self.svc.ready_clones, self.svc.pending_clones,
                           self.svc.unsupplied, sources, self.svc.config.max_warm_clones)

    def purge_trash(self) -> None:
        """Permanently delete the service's own volumes from the Verda trash.

        Trash counts toward the storage quota - the live symptom was clone
        creation failing on "Storage limit exceeded ... volumes in the trash".
        Only `_C_` and `_MV_` names are touched: a user's trashed volume is
        their recovery window and stays."""
        try:
            trashed = self.svc.client.trashed_volumes()
        except vc.VerdaError as exc:
            log.warning(fields(event="trash-list-failed", error=exc))
            return
        for vol in trashed:
            if not vol.name.startswith(("_C_", "_MV_")):
                continue
            try:
                self.svc.client.delete_volume(vol.id, permanent=True)
            except vc.VerdaError as exc:
                log.error(fields(event="trash-purge-failed",
                                  volume=vol.id, name=vol.name,
                                  error=exc))
                continue
            log.info(fields(event="trash-purged", volume=vol.id,
                             name=vol.name, region=vol.region))

    def run_clone_plan(self, plan: list[tuple[str, str, str]]) -> None:
        """Create the planned clones. No lock: these are API calls."""
        for source, region, name in plan:
            try:
                clone = self.clone_from(source, name, region)
            except CloneBusy:
                # The plan can want one template in several regions. They go
                # one per cycle rather than all at once; the next cycle
                # re-plans what is still missing.
                log.info(fields(event="clone-deferred", source=source,
                                 region=region, name=name))
                continue
            except vc.VerdaError as exc:
                log.error(fields(event="clone-failed", source=source,
                                  region=region, name=name, error=exc))
                continue
            landed = clone.region
            log.info(fields(event="cloned", source=source, name=name,
                             volume=clone.id, asked=region, landed=landed,
                             cap=self.svc.config.max_warm_clones))
            with self.svc.lock:
                if landed and landed != region:
                    self.svc.unsupplied.add((name, region))
                    log.error(fields(
                        event="clone-region-surprise", name=name,
                        asked=region, landed=landed,
                        note="the clone is kept and counts for the region it is "
                             "in; no more clones will be asked for the other one"))
                key = (name, landed or region)
                self.svc.pending_clones.setdefault(key, []).append(clone.id)

    def clone_for(self, cand: Candidate) -> str | None:
        """A ready copy this candidate can boot from, or None when it must wait.

        A copy is handed out only while MORE THAN ONE copy of its name exists
        (ready or pending, any region); the last copy of a name is held back so
        there is always something left to clone from - the pool can never be
        handed out to zero copies of a template.
        """
        name = template_for(self.svc.config, cand.instance_type, cand.location_code)
        fact = self.svc.templates.get(name or "")
        if not name or fact is None or fact.problem:
            return None
        entries = self.svc.ready_clones.get((name, cand.location_code)) or []
        if not entries:
            return None
        total = (clones.available(self.svc.ready_clones, name)
                 + clones.available(self.svc.pending_clones, name))
        if total <= 1:
            return None
        return entries[0]

    def take_clone(self, volume_id: str) -> None:
        """Mark a clone spent the moment it is handed to a create; the volume
        listing needs a cycle to catch up and must not offer it again."""
        self.svc.consumed.add(volume_id)
        for key, entries in self.svc.ready_clones.items():
            self.svc.ready_clones[key] = [e for e in entries if e != volume_id]

    def template_source_for(self, cand: Candidate) -> tuple[str, str]:
        """(source volume id, template name) to clone on demand for a candidate,
        or ("", "") if none. On-demand cloning copies the source, never consumes
        it, so any detached copy of the name serves and the last-of-its-kind guard
        does not apply here.

        A copy that is already being cloned from does not serve: one clone per
        source at a time. With several copies of a template that just picks
        another; with one, this returns nothing and the job waits, which is
        what `can_boot` turns into the queue note."""
        name = template_for(self.svc.config, cand.instance_type, cand.location_code)
        fact = self.svc.templates.get(name or "")
        if not name or fact is None or fact.problem:
            return "", ""
        src = next((v.id for v in self.svc.volumes
                    if v.name == name and not v.attached_to
                    and not self.source_busy(v.id)), "")
        return src, name

    def await_clone_detached(self, volume_id: str) -> bool:
        """Block until a fresh clone is detached (bootable), or time out. Verda
        refuses a create whose OS volume is still cloning, so an on-demand booking
        waits here rather than burning the candidate. Runs in the poll thread, so
        the wait is interruptible by shutdown."""
        deadline = time.time() + CLONE_READY_TIMEOUT
        while time.time() < deadline:
            try:
                if self.svc.client.volume(volume_id).status == clones.READY_STATUS:
                    return True
            except vc.VerdaError as exc:
                log.warning(fields(event="clone-poll-failed",
                                    volume=volume_id, error=exc))
                return False
            if self.svc._stop.wait(CLONE_POLL_SECONDS):
                return False
        return False

    def can_boot(self, job: Job, cand: Candidate) -> bool:
        """Whether this candidate can be booted now: an override or on-demand job
        needs only a template to clone from; the warm path needs a ready copy."""
        if job.request.image or not self.svc.config.warm_cache:
            return bool(job.request.image) or bool(self.template_source_for(cand)[0])
        return self.clone_for(cand) is not None
