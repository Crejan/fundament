"""Persons and accounts: the backend, the realm, login rules, grants, local and command accounts."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from ._check import LOGIN, LOGIN_RULE, ref_entity
from .edge import push_targets
from .entities import (
    ACCESS_ALL,
    GRANT_ALL,
    INFRASTRUCTURE,
    MANAGED,
    NO_CLIENT,
    Account,
    CommandAccount,
    Delivery,
    Grant,
    Person,
    Ref,
    Site,
)
from .errors import ModelError
from .hosted import HOSTED_LDAP, hosted_ldap
from .query import (
    active_classes,
    active_types,
    classes_of,
    expand_classes,
    hosts_with_class,
    hypervisor,
    place_seats,
    providers,
    require_host,
    ssh_service,
)
from .resolve import site_addresses
from .sources import ref_sources

# Mechanism defaults of a login: the shell a person gets, and one that admits nobody.
DEFAULT_SHELL = "/bin/bash"
NOLOGIN = "/sbin/nologin"


@dataclass(frozen=True)
class RealmInfo:
    name: str
    domain: str
    servers: tuple[str, ...]  # the directory's providers
    max_life: str | None
    max_renew: str | None
    reauth_after: str | None  # the login gate's age; max_life where the site says nothing
    auth_types: tuple[str, ...]
    default_shell: str | None
    cert_profiles: dict
    id_range: tuple[int, int] | None = None  # the directory's (first, last)
    hbac: str | None = None  # enforced or allow-all: the directory's built-in rule, asserted


@dataclass(frozen=True)
class HbacRule:
    name: str  # the class, or `all`
    groups: tuple[str, ...]
    hosts: tuple[str, ...] | None  # None: every joined host


@dataclass(frozen=True)
class LocalUser:
    """A person or a service or shared account as a host without a directory renders it."""
    name: str
    kind: str  # person, service, shared
    uid: int
    groups: tuple[tuple[str, int], ...]  # (group, gid)
    keys: tuple[str, ...]
    shell: str
    home: str | None  # the account's declared home; None: the renderer's default
    slots: tuple[str, ...]  # the refs of the user's secret slots


@dataclass(frozen=True)
class CommandAccountOn:
    """A command account as one host carries it."""
    name: str
    command: str
    sources: tuple[str, ...]  # the `from=` prefixes
    expiry_days: int
    origin: str


def _host(site: Site, host: str) -> None:
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])


def directory_services(site: Site) -> list[str]:
    """The services of a `directory` type that have a provider."""
    cat = site.catalogue
    return [s.name for s in site.services.values()
            if s.type in cat.service_types and cat.service_types[s.type].directory
            and providers(site, s.name)]


def backend(site: Site) -> str:
    """`directory` where a directory service is active, `hosted-ldap` where the site names a
    hosted directory (hosted-dir), else `local`: the site's persons become directory users
    or local users, from the same rows; a hosted directory holds its own."""
    if directory_services(site):
        return "directory"
    return HOSTED_LDAP if hosted_ldap(site) else "local"


def without_directory_client(site: Site, host: str) -> bool:
    """A class of the host, implications included, states `directory_client: none`: the host
    runs without the directory client whatever another of its classes implies. Nobody the
    directory knows logs in there, and the product keeps no list of who is root there: the
    site's administrator places root's keys by hand."""
    cat = site.catalogue
    return any(cat.classes[c].directory_client == NO_CLIENT for c in classes_of(site, host)
               if c in cat.classes)


def realm_member(site: Site, host: str) -> bool:
    """A directory site's host with a class that carries the directory client; derived
    from the classes, never probed from a client's configuration. A parked host is none:
    no converge reaches it, so nothing joins it and no join slot derives for it. So is a
    host without the directory client."""
    h = require_host(site, host)
    cat = site.catalogue
    return backend(site) == "directory" and not h.parked \
        and not without_directory_client(site, host) and any(
            cat.classes[c].realm for c in classes_of(site, host) if c in cat.classes)


def hosted_client(site: Site, host: str) -> bool:
    """A converged host of a hosted-directory site that reads the directory: it runs
    ldap_client and holds the client certificate."""
    return backend(site) == HOSTED_LDAP and converged(site, host) \
        and not without_directory_client(site, host)


def realm(site: Site) -> RealmInfo:
    r = site.identity.realm
    servers = tuple(h for s in directory_services(site) for h in providers(site, s))
    return RealmInfo(
        name=site.info.realm, domain=(r.domain if r else None) or site.info.base_domain,
        servers=servers,
        max_life=r.max_life if r else None, max_renew=r.max_renew if r else None,
        reauth_after=(r.reauth_after or r.max_life) if r else None,
        auth_types=r.auth_types if r else (), default_shell=r.default_shell if r else None,
        cert_profiles=dict(r.cert_profiles) if r else {}, id_range=r.id_range if r else None,
        hbac=r.hbac if r else None)


def realm_ca(site: Site) -> tuple[str, ...] | None:
    """The realm CA's certificates (public/realm-ca.pem), each its DER as one base64
    string; None where the site holds no such file."""
    return site.realm_ca


def pubkey_only(site: Site, host: str) -> tuple[str, ...]:
    """The logins that authenticate on `host` by key alone (decisions 12, 29; model-shape
    3.3): root first, a product floor, then the host's command accounts, then every active
    account flagged `unattended`, each sorted, each once. Nobody types a second factor for
    them."""
    require_host(site, host)
    names = ["root"]
    names += sorted(a.name for a in command_accounts(site, host))
    names += sorted(a.name for a in active_accounts(site).values() if a.unattended)
    out = tuple(dict.fromkeys(names))
    bad = [n for n in out if not LOGIN.fullmatch(n)]
    if bad:
        raise ModelError([f"host {host}: {', '.join(bad)} is no login name ({LOGIN_RULE})"])
    return out


def infopipe_readers(site: Site, host: str) -> tuple[str, ...]:
    """The logins that read user attributes over SSSD's InfoPipe on `host`: those the
    types of the services it provides declare, sorted, each once."""
    cat = site.catalogue
    return tuple(sorted({login for s in site.services.values()
                         if host in providers(site, s.name) and s.type in cat.service_types
                         for login in cat.service_types[s.type].infopipe_readers}))


def hbac(site: Site) -> list[HbacRule]:
    """One rule per access entry: the class's hosts (implied classes count) and
    the groups that may log in there; `all` is every joined host."""
    out = []
    for cls, groups in site.identity.access.items():
        hosts = None if cls == ACCESS_ALL else tuple(
            h for h in hosts_with_class(site, cls) if not without_directory_client(site, h))
        out.append(HbacRule(cls, groups, hosts))
    return out


def persons(site: Site, enabled: bool = True) -> list[Person]:
    return [p for p in site.persons.values() if p.enabled or not enabled]


def leavers(site: Site) -> list[tuple[str, int]]:
    """On a site without a directory, login and uid of everyone who left it: the disabled rows
    and the retired ids. The same for every host: an account outlives the access rule that
    once admitted its person."""
    if backend(site) != "local":
        return []
    return sorted({(p.login, p.uid) for p in persons(site, enabled=False) if not p.enabled}
                  | {(r.login, r.uid) for r in site.people.retired_uids})


def root_keys(site: Site, host: str) -> tuple[str, ...]:
    """The break-glass keys in root's key file: every enabled person with `root`; none on a
    host without the directory client, whose root keys are placed by hand."""
    if without_directory_client(site, host):
        return ()
    return tuple(k for p in persons(site) if p.root for k in p.keys)


def holding_roles(site: Site, group: str) -> list[str]:
    """The role groups whose `holds` list the group."""
    return sorted(g.name for g in site.identity.groups.values() if group in g.holds)


def standing_groups(site: Site, *groups: str) -> list[str]:
    """The groups that stand for `groups` where a reader names them, each once: each itself
    and, on a directory or hosted directory site, every role that holds it, whose members
    the directory does not make members of it. A local site's memberships are derived at
    load, so there the groups alone. The one answer for every reader of a group."""
    local = backend(site) == "local"
    return list(dict.fromkeys(name for group in groups
                              for name in (group, *(() if local else holding_roles(site, group)))))


def watched_groups(site: Site) -> list[str]:
    """The groups reported and alerted on: those marked `watch` and what stands for them."""
    return sorted(standing_groups(site, *(g.name for g in site.identity.groups.values()
                                          if g.watch)))


def converged(site: Site, host: str) -> bool:
    """Whether the product converges the host: it has the `managed` class."""
    return MANAGED in expand_classes(site.catalogue, site.hosts[host].classes)


def entry_hosts(site: Site, entry: str) -> list[str]:
    """The hosts a catalogue entry applies to, from its name as the blocks carry it
    (`service type <t>`: the type's providers; `class <c>`: the class's hosts)."""
    if entry.startswith("service type "):
        kind = entry[len("service type "):]
        return sorted({h for s in site.services.values() if s.type == kind
                       for h in providers(site, s.name)})
    if entry.startswith("class "):
        return hosts_with_class(site, entry[len("class "):])
    raise ModelError([f"{entry}: not a catalogue entry"])


def infrastructure(site: Site) -> list[str]:
    """The converged hosts the site runs on rather than works at: a service's own host
    (`provided_by: {host}`), a hypervisor, a segment's router. A class-provided service
    (an agent on every host of a class) makes no host infrastructure; a parked host is in
    no derived set."""
    def compute() -> list[str]:
        pinned = {s.provider_host for s in site.services.values() if s.provider_host}
        routers = {a.owner for a in site_addresses(site)
                   if (seg := site.segments.get(a.segment)) is not None
                   and seg.gateway is not None and a.index == seg.gateway}
        return sorted(h.name for h in site.hosts.values()
                      if not h.parked and converged(site, h.name)
                      and (h.name in pinned or h.name in routers or hypervisor(site, h.name)))
    if "infrastructure" not in site.cache:
        site.cache["infrastructure"] = compute()
    return site.cache["infrastructure"]


def _grant_applies(site: Site, grant: Grant, host: str, have: frozenset[str]) -> bool:
    if grant.hosts is not None:
        return bool(have & set(grant.hosts)) or (
            INFRASTRUCTURE in grant.hosts and host in infrastructure(site))
    if grant.origin is None:
        return True
    # A grant for its block's command account is where the account is: on the push consumers
    # for one `at: push-consumers`, never on the type's own providers.
    if any(acct.origin == grant.origin and acct.name == grant.account
           for _, block in catalogue_command_blocks(site) for acct in block.values()):
        return any(a.origin == grant.origin and a.name == grant.account
                   for a in command_accounts(site, host))
    return host in entry_hosts(site, grant.origin)


def grants_on(site: Site, host: str) -> list[Grant]:
    """The grants that apply on a converged host: the site's (every host, or the
    classes they name) and the active catalogue entries' (their type's providers or
    their class's hosts unless they name classes). A host without the directory client
    takes only a command account's (`local_grant`): no group or account of a directory
    resolves there."""
    _host(site, host)
    if not converged(site, host):
        return []
    have = expand_classes(site.catalogue, site.hosts[host].classes)
    client_less = without_directory_client(site, host)
    return sorted((g for g in active_grants(site).values()
                   if _grant_applies(site, g, host, have)
                   and (not client_less or local_grant(site, g))), key=lambda g: g.name)


def local_grant(site: Site, grant: Grant) -> bool:
    """A grant to an account the directory does not hold: a command account, a local user
    its role makes on the host. A directory's sudo rule cannot name it."""
    return bool(grant.account) and grant.account not in active_accounts(site)


