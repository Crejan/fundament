"""Kerberos ticket renewal and cross-host sync, one tick per timer fire: the root pass of
`fundament-krb-sync` (identity/client 3.6, host programs 3.12).

0. A krb5cc_<uid> name in sticky `ccache_dir` that the uid does not own is someone else's
   squat on the name the user's next login writes (SSSD, running as the user, can neither
   replace nor remove it): root removes it, by name, and logs it.
1. For every uid owning a ccache in `ccache_dir` - the canonical krb5cc_<uid> SSSD writes
   and sshd's delegated krb5cc_<uid>_XXXXXXXXXX copies, and no other name - renew each
   ticket of that user's own principal in place (`kinit -R` as the user) once less than
   `renew_before` of its life is left, at most MAX_RENEW_PER_UID paths per uid and tick,
   the canonical first. SSSD renews the tickets it minted at half-life, long before that;
   this is the renewer of every ticket SSSD never saw. The step copies the freshest
   ticket into the rest.
2. Run the user step (`fundament_host.identity.step`) once per uid, as that user, with
   `--share`. The first one that times out is taken as the home server hanging, and the
   rest of the tick runs without `--share`. With the share configured, every step runs
   between a pending line and the digest of what it wrote into the canonical ccache, in
   the share record (`tickets.SHARE_RECORD_DIR`) the login gate reads: a renewal carries
   a recorded digest over to the renewed ticket.
3. Sweep: a delegated ccache no live process names in KRB5CCNAME (read in a timed child,
   `--in-use`), older than SWEEP_MIN_AGE and expired, and the sync's own stale temp files.

A login during a tick leaves KICK_FLAG behind (`fundament_host.identity.kick`); the tick
then runs once more before it exits, so that login is not lost to systemd merging its
start into the running job. Every child runs through the library's `run`: a child stuck on
a hung NFS home is killed, reaped for a bounded grace and abandoned (host-core entry 14).

The root pass never reads, writes or stats anything under a home: root is squashed there
and every name in it is the user's to choose. Logging is one line per state change; a
failure that persists unchanged repeats at most hourly.
"""

from __future__ import annotations

import argparse
import logging
import os
import pwd
import sys
import time
from collections.abc import Callable

from ..log import journal
from ..names import SYSTEM_PATH
from ..process import NOT_RUN, Result, run
from ..settings import SettingsError, load_settings
from .ccache import read_owned_bytes
from .step import EXIT_IO_FAILED, IDENT, STEP_TAGS
from .tickets import (
    DELEGATED_RE,
    KICK_FLAG,
    MARKER_DIR,
    OK,
    SCHEMA,
    SETTINGS_FILE,
    SHARE_RECORD_DIR,
    SWEEP_MIN_AGE,
    TMP_RE,
    UNREADABLE,
    Ccache,
    canonical_path,
    digest,
    discover,
    inspect,
    read_record,
    renew_due,
    stale_temp_files,
    untrusted,
    write_record,
)

SETPRIV = "/usr/bin/setpriv"  # util-linux: a uid and gid drop without a PAM session
KINIT = "/usr/bin/kinit"
PROC_DIR = "/proc"
KINIT_TIMEOUT = 30  # s per kinit -R; ticket_sync_start_timeout is sized from it
LOG_REPEAT_AFTER = 3600  # s before an unchanged failure is logged again
MAX_RERUNS = 3  # a login storm cannot keep one start running forever
# Paths renewed per uid and tick: each costs a read and up to KINIT_TIMEOUT, and one user's
# many delegated ccaches must not push the tick past its start timeout for everyone after.
MAX_RENEW_PER_UID = 4
IN_USE_TIMEOUT = 20  # s for the /proc scan child
# Bytes kept of each stream of a child run as the user: a step or kinit the user steers
# could otherwise write into root's memory for the whole timeout.
USER_OUTPUT_LIMIT = 64 * 1024
MARKER_KEY_CHARS = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-")

log = logging.getLogger(IDENT)


def _default_log(msg: str, **fields) -> None:
    log.info(msg)


def username_of(uid: int, getpwuid=pwd.getpwuid) -> str | None:
    try:
        return getpwuid(uid).pw_name
    except KeyError:
        return None


