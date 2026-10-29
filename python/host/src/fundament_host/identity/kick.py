"""The ticket sync's session hook: start the sync now instead of at its next tick.

Entered as root by pam_exec at the end of /etc/pam.d/common-session, with PAM_TYPE,
PAM_SERVICE and PAM_USER set:

    session optional pam_exec.so quiet type=open_session <kit>/current/venv/bin/python -I -m
        fundament_host.identity.kick

A login is when a fresh ticket appears: a password login mints one into the canonical
ccache, an `ssh -K` hop drops a delegated one at sshd's random path; without this it waits
up to a whole interval before it is renewed, copied into the canonical ccache (where it
outlives the session) and published for every other host.

It leaves a flag for a tick already running (which then reruns once more, since systemd
merges this start into that job) and asks systemd to start the unit (`--no-block`): the
sync runs off the login path. It exits 0 always: a bug here must never refuse or delay a
login. It skips the sessions that bring no ticket of their own (cron, su, sudo, runuser,
systemd's per-user manager: common-session runs for all of them) and any login whose uid
has no ccache on the host, a local service account's above all.
"""

from __future__ import annotations

import os
import pwd
import re
import stat
import sys

from ..names import SYSTEM_PATH
from ..process import run
from ..settings import load_settings
from .tickets import KICK_FLAG, SCHEMA, SETTINGS_FILE, UNIT

SYSTEMCTL = "/usr/bin/systemctl"
TIMEOUT = 5  # s; systemctl --no-block only queues a job
SKIPPED_SERVICES = frozenset({
    "cron", "su", "su-l", "sudo", "sudo-i", "runuser", "runuser-l", "systemd-user",
})


def settings(path: str = SETTINGS_FILE) -> tuple[int, str]:
    """(min_uid, ccache_dir); a missing, broken or realm-less file means kick nobody."""
    try:
        loaded = load_settings(path, SCHEMA)
    except Exception:
        return -1, ""
    if not loaded["realm"]:
        return -1, ""
    return loaded["min_uid"], loaded["ccache_dir"]


def holds_ccache(ccache_dir: str, uid: int, listdir=os.listdir) -> bool:
    """A ccache named for `uid`, canonical or sshd's delegated shape (the sync's
    CCACHE_RE). Names only: nothing in /tmp is opened."""
    name = re.compile(rf"krb5cc_{uid}(_[A-Za-z0-9]{{10}})?")
    try:
        return any(name.fullmatch(entry) for entry in listdir(ccache_dir))
    except OSError:
        return False


def should_kick(env: dict, floor: int, ccache_dir: str, getpwnam=pwd.getpwnam,
                listdir=os.listdir) -> bool:
    if floor < 0 or env.get("PAM_TYPE") != "open_session":
        return False
    if env.get("PAM_SERVICE", "") in SKIPPED_SERVICES:
        return False
    try:
        uid = getpwnam(env.get("PAM_USER", "")).pw_uid
    except (KeyError, TypeError):
        return False
    return uid >= floor and holds_ccache(ccache_dir, uid, listdir)


def leave_flag(flag: str = KICK_FLAG) -> None:
    """The flag in the unit's runtime directory, created 0700 root when missing; a link
    in place of the directory or the flag is refused, never followed."""
    directory = os.path.dirname(flag)
    try:
        os.makedirs(directory, mode=0o700, exist_ok=True)
        if not stat.S_ISDIR(os.lstat(directory).st_mode):
            return
        fd = os.open(flag, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
        os.close(fd)
    except OSError:
        pass  # the start below still covers every login outside a running tick


def kick(runner=run, flag: str = KICK_FLAG) -> None:
    leave_flag(flag)
    # pam_exec hands this process the session's environment: systemctl gets none of it.
    runner([SYSTEMCTL, "start", "--no-block", UNIT], timeout=TIMEOUT,
           env={"PATH": SYSTEM_PATH, "LC_ALL": "C"})


def main(env=None, settings_path: str = SETTINGS_FILE, runner=run, getpwnam=pwd.getpwnam,
         flag: str = KICK_FLAG, listdir=os.listdir) -> int:
    try:
        floor, ccache_dir = settings(settings_path)
        if should_kick(dict(os.environ if env is None else env), floor, ccache_dir, getpwnam,
                       listdir):
            kick(runner, flag)
    except Exception:  # a login must never fail because of this
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
