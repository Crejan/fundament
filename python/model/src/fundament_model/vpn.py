"""A person's VPN certificate: the segments that take one, whom each admits and the names it
carries (doc/adr/vpn-segment-group-is-asked-at-issuance.md).

Every way of issue asks here. On a local site the model answers who a segment's group holds;
elsewhere the directory's or Google's answer is `member_of`, and without it nothing is
answered, so a way of issue that forgets the question names no segment.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Collection
from dataclasses import dataclass
from typing import Any

from cryptography import x509

from .entities import Person, Site
from .errors import ModelError
from .hosted import admin_key_ref, group_mail, hosted_ldap, legacy_address, primary_mail
from .people import backend, converged, directory_services, realm, standing_groups
from .query import public_names, services_on
from .resolve import router, site_addresses

DOMAIN_LABEL = "vpn"
IKEV2 = "ikev2"  # the service type of the site's IKEv2 responder, on either kind of host
NOT_ASKED = "the holder of the memberships gave no answer"
# An IPsec segment's name stands as one label in its identities' domain.
LABEL = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")


@dataclass(frozen=True)
class VpnIdentity:
    """What a person's VPN certificate says."""
    login: str  # the subject
    mail: str
    segments: tuple[str, ...]  # those that admit the person, in the site's order
    names: tuple[str, ...]  # the mail, then one identity per segment


def vpn_domain(site: Site) -> str:
    """The domain of the segments' identities. No name of it is a mailbox."""
    return f"{DOMAIN_LABEL}.{site.info.base_domain}"


def segment_domain(site: Site, segment: str) -> str:
    return f"{segment}.{vpn_domain(site)}"


def identity(site: Site, login: str, segment: str) -> str:
    """The name that opens a segment's pool, and no other's."""
    return f"{login}@{segment_domain(site, segment)}"


def vpn_mail(site: Site, person: Person) -> str:
    """The mail name of a person's VPN certificate, which is the address a sign-in at the
    signer reports. On a hosted directory it is the person's one address; elsewhere the row's
    `mail`, else `<login>@<base domain>`, a name in a certificate with no mailbox behind it."""
    if hosted_ldap(site) is not None:
        return primary_mail(site, person.login)
    return person.mail or f"{person.login}@{site.info.base_domain}"


def responder_segments(site: Site, host: str) -> list[str]:
    """The vpn segments a managed Linux host terminates over IKEv2: it provides an `ikev2`
    service, and a segment's gateway row is on one of its `ipsec` interfaces."""
    h = site.hosts[host]
    if h.kind == "appliance" or not any(site.services[s].type == IKEV2
                                        for s in services_on(site, host)):
        return []
    table = {i.name: i for i in h.interfaces or ()}
    addrs = site_addresses(site)
    out = []
    for name, seg in site.segments.items():
        rec = router(site, addrs, name)
        if (seg.role == "vpn" and rec is not None and rec.owner == host
                and rec.interface in table and table[rec.interface].type == "ipsec"):
            out.append(name)
    return out


def terminated(site: Site, host: str) -> list[str]:
    """The vpn segments a host terminates over IPsec, with or without members: an appliance's
    gateway rows on its `ipsec` interface, a Linux host's as `responder_segments` says."""
    from .opnsense import ipsec_segments  # it derives the connections from this module

    if not any(i.type == "ipsec" for i in site.hosts[host].interfaces or ()):
        return []
    if site.hosts[host].kind == "appliance":
        return ipsec_segments(site, host)
    return responder_segments(site, host)


def ipsec_boxes(site: Site) -> list[str]:
    """The hosts that terminate IPsec for a vpn segment."""
    return [h for h in sorted(site.hosts) if terminated(site, h)]


def box_segments(site: Site, host: str) -> list[str]:
    """The vpn segments of a host that take certificates: with `members`, and gatewayed on
    one of its `ipsec` interfaces, whoever configures its IPsec. A segment without members
    admits nobody."""
    return [s for s in terminated(site, host) if site.segments[s].members is not None]


def certificate_segments(site: Site) -> list[str]:
    """The vpn segments that take certificates, in the site's order."""
    served = {s for host in site.hosts for s in box_segments(site, host)}
    return [name for name in site.segments if name in served]


def segment_groups(site: Site, segment: str) -> list[str]:
    """The groups that stand for a segment's members: the group, and every role that holds it."""
    members = site.segments[segment].members
    return standing_groups(site, members) if members is not None else []


def asked_groups(site: Site) -> list[str]:
    """Every group the holder of the memberships is asked about for one person."""
    return list(dict.fromkeys(g for s in certificate_segments(site)
                              for g in segment_groups(site, s)))


def vpn_person(site: Site, login: str) -> Person:
    found = site.persons.get(login)
    if found is None or not found.enabled:
        raise ModelError([f"no enabled person {login} in site {site.info.name}"])
    return found