def ccaches_in_use(proc_dir: str, *, listdir=os.listdir) -> set | None:
    """Every FILE ccache path some live process names in KRB5CCNAME, or None when /proc
    could not be listed at all, and then nothing is swept. environ is the environment a
    process started with: where sshd puts the session's KRB5CCNAME, and what every child it
    forks inherits."""
    try:
        pids = [p for p in listdir(proc_dir) if p.isdigit()]
    except OSError:
        return None
    found = set()
    for pid in pids:
        try:
            with open(os.path.join(proc_dir, pid, "environ"), "rb") as handle:
                env = handle.read(1 << 20)
        except OSError:
            continue  # gone, or a kernel thread
        for item in env.split(b"\0"):
            if not item.startswith(b"KRB5CCNAME="):
                continue
            value = item[len(b"KRB5CCNAME="):].decode("utf-8", "replace")
            if value.startswith("FILE:"):
                value = value[len("FILE:"):]
            if value.startswith("/"):
                found.add(os.path.normpath(value))
    return found


def in_use_argv(proc_dir: str) -> list[str]:
    return [sys.executable, "-I", "-m", "fundament_host.identity.sync", "--in-use",
            "--proc-dir", proc_dir]


def _in_use_child(proc_dir: str, timeout: float, runner=run) -> set | None:
    """ccaches_in_use in a bounded child: reading the environ of a process wedged on a hung
    NFS home can block, and must cost the sweep, not the tick. None when the child fails or
    times out, and then nothing is swept."""
    result = runner(in_use_argv(proc_dir), timeout=timeout)
    if not result.ok:
        return None
    return {p for p in result.stdout.split("\0") if p.startswith("/")}


def as_user(user: str, argv: list[str], extra: dict | None = None,
            getpwnam=pwd.getpwnam) -> tuple[list[str], dict] | None:
    """(argv, environment) that run `argv` as `user`: a plain uid and gid drop, no PAM
    session, an environment that is only what is named. HOME=/ always: no child of this
    pass finds the NFS home by its environment, and kinit reads no dotfile from it. None
    when the name no longer resolves."""
    try:
        pw = getpwnam(user)
    except KeyError:
        return None
    env = {"PATH": SYSTEM_PATH, "LC_ALL": "C", "HOME": "/", **(extra or {})}
    return [SETPRIV, f"--reuid={pw.pw_uid}", f"--regid={pw.pw_gid}", "--init-groups", "--",
            *argv], env


def _run_as_user(user: str, argv: list[str], timeout: float, extra: dict | None = None,
                 runner=run, getpwnam=pwd.getpwnam) -> Result:
    built = as_user(user, argv, extra, getpwnam)
    if built is None:
        return Result(NOT_RUN, "", f"{user}: no such user", False, False)
    full, env = built
    return runner(full, timeout=timeout, env=env, limit=USER_OUTPUT_LIMIT)


def _kinit_renew(user: str, path: str, timeout: float) -> Result:
    return _run_as_user(user, [KINIT, "-R", "-c", f"FILE:{path}"], timeout,
                        {"KRB5CCNAME": f"FILE:{path}"})


def step_argv(settings_path: str, share: bool) -> list[str]:
    return [sys.executable, "-I", "-m", "fundament_host.identity.step", "--settings",
            settings_path, *(["--share"] if share else [])]


def _run_user_step(user: str, argv: list[str], timeout: float) -> Result:
    return _run_as_user(user, argv, timeout)


class Throttle:
    """A marker file per key: the first occurrence of a failure logs, an identical one
    repeats after `period`, a changed reason logs at once. `clear` on success, so the next
    failure is a first occurrence again."""

    def __init__(self, marker_dir: str, now: Callable[[], float],
                 period: int = LOG_REPEAT_AFTER):
        self.dir = marker_dir
        self.now = now
        self.period = period

    @staticmethod
    def valid(key: str) -> bool:
        return bool(key) and set(key) <= MARKER_KEY_CHARS and ".." not in key

    def should_log(self, key: str, message: str) -> bool:
        if not self.valid(key):
            return True  # logged, never turned into a path
        path = os.path.join(self.dir, key)
        now = self.now()
        try:
            with open(path, encoding="utf-8", errors="replace") as handle:
                logged_at, previous = handle.read().split("\n", 1)
            if previous == message and now - float(logged_at) < self.period:
                return False
        except (OSError, ValueError):
            pass
        try:
            os.makedirs(self.dir, mode=0o700, exist_ok=True)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(f"{now}\n{message}")
        except OSError:
            pass
        return True

    def clear(self, key: str) -> None:
        if not self.valid(key):
            return
        try:
            os.unlink(os.path.join(self.dir, key))
        except OSError:
            pass


