"""identity.yml and persons.yml, and the identity blocks of catalogue entries."""

from __future__ import annotations

import datetime
import posixpath
import re
from typing import Any

from fundament_secrets.generators import ssh_line, ssh_public_key

from ._check import LOGIN, LOGIN_RULE, NAME, Check, ref_entity
from ._parse import named, pointers_of, table
from .approvals import APPROVAL_BROKER
from .entities import (
    ACCESS_ALL,
    ACCOUNT_AUTH,
    ACCOUNT_KINDS,
    APPROVAL_KEY_TYPES,
    APPROVAL_PURPOSES,
    BIND_AUTH,
    BIND_KIND,
    COMMAND_AT,
    DELIVERY_EVENTS,
    DELIVERY_KEYS,
    FIRST_ID,
    GRANT_ALL,
    GROUP_TIERS,
    HBAC,
    INFRASTRUCTURE,
    KERBEROS_SEC,
    KEYTAB_AUTH,
    LOGIN_METHODS,
    RP_PROTOCOLS,
    SITE_CALLERS,
    Account,
    Certificate,
    CommandAccount,
    Delivery,
    Grant,
    Group,
    Identity,
    MacBackup,
    People,
    Person,
    PersonKey,
    PersonProfileSpec,
    Realm,
    Ref,
    RelyingParty,
    RetiredUid,
    Site,
)
from .entitlements import site_entitlements_of
from .hosted import HOSTED_LDAP, address_problems, hosted_ldap
from .params import parse_specs
from .people import (
    DEFAULT_SHELL,
    NOLOGIN,
    account_blocks,
    account_hosts,
    active_accounts,
    active_grants,
    catalogue_command_blocks,
    command_blocks,
    directory_services,
    grant_blocks,
    realm_member,
    without_directory_client,
)
from .query import (
    active_classes,
    expand_classes,
    providers,
    realm_name,
    share_clients,
    ssh_service,
)
from .system_accounts import system_accounts

_DURATION = re.compile(r"\d+[smhdw]")
# A whole authorized_keys line: type, base64 blob, an optional printable comment; a
# prefix match would admit options or a second line after the blob (decision 48).
SSH_KEY = re.compile(r"(ssh-(ed25519|rsa)|ecdsa-sha2-nistp(256|384|521)|sk-[a-z0-9@.-]+)"
                  r" [A-Za-z0-9+/]+={0,2}( [ -~]+)?")
