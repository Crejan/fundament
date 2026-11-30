"""Pydantic models: the request TOML, the service config, and the job state.

Validation messages here are read by a user in a terminal, which is why the
request half is Pydantic and not a hand-rolled dict check.

Models only - nothing here opens a file, runs a command or talks to a socket.
Where the data comes from is store.py (the state on disk), accounts.py (who
the lab's users are) and settings.py (config and credentials).
"""

from __future__ import annotations

import enum
import logging
import re
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PrivateAttr,
    field_validator,
    model_validator,
)

from .request import BookingRequest
from .wire import _Wire

log = logging.getLogger("fundament-booking")


class JobState(enum.StrEnum):
    """A booking's lifecycle. StrEnum on purpose: members ARE their value, so
    the YAML state file, the socket JSON and every journal line and message
    carry the bare string, and the CLI never sees the enum."""

    QUEUED = "queued"
    PREPARING = "preparing"
    READY = "ready"
    PAUSED = "paused"
    STRANDED = "stranded"
    EXPIRED = "expired"
    FAILED = "failed"
    CANCELLED = "cancelled"
    REMOVED = "removed"  # closed by rm; the reaper deletes instance + OS volume


# A stranded job stays open on purpose: its instance exists and bills, so it must
# keep showing in `fundament-booking job ls` and must never be pruned away.
OPEN_STATES = frozenset({JobState.QUEUED, JobState.PREPARING, JobState.READY,
                         JobState.PAUSED, JobState.STRANDED})
# States in which an instance exists, whatever its startup script did. paused
# holds a slot too: the instance stays reserved and bills like a running one.
HOLDING_STATES = frozenset({JobState.PREPARING, JobState.READY,
                            JobState.PAUSED, JobState.STRANDED})

# The prefix marks a closure that rested on the instance listing alone; the
# reaper reopens such a booking if the instance reappears.
INSTANCE_GONE = "the instance disappeared from the account"

OWNER_RE = re.compile(r"^[a-z]{1,32}$")

# What a user may put on their notification allowlist.
SELECTABLE_NOTIFY_STATES = ("ready", "failed", "expired", "removed",
                            "reopened", "paused", "resumed")
# Sent whatever the allowlist says. A silenced strand is an instance that
# bills while its owner believes the booking is fine; every other error is
# forced the same way, by carrying no state key at all.
FORCED_NOTIFY_STATES = frozenset({"stranded"})
DEFAULT_NOTIFY_STATES = ("ready", "failed", "stranded", "expired", "removed")


class NotifyPrefs(BaseModel):
    """One user's notification settings, as persisted.

    Every field has the shipped default here as well, so a record written by
    an older build still validates into a complete set."""

    model_config = ConfigDict(extra="ignore")

    states: list[str] = Field(default_factory=lambda: list(DEFAULT_NOTIFY_STATES))
    heartbeat_minutes: int = Field(default=0, ge=0, le=10080)
    digest_minutes: int = Field(default=1440, ge=0, le=10080)
    expiry_percent: int = Field(default=80, ge=0, le=99)
    stall_minutes: int = Field(default=20, ge=0, le=1440)

    @field_validator("states")
    @classmethod
    def _known_states(cls, value: list[str]) -> list[str]:
        known = set(SELECTABLE_NOTIFY_STATES) | FORCED_NOTIFY_STATES
        unknown = sorted(set(value) - known)
        if unknown:
            raise ValueError(
                f"unknown notification state(s) {', '.join(unknown)}; pick from "
                f"{', '.join(SELECTABLE_NOTIFY_STATES)}")
        # The forced ones are listed rather than hidden: what the user reads
        # back has to be the whole truth about what will reach them.
        merged = list(dict.fromkeys([*value, *sorted(FORCED_NOTIFY_STATES)]))
        return [s for s in [*SELECTABLE_NOTIFY_STATES,
                            *sorted(FORCED_NOTIFY_STATES)] if s in merged]

    def wants(self, kind: str) -> bool:
        """Whether a state change of this kind reaches the user. An untagged
        notification (kind "") is an error or an action result and is never
        gated."""
        return (not kind) or kind in FORCED_NOTIFY_STATES or kind in self.states


