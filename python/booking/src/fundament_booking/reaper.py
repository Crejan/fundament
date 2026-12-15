"""What stops existing, and when.

Three jobs that all answer "this should not be here any more": a queued booking
past its deadline expires, a finished one is pruned from the state once its
retention is up, and an instance no open booking holds is deleted along with
its OS volume.

The reaper is the part that spends and unspends money, so its evidence rules
are strict: it acts on the DESCRIPTION this service wrote at create time, never
on a hostname anyone could pick in the console, and never on a single listing
that contradicts the last one.
"""

from __future__ import annotations

import logging
import time

from . import client as vc
from .accounts import uid_for
from .errors import RequestError
from .logfmt import fields
from .model import INSTANCE_GONE, Instance, Job, JobState, MountIntent
from .naming import parse_description
from .request import MAX_MAX_WAIT_SECONDS, BookingRequest, HardwareAlternative
from .wire import VerdaInstance

log = logging.getLogger("fundament-booking")

# Polls a successfully-deleted instance may linger in the listing before the
# reaper concludes the delete did not take and retries it.
REAP_RECHECK_POLLS = 5


class Reaper:
    def __init__(self, svc) -> None:
        self.svc = svc
        # Poll-thread-only book-keeping: consecutive polls an
        # instance matched no open booking, the last delete error
        # per instance (one notification per distinct error), and
        # instance id -> polls it has lingered in the listing since
        # a successful delete, aged out so an ineffective delete is
        # retried.
        self._unmatched: dict[str, int] = {}
        self._reap_errors: dict[str, str] = {}
        self._reaped: dict[str, int] = {}

    def expire(self) -> bool:
        now = time.time()
        changed = False
        for job in self.svc.state.jobs:
            if job.state == JobState.QUEUED and now >= job.deadline:
                job.state = JobState.EXPIRED
                job.finished_at = now
                job.message = f"max_wait of {job.request.max_wait} passed unserved"
                log.warning(fields(event="expired", job=job.job_id,
                                    user=job.owner_name))
                self.svc.notify_later(job, f"**expired** - {job.message}",
                                      "expired")
                changed = True
        return changed

    def prune(self) -> bool:
        cutoff = time.time() - self.svc.config.job_retention_days * 86400
        keep = [j for j in self.svc.state.jobs
                if j.is_open or (j.finished_at or j.submitted_at) > cutoff]
        if len(keep) == len(self.svc.state.jobs):
            return False
        self.svc.state.jobs = keep
        return True

    def reap(self) -> None:
        """Reconcile the account's instances with the bookings.

        "Ours" is the instance_hostname/description scheme AND, if a service_id
        is set, a matching one. For each of ours: an OPEN booking holds it
        (leave it); a CLOSED booking (rm/expire/cancel) means it must go (two
        polls, since a fresh listing lags, then delete); NO record at all means
        a lost or moved state, so ADOPT it - reconstruct the booking from the
        cloud rather than delete a node that may still be in use. A failed
        delete is retried every cycle: the instance bills until it is gone."""
        with self.svc.lock:
            if self.svc._suspect:
                # A suspect cycle must not advance any counter, adopt or delete:
                # wait for listings that add up.
                return
            quarantined = set(self.svc.state.quarantined)
            instances = list(self.svc.instances)
        mine = self.svc.config.service_id
        listed = {i.id for i in instances}
        self._reaped = {i: n for i, n in self._reaped.items() if i in listed}
        for gone in [i for i in self._unmatched if i not in listed]:
            del self._unmatched[gone]
            self._reap_errors.pop(gone, None)
        deleting = {i.id for i in instances if "delet" in i.status.lower()}
        for inst in instances:
            iid = inst.id
            parsed = parse_description(inst.description)
            # A delete we issued that returned success but the instance is
            # still listed and NOT deleting: the delete did not take. Age the
            # `reaped` mark out so it is retried, rather than billing forever.
            if iid in self._reaped and iid not in deleting:
                self._reaped[iid] += 1
                if self._reaped[iid] >= REAP_RECHECK_POLLS:
                    log.warning(fields(event="reap-ineffective", instance=iid,
                                        status=inst.status, note="retrying"))
                    del self._reaped[iid]
            # Not ours / cannot act: not our description; a delete already
            # issued; a quarantined record we could not read; already deleting;
            # or another deployment's (service_id mismatch). A tokenless
            # instance with a service_id set is another era's, left alone.
            foreign_service = bool(mine) and (parsed[1] if parsed else "") != mine
            if (parsed is None or iid in self._reaped or iid in quarantined
                    or iid in deleting or foreign_service):
                self._unmatched.pop(iid, None)
                continue
            with self.svc.lock:
                job = self.svc.job(parsed[0])
            if job is not None and job.is_open:
                # An open booking holds it: managed, not a stray.
                self._unmatched.pop(iid, None)
                continue
            if job is None:
                # Ours by description + service_id, but NO record at all - a lost
                # or moved state, never a mid-create race (book always leaves a
                # record). Adopt rather than delete a possibly-live node; this is
                # what lets a restart or a DR takeover keep every billing box.
                self._unmatched.pop(iid, None)
                self._adopt(inst, parsed)
                continue
            # A CLOSED booking: its instance must go. Two polls, since a fresh
            # create's listing may lag a cycle.
            self._unmatched[iid] = self._unmatched.get(iid, 0) + 1
            if self._unmatched[iid] >= 2:
                self._reap_one(inst, parsed)

    def _adopt(self, inst: VerdaInstance,
               parsed: tuple[str, str, str]) -> None:
        """Reconstruct a booking from a listed instance we have no record for.
        The description gives the job id, owner and name; the live instance
        gives the hardware, region, ip and attached data volumes; the original
        request (max_wait, the startup script, the mount points) is gone. The
        job is STRANDED, never ready: nothing says the node got its accounts
        and mounts, and preparing it again would replace its startup script
        with an empty one. The owner checks it and `rm`s it."""
        job_id, _service, owner, name = parsed
        now = time.time()
        with self.svc.lock:
            if self.svc.job(job_id) is not None:
                return  # already recorded (idempotent; a race with a save)
            mount_plan = [MountIntent(kind="volume", target_id=v.id,
                                      mount_point="")
                          for v in self.svc.volumes
                          if v.attached_to == inst.id and not v.is_os_volume]
            try:
                request = BookingRequest(name=name, hardware=[
                    HardwareAlternative(instance_type=inst.instance_type
                                        or "unknown")])
            except RequestError as exc:
                log.warning(fields(event="adopt-skipped", instance=inst.id,
                                    job=job_id, error=exc))
                return
            job = Job(
                job_id=job_id, owner_uid=uid_for(owner), owner_name=owner,
                submitted_at=now, deadline=now + MAX_MAX_WAIT_SECONDS,
                state=JobState.STRANDED, request=request,
                candidates=[{"instance_type": inst.instance_type,
                             "location_code": inst.region}],
                mount_plan=mount_plan,
                instance=Instance(hostname=inst.name, instance_id=inst.id,
                                  instance_type=inst.instance_type,
                                  location_code=inst.region, ip=inst.ip,
                                  status=inst.status))
            self.svc.state.jobs.append(job)
            self.svc.state.next_seq = max(self.svc.state.next_seq, int(job_id) + 1)
            self.svc.save()
        self.svc.strand(job, "adopted after the booking state was lost: the "
                             "original request is unknown and nothing shows "
                             "the node was prepared")
        log.info(fields(event="adopted", job=job_id, owner=owner,
                         instance=inst.id, ip=inst.ip, type=inst.instance_type))

    def _reap_one(self, inst: VerdaInstance,
                  parsed: tuple[str, str, str]) -> None:
        iid, host = inst.id, inst.name
        job_id, _service, owner, name = parsed
        topic = f"{job_id} {name}".strip()
        resurrected = False
        with self.svc.lock:
            job = self.svc.job(job_id)
            if (job is not None and job.state == JobState.REMOVED
                    and job.message.startswith(INSTANCE_GONE)):
                # The listing claimed this instance was gone and the booking
                # was closed on that claim; the instance being back proves the
                # listing lied. Reopen instead of deleting what the user
                # still had - stranded, so it is open, held and never pruned.
                job.state = JobState.STRANDED
                job.finished_at = None
                job.message = ("the instance vanished from the listing and "
                               "came back, so the booking was closed on bad "
                               "data and is reopened; check the instance - "
                               f"`fundament-booking job rm {job.job_id}` still "
                               "removes it")
                self.svc.save()
                self._unmatched.pop(iid, None)
                resurrected = True
            os_ids = [v.id for v in self.svc.volumes
                      if v.attached_to == iid and v.is_os_volume]
            volumes_listed = bool(self.svc.volumes)
        if resurrected:
            log.warning(fields(event="booking-resurrected", job=job.job_id,
                                instance=iid))
            self.svc.notify(job, f"**reopened** - {job.message}", "reopened")
            return
        try:
            if not os_ids:
                if not volumes_listed:
                    # An empty volume listing is a degraded answer, not a
                    # fact about this instance; wait for a real one.
                    log.info(fields(event="reap-wait-volumes", instance=iid))
                    return
                # Deleting the instance alone would hand a used clone back to
                # the warm pool, with the user's data on it.
                raise vc.VerdaError("its OS volume is not in the volume listing")
            # The OS volume is a consumed clone - a service object; trashed
            # it would keep counting against the quota.
            self.svc.client.instance_action(iid, "delete", volume_ids=os_ids,
                                        permanent=True)
        except vc.VerdaError as exc:
            if self._reap_errors.get(iid) != str(exc):
                self._reap_errors[iid] = str(exc)
                log.error(fields(event="reap-failed", instance=iid,
                                  hostname=host, job=job_id, error=exc,
                                  note="retried every poll"))
                content = (f"**remove failed** - deleting instance {iid} "
                           f"({host}) hit: {exc}. The service retries every "
                           "poll; the instance bills until it is gone.")
                if job:
                    self.svc.notify(job, content)
                else:
                    self.svc.notify_user(owner, topic, content)
            return
        self._reap_errors.pop(iid, None)
        self._reaped[iid] = 0
        with self.svc.lock:
            if job and not job.is_open:
                job.message = ("instance and OS volume deleted for good; "
                               "volumes from the request were kept")
                self.svc.save()
        log.info(fields(event="reaped", instance=iid, hostname=host,
                         job=job_id, owner=owner))
        content = (f"**instance deleted** - {iid} ({host}) and its OS volume "
                   "are gone for good; volumes from the request were kept")
        if job:
            self.svc.notify(job, content, "removed")
        else:
            self.svc.notify_user(owner, topic, content, "removed")