_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# How a Defaults setting begins: its name is lowercase. A sudoers tag is not one, and
# visudo refuses the Defaults line that holds it.
_SUDO_SETTING = re.compile(r"[!\s]*[a-z]")
_SUDO_TAG_SETTINGS = {
    "NOPASSWD": "!authenticate", "PASSWD": "authenticate",
    "NOEXEC": "noexec", "EXEC": "!noexec",
    "SETENV": "setenv", "NOSETENV": "!setenv",
    "LOG_INPUT": "log_input", "NOLOG_INPUT": "!log_input",
    "LOG_OUTPUT": "log_output", "NOLOG_OUTPUT": "!log_output",
    "INTERCEPT": "intercept", "NOINTERCEPT": "!intercept",
    "FOLLOW": "sudoedit_follow", "NOFOLLOW": "!sudoedit_follow",
}
# Mechanism defaults of the directory's global configuration.
AUTH_TYPES = ("password", "passkey")
ACCOUNT_SHELL = NOLOGIN
_FQDN = re.compile(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+")
CERT_PROFILE_KEYS = ("id", "description", "eku", "display_name", "acl", "requires_group")


def login_of(c: Check, name: Any, where: str) -> bool:
    """An entity's login: a LOGIN, what useradd takes on every backend, with a slug for its
    secret refs (`ref_entity`)."""
    if not (isinstance(name, str) and LOGIN.fullmatch(name)):
        c.add(f"{where}: {name!r} is not a valid login ({LOGIN_RULE})")
        return False
    if not NAME.fullmatch(ref_entity(name)):
        c.add(f"{where}: {name!r} leaves no name for its secret refs; a login holds a letter "
              "or a digit")
        return False
    return True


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
        if GRANT_ALL in commands and len(commands) > 1:
            c.add(f"{here}: commands {GRANT_ALL} is every command; it stands alone")
        for cmd in commands:
            if cmd != GRANT_ALL and not cmd.startswith("/"):
                c.add(f"{here}: command {cmd} is not an absolute path")
        options = c.names(spec, "options", here)
        for option in options:
            if not _SUDO_SETTING.match(option):
                setting = _SUDO_TAG_SETTINGS.get(option.strip().rstrip(":"))
                instead = (f'"{setting}"' if setting else
                           "a setting (name, !name or name=value)")
                c.add(f"{here}: option {option} is no sudo Defaults setting, and visudo "
                      f"refuses the Defaults line it would render into; write {instead}")
        hosts = spec.get("hosts", ACCESS_ALL)
        out[name] = Grant(
            name=name, description=str(spec["description"]),
            group=c.text(spec, "group", here, default=None, pattern=NAME),
            account=c.text(spec, "account", here, default=None, pattern=NAME),
            commands=commands, runas=c.login(spec, "runas", here, default="root"),
            options=options,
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
        if not login_of(c, name, here):
            continue
        if not c.mapping(spec, here, ("command", "from", "expiry_days", "at"), ("grant",)):
            continue
        source = spec["from"]
        ref: Ref | None
        if source == SITE_CALLERS:
            ref = None
        elif isinstance(source, dict) and set(source) == {"type"}:
            ref = Ref("type", str(source["type"]))
        else:
            c.add(f"{here}: from is {SITE_CALLERS} (policy.yml command_callers names them) "
                  "or {type: <service type>}")
            continue
        command = c.text(spec, "command", here) or ""
        program = command.split(" ", 1)[0]
        # A kit program by name (the converge resolves it against the kit prefix, a role
        # input), or a distribution binary by its absolute path.
        if command and not (program.startswith("/") or NAME.fullmatch(program)):
            c.add(f"{here}: command {command} is neither a kit program name nor an "
                  "absolute path")
        if any(ch < " " or ch == "\x7f" for ch in command):
            c.add(f"{here}: command {command!r} holds a control character")
        days = c.integer(spec, "expiry_days", here, low=1)
        at = c.text(spec, "at", here, choices=COMMAND_AT)
        if days and at:
            out[name] = CommandAccount(name, command, ref, days, at, origin,
                                       c.text(spec, "grant", here, default=None, pattern=NAME))
    return out


def _realm(c: Check, raw: Any) -> Realm | None:
    where = "identity.yml realm"
    if raw is None or not c.mapping(raw, where, ("ticket",), (
            "reauth_after", "auth_types", "default_shell", "cert_profiles", "id_range",
            "hbac", "domain")):
        return None
    id_range = None
    if raw.get("id_range") is not None and c.mapping(raw["id_range"], f"{where} id_range",
                                                     ("first", "last")):
        first = c.integer(raw["id_range"], "first", f"{where} id_range", low=1)
        last = c.integer(raw["id_range"], "last", f"{where} id_range", low=1)
        if first and first < FIRST_ID:  # the directory's ids share every host with these
            c.add(f"{where} id_range: first {first} is below {FIRST_ID}, where the "
                  "distribution's system accounts and groups live")
        elif first and last and first > last:
            c.add(f"{where} id_range: first {first} is above last {last}")
        elif first and last:
            id_range = (first, last)
    ticket = raw["ticket"]
    if not c.mapping(ticket, f"{where} ticket", ("max_life", "max_renew")):
        return None
    durations = {}
    for key, data in (("max_life", ticket), ("max_renew", ticket), ("reauth_after", raw)):
        value = data.get(key)
        if value is not None and not (isinstance(value, str) and _DURATION.fullmatch(value)):
            c.add(f"{where}: {key} {value!r} is a duration like 18h or 7d")
        durations[key] = str(value) if value is not None else None
    profiles = {}
    for name, spec in table(c, raw, "cert_profiles", where):
        here = f"{where} cert profile {name}"
        if named(c, name, here) and c.mapping(spec, here, CERT_PROFILE_KEYS[:3],
                                               CERT_PROFILE_KEYS[3:]):
            profiles[name] = dict(spec)
    return Realm(
        max_life=durations["max_life"], max_renew=durations["max_renew"],
        reauth_after=durations["reauth_after"],
        auth_types=c.names(raw, "auth_types", where) if "auth_types" in raw else AUTH_TYPES,
        default_shell=c.text(raw, "default_shell", where, default=DEFAULT_SHELL),
        cert_profiles=profiles, id_range=id_range,
        domain=c.text(raw, "domain", where, default=None, pattern=_FQDN),
        hbac=c.text(raw, "hbac", where, default=None, choices=HBAC))


ACCOUNT_KEYS = ("description", "display", "auth", "groups", "rbac_role", "shell", "pubkey",
                "pubkeys_from_group", "home", "unattended", "uid", "known_by")


def accounts_of(c: Check, raw: Any, where: str, origin: str | None = None
                ) -> dict[str, Account]:
    """identity.yml `accounts`, or a type's or class's `accounts` block (`origin`)."""
    out: dict[str, Account] = {}
    for name, spec in table(c, {"accounts": raw}, "accounts", where):
        where_ = f"{where} account {name}" if origin else f"account {name}"
        acct = _account(c, name, spec, where_, origin)
        if acct is not None:
            out[name] = acct
    return out


def _account(c: Check, name: Any, spec: Any, where: str, origin: str | None
             ) -> Account | None:
    if not login_of(c, name, where) or not c.mapping(
            spec, where, ("kind",), ACCOUNT_KEYS if origin else (*ACCOUNT_KEYS, "secrets")):
        return None
    kind = c.text(spec, "kind", where, choices=ACCOUNT_KINDS)
    auth = spec.get("auth", [])
    auth = c.names({"auth": [auth] if isinstance(auth, str) else auth}, "auth", where)
    bad = [a for a in auth if a not in ACCOUNT_AUTH]
    if bad:
        c.add(f"{where}: auth {', '.join(bad)} not one of {', '.join(sorted(ACCOUNT_AUTH))}")
    if spec.get("pubkey") and spec.get("pubkeys_from_group"):
        c.add(f"{where}: pubkey or pubkeys_from_group, not both")
    home = c.text(spec, "home", where, default=None)
    if home is not None and (not home.startswith("/") or home == "/"
                             or posixpath.normpath(home) != home):
        c.add(f"{where}: home {home} is not a normalized absolute path below /")
    if home is not None and kind == BIND_KIND:  # a bind is a directory entry, no user
        c.add(f"{where}: home on a {BIND_KIND} account, which never logs in")
    rbac_role = c.text(spec, "rbac_role", where, default=None)
    if rbac_role is not None and kind != BIND_KIND:
        c.add(f"{where}: rbac_role is a {BIND_KIND} account's directory role")
    known_by = c.text(spec, "known_by", where, default=None, pattern=NAME)
    if known_by is not None and (kind != "shared" or "password" not in auth):
        c.add(f"{where}: known_by names who knows a shared account's password; this is "
              "no shared account with auth password")
    if not kind:
        return None
    return Account(
        name=name, kind=kind, description=c.text(spec, "description", where, default=""),
        display=c.text(spec, "display", where, default=None), auth=auth,
        groups=c.names(spec, "groups", where),
        rbac_role=rbac_role,
        shell=c.text(spec, "shell", where, default=ACCOUNT_SHELL),
        pubkey=c.text(spec, "pubkey", where, default=None),
        pubkeys_from_group=c.text(spec, "pubkeys_from_group", where, default=None),
        home=home, unattended=c.flag(spec, "unattended", where),
        secrets=pointers_of(c, spec.get("secrets"), where),
        uid=c.integer(spec, "uid", where, default=None, low=FIRST_ID),
        known_by=known_by, origin=origin)


def identity_of(c: Check, data: Any) -> Identity:
    groups: dict[str, Group] = {}
    access: dict[str, tuple[str, ...]] = {}
    if data is None:
        return Identity(groups, access)
    if not c.mapping(data, "identity.yml", (), ("realm", "groups", "access", "grants",
                                                 "accounts", "relying_parties", "certificates",
                                                 "entitlements")):
        return Identity(groups, access)
    for name, raw in table(c, data, "groups", "identity.yml"):
        where = f"identity group {name}"
        if named(c, name, where) and c.mapping(raw, where, ("tier",),
                                                ("description", "watch", "gid", "holds")):
            tier = c.text(raw, "tier", where, choices=GROUP_TIERS)
            if tier:
                groups[name] = Group(name, tier, c.text(raw, "description", where, default=""),
                                     c.flag(raw, "watch", where),
                                     c.integer(raw, "gid", where, default=None, low=1),
                                     c.names(raw, "holds", where, pattern=NAME))
    for cls, names in table(c, data, "access", "identity.yml"):
        access[cls] = c.names({"groups": names}, "groups", f"identity access {cls}")
    own, maps, limits = site_entitlements_of(c, data)
    return Identity(groups, access, _realm(c, data.get("realm")),
                    grants_of(c, data.get("grants"), "identity.yml"),
                    accounts_of(c, data.get("accounts"), "identity.yml"),
                    _relying_parties(c, data), _certificates(c, data), own, maps, limits)


def _certificates(c: Check, data: dict) -> dict[str, Certificate]:
    """Server certificates: each names its one FQDN, a DNS name with a dot in it."""
    out = {}
    for name, spec in table(c, data, "certificates", "identity.yml"):
        where = f"identity certificate {name}"
        if not named(c, name, where) or not c.mapping(spec, where, ("cn",), ()):
            continue
        cn = c.text(spec, "cn", where, pattern=_FQDN)
        if cn:
            out[name] = Certificate(name, cn)
    return out


RP_KEYS = ("acs", "entity_id", "name_id", "signed_requests", "redirect_uris")
RP_SAML_ONLY = ("acs", "entity_id", "name_id", "signed_requests")


def https_url(value: str) -> bool:
    """An absolute https URL with a host: where the IdP sends a token or an assertion."""
    scheme, sep, rest = value.partition("://")
    return scheme == "https" and bool(sep) and bool(rest.split("/")[0]) and " " not in value


def _relying_parties(c: Check, data: dict) -> dict[str, RelyingParty]:
    """External parties the IdP serves: their client id is theirs, issued by them."""
    out: dict[str, RelyingParty] = {}
    for name, raw in table(c, data, "relying_parties", "identity.yml"):
        where = f"relying party {name}"
        if not named(c, name, where) or not c.mapping(
                raw, where, ("protocol", "client_id", "attributes", "groups"), RP_KEYS):
            continue
        protocol = c.text(raw, "protocol", where, choices=RP_PROTOCOLS)
        if protocol == "saml" and not (raw.get("acs") and raw.get("entity_id")):
            c.add(f"{where}: a saml party states acs and entity_id")
        if protocol == "saml" and "redirect_uris" in raw:
            c.add(f"{where}: redirect_uris are an oidc party's; saml answers at acs")
        if protocol == "oidc":
            extra = [k for k in RP_SAML_ONLY if k in raw]
            if extra:
                c.add(f"{where}: {', '.join(extra)} are a saml party's")
            if not raw.get("redirect_uris"):
                c.add(f"{where}: an oidc party states redirect_uris, the URLs it receives "
                      "the code at")
        uris = c.names(raw, "redirect_uris", where)
        for uri in (*uris, *((raw["acs"],) if isinstance(raw.get("acs"), str) else ())):
            if not https_url(uri):
                c.add(f"{where}: {uri} is not an https URL")
        attributes = []
        for n, attr in enumerate(raw["attributes"] or []):
            if c.mapping(attr, f"{where} attribute {n}", ("name", "source")):
                attributes.append({k: str(attr[k]) for k in ("name", "source")})
        groups = None if raw["groups"] == ACCESS_ALL else c.names(raw, "groups", where)
        if protocol:
            out[name] = RelyingParty(
                name=name, protocol=protocol, client_id=c.text(raw, "client_id", where) or "",
                acs=c.text(raw, "acs", where, default=None),
                entity_id=c.text(raw, "entity_id", where, default=None),
                name_id=c.text(raw, "name_id", where, default=None),
                signed_requests=c.flag(raw, "signed_requests", where),
                attributes=tuple(attributes), groups=groups, redirect_uris=uris)
    return out


def date_of(c: Check, data: dict, key: str, where: str) -> str | None:
    """A date (YAML reads 2026-01-15 as one) or its ISO string, as the string."""
    value = data.get(key)
    if value is None:
        return None
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, str) and _DATE.fullmatch(value):
        try:
            return datetime.date.fromisoformat(value).isoformat()
        except ValueError:
            c.add(f"{where}: {key} {value!r} is no calendar date")
            return value  # refused already; stated, so no second problem follows
    c.add(f"{where}: {key} {value!r} is a date like 2026-01-15")
    return None


PERSON_KEYS = ("display", "mail", "uid", "keys", "login", "profile", "quotas", "deliveries",
               "left", "root", "groups", "enabled", "secrets", "approval_keys", "note",
               "mac_backup", "alias")
QUOTA_KEYS = ("home", "offsite")


def _quotas(c: Check, raw: Any, where: str) -> dict[str, str]:
    if raw is None or not c.mapping(raw, f"{where} quotas", (), QUOTA_KEYS):
        return {}
    return {k: c.text(raw, k, f"{where} quotas") or "" for k in raw}


def _mac_backup(c: Check, raw: Any, where: str) -> MacBackup | None:
    """`mac_backup: {account?, key?}`: the person's Mac is backed up; the key, the bound key's one
    line, is written by `person enrol` from the Mac's enrolment request; the account is the name
    an sftp-box provider gave the person's sub-account."""
    here = f"{where} mac_backup"
    if raw is None or not c.mapping(raw, here, (), ("account", "key")):
        return None
    account = c.offsite_login(raw, "account", here, default=None)
    key = c.text(raw, "key", here, default=None)
    if key is not None and (not SSH_KEY.fullmatch(key) or ssh_public_key(key) is None):
        c.add(f"{here}: key {key[:24]!r}... is not an OpenSSH public key line")
        return None
    return MacBackup(key, account)


def _person_keys(c: Check, raw: Any, where: str) -> tuple[PersonKey, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        c.add(f"{where}: keys is a list of {{key, verified_on?}}")
        return ()
    out = []
    for n, row in enumerate(raw):
        here = f"{where} key {n}"
        if not c.mapping(row, here, ("key",), ("verified_on",)):
            continue
        key = c.text(row, "key", here) or ""
        if key and not SSH_KEY.fullmatch(key):
            c.add(f"{where}: {key[:24]!r}... is not an SSH public key line")
        out.append(PersonKey(key, date_of(c, row, "verified_on", here)))
    keys = [k.key for k in out]
    for key in sorted({k for k in keys if keys.count(k) > 1}):
        c.add(f"{where}: key {key[:24]!r}... is listed twice")
    return tuple(out)


def _approval_keys(c: Check, raw: Any, where: str) -> dict[str, PersonKey]:
    """A person's approval keys: every purpose once, each of a type the approval system
    certifies, no two the same key (a service tells a confirmed approval from an automatic
    one only by the name the key is certified under)."""
    here = f"{where} approval_keys"
    if raw is None or not c.mapping(raw, here, APPROVAL_PURPOSES):
        return {}
    out: dict[str, PersonKey] = {}
    held: dict[str, str] = {}
    for purpose in APPROVAL_PURPOSES:
        row = raw[purpose]
        at = f"{here} {purpose}"
        if not c.mapping(row, at, ("key",), ("verified_on",)):
            continue
        key = c.text(row, "key", at) or ""
        kind = key.split(" ", 1)[0]
        parsed = ssh_public_key(key) if SSH_KEY.fullmatch(key) else None
        if parsed is None:
            c.add(f"{at}: {key[:24]!r}... is not an OpenSSH public key line")
        elif kind not in APPROVAL_KEY_TYPES:
            c.add(f"{at}: type {kind} is not one the approval system certifies "
                  f"({', '.join(APPROVAL_KEY_TYPES)})")
        else:
            other = held.setdefault(ssh_line(parsed), purpose)
            if other != purpose:
                c.add(f"{at}: the same key as {other}; each purpose has a key of its own")
        out[purpose] = PersonKey(key, date_of(c, row, "verified_on", at))
    return out


def persons_of(c: Check, data: Any) -> dict[str, Person]:
    out: dict[str, Person] = {}
    for login, raw in table(c, {"persons": data}, "persons", "persons.yml"):
        where = f"person {login}"
        if not login_of(c, login, where):
            continue
        if not c.mapping(raw, where, ("given", "family"), PERSON_KEYS):
            continue
        if "alias" in raw:
            c.add(f"{where}: alias is gone: a person on a hosted directory has the one address "
                  "<given>.<family>@<base domain>; state mail: with the address in full where "
                  "the names do not give it, and drop alias")
        given = c.text(raw, "given", where) or ""
        family = c.text(raw, "family", where) or ""
        enabled = c.flag(raw, "enabled", where, default=True)
        left = date_of(c, raw, "left", where)
        if enabled == (left is not None):
            # A returning person is enabled with `left` cleared (decision 38 C2).
            c.add(f"{where}: left is the departure date of a person who is not enabled; "
                  "state it exactly then")
        deliveries = raw.get("deliveries") or {}
        if not isinstance(deliveries, dict):
            c.add(f"{where}: deliveries is a mapping of delivery to its params")
            deliveries = {}
        out[login] = Person(
            login=login, given=given, family=family,
            display=c.text(raw, "display", where, default=f"{given} {family}"),
            mail=c.text(raw, "mail", where, default=None),
            uid=c.integer(raw, "uid", where, default=None, low=FIRST_ID),
            key_rows=_person_keys(c, raw.get("keys"), where), root=c.flag(raw, "root", where),
            groups=c.names(raw, "groups", where) if "groups" in raw else None,
            enabled=enabled, secrets=pointers_of(c, raw.get("secrets"), where),
            login_method=c.text(raw, "login", where, default="key", choices=LOGIN_METHODS),
            profile=c.text(raw, "profile", where, default=None, pattern=NAME),
            quotas=_quotas(c, raw.get("quotas"), where), deliveries=dict(deliveries), left=left,
            approval_keys=_approval_keys(c, raw.get("approval_keys"), where),
            note=c.text(raw, "note", where, default=None),
            mac_backup=_mac_backup(c, raw.get("mac_backup"), where) if "mac_backup" in raw
            else None)
    return out


def deliveries_of(c: Check, raw: Any, where: str) -> dict[str, Delivery]:
    """A type's `deliveries` block: what each people event does for a person."""
    out: dict[str, Delivery] = {}
    for name, spec in table(c, {"deliveries": raw}, "deliveries", where):
        here = f"{where} delivery {name}"
        if isinstance(spec, dict) and True in spec:
            # YAML 1.1 reads a bare `on:` key as true; it means the events.
            spec = {("on" if k is True else k): v for k, v in spec.items()}
        if not named(c, name, here) or not c.mapping(
                spec, here, ("order", "on", "keyed_by"),
                ("needs", "params", "needs_mail", "revoke_verifies")):
            continue
        on = c.names(spec, "on", here)
        bad = [e for e in on if e not in DELIVERY_EVENTS]
        if bad:
            c.add(f"{here}: on {', '.join(bad)} not one of {', '.join(sorted(DELIVERY_EVENTS))}")
        keyed_by = c.text(spec, "keyed_by", here, choices=DELIVERY_KEYS) or "login"
        out[name] = Delivery(
            name=name, order=c.integer(spec, "order", here, low=1) or 0,
            needs=c.names(spec, "needs", here, pattern=NAME),
            params=parse_specs(c, spec.get("params"), here), on=on, keyed_by=keyed_by,
            needs_mail=c.flag(spec, "needs_mail", here, default=keyed_by == "mail"),
            revoke_verifies=c.flag(spec, "revoke_verifies", here), origin=where)
    return out


PEOPLE_KEYS = ("default_profile", "retention_days", "recovery_max_hours", "retired_uids",
               "profiles")
PROFILE_KEYS = ("quotas", "params")


def people_of(c: Check, data: Any) -> People:
    where = "people.yml"
    if data is None or not c.mapping(data, where, (), PEOPLE_KEYS):
        return People()
    retired = []
    raw_retired = data.get("retired_uids") or []
    if not isinstance(raw_retired, list):
        c.add(f"{where}: retired_uids is a list of {{uid, login, retired_on}}")
        raw_retired = []
    for n, row in enumerate(raw_retired):
        here = f"{where} retired uid {n}"
        if c.mapping(row, here, ("uid", "login", "retired_on")):
            login = row.get("login")
            retired.append(RetiredUid(c.integer(row, "uid", here, low=FIRST_ID) or 0,
                                      login if login_of(c, login, f"{here} login") else "",
                                      date_of(c, row, "retired_on", here) or ""))
    numbers = [r.uid for r in retired if r.uid]
    for uid in sorted({u for u in numbers if numbers.count(u) > 1}):
        c.add(f"{where} retired_uids: uid {uid} is listed twice")
    profiles: dict[str, PersonProfileSpec] = {}
    for name, raw in table(c, data, "profiles", where):
        here = f"person profile {name}"
        if not named(c, name, here) or not c.mapping(
                raw, here, ("description", "groups", "deliveries"), PROFILE_KEYS):
            continue
        switches = raw["deliveries"] if isinstance(raw["deliveries"], dict) else {}
        for key, value in switches.items():
            if not isinstance(value, bool):
                c.add(f"{here}: delivery {key} is true or false")
        params = raw.get("params") or {}
        if not isinstance(params, dict):
            c.add(f"{here}: params is a mapping of delivery to its params")
            params = {}
        profiles[name] = PersonProfileSpec(
            name=name, description=str(raw["description"]),
            groups=c.names(raw, "groups", here, pattern=NAME),
            deliveries={str(k): v for k, v in switches.items() if isinstance(v, bool)},
            quotas=_quotas(c, raw.get("quotas"), here), params=dict(params))
    return People(
        default_profile=c.text(data, "default_profile", where, default=None, pattern=NAME),
        retention_days=c.integer(data, "retention_days", where, default=None, low=1),
        recovery_max_hours=c.integer(data, "recovery_max_hours", where, default=None, low=1),
        retired_uids=tuple(retired), profiles=profiles)


def check_identity(site: Site, backend: str) -> list[str]:
    """References, tiers, the backend's rules for persons, catalogue contributions. A
    hosted directory (hosted-dir) holds persons and groups as a directory does, without a
    realm: no Kerberos, no HBAC, its id range in its provider entry."""
    problems: list[str] = []
    directory = backend == "directory"
    remote = backend != "local"  # the users live in a directory, the site's or a hosted one
    hosted = hosted_ldap(site)
    if hosted is not None and directory_services(site):
        problems.append(f"site.yml provider {hosted.name}: a hosted directory beside the "
                        f"directory service {directory_services(site)[0]}; one user store")
    ident = site.identity
    cat = site.catalogue
    groups = ident.groups
    if INFRASTRUCTURE in cat.classes:
        problems.append(f"class {INFRASTRUCTURE}: the name is a grant's derived host set; "
                        "rename the class")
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
    id_range = ident.realm.id_range if ident.realm else None
    if directory and ident.realm is not None and id_range is None:
        problems.append("identity.yml realm: a site with a directory states id_range: "
                        "{first, last}, the range the directory allocates ids from")
    if not directory and ident.realm is not None and ident.realm.domain is not None:
        problems.append("identity.yml realm: domain names the directory's members; a site "
                        "without one drops it")
    if not directory and ident.realm is not None and ident.realm.hbac is not None:
        problems.append("identity.yml realm: hbac is a directory's access control; a site "
                        "without one drops it")
    if not directory and id_range is not None:
        problems.append("identity.yml realm: id_range is a directory's; a site without one "
                        "drops it")
    if backend == HOSTED_LDAP and hosted is not None:
        id_range = hosted.id_range
    estate_groups = {e.group for e in site.cloud.estates.values()}
    if backend == HOSTED_LDAP:
        # The provider's number is the group's: the site states none, and the hosts take it as
        # it is. A booking estate's group is the one use of a number the model chose, which the
        # booked nodes carry alone; it must not be one the provider's uids and onboarding's lie in.
        for g in groups.values():
            if g.gid is None:
                continue
            if g.name not in estate_groups:
                problems.append(f"identity group {g.name}: a hosted directory's group has the "
                                "provider's number and the product states none; remove its gid")
            elif id_range is not None and id_range[0] <= g.gid <= id_range[1]:
                problems.append(f"identity group {g.name}: gid {g.gid} is the booked nodes' "
                                f"number for the estate's group and lies inside the id range "
                                f"{id_range[0]}-{id_range[1]}, where the uids are; take one "
                                "outside")
    if remote and id_range is not None:
        first, last = id_range
        pinned = [(f"person {p.login}: uid {p.uid}", p.uid) for p in site.persons.values()]
        if backend == "directory":
            pinned += [(f"identity group {g.name}: gid {g.gid}", g.gid) for g in groups.values()]
        for what, number in pinned:
            if number is not None and not first <= number <= last:
                problems.append(f"{what} is outside the directory's id range "
                                f"{first}-{last}")
    for profile in (ident.realm.cert_profiles.values() if ident.realm else ()):
        need = profile.get("requires_group")
        if need is not None and need not in groups:
            problems.append(f"identity.yml realm cert profile {profile.get('id')}: no group "
                            f"{need}")
    # A catalogue grant may name a command account of its own entry: the privilege the
    # account's one command needs (cloud 8).
    own_commands = {(entry, name) for entry, block in command_blocks(site) for name in block}
    all_accounts = active_accounts(site)
    for grant in active_grants(site).values():
        where = f"grant {grant.name}"
        if grant.group is not None and grant.group not in groups:
            problems.append(f"{where}: no identity group {grant.group}")
        if grant.account is not None and grant.account not in all_accounts and (
                grant.origin, grant.account) not in own_commands:
            problems.append(f"{where}: no account {grant.account}")
        for cls in grant.hosts or ():
            if cls != INFRASTRUCTURE and cls not in cat.classes:
                problems.append(f"{where}: class {cls} is not in the catalogue")
    roles = {r for s in directory_services(site)
             for r in (cat.service_types[site.services[s].type].directory or {}).get(
                 "roles", ())}
    for acct in all_accounts.values():
        where = f"{acct.origin} account {acct.name}" if acct.origin else f"account {acct.name}"
        if directory and acct.rbac_role is not None and acct.rbac_role not in roles:
            problems.append(f"{where}: rbac_role {acct.rbac_role} is no role of the "
                            f"directory ({', '.join(sorted(roles)) or 'none'})")
        if acct.name in groups:
            problems.append(f"{where}: named like a group")
        if acct.name in site.persons:
            problems.append(f"{where}: named like a person")
        if acct.kind == BIND_KIND and BIND_AUTH not in acct.auth:
            problems.append(f"{where}: a {BIND_KIND} account binds with a password; say "
                            f"auth: {BIND_AUTH}")
        if not directory and KEYTAB_AUTH in acct.auth:
            problems.append(f"{where}: auth {KEYTAB_AUTH} needs a directory to mint it; "
                            "this site has none")
        for group in (*acct.groups, *((acct.pubkeys_from_group,) if acct.pubkeys_from_group
                                      else ()), *((acct.known_by,) if acct.known_by else ())):
            if group not in groups:
                problems.append(f"{where}: no identity group {group}")
        if not remote and acct.kind in ("service", "shared"):
            # Rendered as a local user on a site without a directory (decision 20).
            if acct.uid is None:
                problems.append(f"{where}: a local {acct.kind} account needs a uid")
            for group in acct.groups:
                if group in groups and groups[group].gid is None:
                    problems.append(f"{where}: group {group} needs a gid for local users")
    contributed: dict[str, str] = {}
    for entry, block in account_blocks(site):
        for name in sorted(block):
            other = contributed.setdefault(name, entry)
            if other != entry:
                problems.append(f"account {name}: contributed by {entry} and {other}")
        for name in sorted(set(block) & set(ident.accounts)):
            problems.append(f"account {name}: {entry} contributes it; the site names its own "
                            "otherwise")
    for person in site.persons.values():
        where = f"person {person.login}"
        if person.login in groups:  # its user-private group would be that group
            problems.append(f"{where}: named like a group")
        if remote:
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
    for kind, logins in (("person", site.persons), ("account", all_accounts)):
        segments: dict[str, str] = {}
        for login in sorted(logins):
            other = segments.setdefault(ref_entity(login), login)
            if other != login:
                problems.append(f"{kind} {login}: {other} has the same secret refs "
                                f"({kind}/{ref_entity(login)}/...); rename one")
    problems += _one_address_one_login(site)
    problems += address_problems(site)
    # Files on a shared pool belong to a number: one uid, one login, persons and accounts.
    uids: dict[int, str] = {}
    for kind, name, uid in [("person", p.login, p.uid) for p in site.persons.values()] + [
            ("account", a.name, a.uid) for a in all_accounts.values()]:
        if uid is not None:
            other = uids.setdefault(uid, f"{kind} {name}")
            if other != f"{kind} {name}":
                problems.append(f"{kind} {name}: uid {uid} is {other}'s already")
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
    for entry, accounts in catalogue_command_blocks(site):
        for name in sorted(accounts):
            other = commanded.setdefault(name, entry)
            if other != entry:
                problems.append(f"command account {name}: declared by {entry} and {other}")
    system = system_accounts()
    for kind, names in (("person", site.persons), ("account", all_accounts)):
        for name in sorted(n for n in names if system.login(n)):
            problems.append(f"{kind} {name}: {name} is a system login or group of the "
                            "distributions the product targets (catalogue/system-accounts.yml)")
    for entry, accounts in catalogue_command_blocks(site):
        for name in sorted(n for n in accounts if system.login(n)):
            problems.append(f"{entry} command account {name}: {name} is a system login or "
                            "group of the distributions the product targets")
    site_named = {name for _, accounts in catalogue_command_blocks(site)
                  for name, acct in accounts.items() if acct.source is None}
    for name in sorted(set(site.command_callers) - site_named):
        problems.append(f"policy.yml command_callers {name}: no active catalogue entry "
                        f"declares a command account {name} with from: {SITE_CALLERS}")
    for name in sorted(set(all_accounts) & set(commanded)):
        problems.append(f"account {name}: named like the command account of {commanded[name]}")
    for name in sorted(set(site.persons) & set(commanded)):
        problems.append(f"person {name}: named like the command account of {commanded[name]}")
    # A person's login is never a product's account, active on this site or not: the
    # active ones are refused above, by their entry.
    contributed_names = {n for _, block in account_blocks(site) for n in block}
    product = product_accounts(site)
    for name in sorted(set(site.persons) & (set(product) | system.product)):
        if name not in commanded and name not in contributed_names:
            owner = product.get(name, "a product role (catalogue/system-accounts.yml)")
            problems.append(f"person {name}: {name} is an account of {owner}; a person's "
                            "login is never one")
    for name in sorted(set(site.persons) & system.product_groups):
        problems.append(f"person {name}: {name} is a group of a product role "
                        "(catalogue/system-accounts.yml); a person's private group is never one")
    for name in sorted(set(groups) & (system.product | system.product_groups)):
        problems.append(f"identity group {name}: {name} is a group of a product role "
                        "(catalogue/system-accounts.yml)")
    for name in sorted(set(groups) & set(commanded)):
        problems.append(f"identity group {name}: named like the command account of "
                        f"{commanded[name]}")
    for name in sorted(n for n in groups if system.group(n)):
        problems.append(f"identity group {name}: {name} is a system group of the distributions "
                        "the product targets (catalogue/system-accounts.yml)")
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
    if not directory:  # a local user's private group takes its uid as gid
        for number, owner in sorted(uids.items()):
            if number in gids:
                problems.append(f"{owner}: uid {number} is group {gids[number]}'s gid; a "
                                "local user's private group would take it")
    blocks = dict(grant_blocks(site))
    for entry, accounts in command_blocks(site):
        for acct in accounts.values():
            where = f"{entry} command account {acct.name}"
            if acct.grant is not None:
                grant = blocks.get(entry, {}).get(acct.grant)
                if grant is None or grant.account != acct.name:
                    problems.append(f"{where}: grant {acct.grant} is no grant of {entry} "
                                    f"whose account is {acct.name}")
            for host in account_hosts(site, entry, acct):
                if ssh_service(site, host) is None:
                    problems.append(f"{where}: {host} provides no service with an ssh "
                                    "endpoint for its callers to reach")
            if acct.source.kind == "type" and acct.source.name not in cat.service_types:
                problems.append(f"{where}: from type {acct.source.name} is not in the "
                                "catalogue")
    problems += _realm_names(site, directory)
    problems += _without_client(site, remote)
    return problems


def _without_client(site: Site, remote: bool) -> list[str]:
    """`directory_client: none`: refused on a site without a directory; on a host that has
    it, whatever needs the client; and a row that states logins or rights of a directory
    group for the class that states it, which nobody could use."""
    cat = site.catalogue

    def stating(cls: str) -> bool:
        return any(cat.classes[c].directory_client for c in expand_classes(cat, (cls,))
                   if c in cat.classes)

    if not remote:
        return [f"class {c}: directory_client: none leaves a directory's client out; a site "
                "without a directory has none" for c in sorted(active_classes(site))
                if c in cat.classes and cat.classes[c].directory_client]
    problems: list[str] = []
    without = [h for h in sorted(site.hosts) if without_directory_client(site, h)]
    for host in without:
        where = f"host {host}: runs without the directory client (directory_client: none)"
        for svc in sorted(site.services.values(), key=lambda s: s.name):
            stype = cat.service_types.get(svc.type)
            if stype is None or host not in providers(site, svc.name):
                continue
            why = ("is the site's directory" if stype.directory
                   else "reads people over the client's InfoPipe" if stype.infopipe_readers
                   else "reads the directory as its host's client" if svc.type == APPROVAL_BROKER
                   else "")
            if why:
                problems.append(f"{where} and provides {svc.name} ({svc.type}), which {why}")
        for share in sorted(site.storage.shares.values(), key=lambda s: s.name):
            svc = site.services.get(share.service)
            serves = svc is not None and svc.provider_host == host
            if share.sec in KERBEROS_SEC and (serves or host in share_clients(site, share)):
                problems.append(f"{where} and {'serves' if serves else 'mounts'} share "
                                f"{share.name} (sec {share.sec}): Kerberos needs the client")
    for cls in site.identity.access:
        if cls != ACCESS_ALL and cls in cat.classes and stating(cls):
            problems.append(f"identity access {cls}: its hosts run without the directory "
                            "client, so no member of a group logs in there; drop the entry")
    for grant in sorted(active_grants(site).values(), key=lambda g: g.name):
        for cls in grant.hosts or ():
            if grant.group and cls in cat.classes and stating(cls):
                problems.append(f"identity grant {grant.name}: class {cls} runs without the "
                                "directory client, where no group has a member; drop the class "
                                "from hosts")
    return problems


def product_accounts(site: Site) -> dict[str, str]:
    """Every account and command account a catalogue entry declares, active or not, with
    its entry."""
    cat = site.catalogue
    entries = [(f"service type {n}", t) for n, t in sorted(cat.service_types.items())]
    entries += [(f"class {n}", k) for n, k in sorted(cat.classes.items())]
    out: dict[str, str] = {}
    for entry, spec in entries:
        for name in (*spec.accounts, *spec.command_accounts):
            out.setdefault(name, entry)
    return out


def person_addresses(site: Site, login: str) -> set[str]:
    """The addresses a sign-in or the provider finds the person by: the VPN signer's
    (`vpn.vpn_mail`). On a hosted directory that is the one address (`hosted.address_of`) and
    the row's `mail`; `<login>@<base domain>` is no address there. Elsewhere it is the row's
    `mail` or `<login>@<base domain>`, a name in a certificate where no mailbox lies behind it."""
    from .hosted import address_of

    person = site.persons[login]
    if hosted_ldap(site) is None:
        return {(person.mail or f"{login}@{site.info.base_domain}").lower()}
    return {a.lower() for a in (person.mail, address_of(site, person)) if a}


def _one_address_one_login(site: Site) -> list[str]:
    """A person's name is the login on every host; where a token or the provider names the
    person by mail, the model maps that mail back to the row's key, so one address is one
    row."""
    problems: list[str] = []
    held: dict[str, str] = {}
    for login in sorted(site.persons):
        for address in sorted(person_addresses(site, login)):
            other = held.setdefault(address, login)
            if other != login:
                problems.append(f"person {login}: address {address} is person {other}'s too; "
                                "a sign-in by it would become the other login")
    return problems


def _realm_names(site: Site, directory: bool) -> list[str]:
    """A host's `realm` is a member's or a directory server's; two hosts never
    share a realm name, since a principal names one host."""
    problems: list[str] = []
    servers = {h for s in directory_services(site) for h in providers(site, s)}
    held: dict[str, str] = {}
    for host in sorted(site.hosts):
        h = site.hosts[host]
        enrolled = directory and (host in servers or realm_member(site, host))
        if (h.realm_name is not None or h.reenrol) and not enrolled:
            problems.append(f"host {host}: realm is a realm member's or a directory server's; "
                            "this host is neither")
        if not enrolled:
            continue
        name = realm_name(site, host)
        if name is not None and name in held:
            problems.append(f"host {host}: realm name {name} is {held[name]}'s too; a "
                            "principal names one host")
        elif name is not None:
            held[name] = host
    return problems