class TemplateEntry(BaseModel):
    """One (instance-type prefix, region) -> template mapping. Empty region means
    region-agnostic; `name` is a golden-template volume NAME (the identity a
    booking clones), not a volume id."""

    model_config = ConfigDict(extra="forbid")

    prefix: str = ""
    region: str = ""
    name: str


class BookingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    poll_interval: int = Field(default=60, ge=5, le=3600)
    max_concurrent_instances: int = Field(default=2, ge=0, le=64)
    job_retention_days: int = Field(default=30, ge=1, le=365)
    api_base: str = "https://api.verda.com/v1"
    force_ipv4: bool = True
    # requests has no default timeout, so without these a poll can block forever.
    connect_timeout: float = Field(default=10.0, gt=0, le=120)
    read_timeout: float = Field(default=30.0, gt=0, le=300)
    credentials_file: str = "/etc/fundament-booking/credentials"
    state_file: str = "/var/lib/fundament-booking/state.yaml"
    socket_path: str = "/run/fundament-booking/booking.sock"
    template: list[TemplateEntry] = Field(default_factory=list)
    # true: keep warm copies of each template ready (instant bookings, idle
    # storage cost). false: clone the template on demand per booking (no idle
    # storage, each booking waits out the clone).
    warm_cache: bool = True

    # How the service logs into a booked instance. root, via a key baked into
    # the image (/etc/ssh/cloud-admin-keys/root) - so login never depends on
    # the very identity projection the service is there to push.
    node_user: str = "root"
    node_key: str = "/etc/fundament-booking/node.key"
    # The node's login database, built and pushed by the service from its own
    # user table (there is one user database, not two). The group is the
    # cloud users' shared primary group; it must match the node's sudoers.
    node_group: str
    node_group_gid: int = Field(ge=1)
    ssh_connect_timeout: int = Field(default=15, ge=5, le=120)
    # A fresh instance legitimately refuses SSH while it enrolls. Past this the
    # job is stranded rather than waited on forever.
    ssh_wait_seconds: int = Field(default=600, ge=60, le=3600)
    install_timeout: int = Field(default=120, ge=30, le=900)
    startup_timeout: int = Field(default=1800, ge=60, le=21600)

    # Warm template clones. A booking boots a clone of a template volume, so one
    # has to be ready before a job can be served; both bounds are money.
    warm_clones_per_pair: int = Field(default=1, ge=1, le=8)
    max_warm_clones: int = Field(default=4, ge=0, le=32)

    # Zulip notifications; off until zulip_rc is set. It points at the bot's
    # zuliprc, which carries email, key and site together in its own 0600 file.
    zulip_rc: str = ""
    zulip_mode: str = "channel"  # or "dm"
    zulip_channel_template: str = "bookings/{user}"
    # A site with existing topics keeps their names here. Both live in the
    # user's one notification channel.
    zulip_command_topic: str = "fundament-booking"
    zulip_general_topic: str = "general"
    # The channel the command topic replaced; named only so the setup reply can
    # tell an admin which channels are dead. Nothing sends there.
    zulip_legacy_command_suffix: str = "/fundament-booking"
    # Candidates, tried against Zulip in order: {user} is the account name,
    # {first}/{last} come from the gecos. Accounts may arrive under more than
    # one address scheme, so one template cannot cover them.
    zulip_email_templates: list[str] = Field(default_factory=list)
    # user -> Zulip email, written by the role; wins over the templates, which
    # stay as the fallback for unlisted accounts.
    zulip_email_map: dict[str, str] = Field(default_factory=dict)
    # The zone that names the provider's running instances; the login line
    # uses <hostname-label>.<zone>. Empty = raw ip in the line.
    dns_zone: str = ""
    # An ssh tag (`ssh -P`) the login line names, so a user's ssh config can
    # match booked nodes. Empty = none.
    login_ssh_tag: str = ""
    # The Zulip command listener (bot.py); only meaningful with zulip_rc.
    zulip_commands: bool = True
    # Notification defaults for a user who has not set their own. Each user
    # overrides them with `fundament-booking notify set`; the store keeps the result.
    notify_states: list[str] = Field(
        default_factory=lambda: list(DEFAULT_NOTIFY_STATES))
    notify_heartbeat_minutes: int = Field(default=0, ge=0, le=10080)
    notify_digest_minutes: int = Field(default=1440, ge=0, le=10080)
    notify_expiry_percent: int = Field(default=80, ge=0, le=99)
    notify_stall_minutes: int = Field(default=20, ge=0, le=1440)
    # The account table (uid, email per user); NSS is only the fallback.
    users_file: str = "/etc/fundament-booking/users.toml"
    # Set on a host joined to the realm: the group whose members are read
    # live through SSSD, at every poll and before every push, so a rotated key
    # or a removed person does not wait for a deploy. Empty, or a host that is
    # not joined, falls back to users_file; so does a start the directory does
    # not answer, until it does.
    users_group: str = ""
    users_uid_floor: int = 0  # skip system accounts
    # The node's WireGuard tunnel, managed by the service (keys made on the
    # node, peers applied on the far side, reaper revokes).
    # Endpoint + pubkey + mgmt_host all set = feature on.
    license_wg_endpoint: str = ""     # public name:port the far side listens on
    license_wg_pubkey: str = ""       # its wg public key
    license_wg_ip: str = ""           # its address inside the tunnel
    license_mgmt_host: str = ""       # SSH target for peer management
    license_mgmt_user: str = "root"
    license_mgmt_key: str = "/etc/fundament-booking/node.key"
    node_wg_pool: str = ""            # per-booking /32s; .1 stays reserved
    node_wg_allowed: list[str] = Field(default_factory=list)
    node_wg_reserved: list[str] = Field(default_factory=list)  # rows the model gave away
    # Names this deployment's own instances in their Verda description, so a
    # second service (a standby while the booking host is up) reaps only what it created.
    # Empty = single-deployment behaviour (reap any of ours). Set it per host.
    service_id: str = ""