def unrendered_grants(site: Site, host: str) -> list[Grant]:
    """The host's grants no identity role renders: local_accounts and ldap_client write them
    on every converged host of their backend, the directory's sudo rules reach a realm member
    and the directory's own servers, except a `local_grant`. The rest (every grant on a
    directory site's host outside the realm, a local grant anywhere on one, and every grant of
    a host without the directory client) admin_keys writes, so a grant the model places is
    never a grant nobody wrote."""
    if without_directory_client(site, host):
        return grants_on(site, host)
    if backend(site) != "directory":
        return []
    inside = realm_member(site, host) or any(
        host in providers(site, s) for s in directory_services(site))
    return [g for g in grants_on(site, host) if not inside or local_grant(site, g)]


def admitted(site: Site, host: str) -> set[str]:
    """The groups whose members may log in on the host; none on a host without the
    directory client, which resolves no member of any."""
    if without_directory_client(site, host):
        return set()
    have = expand_classes(site.catalogue, site.hosts[host].classes)
    return {g for cls, groups in site.identity.access.items()
            if cls == ACCESS_ALL or cls in have for g in groups}


def _homes_servers(site: Site) -> set[str]:
    """The providers of the share whose dataset is the homes parent, or a scratch dataset
    (nfs-scratch: the server makes and owns each person's directory there)."""
    out = set()
    for share in site.storage.shares.values():
        ds = site.storage.datasets.get(share.dataset or "")
        if ds is not None and (ds.homes is not None or ds.scratch is not None):
            out |= set(providers(site, share.service))
    return out