def admitting(site: Site, login: str, member_of: Collection[str] | None = None
              ) -> tuple[str, ...]:
    """The segments that admit an enabled person now. `member_of` is the answer of the
    directory or of Google, asked at this moment; a local site's answer is the model's."""
    person = vpn_person(site, login)
    if backend(site) == "local":
        if member_of is not None:
            raise ModelError([f"person {login}: a local site's memberships are persons.yml's; "
                              "no other answer is taken"])
        held: Collection[str] = person.groups or ()
    elif member_of is None:
        raise ModelError([f"person {login}: which segments admit them is the answer of the "
                          "site's directory, and it was not asked"])
    else:
        held = member_of
    return tuple(s for s in certificate_segments(site)
                 if not set(segment_groups(site, s)).isdisjoint(held))


def vpn_identity(site: Site, login: str, member_of: Collection[str] | None = None
                 ) -> VpnIdentity:
    """The subject and names of a person's VPN certificate: the login, the person's mail (else
    `<login>@<base domain>`) and the identity of every segment that admits them. Refused for
    anyone not enabled, a departed person included, and for a person no segment admits."""
    segments = admitting(site, login, member_of)
    if not segments:
        raise ModelError([f"person {login}: no vpn segment that takes certificates admits them "
                          "(a segment's members)"])
    mail = vpn_mail(site, site.persons[login])
    return VpnIdentity(login, mail, segments,
                       (mail, *(identity(site, login, s) for s in segments)))


def bundle_member(site: Site) -> dict[str, str] | None:
    """The `vpn` member of a person's site bundle, in the formats' order: the name a client dials
    and the one the server authenticates as (the appliance's public name that takes persons),
    the VPN CA's certificate, the domain of the segments' identities and the online signer
    where a certificate renews. None where no segment takes certificates, and where the site has
    no online signer: a certificate's chain ends in the signer's intermediate and it renews
    there, so such a site's certificates come from the controller play, outside the enrolment.
    Raises ModelError with every reason a site that has a signer cannot name one VPN server yet."""
    from .ca import signer
    found = signer(site)
    if found is None or not certificate_segments(site):
        return None
    boxes = [row["host"] for row in appliances(site)]
    problems: list[str] = []
    if len(boxes) > 1:
        problems.append(f"hosts {', '.join(boxes)} all take persons over IKEv2; the bundle names "
                        "one VPN server")
    names = public_names(site, boxes[0]) if len(boxes) == 1 else []
    if len(boxes) == 1 and not names:
        problems.append(f"host {boxes[0]}: terminates IPsec and has no public name a client "
                        "could dial")
    if site.site_ca_vpn is None:
        problems.append("public/site/ca/vpn.pub is missing, the VPN CA of the bundle; "
                        "`fundament secret init` makes it, commit the file")
    try:
        ipaddress.ip_address(found.name)
        problems.append(f"service {found.service}: the signer's name {found.name} is an "
                        "address; a person's machine checks its TLS certificate against a "
                        "DNS name")
    except ValueError:
        pass
    if problems:
        raise ModelError(problems)
    assert site.site_ca_vpn is not None
    return {"server": names[0], "remote_id": names[0], "client_ca": site.site_ca_vpn,
            "domain": vpn_domain(site), "signer": found.url}


def responder_hybrid(site: Site, host: str) -> bool:
    """Whether the host's IKEv2 responder offers the hybrid key exchange (the classical
    X25519 one plus ML-KEM-768, RFC 9370): a managed Linux host whose OS definition says its
    strongSwan provides ML-KEM. An appliance never does: what OPNsense offers is its own fixed
    list, and its release 26.1 holds no ML-KEM entry."""
    h = site.hosts[host]
    definition = site.catalogue.os_definitions.get(h.os or "")
    return h.kind != "appliance" and definition is not None and definition.ike_ml_kem


def key_exchange_word(site: Site, host: str) -> str:
    """The site's word for the host's responder, `preferred` or `required`: the `key_exchange`
    param of its `ikev2` service."""
    words = {site.services[s].params["key_exchange"] for s in services_on(site, host)
             if site.services[s].type == IKEV2}
    return "required" if "required" in words else "preferred"


def bundle_key_exchange(site: Site) -> str | None:
    """`hybrid` or `classical`, what the one VPN server of a person's bundle offers; None where
    the bundle names no VPN server."""
    boxes = [row["host"] for row in appliances(site)]
    if len(boxes) != 1:
        return None
    return "hybrid" if responder_hybrid(site, boxes[0]) else "classical"