def default_prefs(config: BookingConfig) -> NotifyPrefs:
    """What a user who never touched their settings gets: the role's config."""
    return NotifyPrefs(states=list(config.notify_states),
                       heartbeat_minutes=config.notify_heartbeat_minutes,
                       digest_minutes=config.notify_digest_minutes,
                       expiry_percent=config.notify_expiry_percent,
                       stall_minutes=config.notify_stall_minutes)


class UserRecord(BaseModel):
    """One lab account as the service knows it - the SINGLE user database.
    It carries both what the service needs for its own identity (uid, email)
    AND what a cloud node needs to let the user in (uid/gid/gecos/keys), so
    there is one table, not two. Rendered from the directory at deploy, hand-
    written in DR; the service must never NEED the lab at runtime."""

    model_config = ConfigDict(extra="ignore")

    uid: int = 0  # 0 = unknown; the NSS fallback may still resolve it
    gid: int = 0  # primary group; 0 = a user-private group (gid == uid)
    email: str = ""
    gecos: str = ""  # the full name, for the node passwd line
    pubkeys: list[str] = Field(default_factory=list)  # node authorized_keys

    def passwd_line(self, name: str) -> str:
        return (f"{name}:x:{self.uid}:{self.gid or self.uid}:{self.gecos}:"
                f"/home/{name}:/bin/bash")


