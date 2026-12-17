"""Approvals: a person's approval keys against every other key the site holds, what the
issuer of approval certificates certifies, the broker and the services that offer actions to
agents, the two files the broker reads, and what a person's machine is set up with
(doc/model/approvals.md)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm

from fundament_secrets.generators import ssh_line, ssh_public_key

from .entities import (
    APPROVAL_KEY_TYPES,
    APPROVAL_PURPOSES,
    Job,
    Schedule,
    Service,
    Site,
    public_file,
    site_option,
)
from .errors import ModelError
from .hosted import HOSTED_LDAP
from .params import path_problem
from .people import (
    active_accounts,
    backend,
    converged,
    holding_roles,
    local_users,
    persons,
)
from .query import fqdn, providers
from .vpn import bundle_key_exchange, bundle_member

# The purposes the issuer certifies, each under the principal `<login>:<purpose>`.
CERTIFIED = ("confirmed", "automatic")
APPROVAL_BROKER = "approval-broker"
# The command service: it performs for one person and reaches a catalogue's account by sudo.
PORTER = "porter"
# The approvals CA's slot, derived while a broker is bound; its public half is the bare key
# line the broker's and the services' `site_ca` file holds.
APPROVAL_CA = "site/ca/approvals"
BROKER_KEY = "signing-key"  # service/<broker>/signing-key
# A person's slot while an invitation of theirs is open: the one-time code and what it was made
# for. Written and deleted by `fundament person` alone; no gate asks for it and no host's scope
# holds it (`secret_slots`).
SETUP_CODE = "setup-code"
# Where an agent's client posts to on a service for agents.
AGENT_PATH = "/mcp"
# Names the approval tools refuse for a person: the broker's own principal and the signed
# hosts list's.
RESERVED_NAMES = ("broker", "hosts")
# Per approval type, the unit that listens with TLS: it takes the host's key from the site CA
# (fundament.linux.host_tls) as a systemd credential at its start.
TLS_UNITS = {APPROVAL_BROKER: "page.service", "player": "p-layer-agents.service",
             PORTER: "porter.service"}
# The forms the built broker reads (stage 2 of the approval tools).
SITE_FILE_VERSION = 1
DIRECTORY_SOURCE = "model"
# On a site with a directory, directory.json's `source` by backend, as the broker names them.
DIRECTORY_SOURCES = {"directory": "freeipa", HOSTED_LDAP: HOSTED_LDAP}
# The sync that writes it there, a job of the model on the broker's host every 300 s.
DIRECTORY_JOB = "approval-directory"
DIRECTORY_COMMAND = "/usr/local/sbin/fundament-approval-directory"
# What the broker takes as directory_max_age_seconds.
DIRECTORY_MAX_AGE = (60, 31_536_000)
_SHA256 = re.compile(r"[0-9a-f]{64}")
# A release of pledge by its tag, as a site bundle carries it.
RELEASE_TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_AS_OF = "%Y-%m-%dT%H:%M:%SZ"


def _same(line: str) -> str | None:
    """A key's type and blob, what two lines of one key share; None for a line that is no
    loadable key (it equals no approval key, which load checked)."""
    key = ssh_public_key(line)
    return ssh_line(key) if key is not None else None


def _held(site: Site) -> list[tuple[str, str]]:
    """Every key line the site holds that is not an approval key, with its owner."""
    out = [(f"person {p.login}'s login key", k) for p in site.persons.values()
           for k in p.keys]
    out += [(f"person {p.login}'s mac_backup key", p.mac_backup.key)
            for p in site.persons.values() if p.mac_backup and p.mac_backup.key]
    out += [(f"account {a.name}'s pubkey", a.pubkey) for a in active_accounts(site).values()
            if a.pubkey]
    out += [("the automation key", site.automation_public)] if site.automation_public else []
    out += [("the site's SSH CA", site.ssh_ca_public)] if site.ssh_ca_public else []
    out += [("the approvals CA", site.approval_ca_public)] if site.approval_ca_public else []
    out += [("the broker's signing key", site.broker_key_public)] \
        if site.broker_key_public else []
    for what, halves in (("account {}'s key", site.account_public),
                         ("estate {}'s node key", site.node_keys),
                         ("host {}'s cluster key", site.cluster_keys),
                         ("host {}'s SSH host key", site.host_key_public),
                         ("host {}'s carrier key", site.carrier_keys)):
        out += [(what.format(name), line) for name, line in sorted(halves.items())]
    return out


def check_approval_keys(site: Site) -> list[str]:
    """No approval key is another person's approval key, a login key or a Mac's backup key of
    any person, an account's pubkey or a public half the site holds; disabled persons count."""
    held: dict[str, str] = {}
    for owner, line in _held(site):
        if (same := _same(line)) is not None:
            held.setdefault(same, owner)
    problems: list[str] = []
    for login in sorted(site.persons):
        for purpose, row in site.persons[login].approval_keys.items():
            same = _same(row.key)
            mine = f"person {login}'s approval key {purpose}"
            if same is not None and (other := held.setdefault(same, mine)) != mine:
                problems.append(f"person {login} approval_keys {purpose}: the same key as "
                                f"{other}; an approval key is no other key")
    return problems


