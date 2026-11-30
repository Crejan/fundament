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

from .errors import RequestError, Unanswered
from .logfmt import fields
from .model import OWNER_RE, UserRecord

log = logging.getLogger("fundament-booking")


def _run(argv: list[str], timeout: int = 10) -> str | None:
    """stdout of a local lookup, or None if it was not answered. "" is an
    answer. Never raises: one account that does not resolve must not take the
    whole table down."""
    try:
        done = subprocess.run(argv, capture_output=True, text=True,
                              timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


# What NSS has no place for comes over SSSD's InfoPipe (the realm client admits
# the service's account there): the address, and whether the account is disabled.
# dbus-send rather than a D-Bus binding: the service already shells out for every
# other local lookup.
_IFP_ATTR_RE = re.compile(
    r'string\s+"(\w+)"\s+variant\s+array\s+\[\s+string\s+"([^"]*)"')


def sssd_attrs(name: str) -> dict[str, str] | None:
    """A member's InfoPipe attributes, or None if they were not answered."""
    out = _run(["dbus-send", "--system", "--print-reply",
                "--dest=org.freedesktop.sssd.infopipe",
                "/org/freedesktop/sssd/infopipe",
                "org.freedesktop.sssd.infopipe.GetUserAttr",
                f"string:{name}", "array:string:mail,nsAccountLock"])
    return None if out is None else dict(_IFP_ATTR_RE.findall(out))


def disabled(attrs: dict[str, str] | None) -> bool:
    """Whether the directory says the account is disabled. A disabled account
    keeps its group and its keys there, and neither NSS nor the key lookup
    mentions the lock."""
    return (attrs or {}).get("nsAccountLock", "").upper() == "TRUE"


def _sssd_record(name: str, attrs: dict[str, str] | None) -> UserRecord | None:
    """What SSSD says about one member, or None if any of it was not answered.
    A user SSSD does not know and an SSSD that does not answer exit alike, so
    None says nothing about the member by itself."""
    if attrs is None:
        return None
    passwd = (_run(["getent", "-s", "sss", "passwd", name]) or "").strip().split(":")
    if len(passwd) < 6 or not passwd[2].isdigit():
        return None
    keys = _run(["sss_ssh_authorizedkeys", name])
    if keys is None:
        return None
    return UserRecord(
        uid=int(passwd[2]), gid=int(passwd[3] or 0), gecos=passwd[4],
        email=attrs.get("mail", ""),
        pubkeys=[] if disabled(attrs) else
        [k.strip() for k in keys.splitlines() if k.strip()])


def sssd_members(group: str) -> set[str]:
    """Who is in the group, as SSSD names them.

    The group's line is the answer, also when it names nobody. Without a line
    nothing was answered - getent exits alike for a group that is gone and for an
    SSSD that is silent, starting or offline - and Unanswered is raised. `-s sss`:
    a local group of the same name must not answer for the directory.
    """
    line = (_run(["getent", "-s", "sss", "group", group]) or "").strip().split(":")
    if len(line) != 4 or line[0] != group:
        raise Unanswered(f"SSSD names no group {group}: it is silent, starting, "
                         "offline, or the group is gone")
    return {m for m in (m.strip() for m in line[3].split(",")) if OWNER_RE.match(m)}


def sssd_records(members: dict[str, dict[str, str] | None], uid_floor: int,
                 known: dict[str, UserRecord]) -> dict[str, UserRecord]:
    """The account table read live from IPA through SSSD, on a host joined to it,
    from the members' names and attributes.

    Same shape and same source as the table `directory` renders - the allowlist
    group's members, each with uid/gid/gecos, their IPA SSH keys and their mail -
    but read at the moment it is used, so a key rotated in IPA reaches a node
    without waiting for a deploy to ship a new file. It goes through SSSD rather
    than LDAP because the service runs unprivileged and has no keytab, and
    because SSSD is already the host's IPA client: `sss_ssh_authorizedkeys` is
    the very command sshd here authorises these users with, so the node is
    projected from exactly what the bastion itself trusts. SSSD's cache also
    keeps this answerable while IPA is briefly unreachable.

    A member who cannot be read is out while SSSD answers for another: he may be
    deleted or disabled, and somebody kept who should be gone is worse than
    somebody who waits for the next reading. Only where SSSD answers for nobody
    is the failure SSSD's and not his: Unanswered, or, where it stopped on the
    way, what `known` has of those it did not get to.

    An account without a key is skipped: it could not log in anyway, and the
    directory-side projection drops it for the same reason.
    """
    found = {name: _sssd_record(name, attrs) for name, attrs in members.items()}
    unread = [name for name, record in found.items() if record is None]
    read = [name for name, record in found.items() if record is not None]
    if unread and not read:
        raise Unanswered("SSSD answers for no member of the group")
    if unread:
        # Asked after the failures, so it answers for now and not for before them.
        answers = _sssd_record(read[-1], sssd_attrs(read[-1])) is not None
        for name in unread:
            found[name] = (_sssd_record(name, sssd_attrs(name)) if answers
                           else known.get(name))
        log.warning(fields(event="users-unread", users=",".join(unread),
                            note="retried" if answers else "SSSD stopped answering"))
    return {name: record for name, record in found.items()
            if record and record.pubkeys and record.uid >= uid_floor}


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


# The account table, filled by the service and changed IN PLACE
# (service.take_users: never rebound, never cleared) - both frontends hold a
# reference to this exact dict. It is the authority; NSS/SSSD is only the
# fallback for an account the table does not carry yet (a fresh onboard before
# the next deploy). On a DR host outside the lab there is no NSS to fall back
# to, and the table is the whole truth. It changes under readers, so whoever
# iterates it holds the state lock or iterates a copy.
USERS: dict[str, UserRecord] = {}

_PW_TTL = 300.0
_PW_MISS_TTL = 15.0
_PW_CACHE: dict[int, tuple[str, float, float]] = {}


def username_for(uid: int) -> str:
    """uid -> name: the table first, then NSS - cached, because handlers run
    under the state lock and an SSSD stall must not hold it."""
    for name, record in USERS.copy().items():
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


