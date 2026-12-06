"""The identity provider as the model derives it: issuer, federation, clients, the accounts
it must treat as non-interactive (`idp/engine.md`, `clients.md` 3.1, `federation.md`).

Clients derive, none is declared but an external relying party: (a) a proxy that gates a
publication with `auth: oidc`, (b) a service whose type declares `sso`, (c) a guest
segment's portal with `sso`, (d) `identity.yml` relying parties. Every client carries
the product-managed marker so the IdP's converge removes only what the product made.
A gate's and an sso client's name is its id under the site's own IdP; an external issuer
assigns the id, which the store holds beside the secret.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ._check import ref_entity
from .entities import ACCESS_ALL, MANAGED_MARKER, Service, Site
from .errors import ModelError
from .hosted import external_issuer
from .people import (
    active_accounts,
    active_grants,
    directory_services,
    recovery_group,
    standing_groups,
)
from .query import endpoint_segments, name_on, providers, realm_name
from .resolve import host_addresses, site_addresses

IDP_TYPE = "idp"
# Where an OIDC gate on the serving host receives the IdP's answer; the edge's product path.
GATE_CALLBACK = "/oauth2/callback"


@dataclass(frozen=True)
class Issuer:
    url: str
    account_url: str
    realm: str


@dataclass(frozen=True)
class Federation:
    url: str  # ldaps://<directory host>:<port>
    base_dn: str
    users_dn: str
    groups_dn: str
    bind_account: str
    bind_ref: str  # the bind account's password ref
    groups: tuple[str, ...]


@dataclass(frozen=True)
class Client:
    id: str  # the client's name; the id it signs in with where `id_ref` is None
    kind: str  # gate, sso, portal, relying-party
    protocol: str  # oidc or saml
    confidential: bool
    secret_ref: str | None
    redirect_uris: tuple[str, ...]
    web_origins: tuple[str, ...]
    post_logout_uris: tuple[str, ...]
    root_url: str | None
    groups_claim: bool
    service_account_roles: tuple[str, ...]
    attributes: dict[str, str] = field(default_factory=lambda: {MANAGED_MARKER: "true"})
    saml: dict[str, Any] | None = None  # acs, entity_id, name_id, signed_requests, mappers
    id_ref: str | None = None  # `client_id_ref` of a gate or sso client


def idp_service(site: Site) -> Service | None:
    """The site's one `idp` service with a provider, if any."""
    found = [s for s in site.services.values() if s.type == IDP_TYPE and providers(site, s.name)]
    return found[0] if found else None


def has_issuer(site: Site) -> bool:
    """The site signs in at an issuer: its own IdP or an external one (hosted-dir)."""
    return idp_service(site) is not None or external_issuer(site) is not None


def client_id_ref(site: Site, service: str) -> str | None:
    """The slot of the id a gate or sso service signs in with: an external issuer assigns it.
    None under the site's own IdP, whose converge makes the client under the service's name."""
    return f"service/{service}/oidc-client-id" if external_issuer(site) else None


def idp_recovery_group(site: Site) -> str | None:
    """The entitlement whose membership is a recovery window (K10)."""
    return recovery_group(site) or None


def _fqdn(site: Site, name: str) -> str:
    return f"{name}.{site.info.base_domain}"


def _public(svc: Service):
    """The service's public publication: the first one not bound to a segment."""
    return next((p for p in svc.publish if p.listen is None), None)


def idp_issuer(site: Site) -> Issuer:
    """The issuer URL; an external issuer's has no account console and no realm."""
    external = external_issuer(site)
    if external is not None:
        return Issuer(external.issuer.rstrip("/"), "", "")
    svc = idp_service(site)
    if svc is None or _public(svc) is None:
        raise ModelError([f"site {site.info.name}: no idp service with a public publication"])
    realm = svc.params["realm"]
    url = f"https://{_fqdn(site, _public(svc).names[0])}/realms/{realm}"
    return Issuer(url, f"{url}/account", realm)


