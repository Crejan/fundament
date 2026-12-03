"""Every request the socket and the chat frontend can make.

One method per `op`, dispatched by name, each returning the dict that goes back
over the wire. This is the service's whole outside surface: authorisation is
the uid the caller was identified as, and nothing here trusts anything else the
request says about who is asking.

Split out of service.py because it is the half that answers questions, as
opposed to the half that runs the booking loop. It holds the service to reach
what they share.
"""

from __future__ import annotations

import logging
import threading
import time

from pydantic import ValidationError

from . import client as vc
from . import storageops
from .accounts import username_for
from .bot import quickstart as bot_quickstart
from .errors import NotReady, RequestError
from .logfmt import fields
from .model import (
    FORCED_NOTIFY_STATES,
    OWNER_RE,
    SELECTABLE_NOTIFY_STATES,
    Job,
    JobState,
    MountIntent,
    NotifyPrefs,
)
from .naming import dns_label, login_line, parse_description
from .request import check_job_name, load_request, parse_duration
from .resolve import resolve
from .shell import NODE_RUNNER, installer
from .store import save_prefs
from .wire import HardwareRow, VerdaVolume

log = logging.getLogger("fundament-booking")

# `off` everywhere a knob can be turned off, so one word does it for all of
# them rather than a different sentinel per setting.
OFF = ("off", "no", "none", "0")


def _minutes(text: str, what: str) -> int:
    """`60m`, `24h`, `2d` -> minutes; `off` -> 0."""
    if text.strip().lower() in OFF:
        return 0
    seconds = parse_duration(text.strip())
    if seconds < 60:
        raise RequestError(f"--{what} must be at least 1m, or `off`")
    return seconds // 60


def _percent(text: str) -> int:
    if text.strip().lower() in OFF:
        return 0
    try:
        value = int(text.strip().rstrip("%"))
    except ValueError as exc:
        raise RequestError("--expiry-warn takes a percentage (e.g. 80) "
                           "or `off`") from exc
    if not 1 <= value <= 99:
        raise RequestError("--expiry-warn is a percentage between 1 and 99, "
                           "or `off`")
    return value


def _first_error(exc: ValidationError) -> str:
    """Pydantic's own sentence, without the model/loc frame around it - this
    reaches a user in a terminal or a chat message."""
    for error in exc.errors():
        return str(error.get("msg", "")).removeprefix("Value error, ")
    return str(exc)


