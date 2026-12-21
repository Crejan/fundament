"""A person's Mac backed up at the site's off-site provider: what the site states once (the
provider block `person_backups`), what a person's row says (`mac_backup`), and the object of
the person's site bundle that carries the target to their machine (doc/model/storage.md). A
zfs-host provider derives the account from the login; an sftp-box provider names its accounts
itself, so the person's row states it.

The repository's password is made on the Mac and the bound key by its pledge: nothing here
derives a key or a password, so the site's store holds none for it, and no repository row is
made for a person (a row would derive a key and a password nothing reads).
"""

from __future__ import annotations

import re
from typing import Any

from fundament_secrets.generators import ssh_line, ssh_public_key

from ._check import OFFSITE_LOGIN, OFFSITE_LOGIN_RULE, Check
from .entities import APPROVAL_KEY_TYPES, Person, Site

BLOCK = "person_backups"
ZFS_HOST, SFTP_BOX = "zfs-host", "sftp-box"
SHARED = ("path", "host_key", "fresh_within_hours", "stale_after_hours")
# What only a zfs-host block states; an sftp-box block refuses each, for the reason given.
ZFS_ONLY = {
    "account": "is the person's own at an sftp-box, whose provider names its accounts: state it "
               "in the person's row, `mac_backup: {account}`",
    "quota": "is refused at an sftp-box: a box has no quota per account, so a value would be one "
             "nothing enforces",
}
# One port per provider: the Mac reaches the host the hosts reach, so a second place would drift.
PORT_REASON = "is the provider's own `port` (22 where it states none); the block states none"
MAX_HOURS = 8760  # a year
DEFAULT_PORT = 22
_PLACEHOLDER = re.compile(r"\{[^{}]*\}")
_SEGMENT = re.compile(r"[A-Za-z0-9._-]+")


def _template(text: str, what: str) -> str | None:
    """Why `text` is no template of the login alone; None where it is one."""
    stripped = _PLACEHOLDER.sub(lambda m: "" if m.group(0) == "{login}" else "{}", text)
    if "{" in stripped or "}" in stripped:
        return f"{what} {text!r} names no placeholder but {{login}}"
    return None


def _fill(text: str, login: str) -> str:
    return text.replace("{login}", login)


def provider(site: Site) -> tuple[str, dict[str, Any]] | None:
    """The one provider whose block states a person's Mac backup, with its block; None where
    the site delivers none. More than one is refused at load (`problems`)."""
    found = [(n, s) for n, s in sorted(site.info.providers.items())
             if s.get("type") == "offsite-backup" and s.get(BLOCK) is not None]
    return found[0] if found else None


def account_of(spec: dict[str, Any], person: Person | None, login: str) -> str | None:
    """The person's account at the provider `spec`, which states `person_backups`: the block's
    template filled with the login at a zfs-host, the row's `account` at an sftp-box (None while
    the row states none, or where the row is gone: the login does not derive it there)."""
    if spec["kind"] == ZFS_HOST:
        return _fill(spec[BLOCK]["account"], login)
    return person.mac_backup.account if person and person.mac_backup else None


def path_of(block: dict[str, Any], login: str) -> str:
    return _fill(block["path"], login)


def block_problems(where: str, spec: dict[str, Any]) -> list[str]:
    """The provider block's form: its keys, the two templates, the key line and the hours."""
    raw = spec.get(BLOCK)
    if raw is None:
        return []
    here = f"{where} {BLOCK}"
    c = Check()
    kind = spec.get("kind")
    if kind not in (ZFS_HOST, SFTP_BOX):
        c.add(f"{here}: only a zfs-host or an sftp-box provider holds an account per person")
        return c.problems
    if isinstance(raw, dict) and "port" in raw:
        c.add(f"{here}: port {PORT_REASON}")
        raw = {k: v for k, v in raw.items() if k != "port"}
    if kind == SFTP_BOX and isinstance(raw, dict):
        for key in sorted(set(raw) & set(ZFS_ONLY)):
            c.add(f"{here}: {key} {ZFS_ONLY[key]}")
        raw = {k: v for k, v in raw.items() if k not in ZFS_ONLY}
    required, optional = (SHARED, ()) if kind == SFTP_BOX else (
        ("account", *SHARED), ("quota",))
    if not c.mapping(raw, here, required, optional):
        return c.problems
    for key in ("account", "path"):
        text = c.text(raw, key, here) if key in raw else None  # a missing one is refused above
        if text and (why := _template(text, key)):
            c.add(f"{here}: {why}")
    account = raw.get("account")
    if isinstance(account, str) and "{login}" not in account:
        c.add(f"{here}: account {account!r} has no {{login}}; one account per person is keyed by "
              "the login")
    if isinstance(account, str) and not OFFSITE_LOGIN.fullmatch(_fill(account, "a")):
        c.add(f"{here}: account {account!r} is no login name "
              f"({OFFSITE_LOGIN_RULE}) with a login in it")
    path = raw.get("path")
    if isinstance(path, str) and path:
        segments = _fill(path, "a").split("/")
        if path.startswith("/") or any(not _SEGMENT.fullmatch(s) or s in (".", "..")
                                       for s in segments):
            c.add(f"{here}: path {path!r} is relative, `/`-separated, with no empty segment, no "
                  "`.` and no `..`")
    host_key = c.text(raw, "host_key", here)
    if host_key is not None:
        key = ssh_public_key(host_key)
        if key is None or ssh_line(key).split()[0] not in APPROVAL_KEY_TYPES:
            c.add(f"{here}: host_key is a key line (a known_hosts line serves: its host field "
                  f"is dropped) of {' or '.join(APPROVAL_KEY_TYPES)}")
    fresh = c.integer(raw, "fresh_within_hours", here, low=1, high=MAX_HOURS)
    stale = c.integer(raw, "stale_after_hours", here, low=1, high=MAX_HOURS)
    if fresh is not None and stale is not None and stale <= fresh:
        c.add(f"{here}: stale_after_hours {stale} is not above fresh_within_hours {fresh}")
    c.text(raw, "quota", here, default=None)
    return c.problems


