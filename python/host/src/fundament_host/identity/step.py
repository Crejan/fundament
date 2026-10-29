"""The ticket sync's user step: entered as the user by the root pass, never run directly.

    setpriv --reuid=<uid> --regid=<gid> --init-groups -- <kit python> -I -m
        fundament_host.identity.step [--share]

with the environment {PATH, LC_ALL=C, HOME=/}: nothing but the --share part opens the home.
As the user it picks the freshest ticket of the user's principal among the local ccaches and
writes it into the canonical ccache and into every other local ccache holding an older one;
then, with --share, it does the same once more with the shared copy taking part
(SHARE_DIR/SHARE_FILE in the passwd home, on NFS) and publishes the winner there when it is
fresher than the copy there. Local first, so a hung home cannot keep two local ccaches of
one user apart.

Every write copies the whole source file, so authtime and renew_till - what the login gate
dates a ticket by - travel unchanged; every write is create-exclusive under a temp name in
the destination's own directory, then a rename over the path: the path, and so every
KRB5CCNAME naming it, stays; owner and 0600 come from writing as the user. Its stderr is
read by root: a failure is one line `<tag>: <reason>` with a tag of STEP_TAGS, and log
lines go to syslog, never to stderr.
"""

from __future__ import annotations

import argparse
import errno
import logging
import os
import pwd
import re
import stat
import sys
import syslog
import tempfile
import time
from collections.abc import Callable

from ..settings import SettingsError, load_settings
from ..syslogger import syslog_journal
from . import ccache
from .tickets import (
    MISSING,
    OK,
    SCHEMA,
    SETTINGS_FILE,
    TMP_PREFIX,
    Ccache,
    best_of,
    canonical_path,
    discover,
    inspect,
    may_write_into,
    rank,
    should_replace,
    stale_temp_files,
)

IDENT = "fundament-krb-sync"
# The shared copy: <home>/SHARE_DIR/SHARE_FILE, the directory 0700. Fixed names under the
# passwd home, never XDG or $HOME: a site's pam_env may point those at local scratch, and
# the environment is not this code's to trust.
SHARE_DIR = ".fundament-krb-sync"
SHARE_FILE = "tgt"
NFS_FSTYPES = frozenset({"nfs", "nfs4"})
MOUNTINFO = "/proc/self/mountinfo"
SHARE_TMP_RE = re.compile(r"\.tgt\.[A-Za-z0-9-]+\.tmp\.[A-Za-z0-9_]+")

EXIT_OK = 0
EXIT_NO_USER = 1
EXIT_IO_FAILED = 2  # stderr carries `<tag>: <reason>`
# The only tags a user step's stderr may name. The child runs as the user, who can write
# into its stderr: anything else is `user-step-failed` at the root pass, so neither a
# marker path nor a log tag is ever taken from what the child printed.
STEP_TAGS = frozenset({"share-unreadable", "share-unwritable", "share-dir-unusable",
                       "home-not-shared", "local-unreadable", "local-write-failed"})

log = logging.getLogger(IDENT)


def _default_log(msg: str, **fields) -> None:
    log.info(msg)


def fstype_of(path: str, mountinfo: str = MOUNTINFO) -> str:
    """The filesystem type of the mount `path` lies on, "" when it cannot be told. The
    longest mount point above the path wins, the later line among equals: an automounted
    /home is listed as autofs and, once triggered, as nfs4 on top. The caller stats the
    path first, which is what triggers it."""
    real = os.path.realpath(path)
    try:
        with open(mountinfo, encoding="utf-8", errors="replace") as handle:
            lines = handle.read().splitlines()
    except OSError:
        return ""
    best, found = -1, ""
    for line in lines:
        head, sep, tail = line.partition(" - ")
        fields = head.split(" ")
        if not sep or len(fields) < 5:
            continue
        point = re.sub(r"\\([0-7]{3})", lambda m: chr(int(m.group(1), 8)), fields[4])
        if point != "/" and real != point and not real.startswith(point + "/"):
            continue
        if len(point) >= best:
            best, found = len(point), tail.split(" ", 1)[0]
    return found


def home_refusal(home: str, *, stat_=os.stat, fstype=fstype_of) -> str | None:
    """Why `home` cannot hold the shared copy, None when it can: a directory on NFS. A
    local home is shared with no other host, and a ticket written there would be one more
    credential on a local disk. OSError other than "not there" propagates."""
    if not os.path.isabs(home) or not home.strip("/"):
        return "not a home directory"
    try:
        st = stat_(home)
    except (FileNotFoundError, NotADirectoryError):
        return "missing"
    if not stat.S_ISDIR(st.st_mode):
        return "not a directory"
    kind = fstype(home)
    if kind not in NFS_FSTYPES:
        return f"on {kind or 'an unknown filesystem'}, not on NFS"
    return None


