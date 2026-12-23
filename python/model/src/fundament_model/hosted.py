"""hosted-dir: a site whose people live in a hosted workspace directory. Hosts read users,
groups and keys live over the provider's LDAP; web services sign in at the provider's OIDC
issuer. Both are `site.yml` providers: `hosted-ldap` and `oidc-issuer`."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from ._check import ref_entity
from .entities import FIRST_ID, ID_TOP, PVE_ID_BASE, PVE_ID_BLOCK, Site

HOSTED_LDAP = "hosted-ldap"
OIDC_ISSUER = "oidc-issuer"
# Where an issuer's ID token carries no groups, the gate asks the vendor's group API.
GROUPS_APIS = frozenset({"google"})
_LDAPS = re.compile(r"ldaps://[A-Za-z0-9.-]+(:\d+)?")
_DN = re.compile(r"[A-Za-z]+=[^,=]+(,[A-Za-z]+=[^,=]+)*")
_HTTPS = re.compile(r"https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?")
_MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]+")
_DOMAIN = re.compile(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")
# One name of the address: a-z, 0-9 and -, a hyphen only between two of the others.
_NAME = r"[a-z0-9]+(-[a-z0-9]+)*"
_ADDRESS_NAME = re.compile(_NAME)
_UMLAUTS = (("\u00e4", "ae"), ("\u00f6", "oe"), ("\u00fc", "ue"), ("\u00df", "ss"))


@dataclass(frozen=True)
class HostedLdap:
    name: str  # the provider's name in site.yml
    uri: str  # ldaps://...
    users: str  # the user search base
    groups: str  # the group search base
    id_range: tuple[int, int]  # the uids and gids the provider hands out
    admin_email: str | None = None  # the admin the people actions act as
    # A named client certificate shared by the hosts listed for it, in place of one each.
    shared_clients: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class ExternalIssuer:
    name: str
    issuer: str  # the issuer URL
    groups_api: str | None  # google: groups come from the vendor's API, not a claim
    admin_email: str | None  # the account the group API impersonates
    group_domain: str | None  # a group's mail is <group>@<group_domain>


def _of(site: Site, kind: str) -> list[tuple[str, dict[str, Any]]]:
    return [(n, p) for n, p in site.info.providers.items() if p.get("type") == kind]


def hosted_ldap(site: Site) -> HostedLdap | None:
    """The site's hosted directory, if it states one."""
    found = _of(site, HOSTED_LDAP)
    if not found:
        return None
    name, spec = found[0]
    rng = spec.get("id_range") or {}
    return HostedLdap(name, str(spec["uri"]), str(spec["users"]), str(spec["groups"]),
                      (int(rng.get("first", 0)), int(rng.get("last", 0))),
                      spec.get("admin_email"),
                      {str(n): tuple(str(h) for h in (c or {}).get("hosts") or ())
                       for n, c in (spec.get("shared_clients") or {}).items()
                       if isinstance(c, dict)})


def admin_key_ref(provider: str) -> str:
    """The Admin SDK key slot of a hosted-ldap provider, which the people plays read."""
    return f"site/provider/{provider}/admin-key"


def external_issuer(site: Site) -> ExternalIssuer | None:
    """The site's external OIDC issuer, if it states one."""
    found = _of(site, OIDC_ISSUER)
    if not found:
        return None
    name, spec = found[0]
    return ExternalIssuer(name, str(spec["issuer"]), spec.get("groups_api"),
                          spec.get("admin_email"), spec.get("group_domain"))


def _shared_client_problems(where: str, raw: Any) -> list[str]:
    """`shared_clients: {<name>: {hosts: [<host>, ...]}}`: a name a slot is made under, and the
    hosts that present that one client. A host is on one client at most."""
    if raw is None:
        return []
    if not isinstance(raw, dict):
        return [f"{where}: shared_clients is a mapping of client name to {{hosts: [...]}}"]
    problems: list[str] = []
    on: dict[str, str] = {}
    for name, spec in raw.items():
        here = f"{where} shared_clients {name}"
        if not isinstance(name, str) or not _ADDRESS_NAME.fullmatch(name):
            problems.append(f"{here}: the name is a-z, 0-9 and -, a hyphen between two others")
        if not (isinstance(spec, dict) and set(spec) == {"hosts"}):
            problems.append(f"{here}: is {{hosts: [<host>, ...]}}")
            continue
        hosts = spec["hosts"]
        if not (isinstance(hosts, list) and hosts and all(isinstance(h, str) for h in hosts)):
            problems.append(f"{here}: hosts is a list of host names, not empty")
            continue
        for host in hosts:
            if host in on:
                problems.append(f"{here}: host {host} is on the client {on[host]} too; a host "
                                "presents one client")
            on.setdefault(host, str(name))
    return problems