def serves_persons(site: Site, host: str) -> bool:
    """A provider of a type flagged `persons` (an SMB passdb), of the homes share or of a
    scratch share:
    every enabled person has an account there."""
    cat = site.catalogue
    return host in _homes_servers(site) or any(
        host in providers(site, s.name) for s in site.services.values()
        if s.type in cat.service_types and cat.service_types[s.type].persons)


def local_users(site: Site, host: str) -> list[LocalUser]:
    """On a site without a directory, the persons and the service and shared accounts the
    host's access rules admit, every enabled person on a host that serves persons, and the
    accounts whose homes the host serves,
    with uid, groups, keys, shell, home and slot refs (doc/model/people.md, Local users); on a
    directory site, none."""
    _host(site, host)
    if backend(site) != "local" or not converged(site, host):
        return []
    from .homes import served_homes  # the homes and the slots derive from this module's queries
    from .secret_slots import slot_refs

    refs = slot_refs(site)
    groups = site.identity.groups
    allowed = admitted(site, host)
    everyone = serves_persons(site, host)
    # The server gives each home to its owner, so an account with one is on it.
    owners = {h.owner for _, h in served_homes(site, host)}
    r = site.identity.realm
    shell = r.default_shell if r else DEFAULT_SHELL
    out = []
    for p in persons(site):
        if everyone or set(p.groups or ()) & allowed:
            out.append(LocalUser(
                p.login, "person", p.uid, tuple((g, groups[g].gid) for g in p.groups or ()),
                p.keys, NOLOGIN if p.login_method == "none" else shell, None,
                refs.get(f"person/{ref_entity(p.login)}", ())))
    for acct in active_accounts(site).values():
        if acct.kind in ("service", "shared") and (set(acct.groups) & allowed
                                                   or acct.name in owners):
            keys = (acct.pubkey,) if acct.pubkey else tuple(
                k for p in persons(site) if acct.pubkeys_from_group in (p.groups or ())
                for k in p.keys)
            out.append(LocalUser(acct.name, acct.kind, acct.uid,
                                 tuple((g, groups[g].gid) for g in acct.groups), keys,
                                 acct.shell, acct.home,
                                 refs.get(f"account/{ref_entity(acct.name)}", ())))
    return out