def approval_principals(login: str) -> tuple[str, ...]:
    """The names a person's approval certificates carry, one per certificate."""
    assert ":" not in login, login  # _check.LOGIN holds no colon
    return tuple(f"{login}:{purpose}" for purpose in CERTIFIED)


def approval_signers(site: Site) -> list[dict[str, Any]]:
    """What the issuer certifies: per enabled person with approval keys, by login, the
    login and its certified keys by purpose."""
    return [{"login": p.login, "keys": {purpose: p.approval_keys[purpose].key
                                        for purpose in CERTIFIED}}
            for p in sorted(persons(site), key=lambda p: p.login) if p.approval_keys]


@dataclass(frozen=True)
class AgentService:
    """A binding of a type flagged `agents` on one of its providers."""
    type: str  # the service's name on the wire: `<type>@<host>` in a call
    host: str
    service: str  # the binding
    groups: tuple[str, ...]  # whose agents may use it


def approval_broker(site: Site) -> Service | None:
    """The site's approval broker, or None."""
    return next((s for _, s in sorted(site.services.items()) if s.type == APPROVAL_BROKER),
                None)


def agent_services(site: Site) -> list[AgentService]:
    """Per type and provider host, the binding of a type flagged `agents` and its groups."""
    types = site.catalogue.service_types
    out = [AgentService(svc.type, host, svc.name, tuple(svc.params.get("groups") or ()))
           for svc in site.services.values()
           if svc.type in types and types[svc.type].agents
           for host in providers(site, svc.name)]
    return sorted(out, key=lambda a: (a.type, a.host, a.service))


def approval_tls_units(site: Site, host: str) -> list[str]:
    """The units of the approval services the host provides, each listening with the host's
    certificate from the site CA (doc/model/approvals.md#tls-from-the-site-ca)."""
    return sorted({TLS_UNITS[s.type] for s in site.services.values()
                   if s.type in TLS_UNITS and host in providers(site, s.name)})


def approval_groups(site: Site) -> list[str]:
    """The groups the bindings of `agents` types name: the site file's `groups`."""
    return sorted({g for a in agent_services(site) for g in a.groups})


def _bare(line: str) -> str:
    """A key line's type and blob: the tools ignore a comment, and one may name a person."""
    key = ssh_public_key(line)
    return ssh_line(key) if key is not None else line


def approval_hosts(site: Site) -> list[tuple[str, str]]:
    """The providers of `agents` types with their SSH host key's public half, by host name; a
    host whose half the store has not written is left out (`inventory.host_key_findings`)."""
    hosts = sorted({a.host for a in agent_services(site)})
    return [(h, _bare(site.host_key_public[h])) for h in hosts if h in site.host_key_public]


def _approvers(site: Site) -> list[Any]:
    """The enabled persons of the site file: those with approval keys, by login. The one
    selection `approval_view` lists and `approval_directory` names."""
    return [p for p in sorted(persons(site), key=lambda p: p.login) if p.approval_keys]


