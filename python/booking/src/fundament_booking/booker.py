"""From a queued request to a machine that is ready.

Two halves of one job. Picking decides WHICH queued booking can be served now
and, just as importantly, tells every other one what it is waiting for.
Preparation then turns a created instance into the machine that was ordered:
the login database, the tunnel where there is one, the volume plan, and the
owner's startup script - after which, and only after which, the booking is
`ready`.

Both run off the poll thread. A node that takes minutes to answer SSH must not
stall the cycle, and a booking is not committed until it does, which is why
`_booking` marks the one in flight.
"""

from __future__ import annotations

import logging
import threading
import time

from . import client as vc
from . import clones
from .accounts import USERS
from .errors import CloneBusy, Stranded
from .logfmt import fields, tail
from .model import Instance, Job, JobState, render_extrausers
from .naming import booking_description, instance_hostname
from .resolve import Candidate, free_candidates
from .shell import NODE_RUNNER, identity_apply_sh, installer

log = logging.getLogger("fundament-booking")

SSH_RETRY_SECONDS = 15


def _types(cands: list[Candidate]) -> str:
    """The instance types a waiting note names, in preference order, once
    each - a job usually lists the same type in several regions."""
    return ", ".join(dict.fromkeys(c.instance_type for c in cands))


class Booker:
    def __init__(self, svc) -> None:
        self.svc = svc

    def _volumes_blocked(self, job: Job) -> str:
        """Why this job's [[volumes]] cannot be attached right now, or "".

        A referenced volume may still be cloning (vol cp / mv -r), or attached
        to another instance. Handing it to a create anyway would just burn the
        candidate on Verda's refusal, so the job waits and its note says why.
        Shares are not gated: they are mounted, not attached.
        """
        by_id = {v.id: v for v in self.svc.volumes}
        for m in job.mount_plan:
            if m.kind != "volume":
                continue
            vol = by_id.get(m.target_id)
            if vol is None:
                return f"waiting: volume {m.target_id} is not in the listing"
            if vol.attached_to:
                return (f"waiting: volume {vol.name} is attached to "
                        f"instance {vol.attached_to}")
            if vol.status != clones.READY_STATUS:
                return f"waiting: volume {vol.name} is {vol.status}"
        return ""

    def _pickable(self, job: Job) -> tuple[str, list]:
        """(why this job cannot be booked now, the candidates that can boot).

        Exactly one side is ever non-empty, which is the point of computing
        both here: the note the user reads in `job ls` and the decision the
        picker makes come from one place and cannot drift apart. A job that
        sits in `queued` with an empty note would otherwise leave the user
        guessing whether anything is happening at all.
        """
        blocked = self._volumes_blocked(job)
        if blocked:
            return blocked, []
        wanted = [Candidate(**c) for c in job.candidates]
        free = free_candidates(wanted, self.svc.catalog.available)
        if not free:
            return f"waiting for free hardware: {_types(wanted)}", []
        bootable = [c for c in free if self.svc.pool.can_boot(job, c)]
        if not bootable:
            # Free hardware, no image to put on it: the pool is empty or its
            # clones are still copying. Distinct from the line above, because
            # the two wait on completely different things.
            return f"waiting for an OS image clone for {_types(free)}", []
        return "", bootable

    def _note(self, job: Job, reason: str) -> None:
        """Keep the waiting note in step, leaving any other message alone."""
        if reason != (job.message if job.message.startswith("waiting")
                      else ""):
            job.message = reason
            self.svc.save()

    def pick(self) -> tuple:
        """The oldest queued job something free can satisfy - and a note on
        every OTHER queued job saying what it is waiting for.

        Both happen in one pass on purpose. Returning as soon as a bookable job
        was found left every job behind it unexamined, so it sat in `queued`
        with an empty note: exactly the "is it stuck?" the note exists to
        answer, one place further down the queue.

        Caller holds the lock.
        """
        picked, free = None, []
        for job in self.svc.state.jobs:
            if job.state != JobState.QUEUED:
                continue
            reason, bootable = self._pickable(job)
            if not reason and picked is None:
                if (self.svc.instances_held()
                        >= self.svc.config.max_concurrent_instances):
                    # The cap stops the whole cycle, not just this job, so it
                    # is reported on the job that would have been booked.
                    self._note(job, "waiting for a free slot: "
                               f"{self.svc.instances_held()} instances are "
                               "running, the limit is "
                               f"{self.svc.config.max_concurrent_instances}")
                    log.info(fields(event="capped", job=job.job_id,
                                    cap=self.svc.config.max_concurrent_instances))
                    return None, []
                picked, free = job, bootable
            elif not reason:
                # Free hardware and an image, but one booking is created per
                # cycle - so this one is waiting on the queue, nothing else.
                reason = "waiting its turn: another booking is being created"
            self._note(job, reason)
        return picked, free

    def _owner_gone(self, job: Job) -> bool:
        """Whether the booking was dropped because its owner left the table.

        The directory is asked once more first, as before a push: a booking can
        wait in the queue long after its owner was disabled or left the group,
        and an instance made for him bills with nobody able to log in. Only a
        table that is an answer - the directory's, or the rendered file's - says
        he is gone; a directory that did not answer leaves the table as it was
        and drops nothing.
        """
        self.svc.follow_directory()
        with self.svc.lock:
            if job.state != JobState.QUEUED:
                return False
            if not (USERS or self.svc.users_answered) or job.owner_name in USERS:
                return False
            job.state = JobState.CANCELLED
            job.finished_at = time.time()
            job.message = (f"dropped: {job.owner_name} is no longer an account "
                           "of this service")
            self.svc.save()
        log.warning(fields(event="owner-gone", job=job.job_id, user=job.owner_name))
        return True

    def book(self, job: Job, free: list[Candidate]) -> None:
        """Try each free candidate in preference order. Any failure is the next
        candidate's turn; if all fail the job fails with the last error.

        The creates run without the lock, so the job may be cancelled or expire
        underneath. The commit re-checks and says so rather than overwriting it.
        """
        if self._owner_gone(job):
            return
        hostname = instance_hostname(job)
        script = job.request.startup.script.strip()
        override = job.request.image
        last_error = ""
        for cand in free:
            # On demand (an operator override, or warm_cache off): clone a source
            # for this one booking and boot the clone, so no source is consumed.
            # Warm path: take a ready copy from the pool.
            on_demand = bool(override) or not self.svc.config.warm_cache
            if on_demand:
                if override:
                    src, clone_name = override, f"_override {job.job_id}"
                else:
                    src, clone_name = self.svc.pool.template_source_for(cand)
                if not src:
                    last_error = (f"no template to clone {cand.instance_type} in "
                                  f"{cand.location_code} from")
                    continue
                try:
                    boot = self.svc.pool.clone_from(
                        src, clone_name, cand.location_code).id
                except CloneBusy:
                    # Someone else's booking is copying this source right now.
                    # The next candidate may have its own; if none does, the
                    # job goes back to queued and its note says it is waiting
                    # for a clone.
                    last_error = (f"the template for {cand.instance_type} is "
                                  "being copied for another booking")
                    continue
                except vc.VerdaError as exc:
                    last_error = (f"cloning {clone_name} for {cand.instance_type} "
                                  f"failed: {exc}")
                    continue
                # A create refuses an OS volume that is still cloning, so wait for
                # the clone to detach before booting from it; on timeout drop it.
                if not self.svc.pool.await_clone_detached(boot):
                    last_error = (f"clone {boot} for {cand.instance_type} in "
                                  f"{cand.location_code} did not detach in time")
                    try:
                        self.svc.client.delete_volume(boot)
                    except vc.VerdaError:
                        pass
                    continue
            else:
                with self.svc.lock:
                    boot = self.svc.pool.clone_for(cand)
                    if boot:
                        self.svc.pool.take_clone(boot)
                if boot is None:
                    # The template map or the clone pool changed under a queued job.
                    last_error = (f"nothing to boot {cand.instance_type} in "
                                  f"{cand.location_code} from")
                    continue
            try:
                created = self.svc.client.create_instance(
                    instance_type=cand.instance_type,
                    location=cand.location_code,
                    image=boot,
                    hostname=hostname,
                    description=booking_description(job,
                                                  self.svc.config.service_id),
                    # Shares too: attaching is what gives a share its export.
                    existing_volumes=[m.target_id for m in job.mount_plan],
                )
            except vc.VerdaError as exc:
                last_error = str(exc)
                if on_demand:
                    # A one-off on-demand clone; nothing reuses it, so delete it.
                    try:
                        self.svc.client.delete_volume(boot)
                    except vc.VerdaError:
                        pass
                else:
                    # Nothing was attached, so the warm clone is still usable.
                    with self.svc.lock:
                        self.svc.consumed.discard(boot)
                log.warning(fields(event="create-failed", job=job.job_id,
                                    type=cand.instance_type,
                                    region=cand.location_code, error=exc))
                continue
            with self.svc.lock:
                if job.state != JobState.QUEUED:
                    orphan = (f"instance {created.id} was created just as "
                              f"the booking turned {job.state}; the service "
                              "deletes it on a coming poll")
                    job.message = (f"{job.message}; {orphan}" if job.message
                                   else orphan)
                    self.svc.save()
                    log.warning(fields(
                        event="orphan-instance", job=job.job_id,
                        instance=created.id, state=job.state,
                        note="job left the queue mid-create; the reaper "
                             "deletes it"))
                    self.svc.notify_later(job, f"**warning** - {orphan}")
                    return
                job.instance = Instance(
                    hostname=hostname,
                    instance_id=created.id,
                    instance_type=created.instance_type or cand.instance_type,
                    location_code=created.region or cand.location_code,
                    ip=created.ip,
                    status=created.status,
                )
                # Every booking: accounts and mounts reach a node only here.
                job.state = JobState.PREPARING
                job.preparing_at = time.time()
                job.message = ("the instance exists; it is ready once it is "
                               "prepared")
                self.svc.save()
            log.info(fields(event="booked", job=job.job_id, user=job.owner_name,
                             instance=created.id, type=cand.instance_type,
                             region=cand.location_code, hostname=hostname,
                             boot_volume=boot,
                             startup="yes" if script else "none"))
            threading.Thread(target=self.prepare, args=(job,),
                             name=f"prepare-{job.job_id}", daemon=True).start()
            return
        with self.svc.lock:
            if job.state != JobState.QUEUED:
                return
            job.state = JobState.FAILED
            job.finished_at = time.time()
            job.message = f"every candidate failed; last error: {last_error}"
            self.svc.save()
        log.error(fields(event="book-failed", job=job.job_id,
                          user=job.owner_name, error=last_error))
        self.svc.notify(job, f"**failed** - {job.message}", "failed")

    def _book_off_poll(self, job: Job, free: list[Candidate]) -> None:
        """book() with the in-flight marker released whatever happens - a booking
        thread that died must not stop every later one."""
        try:
            self.book(job, free)
        except Exception as exc:
            log.error(fields(event="book-thread-failed", job=job.job_id,
                              error=f"{type(exc).__name__}: {exc}"))
        finally:
            with self.svc.lock:
                self.svc._booking = ""

    def refresh_share_exports(self, job: Job) -> None:
        """Read each share's export off Verda now that the instance exists: a
        share carries pseudo_path and mount_command only once it is attached,
        so the plan built at booking time has none. A share still without an
        export strands the job - the node would mount nothing, silently."""
        plan = []
        for m in job.mount_plan:
            if m.kind == "share":
                vol = self.svc.client.volume(m.target_id)
                if not vol.mount_command:
                    raise Stranded(
                        f"share {vol.name or m.target_id} has no NFS export "
                        f"after attaching (Verda status {vol.status!r})")
                m = m.model_copy(update={"export_path": vol.pseudo_path,
                                         "mount_command": vol.mount_command})
            plan.append(m)
        with self.svc.lock:
            job.mount_plan = plan
            self.svc.save()

    def prepare(self, job: Job) -> None:
        """Give the instance its accounts, mounts and startup script, mark the job ready.

        Its own thread: a fresh instance refuses SSH for a minute or more while
        it personalizes, and the poll must keep booking meanwhile. Every path out of
        here either reaches JobState.READY or strands the job - the instance was
        created before this ran and bills either way.
        """
        try:
            ip = self.await_ssh(job)
            self.refresh_share_exports(job)
            if self.svc.vpn.on:
                self.svc.vpn.enroll(job, ip)
            self.push_identity(job, ip)
            # Push the node-side runtime, then the startup script + mount plans,
            # and run them: the runner mounts the plans then runs the script, and
            # is enabled so a reboot re-mounts and re-runs. Installed even with an
            # empty script, because a booking may bring volumes but no script.
            self.svc.ssh_or_strand(
                job, ip, ["sudo", "bash", "-s"],
                self.svc.config.install_timeout,
                "the booking startup could not be installed",
                stdin=installer(job.owner_name, job.job_id,
                                job.request.startup.script, job.mount_plan))
            self.svc.ssh_or_strand(
                job, ip, ["sudo", NODE_RUNNER, "--now"],
                self.svc.config.startup_timeout, "the booking startup failed")
        except Stranded as exc:
            self.svc.strand(job, str(exc))
            return
        except Exception as exc:
            self.svc.strand(job, f"preparation hit {type(exc).__name__}: {exc}")
            return
        with self.svc.lock:
            job.state = JobState.READY
            job.message = ""
            self.svc.save()
        log.info(fields(event="ready", job=job.job_id, user=job.owner_name,
                         instance=job.instance.instance_id if job.instance else "",
                         ip=ip))
        self.svc.notify(job, self.svc._ready_message(job), "ready")

    def push_identity(self, job: Job, ip: str) -> None:
        """Put the login database on the node - the push that replaces the
        gateway's identity projection. Built from the service's own user
        table, so the same accounts the socket and bot know can log into the
        node. The directory is asked once more first: this is where the table
        reaches a node. No table (a bare DR start, a directory that has not
        answered yet) is a warning, not a strand: the instance is usable via the
        baked root key meanwhile. A directory that answered "nobody" is a table,
        and goes out."""
        self.svc.follow_directory()
        with self.svc.lock:
            files = render_extrausers(USERS, self.svc.config.node_group,
                                      self.svc.config.node_group_gid)
            answered = self.svc.users_answered
        if not files["passwd"] and not answered:
            log.warning(fields(event="identity-empty", job=job.job_id,
                                note="no users in the table; node keeps the "
                                     "logins it has until users.toml is filled "
                                     "or the directory answers, then `job update`"))
            return
        self.svc.ssh_or_strand(job, ip, ["bash", "-s"], self.svc.config.install_timeout,
                           "the login database could not be installed",
                           stdin=identity_apply_sh(files))
        log.info(fields(event="identity-pushed", job=job.job_id,
                         users=files["passwd"].count("\n")))

    def await_ssh(self, job: Job) -> str:
        """The instance's IP, once it answers SSH. Bounded by ssh_wait_seconds."""
        deadline = time.monotonic() + self.svc.config.ssh_wait_seconds
        why = "Verda has not reported an IP for the instance yet"
        logged = ""
        while time.monotonic() < deadline and not self.svc._stop.is_set():
            with self.svc.lock:
                ip = job.instance.ip if job.instance else ""
            if ip:
                done = self.svc.ssh(ip, ["true"], self.svc.config.ssh_connect_timeout + 10)
                if done.returncode == 0:
                    return ip
                why = tail(done)
            # Same reason again is still just the boot; a CHANGED reason is
            # news worth a line while the job sits in `preparing`.
            if why != logged:
                logged = why
                log.info(fields(event="ssh-wait", job=job.job_id,
                                 ip=ip or "none", error=why))
            self.svc._stop.wait(SSH_RETRY_SECONDS)
        if self.svc._stop.is_set():
            raise Stranded("the booking service stopped while waiting for the "
                           "instance to answer SSH")
        raise Stranded(f"the instance never answered SSH as "
                       f"{self.svc.config.node_user} within "
                       f"{self.svc.config.ssh_wait_seconds}s ({why})")