def local_passwords(site: Site, host: str) -> dict[str, str]:
    """On a site without a directory, login -> the ref of the person's password slot for
    every person on the host whose login takes a password and whom the host's access
    admits. A host that holds the account only because it serves persons sets none: the
    lookup scope (`secret_slots`) and the binding read this one relation."""
    allowed = admitted(site, host)
    return {u.name: ref for u in local_users(site, host) if u.kind == "person"
            and {g for g, _ in u.groups} & allowed
            and (ref := f"person/{ref_entity(u.name)}/password") in u.slots}


def known_by(site: Site, group: str) -> list[str]:
    """The shared accounts whose password the group's members know, through the group itself
    or through a group it holds: an offboard of a member marks their slots for rotation
    (decision 38 C1)."""
    row = site.identity.groups.get(group)
    if row is None:
        raise ModelError([f"no identity group {group} in site {site.info.name}"])
    return sorted(a.name for a in active_accounts(site).values()
                  if a.known_by in (group, *row.holds))


def account_blocks(site: Site) -> list[tuple[str, dict[str, Account]]]:
    """The accounts blocks of the active catalogue entries, each with its entry."""
    cat = site.catalogue
    out = [(f"service type {t}", cat.service_types[t].accounts)
           for t in sorted(active_types(site)) if t in cat.service_types]
    out += [(f"class {c}", cat.classes[c].accounts)
            for c in sorted(active_classes(site)) if c in cat.classes]
    return out