def approval_view(site: Site) -> dict[str, Any]:
    """The broker's site file, the stage 2 form the approval tools read: the enabled persons
    with approval keys by login, the hosts that run a service for agents with their host
    keys, the groups those services name. No `enabled`, no `members`: those are
    `approval_directory`'s."""
    people = []
    for p in _approvers(site):
        keys = {}
        for purpose in APPROVAL_PURPOSES:
            row = p.approval_keys[purpose]
            keys[purpose] = {"key": _bare(row.key)} | (
                {"verified_on": row.verified_on} if row.verified_on else {})
        people.append({"name": p.login, "keys": keys})
    return {"v": SITE_FILE_VERSION, "persons": people,
            "hosts": [{"name": h, "key": k} for h, k in approval_hosts(site)],
            "groups": approval_groups(site)}


def as_of_problem(as_of: Any) -> str | None:
    """Why `as_of` is no UTC time to the second, the one form the broker reads, or None."""
    try:
        datetime.strptime(as_of, _AS_OF)
    except (TypeError, ValueError):
        return f"as_of {as_of!r} is not a UTC time to the second (YYYY-MM-DDTHH:MM:SSZ)"
    return None


def approval_directory(site: Site, as_of: str) -> dict[str, Any]:
    """`directory.json` of a local site: the persons of the site file active, and per group
    the site file names its members among them; the tools ignore a name the site file lacks,
    so no other person reaches the broker's host. `as_of` is the caller's, the time of the
    site commit the converge pins: a load reads no clock, and the file stays while the
    model stays."""
    if backend(site) != "local":
        raise ModelError([f"approval_directory: a {backend(site)} site's directory.json is "
                          "read from its directory, not derived from the model"])
    if problem := as_of_problem(as_of):
        raise ModelError([f"approval_directory: {problem}"])
    enabled = _approvers(site)
    return {"v": SITE_FILE_VERSION, "source": DIRECTORY_SOURCE, "as_of": as_of,
            "active": [p.login for p in enabled],
            "members": {g: [p.login for p in enabled if g in (p.groups or ())]
                        for g in approval_groups(site)}}


def approval_reader(site: Site) -> dict[str, Any]:
    """On a site with a directory, what the sync asks it for: the persons of the site file,
    the groups its services name and, per group a role holds, the roles whose members it
    counts as the group's; `approval_directory` is a local site's answer."""
    groups = approval_groups(site)
    held = {g: roles for g in groups if (roles := holding_roles(site, g))}
    return {"source": DIRECTORY_SOURCES[backend(site)],
            "persons": [p.login for p in _approvers(site)], "groups": groups} | (
                {"holders": held} if held else {})


def approval_jobs(site: Site) -> dict[str, Job]:
    """The sync's job on the broker's host of a site with a directory, so the job metrics and
    alerts cover a sync that stops; none on a local site, none without a broker."""
    broker = approval_broker(site)
    if broker is None or backend(site) == "local" or len(providers(site, broker.name)) != 1:
        return {}
    return {DIRECTORY_JOB: Job(
        name=DIRECTORY_JOB, host=providers(site, broker.name)[0],
        description="Write the approval broker's directory.json from the site's directory.",
        command=DIRECTORY_COMMAND, schedules=(Schedule("*:0/5", "15m", "4m", None),),
        runbook=None, after=("network-online.target",), idle=False, stop_timeout=None)}


def check_approval_jobs(site: Site, declared: dict[str, Job]) -> list[str]:
    """A declared job that takes the sync's name."""
    return [f"job {name}: the name is the approval broker's directory sync"
            for name in approval_jobs(site) if name in declared]


def _https_port(svc: Service) -> int | None:
    return next((e.ports.first for e in svc.endpoints if e.name == "https" and e.ports), None)


def broker_endpoint(site: Site) -> tuple[str, int] | None:
    """The DNS name and port a service and a person's machine dial the broker at; None without
    a broker, or while its host has no DNS name (its TLS certificate names that name)."""
    broker = approval_broker(site)
    if broker is None:
        return None
    name, port = fqdn(site, providers(site, broker.name)[0]), _https_port(broker)
    return (name, port) if name and port else None