def step_failure(result: Result) -> tuple:
    """(tag, reason) of a failed user step. The tag is one of STEP_TAGS or
    `user-step-failed`, never text the child chose; the reason is untrusted."""
    if result.timed_out:
        return "user-step-failed", "timed out"
    last = (result.stderr.strip().splitlines() or [""])[-1]
    if result.returncode == EXIT_IO_FAILED and ": " in last:
        tag, why = last.split(": ", 1)
        if tag in STEP_TAGS:
            return tag, untrusted(why)
    return "user-step-failed", untrusted(f"exit {result.returncode}: {last}")


class Agent:
    """One tick of the root pass, every outside effect injectable."""

    def __init__(self, settings: dict, *, now: Callable[[], float] = time.time,
                 listdir=os.listdir, lstat=os.lstat, read_owned=read_owned_bytes,
                 unlink=os.unlink,
                 kinit_renew: Callable[[str, str, float], Result] = _kinit_renew,
                 run_user_step: Callable[[str, list, float], Result] = _run_user_step,
                 username_lookup: Callable[[int], str | None] = username_of,
                 in_use: Callable[[], set | None] | None = None,
                 marker_dir: str = MARKER_DIR, log=None, proc_dir: str = PROC_DIR,
                 settings_path: str = SETTINGS_FILE, record_dir: str = SHARE_RECORD_DIR,
                 record_owner: int = 0):
        self.s = settings
        self.now = now
        self.listdir = listdir
        self.lstat = lstat
        self.read_owned = read_owned
        self.unlink = unlink
        self.kinit_renew = kinit_renew
        self.run_user_step = run_user_step
        self.username_of = username_lookup
        self.throttle = Throttle(marker_dir, now)
        self.log = log or _default_log
        self.proc_dir = proc_dir
        self.in_use = in_use or (lambda: _in_use_child(self.proc_dir, IN_USE_TIMEOUT))
        self.settings_path = settings_path
        self.record_dir = record_dir
        self.record_owner = record_owner

    def _inspect(self, path: str, uid: int) -> Ccache | None:
        try:
            return inspect(path, uid, self.s["realm"], read_owned=self.read_owned,
                           lstat=self.lstat)
        except OSError:
            return None

    def run_root_pass(self) -> None:
        by_uid, skipped = discover(self.s["ccache_dir"], int(self.s["min_uid"]),
                                   listdir=self.listdir, lstat=self.lstat)
        self._remove_foreign(skipped, by_uid)
        users: dict[int, str] = {}
        for uid in sorted(by_uid):
            user = self.username_of(uid)
            if user is None:
                if self.throttle.should_log(f"uid-unresolved.{uid}", "no name"):
                    self.log(f"KRB-SYNC-UID-UNRESOLVED: uid {uid} has no name, skipping",
                             ACTION="uid-unresolved", UID=str(uid))
                continue
            users[uid] = user
            self._report_unreadable_canonical(uid, user)
            if self.s["renew"]:
                self._renew_paths(uid, user, by_uid[uid])
        self._user_steps(users)
        if self.s["sweep"]:
            self._sweep(users)

    def _remove_foreign(self, skipped, by_uid) -> None:
        """Unlink every krb5cc_<uid> name another owner holds: root may in sticky /tmp, and
        the uid's own login can then write it. The owner is read again just before, so a
        name the uid took over in between stays. A name that will not go (a directory) is
        logged, hourly."""
        stays: dict[int, list[str]] = {}
        for uid, path in sorted(skipped):
            try:
                owner = self.lstat(path).st_uid
            except OSError:
                continue
            if owner == uid:
                continue
            try:
                self.unlink(path)
            except OSError as exc:
                stays.setdefault(uid, []).append(f"{path} ({exc.strerror or exc})")
                continue
            self.log(f"KRB-SYNC-REMOVED-FOREIGN-OWNER: removed {path}, named for uid {uid} "
                     f"but owned by uid {owner}", ACTION="removed-foreign-owner",
                     UID=str(uid), FILE=path)
        for uid in sorted(stays):
            files = " ".join(stays[uid])
            if self.throttle.should_log(f"foreign-owner-stays.{uid}", files):
                self.log(f"KRB-SYNC-FOREIGN-OWNER-STAYS: {len(stays[uid])} name(s) for uid "
                         f"{uid} held by another owner could not be removed: {files}",
                         ACTION="foreign-owner-stays", UID=str(uid))
        for uid in by_uid:
            if uid not in stays:
                self.throttle.clear(f"foreign-owner-stays.{uid}")

    def _renew_paths(self, uid: int, user: str, paths) -> None:
        canonical = canonical_path(self.s["ccache_dir"], uid)
        ordered = sorted(paths, key=lambda p: (p != canonical, p))
        for path in ordered[:MAX_RENEW_PER_UID]:
            self._maybe_renew(uid, user, path)
        left = len(ordered) - MAX_RENEW_PER_UID
        key = f"renew-capped.{user}"
        if left <= 0:
            self.throttle.clear(key)
        elif self.throttle.should_log(key, str(left)):
            self.log(f"KRB-SYNC-RENEW-CAPPED: {user}: {len(ordered)} ccaches, {left} not "
                     f"renewed this tick (at most {MAX_RENEW_PER_UID} per user)",
                     ACTION="renew-capped", USER=user)

    def _report_unreadable_canonical(self, uid: int, user: str) -> None:
        """A canonical ccache that does not parse (oversized, or no v4 ccache) is never
        renewed or replaced; say so, hourly."""
        path = canonical_path(self.s["ccache_dir"], uid)
        found = self._inspect(path, uid)
        key = f"canonical-unreadable.{user}"
        if found is None or found.state != UNREADABLE:
            self.throttle.clear(key)
            return
        try:
            size = self.lstat(path).st_size
        except OSError:
            size = -1
        if self.throttle.should_log(key, str(size)):
            self.log(f"KRB-SYNC-LOCAL-UNREADABLE: {user}: {path} ({size} bytes) does not "
                     "parse; it is neither renewed nor replaced",
                     ACTION="local-unreadable", USER=user, FILE=path)

    @staticmethod
    def _renew_key(user: str, path: str) -> str:
        return f"renew-failed.{user}.{os.path.basename(path)}"

    def _maybe_renew(self, uid: int, user: str, path: str) -> None:
        found = self._inspect(path, uid)
        principal = f"{user}@{self.s['realm']}"
        if found is None or not found.holds(principal):
            return  # another principal, another realm, or no TGT: not this pass's to renew
        if not renew_due(self.now(), found.tgt, renew_before=int(self.s["renew_before"])):
            return
        result = self.kinit_renew(user, path, KINIT_TIMEOUT)
        if result.ok:
            self.log(f"KRB-SYNC-RENEWED: {user} ({path})", ACTION="renewed", USER=user,
                     FILE=path)
            self.throttle.clear(self._renew_key(user, path))
            if path == canonical_path(self.s["ccache_dir"], uid):
                self._carry_record(uid, user, found)
            return
        why = "timed out" if result.timed_out else untrusted(
            result.stderr.strip() or result.stdout)
        if self.throttle.should_log(self._renew_key(user, path), why):
            self.log(f"KRB-SYNC-RENEW-FAILED: {user} ({path}): {why}",
                     ACTION="renew-failed", USER=user, FILE=path)

    def _canonical_digest(self, uid: int) -> str | None:
        found = self._inspect(canonical_path(self.s["ccache_dir"], uid), uid)
        return digest(found.data) if found is not None and found.state == OK else None

    def _record(self, uid: int, user: str) -> tuple[bool, frozenset[str]] | None:
        """The uid's record, or None when it cannot be read: such a record is kept as it
        is and logged hourly, never replaced, so the gate goes on refusing the user's
        tickets until an operator has looked (decision 58)."""
        try:
            return read_record(uid, self.record_dir, owner=self.record_owner)
        except (OSError, ValueError) as exc:
            if self.throttle.should_log(f"record-unreadable.{user}", str(exc)):
                self.log(f"KRB-SYNC-RECORD-UNREADABLE: {user}: {exc}; kept, the login gate "
                         "refuses the user's tickets and the user step does not run until "
                         f"{self.record_dir}/{uid} is checked and removed",
                         ACTION="record-unreadable", USER=user)
            return None

    def _carry_record(self, uid: int, user: str, before: Ccache) -> None:
        """A renewed share-sourced ticket is still the share's: the renewal keeps its
        authtime, so the record follows it to the new bytes."""
        record = self._record(uid, user)
        if record is None:
            return
        pending, digests = record
        if digest(before.data) not in digests:
            return
        after = self._canonical_digest(uid)
        if after is None:
            return
        try:
            write_record(uid, pending, digests | {after}, self.record_dir)
        except OSError as exc:
            self.log(f"KRB-SYNC-RECORD-FAILED: {user}: {exc}", ACTION="record-failed",
                     USER=user)

    def _prune_records(self) -> None:
        """A record whose uid has no canonical ccache at all (no krb5cc_<uid> of any type)
        has nothing left to refuse. Never on anything else: a name that does not resolve
        this tick, or a record that cannot be read, keeps its record."""
        try:
            names = self.listdir(self.record_dir)
        except OSError:
            return
        for name in names:
            if not name.isdigit():
                continue
            try:
                self.lstat(canonical_path(self.s["ccache_dir"], int(name)))
                continue
            except FileNotFoundError:
                pass
            except OSError:
                continue
            try:
                read_record(int(name), self.record_dir, owner=self.record_owner)
                write_record(int(name), False, (), self.record_dir)
            except (OSError, ValueError):
                continue

    def _recorded_step(self, uid: int, user: str, share: bool, timeout: float) -> Result | None:
        """The step between a pending line and the digest of what it wrote into the
        canonical ccache: the gate refuses the user's tickets while it runs and the
        shared copy's after. Only the canonical counts, the one cache the gate reads;
        every write into it is a step's or a renewal's but the user's own logins'. Without
        a record the step does not run (None): an unrecorded copy is the one thing the
        gate must never see. A pending line an earlier pass left means a step may have
        written the canonical and died before its digest was recorded: the canonical's
        provenance is unknown, so its digest is recorded now."""
        record = self._record(uid, user)
        if record is None:
            return None
        left_pending, digests = record
        before = self._canonical_digest(uid)
        if left_pending and before is not None and before not in digests:
            digests = digests | {before}
            self.log(f"KRB-SYNC-SHARE-SOURCED: {user}: an earlier pass died during a step; "
                     f"{canonical_path(self.s['ccache_dir'], uid)} is taken as the share's, "
                     "and the login gate asks for the password until a login replaces it",
                     ACTION="share-sourced", USER=user)
        try:
            write_record(uid, True, digests, self.record_dir)
        except OSError as exc:
            if self.throttle.should_log(f"record-failed.{user}", str(exc)):
                self.log(f"KRB-SYNC-RECORD-FAILED: {user}: {exc}; the user step does not run "
                         "without its share record", ACTION="record-failed", USER=user)
            return None
        result = self._user_step(user, share, timeout)
        after = self._canonical_digest(uid)
        if after is not None and after != before and after not in digests:
            digests = digests | {after}
            self.log(f"KRB-SYNC-SHARE-SOURCED: {user}: the step wrote "
                     f"{canonical_path(self.s['ccache_dir'], uid)}; the login gate asks for "
                     "the password until a login replaces it", ACTION="share-sourced",
                     USER=user)
        kept = digests & {after} if after is not None else frozenset()
        try:
            write_record(uid, False, kept, self.record_dir)
            self.throttle.clear(f"record-failed.{user}")
        except OSError as exc:
            if self.throttle.should_log(f"record-failed.{user}", str(exc)):
                self.log(f"KRB-SYNC-RECORD-FAILED: {user}: {exc}; the gate refuses the "
                         "user's tickets until a record is written", ACTION="record-failed",
                         USER=user)
        return result

    def _user_steps(self, users: dict) -> None:
        """Root looks into no home, so a hung one shows only as a step that times out. A
        step does its local sync before it opens the home, so with --share that is where it
        hung; /home is one `hard` mount of one server, and every later user would wait the
        timeout out too."""
        if self.s["share"]:
            self._prune_records()
        if not users:
            return
        timeout = float(self.s["share_timeout"])
        share = bool(self.s["share"])
        hung = False
        for uid in sorted(users):
            user = users[uid]
            if self.s["share"]:  # a hung tick's later steps too: a copy of the share's stays one
                result = self._recorded_step(uid, user, share, timeout)
                if result is None:
                    continue
            else:
                result = self._user_step(user, share, timeout)
            if share and result.timed_out:
                share, hung = False, True
                if self.throttle.should_log("share-unreachable", "timed out"):
                    self.log(f"KRB-SYNC-SHARE-UNREACHABLE: the user step of {user} timed out "
                             "on the home; syncing local ccaches only for the rest of this "
                             "tick", ACTION="share-unreachable", USER=user)
        if self.s["share"] and not hung:
            self.throttle.clear("share-unreachable")

    def _user_step(self, user: str, share: bool, timeout: float) -> Result:
        result = self.run_user_step(user, step_argv(self.settings_path, share), timeout)
        if result.ok:
            for key in self._marker_keys(user):
                self.throttle.clear(key)
        elif not (share and result.timed_out):  # that one is the caller's, once per host
            tag, why = step_failure(result)
            if self.throttle.should_log(f"{tag}.{user}", why):
                self.log(f"KRB-SYNC-{tag.upper()}: {user}: {why}", ACTION=tag, USER=user)
        return result

    @staticmethod
    def _marker_keys(user: str):
        return [f"{tag}.{user}" for tag in (*sorted(STEP_TAGS), "user-step-failed")]

    def _sweep(self, users: dict) -> None:
        now = self.now()
        ccache_dir = self.s["ccache_dir"]
        min_uid = int(self.s["min_uid"])
        by_uid, _ = discover(ccache_dir, min_uid, listdir=self.listdir, lstat=self.lstat)
        candidates = []
        for uid in sorted(by_uid):
            if users.get(uid) is None:
                continue
            for path in sorted(by_uid[uid]):
                if DELEGATED_RE.fullmatch(os.path.basename(path)) \
                        and self._expired(path, uid, now):
                    candidates.append(path)
        if candidates:
            in_use = self.in_use()
            if in_use is None:
                if self.throttle.should_log("proc-unreadable", self.proc_dir):
                    self.log(f"KRB-SYNC-PROC-UNREADABLE: {self.proc_dir}: cannot tell which "
                             "ccaches are in use, sweeping none", ACTION="proc-unreadable")
                candidates = []
            else:
                self.throttle.clear("proc-unreadable")
                candidates = [p for p in candidates if os.path.normpath(p) not in in_use]
        for path in candidates:
            self._remove(path, "swept-delegated")
        for path in stale_temp_files(ccache_dir, TMP_RE, now, listdir=self.listdir,
                                     lstat=self.lstat, min_uid=min_uid):
            self._remove(path, "swept-stale-tmp")

    def _expired(self, path: str, uid: int, now: float) -> bool:
        """A delegated ccache old enough whose TGT has expired; whether a live session
        still names it is the caller's. A live one is never swept: /proc shows a process's
        initial environment only, too little to call a live ticket unused."""
        try:
            st = self.lstat(path)
        except OSError:
            return False
        if now - st.st_mtime < SWEEP_MIN_AGE:
            return False
        found = self._inspect(path, uid)
        if found is None or found.state != OK or found.tgt is None:
            return False  # unparseable or no TGT of this realm: not judged here
        return found.tgt.endtime < now - int(self.s["margin"])

    def _remove(self, path: str, tag: str) -> None:
        try:
            self.unlink(path)
        except OSError:
            return
        self.log(f"KRB-SYNC-{tag.upper()}: removed {path}", ACTION=tag, FILE=path)