class StepFailed(Exception):
    """An I/O failure the root pass logs: `tag` names where, `reason` why."""

    def __init__(self, tag: str, reason: str):
        super().__init__(f"{tag}: {reason}")
        self.tag = tag
        self.reason = reason


def atomic_write(path: str, data: bytes, tmp_prefix: str) -> None:
    """Create-exclusive under an unpredictable name next to `path` (mkstemp: 0600, O_EXCL),
    check the fd is our own regular file, write, fsync, rename over `path`. Not the
    library's atomic_write: the temp name carries the uid the sweep checks the owner by,
    and the owner check refuses a file another user raced into place."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=tmp_prefix)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid():
            raise OSError(errno.EPERM, f"{tmp} is not our own regular file")
        with os.fdopen(fd, "wb", closefd=False) as handle:
            handle.write(data)
            handle.flush()
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.close(fd)
    os.replace(tmp, path)


def _share_tmp_prefix() -> str:
    return f".tgt.{os.uname().nodename.split('.')[0]}.tmp."


class UserStep:
    """The user step proper, every outside effect injectable."""

    def __init__(self, settings: dict, uid: int, user: str, home: str, *,
                 now: Callable[[], float], read_owned, parse, write, remove, listdir, lstat,
                 mkdir, chmod, home_refusal, log):
        self.s = settings
        self.uid = uid
        self.user = user
        self.principal = f"{user}@{settings['realm']}"
        self.now = now
        self.read_owned = read_owned
        self.parse = parse
        self.write = write
        self.remove = remove
        self.listdir = listdir
        self.lstat = lstat
        self.mkdir = mkdir
        self.chmod = chmod
        self.home_refusal = home_refusal
        self.log = log
        self.canonical = canonical_path(settings["ccache_dir"], uid)
        self.home = home
        self.share_dir = os.path.join(home, SHARE_DIR)
        self.share_path = os.path.join(self.share_dir, SHARE_FILE)

    def _inspect(self, tag: str, path: str) -> Ccache:
        try:
            return inspect(path, self.uid, self.s["realm"], read_owned=self.read_owned,
                           parse=self.parse, lstat=self.lstat)
        except OSError as exc:
            raise StepFailed(tag, str(exc)) from exc

    def _locals(self) -> list:
        """The canonical ccache (MISSING if absent) first, then every other krb5cc_<uid>_*
        this uid owns."""
        by_uid, _ = discover(self.s["ccache_dir"], self.uid, listdir=self.listdir,
                             lstat=self.lstat)
        others = sorted(p for p in by_uid.get(self.uid, []) if p != self.canonical)
        return [self._inspect("local-unreadable", p) for p in [self.canonical, *others]]

    def _writes(self, best: Ccache, dests, now: float, creatable: str) -> list:
        """The `dests` `best` must be written into. Only `creatable` may be created: a
        delegated ccache that is gone belongs to a closed session."""
        margin, interval = int(self.s["margin"]), int(self.s["interval"])
        out = []
        for dest in dests:
            if dest.path == best.path or not may_write_into(dest, self.principal):
                continue
            if dest.state == MISSING and dest.path != creatable:
                continue
            if should_replace(best.tgt, dest.tgt, now, margin=margin, interval=interval):
                out.append(dest)
        return out

    def _sync_local(self, best: Ccache, locals_: list, now: float, source: str) -> None:
        for dest in self._writes(best, locals_, now, self.canonical):
            try:
                self.write(dest.path, best.data, TMP_PREFIX.format(uid=self.uid))
            except OSError as exc:
                raise StepFailed("local-write-failed", f"{dest.path}: {exc}") from exc
            self.log(f"KRB-SYNC-COPIED: {self.user}: {source} -> {dest.path}",
                     ACTION="copied", USER=self.user, FILE=dest.path, SOURCE=source)

    def run(self, share: bool) -> None:
        now = self.now()
        locals_ = self._locals()
        best = best_of(locals_, self.principal, now)
        if best is not None:
            self._sync_local(best, locals_, now, best.path)
        if share:
            self._share(now)

    def _republish_if_overtaken(self, best: Ccache, now: float) -> None:
        """Two hosts publishing at once: the last rename wins, fresher or not. Re-read
        once and put ours back if an older ticket landed on top; what is left of the race
        heals itself: the host holding the fresher ticket finds the shared copy older at
        its next tick and publishes again."""
        again = self._inspect("share-unreadable", self.share_path)
        if again.holds(self.principal) and rank(again.tgt) >= rank(best.tgt):
            return
        if not may_write_into(again, self.principal):
            return
        try:
            self.write(self.share_path, best.data, _share_tmp_prefix())
        except OSError as exc:
            raise StepFailed("share-unwritable", str(exc)) from exc
        self.log(f"KRB-SYNC-REPUBLISHED: {self.user}: {best.path}",
                 ACTION="republished", USER=self.user, FILE=best.path)

    def _ensure_share_dir(self) -> None:
        """The home must be a directory on NFS; SHARE_DIR in it is created 0700 when
        missing and must be this user's own real directory: a link there is refused, a
        wider mode is narrowed."""
        try:
            why = self.home_refusal(self.home)
        except OSError as exc:
            raise StepFailed("share-unreadable", f"{self.home}: {exc}") from exc
        if why is not None:
            raise StepFailed("home-not-shared", f"{self.home}: {why}")
        try:
            try:
                self.mkdir(self.share_dir, 0o700)
            except FileExistsError:
                pass
            st = self.lstat(self.share_dir)
            if not stat.S_ISDIR(st.st_mode) or st.st_uid != self.uid:
                raise StepFailed("share-dir-unusable",
                                 f"{self.share_dir}: not a directory this user owns")
            if stat.S_IMODE(st.st_mode) != 0o700:
                self.chmod(self.share_dir, 0o700)
        except OSError as exc:
            raise StepFailed("share-dir-unusable", f"{self.share_dir}: {exc}") from exc

    def _share(self, now: float) -> None:
        locals_ = self._locals()
        if best_of(locals_, self.principal, now) is None:
            return  # no live ticket here: nothing to publish, no credential for a krb5p home
        self._ensure_share_dir()
        shared = self._inspect("share-unreadable", self.share_path)
        best = best_of([*locals_, shared], self.principal, now)
        published = False
        if best is shared:
            self._sync_local(best, locals_, now, "share")
        elif best is not None and self._writes(best, [shared], now, self.share_path):
            try:
                self.write(self.share_path, best.data, _share_tmp_prefix())
            except OSError as exc:
                raise StepFailed("share-unwritable", str(exc)) from exc
            published = True
            self.log(f"KRB-SYNC-PUBLISHED: {self.user}: {best.path}",
                     ACTION="published", USER=self.user, FILE=best.path)
            self._republish_if_overtaken(best, now)
        if not published and shared.state == OK and shared.tgt is not None \
                and shared.tgt.endtime < now - int(self.s["margin"]):
            try:
                self.remove(self.share_path)
            except OSError:
                pass
        if self.s["sweep"]:
            for path in stale_temp_files(self.share_dir, SHARE_TMP_RE, now,
                                         listdir=self.listdir, lstat=self.lstat):
                try:
                    self.remove(path)
                except OSError:
                    continue
                self.log(f"KRB-SYNC-SWEPT-STALE-SHARE-TMP: removed {path}",
                         ACTION="swept-stale-share-tmp", USER=self.user, FILE=path)


def user_step(settings: dict, *, share: bool, now: Callable[[], float] | None = None,
              getuid=os.getuid, getpwuid=pwd.getpwuid, read_owned=ccache.read_owned_bytes,
              parse=ccache.parse, write=atomic_write, remove=os.unlink, listdir=os.listdir,
              lstat=os.lstat, mkdir=os.mkdir, chmod=os.chmod, home_refusal=home_refusal,
              log=None, err=lambda line: sys.stderr.write(line + "\n")) -> int:
    """Runs as the target user, so every file it writes is owned correctly by construction
    and nothing needs a chown. It never names another user's file: every path it builds
    carries its own uid or lies in its own home, which is the passwd entry's (NSS), never
    the environment's."""
    uid = getuid()
    try:
        entry = getpwuid(uid)
    except KeyError:
        return EXIT_NO_USER
    if not settings["realm"]:
        return EXIT_NO_USER
    step = UserStep(settings, uid, entry.pw_name, entry.pw_dir, now=now or time.time,
                    read_owned=read_owned, parse=parse, write=write, remove=remove,
                    listdir=listdir, lstat=lstat, mkdir=mkdir, chmod=chmod,
                    home_refusal=home_refusal, log=log or _default_log)
    try:
        step.run(share and bool(settings["share"]))
    except StepFailed as exc:
        err(f"{exc.tag}: {exc.reason}")
        return EXIT_IO_FAILED
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="the ticket sync's user step")
    parser.add_argument("--settings", default=SETTINGS_FILE)
    parser.add_argument("--share", action="store_true")
    args = parser.parse_args(argv)
    syslog_journal(IDENT, facility=syslog.LOG_DAEMON)
    try:
        settings = load_settings(args.settings, SCHEMA)
    except SettingsError:
        return EXIT_NO_USER
    return user_step(settings, share=args.share)


if __name__ == "__main__":
    sys.exit(main())