def problems(site: Site) -> list[str]:
    """What breaks a delivery: two providers that each state one, a person's row without a
    provider that does, and a row that disagrees with the kind of the provider."""
    named = [n for n, s in sorted(site.info.providers.items())
             if s.get("type") == "offsite-backup" and s.get(BLOCK) is not None]
    out = []
    if len(named) > 1:
        out.append(f"providers {', '.join(named)} each state {BLOCK}; a person's bundle names "
                   "one target")
    found = provider(site)
    held: dict[str, str] = {}
    for login, person in sorted(site.persons.items()):
        if person.mac_backup is None:
            continue
        where = f"person {login} mac_backup"
        if found is None:
            out.append(f"{where}: no offsite-backup provider of site.yml states {BLOCK}")
            continue
        spec = found[1]
        account = person.mac_backup.account
        if spec["kind"] == ZFS_HOST:
            if account is not None:
                out.append(f"{where}: account is the provider's template of the login at a "
                           "zfs-host; state none in the row")
            elif isinstance(template := spec[BLOCK].get("account"), str) \
                    and not OFFSITE_LOGIN.fullmatch(_fill(template, login)):
                out.append(f"{where}: the account {_fill(template, login)!r} is no login name "
                           f"({OFFSITE_LOGIN_RULE})")
            continue
        if account is not None:
            if account == spec.get("account"):
                out.append(f"{where}: account {account!r} is the provider's own `account`, "
                           "which sees every sub-account's directory")
            elif account in held:
                out.append(f"{where}: account {account!r} is {held[account]}'s too")
            held.setdefault(account, login)
        if _states_offsite_quota(site, person):
            out.append(f"{where}: quotas.offsite (the person's or their profile's) is refused "
                       "at an sftp-box: it has no quota per account")
    return out


def _states_offsite_quota(site: Site, person: Person) -> bool:
    profile = site.people.profiles.get(person.profile or site.people.default_profile)
    return bool(person.quotas.get("offsite") or (profile and profile.quotas.get("offsite")))


def target(site: Site, person: Person) -> dict[str, Any] | None:
    """The `backup` object of the person's bundle, in the formats' order, without the check
    against the site's anchors (the bundle's writer makes it); None where the site states no
    backup for them or, at an sftp-box, their row names no account yet. The host key is one
    bare key line."""
    found = provider(site)
    if found is None or person.mac_backup is None:
        return None
    spec = found[1]
    block = spec[BLOCK]
    account = account_of(spec, person, person.login)
    if account is None:
        return None
    key = ssh_public_key(block["host_key"])
    assert key is not None  # the load refused anything else
    return {"host": spec["host"], "port": spec.get("port", DEFAULT_PORT),
            "user": account, "path": path_of(block, person.login),
            "host_key": ssh_line(key), "fresh_within_hours": block["fresh_within_hours"],
            "stale_after_hours": block["stale_after_hours"]}


def default_quota(site: Site) -> str | None:
    """The quota of an account at the provider where neither the person's row nor their
    profile states one."""
    found = provider(site)
    return found[1][BLOCK].get("quota") if found else None


def mac_backup_findings(site: Site) -> list[str]:
    """One line per enabled person whose Mac is to be backed up and who lacks what the account
    needs: the account's name at an sftp-box, whose provider names it once it made the account,
    and the bound key's line, which the account is opened to the Mac with."""
    found = provider(site)
    out = []
    for p in sorted(site.persons.values(), key=lambda p: p.login):
        if not p.enabled or p.mac_backup is None:
            continue
        if found is not None and found[1]["kind"] == SFTP_BOX and p.mac_backup.account is None:
            out.append(f"person {p.login}: mac_backup states no account; the provider names it "
                       "when the person's sub-account is made there, and `person invite` "
                       "refuses until it is stated (doc/operate/add-person.md)")
        if p.mac_backup.key is None:
            out.append(f"person {p.login}: mac_backup states no key; `fundament person enrol` "
                       "writes it from the Mac's enrolment request, which answers an invitation "
                       "made while the row states mac_backup (doc/operate/add-person.md)")
    return out
