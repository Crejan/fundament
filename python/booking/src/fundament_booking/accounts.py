"""Where account facts come from: SSSD on an IPA-joined host, the shipped
table otherwise, and NSS for a uid the table does not carry.

Kept apart from model.py deliberately: the models describe what an account IS,
this module goes and finds one. Everything here can fail on a stalled lookup,
and none of it may take the table down when it does.
"""

from __future__ import annotations

import logging
import pwd
import re
import subprocess
import time
import tomllib

from .errors import RequestError
from .model import OWNER_RE, UserRecord

log = logging.getLogger("fundament-booking")


def _run(argv: list[str], timeout: int = 10) -> str:
    """stdout of a local lookup, or "" if it fails. Never raises: one account
    that does not resolve must not take the whole table down."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True,
                              timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


# The address is the one field NSS has no place for, so it comes over SSSD's
# InfoPipe (the realm client enables it). dbus-send rather than a D-Bus
# binding: the service already shells out for every other local lookup, and an
# address it cannot read only costs Zulip addressing, which has its own
# fallbacks - so anything unparseable is simply no address.
_IFP_MAIL_RE = re.compile(r'string\s+"mail".*?string\s+"([^"]+)"', re.S)


def _sssd_mail(name: str) -> str:
    out = _run(["dbus-send", "--system", "--print-reply",
                "--dest=org.freedesktop.sssd.infopipe",
                "/org/freedesktop/sssd/infopipe",
                "org.freedesktop.sssd.infopipe.GetUserAttr",
                f"string:{name}", "array:string:mail"])
    found = _IFP_MAIL_RE.search(out)
    return found.group(1) if found else ""


def load_users_from_sssd(group: str, uid_floor: int = 0) -> dict[str, UserRecord]:
    """The account table read live from IPA through SSSD, on a host joined to it.

    Same shape and same source as the table `directory` renders - the allowlist
    group's members, each with uid/gid/gecos, their IPA SSH keys and their mail -
    but read at the moment it is used, so a key rotated in IPA reaches a node
    without waiting for a deploy to ship a new file. It goes through SSSD rather
    than LDAP because the service runs unprivileged and has no keytab, and
    because SSSD is already the host's IPA client: `sss_ssh_authorizedkeys` is
    the very command sshd here authorises these users with, so the node is
    projected from exactly what the bastion itself trusts. SSSD's cache also
    keeps this answerable while IPA is briefly unreachable.

    An account without a key is skipped: it could not log in anyway, and the
    directory-side projection drops it for the same reason.
    """
    members = ""
    for line in _run(["getent", "group", group]).splitlines():
        parts = line.split(":")
        if len(parts) >= 4 and parts[0] == group:
            members = parts[3]
            break
    users: dict[str, UserRecord] = {}
    for name in sorted({m.strip() for m in members.split(",") if m.strip()}):
        if not OWNER_RE.match(name):
            continue
        passwd = _run(["getent", "passwd", name]).strip().split(":")
        if len(passwd) < 6 or not passwd[2].isdigit():
            continue
        uid, gid = int(passwd[2]), int(passwd[3] or 0)
        if uid < uid_floor:
            continue
        keys = [k.strip() for k in
                _run(["sss_ssh_authorizedkeys", name]).splitlines() if k.strip()]
        if not keys:
            continue
        users[name] = UserRecord(uid=uid, gid=gid, gecos=passwd[4],
                                 email=_sssd_mail(name), pubkeys=keys)
    return users


def load_users(path: str) -> dict[str, UserRecord]:
    """users.toml: one table per account. Missing file = empty table (the
    NSS fallback carries the host until the first deploy renders it)."""
    try:
        with open(path, "rb") as fh:
            data = tomllib.load(fh)
    except FileNotFoundError:
        return {}
    users, seen_uids = {}, {}
    for name, record in data.items():
        if not (isinstance(record, dict) and OWNER_RE.match(name)):
            continue
        rec = UserRecord.model_validate(record)
        if rec.uid and rec.uid in seen_uids:
            # Two names on one uid would alias one user's socket requests onto
            # the other's bookings; refuse both rather than pick wrong.
            raise RequestError(f"users.toml: {name!r} and {seen_uids[rec.uid]!r} "
                               f"share uid {rec.uid}")
        if rec.uid:
            seen_uids[rec.uid] = name
        users[name] = rec
    return users


# The account table, filled by the service's main() and REPLACED IN PLACE on
# every reload (clear + update, never rebound) - both frontends hold a
# reference to this exact dict. It is the authority; NSS/SSSD is only the
# fallback for an account the table does not carry yet (a fresh onboard before
# the next deploy). On a DR host outside the lab there is no NSS to fall back
# to, and the table is the whole truth.
USERS: dict[str, UserRecord] = {}

_PW_TTL = 300.0
_PW_MISS_TTL = 15.0
_PW_CACHE: dict[int, tuple[str, float, float]] = {}


def username_for(uid: int) -> str:
    """uid -> name: the table first, then NSS - cached, because handlers run
    under the state lock and an SSSD stall must not hold it."""
    for name, record in USERS.items():
        # uid 0 in the table means "uid unknown" (a deploy that could not
        # resolve it), never root - matching it would alias root's socket
        # requests onto that account.
        if record.uid and record.uid == uid:
            return name
    hit = _PW_CACHE.get(uid)
    if hit and time.monotonic() - hit[1] < hit[2]:
        return hit[0]
    try:
        name = pwd.getpwuid(uid).pw_name
        ttl = _PW_TTL
    except KeyError:
        name = f"uid{uid}"
        ttl = _PW_MISS_TTL
    _PW_CACHE[uid] = (name, time.monotonic(), ttl)
    return name


def uid_for(user: str) -> int:
    """name -> uid for the bot: the table first, then NSS. 0 = unknown."""
    record = USERS.get(user)
    if record is not None and record.uid:
        return record.uid
    try:
        return pwd.getpwnam(user).pw_uid
    except KeyError:
        return 0


