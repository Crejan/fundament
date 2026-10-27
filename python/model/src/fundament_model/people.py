"""Persons and accounts: the backend, the realm, login rules, grants, local and command accounts."""

from __future__ import annotations

from dataclasses import dataclass, replace

from .edge import push_targets
from .entities import ACCESS_ALL, MANAGED, CommandAccount, Grant, Person, Ref, Site
from .errors import ModelError
from .query import (
    active_classes,
    active_types,
    expand_classes,
    hosts_with_class,
    providers,
    ssh_service,
)
from .sources import ref_sources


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


@dataclass(frozen=True)
class HbacRule:
    name: str  # the class, or `all`
    groups: tuple[str, ...]
    hosts: tuple[str, ...] | None  # None: every joined host


@dataclass(frozen=True)
class LocalUser:
    login: str
    name: str
    uid: int
    groups: tuple[tuple[str, int], ...]  # (group, gid)
    keys: tuple[str, ...]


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
    """`directory` where a directory service is active, else `local`: the site's
    persons become directory users or local users, from the same rows."""
    return "directory" if directory_services(site) else "local"


def realm(site: Site) -> RealmInfo:
    r = site.identity.realm
    servers = tuple(h for s in directory_services(site) for h in providers(site, s))
    return RealmInfo(
        name=site.info.realm, domain=site.info.base_domain, servers=servers,
        max_life=r.max_life if r else None, max_renew=r.max_renew if r else None,
        reauth_after=(r.reauth_after or r.max_life) if r else None,
        auth_types=r.auth_types if r else (), default_shell=r.default_shell if r else None,
        cert_profiles=dict(r.cert_profiles) if r else {}, id_range=r.id_range if r else None)


def hbac(site: Site) -> list[HbacRule]:
    """One rule per access entry: the class's hosts (implied classes count) and
    the groups that may log in there; `all` is every joined host."""
    out = []
    for cls, groups in site.identity.access.items():
        hosts = None if cls == ACCESS_ALL else tuple(hosts_with_class(site, cls))
        out.append(HbacRule(cls, groups, hosts))
    return out


def persons(site: Site, enabled: bool = True) -> list[Person]:
    return [p for p in site.persons.values() if p.enabled or not enabled]


def root_keys(site: Site) -> tuple[str, ...]:
    """The break-glass keys in root's key file: every enabled person with `root`."""
    return tuple(k for p in persons(site) if p.root for k in p.keys)


def watched_groups(site: Site) -> list[str]:
    return sorted(g.name for g in site.identity.groups.values() if g.watch)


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


def _grant_applies(site: Site, grant: Grant, host: str, have: frozenset[str]) -> bool:
    if grant.hosts is not None:
        return bool(have & set(grant.hosts))
    return grant.origin is None or host in entry_hosts(site, grant.origin)


def grants_on(site: Site, host: str) -> list[Grant]:
    """The grants that apply on a converged host: the site's (every host, or the
    classes they name) and the active catalogue entries' (their type's providers or
    their class's hosts unless they name classes)."""
    _host(site, host)
    if not converged(site, host):
        return []
    have = expand_classes(site.catalogue, site.hosts[host].classes)
    return sorted((g for g in active_grants(site).values()
                   if _grant_applies(site, g, host, have)), key=lambda g: g.name)


def admitted(site: Site, host: str) -> set[str]:
    """The groups whose members may log in on the host."""
    have = expand_classes(site.catalogue, site.hosts[host].classes)
    return {g for cls, groups in site.identity.access.items()
            if cls == ACCESS_ALL or cls in have for g in groups}


def local_users(site: Site, host: str) -> list[LocalUser]:
    """On a site without a directory, the persons the host's access rules admit, as
    local users with their uid and groups; on a directory site, none."""
    _host(site, host)
    if backend(site) == "directory" or not converged(site, host):
        return []
    groups = site.identity.groups
    allowed = admitted(site, host)
    out = []
    for p in persons(site):
        if set(p.groups or ()) & allowed:
            out.append(LocalUser(p.login, p.name, p.uid,
                                 tuple((g, groups[g].gid) for g in p.groups), p.keys))
    return out


def push_consumers(site: Site) -> list[str]:
    """The hosts a certificate is pushed to."""
    return push_targets(site)


def account_hosts(site: Site, entry: str, acct: CommandAccount) -> list[str]:
    """Where a command account lives: the providers of its entry's type, the hosts of its
    entry's class that provide an ssh endpoint, or the hosts a certificate is pushed to."""
    if acct.at == "push-consumers":
        return push_consumers(site)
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
    so it has no caller flow, no slot and no host account."""
    out = []
    for entry, accounts in catalogue_command_blocks(site):
        block = {}
        for name, acct in accounts.items():
            if acct.source is not None:
                block[name] = acct
            elif name in site.command_callers:
                block[name] = replace(acct, source=site.command_callers[name])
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