def render_extrausers(users: dict[str, UserRecord],
                      group: str, group_gid: int) -> dict[str, str]:
    """The node's libnss-extrausers view, built from the one user table: a
    passwd line per account, one shared primary group listing them all, and
    an authorized_keys file per account. shadow is omitted - cloud nodes set
    PasswordAuthentication no, so there is no password to carry.

    Returns {relative path under /var/lib/extrausers: contents}. Only accounts
    with a uid are included; a uid-less row cannot be a login."""
    members = sorted(n for n, r in users.items() if r.uid)
    # The shared group, and then each account's PRIMARY group - a directory gives every
    # user a private one, and a passwd line pointing at a gid the node cannot
    # name is a broken entry: `id` then exits non-zero even while printing the
    # right answer, which is enough to fail a `set -o pipefail` membership check
    # (the seat helper's) that had already matched.
    lines = [f"{group}:x:{group_gid}:{','.join(members)}"]
    seen = {group_gid}
    for name in members:
        gid = users[name].gid or users[name].uid
        if gid not in seen:
            lines.append(f"{name}:x:{gid}:")
            seen.add(gid)
    files = {
        "passwd": "".join(f"{users[n].passwd_line(n)}\n" for n in members),
        "group": "\n".join(lines) + "\n",
        # extrausers needs a shadow file to exist; `*` = login disabled by
        # password, key-only (which is what the node enforces anyway). The
        # entry has to be there at all so pam_unix's ACCOUNT phase can resolve
        # the user - without it every login is denied "by PAM account
        # configuration", long before the key is ever considered.
        "shadow": "".join(f"{n}:*:19000:0:99999:7:::\n" for n in members),
    }
    for n in members:
        files[f"keys/{n}"] = "".join(f"{k}\n" for k in users[n].pubkeys)
    return files




class Instance(BaseModel):
    model_config = ConfigDict(extra="ignore")

    hostname: str
    instance_id: str = ""
    instance_type: str = ""
    location_code: str = ""
    ip: str = ""
    status: str = ""


class MountIntent(BaseModel):
    """A mount the booking service realises on the node. For a volume, the
    booking-startup runner matches it to a block device by the volume id and
    mounts it at mount_point from this plan - no declaration on the volume. For
    a share it mounts <server>:/<export> over NFS, the server taken from
    mount_command (a share carries no host field)."""

    model_config = ConfigDict(extra="ignore")

    kind: str
    target_id: str
    mount_point: str
    region: str = ""
    export_path: str = ""
    mount_command: str = ""


class JobView(_Wire):
    """What `job ls` shows. A foreign job arrives stripped to its
    queue-position fields; every stripped field has a default, so one model
    serves both sides of that privacy line."""

    job_id: str = ""
    owner: str = ""
    name: str = ""
    # str, not JobState: a CLI must render a state its enum does not know yet
    # (version skew during a deploy), never crash on it.
    state: str = JobState.QUEUED
    submitted_at: float = 0.0
    deadline: float | None = None
    hardware: list[str] = Field(default_factory=list)
    regions: list[str] = Field(default_factory=list)
    message: str = ""
    instance: Instance | None = None
    mount_plan: list[MountIntent] = Field(default_factory=list)
    # The copy-pasteable ssh line, filled by the service for a ready booking.
    login: str = ""

    def stripped(self) -> JobView:
        """Another user's job: a queue position, not its contents."""
        return JobView(job_id=self.job_id, owner=self.owner, state=self.state,
                       hardware=self.hardware, regions=self.regions)