def agent_url(site: Site, agent: AgentService) -> str | None:
    """The URL an agent reaches the service by, what the service says of itself: https, the
    host's DNS name (its TLS certificate's), the path included; None without a DNS name or an
    https endpoint."""
    name, port = fqdn(site, agent.host), _https_port(site.services[agent.service])
    return f"https://{name}:{port}{AGENT_PATH}" if name and port else None


def client_release(site: Site) -> dict[str, Any] | None:
    """The release of `pledge` the site has pinned, `{tag, sha256, url}` (`url` may be empty);
    None where the broker's binding states none."""
    broker = approval_broker(site)
    if broker is None or not broker.params["client_release"]["tag"]:
        return None
    return dict(broker.params["client_release"])


def release_pin(site: Site) -> dict[str, str] | None:
    """The pinned release as the bundle and the broker's settings carry it: the tag pledge was
    built from and the package's digest as a hash, `sha256:<hex>`; no url. None where none is
    pinned."""
    release = client_release(site)
    if release is None:
        return None
    return {"tag": release["tag"], "sha256": f"sha256:{release['sha256']}"}


# The approval tools' commit from which `pledge` sends the enrolment request's `backup_key`; it
# reads a bundle's `backup` member too.
BACKUP_KEY_SENT_SINCE = "352ee842"


def mac_backup_release(tag: str) -> str:
    """What a site is told of its pin where a bundle names a backup. Not a refusal: the pin is a
    tag and a digest, and a release states no list of the members it reads."""
    return (f"pledge release {tag} (client_release): fundament cannot tell whether it reads a "
            "bundle's `backup` member and sends the enrolment request's `backup_key`, as a "
            "person with mac_backup needs: a pledge that does not read the one refuses the whole "
            "bundle, and `person enrol` refuses the request of one that does not send the other; "
            "pin a release built from the approval tools' commit "
            f"{BACKUP_KEY_SENT_SINCE} or later, which does both (doc/model/findings.md says how "
            "to tell)")


def mac_backup_release_findings(site: Site) -> list[str]:
    """One line while an enabled person's bundle would name a backup. It names the tag, so an
    acknowledgement of it ends with the next pin."""
    release = client_release(site)
    if release is None or not any(p.enabled and p.mac_backup is not None
                                  for p in site.persons.values()):
        return []
    return [mac_backup_release(release["tag"])]


def key_exchange_release_findings(site: Site) -> list[str]:
    """One line while the bundle has a `vpn` member whose responder offers the hybrid key
    exchange and the pinned `pledge` is not stated to read `vpn.key_exchange`: the bundle then
    leaves the member out, and the VPN stays classical for the site's persons until the pin
    moves. Nobody's setup breaks. Names the tag, so the next pin makes it news again."""
    release = client_release(site)
    if release is None or release["reads_key_exchange"] or bundle_key_exchange(site) != "hybrid":
        return []
    return [f"pledge release {release['tag']} (client_release): not stated to read the "
            "bundle's `vpn.key_exchange`, so the bundle leaves it out and the VPN stays "
            "classical (X25519) for the site's persons although the responder offers the "
            "hybrid exchange; pin a release that reads it and state reads_key_exchange "
            "(doc/model/findings.md says how to tell)"]


# The approval tools' commit from which the broker reads the setting `tls_crl` and sends the
# list to a pledge, and `pact` and `pledge` carry and check it.
TLS_CRL_READ_SINCE = "1056218"


def tls_crl_release_findings(site: Site) -> list[str]:
    """One line while the site has revoked a host certificate and the pinned `pledge` is not
    stated to read the broker's revocation list (`reads_tls_crl`): the broker's setting
    `tls_crl` is then left out, so the list never reaches a pledge or a pact, and a revoked host
    certificate is still trusted there. Nothing is refused: an older pledge would close its
    connection on the list's message. Names the tag, so the next pin makes it news again."""
    release = client_release(site)
    if release is None or release["reads_tls_crl"] or not site.revoked_host_certificates:
        return []
    return [f"pledge release {release['tag']} (client_release): not stated to read the "
            "broker's list of revoked host certificates, so the broker's setting `tls_crl` is "
            "left out and a pledge and a pact on the persons' and the agents' machines still "
            "trust a host certificate the site has revoked; pin a release built from the "
            f"approval tools' commit {TLS_CRL_READ_SINCE} or later and state reads_tls_crl "
            "(doc/model/findings.md says how to tell)"]


