"""identity.yml and persons.yml, and the identity blocks of catalogue entries."""

from __future__ import annotations

import re
from typing import Any

from ._check import NAME, Check
from ._parse import named, pointers_of, table
from .derived import ssh_service
from .entities import (
    ACCESS_ALL,
    ACCOUNT_AUTH,
    ACCOUNT_KINDS,
    COMMAND_AT,
    FIRST_ID,
    GROUP_TIERS,
    RESERVED_GROUPS,
    RESERVED_LOGINS,
    Account,
    CommandAccount,
    Grant,
    Group,
    Identity,
    Person,
    Realm,
    Ref,
    Site,
)
from .people import account_hosts, active_grants, command_blocks, grant_blocks

_DURATION = re.compile(r"^\d+[smhdw]$")
_KEY = re.compile(r"^(ssh-(ed25519|rsa)|ecdsa-sha2-nistp(256|384|521)|sk-[a-z0-9@.-]+) \S+")
_LOGIN = re.compile(r"^[a-z_][a-z0-9_-]*$")
# Mechanism defaults of the directory's global configuration.
AUTH_TYPES = ("password", "passkey")
DEFAULT_SHELL = "/bin/bash"
ACCOUNT_SHELL = "/sbin/nologin"
CERT_PROFILE_KEYS = ("id", "description", "display_name", "eku", "acl", "requires_group")


def grants_of(c: Check, raw: Any, where: str, origin: str | None = None) -> dict[str, Grant]:
    out: dict[str, Grant] = {}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        c.add(f"{where} grants: a mapping of name to {{description, group | account, "
              "commands, ...}}")
        return out
    for name, spec in raw.items():
        here = f"{where} grant {name}"
        if not named(c, name, here) or not c.mapping(
                spec, here, ("description", "commands"),
                ("group", "account", "runas", "options", "hosts")):
            continue
        if ("group" in spec) == ("account" in spec):
            c.add(f"{here}: names a group or an account, one of them")
            continue
        commands = c.names(spec, "commands", here)
        for cmd in commands:
            if not cmd.startswith("/"):
                c.add(f"{here}: command {cmd} is not an absolute path")
        hosts = spec.get("hosts", ACCESS_ALL)
        out[name] = Grant(
            name=name, description=str(spec["description"]),
            group=c.text(spec, "group", here, default=None, pattern=NAME),
            account=c.text(spec, "account", here, default=None, pattern=NAME),
            commands=commands, runas=c.text(spec, "runas", here, default="root"),
            options=c.names(spec, "options", here),
            hosts=None if hosts == ACCESS_ALL else c.names(spec, "hosts", here),
            origin=origin)
    return out


def command_accounts_of(c: Check, raw: Any, where: str, origin: str
                        ) -> dict[str, CommandAccount]:
    out: dict[str, CommandAccount] = {}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        c.add(f"{where} command_accounts: a mapping of name to {{command, from, expiry_days, "
              "at}}")
        return out
    for name, spec in raw.items():
        here = f"{where} command account {name}"
        if not (isinstance(name, str) and _LOGIN.match(name)):
            c.add(f"{here}: not a valid account name")
            continue
        if not c.mapping(spec, here, ("command", "from", "expiry_days", "at")):
            continue
        source = spec["from"]
        if isinstance(source, str):
            ref = Ref("group", source)
        elif isinstance(source, dict) and set(source) == {"type"}:
            ref = Ref("type", str(source["type"]))
        else:
            c.add(f"{here}: from is a source group or {{type: <service type>}}")
            continue
        command = c.text(spec, "command", here) or ""
        if command and not command.startswith("/"):
            c.add(f"{here}: command {command} is not an absolute path")
        days = c.integer(spec, "expiry_days", here, low=1)
        at = c.text(spec, "at", here, choices=COMMAND_AT)
        if days and at:
            out[name] = CommandAccount(name, command, ref, days, at, origin)
    return out


def _realm(c: Check, raw: Any) -> Realm | None:
    where = "identity.yml realm"
    if raw is None or not c.mapping(raw, where, ("ticket",), (
            "reauth_after", "auth_types", "default_shell", "cert_profiles")):
        return None
    ticket = raw["ticket"]
    if not c.mapping(ticket, f"{where} ticket", ("max_life", "max_renew")):
        return None
    durations = {}
    for key, data in (("max_life", ticket), ("max_renew", ticket), ("reauth_after", raw)):
        value = data.get(key)
        if value is not None and not (isinstance(value, str) and _DURATION.match(value)):
            c.add(f"{where}: {key} {value!r} is a duration like 18h or 7d")
        durations[key] = str(value) if value is not None else None
    profiles = {}
    for name, spec in table(c, raw, "cert_profiles", where):
        here = f"{where} cert profile {name}"
        if named(c, name, here) and c.mapping(spec, here, CERT_PROFILE_KEYS[:2],
                                               CERT_PROFILE_KEYS[2:]):
            profiles[name] = dict(spec)
    return Realm(
        max_life=durations["max_life"], max_renew=durations["max_renew"],
        reauth_after=durations["reauth_after"],
        auth_types=c.names(raw, "auth_types", where) if "auth_types" in raw else AUTH_TYPES,
        default_shell=c.text(raw, "default_shell", where, default=DEFAULT_SHELL),
        cert_profiles=profiles)