class Job(BaseModel):
    model_config = ConfigDict(extra="ignore")

    job_id: str
    owner_uid: int
    owner_name: str
    submitted_at: float
    deadline: float
    state: JobState = JobState.QUEUED
    request: BookingRequest
    candidates: list[dict] = Field(default_factory=list)
    mount_plan: list[MountIntent] = Field(default_factory=list)
    instance: Instance | None = None
    message: str = ""
    finished_at: float | None = None
    # An asked-for pause/resume/remove. Set by a handler (no network there),
    # executed by the next poll cycle.
    pending_action: str = ""
    # The node's licensing tunnel: its overlay /32 and wg public key. The
    # private key never leaves the node; open jobs' pairs ARE the license
    # VM's desired peer set.
    wg_ip: str = ""
    wg_pubkey: str = ""
    # Polls in a row the instance was absent from the listing; two close the job.
    missing_polls: int = 0
    # When preparation started, and whether the one-shot warnings have gone
    # out. Persisted like missing_polls: a restart must not re-warn, and a
    # marker held only in memory would do exactly that.
    preparing_at: float = 0.0
    expiry_warned: bool = False
    stall_warned: bool = False

    @model_validator(mode="before")
    @classmethod
    def _quarantine_unknown_state(cls, data: Any) -> Any:
        """A state string this build does not know (a newer service's file, a
        hand edit) must neither crash the load nor silently close the job -
        closed means the reaper deletes its instance. Stranded is the fail-safe:
        open, held, never pruned, and the message says what happened."""
        if isinstance(data, dict) and "state" in data:
            try:
                JobState(str(data["state"]))
            except ValueError:
                log.error("event=state-quarantined job=%s state=%r",
                          data.get("job_id"), data["state"])
                note = (f"unrecognised state {data['state']!r} in the state "
                        "file; kept stranded so nothing is deleted")
                data = {**data, "state": JobState.STRANDED,
                        "message": f"{note}. {data.get('message') or ''}".strip()}
        return data

    @property
    def is_open(self) -> bool:
        return self.state in OPEN_STATES

    def view(self) -> JobView:
        return JobView(
            job_id=self.job_id,
            owner=self.owner_name,
            name=self.request.name,
            state=self.state,
            submitted_at=self.submitted_at,
            deadline=self.deadline,
            hardware=sorted({c["instance_type"] for c in self.candidates}),
            # The regions the job can actually land in - after the volume pin
            # and the template map, not what the request asked for.
            regions=(sorted({c["location_code"] for c in self.candidates})
                     or list(self.request.regions) or ["any"]),
            message=self.message,
            instance=self.instance,
            mount_plan=self.mount_plan,
        )


class VolumeCopy(BaseModel):
    """A copy in flight. `vol cp` returns as soon as Verda accepts the clone,
    but the copy itself takes as long as the data does - so the request that
    started it is remembered and its owner told when it lands."""

    model_config = ConfigDict(extra="ignore")

    clone_id: str
    name: str
    region: str
    requester: str
    misses: int = 0


class VolumeMove(BaseModel):
    """A region move in flight: the clone exists, the source dies only once
    the copy is complete, and the name settles last."""

    model_config = ConfigDict(extra="ignore")

    source_id: str
    clone_id: str
    region: str
    final_name: str  # the clone carries `_MV_<final>` until the source is gone
    requester: str
    misses: int = 0


class CloneInFlight(BaseModel):
    """A clone that has been asked for and is not finished.

    Verda copies a volume in its own time, and a source asked for two copies at
    once serves both badly - so this records which source each in-flight clone
    came from, and nothing clones from a source that appears here. Persisted,
    because a restart must not lift the constraint while the copies run on.
    """

    model_config = ConfigDict(extra="ignore")

    clone_id: str
    source_id: str
    started_at: float = 0.0


class State(BaseModel):
    """The persisted world: a small index file plus one file per job.

    Jobs carry their whole request, embedded startup script included, so a
    single file grew into megabytes that every touch of any field rewrote. In
    memory this is still one object with one `jobs` list; only the storage is
    split.
    """

    model_config = ConfigDict(extra="ignore")

    next_seq: int = 1
    jobs: list[Job] = Field(default_factory=list)
    moves: list[VolumeMove] = Field(default_factory=list)
    copies: list[VolumeCopy] = Field(default_factory=list)
    cloning: list[CloneInFlight] = Field(default_factory=list)
    # "<kind>:<user>" -> when that periodic notice last came due. In the index
    # rather than in the prefs file, because it is state and not a preference;
    # persisted so a restart loop cannot turn a digest into a flood.
    periodic_at: dict[str, float] = Field(default_factory=dict)
    # job id -> the YAML last written for it. Lets a save rewrite only the
    # jobs that actually changed, which is the point of the split: without it
    # the same bytes would just be spread over more files and more fsyncs.
    _on_disk: dict[str, str] = PrivateAttr(default_factory=dict)
    # Instance ids of job records that could not be validated on load. The
    # reaper must never delete these: a dropped record is a record we cannot
    # read, not proof its instance is unwanted. Persisted, so the protection
    # survives the restart that follows a salvage. An operator clears them by
    # hand once the instance's fate is known.
    quarantined: list[str] = Field(default_factory=list)