def shared_client(site: Site, host: str) -> str | None:
    """The name of the shared client `host` presents, or None where it presents its own."""
    hosted = hosted_ldap(site)
    return next((n for n, hosts in (hosted.shared_clients if hosted else {}).items()
                 if host in hosts), None)


def shared_client_ref(name: str) -> str:
    """The slot of a named shared client; site-wide, the same record form as a host's."""
    return f"site/ldap-client/{name}"


def hosted_problems(site: Site) -> list[str]:
    """The two provider types' fields; one of each per site."""
    problems: list[str] = []
    for kind in (HOSTED_LDAP, OIDC_ISSUER):
        found = _of(site, kind)
        if len(found) > 1:
            problems.append(f"providers {', '.join(n for n, _ in found)}: one {kind} per site")
    for name, spec in _of(site, HOSTED_LDAP):
        where = f"site {site.info.name} provider {name}"
        if not _LDAPS.fullmatch(str(spec.get("uri", ""))):
            problems.append(f"{where}: uri is ldaps://<host>[:port]; the client certificate "
                            "travels only over TLS")
        for key in ("users", "groups"):
            if not _DN.fullmatch(str(spec.get(key, ""))):
                problems.append(f"{where}: {key} is the search base, a DN")
        rng = spec.get("id_range")
        ok = (isinstance(rng, dict) and set(rng) == {"first", "last"}
              and all(isinstance(rng[k], int) and not isinstance(rng[k], bool) for k in rng))
        if not ok:
            problems.append(f"{where}: id_range is {{first, last}}, the provider's uids and "
                            "gids")
        elif not FIRST_ID <= rng["first"] < rng["last"]:
            problems.append(f"{where}: id_range starts at {FIRST_ID} or above (below lie the "
                            "distribution's system ids) and ends above its start")
        if "admin_email" in spec and not _MAIL.fullmatch(str(spec["admin_email"])):
            problems.append(f"{where}: admin_email is the mail of the admin the people "
                            "actions act as")
        problems += _shared_client_problems(where, spec.get("shared_clients"))
        if "name_alias" in spec:
            problems.append(f"{where}: name_alias is gone: a person on a hosted directory has "
                            "the one address <given>.<family>@<base domain>, never an alias; "
                            "drop the option")
    for name, spec in _of(site, OIDC_ISSUER):
        where = f"site {site.info.name} provider {name}"
        if not _HTTPS.fullmatch(str(spec.get("issuer", ""))):
            problems.append(f"{where}: issuer is an https URL")
        api = spec.get("groups_api")
        if api is None:
            for key in ("admin_email", "group_domain"):
                if key in spec:
                    problems.append(f"{where}: {key} belongs to a groups_api")
            continue
        if api not in GROUPS_APIS:
            problems.append(f"{where}: groups_api is one of {', '.join(sorted(GROUPS_APIS))}")
        if not _MAIL.fullmatch(str(spec.get("admin_email", ""))):
            problems.append(f"{where}: groups_api {api} needs admin_email, the admin the "
                            "group lookup acts as")
        if not _DOMAIN.fullmatch(str(spec.get("group_domain", ""))):
            problems.append(f"{where}: groups_api {api} needs group_domain, the domain of the "
                            "groups' mail addresses")
    return problems


# google-sso: the people lifecycle against the provider. The model
# derives what to ask and what to write; the controller's client talks to the provider.

DEFAULT_HOME = "/home/{login}"
DEFAULT_SHELL = "/bin/bash"


def group_mail(site: Site, group: str) -> str:
    """A group's address at the provider: <group>@<the issuer's group domain or the base
    domain>."""
    issuer = external_issuer(site)
    domain = (issuer.group_domain if issuer and issuer.group_domain
              else site.info.base_domain)
    return f"{group}@{domain}"


def address_names(given: str, family: str) -> tuple[str, str]:
    """The two names of a person's address, as the rule writes them: lower case, the umlauts
    and the sharp s spelt out, any other mark dropped, an apostrophe dropped, a run of white
    space one hyphen. Text outside a-z, 0-9 and - is left in, for the caller to refuse."""
    out = []
    for name in (given, family):
        text = unicodedata.normalize("NFC", name.strip()).lower()
        for old, new in _UMLAUTS:
            text = text.replace(old, new)
        text = "".join(c for c in unicodedata.normalize("NFKD", text)
                       if not unicodedata.combining(c))
        out.append(re.sub(r"\s+", "-", text.replace("'", "").replace("\u2019", "")))
    return out[0], out[1]


def derived_local(person: Any) -> str | None:
    """The local part <given>.<family> the names derive; None where they give no clean one."""
    given, family = address_names(person.given, person.family)
    if _ADDRESS_NAME.fullmatch(given) and _ADDRESS_NAME.fullmatch(family):
        return f"{given}.{family}"
    return None