def active_accounts(site: Site) -> dict[str, Account]:
    """The site's accounts with those of every active catalogue entry."""
    out = dict(site.identity.accounts)
    for _, accounts in account_blocks(site):
        for name, acct in accounts.items():
            out.setdefault(name, acct)
    return out


def push_consumers(site: Site) -> list[str]:
    """The hosts a certificate is pushed to."""
    return push_targets(site)


def account_hosts(site: Site, entry: str, acct: CommandAccount) -> list[str]:
    """Where a command account lives: the providers of its entry's type, the hosts of its
    entry's class that provide an ssh endpoint, the hosts a certificate is pushed to, or
    place's seats."""
    if acct.at == "push-consumers":
        return push_consumers(site)
    if acct.at == "seats":
        return place_seats(site)
    hosts = entry_hosts(site, entry)
    if entry.startswith("class "):  # a class's account lands where its hosts run sshd
        return [h for h in hosts if ssh_service(site, h) is not None]
    return hosts


def callers(site: Site, acct: CommandAccount) -> list[str]:
    """The prefixes the account's `from=` admits."""
    if acct.source.kind != "type":
        nets = {s.network for s in ref_sources(site, acct.source)}
    else:
        hosts = {h for s in site.services.values() if s.type == acct.source.name
                 for h in providers(site, s.name)}
        nets = {s.network for h in sorted(hosts) for s in ref_sources(site, Ref("host", h))}
    return [str(n) for n in sorted(nets, key=lambda n: (n.version, n))]


def command_accounts(site: Site, host: str) -> list[CommandAccountOn]:
    """The forced-command accounts the host carries, on either backend."""
    _host(site, host)
    out = []
    for entry, accounts in command_blocks(site):
        for acct in accounts.values():
            if host in account_hosts(site, entry, acct):
                out.append(CommandAccountOn(acct.name, acct.command, tuple(callers(site, acct)),
                                            acct.expiry_days, acct.origin))
    return sorted(out, key=lambda a: a.name)


def catalogue_command_blocks(site: Site) -> list[tuple[str, dict[str, CommandAccount]]]:
    """The command accounts the active catalogue entries declare, as declared: an account
    `from: site` has no source yet. For the name checks; everything else reads
    command_blocks."""
    cat = site.catalogue
    out = [(f"service type {t}", cat.service_types[t].command_accounts)
           for t in sorted(active_types(site)) if t in cat.service_types]
    out += [(f"class {c}", cat.classes[c].command_accounts)
            for c in sorted(active_classes(site)) if c in cat.classes]
    return out


def command_blocks(site: Site) -> list[tuple[str, dict[str, CommandAccount]]]:
    """The command accounts in effect: an account `from: site` takes the source policy.yml
    command_callers names for it; one the site names none for is inactive and left out,
    so it has no caller flow, no slot and no host account. So is an account `from: {type}`
    whose type no host of the site provides: it has no caller."""
    out = []
    for entry, accounts in catalogue_command_blocks(site):
        block = {}
        for name, acct in accounts.items():
            if acct.source is None:
                if name in site.command_callers:
                    block[name] = replace(acct, source=site.command_callers[name])
            elif acct.source.kind != "type" or any(
                    s.type == acct.source.name and providers(site, s.name)
                    for s in site.services.values()):
                block[name] = acct
        out.append((entry, block))
    return out


