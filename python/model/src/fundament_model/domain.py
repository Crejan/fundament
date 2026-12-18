"""What a site's base domain derives: `base_domain` is the one entry a domain change is.

A value in `site.yml`, `segments.yml` or `persons.yml` that is the base domain spelled in
another form (the Kerberos realm, the directory's search bases, the admin's mail, the
public zone, the captive portal's URLs, a person's mail) is derived where the site states
nothing, and a stated value wins. A stated value that equals its derivation is named
redundant (`redundant_findings`), so a site drops them in one pass. The definition:
`doc/model/names.md#one-domain`.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit

from .entities import Person, Segment, Site
from .people import active_deliveries

# The mail local part the provider's admin account derives to: `admin@<base domain>`.
ADMIN_LOCAL = "admin"
# Where the appliance's captive portal ends a login (the appliance's own path).
PORTAL_LOGOUT = "/?do=logout"


def kerberos_realm(base_domain: str) -> str:
    return base_domain.upper()


def base_dn(base_domain: str) -> str:
    """`dc=example,dc=org` of `example.org`."""
    return ",".join(f"dc={label}" for label in base_domain.split("."))


def provider_derivations(spec: dict[str, Any], base_domain: str) -> dict[str, str]:
    """The fields of a provider that the base domain derives where the site states none."""
    kind = spec.get("type")
    admin = f"{ADMIN_LOCAL}@{base_domain}"
    if kind == "hosted-ldap":
        return {"users": f"ou=Users,{base_dn(base_domain)}",
                "groups": f"ou=Groups,{base_dn(base_domain)}", "admin_email": admin}
    if kind == "oidc-issuer" and spec.get("groups_api") is not None:
        return {"admin_email": admin, "group_domain": base_domain}
    if kind == "public-dns":
        return {"zone": base_domain}
    return {}


def _same(stated: Any, derived: str) -> bool:
    return isinstance(stated, str) and stated.lower() == derived.lower()


def derive_providers(providers: dict[str, dict[str, Any]], base_domain: str, where: str
                     ) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """The providers with every field the site leaves out filled from the base domain, and
    one redundant line per field the site states as its derivation."""
    out: dict[str, dict[str, Any]] = {}
    redundant: list[str] = []
    for name, spec in providers.items():
        if not isinstance(spec, dict) or not base_domain:
            out[name] = spec
            continue
        filled = dict(spec)
        for key, derived in provider_derivations(spec, base_domain).items():
            if key not in spec:
                filled[key] = derived
            elif _same(spec[key], derived):
                redundant.append(redundant_line(f"{where} provider {name}", key, spec[key],
                                                 "base_domain"))
        out[name] = filled
    return out, redundant


def redundant_line(where: str, key: str, value: Any, source: str) -> str:
    return (f"{where}: {key} {value} is redundant, {source} derives it; leave it out unless "
            "the site means it to differ")


def portal_origin(zone: str, base_domain: str, port: int | None) -> str:
    return f"https://{zone}.{base_domain}" + (f":{port}" if port is not None else "")


def portal_sso(segments: dict[str, Segment], base_domain: str
               ) -> tuple[dict[str, Segment], list[str]]:
    """Each captive portal's `sso` with `origin` and `logout_return` filled: the origin is
    `https://<portal zone>.<base domain>[:<port>]`, the logout return the origin with the
    appliance's logout path. A stated origin that is that name over https, with or without
    the port, is redundant; so is a stated logout return that is its derivation."""
    out = dict(segments)
    redundant: list[str] = []
    for name, seg in segments.items():
        sso = (seg.portal or {}).get("sso")
        if sso is None or not base_domain:
            continue
        where = f"segment {name} portal sso"
        stated = dict(sso)
        port = stated.get("port")
        derived = portal_origin(seg.portal["zone"], base_domain, port)
        origin = stated.get("origin")
        if origin is None:
            origin = derived
        elif origin == derived:
            redundant.append(redundant_line(where, "origin", origin,
                                            "the portal zone and base_domain"))
        else:
            parts = urlsplit(origin)
            bare = portal_origin(seg.portal["zone"], base_domain, None)
            if port is None and parts.scheme == "https" and parts.port is not None \
                    and origin == f"{bare}:{parts.port}":
                redundant.append(
                    f"{where}: origin {origin} is redundant, the portal zone and base_domain "
                    f"derive it; state `port: {parts.port}` instead")
        logout = stated.get("logout_return")
        derived_logout = f"{origin}{PORTAL_LOGOUT}"
        if logout is None:
            logout = derived_logout
        elif logout == derived_logout:
            redundant.append(redundant_line(where, "logout_return", logout, "origin"))
        filled = {**stated, "origin": origin, "logout_return": logout}
        filled.pop("port", None)
        out[name] = replace(seg, portal={**seg.portal, "sso": filled})
    return out, redundant


PROXY_LOGOUT = "fundament.edge.nginx_reverse_proxy.nginx_reverse_proxy_index_logout_url"


def portal_logout(site: Site, host: str) -> str | None:
    """The one captive portal's logout return, which the proxy's landing page links as its
    logout; None where the site has none or several."""
    found = {seg.portal["sso"]["logout_return"] for seg in site.segments.values()
             if seg.portal and "sso" in seg.portal}
    return next(iter(found)) if len(found) == 1 else None


# Role options no binding owns, whose value a level may state and which take this where no
# level does (`profile_table.level_values`, level `derived`): `<role>.<option>` -> the value.
DERIVED_INPUTS = {PROXY_LOGOUT: portal_logout}


def _mail_is_required(site: Site, person: Person) -> bool:
    """A delivery of the person's profile addresses a person by mail: the site states it, as
    the load asks, and it is no copy of the derivation."""
    profile = site.people.profiles.get(person.profile or site.people.default_profile or "")
    active = active_deliveries(site)
    return profile is not None and any(
        on and d in active and active[d].needs_mail for d, on in profile.deliveries.items())


def redundant_findings(site: Site) -> tuple[str, ...]:
    """The stated values that equal what the base domain derives, as lines of
    `Site.findings`: site.yml's realm, a provider's fields, a portal's URLs (found at the
    load), a role input a level states that equals its derivation (`DERIVED_INPUTS`) and a
    person's mail where no delivery needs it stated. A part's load says nothing: its site
    does."""
    if site.part is not None:
        return ()
    from .profile_table import level_values  # profile_table imports this module

    base = site.info.base_domain
    out = list(site.info.redundant)
    for host in sorted(site.hosts):
        for key, derive in DERIVED_INPUTS.items():
            stated = level_values(site, host)[0].get(key)
            if stated is not None and stated.level != "derived" \
                    and stated.value == derive(site, host) and stated.value != "":
                out.append(redundant_line(f"host {host}", key.rpartition(".")[2], stated.value,
                                          "the captive portal's logout_return"))
    from .hosted import derived_local, hosted_ldap

    hosted = hosted_ldap(site) is not None
    for login, person in sorted(site.persons.items()):
        local = derived_local(person) if hosted else login
        if person.mail and local and _same(person.mail, f"{local}@{base}") \
                and not _mail_is_required(site, person):
            out.append(redundant_line(f"persons.yml person {login}", "mail", person.mail,
                                      "base_domain and the " + ("names" if hosted else "login")))
    return tuple(out)