def run_ticks(run_pass: Callable[[], None], flag: str = KICK_FLAG, *, unlink=os.unlink,
              exists=os.path.exists, max_reruns: int = MAX_RERUNS) -> int:
    """Consume the kick flag, run a pass, and run again while a login left a new flag
    during it. A kick in the instant between the last check and the exit is merged into
    this job and lost; its flag stays, and the next timer tick finds it. Returns the
    number of passes."""
    passes = 0
    while True:
        try:
            unlink(flag)
        except OSError:
            pass
        run_pass()
        passes += 1
        if passes > max_reruns or not exists(flag):
            return passes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Kerberos ticket renewal and sync, one tick")
    parser.add_argument("--settings", default=SETTINGS_FILE)
    parser.add_argument("--in-use", action="store_true")
    parser.add_argument("--proc-dir", default=PROC_DIR)
    args = parser.parse_args(argv)
    if args.in_use:
        found = ccaches_in_use(args.proc_dir)
        if found is None:
            return 1
        sys.stdout.write("\0".join(sorted(found)))
        return 0
    journal(IDENT)
    try:
        settings = load_settings(args.settings, SCHEMA)
    except SettingsError as exc:
        log.error("KRB-SYNC-SETTINGS: %s; nothing renewed, shared or swept", exc)
        return 1
    if not settings["realm"]:
        return 0
    try:
        run_ticks(Agent(settings, settings_path=args.settings).run_root_pass)
    except Exception as exc:
        log.critical("KRB-SYNC-CRASHED: %s: %s", type(exc).__name__, exc)
        raise
    return 0


if __name__ == "__main__":
    sys.exit(main())