def grant_blocks(site: Site) -> list[tuple[str, dict[str, Grant]]]:
    """The grants blocks of the active catalogue entries, each with its entry."""
    cat = site.catalogue
    out = [(f"service type {t}", cat.service_types[t].grants)
           for t in sorted(active_types(site)) if t in cat.service_types]
    out += [(f"class {c}", cat.classes[c].grants)
            for c in sorted(active_classes(site)) if c in cat.classes]
    return out


def active_grants(site: Site) -> dict[str, Grant]:
    """The site's grants with those of every active catalogue entry."""
    out = dict(site.identity.grants)
    for _, grants in grant_blocks(site):
        for name, grant in grants.items():
            out.setdefault(name, grant)
    return out


@dataclass(frozen=True)
class PersonProfile:
    """A person's profile as onboarding applies it: the profile's values under the
    person's own."""
    login: str
    profile: str
    groups: tuple[str, ...]
    deliveries: dict[str, bool]
    params: dict[str, dict[str, Any]]  # delivery -> params, person over profile over default
    quotas: dict[str, str | None]  # home, offsite: person, profile, provider default


@dataclass(frozen=True)
class ProjectedPerson:
    """A person as an estate's nodes see it (cloud/projection.md 2)."""
    login: str
    uid: int
    gid: int  # the estate group's
    gecos: str
    mail: str | None
    keys: tuple[str, ...]


def delivery_blocks(site: Site) -> list[tuple[str, dict[str, Delivery]]]:
    cat = site.catalogue
    return [(f"service type {t}", cat.service_types[t].deliveries)
            for t in sorted(active_types(site)) if t in cat.service_types]


def active_deliveries(site: Site) -> dict[str, Delivery]:
    """The delivery contracts of the active types, in onboard order."""
    out = {name: d for _, block in delivery_blocks(site) for name, d in block.items()}
    return dict(sorted(out.items(), key=lambda kv: kv[1].order))


def recovery_group(site: Site) -> str | None:
    """The IdP's recovery group, the entitlement no profile may seed (K10)."""
    for svc in site.services.values():
        if svc.type == "idp" and providers(site, svc.name):
            return svc.params.get("recovery_group")
    return None


def _quota_default(site: Site, key: str) -> str | None:
    """The provider default of a quota: the homes parent's per-home quota."""
    if key == "home":
        return next((ds.homes["quota"] for ds in site.storage.datasets.values()
                     if ds.homes is not None), None)
    return None


def person_profile(site: Site, login: str) -> PersonProfile:
    person = site.persons.get(login)
    if person is None:
        raise ModelError([f"no person {login} in site {site.info.name}"])
    name = person.profile or site.people.default_profile
    profile = site.people.profiles[name]
    deliveries = active_deliveries(site)
    params: dict[str, dict[str, Any]] = {}
    for d, spec in deliveries.items():
        values = {k: s.default for k, s in spec.params.items() if not s.required}
        values.update(profile.params.get(d, {}))
        values.update(person.deliveries.get(d, {}))
        params[d] = values
    quotas = {k: person.quotas.get(k) or v for k, v in profile_quotas(site, name).items()}
    return PersonProfile(login, name, profile.groups, dict(profile.deliveries), params, quotas)


def profile_quotas(site: Site, name: str) -> dict[str, str | None]:
    """home, offsite: the profile's quota, else the provider default; a person's row may
    state its own over it."""
    profile = site.people.profiles[name]
    return {k: profile.quotas.get(k) or _quota_default(site, k) for k in ("home", "offsite")}


def estate_persons(site: Site, estate: str) -> tuple[ProjectedPerson, ...] | None:
    """The persons an estate's nodes carry: on a site without a directory every enabled
    member of the estate's group; None on a directory or hosted-ldap site, where the
    directory answers."""
    found = site.cloud.estates.get(estate)
    if found is None:
        raise ModelError([f"no estate {estate} in site {site.info.name}"])
    if backend(site) != "local":
        return None
    gid = site.identity.groups[found.group].gid
    return tuple(ProjectedPerson(p.login, p.uid, gid, p.gecos, p.mail, p.keys)
                 for p in persons(site) if found.group in (p.groups or ()))


