"""The login gate: skip the SSH password only for a user whose Kerberos ticket was minted
by a recent authentication.

Entered as root by pam_exec from the auth stack of /etc/pam.d/sshd, with PAM_USER set:

    auth [success=done default=ignore] pam_exec.so quiet <kit>/current/venv/bin/python -I -m
        fundament_host.identity.gate

Exit 0 skips the rest of the stack; anything else falls through to pam_sss, which prompts
for the directory password and acquires a ticket. The control makes a non-zero exit, a
missing kit included, only ever add a prompt: the gate can refuse a shortcut, never a login.
`-I` keeps the caller's PYTHON* variables and user site out of root's interpreter.

The gate reads the user's canonical ccache itself, the path the client's 10-ccache-path
names, in one open that follows no link and refuses a file the user does not own or
another user may write: /tmp is world-writable, and a cache someone else planted at the
predictable name is no ticket of the user's. No child is started and no stamp is parsed.

A ticket the sync's user step copied from the shared copy in the home is never one: whoever
can write the home as the user (the file server's root, a restore) could have chosen its
bytes. The sync's root pass records those contents, and a pending line while such a step
runs, in its root-only state directory; the gate refuses a cache so recorded, and an
unreadable record refuses every cache of that user (decision 58).

The time of the authentication is the ticket's authtime, which a renewal does not move. A
renewable ticket also bounds it from its renew wall: renew_till - renewable_lifetime (the
model's window); the earlier of the two counts, so a KDC that grants a longer renewable
life than the model's never makes an old authentication look recent. A stamp in the
future, any error and a missing or broken settings file decline. pam_exec points stderr at
/dev/null: what goes wrong is logged to syslog under IDENT.
"""

from __future__ import annotations

import logging
import os
import pwd
import re
import sys
import time

from ..settings import SettingsError, load_settings
from ..syslogger import syslog_journal
from .tickets import OK, digest, inspect, read_record

IDENT = "fundament-login-gate"
# In the program (decision 1): the environment here is partly the caller's.
SETTINGS_FILE = "/etc/fundament/login-gate.json"
# An empty realm never matches a krbtgt and a zero age never passes: a missing settings
# file declines every shortcut, never the other way round.
SCHEMA = {"realm": (str, ""), "max_authtime_age": (int, 0), "renewable_lifetime": (int, 0)}
# The client's ccache contract (identity_client's 10-ccache-path): FILE:/tmp/krb5cc_%{uid}.
CCACHE_DIR = "/tmp"
# The model's login rule: a PAM_USER outside it is no account this gate reads for.
LOGIN = re.compile(r"[a-z_][a-z0-9_-]{0,31}")

log = logging.getLogger(IDENT)


def login_time(tgt, renewable: int) -> float:
    """The earliest the authentication behind `tgt` can have been: its authtime, and for a
    renewable ticket its renew wall less the model's renewable lifetime."""
    times = [tgt.authtime]
    if tgt.renew_till > tgt.endtime:
        times.append(tgt.renew_till - renewable)
    return min(times)


def has_fresh_tgt(username: str, settings: dict, now: float, *, getpwnam=pwd.getpwnam,
                  read=inspect, ccache_dir: str | None = None, share_record=read_record
                  ) -> bool:
    """True only for a krbtgt of this realm, for this user's own principal, in a cache the
    user owns and nobody else may write, not copied from the share, still valid and
    authenticated less than max_authtime_age ago. Everything else, every error included,
    is false, which costs a password prompt."""
    realm = settings.get("realm")
    max_age = settings.get("max_authtime_age")
    renewable = settings.get("renewable_lifetime")
    if not isinstance(realm, str) or not realm:
        return False
    if not all(isinstance(v, int) and not isinstance(v, bool) and v > 0
               for v in (max_age, renewable)):
        return False
    if not LOGIN.fullmatch(username):
        return False
    try:
        uid = getpwnam(username).pw_uid
    except KeyError:
        return False
    path = os.path.join(ccache_dir or CCACHE_DIR, f"krb5cc_{uid}")
    try:
        found = read(path, uid, realm)
    except OSError as exc:
        log.warning("%s: %s; the password prompt stands", path, exc)
        return False
    if found.state != OK or not found.holds(f"{username}@{realm}"):
        return False
    try:
        pending, shared = share_record(uid)
    except (OSError, ValueError) as exc:
        log.warning("the share record of uid %d: %s; the password prompt stands", uid, exc)
        return False
    if pending or digest(found.data) in shared:
        log.info("%s: %s; the password prompt stands", path,
                 "a sync step with the share is running" if pending
                 else "the ticket came from the shared copy")
        return False
    tgt = found.tgt
    minted = login_time(tgt, renewable)
    # a stamp in the future is a clock that ran backwards, not a login
    if tgt.endtime <= now or tgt.authtime > now or minted > now:
        return False
    return now - minted < max_age


def main(environ=None) -> int:
    syslog_journal(IDENT)
    try:
        user = (os.environ if environ is None else environ).get("PAM_USER", "")
        settings = load_settings(SETTINGS_FILE, SCHEMA)
        fresh = bool(user) and has_fresh_tgt(user, settings, time.time())
    except SettingsError as exc:
        log.warning("%s; the password prompt stands", exc)
        fresh = False
    except Exception:  # an unforeseen failure asks for a password
        log.exception("the gate failed; the password prompt stands")
        fresh = False
    return 0 if fresh else 1


if __name__ == "__main__":
    sys.exit(main())