def _accounts(c: Check, data: dict) -> dict[str, Account]:
    out: dict[str, Account] = {}
    for name, spec in table(c, data, "accounts", "identity.yml"):
        where = f"account {name}"
        if not named(c, name, where) or not c.mapping(spec, where, ("kind",), (
                "description", "display", "auth", "groups", "rbac_role", "shell", "pubkey",
                "pubkeys_from_group", "home", "unattended", "secrets")):
            continue
        kind = c.text(spec, "kind", where, choices=ACCOUNT_KINDS)
        auth = spec.get("auth", [])
        auth = c.names({"auth": [auth] if isinstance(auth, str) else auth}, "auth", where)
        bad = [a for a in auth if a not in ACCOUNT_AUTH]
        if bad:
            c.add(f"{where}: auth {', '.join(bad)} not one of {', '.join(sorted(ACCOUNT_AUTH))}")
        if spec.get("pubkey") and spec.get("pubkeys_from_group"):
            c.add(f"{where}: pubkey or pubkeys_from_group, not both")
        if kind:
            out[name] = Account(
                name=name, kind=kind, description=c.text(spec, "description", where,
                                                          default=""),
                display=c.text(spec, "display", where, default=None), auth=auth,
                groups=c.names(spec, "groups", where),
                rbac_role=c.text(spec, "rbac_role", where, default=None),
                shell=c.text(spec, "shell", where, default=ACCOUNT_SHELL),
                pubkey=c.text(spec, "pubkey", where, default=None),
                pubkeys_from_group=c.text(spec, "pubkeys_from_group", where, default=None),
                home=c.flag(spec, "home", where), unattended=c.flag(spec, "unattended", where),
                secrets=pointers_of(c, spec.get("secrets"), where))
    return out


def identity_of(c: Check, data: Any) -> Identity:
    groups: dict[str, Group] = {}
    access: dict[str, tuple[str, ...]] = {}
    if data is None:
        return Identity(groups, access)
    if not c.mapping(data, "identity.yml", (), ("realm", "groups", "access", "grants",
                                                 "accounts")):
        return Identity(groups, access)
    for name, raw in table(c, data, "groups", "identity.yml"):
        where = f"identity group {name}"
        if named(c, name, where) and c.mapping(raw, where, ("tier",),
                                                ("description", "watch", "gid")):
            tier = c.text(raw, "tier", where, choices=GROUP_TIERS)
            if tier:
                groups[name] = Group(name, tier, c.text(raw, "description", where, default=""),
                                     c.flag(raw, "watch", where),
                                     c.integer(raw, "gid", where, default=None, low=1))
    for cls, names in table(c, data, "access", "identity.yml"):
        access[cls] = c.names({"groups": names}, "groups", f"identity access {cls}")
    return Identity(groups, access, _realm(c, data.get("realm")),
                    grants_of(c, data.get("grants"), "identity.yml"), _accounts(c, data))


def persons_of(c: Check, data: Any) -> dict[str, Person]:
    out: dict[str, Person] = {}
    for login, raw in table(c, {"persons": data}, "persons", "persons.yml"):
        where = f"person {login}"
        if not (isinstance(login, str) and _LOGIN.match(login)):
            c.add(f"{where}: not a valid login")
            continue
        if not c.mapping(raw, where, ("name",), ("mail", "uid", "keys", "root", "groups",
                                                 "enabled", "secrets")):
            continue
        keys = c.names(raw, "keys", where)
        for key in keys:
            if not _KEY.match(key):
                c.add(f"{where}: {key[:24]!r}... is not an SSH public key line")
        out[login] = Person(
            login=login, name=str(raw["name"]), mail=c.text(raw, "mail", where, default=None),
            uid=c.integer(raw, "uid", where, default=None, low=FIRST_ID),
            keys=keys, root=c.flag(raw, "root", where),
            groups=c.names(raw, "groups", where) if "groups" in raw else None,
            enabled=c.flag(raw, "enabled", where, default=True),
            secrets=pointers_of(c, raw.get("secrets"), where))
    return out