def _base_dn(site: Site) -> str:
    return ",".join(f"dc={label}" for label in site.info.base_domain.split("."))


def idp_federation(site: Site) -> Federation:
    """How the IdP reads the directory: live, over LDAPS, with its own bind account."""
    svc = idp_service(site)
    directories = directory_services(site)
    if svc is None or not directories:
        raise ModelError([f"site {site.info.name}: no idp and directory to federate"])
    directory = site.services[directories[0]]
    stype = site.catalogue.service_types[directory.type]
    host = providers(site, directory.name)[0]
    ep = next(e for e in directory.endpoints if e.name == "ldaps")
    addrs = site_addresses(site)
    segment = endpoint_segments(addrs, ep, host)[0]
    # The directory's certificate names its realm name.
    name = realm_name(site, host) or name_on(site, host, segment) or next(
        a.address for a in host_addresses(addrs, host) if a.segment == segment)
    bind = next(a for a in site.catalogue.service_types[IDP_TYPE].accounts.values()
                if a.kind == "bind")
    base = _base_dn(site)
    return Federation(
        url=f"ldaps://{name}:{ep.ports.first}", base_dn=base,
        users_dn=f"{stype.directory['users']},{base}",
        groups_dn=f"{stype.directory['groups']},{base}", bind_account=bind.name,
        bind_ref=f"account/{ref_entity(bind.name)}/password",
        groups=tuple(sorted(site.identity.groups)))


def idp_noninteractive(site: Site) -> tuple[str, ...]:
    """Every account the IdP must treat as a machine's: never prompted, never a person."""
    return tuple(sorted(active_accounts(site)))


def gate_services(site: Site) -> list[str]:
    """The services that gate their own publication with `auth: oidc`."""
    return sorted(s.name for s in site.services.values()
                  if any(p.auth[0] == "oidc" for p in s.publish))


def sso_services(site: Site, confidential: bool = False) -> list[str]:
    """The services whose type declares `sso` (only confidential clients when asked); the ca
    only where a sign-in at the signer derives (ca.login_kind); under
    an external issuer without the types that sign in at the site's own IdP only."""
    from .ca import CA_TYPE, login_kind

    cat = site.catalogue
    external = external_issuer(site) is not None
    return sorted(s.name for s in site.services.values()
                  if s.type in cat.service_types and (sso := cat.service_types[s.type].sso)
                  and providers(site, s.name)
                  and not (s.type == CA_TYPE and login_kind(site) is None)
                  and not (external and sso["own_idp_only"])
                  and not (confidential and sso["public"]))


def _origin(url: str) -> str:
    scheme, _, rest = url.partition("://")
    return f"{scheme}://{rest.split('/')[0]}"


