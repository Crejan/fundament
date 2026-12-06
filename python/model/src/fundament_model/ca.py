"""step-ca: the site's online signer of persons' VPN certificates, as the model derives it.

One `ca` service per site, on one host: an intermediate under the VPN CA, the root of its own
that the IKEv2 responder alone trusts, so nothing it issues passes as a host's or a service's
certificate and no certificate of the site CA is a VPN credential. Its provisioners derive:
`login` (a person's own sign-in, where the answer on their segments can travel with it),
renewal by mTLS (step-ca's own, nothing to state) and `revoke` (a key on the CA host that
signs revocation tokens and nothing else). Its CRL reaches the appliance at converge.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import serialization

from .entities import Ref, Service, Site
from .errors import ModelError
from .query import endpoint_segments, fqdn, name_on, providers
from .resolve import host_addresses, site_addresses

CA_TYPE = "ca"
# The provisioner names a client names: the contract `fundament ca client-config` prints.
LOGIN_PROVISIONER = "login"
REVOKE_PROVISIONER = "revoke"
# A JWK key on the CA host that signs the one request of a person's enrolment, so that the
# certificate is the signer's and renews at the signer.
ENROL_PROVISIONER = "enrol"
# step-ca serves its CRL here; `?pem` answers PEM instead of DER.
CRL_PATH = "/1.0/crl"


@dataclass(frozen=True)
class Signer:
    service: str
    host: str
    name: str  # what clients dial and the CA's TLS certificate carries
    url: str
    port: int


def ca_services(site: Site) -> list[Service]:
    return [s for s in site.services.values() if s.type == CA_TYPE]


def signer(site: Site) -> Signer | None:
    """The site's one `ca` service with its host, name and URL; None without one."""
    found = [s for s in ca_services(site) if providers(site, s.name)]
    if not found:
        return None
    svc = found[0]
    host = providers(site, svc.name)[0]
    ep = next(e for e in svc.endpoints if e.name == "https")
    addrs = site_addresses(site)
    segments = endpoint_segments(addrs, ep, host)
    name = next((n for seg in segments if (n := name_on(site, host, seg))), None) \
        or fqdn(site, host) or next((a.address for a in host_addresses(addrs, host)
                                     if a.segment in segments), host)
    port = ep.ports.first
    url = f"https://{name}" + ("" if port == 443 else f":{port}")
    return Signer(svc.name, host, str(name), url, port)


def crl_url(site: Site) -> str:
    """Where a relying party fetches the signer's CRL, PEM; empty without a signer."""
    found = signer(site)
    return f"{found.url}{CRL_PATH}?pem" if found else ""


def login_kind(site: Site) -> str | None:
    """How a sign-in at the signer says whom a segment admits: `model`, a local site, whose
    memberships the converge renders; `token`, a directory site with its own IdP, whose token
    names the groups; None where no sign-in derives: no ca service or `oidc: false`, no
    issuer, a directory site at an external issuer, a hosted directory."""
    from .hosted import external_issuer
    from .idp import has_issuer, idp_service
    from .people import backend

    if not any(s.params["oidc"] and providers(site, s.name) for s in ca_services(site)):
        return None
    kind = backend(site)
    if kind == "local":
        return "model" if has_issuer(site) else None
    if kind == "directory" and idp_service(site) is not None and external_issuer(site) is None:
        return "token"
    return None


def login_data(site: Site) -> dict[str, Any]:
    """What the sign-in's certificate template reads: `persons`, mail -> login of every
    enabled person (on a local site, of those a segment admits), and `segments`, each that
    takes certificates with its identities' domain and who it admits: `logins` where the
    model answers, else `groups`, one of which the token must name."""
    from .people import persons
    from .vpn import admitting, certificate_segments, segment_domain, segment_groups, vpn_mail

    model = login_kind(site) == "model"
    everyone = sorted(persons(site), key=lambda p: p.login)
    held = {p.login: admitting(site, p.login) for p in everyone} if model else {}
    return {
        "persons": {vpn_mail(site, p): p.login for p in everyone
                    if not model or held[p.login]},
        "segments": [{
            "domain": segment_domain(site, segment),
            "logins": [login for login, admits in held.items() if segment in admits],
            "groups": [] if model else segment_groups(site, segment),
        } for segment in certificate_segments(site)],
    }


def root_fingerprint(site: Site) -> str:
    """The VPN CA's SHA-256 over its DER, hex: what `step ca bootstrap --fingerprint` takes."""
    if site.site_ca_vpn is None:
        return ""
    cert = x509.load_pem_x509_certificate(site.site_ca_vpn.encode("ascii"))
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def client_config(site: Site) -> dict[str, Any]:
    """What a person's device needs to enrol and renew: the contract a tool outside the
    product (or a site's device management) relies on."""
    found = signer(site)
    if found is None:
        raise ModelError([f"site {site.info.name}: no ca service"])
    params = site.services[found.service].params
    return {
        "ca_url": found.url,
        "root_fingerprint": root_fingerprint(site),
        "provisioners": {"person": LOGIN_PROVISIONER if login_kind(site) else ""},
        "vpn_days": params["vpn_days"],
        # step ca renew --daemon renews at two thirds of the lifetime by default.
        "renew_after": "2/3",
        "crl_url": crl_url(site),
    }


def check_ca(site: Site) -> list[str]:
    """One ca per site, on one host; on a local site a login provisioner needs an issuer.
    Elsewhere a sign-in derives only where it can say whom a segment admits (login_kind)."""
    from .idp import has_issuer
    from .people import backend

    problems: list[str] = []
    services = ca_services(site)
    if len(services) > 1:
        problems.append(f"services {', '.join(s.name for s in services)}: one ca per site")
    for svc in services:
        where = f"service {svc.name}"
        if len(providers(site, svc.name)) != 1:
            problems.append(f"{where}: one host provides a ca (provided_by: {{host: ...}})")
        if svc.params["oidc"] and backend(site) == "local" and not has_issuer(site):
            problems.append(f"{where}: the login provisioner signs a person in at the site's "
                            "issuer and the site has none (an idp service or an oidc-issuer "
                            "provider); or set oidc: false")
    return problems


def flows(site: Site) -> list[tuple[str, dict]]:
    """Who reaches the signer on https: the people of the segments that take certificates
    (a first certificate, renewal). An appliance fetches its CRL itself, and its own traffic
    leaves it unfiltered; a Linux responder does too, and the signer's firewall admits it."""
    from .vpn import box_segments, certificate_segments

    found = signer(site)
    if found is None:
        return []
    out = []
    for segment in certificate_segments(site):
        out.append((f"{CA_TYPE}-{found.service}-{segment}", dict(
            source=Ref("segment", segment), target=Ref("service", found.service),
            origin=CA_TYPE, hosts=(found.host,), endpoints=("https",),
            description=f"{segment} reaches the signer {found.service}.")))
    # A Linux responder fetches its CRL itself, over the host's own address.
    for host in sorted(site.hosts):
        if site.hosts[host].kind != "appliance" and host != found.host and box_segments(site, host):
            out.append((f"{CA_TYPE}-{found.service}-{host}", dict(
                source=Ref("host", host), target=Ref("service", found.service),
                origin=CA_TYPE, hosts=(found.host,), endpoints=("https",),
                description=f"{host} fetches the signer's revocation list.")))
    return out