def key_exchange_problems(site: Site) -> list[str]:
    """A site that requires the hybrid exchange on a responder that cannot offer it: the
    responder would offer no proposal a client could take, and nobody would connect."""
    return [f"host {host}: its ikev2 service states key_exchange required, and its responder "
            "cannot offer the hybrid key exchange (its OS's strongSwan provides no ML-KEM, or "
            "it is an appliance); state preferred, or move the responder to an OS whose "
            "definition says ike_ml_kem"
            for host in sorted(site.hosts)
            if box_segments(site, host) and key_exchange_word(site, host) == "required"
            and not responder_hybrid(site, host)]


def holder_ask(site: Site, login: str) -> dict[str, Any]:
    """Who is asked for a person's memberships, and with what: nobody on a local site, the
    directory's first server over its own socket, or the hosted directory from the
    controller."""
    vpn_person(site, login)
    kind = backend(site)
    if kind == "local":
        return {"kind": "local", "host": ""}
    if kind != "directory":
        return {"kind": "hosted", "host": ""}
    info = realm(site)
    service = directory_services(site)[0]
    spec = site.catalogue.service_types[site.services[service].type].directory
    base = ",".join(f"dc={label}" for label in info.domain.split("."))
    return {"kind": "directory", "host": info.servers[0], "realm": info.name,
            "users": f"{spec['users']},{base}"}


def hosted_ask(site: Site, login: str) -> dict[str, Any]:
    """What the hosted directory is asked for a person: each standing group by its address."""
    vpn_person(site, login)
    hosted = hosted_ldap(site)
    if hosted is None or not hosted.admin_email:
        raise ModelError([f"site {site.info.name}: the memberships are read at the hosted "
                          "directory as an admin; its provider states admin_email"])
    return {"key_ref": admin_key_ref(hosted.name), "admin_email": hosted.admin_email,
            "primary_email": primary_mail(site, login), "login": login,
            "legacy_address": legacy_address(site, login),
            "groups": {g: group_mail(site, g) for g in asked_groups(site)}}


def appliances(site: Site) -> list[dict[str, Any]]:
    """Every host that takes persons over IKEv2, with its `engine`: `opnsense` for an
    appliance, `strongswan` for a Linux host. `managed` where the product's converge writes its
    connections (area ipsec on an appliance, always on a Linux host), so its revocation list
    and its sessions are the product's to reach."""
    from .profile_table import converge_areas  # it imports opnsense, which imports us

    return [{"host": host,
             "engine": "opnsense" if site.hosts[host].kind == "appliance" else "strongswan",
             "managed": site.hosts[host].kind != "appliance"
             or "ipsec" in (converge_areas(site, host) or [])}
            for host in sorted(site.hosts) if box_segments(site, host)]


def peer_identities(site: Site, login: str) -> list[str]:
    """Every identity a client of the person may have authenticated with: one per segment that
    takes certificates, and the mail. A login without a row has the default mail. On a hosted
    directory a certificate issued before the rename still carries `<login>@<base domain>`
    until it renews, so that name is one too: it finds the certificate, it names no mailbox."""
    person = site.persons.get(login)
    default = f"{login}@{site.info.base_domain}"
    mail = vpn_mail(site, person) if person else default
    mails = [mail] + ([default] if person and hosted_ldap(site) is not None else [])
    return [*(identity(site, login, s) for s in certificate_segments(site)), *mails]


def list_ask(site: Site, logins: Collection[str]) -> dict[str, Any]:
    """Who is asked for the groups of the persons a certificate list names: those of them that
    are enabled; of anyone else the model knows that no segment admits them."""
    asked = sorted(p for p in set(logins) if p in site.persons and site.persons[p].enabled)
    if not asked or backend(site) == "local":
        return {"kind": "local", "host": "", "logins": []}
    return {**holder_ask(site, asked[0]), "logins": asked}


