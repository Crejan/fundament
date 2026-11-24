"""step-ca: the site's online signer under the site CA, as the model derives it.

One `ca` service per site, on one host, on a site whose CA is on. Its provisioners derive:
`login` (OIDC at the site's issuer, a person's first VPN certificate), renewal by mTLS
(step-ca's own, nothing to state), `acme` (on, unused until a site points a client at it) and
`revoke` (a key on the CA host that signs revocation tokens and nothing else). Its CRL reaches
every relying party the model knows: the appliance's trust area at converge, the NFS-over-TLS
servers by converge and a timer. A host certificate (fundament.linux.host_tls) renews there.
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
ACME_PROVISIONER = "acme"
REVOKE_PROVISIONER = "revoke"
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


def admitted(site: Site) -> dict[str, str]:
    """mail -> login of every person a VPN certificate may name: the same rule the
    controller's issuance applies (vpn_identity), so the OIDC template refuses the rest."""
    from .people import vpn_identity

    out: dict[str, str] = {}
    for person in sorted(site.persons.values(), key=lambda p: p.login):
        try:
            login, mails = vpn_identity(site, person.login)
        except ModelError:
            continue
        out[mails[0]] = login
    return out


def tls_hosts(site: Site) -> list[str]:
    """Every host that holds a host certificate (fundament.linux.host_tls): the ones that may
    renew at the signer (host_tls_renewal daemon, set per class)."""
    from .bindings import host_tls

    return [h for h in sorted(site.hosts) if host_tls(site, h)]


def crl_parties(site: Site) -> list[str]:
    """The Linux hosts that check client certificates against the CRL: every NFS server of
    an xprtsec share (the appliance takes it through its trust area)."""
    from .bindings import tls_shares

    if signer(site) is None:
        return []
    return [h for h in sorted(site.hosts) if tls_shares(site, h)[0]]


def root_fingerprint(site: Site) -> str:
    """The root's SHA-256 over its DER, hex: what `step ca bootstrap --fingerprint` takes."""
    if site.site_ca_cert is None:
        return ""
    cert = x509.load_pem_x509_certificate(site.site_ca_cert.encode("ascii"))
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
        "provisioners": {
            "person": LOGIN_PROVISIONER if params["oidc"] else "",
            "acme": ACME_PROVISIONER,
        },
        "vpn_days": params["vpn_days"],
        # step ca renew --daemon renews at two thirds of the lifetime by default.
        "renew_after": "2/3",
        "crl_url": crl_url(site),
    }


def check_ca(site: Site) -> list[str]:
    """One ca per site, on one host, under the site CA; a login provisioner needs an
    issuer."""
    from .idp import has_issuer

    problems: list[str] = []
    services = ca_services(site)
    if len(services) > 1:
        problems.append(f"services {', '.join(s.name for s in services)}: one ca per site")
    for svc in services:
        where = f"service {svc.name}"
        if not site.info.site_ca:
            problems.append(f"{where}: a ca signs under the site CA; site.yml site_ca: true")
        if len(providers(site, svc.name)) != 1:
            problems.append(f"{where}: one host provides a ca (provided_by: {{host: ...}})")
        if svc.params["oidc"] and not has_issuer(site):
            problems.append(f"{where}: the login provisioner signs a person in at the site's "
                            "issuer and the site has none (an idp service or an oidc-issuer "
                            "provider); or set oidc: false")
    return problems


def flows(site: Site) -> list[tuple[str, dict]]:
    """Who reaches the signer on https: the vpn segments' people (first certificate,
    renewal) and the hosts with a host certificate (the servers' CRL, a host's own renewal). The
    appliance fetches its CRL itself, and its own traffic leaves it unfiltered."""
    found = signer(site)
    if found is None:
        return []
    sources: list[tuple[str, Ref]] = [
        (seg.name, Ref("segment", seg.name)) for seg in site.segments.values()
        if seg.members is not None]
    sources += [(h, Ref("host", h)) for h in tls_hosts(site) if h != found.host]
    out = []
    for label, source in sources:
        out.append((f"{CA_TYPE}-{found.service}-{label}", dict(
            source=source, target=Ref("service", found.service), origin=CA_TYPE,
            hosts=(found.host,), endpoints=("https",),
            description=f"{label} reaches the signer {found.service}.")))
    return out