def clients(site: Site) -> tuple[list[Client], list[str]]:
    """Every client the IdP carries, and the refusals of `clients.md` 3.1."""
    problems: list[str] = []
    out: list[Client] = []
    has_idp = has_issuer(site)
    external = external_issuer(site)
    engine_issued = external is None
    google = external is not None and external.groups_api == "google"
    cat = site.catalogue
    for gate in gate_services(site):
        pubs = [p for p in site.services[gate].publish if p.auth[0] == "oidc"]
        if not has_idp:
            problems.append(f"service {gate}: gates a publication with auth oidc, but the "
                            "site has no idp service")
        if not has_idp:
            continue
        names = [_fqdn(site, n) for p in pubs for n in (*p.names, *p.aliases)]
        out.append(Client(
            id=gate, kind="gate", protocol="oidc", confidential=True,
            secret_ref=f"service/{gate}/oidc-client-secret",
            redirect_uris=tuple(f"https://{n}{GATE_CALLBACK}" for n in dict.fromkeys(names)),
            web_origins=tuple(f"https://{n}" for n in dict.fromkeys(names)),
            post_logout_uris=(), root_url=f"https://{names[0]}", groups_claim=True,
            service_account_roles=(), id_ref=client_id_ref(site, gate)))
    if not has_idp:
        # Without an IdP no client derives; a gate that needs one is the one refusal.
        return [], problems
    from .ca import CA_TYPE, login_kind

    for name in sso_services(site):
        svc = site.services[name]
        sso = cat.service_types[svc.type].sso
        if sso.get("loopback"):
            # step-ca: the person's step CLI receives the answer on its own loopback; the
            # signer hands the client's id and secret to it (an installed app's client).
            loop = f"http://{sso['loopback']}"
            out.append(Client(
                id=name, kind="sso", protocol="oidc", confidential=not sso["public"],
                secret_ref=None if sso["public"] else f"service/{name}/oidc-client-secret",
                redirect_uris=(loop, f"{loop}/*"), web_origins=(), post_logout_uris=(),
                # The signer's template reads the segments' groups where the model has none.
                root_url=None, groups_claim=sso["groups"] or (svc.type == CA_TYPE
                                                              and login_kind(site) == "token"),
                service_account_roles=(), id_ref=client_id_ref(site, name)))
            continue
        if not svc.publish:
            problems.append(f"service {name}: its type declares sso, but it has no "
                            "publication to derive the client's URLs from")
            continue
        pub = svc.publish[0]
        origin = f"https://{_fqdn(site, pub.names[0])}"
        base = f"{origin}{pub.path or ''}"
        callback = sso["callback"]
        if google and sso.get("google_callback"):
            callback = sso["google_callback"]  # the type signs in through its google provider
        redirect = f"{base}/*" if sso["wildcard_redirect"] else f"{base}{callback}"
        account = sso["service_account"]
        out.append(Client(
            id=name, kind="sso", protocol="oidc", confidential=not sso["public"],
            secret_ref=None if sso["public"] else f"service/{name}/oidc-client-secret",
            redirect_uris=(redirect,), web_origins=(origin,),
            post_logout_uris=(f"{origin}{sso['logout_return']}",) if sso["logout_return"]
            else (), root_url=base, groups_claim=sso["groups"],
            service_account_roles=tuple(account["roles"]) if account else (),
            id_ref=client_id_ref(site, name)))
    for seg in site.segments.values():
        sso = (seg.portal or {}).get("sso")
        if sso is None:
            continue
        out.append(Client(
            id=f"portal-{seg.name}", kind="portal", protocol="oidc", confidential=True,
            # With an external issuer nothing in the product reads it: it goes onto the
            # appliance by hand.
            secret_ref=f"site/portal/{seg.name}/oidc-client-secret",
            redirect_uris=(sso["origin"],), web_origins=(_origin(sso["origin"]),),
            post_logout_uris=(sso["logout_return"],), root_url=sso["origin"],
            groups_claim=True, service_account_roles=()))
    for rp in site.identity.relying_parties.values():
        out.append(Client(
            id=rp.client_id, kind="relying-party", protocol=rp.protocol,
            confidential=rp.protocol == "oidc",
            secret_ref=f"site/relying-party/{rp.name}/client-secret"
            if rp.protocol == "oidc" and engine_issued else None,
            redirect_uris=(rp.acs,) if rp.protocol == "saml" else rp.redirect_uris,
            web_origins=(), post_logout_uris=(),
            root_url=None, groups_claim=rp.groups is None or bool(rp.groups),
            service_account_roles=(),
            saml={"acs": rp.acs, "entity_id": rp.entity_id, "name_id": rp.name_id,
                  "signed_requests": rp.signed_requests, "attributes": list(rp.attributes),
                  "groups": standing_groups(site, *rp.groups)
                  if rp.groups is not None else ACCESS_ALL}
            if rp.protocol == "saml" else None))
    ids = [c.id for c in out]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        problems.append(f"idp client {dup}: two clients derive this id")
    engine = (cat.service_types[IDP_TYPE].clients if IDP_TYPE in cat.service_types
              else None) or {}
    for client in out:
        if client.id in engine.get("reserved", ()):
            problems.append(f"idp client {client.id} ({client.kind}): the id of one of the "
                            "engine's built-in clients; rename the "
                            f"{'relying party' if client.kind == 'relying-party' else 'service'}")
    for client in out:
        for uri in client.redirect_uris:
            if uri.endswith("/*") and client.kind != "sso":
                problems.append(f"idp client {client.id}: a wildcard redirect is for a type "
                                "that declares one")
    return out, problems