class Api:
    def __init__(self, svc) -> None:
        self.svc = svc
        self.storage = storageops.StorageOps(svc)
        # op name -> the bound method that answers it, across both halves.
        # Built once here rather than looked up per request, so a duplicate op
        # is a startup failure instead of whichever half `dir()` happened to
        # reach first.
        self._ops: dict = {}
        for holder in (self, self.storage):
            for name in dir(holder):
                if not name.startswith("op_"):
                    continue
                if name[3:] in self._ops:
                    raise RuntimeError(f"two handlers answer {name[3:]!r}")
                self._ops[name[3:]] = getattr(holder, name)
        # Bookings with an `update` in flight, so a second one
        # cannot start while the first is still pushing.
        self._updating: set[str] = set()

    # The exception to handlers-touch-no-network: storage creation answers with
    # the new volume's id, so it makes its one bounded API call synchronously.
    # It holds the lock only for validation, so a stuck poll still cannot make
    # any OTHER command hang, and every call carries the installed timeouts.
    UNLOCKED_OPS = ("vol_create", "vol_rm", "vol_mv", "vol_cp",
                    "share_create", "share_rm", "share_mv", "share_cp",
                    "notify_test", "zulip_setup")

    def handle(self, uid: int, request: dict) -> dict:
        """Answer one request. Holds the lock and touches no network - except
        the ops above - so it always returns promptly however the poll is doing."""
        op = request.get("op")
        handler = self._ops.get(op) if isinstance(op, str) else None
        if handler is None:
            return {"ok": False, "error": f"unknown operation {op!r}"}
        # Warm the uid->name cache OUTSIDE the lock: the lookup goes to SSSD.
        username_for(uid)
        try:
            if op in self.UNLOCKED_OPS:
                return {"ok": True, **handler(uid, request)}
            with self.svc.lock:
                return {"ok": True, **handler(uid, request)}
        except NotReady as exc:
            return {"ok": False, "error": str(exc)}
        except (RequestError, vc.VerdaError) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            log.error(fields(event="handler-error", op=op, uid=uid, error=exc))
            return {"ok": False, "error": f"internal error: {exc}"}

    def op_put(self, uid: int, request: dict) -> dict:
        self.svc.require_cache()
        owner = username_for(uid)
        if not OWNER_RE.match(owner):
            raise RequestError(
                f"uid {uid} resolves to {owner!r}, which is not a bookable "
                "lab account name (lowercase letters only; the instance name "
                "leads with it). If the account looks right, check that the "
                "booking service can reach SSSD."
            )
        req = load_request(str(request.get("toml", "")))
        # The image override clones an arbitrary volume, bypassing the hardware
        # map - operator-only (root uid). A normal caller who set it is refused.
        if req.image and uid != 0:
            raise RequestError(
                "the `image` override is operator-only; drop it to book from the "
                "standard image for your hardware")
        # The CLI resolves --name over the file's `name` and sends the winner;
        # it is written back so the stored request carries the one final name.
        req.name = check_job_name(str(request.get("name", "")) or req.name)
        # Clash on the DNS LABEL, not the raw name: `my_job` and `my-job` both
        # fold to `<owner>-my-job` in the zone the login line resolves, so two
        # such open bookings would give one instance a name that never
        # resolves. Same owner (their instances share the label prefix).
        want_label = dns_label(f"{owner}-{req.name}")
        clash = [j for j in self.svc.state.jobs
                 if j.is_open and j.owner_uid == uid
                 and dns_label(f"{owner}-{j.request.name}") == want_label]
        if clash:
            raise RequestError(f"you already have an open booking whose name "
                               f"resolves the same as {req.name!r} "
                               f"({clash[0].request.name!r}, {clash[0].job_id}); "
                               "pick a name that differs by more than case or "
                               "_ vs -")
        for entry in req.volumes:
            if (entry.mount_point.startswith("/home/")
                    and entry.mount_point != f"/home/{owner}"):
                raise RequestError(
                    f"volume mount_point {entry.mount_point!r} is somebody "
                    f"else's home; yours is /home/{owner}")
        # The mount plan first: an attached volume can only live in the
        # instance's own region, so what a request attaches decides where it can
        # run. Verda answers a mismatch with "All existing volumes must be in
        # the same location as the instance", after the create.
        mount_plan, pinned = self._mount_plan(req, username_for(uid))
        if pinned and req.regions and pinned[0] not in req.regions:
            raise RequestError(
                f"{pinned[1]} is in {pinned[0]}, so only {pinned[0]} can serve "
                f"this request, but `regions` asks for {', '.join(req.regions)}. "
                f"Either drop that object or ask for {pinned[0]}."
            )
        candidates = resolve(req, self.svc.catalog, self.svc.config, self.svc.templates,
                             pinned[0] if pinned else "")
        if request.get("dry_run"):
            # The whole validation ran; nothing is queued and nothing saved.
            return {
                "job_id": "",
                "candidates": [f"{c.instance_type} in {c.location_code}"
                               for c in candidates],
                "deadline": None,
            }
        now = time.time()
        job = Job(
            job_id=f"{self.svc.state.next_seq:05d}",
            owner_uid=uid,
            owner_name=owner,
            submitted_at=now,
            deadline=now + req.max_wait_seconds,
            request=req,
            candidates=[c.__dict__ for c in candidates],
            mount_plan=mount_plan,
        )
        self.svc.state.next_seq += 1
        self.svc.state.jobs.append(job)
        self.svc.save()
        log.info(fields(event="queued", job=job.job_id, user=job.owner_name,
                         candidates=len(candidates)))
        return {
            "job_id": job.job_id,
            "candidates": [f"{c.instance_type} in {c.location_code}"
                           for c in candidates],
            "deadline": job.deadline,
        }

    def _mount_plan(self, req, owner: str = "") -> tuple[list[MountIntent], tuple[str, str] | None]:
        """The plan, and the region it pins the request to (with the object that
        did the pinning, for the message). Two objects in different regions make
        a request nobody can serve, so it is refused here. A bare name also
        matches the owner's `<owner>-` storage."""
        plan = []
        where: dict[str, str] = {}
        for entry in req.volumes:
            volume = vc.resolve_named(self.svc.volumes, entry.volume_id,
                                      entry.name, owner=owner, fallback=True)
            if volume.is_share:
                raise RequestError(
                    f"volume {entry.reference} is an NFS share; list it under "
                    "[[shares]] instead"
                )
            where.setdefault(volume.region,
                             f"volume {volume.name or volume.id}")
            plan.append(MountIntent(kind="volume", target_id=volume.id,
                                    mount_point=entry.mount_point,
                                    region=volume.region))
        for entry in req.shares:
            volume = vc.resolve_named(self.svc.volumes, entry.share_id,
                                      entry.name, owner=owner, fallback=True)
            if not volume.is_share:
                raise RequestError(
                    f"volume {entry.reference} is type {volume.type}, not "
                    f"{vc.SHARE_VOLUME_TYPE}; attach it under [[volumes]] instead"
                )
            where.setdefault(volume.region,
                             f"share {volume.name or volume.id}")
            # A share's export exists only once it is attached to an instance,
            # so the details here may be empty; booker.refresh_share_exports
            # fills them once the machine runs, before anything is pushed.
            plan.append(MountIntent(
                kind="share", target_id=volume.id,
                mount_point=entry.mount_point, region=volume.region,
                export_path=volume.pseudo_path,
                mount_command=volume.mount_command,
            ))
        if len(where) > 1:
            listing = ", ".join(f"{what} is in {region}"
                                for region, what in sorted(where.items()))
            raise RequestError(
                f"the request attaches objects in more than one region ({listing}). "
                "An instance can only reach objects in its own region, so no "
                "region can serve this request."
            )
        for region, what in where.items():
            return plan, (region, what)
        return plan, None

    def op_jobs(self, uid: int, request: dict) -> dict:
        show_all = bool(request.get("all"))
        finished = bool(request.get("finished"))
        jobs = []
        for job in self.svc.state.jobs:
            if not show_all and job.owner_uid != uid:
                continue
            if job.is_open == finished:
                continue
            view = job.view()
            if job.state == JobState.READY and job.instance:
                view.login = login_line(job, self.svc.config.dns_zone,
                                        self.svc.config.login_ssh_tag)
            if job.owner_uid != uid:
                view = view.stripped()
            jobs.append(view.model_dump(mode="json"))
        return {"jobs": jobs}

    def _own_open(self, uid: int, request: dict) -> Job:
        ref = str(request.get("job_id", ""))
        job = self.svc.job(ref)
        if job is None:
            # A name resolves among the caller's own open bookings, where
            # op_put keeps it unique. Foreign jobs stay id-only.
            named = [j for j in self.svc.state.jobs
                     if j.is_open and j.owner_uid == uid and j.request.name == ref]
            if len(named) == 1:
                job = named[0]
        if job is None or (job.owner_uid != uid and uid != 0):
            raise RequestError(f"no booking of yours has id or name {ref!r}")
        if not job.is_open:
            raise RequestError(f"booking {job.job_id} is already {job.state}")
        if job.pending_action:
            raise RequestError(f"booking {job.job_id} already has a "
                               f"{job.pending_action} in flight")
        return job

    def _ask(self, job: Job, action: str, note: str) -> dict:
        """Record the intent; the poll executes it, because a handler holds the
        lock and must not touch the network."""
        job.pending_action = action
        self.svc.save()
        log.info(fields(event=f"{action}-requested", job=job.job_id))
        return {"job_id": job.job_id, "note": note}

    def op_pause(self, uid: int, request: dict) -> dict:
        job = self._own_open(uid, request)
        if job.state != JobState.READY:
            raise RequestError(f"booking {job.job_id} is {job.state}; only a "
                               "ready booking can be paused")
        return self._ask(job, "pause",
                         "stopping; the reservation and its "
                         "billing continue, so a resume is guaranteed")

    def op_resume(self, uid: int, request: dict) -> dict:
        job = self._own_open(uid, request)
        if job.state != JobState.PAUSED:
            raise RequestError(f"booking {job.job_id} is {job.state}, not paused")
        return self._ask(job, "resume", "starting")

    def op_rm(self, uid: int, request: dict) -> dict:
        job = self._own_open(uid, request)
        who = username_for(uid)
        if job.state == JobState.QUEUED:
            job.state = JobState.CANCELLED
            job.finished_at = time.time()
            job.message = f"cancelled by {who}"
            self.svc.save()
            log.info(fields(event="cancelled", job=job.job_id, user=who))
            return {"job_id": job.job_id, "note": f"cancelled {job.job_id}"}
        if job.state == JobState.PREPARING:
            raise RequestError(f"booking {job.job_id} is still preparing; try "
                               "again once it is ready or stranded")
        iid = job.instance.instance_id if job.instance else ""
        job.state = JobState.REMOVED
        job.finished_at = time.time()
        job.message = (f"removed by {who}; instance {iid} and its OS volume "
                       "are queued for deletion" if iid
                       else f"removed by {who}")
        self.svc.save()
        log.info(fields(event="removed", job=job.job_id, user=who,
                         instance=iid))
        if iid:
            self.svc.notify_later(job, (
                f"**removed** - the booking is closed; instance {iid} "
                f"({job.instance.ip or 'no ip'}) is still running and will "
                "be deleted with its OS volume. Volumes from the request "
                "are kept."), "removed")
        return {"job_id": job.job_id,
                "note": (f"removed {job.job_id}; instance {iid} and its OS "
                         "volume will be deleted, volumes from the request "
                         "are kept" if iid else f"removed {job.job_id}")}

    def op_update(self, uid: int, request: dict) -> dict:
        """Re-push this booking's own data to its running node.

        What a deploy refreshes on the service - above all the account table, so
        a pubkey rotated in the directory reaches a node that is already running - reaches
        the node only at prepare, and a running booking would otherwise have to
        be recreated for it. This pushes the same per-booking data again: the
        login database, and the volume plan plus the startup script.

        NOT the substrate: that is baked into the image and a running node is
        never converged. NOT WireGuard either -
        re-running the enrollment would restart wg-quick and drop a working
        licensing tunnel for a data refresh. The startup script is only re-RUN on
        request; it may be long or not repeatable, so rewriting it is the default
        and running it is opt-in.
        """
        job = self._own_open(uid, request)
        if job.state != JobState.READY:
            raise RequestError(
                f"booking {job.job_id} is {job.state}; only a ready booking has "
                "a node to update")
        if not job.instance or not job.instance.ip:
            raise RequestError(f"booking {job.job_id} has no instance address")
        if job.job_id in self._updating:
            raise RequestError(f"booking {job.job_id} is already being updated")
        run_startup = bool(request.get("startup"))
        self._updating.add(job.job_id)
        threading.Thread(target=self._update_node, args=(job, run_startup),
                         name=f"update-{job.job_id}", daemon=True).start()
        log.info(fields(event="update-started", job=job.job_id,
                         user=username_for(uid), startup="yes" if run_startup
                         else "no"))
        return {"job_id": job.job_id,
                "note": (f"updating {job.job_id}: pushing the login database, "
                         "the node runtime and the mount/startup plan"
                         + (" and re-running the startup script" if run_startup
                            else "") + "; `fundament-booking job ls` shows the result")}

    def _update_node(self, job: Job, run_startup: bool) -> None:
        """The re-push, off the request path. A failure here does NOT strand the
        booking: the node is running and serving, only the refresh did not land,
        so it is reported and the job stays ready."""
        ip = job.instance.ip if job.instance else ""
        try:
            # The plan is rebuilt from the request, not replayed: a share
            # that had no export at booking time has one now, or says so.
            plan, _ = self._mount_plan(job.request, job.owner_name)
            with self.svc.lock:
                job.mount_plan = plan
                self.svc.save()
            self.svc.booker.refresh_share_exports(job)
            plan = job.mount_plan
            self.svc.booker.push_identity(job, ip)
            self.svc.ssh_or_strand(
                job, ip, ["sudo", "bash", "-s"], self.svc.config.install_timeout,
                "the node runtime and the mount plan could not be reinstalled",
                stdin=installer(job.owner_name, job.job_id,
                                job.request.startup.script, plan))
            # --now mounts too; without a script re-run, mount what the new
            # plan says instead of waiting for the next boot.
            self.svc.ssh_or_strand(
                job, ip, ["sudo", NODE_RUNNER, "--now" if run_startup else "--mounts"],
                self.svc.config.startup_timeout if run_startup
                else self.svc.config.install_timeout,
                "the startup script failed on re-run" if run_startup
                else "the mounts could not be applied")
        except Exception as exc:
            note = f"update failed: {exc}"
            with self.svc.lock:
                job.message = note
                self.svc.save()
            log.error(fields(event="update-failed", job=job.job_id, ip=ip,
                              error=exc))
            self.svc.notify(job, f"**update failed** - {note} The booking is "
                             "unchanged and the node is still running.")
            return
        finally:
            with self.svc.lock:
                self._updating.discard(job.job_id)
        with self.svc.lock:
            job.message = ""
            self.svc.save()
        log.info(fields(event="updated", job=job.job_id, ip=ip,
                         startup="rerun" if run_startup else "written"))
        self.svc.notify(job, "**updated** - the login database and the "
                         "volume/startup plan were pushed again.")

    def op_zulip_setup(self, uid: int, request: dict) -> dict:
        """`fundament-booking zulip`: create the caller's channel and greet them in
        its command topic - the explicit, per-user opt-in to the chat
        interface."""
        if self.svc.notifier is None:
            raise RequestError("Zulip notifications are not configured "
                               "(zulip_rc is empty in the service config)")
        user = str(request.get("user") or "") or username_for(uid)
        if uid != 0 and user != username_for(uid):
            raise RequestError("only root may set up another user's channel")
        cfg = self.svc.config
        try:
            channel = self.svc.notifier.setup_user(user)
            self.svc.notifier.send_or_raise(
                user, cfg.zulip_command_topic,
                "this topic speaks the CLI's grammar.\n" + bot_quickstart())
        except Exception as exc:
            raise RequestError(f"Zulip setup failed: {exc}") from exc
        return {"note": (
            f"ready: {channel} carries everything - the `{cfg.zulip_command_topic}` topic "
            f"takes commands (say `help` there), `{cfg.zulip_general_topic}` carries "
            "notices that belong to no booking, and each booking gets a topic "
            f"of its own. If a `{channel}{cfg.zulip_legacy_command_suffix}` channel "
            "exists from before, nothing reads or writes it any more - ask an "
            "admin to archive it.")}

    def op_notify_prefs(self, uid: int, request: dict) -> dict:
        """What this user's notifications are set to, and what they may be."""
        user = self._prefs_user(uid, request)
        return {"user": user,
                "prefs": self.svc.prefs_for(user).model_dump(mode="json"),
                "selectable": list(SELECTABLE_NOTIFY_STATES),
                "forced": sorted(FORCED_NOTIFY_STATES)}

    def op_notify_set(self, uid: int, request: dict) -> dict:
        """Change them. An omitted field is left alone; `reset` drops the whole
        record so the config's defaults apply again."""
        user = self._prefs_user(uid, request)
        if request.get("reset"):
            # Dropped, not overwritten with today's defaults: a later change to
            # the role config must then reach this user like anybody else.
            self.svc.prefs.pop(user, None)
            save_prefs(self.svc.config.state_file, self.svc.prefs)
            log.info(fields(event="notify-prefs-reset", user=user))
            return {"user": user, "note": f"{user}: back to the defaults",
                    **self.op_notify_prefs(uid, request)}
        current = self.svc.prefs_for(user)
        fields_in = {}
        states = str(request.get("states") or "")
        if states:
            fields_in["states"] = [s.strip().lower()
                                   for s in states.replace(",", " ").split()]
        for key, field in (("heartbeat", "heartbeat_minutes"),
                           ("digest", "digest_minutes"),
                           ("stall", "stall_minutes")):
            text = str(request.get(key) or "")
            if text:
                fields_in[field] = _minutes(text, key)
        percent = str(request.get("expiry") or "")
        if percent:
            fields_in["expiry_percent"] = _percent(percent)
        if not fields_in:
            raise RequestError(
                "nothing to change; give at least one of --states, --heartbeat, "
                "--digest, --expiry-warn, --stall, or --reset")
        try:
            updated = current.model_copy(update=fields_in)
            updated = NotifyPrefs.model_validate(updated.model_dump())
        except ValidationError as exc:
            raise RequestError(_first_error(exc)) from exc
        self.svc.save_prefs_for(user, updated)
        log.info(fields(event="notify-prefs-set", user=user,
                         changed=",".join(sorted(fields_in))))
        return {"user": user, "note": f"{user}: saved",
                "prefs": updated.model_dump(mode="json"),
                "selectable": list(SELECTABLE_NOTIFY_STATES),
                "forced": sorted(FORCED_NOTIFY_STATES)}

    def _prefs_user(self, uid: int, request: dict) -> str:
        user = str(request.get("user") or "") or username_for(uid)
        if uid != 0 and user != username_for(uid):
            raise RequestError("only root may read or change another user's "
                               "notification settings")
        return user

    def op_notify_test(self, uid: int, request: dict) -> dict:
        """Debug: one synchronous test message to the caller, with the real
        failure in the answer instead of a journal warning."""
        if self.svc.notifier is None:
            raise RequestError("Zulip notifications are not configured "
                               "(zulip_rc is empty in the service config)")
        user = str(request.get("user") or "") or username_for(uid)
        if uid != 0 and user != username_for(uid):
            raise RequestError("only root may test another user's channel")
        try:
            self.svc.notifier.send_or_raise(
                user, "test", f"test message for {user}, requested via "
                              f"`fundament-booking notify-test` by {username_for(uid)}")
        except Exception as exc:
            raise RequestError(f"Zulip send failed: {exc}") from exc
        return {"note": f"sent ({self.svc.notifier.mode}) - look at Zulip"}

    def op_hardware(self, uid: int, request: dict) -> dict:
        self.svc.require_cache()
        free = bool(request.get("free"))
        rows = []
        for instance_type in self.svc.catalog.instance_types:
            regions = sorted(r for (t, r) in self.svc.catalog.available
                             if t == instance_type)
            if free and not regions:
                continue
            fact = self.svc.type_facts.get(instance_type)
            gpus = fact.gpus if fact else 0
            rows.append(HardwareRow(
                instance_type=instance_type,
                count=gpus or (fact.cpu_cores if fact else 0),
                processor=(fact.gpu_model if gpus else "CPU") if fact else "CPU",
                free_in=regions,
            ).model_dump(mode="json"))
        return {"hardware": rows, "locations": list(self.svc.catalog.locations),
                **self._age()}

    def _annotate_moves(self, volumes: list[VerdaVolume]) -> list[dict]:
        """JSON rows of the volumes, with `moving_to` set on a move's source."""
        targets = {m.source_id: m.region for m in self.svc.state.moves}
        return [v.model_copy(update={"moving_to": targets.get(v.id, "")})
                .model_dump(mode="json") for v in volumes]

    def _owner_of_instance(self) -> dict[str, str]:
        """instance id -> owner, from the description marker. The hostname is
        never consulted: it is a label anyone can pick."""
        owners = {}
        for inst in self.svc.instances:
            parsed = parse_description(inst.description)
            if parsed:
                owners[inst.id] = parsed[2]
        return owners

    def _mine(self, volumes: list, uid: int) -> list:
        """The caller's own storage.

        Verda volumes carry no owner field, so ownership is read from the two
        places that do state it: the `<owner>-<name>` naming this service uses
        throughout (an instance's hostname, `<you>-home`), and the description
        of the instance a volume is attached to. Anything else is nobody's as
        far as this service can tell - operator-made volumes above all - and
        `-a` is how you see it. The count of what was left out rides in the
        reply, so storage never just disappears from a listing.
        """
        me = username_for(uid)
        owners = self._owner_of_instance()
        return [v for v in volumes
                if v.name.startswith(f"{me}-")
                or owners.get(v.attached_to) == me]

    def op_volumes(self, uid: int, request: dict) -> dict:
        self.svc.require_cache()
        show_all = bool(request.get("all"))
        volumes = [v for v in vc.visible(self.svc.volumes, show_all)
                   if not v.is_share]
        shown = volumes if show_all else self._mine(volumes, uid)
        return {"volumes": self._annotate_moves(shown),
                "hidden": len(volumes) - len(shown),
                "instances": [i.model_dump(mode="json") for i in self.svc.instances],
                **self._age()}

    def op_shares(self, uid: int, request: dict) -> dict:
        self.svc.require_cache()
        show_all = bool(request.get("all"))
        shares = [v for v in vc.visible(self.svc.volumes, show_all) if v.is_share]
        shown = shares if show_all else self._mine(shares, uid)
        return {"shares": self._annotate_moves(shown),
                "hidden": len(shares) - len(shown), **self._age()}

    def op_instances(self, uid: int, request: dict) -> dict:
        self.svc.require_cache()
        show_all = bool(request.get("all"))
        me = username_for(uid)
        owners = self._owner_of_instance()
        shown = [i for i in self.svc.instances
                 if show_all or owners.get(i.id) == me]
        return {"instances": [i.model_dump(mode="json") for i in shown],
                "hidden": len(self.svc.instances) - len(shown), **self._age()}

    def _age(self) -> dict:
        """How old the cache is. A stale cache is reported, never refreshed here:
        a read must not go to the network."""
        age = time.monotonic() - self.svc.poll_at
        return {"age": age, "stale": age > 3 * self.svc.config.poll_interval}