def _certificate_key(pem: str) -> str | None:
    """A certificate's key as an SSH key line, to compare it with one; None for a key no SSH
    line can hold."""
    try:
        return ssh_line(x509.load_pem_x509_certificate(pem.encode()).public_key())
    except (ValueError, UnsupportedAlgorithm):
        return None


def _anchors(site: Site) -> dict[str, str]:
    """The site's anchors by what they are, each as the key line it compares by; one the site
    has not committed, or whose key no SSH line holds, is left out."""
    cert = _certificate_key(site.site_ca_cert) if site.site_ca_cert else None
    vpn = _certificate_key(site.site_ca_vpn) if site.site_ca_vpn else None
    lines = {"the TLS root": cert, "the approvals CA": site.approval_ca_public,
             "the SSH CA": site.ssh_ca_public, "the VPN CA": vpn}
    return {what: _bare(line) for what, line in lines.items() if line}


def setup_members(site: Site) -> dict[str, Any]:
    """What a site bundle says of the site, in the bundle's order: the broker's address and
    name, the three anchors, the pinned release. The SSH CA is the site's own, one line.
    Raises ModelError with every reason the site has no bundle yet."""
    broker = approval_broker(site)
    if broker is None:
        raise ModelError([f"site {site.info.name} binds no {APPROVAL_BROKER}; there is nothing "
                          "a person's machine would connect to"])
    problems: list[str] = []
    dial, release = broker_endpoint(site), release_pin(site)
    if dial is None:
        problems.append(f"service {broker.name}: its host {providers(site, broker.name)[0]} has "
                        "no DNS name, which the broker's TLS certificate names")
    if release is None:
        problems.append(f"service {broker.name} param client_release states no tag and sha256; "
                        "a bundle names the release of pledge the site has pinned")
    for what, ref, held in (("the TLS root", "site/ca/x509", site.site_ca_cert),
                            ("the approvals CA", APPROVAL_CA, site.approval_ca_public),
                            ("the SSH CA", "site/ca/ssh", site.ssh_ca_public)):
        if held is None:
            problems.append(f"public/{ref}.pub is missing, {what} of the bundle; `fundament "
                            f"secret init {ref}` writes it; commit the file")
    anchors = _anchors(site)
    for what in ("the approvals CA", "the SSH CA"):
        if what in anchors and anchors[what].split()[0] not in APPROVAL_KEY_TYPES:
            problems.append(f"{what}: its key is none of {', '.join(APPROVAL_KEY_TYPES)}")
    if len(set(anchors.values())) != len(anchors):
        problems.append(f"{', '.join(anchors)}: two of them are one key; each says something "
                        "else, so one never stands in for another")
    try:
        vpn = bundle_member(site)
    except ModelError as exc:
        problems += exc.problems
        vpn = None
    if problems:
        raise ModelError(problems)
    assert dial is not None and release is not None  # a problem above otherwise
    # A pledge that does not read a member refuses the whole bundle: the key exchange is named
    # only where the pin is stated to read it (`mac_backup_release` says why that is a statement).
    if vpn and (pin := client_release(site)) and pin["reads_key_exchange"]:
        vpn = {**vpn, "key_exchange": bundle_key_exchange(site)}
    return {"broker": {"address": f"{dial[0]}:{dial[1]}", "server_name": dial[0]},
            "tls_root": site.site_ca_cert, "approvals_ca": anchors["the approvals CA"],
            "ssh_ca": anchors["the SSH CA"],
            "release": release, **({"vpn": vpn} if vpn else {})}


