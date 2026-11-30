"""The booking service: a Unix socket, a job list, and a poll loop.

The socket is the whole trust boundary. `SO_PEERCRED` hands the kernel's idea of
the caller's uid straight to the accept side, so identity never depends on file
ownership or on anything the caller can write. The socket mode is open on
purpose: any lab user may connect, and what they may do is decided from the
peercred uid.

Read requests (hardware, volumes, shares, instances) are answered from the
caches the poll fills, so the CLI needs no credential of its own.

The poll runs in its own thread and never holds the state lock across a network
call. Handlers touch no network - except storage creation, which makes its one
bounded call without holding the lock - so a slow or stuck Verda call can never
make the CLI unresponsive.

A booking is not ready when the instance exists, it is ready when its startup
script has run. That last step is an SSH session into the new instance, and it
gets a thread of its own so a node that takes minutes to answer does not stall
the poll.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import socket
import struct
import subprocess
import threading
import time

from . import __version__, booker, clonepool, clones, handlers, reaper, shell, vpn
from . import client as vc
from .accounts import (
    USERS,
    disabled,
    load_users,
    sssd_attrs,
    sssd_members,
    sssd_records,
)
from .bot import ZulipBot
from .errors import NotReady, Stranded
from .logfmt import fields, setup_logging, tail
from .model import (
    HOLDING_STATES,
    INSTANCE_GONE,
    BookingConfig,
    Job,
    JobState,
    NotifyPrefs,
    default_prefs,
)
from .naming import login_line
from .notify import ZulipNotifier
from .resolve import Catalog
from .settings import load_config, read_credentials
from .store import load_prefs, load_state, save_prefs, save_state
from .wire import InstanceTypeFact, VerdaInstance, VerdaVolume
from .zuliprc import read_zuliprc

log = logging.getLogger("fundament-booking")

MAX_REQUEST_BYTES = 256 * 1024
_UCRED = struct.Struct("3i")

# How many consecutive self-contradicting listings freeze the close/reap
# before the listing is believed again. Covers a real blip; past it the
# freeze would just bill forever and pin the concurrency cap.
SUSPECT_MAX_POLLS = 5
# How long a push or the start waits for a reading of the directory before it
# goes on with the table in place.
DIRECTORY_WAIT = 20.0

IPA_MARKER = "/etc/ipa/default.conf"


def on_directory(config: BookingConfig) -> bool:
    """Where accounts come from: read live through SSSD on a host joined to the
    realm, else from the table the deploy rendered and shipped. Live wins because
    a key rotated in IPA, or a person removed, then reaches the next node without
    waiting for a deploy."""
    return bool(config.users_group) and os.path.exists(IPA_MARKER)


# What a collaborator may reach for: the state it shares with the service, and
# a few named facilities. The point is what is absent - pick, book, prepare,
# tick, serve. Reaching for those would make a part into a second driver, which
# is the coupling the split removed. Enforced by
# tests/booking/test_layering.py, so it is a boundary and not an
# intention; handlers.Api is exempt there, because answering `job update` means
# pushing to a node, which IS the pipeline.
SHARED_WITH_COLLABORATORS = frozenset({
    # state
    "catalog", "client", "config", "consumed", "instances", "lock",
    "pending_clones", "ready_clones", "sh", "state", "template_problems",
    "templates", "type_facts", "unsupplied", "users_answered", "volumes",
    "_booking", "_stop", "_suspect",
    # each other: the booker needs the clone pool and the tunnel
    "booker", "pool", "vpn",
    # facilities
    "follow_directory", "instances_held", "job", "notify", "notify_later",
    "notify_user", "prefs", "prefs_for", "save_prefs_for", "_ready_message",
    "require_cache", "save", "ssh", "ssh_or_strand", "strand",
})


class BookingService:
    def __init__(self, config: BookingConfig, client: vc.Client,
                 notifier: ZulipNotifier | None = None) -> None:
        self.config = config
        self.client = client
        self.notifier = notifier
        self.sh = shell.Ssh(config)
        self.state = load_state(config.state_file)
        # user -> their own notification settings; absent means the config's.
        self.prefs: dict[str, NotifyPrefs] = load_prefs(config.state_file)
        self.catalog = Catalog()
        # What each type id means, from /instance-types: GPU count and model,
        # or CPU cores. The listing shows it so nobody decodes type ids by eye.
        self.type_facts: dict[str, InstanceTypeFact] = {}
        self.volumes: list[VerdaVolume] = []
        self.instances: list[VerdaInstance] = []
        self.poll_at = 0.0
        # Template facts and warm clones, rebuilt from every volume listing.
        self.templates: dict[str, clones.TemplateFact] = {}
        self.template_problems = ""
        self.ready_clones: dict[tuple[str, str], list] = {}
        self.pending_clones: dict[tuple[str, str], list] = {}
        # Clones handed to a create whose listing has not caught up yet, and
        # pairs a clone provably cannot serve.
        self.consumed: set[str] = set()
        self.unsupplied: set[tuple[str, str]] = set()
        # The booking currently being created, if any. book() runs off the poll
        # thread (it waits on clones and creates), and a job stays QUEUED until
        # it commits - so without this the next tick would pick it up again and
        # book it twice.
        self._booking = ""
        # Whether the account table is the directory's answer. Only then does an
        # empty one mean nobody, rather than that nothing filled it.
        self.users_answered = False
        # The one reading of the directory under way, or the last one.
        self._reading: threading.Thread | None = None
        # Guards everything above, and the account table. Never held across a
        # network call.
        self.lock = threading.RLock()
        # Notifications queued from under the lock; tick sends them after it
        # lets go, because a Zulip call is a network call like any other.
        self._notify_queue: list[tuple[Job, str, str]] = []
        # Why the latest listings are not to be believed, or "". While set,
        # nothing is closed and nothing is reaped: a degraded answer must
        # never become a delete.
        self._suspect = ""
        self._suspect_polls = 0
        # The collaborators. Each holds this service to reach the state
        # above; what each one owns is in its own module docstring.
        self.vpn = vpn.Tunnel(self)
        self.api = handlers.Api(self)
        self.pool = clonepool.ClonePool(self)
        self.reaper = reaper.Reaper(self)
        self.booker = booker.Booker(self)
        self._stop = threading.Event()
        self.adopt_interrupted()

    # --- state ------------------------------------------------------------
    def adopt_interrupted(self) -> None:
        """A restart mid-preparation leaves an instance nobody is watching.

        The script may or may not have run and nothing recorded which, so the job
        is stranded rather than resumed: it keeps the instance in view instead of
        quietly claiming a readiness that was never established.
        """
        for job in [j for j in self.state.jobs if j.pending_action == "remove"]:
            # main's `rm --force` recorded the delete as an intent this build
            # no longer executes; close the booking, the reaper collects it.
            job.pending_action = ""
            job.state = JobState.REMOVED
            job.finished_at = time.time()
            job.message = ("removed before an update; the instance and its "
                           "OS volume are queued for deletion")
            self.save()
            log.info(fields(event="legacy-remove-adopted", job=job.job_id))
        for job in [j for j in self.state.jobs if j.state == JobState.PREPARING]:
            self.strand(job, "the booking service restarted while preparing this "
                             "instance, so its startup script may not have run")

    def handle(self, uid: int, request: dict) -> dict:
        """The one way in, for the socket and for the chat frontend alike.

        Kept on the service rather than making every caller reach for `.api`:
        this is the public surface, and which object answers behind it is an
        internal arrangement.
        """
        return self.api.handle(uid, request)

    def require_cache(self) -> None:
        """Refuse a request that would be answered out of an empty cache.

        Answered, never waited on: a socket handler must not block on the poll
        thread. On the service rather than in either half of the API, so
        neither has to import the other for it.
        """
        if not self.poll_at:
            raise NotReady(
                "the booking service has not completed its first Verda poll "
                "yet, so it has nothing to answer from. Try again in a moment; "
                "`sudo journalctl -u cloud-booking` says how the poll is going.")

    def save(self) -> None:
        save_state(self.config.state_file, self.state)

    def prefs_for(self, user: str) -> NotifyPrefs:
        """This user's settings, or the shipped defaults if they never set any."""
        return self.prefs.get(user) or default_prefs(self.config)

    def save_prefs_for(self, user: str, prefs: NotifyPrefs) -> None:
        self.prefs[user] = prefs
        save_prefs(self.config.state_file, self.prefs)

    def notify(self, job: Job, content: str, kind: str = "") -> None:
        """Tell the owner about this job. Everything that happens after the
        CLI command already returned - ready, a terminal state, a failed
        action - is invisible until the next `job ls`, so it is pushed here.

        `kind` names the job state this reports, and the owner's allowlist may
        drop it. An UNTAGGED call is an error or the result of an action the
        user asked for, and always goes out: a silenced failure leaves an
        instance billing that its owner believes is gone."""
        if self.notifier is None:
            return
        if not self.prefs_for(job.owner_name).wants(kind):
            return
        topic = f"{job.job_id} {job.request.name}".strip()
        self.notifier.send(job.owner_name, topic, content)

    def notify_user(self, user: str, topic: str, content: str,
                    kind: str = "") -> None:
        """notify for events that belong to no local job (a storage move, or a
        reap whose booking is already pruned). `user` may come from an
        instance description - operator-writable - so it is only trusted when
        it is a known account; an unknown name is logged, never messaged."""
        if self.notifier is None:
            return
        if (USERS or self.users_answered) and user not in USERS:
            log.warning(fields(event="notify-unknown-user", user=user))
            return
        if not self.prefs_for(user).wants(kind):
            return
        self.notifier.send(user, topic, content)

    def notify_later(self, job: Job, content: str, kind: str = "") -> None:
        """Queue a notification from under the lock; tick sends it once the
        lock is released."""
        self._notify_queue.append((job, content, kind))

    def drain_notifications(self) -> None:
        with self.lock:
            queued, self._notify_queue = self._notify_queue, []
        for job, content, kind in queued:
            self.notify(job, content, kind)

    def _ready_message(self, job: Job) -> str:
        ip = job.instance.ip if job.instance else ""
        return (f"**ready** - login on your mac:\n"
                f"```\n{login_line(job, self.config.dns_zone, self.config.login_ssh_tag)}"
                "\n```\n"
                f"The name needs the lab VPN; without it use the ip {ip}.")

    def job(self, job_id: str) -> Job | None:
        return next((j for j in self.state.jobs if j.job_id == job_id), None)

    # --- polling ----------------------------------------------------------
    def fetch(self) -> tuple:
        """Every network call of a cycle. No lock is held here."""
        types = self.client.instance_types()
        return (
            Catalog.build(
                [t.instance_type for t in types],
                self.client.locations(),
                self.client.availability(),
            ),
            {t.instance_type: t for t in types},
            self.client.volumes(),
            self.client.instances(),
            time.monotonic()
        )

    def tick(self) -> None:
        # Every cycle, not only before a push: the chat listener admits by the
        # table too, and a start without an answer must not need a booking to
        # end.
        self.follow_directory(wait=0)
        poll = self.fetch()
        with self.lock:
            raw = self._listing_suspect(instances=poll[3], volumes=poll[2])
            # A blip lasts a poll or two; a contradiction that persists for
            # SUSPECT_MAX_POLLS is no longer distinguishable from reality, and
            # freezing forever bills forever and pins the concurrency cap. So
            # the freeze is bounded: past the budget the listing is believed
            # again (a wrong close is still recoverable - the reaper reopens a
            # booking whose instance reappears). It is re-logged every cycle.
            self._suspect_polls = self._suspect_polls + 1 if raw else 0
            suspect = raw if self._suspect_polls <= SUSPECT_MAX_POLLS else ""
            if raw and not suspect:
                log.error(fields(event="listing-suspect-expired", note=raw,
                                  polls=self._suspect_polls,
                                  action="believing the listing again"))
            elif suspect:
                log.warning(fields(event="listing-suspect", note=suspect,
                                    polls=self._suspect_polls))
            elif self._suspect:
                log.info(fields(event="listing-recovered"))
            self._suspect = suspect
            self.catalog, self.type_facts, self.volumes, self.instances, self.poll_at = poll
            self.pool.check_templates()
            self.pool.index_clones()
            changed = self.reaper.expire()
            changed = self.job_warnings() or changed
            changed = self.refresh_instances() or changed
            changed = self.reaper.prune() or changed
            due_moved, notices = self.periodic_notices()
            if changed or due_moved:
                self.save()
            plan = self.pool.clone_plan()
        # Everything below is network, so it runs outside the lock. The
        # reaper early: a removed booking's instance should be gone before
        # this cycle's pick books new ones.
        self.drain_notifications()
        for user, content in notices:
            self.notify_user(user, self.config.zulip_general_topic, content)
        self.run_actions()
        self.reaper.reap()
        self.vpn.sync_peers()
        self.run_moves()
        self.run_copies()
        self.pool.purge_trash()
        self.pool.run_clone_plan(plan)
        with self.lock:
            job, free = (None, []) if self._booking else self.booker.pick()
            if job is not None:
                self._booking = job.job_id
        # Its own thread: booking waits for a clone to become bootable and then
        # creates the instance, which together take long enough that doing it
        # here would stop the poll - and every read the CLI answers from the poll
        # cache would go stale while a booking is in flight.
        if job is not None:
            threading.Thread(target=self.booker._book_off_poll, args=(job, free),
                             name=f"book-{job.job_id}", daemon=True).start()

    def poll_forever(self) -> None:
        """The poll thread. No failure here may end the loop."""
        while not self._stop.is_set():
            started = time.monotonic()
            log.info(fields(event="poll-start"))
            try:
                self.tick()
                with self.lock:
                    log.info(fields(
                        event="poll-ok", duration=f"{time.monotonic() - started:.1f}s",
                        types=len(self.catalog.instance_types),
                        free=len(self.catalog.available),
                        volumes=len(self.volumes), instances=len(self.instances),
                        clones_ready=sum(len(v) for v in self.ready_clones.values()),
                        clones_pending=sum(len(v) for v in self.pending_clones.values()),
                        open_jobs=sum(1 for j in self.state.jobs if j.is_open)))
            except Exception as exc:
                log.error(fields(
                    event="poll-failed", duration=f"{time.monotonic() - started:.1f}s",
                    error=f"{type(exc).__name__}: {exc}"))
            # Queued notifications go out even when the poll failed before
            # its own drain (a handler may have queued since the last cycle).
            try:
                self.drain_notifications()
            except Exception as exc:
                log.error(fields(event="drain-failed", error=exc))
            self._stop.wait(self.config.poll_interval)

    def _listing_suspect(self, instances: list, volumes: list) -> str:
        """Why this cycle's listings look like a degraded answer, or "".

        The API answering 200 with an empty or truncated body is
        indistinguishable from real deletions record by record - but not in
        aggregate: every held instance vanishing at once, an empty account
        that supposedly still attaches volumes, or a volume still attached to
        an instance the listing dropped, are all contradictions. Caller holds
        the lock."""
        held = {j.instance.instance_id
                for j in self.state.jobs if j.is_open and j.instance}
        absent = held - {i.id for i in instances}
        if not absent:
            return ""
        if not instances:
            return (f"the instance listing is empty while {len(absent)} "
                    "booked instances should exist")
        if len(absent) >= 2:
            return (f"{len(absent)} booked instances vanished from one "
                    "listing at once")
        attached = {v.attached_to for v in volumes if v.attached_to}
        if absent & attached:
            return ("an instance missing from the listing still has volumes "
                    "attached")
        return ""

    def job_warnings(self) -> bool:
        """The two one-shot per-job warnings, before either silence becomes a
        surprise. Caller holds the lock; both go out through notify_later.

        Nothing else is said between "queued" and "expired", or between
        "booked" and "ready", so a wait that will not be served and a startup
        script that hung both look exactly like patience until it is too late.
        The markers live on the job record, so a restart does not re-warn.
        """
        now = time.time()
        changed = False
        for job in self.state.jobs:
            prefs = self.prefs_for(job.owner_name)
            if (job.state == JobState.QUEUED and not job.expiry_warned
                    and prefs.expiry_percent
                    and now >= job.submitted_at + (job.deadline - job.submitted_at)
                    * prefs.expiry_percent / 100):
                job.expiry_warned = True
                changed = True
                left = max(0, int((job.deadline - now) / 60))
                # There is no command that extends a booking - checked against
                # cli.py, not assumed - so the hint is the one path that works.
                self.notify_later(job, (
                    f"**expiring soon** - nothing has been free to serve this "
                    f"booking, and it gives up in about {left} minutes "
                    f"(max_wait {job.request.max_wait}). A booking cannot be "
                    f"extended: `fundament-booking job rm {job.job_id}` cancels it, "
                    "then submit the request again with a longer `max_wait`. "
                    "`fundament-booking hardware --free` shows what is free now."))
            if (job.state == JobState.PREPARING and not job.stall_warned
                    and prefs.stall_minutes and job.preparing_at
                    and now - job.preparing_at >= prefs.stall_minutes * 60):
                job.stall_warned = True
                changed = True
                waited = int((now - job.preparing_at) / 60)
                self.notify_later(job, (
                    f"**still preparing** - the instance has been preparing for "
                    f"{waited} minutes; a startup script that hangs looks exactly "
                    "like this. It is running and billing meanwhile. "
                    f"`fundament-booking job rm {job.job_id}` deletes it and its OS "
                    "volume."))
        return changed

    def periodic_notices(self) -> tuple[bool, list[tuple[str, str]]]:
        """The per-user heartbeat and cost digest, as (user, content) pairs.

        Returns (the due times moved, the messages). Caller holds the lock;
        the caller sends them AFTER letting go, because
        a Zulip call is a network call. The due times live in the state index,
        so a restart loop cannot turn a digest into a flood. The clock advances
        even when there is nothing to say, so queueing a booking does not
        immediately produce a heartbeat.
        """
        now = time.time()
        owners = sorted({j.owner_name for j in self.state.jobs if j.is_open})
        before = dict(self.state.periodic_at)
        out = []
        for user in owners:
            prefs = self.prefs_for(user)
            jobs = [j for j in self.state.jobs
                    if j.is_open and j.owner_name == user]
            for kind, minutes, render in (
                    ("heartbeat", prefs.heartbeat_minutes, self._heartbeat),
                    ("digest", prefs.digest_minutes, self._digest)):
                key = f"{kind}:{user}"
                if not minutes:
                    self.state.periodic_at.pop(key, None)
                    continue
                due = self.state.periodic_at.get(key)
                if due is None:
                    self.state.periodic_at[key] = now
                    continue
                if now - due < minutes * 60:
                    continue
                self.state.periodic_at[key] = now
                content = render(jobs, now)
                if content:
                    out.append((user, content))
        live = {f"{k}:{u}" for u in owners for k in ("heartbeat", "digest")}
        for key in [k for k in self.state.periodic_at if k not in live]:
            del self.state.periodic_at[key]
        return self.state.periodic_at != before, out

    @staticmethod
    def _age(since: float, now: float) -> str:
        hours = max(0, int((now - since) / 3600))
        return f"{hours // 24}d {hours % 24}h" if hours >= 24 else f"{hours}h"

    def _heartbeat(self, jobs: list[Job], now: float) -> str:
        """Only when something is actually waiting - an "all quiet" every hour
        is the kind of message people mute the channel over."""
        queued = [j for j in jobs if j.state == JobState.QUEUED]
        if not queued:
            return ""
        lines = [f"- {j.job_id} {j.request.name}: waiting {self._age(j.submitted_at, now)}"
                 f", gives up {time.strftime('%Y-%m-%d %H:%M', time.localtime(j.deadline))}"
                 for j in queued]
        return (f"**still queued** - {len(queued)} booking(s) waiting for free "
                "hardware:\n" + "\n".join(lines))

    def _digest(self, jobs: list[Job], now: float) -> str:
        """What is open and how long it has been - the only thing that catches a
        booking nobody remembers. A booking has no lifetime: it runs until
        `job rm`, and a PAUSED instance keeps its reservation and its bill."""
        if not jobs:
            return ""
        lines = [f"- {j.job_id} {j.request.name}: {j.state}, open "
                 f"{self._age(j.submitted_at, now)}"
                 + (" (stopped, still billing)" if j.state == JobState.PAUSED
                    else "")
                 for j in jobs]
        return (f"**open bookings** - {len(jobs)} of yours; a booking runs "
                "until you end it, and a paused instance keeps its reservation "
                "and its bill:\n" + "\n".join(lines)
                + "\n\n`fundament-booking job rm <id>` ends one you no longer need.")

    def instances_held(self) -> int:
        """Every job that owns a live instance, including a stranded one: it
        bills like any other, and what the cap guards is the bill."""
        return sum(1 for j in self.state.jobs if j.state in HOLDING_STATES)

    def run_actions(self) -> None:
        """Execute asked-for pause/resume. Network, so no lock is held across
        the calls; a failure lands in the job message and the intent is
        cleared, so the user re-asks rather than the service retrying forever."""
        with self.lock:
            todo = [j for j in self.state.jobs if j.pending_action and j.instance]
        for job in todo:
            action, iid = job.pending_action, job.instance.instance_id
            if action not in ("pause", "resume"):
                # A foreign or future state file; defaulting to start turned
                # a legacy remove into a power-on once. Refuse loudly.
                with self.lock:
                    job.pending_action = ""
                    job.message = f"unknown pending action {action!r} dropped"
                    self.save()
                log.error(fields(event="action-unknown", job=job.job_id,
                                  action=action))
                continue
            try:
                self.client.instance_action(
                    iid, "shutdown" if action == "pause" else "start")
            except vc.VerdaError as exc:
                with self.lock:
                    job.pending_action = ""
                    job.message = f"{action} failed: {exc}"
                    self.save()
                log.error(fields(event=f"{action}-failed", job=job.job_id,
                                  instance=iid, error=exc))
                self.notify(job, f"**{action} failed** - {exc}")
                continue
            with self.lock:
                job.pending_action = ""
                if action == "pause":
                    job.state = JobState.PAUSED
                    job.message = (f"stopped, still reserved and billing; "
                                   f"`fundament-booking job resume {job.job_id}` starts it")
                    done = f"**paused** - {job.message}"
                else:
                    job.state = JobState.READY
                    job.message = ""
                    done = "**resumed** - the instance is running again."
                self.save()
            log.info(fields(event=f"{action}-done", job=job.job_id,
                             instance=iid, user=job.owner_name))
            self.notify(job, done, "paused" if action == "pause" else "resumed")

    def run_moves(self) -> None:
        """Finish region moves whose copy is complete. Network, so no lock is
        held across the calls."""
        with self.lock:
            moves = list(self.state.moves)
            by_id = {v.id: v for v in self.volumes}

        def drop(move, level, event, notify="", **kw):
            with self.lock:
                self.state.moves.remove(move)
                self.save()
            level(fields(event=event, source=move.source_id,
                          clone=move.clone_id, region=move.region, **kw))
            if notify:
                self.notify_user(move.requester, move.final_name, notify)

        for move in moves:
            clone = by_id.get(move.clone_id)
            if clone is None:
                # One absent listing may be lag; three mean the clone is gone.
                move.misses += 1
                if move.misses >= 3:
                    drop(move, log.error, "storage-move-lost",
                         note="the copy vanished; the source is kept",
                         notify=f"**move failed** - the copy of {move.final_name} "
                                f"to {move.region} vanished; the source is kept")
                continue
            if clone.status in clones.PENDING_STATUS:
                continue
            if clone.status != clones.READY_STATUS:
                drop(move, log.error, "storage-move-failed",
                     status=clone.status,
                     note="the source is kept; the _MV_ copy remains and "
                          "`vol ls -a` shows it",
                     notify=f"**move failed** - the copy of {move.final_name} to "
                            f"{move.region} ended {clone.status}; the source is "
                            "kept and the `_MV_` copy shows in `vol ls -a`")
                continue
            if clone.region != move.region:
                drop(move, log.error, "storage-move-misplaced",
                     landed=clone.region,
                     note="the copy landed elsewhere; the source is kept and "
                          "the _MV_ copy remains, `vol ls -a` shows it",
                     notify=f"**move failed** - the copy of {move.final_name} landed "
                            f"in {clone.region}, not {move.region}; the source "
                            "is kept and the `_MV_` copy shows in `vol ls -a`")
                continue
            try:
                self.client.delete_volume(move.source_id)
                self.client.rename_volume(move.clone_id, move.final_name)
            except vc.VerdaError as exc:
                drop(move, log.error, "storage-move-incomplete", error=exc,
                     note="finish by hand: the copy is complete",
                     notify=f"**move failed** - the copy of {move.final_name} to "
                            f"{move.region} is complete, but the cleanup hit: "
                            f"{exc}. Finish by hand: delete the source, rename "
                            "the `_MV_` copy")
                continue
            drop(move, log.info, "storage-moved", name=move.final_name,
                 requester=move.requester,
                 notify=("" if move.final_name.startswith(vc.HIDDEN_PREFIX) else
                         f"**moved** - {move.final_name} is now in "
                         f"{move.region}; the old copy is deleted"))

    def run_copies(self) -> None:
        """Tell a requester when their `vol cp` has actually landed. The CLI can
        only report that Verda accepted the clone; the data takes as long as it
        takes, and until now nothing said when it was done."""
        with self.lock:
            copies = list(self.state.copies)
            by_id = {v.id: v for v in self.volumes}

        def done(copy, level, event, message, **kw):
            with self.lock:
                if copy in self.state.copies:
                    self.state.copies.remove(copy)
                    self.save()
            level(fields(event=event, volume=copy.clone_id, name=copy.name,
                          region=copy.region, **kw))
            self.notify_user(copy.requester, copy.name, message)

        for copy in copies:
            vol = by_id.get(copy.clone_id)
            if vol is None:
                # One absent listing may be lag; three mean it is not coming.
                copy.misses += 1
                with self.lock:
                    self.save()
                if copy.misses >= 3:
                    done(copy, log.error, "storage-copy-lost",
                         f"**copy failed** - {copy.name} vanished from the "
                         "account before the copy finished")
                continue
            if vol.status in clones.PENDING_STATUS:
                continue
            if vol.status == clones.READY_STATUS:
                done(copy, log.info, "storage-copied",
                     f"**copied** - {copy.name} is ready in {vol.region}")
            else:
                done(copy, log.error, "storage-copy-failed", status=vol.status,
                     message=f"**copy failed** - {copy.name} ended "
                             f"{vol.status}; `fundament-booking vol ls -a` shows it")

    def ssh(self, ip: str, argv: list[str], timeout: int,
            stdin: str | None = None) -> subprocess.CompletedProcess:
        """shell.Ssh.node, with a timeout translated into booking vocabulary:
        the transport says the command did not finish, this layer says the
        booking is stranded."""
        try:
            return self.sh.node(ip, argv, timeout, stdin)
        except shell.Timeout as exc:
            raise Stranded(str(exc)) from exc

    def ssh_or_strand(self, job: Job, ip: str, argv: list[str], timeout: int,
                      what: str, stdin: str | None = None) -> None:
        done = self.ssh(ip, argv, timeout, stdin)
        if done.returncode != 0:
            raise Stranded(f"{what} (exit {done.returncode}): {tail(done)}")
        log.info(fields(event="node-command", job=job.job_id, ip=ip,
                         command=argv[-1], rc=done.returncode))

    def strand(self, job: Job, why: str) -> None:
        """End a job whose instance exists but is not what was ordered. It stays
        open, named and unpruned, because it is running and billing."""
        inst = job.instance
        where = f"{inst.instance_id} ({inst.ip or 'no ip'})" if inst else "an instance"
        with self.lock:
            job.state = JobState.STRANDED
            job.message = (f"{why}. Instance {where} is running and billing: "
                           f"check it, then `fundament-booking job rm {job.job_id}` "
                           "deletes it and its OS volume.")
            self.save()
            # Queued, not sent: strand runs during __init__ (before the
            # socket binds) and on prepare threads; Zulip must delay neither.
            self.notify_later(job, f"**stranded** - {job.message}",
                              "stranded")
        log.error(fields(event="stranded", job=job.job_id, user=job.owner_name,
                          instance=inst.instance_id if inst else "",
                          ip=inst.ip if inst else "", reason=why))

    def refresh_instances(self) -> bool:
        by_id = {i.id: i for i in self.instances}
        attached = {v.attached_to for v in self.volumes if v.attached_to}
        changed = False
        for job in self.state.jobs:
            if not job.is_open or not job.instance:
                continue
            fresh = by_id.get(job.instance.instance_id)
            if not fresh:
                # Deleted outside the service (the console). preparing is left
                # to its own thread, and one absent listing may just be lag;
                # two in a row close the job so the cap slot comes back.
                if job.state == JobState.PREPARING or job.pending_action:
                    continue
                if self._suspect or job.instance.instance_id in attached:
                    # The cycle's listings are suspect, or a volume is still
                    # attached to this instance: evidence of a bad answer,
                    # not of deletion. Freeze the count.
                    continue
                job.missing_polls += 1
                changed = True
                if job.missing_polls >= 2:
                    job.state = JobState.REMOVED
                    job.finished_at = time.time()
                    job.message = (f"{INSTANCE_GONE} (deleted in the "
                                   "console?); booking closed")
                    log.warning(fields(event="instance-gone", job=job.job_id,
                                        instance=job.instance.instance_id))
                    self.notify_later(job, f"**removed** - {job.message}",
                                      "removed")
                continue
            if job.missing_polls:
                job.missing_polls = 0
                changed = True
            if (fresh.status, fresh.ip) != (job.instance.status,
                                                  job.instance.ip):
                job.instance.status = fresh.status
                job.instance.ip = fresh.ip
                changed = True
        return changed

    # --- socket -----------------------------------------------------------
    def serve(self) -> int:
        path = self.config.socket_path
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path):
            os.unlink(path)
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(path)
        # 0666: any lab user may connect. Authorisation is the peercred uid,
        # never the mode.
        os.chmod(path, 0o666)
        listener.listen(16)
        log.info(fields(event="started", socket=path,
                         poll_interval=self.config.poll_interval))

        poller = threading.Thread(target=self.poll_forever, name="poll", daemon=True)
        poller.start()

        # 0.5s so a SIGTERM is noticed promptly. Each connection is handled on
        # its own thread, so one slow client cannot hold up the next.
        listener.settimeout(0.5)
        try:
            while not self._stop.is_set():
                try:
                    conn, _ = listener.accept()
                except TimeoutError:
                    continue
                except OSError as exc:
                    if self._stop.is_set():
                        break
                    log.error(fields(event="accept-failed", error=exc))
                    continue
                threading.Thread(target=self._serve_one, args=(conn,),
                                 daemon=True).start()
        finally:
            listener.close()
            try:
                os.unlink(path)
            except OSError:
                pass
        return 0

    def _serve_one(self, conn: socket.socket) -> None:
        with conn:
            self._exchange(conn)

    def _exchange(self, conn: socket.socket) -> None:
        conn.settimeout(10)
        try:
            pid, uid, gid = _UCRED.unpack(
                conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, _UCRED.size))
            chunks = []
            size = 0
            while not (chunks and chunks[-1].endswith(b"\n")):
                chunk = conn.recv(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > MAX_REQUEST_BYTES:
                    raise ValueError("request too large")
                chunks.append(chunk)
            request = json.loads(b"".join(chunks).decode())
            if not isinstance(request, dict):
                raise ValueError("request must be a JSON object")
            response = self.api.handle(uid, request)
        except Exception as exc:
            response = {"ok": False, "error": str(exc)}
        try:
            conn.sendall(json.dumps(response).encode() + b"\n")
        except OSError:
            pass

    def request_stop(self, *_args) -> None:
        self._stop.set()

    # --- the account table ------------------------------------------------
    def first_users(self) -> None:
        """The table to start with: the directory's answer or, until there is
        one, what users_file holds, which the role renders without an account
        on a directory site. The next poll asks again."""
        self.follow_directory()
        with self.lock:
            if not self.users_answered:
                self.take_users(load_users(self.config.users_file))
            log.info(fields(event="users-loaded", count=len(USERS),
                             source=(f"sssd:{self.config.users_group}"
                                     if self.users_answered
                                     else self.config.users_file)))
            if not self.users_answered and on_directory(self.config):
                log.warning(fields(
                    event="users-unanswered", group=self.config.users_group,
                    note="starting without the group; check that sssd is "
                         "answering and that the group exists"))

    def reload_users(self, *_args) -> None:
        """SIGHUP: re-read the account table in place. A deploy that only
        refreshes it (an onboard/offboard) reloads instead of restarting, so a
        booking mid-preparation is not stranded."""
        if on_directory(self.config):
            self.follow_directory(wait=0)
            return
        try:
            self.take_users(load_users(self.config.users_file))
        except Exception as exc:
            log.error(fields(event="users-reload-failed", error=exc))

    def follow_directory(self, wait: float = DIRECTORY_WAIT) -> None:
        """On a directory site, read the group again; elsewhere nothing.

        In a thread of its own, one at a time, and the caller waits at most
        `wait` seconds for it: a directory that is slow or silent delays a push
        by that much and the poll not at all. They go on with the table in
        place, and the reading lands when it ends."""
        if not on_directory(self.config):
            return
        with self.lock:
            if self._reading is None or not self._reading.is_alive():
                self._reading = threading.Thread(target=self._read_directory,
                                                 name="users", daemon=True)
                self._reading.start()
            reading = self._reading
        reading.join(wait)

    def _read_directory(self) -> None:
        try:
            members = sssd_members(self.config.users_group)
            # Who must go goes first, whatever becomes of the lookups after it:
            # they can take long, or fail.
            self._keep_users(members)
            attrs = {name: sssd_attrs(name) for name in sorted(members)}
            enabled = {n: a for n, a in attrs.items() if not disabled(a)}
            self._keep_users(enabled)
            fresh = sssd_records(enabled, self.config.users_uid_floor, USERS)
        except Exception as exc:
            log.error(fields(event="users-unanswered", kept=len(USERS),
                              group=self.config.users_group, error=exc))
            return
        self.take_users(fresh, answered=True)

    def _keep_users(self, names) -> None:
        self.take_users({n: r for n, r in USERS.copy().items() if n in names},
                        self.users_answered)

    def take_users(self, fresh: dict, answered: bool = False) -> None:
        """Put this table in place. Never cleared on the way: a reader must not
        meet a table that is empty for a moment."""
        with self.lock:
            gone = USERS.keys() - fresh.keys()
            new = fresh.keys() - USERS.keys()
            changed = fresh != USERS
            USERS.update(fresh)
            for name in gone:
                del USERS[name]
            self.users_answered = answered
            if self.notifier is not None:
                self.notifier.email_map = {
                    **{u: r.email for u, r in USERS.items() if r.email},
                    **self.config.zulip_email_map}
        if changed:
            log.info(fields(event="users-reloaded", count=len(fresh),
                             new=",".join(sorted(new)), gone=",".join(sorted(gone))))


def main() -> int:
    setup_logging()
    config = load_config()
    if config.force_ipv4:
        vc.force_ipv4()
    log.info(fields(event="starting", version=__version__, api=config.api_base,
                     force_ipv4=config.force_ipv4,
                     connect_timeout=config.connect_timeout,
                     read_timeout=config.read_timeout))
    client_id, client_secret = read_credentials(
        config.credentials_file, "VERDA_CLIENT_ID", "VERDA_CLIENT_SECRET")
    client = vc.Client(client_id, client_secret, config.api_base,
                       config.connect_timeout, config.read_timeout)
    notifier = None
    if config.zulip_rc:
        bot_email, bot_key, site = read_zuliprc(config.zulip_rc)
        notifier = ZulipNotifier(site, bot_email, bot_key,
                                 config.zulip_mode,
                                 config.zulip_channel_template,
                                 config.zulip_email_templates,
                                 timeouts=(config.connect_timeout,
                                           config.read_timeout))
    service = BookingService(config, client, notifier)
    service.first_users()
    if notifier is not None and config.zulip_commands:
        threading.Thread(target=ZulipBot(service, notifier).run_forever,
                         name="zulip-bot", daemon=True).start()
    signal.signal(signal.SIGTERM, service.request_stop)
    signal.signal(signal.SIGINT, service.request_stop)
    signal.signal(signal.SIGHUP, service.reload_users)
    return service.serve()


if __name__ == "__main__":
    raise SystemExit(main())
