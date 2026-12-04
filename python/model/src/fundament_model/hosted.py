"""hosted-dir: a site whose people live in a hosted workspace directory. Hosts read users,
groups and keys live over the provider's LDAP; web services sign in at the provider's OIDC
issuer. Both are `site.yml` providers: `hosted-ldap` and `oidc-issuer`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ._check import ref_entity
from .entities import FIRST_ID, Site

HOSTED_LDAP = "hosted-ldap"
OIDC_ISSUER = "oidc-issuer"
# Where an issuer's ID token carries no groups, the gate asks the vendor's group API.
GROUPS_APIS = frozenset({"google"})
_LDAPS = re.compile(r"ldaps://[A-Za-z0-9.-]+(:\d+)?")
_DN = re.compile(r"[A-Za-z]+=[^,=]+(,[A-Za-z]+=[^,=]+)*")
_HTTPS = re.compile(r"https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?")
_MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]+")
_CUSTOMER = re.compile(r"C[0-9A-Za-z]+")
_DOMAIN = re.compile(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


@dataclass(frozen=True)
class HostedLdap:
    name: str  # the provider's name in site.yml
    uri: str  # ldaps://...
    users: str  # the user search base
    groups: str  # the group search base
    id_range: tuple[int, int]  # the uids and gids the provider hands out
    admin_email: str | None = None  # the admin the people actions act as


@dataclass(frozen=True)
class ExternalIssuer:
    name: str
    issuer: str  # the issuer URL
    groups_api: str | None  # google: groups come from the vendor's API, not a claim
    admin_email: str | None  # the account the group API impersonates
    group_domain: str | None  # a group's mail is <group>@<group_domain>
    customer_id: str | None = None  # the workspace's customer id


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
                      spec.get("admin_email"))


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
                          spec.get("admin_email"), spec.get("group_domain"),
                          spec.get("customer_id"))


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
    for name, spec in _of(site, OIDC_ISSUER):
        where = f"site {site.info.name} provider {name}"
        if not _HTTPS.fullmatch(str(spec.get("issuer", ""))):
            problems.append(f"{where}: issuer is an https URL")
        if "customer_id" in spec and not _CUSTOMER.fullmatch(str(spec["customer_id"])):
            problems.append(f"{where}: customer_id is the workspace's customer id (C...)")
        api = spec.get("groups_api")
        if api is None:
            for key in ("admin_email", "group_domain", "customer_id"):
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


def primary_mail(site: Site, login: str) -> str:
    """A person's primary address at the provider: the row's mail when it lies in the base
    domain, else <login>@<base domain>."""
    person = site.persons.get(login)
    if person is not None and person.mail and person.mail.endswith(f"@{site.info.base_domain}"):
        return person.mail
    return f"{login}@{site.info.base_domain}"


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
            "login": login, "primary_email": primary_mail(site, login), "revokes": revokes
            } | ({"holds": held} if held else {})