def check_identity(site: Site, directory: bool) -> list[str]:
    """References, tiers, the backend's rules for persons, catalogue contributions."""
    problems: list[str] = []
    ident = site.identity
    cat = site.catalogue
    groups = ident.groups
    for cls, names in ident.access.items():
        if cls != ACCESS_ALL and cls not in cat.classes:
            problems.append(f"identity access {cls}: class {cls} is not in the catalogue")
        for group in names:
            if group not in groups:
                problems.append(f"identity access {cls}: no identity group {group}")
            elif groups[group].tier != "role":
                problems.append(f"identity access {cls}: {group} is a {groups[group].tier} "
                                "group; only role groups decide where someone logs in")
    if directory and ident.realm is None:
        problems.append("identity.yml: a site with a directory states realm: {ticket: "
                        "{max_life, max_renew}}")
    for profile in (ident.realm.cert_profiles.values() if ident.realm else ()):
        need = profile.get("requires_group")
        if need is not None and need not in groups:
            problems.append(f"identity.yml realm cert profile {profile.get('id')}: no group "
                            f"{need}")
    for grant in active_grants(site).values():
        where = f"grant {grant.name}"
        if grant.group is not None and grant.group not in groups:
            problems.append(f"{where}: no identity group {grant.group}")
        if grant.account is not None and grant.account not in ident.accounts:
            problems.append(f"{where}: no account {grant.account}")
        for cls in grant.hosts or ():
            if cls not in cat.classes:
                problems.append(f"{where}: class {cls} is not in the catalogue")
    for acct in ident.accounts.values():
        where = f"account {acct.name}"
        if acct.name in groups:
            problems.append(f"{where}: named like a group")
        if acct.name in site.persons:
            problems.append(f"{where}: named like a person")
        for group in (*acct.groups, *((acct.pubkeys_from_group,) if acct.pubkeys_from_group
                                      else ())):
            if group not in groups:
                problems.append(f"{where}: no identity group {group}")
    for person in site.persons.values():
        where = f"person {person.login}"
        if directory:
            if person.groups is not None:
                problems.append(f"{where}: groups are the directory's on a site with one; "
                                "drop them")
            continue
        if person.groups is None:
            problems.append(f"{where}: a site without a directory states the person's groups")
            continue
        if person.uid is None:
            problems.append(f"{where}: a local user needs a uid")
        for group in person.groups:
            if group not in groups:
                problems.append(f"{where}: no identity group {group}")
            elif groups[group].gid is None:
                problems.append(f"{where}: group {group} needs a gid for local users")
    uids: dict[int, str] = {}
    for person in site.persons.values():
        if person.uid is not None:
            other = uids.setdefault(person.uid, person.login)
            if other != person.login:
                problems.append(f"person {person.login}: uid {person.uid} is {other}'s already")
    contributed: dict[str, str] = {}
    for entry, grants in grant_blocks(site):
        for name in sorted(grants):
            other = contributed.setdefault(name, entry)
            if other != entry:
                problems.append(f"grant {name}: contributed by {entry} and {other}")
        for name in sorted(set(grants) & set(ident.grants)):
            problems.append(f"grant {name}: {entry} contributes it; the site names its own "
                            "otherwise")
    commanded: dict[str, str] = {}
    for entry, accounts in command_blocks(site):
        for name in sorted(accounts):
            other = commanded.setdefault(name, entry)
            if other != entry:
                problems.append(f"command account {name}: declared by {entry} and {other}")
    for kind, names in (("person", site.persons), ("account", ident.accounts)):
        for name in sorted(set(names) & RESERVED_LOGINS):
            problems.append(f"{kind} {name}: {name} is a system account the product relies on")
    for entry, accounts in command_blocks(site):
        for name in sorted(set(accounts) & RESERVED_LOGINS):
            problems.append(f"{entry} command account {name}: {name} is a system account the "
                            "product relies on")
    for name in sorted(set(ident.accounts) & set(commanded)):
        problems.append(f"account {name}: named like the command account of {commanded[name]}")
    for name in sorted(set(site.persons) & set(commanded)):
        problems.append(f"person {name}: named like the command account of {commanded[name]}")
    for name in sorted(set(groups) & RESERVED_GROUPS):
        problems.append(f"identity group {name}: {name} is a system group the product relies "
                        "on")
    if not directory:
        for group in groups.values():
            if group.gid is not None and group.gid < FIRST_ID:
                problems.append(f"identity group {group.name}: gid {group.gid} is below "
                                f"{FIRST_ID}, where the distribution's system groups live")
    gids: dict[int, str] = {}
    for group in groups.values():
        if group.gid is not None:
            other = gids.setdefault(group.gid, group.name)
            if other != group.name:
                problems.append(f"identity group {group.name}: gid {group.gid} is {other}'s "
                                "already")
    for entry, accounts in command_blocks(site):
        for acct in accounts.values():
            where = f"{entry} command account {acct.name}"
            for host in account_hosts(site, entry, acct):
                if ssh_service(site, host) is None:
                    problems.append(f"{where}: {host} provides no service with an ssh "
                                    "endpoint for its callers to reach")
            if acct.source.kind == "group" and acct.source.name not in site.groups:
                problems.append(f"{where}: from {acct.source.name} is no source group")
            if acct.source.kind == "type" and acct.source.name not in cat.service_types:
                problems.append(f"{where}: from type {acct.source.name} is not in the "
                                "catalogue")
    return problems