def _stated(site: Site, person: Any) -> str | None:
    """The person's `mail` where it lies in the base domain: the address in full, for a name
    the derivation does not serve."""
    if person.mail and person.mail.endswith(f"@{site.info.base_domain}"):
        return str(person.mail)
    return None


def address_of(site: Site, person: Any) -> str | None:
    """A person's one address on a hosted directory: the row's `mail` in the base domain, else
    <given>.<family>@<base domain>; None where neither is clean (the load refuses it)."""
    if (stated := _stated(site, person)) is not None:
        return stated
    local = derived_local(person)
    return f"{local}@{site.info.base_domain}" if local else None


def primary_mail(site: Site, login: str) -> str:
    """A person's primary address at the hosted directory: `address_of`, never one with the
    login in it. Only for a site whose load passed `address_problems`."""
    from .errors import ModelError

    person = site.persons.get(login)
    address = address_of(site, person) if person is not None else None
    if address is None:
        raise ModelError([f"person {login}: has no address at the hosted directory (their name "
                          "gives none and no mail in the base domain is stated)"])
    return address


def legacy_address(site: Site, login: str) -> str:
    """The address `<login>@<base domain>` an earlier version gave every person. Named only so
    that the onboarding stops at an account still under it, and the offboarding, the status and
    the VPN signing find a person whose account is not renamed yet. Nothing removes it."""
    return f"{login}@{site.info.base_domain}"


def address_problems(site: Site) -> list[str]:
    """What keeps a hosted directory's addresses from holding: a name that gives no clean
    address, an address two claims share, and any address of the base domain whose local part
    is a person's login (a person who has left counts: the login stays theirs). Nothing for a
    site without a hosted directory."""
    hosted = hosted_ldap(site)
    if hosted is None:
        return []
    base = site.info.base_domain
    persons = sorted(site.persons.values(), key=lambda p: p.login)
    logins = {p.login.lower(): p.login for p in persons}
    problems: list[str] = []
    claimed: dict[str, str] = {}  # an address -> what has it
    for group in site.identity.groups:
        claimed.setdefault(group_mail(site, group).lower(), f"the address of group {group}")
    if hosted.admin_email:
        claimed.setdefault(hosted.admin_email.lower(),
                           f"the admin_email of provider {hosted.name}")
    issuer = external_issuer(site)
    if issuer and issuer.admin_email:
        claimed.setdefault(issuer.admin_email.lower(),
                           f"the admin_email of provider {issuer.name}")
    for address, what in sorted(claimed.items()):
        local, _, domain = address.rpartition("@")
        if domain == base.lower() and local in logins:
            problems.append(f"{what} {address}: its local part is the login of person "
                            f"{logins[local]}; no address of the base domain at a hosted "
                            "directory carries a login (it would be public). Use another name")
    held: dict[str, str] = {}
    for p in persons:
        where = f"person {p.login}"
        address = address_of(site, p)
        if address is None:
            given, family = address_names(p.given, p.family)
            problems.append(f"{where}: the name gives the address {given!r}.{family!r}, but "
                            "each side holds a-z, 0-9 and - only, a hyphen between two others, "
                            "and is not empty; state the address itself with mail: in "
                            "persons.yml")
            continue
        key = address.lower()
        local = key.rpartition("@")[0]
        if local in logins:
            problems.append(f"{where}: the address {address} has the login of person "
                            f"{logins[local]} as its local part; no address at a hosted "
                            "directory carries a login (it would be public). State another "
                            "with mail: in persons.yml")
        if key in held:
            problems.append(f"{where}: address {address} is person {held[key]}'s too; state "
                            "another with mail: in persons.yml")
        elif key in claimed:
            problems.append(f"{where}: address {address} is {claimed[key]}; state another with "
                            "mail: in persons.yml")
        held.setdefault(key, p.login)
    return problems


def _require(site: Site) -> HostedLdap:
    from .errors import ModelError

    hosted = hosted_ldap(site)
    if hosted is None:
        raise ModelError([f"site {site.info.name}: no hosted-ldap provider"])
    if not hosted.admin_email:
        raise ModelError([f"site {site.info.name} provider {hosted.name}: the people actions "
                          "act as an admin; state admin_email"])
    return hosted


def _person(site: Site, login: str) -> Any:
    from .errors import ModelError

    person = site.persons.get(login)
    if person is None:
        raise ModelError([f"no person {login} in site {site.info.name}"])
    return person