def listing(site: Site, certificates: list[dict[str, Any]],
            answers: Collection[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each certificate the signer issued with the segments its names open and, of those, the
    ones that no longer admit its person. `answers` is what the holder of the memberships
    said now, {login, member_of} or {login, failed}; a person it was asked about and did not
    answer for is `not_confirmed`, never admitted."""
    said = {a["login"]: a for a in answers}
    suffix = f".{vpn_domain(site)}".lower()
    out = []
    for cert in certificates:
        login = cert["login"]
        domains = (n.rpartition("@")[2].lower() for n in cert["names"])
        named = [d.removesuffix(suffix) for d in domains if d.endswith(suffix)]
        admits: tuple[str, ...] | None = None
        why = cert.get("unread", "")
        person = site.persons.get(login)
        if person is None or not person.enabled:
            admits = ()
        elif backend(site) == "local":
            admits = admitting(site, login)
        elif "member_of" in said.get(login, {}):
            admits = admitting(site, login, said[login]["member_of"])
        else:
            why = why or said.get(login, {}).get("failed") or NOT_ASKED
        out.append({"serial": cert["serial"], "login": login, "valid_to": cert["valid_to"],
                    "revoked": cert["revoked"], "segments": named,
                    "no_longer": [s for s in named if admits is not None and s not in admits],
                    "not_confirmed": why})
    return out


def crl_held(pem: str, revoked: Collection[str]) -> dict[str, Any]:
    """The revocation list an appliance holds: when it was made, when the next is due and which
    of the signer's `revoked` serials (decimal) it does not name."""
    crl = x509.load_pem_x509_crl(pem.encode("ascii"))
    return {"made": crl.last_update_utc.isoformat(),
            "next": crl.next_update_utc.isoformat() if crl.next_update_utc else "",
            "lacks": sorted(s for s in revoked
                            if crl.get_revoked_certificate_by_serial_number(int(s)) is None)}


def _dns_names(site: Site, host: str) -> set[str]:
    """The names the host's dynamic public records answer: the provider's address, which the
    DNS play writes for the host."""
    from .edge import public_records

    found = public_records(site)
    if found is None:
        return set()
    return {found.zone if r.name == "@" else f"{r.name}.{found.zone}"
            for r in found.records if r.dynamic == host}


def _check_responders(site: Site) -> list[str]:
    """A Linux host that terminates IKEv2: it is managed (the role is the product's), has a
    public name a client dials, gateways a segment with members on an `ipsec` interface that
    holds no key, and its firewall leaves forwarding to the responder's rules (ufw's forward
    policy drops the pools' traffic, which only the raw iptables of the class cloud-hub
    leaves open)."""
    from .profile_table import host_firewall

    problems = []
    for host in sorted(site.hosts):
        h = site.hosts[host]
        if h.kind == "appliance":
            continue
        provides = any(site.services[s].type == IKEV2 for s in services_on(site, host))
        tunnels = [i for i in h.interfaces or () if i.type == "ipsec"]
        problems += [f"host {host}: interface {i.name} has a key; an `ipsec` interface of a "
                     "Linux host is the gateway row of a vpn segment and nothing the "
                     "appliance's `enc0` names" for i in tunnels if i.key is not None]
        if tunnels and not provides:
            problems.append(f"host {host}: an `ipsec` interface is the gateway row of a vpn "
                            "segment the host terminates, and it provides no service of type "
                            f"{IKEV2}")
        if not provides:
            continue
        if not converged(site, host):
            problems.append(f"host {host}: provides a service of type {IKEV2} and is not "
                            "managed; the responder is a role of the product's")
        elif not box_segments(site, host):
            problems.append(f"host {host}: provides a service of type {IKEV2} and terminates no "
                            "vpn segment that takes certificates: a segment of role vpn with "
                            f"`members` whose gateway row is on an `ipsec` interface of {host}")
        elif not public_names(site, host):
            problems.append(f"host {host}: terminates IKEv2 and has no public name; a client "
                            "checks the server's certificate against the name it dials")
        elif h.kind == "cloud_vm" and public_names(site, host)[0] not in _dns_names(site, host):
            problems.append(f"host {host}: terminates IKEv2 and its public name "
                            f"{public_names(site, host)[0]} has no record public DNS answers: "
                            "no public-dns provider, or the name lies outside its zone, so no "
                            "client could dial it")
        elif host_firewall(site, host):
            problems.append(f"host {host}: terminates IKEv2 behind ufw, whose forward policy "
                            "drops what the pools send; give the host the class cloud-hub, "
                            "whose raw iptables leave forwarding to the responder")
    return problems


def check_vpn(site: Site) -> list[str]:
    """No person's mail reads as a segment's identity, every IPsec segment's name is a label
    of one, and the model says which public name of an appliance a VPN client dials."""
    problems = []
    domain = vpn_domain(site).lower()
    for login in sorted(site.persons):
        at = (site.persons[login].mail or "").rpartition("@")[2].lower()
        if at == domain or at.endswith(f".{domain}"):
            problems.append(f"person {login}: mail under {domain} would read as a VPN "
                            "segment's identity")
    problems += _check_responders(site) + key_exchange_problems(site)
    boxes = ipsec_boxes(site)
    for host in sorted(site.hosts):
        marked = [e for e in site.hosts[host].names if e.vpn]
        if marked and (host not in boxes or len(marked) > 1
                       or not marked[0].public or marked[0].retired):
            problems.append(f"host {host}: `vpn` marks the one public name a VPN client "
                            "dials, on an appliance that terminates IPsec")
        elif not marked and host in boxes and len(names := public_names(site, host)) > 1:
            problems.append(f"host {host}: terminates IPsec and has the public names "
                            f"{', '.join(names)}; mark the one a VPN client dials with "
                            "`vpn: true`")
    for box in boxes:
        problems += [f"segment {s}: an IPsec segment's name is a label of its identities' "
                     "domain: a-z, 0-9 and inner hyphens, at most 63"
                     for s in terminated(site, box) if not LABEL.fullmatch(s)]
    return problems
