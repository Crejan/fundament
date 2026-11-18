"""hosted-dir: a site whose people live in a hosted workspace directory. Hosts read users,
groups and keys live over the provider's LDAP; web services sign in at the provider's OIDC
issuer. Both are `site.yml` providers: `hosted-ldap` and `oidc-issuer`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .entities import FIRST_ID, Site

HOSTED_LDAP = "hosted-ldap"
OIDC_ISSUER = "oidc-issuer"
# Where an issuer's ID token carries no groups, the gate asks the vendor's group API.
GROUPS_APIS = frozenset({"google"})
_LDAPS = re.compile(r"ldaps://[A-Za-z0-9.-]+(:\d+)?")
_DN = re.compile(r"[A-Za-z]+=[^,=]+(,[A-Za-z]+=[^,=]+)*")
_HTTPS = re.compile(r"https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?")
_MAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]+")
_DOMAIN = re.compile(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+")


@dataclass(frozen=True)
class HostedLdap:
    name: str  # the provider's name in site.yml
    uri: str  # ldaps://...
    users: str  # the user search base
    groups: str  # the group search base
    id_range: tuple[int, int]  # the uids and gids the provider hands out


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
                      (int(rng.get("first", 0)), int(rng.get("last", 0))))


def external_issuer(site: Site) -> ExternalIssuer | None:
    """The site's external OIDC issuer, if it states one."""
    found = _of(site, OIDC_ISSUER)
    if not found:
        return None
    name, spec = found[0]
    return ExternalIssuer(name, str(spec["issuer"]), spec.get("groups_api"),
                          spec.get("admin_email"), spec.get("group_domain"))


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