def _release(svc: Service) -> list[str]:
    """`release: {path | url, sha256}`, in shape only: the role fetches and checks."""
    where = f"service {svc.name} param release"
    if "release" in svc.unstated:  # a finding on its hosts (`unstated_params`)
        return []
    rel = svc.params["release"]
    out = []
    if bool(rel["path"]) == bool(rel["url"]):
        out.append(f"{where}: exactly one of path (on the controller) and url")
    if rel["path"] and (why := path_problem(rel["path"])):
        out.append(f"{where} path {rel['path']!r}: {why}")
    if not _SHA256.fullmatch(rel["sha256"]):
        out.append(f"{where}: sha256 is the archive's digest, 64 lowercase hex digits")
    return out


def _client_release(svc: Service) -> list[str]:
    """`client_release: {tag, sha256, url?}`, left out or in the form a bundle carries."""
    rel = svc.params["client_release"]
    if not any(rel.values()):
        return []
    where = f"service {svc.name} param client_release"
    out = []
    if not RELEASE_TAG.fullmatch(rel["tag"]):
        out.append(f"{where}: tag is a letter or digit, then letters, digits, ., _ or -, at "
                   "most 64 characters")
    if not _SHA256.fullmatch(rel["sha256"]):
        out.append(f"{where}: sha256 is the package's digest, 64 lowercase hex digits")
    return out


def _groups(site: Site, svc: Service, names: list[str], what: str) -> list[str]:
    return [f"service {svc.name}: {what} {g} is no identity group of the site"
            for g in names if g not in site.identity.groups]


def _local_accounts(site: Site, agents: list[AgentService]) -> list[str]:
    """A local site: every person a service for agents admits (enabled, approval keys, in
    one of its groups) has an account on each of its hosts (`local_users`), since the
    person's name is the login there."""
    out = []
    for a in agents:
        users = {u.name for u in local_users(site, a.host) if u.kind == "person"}
        for p in sorted(persons(site), key=lambda p: p.login):
            through = sorted(set(p.groups or ()) & set(a.groups))
            if p.approval_keys and through and p.login not in users:
                out.append(f"service {a.service}: person {p.login} (group {', '.join(through)}) "
                           f"has no account on {a.host}; give one of the host's classes one of "
                           "the person's groups in identity.yml access")
    return out


def _porters(site: Site) -> list[Service]:
    return [s for _, s in sorted(site.services.items()) if s.type == PORTER]


def _porter_persons(site: Site) -> list[str]:
    return [f"service {s.name} param person: {s.params['person']!r} is no person of persons.yml"
            for s in _porters(site) if s.params["person"] not in site.persons]


def _porter_accounts(site: Site) -> list[str]:
    """A local site: the account a catalogue runs as is one each of porter's hosts has; the
    sudo rule would name a user nobody made."""
    out = []
    for svc in _porters(site):
        account = svc.params["mail"]["account"]
        for host in providers(site, svc.name):
            if account not in {u.name for u in local_users(site, host)}:
                out.append(f"service {svc.name} param mail: account {account!r} is not on {host}; "
                           "declare it in identity.yml and give one of the host's classes one "
                           "of its groups in access")
    return out