def idp_clients(site: Site) -> list[Client]:
    return clients(site)[0]


def check_idp(site: Site) -> list[str]:
    """The idp binding against the site: a directory to federate, its publication, the
    recovery group, the passkey relying-party id; relying parties; the clients."""
    problems = clients(site)[1]
    groups = site.identity.groups
    cat = site.catalogue
    allowed = ((cat.service_types[IDP_TYPE].clients or {}).get("service_account_roles", ())
               if IDP_TYPE in cat.service_types else ())
    for stype in cat.service_types.values():
        account = (stype.sso or {}).get("service_account")
        bad = [r for r in (account or {}).get("roles", ()) if r not in allowed]
        if bad:
            problems.append(f"service type {stype.name} sso service_account: {', '.join(bad)} "
                            f"not among the idp's service account roles "
                            f"({', '.join(allowed) or 'none'})")
    external = external_issuer(site)
    for seg in site.segments.values():
        portal_groups = ((seg.portal or {}).get("sso") or {}).get("groups") or ()
        for group in portal_groups:
            if group not in groups:
                problems.append(f"segment {seg.name} portal sso: no identity group {group}")
        if portal_groups and external is not None and external.groups_api:
            # google-sso (operator, 2026-11-18): the portal admits the issuer's domain, its
            # client an internal app at the provider; no check runs between them.
            problems.append(
                f"segment {seg.name} portal sso: groups {', '.join(portal_groups)} on an "
                f"external issuer whose token carries no groups ({external.name}); the portal "
                "admits every account of the issuer's domain (its client is an internal app). "
                "A site that needs a group check there puts Dex in front of the provider")
    for rp in site.identity.relying_parties.values():
        for group in rp.groups or ():
            if group not in groups:
                problems.append(f"relying party {rp.name}: no identity group {group}")
    idps = [s for s in site.services.values() if s.type == IDP_TYPE]
    if len(idps) > 1:
        problems.append(f"services {', '.join(s.name for s in idps)}: one idp per site")
    external = external_issuer(site)
    if external is not None and idps:
        problems.append(f"site.yml provider {external.name}: an external issuer beside the "
                        f"idp service {idps[0].name}; one issuer per site")
    svc = idp_service(site)
    if svc is None:
        return problems
    where = f"service {svc.name}"
    if not directory_services(site):
        # A local user source for the IdP is a separate unit, built when a site asks
        # (decision 35 C4).
        problems.append(f"{where}: an idp federates a directory; this site has local users")
    public = _public(svc)
    if public is None:
        problems.append(f"{where}: an idp needs a public publication (the issuer's name)")
    params = svc.params
    group = params.get("recovery_group") or None
    if params.get("browser_flow") == "passkey-only" and group is None:
        problems.append(f"{where}: browser_flow passkey-only needs a recovery_group")
    # An entitlement is in no access rule (the identity check) and no profile seeds it
    # (the people check): its membership is a recovery window, never a login right.
    if group is not None and (group not in groups or groups[group].tier != "entitlement"):
        problems.append(f"{where}: recovery_group {group} is no entitlement group")
    if group is not None:  # a recovery window opens a login path, never a command
        for grant in sorted(active_grants(site).values(), key=lambda g: g.name):
            if grant.group == group:
                problems.append(f"grant {grant.name}: group {group} is the idp's recovery "
                                "group; it holds no grant")
    rp_id = (params.get("webauthn") or {}).get("rp_id")
    if public is not None and rp_id:
        fqdn = _fqdn(site, public.names[0])
        if fqdn != rp_id and not fqdn.endswith(f".{rp_id}"):
            problems.append(f"{where}: webauthn rp_id {rp_id} is neither the idp's public "
                            f"name {fqdn} nor a parent of it")
    return problems