def onboard_inputs(site: Site, login: str) -> dict[str, Any]:
    """What onboarding writes at the provider: the user, the uid range to allocate from (or
    the row's pin), the POSIX account (gid = uid), the keys, the profile's groups."""
    from .errors import ModelError
    from .people import backend, person_profile

    if backend(site) == "local":
        raise ModelError([f"site {site.info.name}: its people are local accounts, which "
                          "fundament converge makes from persons.yml; there is no onboarding"])
    hosted, person = _require(site), _person(site, login)
    if not person.enabled:
        raise ModelError([f"person {login}: has left; onboarding is for an active person"])
    profile = person_profile(site, login)
    retired = sorted(r.uid for r in site.people.retired_uids)
    return {
        "provider": hosted.name, "admin_email": hosted.admin_email,
        "key_ref": admin_key_ref(hosted.name),
        "login": login, "primary_email": primary_mail(site, login),
        # The address of an earlier version, renamed away and then removed as an alias.
        "legacy_address": legacy_address(site, login),
        "given": person.given, "family": person.family,
        "uid": person.uid, "id_range": list(hosted.id_range), "retired_uids": retired,
        "home": DEFAULT_HOME.format(login=login), "shell": DEFAULT_SHELL,
        "keys": list(person.keys),
        "groups": [group_mail(site, g) for g in profile.groups],
        "password_ref": f"person/{ref_entity(login)}/initial-password",
    }


def offboard_inputs(site: Site, login: str) -> dict[str, Any]:
    """What offboarding does: suspend the user at the provider, drop its groups, sign it out;
    then each sso service whose type ends sessions by mail or login, with that key."""
    hosted = _require(site)
    cat = site.catalogue
    revokes = []
    for svc in sorted(site.services.values(), key=lambda s: s.name):
        sso = cat.service_types[svc.type].sso if svc.type in cat.service_types else None
        revoke = (sso or {}).get("session_revoke")
        if revoke is None:
            continue
        from .query import providers

        for host in providers(site, svc.name):
            port = svc.endpoints[0].ports.first if svc.endpoints else None
            revokes.append({"service": svc.name, "type": svc.type, "host": host,
                            "port": port, "by": revoke["by"], "login": login,
                            "mail": primary_mail(site, login)})
    # The provider shows a role's membership alone, never what the role holds.
    held = {group_mail(site, g.name): f"role {g.name} holds {', '.join(g.holds)}"
            for g in site.identity.groups.values() if g.holds}
    return {"provider": hosted.name, "admin_email": hosted.admin_email,
            "key_ref": admin_key_ref(hosted.name),
            "login": login, "primary_email": primary_mail(site, login),
            "legacy_address": legacy_address(site, login), "revokes": revokes
            } | ({"holds": held} if held else {})


def _gids_above_the_block_are_the_hosts(idmap) -> bool:
    """Whether identity gid rows, from the first number above the node's default block to the
    highest id, leave no gap: a group number the provider gave is then the same inside."""
    reach = PVE_ID_BASE + PVE_ID_BLOCK
    for kind, inside, outside, count in sorted(idmap, key=lambda row: row[1]):
        if kind == "gid" and inside == outside and inside <= reach:
            reach = max(reach, inside + count)
    return reach > ID_TOP


def unprivileged_client_findings(site: Site) -> list[str]:
    """Loads; reported by `fundament check`. On a hosted directory a group's number is the
    provider's, far above any range a site would map into a container, and a user namespace
    accepts only the mapped ids in the calls that set a process's groups: a login whose groups
    include one is refused in an unprivileged container that runs the client. It stays listed
    unless the container's gid map holds every number the provider can give: one identity row
    from the first id above the node's default block to the highest."""
    from .entitlements import unprivileged_container
    from .guests import guest
    from .people import hosted_client

    out = []
    for host in sorted(site.hosts):
        if not hosted_client(site, host) or not unprivileged_container(site, host):
            continue
        if _gids_above_the_block_are_the_hosts(guest(site, host).options["idmap"]):
            continue
        out.append(f"host {host}: the directory client runs in an unprivileged container, and "
                   "the hosted directory's group numbers are the provider's, which the "
                   "container's id map does not hold, so a login whose groups include one "
                   "is refused; make it a virtual machine or a privileged container "
                   "(`unprivileged: false`), take its client away (its class says "
                   "`directory_client: none`), or state the whole map under `idmap` in its "
                   "placement: `{type: uid, inside: 0, outside: 100000, count: 65536}`, "
                   "`{type: gid, inside: 0, outside: 100000, count: 65536}` and "
                   f"`{{type: gid, inside: {PVE_ID_BASE + PVE_ID_BLOCK}, outside: "
                   f"{PVE_ID_BASE + PVE_ID_BLOCK}, count: "
                   f"{ID_TOP - PVE_ID_BASE - PVE_ID_BLOCK + 1}}}`")
    return out