def vpn_identities(site: Site, segment: str) -> tuple[str, tuple[str, ...] | None]:
    """A vpn segment's identity group and the persons it admits; None for the persons
    on a directory site, where the converge expands the group (people 9)."""
    seg = site.segments.get(segment)
    if seg is None or seg.members is None:
        raise ModelError([f"segment {segment}: no vpn segment with members in site "
                          f"{site.info.name}"])
    if backend(site) != "local":
        return seg.members, None
    return seg.members, tuple(p.login for p in persons(site) if seg.members in (p.groups or ()))


def _gives_root(grant: Grant) -> bool:
    """Full root: a group's grant of every command as root or anyone. A grant of fixed
    absolute commands is not, for the AUTH_SYS rule: it lets nobody act as another uid."""
    return grant.group is not None and grant.runas in ("root", "any") \
        and grant.commands == (GRANT_ALL,)


def root_grants(site: Site, host: str, server: str | None = None) -> list[str]:
    """site-ca: the grants that give a person full root on the host (`_gives_root`). A
    command account's grant is no person's; the break-glass keys of `root` persons are the
    operators', on every host, and not counted. With `server`, a role group's grant is left
    out where that group has full root on the server too: what it could reach through a
    client's AUTH_SYS it holds on the export already. An entitlement's stays, since an
    entitlement is held person by person."""
    held = set() if server is None else {
        g.group for g in grants_on(site, server) if _gives_root(g)
        and (grp := site.identity.groups.get(g.group)) is not None and grp.tier == "role"}
    return [g.name for g in grants_on(site, host) if _gives_root(g) and g.group not in held]


def full_root(site: Site) -> list[str]:
    """The grants that give every command (`commands: [ALL]`), one line each: who, as whom,
    on which hosts. Allowed, and listed by `fundament check` as a finding."""
    hosts = [h for h in sorted(site.hosts) if converged(site, h)]
    out = []
    for g in sorted(active_grants(site).values(), key=lambda g: g.name):
        if g.commands != (GRANT_ALL,):
            continue
        who = f"group {g.group}" if g.group else f"account {g.account}"
        on = [h for h in hosts if g in grants_on(site, h)]
        out.append(f"grant {g.name}: {who} runs every command as {g.runas} on "
                   f"{', '.join(on) or 'no host'}")
    return out


def passwordless_grants(site: Site) -> list[str]:
    """On a site without a directory, a grant on a converged host that asks for a password
    (no `!authenticate`) to a group with a member who logs in by key only: sudo asks that
    person for a password the person has not got. One line per grant and person; a person
    with `login: none` logs in nowhere and is left out."""
    if backend(site) != "local":
        return []
    placed = {g.name for h in sorted(site.hosts) if converged(site, h) for g in grants_on(site, h)}
    out = []
    for g in sorted(active_grants(site).values(), key=lambda g: g.name):
        if g.name not in placed or not g.group or "!authenticate" in g.options:
            continue
        for p in sorted(persons(site), key=lambda p: p.login):
            if g.group in (p.groups or ()) and p.login_method == "key":
                out.append(f"grant {g.name}: person {p.login} logs in by key only and cannot "
                           f"use it; sudo asks for a password (add !authenticate to the "
                           "grant, or give the person a password login)")
    return out


def vpn_identity(site: Site, login: str) -> tuple[str, list[str]]:
    """site-ca: a VPN client certificate's subject and names for an enabled person: the
    login, and the mail address the IPsec peer identifies the person by (the person's own,
    else `<login>@<base domain>`). Refused for anyone else, a departed person included, and
    on a local site for a person no vpn segment's identity group admits."""
    found = [p for p in site.persons.values() if p.login == login]
    if not found or not found[0].enabled:
        raise ModelError([f"no enabled person {login} in site {site.info.name}"])
    # Where the directory holds the members (None), the router's identity list decides.
    admitted = [s.name for s in site.segments.values() if s.members is not None
                and ((admits := vpn_identities(site, s.name)[1]) is None or login in admits)]
    if not admitted:
        raise ModelError([f"person {login}: no vpn segment admits them (a segment's members)"])
    return login, [found[0].mail or f"{login}@{site.info.base_domain}"]