def check_approvals(site: Site) -> list[str]:
    """One broker on one host; the services for agents: their groups, one per type and host,
    on a managed host, beside a broker; the release in shape; porter's person; the names the
    tools refuse for a person; on a local site, every admitted person's account and
    porter's catalogue accounts. Nothing for a site that binds neither."""
    brokers = [s for _, s in sorted(site.services.items()) if s.type == APPROVAL_BROKER]
    agents = agent_services(site)
    if not brokers and not agents:
        return []
    problems: list[str] = []
    if len(brokers) > 1:
        problems.append(f"services {', '.join(s.name for s in brokers)}: one {APPROVAL_BROKER} "
                        "per site")
    for svc in brokers:
        if len(providers(site, svc.name)) != 1:
            problems.append(f"service {svc.name}: one host provides the broker "
                            "(provided_by: {host: ...})")
        problems += _release(svc) + _client_release(svc)
        low, high = DIRECTORY_MAX_AGE
        if not low <= svc.params["directory_max_age_seconds"] <= high:
            problems.append(f"service {svc.name} param directory_max_age_seconds: from {low} "
                            f"to {high}, what the broker takes")
    for name in sorted({a.service for a in agents}):
        svc = site.services[name]
        if not svc.params["groups"]:
            problems.append(f"service {name}: groups is empty; name the identity groups whose "
                            "agents use it")
        problems += _groups(site, svc, svc.params["groups"], "group")
        problems += _release(svc)
        if not brokers:
            problems.append(f"service {name}: a service for agents and no {APPROVAL_BROKER} on "
                            "the site; its requests reach nobody")
    seen: dict[tuple[str, str], str] = {}
    for a in agents:
        other = seen.setdefault((a.type, a.host), a.service)
        if other != a.service:
            problems.append(f"host {a.host}: services {other} and {a.service} are both of type "
                            f"{a.type}; a host provides at most one, the type's name is the "
                            "service's name in a call")
        if not converged(site, a.host):
            problems.append(f"service {a.service}: host {a.host} is not managed; a service for "
                            "agents runs where the product converges and holds the host's key")
    problems += _porter_persons(site)
    for name in RESERVED_NAMES:
        person = site.persons.get(name)
        if person is not None and person.approval_keys:
            problems.append(f"person {name}: the approval tools refuse {name} as a person's "
                            "name; a person with approval_keys takes another login")
    if not problems and backend(site) == "local":
        problems += _local_accounts(site, agents)
        problems += _porter_accounts(site)
    return problems


def _porter_serves_nobody(site: Site) -> list[str]:
    """porter refuses every caller but its person, so one the broker never admits to it
    leaves it performing nothing."""
    out = []
    for svc in _porters(site):
        person = site.persons[svc.params["person"]]
        if not (person.enabled and person.approval_keys):
            why = "is disabled or holds no approval keys"
        elif backend(site) == "local" and not set(person.groups or ()) & set(svc.params["groups"]):
            why = f"is in none of its groups ({', '.join(sorted(svc.params['groups']))})"
        else:
            continue
        out.append(f"service {svc.name}: its person {person.login} {why}, so porter performs "
                   "for nobody")
    return out


def approvals_serve_nobody(site: Site) -> list[str]:
    """On a site with a broker, what would make it admit nobody, as findings: no enabled
    person with approval keys; no service for agents to ask it; a porter whose person is
    not one it can serve; on a local site, a service for agents none of whose groups holds
    such a person (on a directory site the directory holds the memberships). Nothing on a
    site without a broker."""
    broker = approval_broker(site)
    if broker is None:
        return []
    out = []
    approvers = _approvers(site)
    if not approvers:
        out.append(f"service {broker.name}: no enabled person holds approval keys, so the "
                   "broker admits nobody; give the approvers approval_keys in persons.yml "
                   "(doc/model/approvals.md)")
    agents = agent_services(site)
    if not agents:
        out.append(f"service {broker.name}: no service for agents is bound, so nothing ever "
                   "asks the broker")
    out += _porter_serves_nobody(site)
    if approvers and backend(site) == "local":
        for name in sorted({a.service for a in agents}):
            groups = set(site.services[name].params["groups"])
            if not any(set(p.groups or ()) & groups for p in approvers):
                out.append(f"service {name}: no enabled person with approval keys is in its "
                           f"groups ({', '.join(sorted(groups))}), so its agents never get an "
                           "approval")
    return out


def host_key_missing(site: Site, host: str) -> str:
    """Why a managed host has no host key half yet: the one line of its finding
    (`inventory.host_key_findings`) and of every binding that needs the half."""
    ref, where = f"host/{host}/ssh-host-key", site_option(site)
    return (f"host {host}: {public_file(site, ref)} is missing, so no run, "
            "cluster or broker pins the key the host presents and its host key delivery is "
            f"pending: `fundament secret init{where} {ref}` writes the file "
            "(where init says the ref exists, the store holds it without its half: `fundament "
            f"secret rm{where} {ref}`, then init); commit the file, and the "
            "host's next converge installs the key")
