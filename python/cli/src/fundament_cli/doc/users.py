"""The user guide of a site (`fundament doc --audience users`): a start page and one page per
person profile, for the people who use the site rather than run it.

A tree of its own, never mixed with the administrator's, which carries the firewall plans, the
flows, the addresses and the secret slots. Every fact is a view over the model's queries
(person profiles, access, grants, entitlements, shares, publications); every sentence about
what a type or a right gives a person is the catalogue's `user_text` or `user_rights`. A
profile stands for its groups: on a directory site the memberships live in the directory, so
the guide says what a profile's groups give, never what one person holds. No page per person:
it would publish names. A profile that logs in on a host behind the SSH entry has an ssh client
config beside its page: the way the rules admit to each such host, and nothing the page does not
name. An administrator's is in no guide (`fundament doc --ssh-config` writes it). A part of the
site adds a block to the config and a page on bringing data home from it. The site's own pages
for its users (`<site>/doc/users/`) are copied in by the caller.
"""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from jinja2 import Environment

from fundament_model import (
    backend,
    connection,
    grants_on,
    hosts_with_class,
    names,
    persons,
    place_seats,
    providers,
    realm,
    rendered_flows,
    seat_manager_seats,
)
from fundament_model.approvals import agent_services, agent_url, client_release
from fundament_model.backup_plan import sanoid_counts
from fundament_model.bindings import host_name_fqdn
from fundament_model.datasets import export_options
from fundament_model.derived import COMMAND_ORIGIN
from fundament_model.entities import ACCESS_ALL, GRANT_ALL, Ref, Service, ServiceType, Share, Site
from fundament_model.entitlements import entitlement_hosts, entitlements, gate_groups
from fundament_model.errors import ModelError
from fundament_model.memo import per_site
from fundament_model.people import (
    active_accounts,
    active_grants,
    admitted,
    converged,
    delivery_blocks,
    profile_quotas,
)
from fundament_model.profile_table import PREDICATES, params_for
from fundament_model.query import (
    classes_of,
    endpoint_segments,
    expand_classes,
    name_on,
    share_server,
    shares_for_class,
    ssh_service,
)
from fundament_model.resolve import Address, host_addresses, site_addresses
from fundament_model.servers import verdict
from fundament_model.sources import ref_sources

from . import places

# The site's pages for its users, by their path in the site directory; copied under OWN.
OWN_DIR = Path("doc", "users")
OWN = "site/"
# The pages the start page names first, each optional: (file, title).
OWN_PAGES = (("getting-an-account.md", "Getting an account"), ("clients.md", "Clients"),
             ("rules.md", "Rules"), ("help.md", "Help"))
PROFILES = "profiles/"
SSH = "ssh/"
PARTS = "parts/"
DEFAULT_OUT = Path(".cache", "doc-users")

# The types a section of the guide is about.
ENTRY = "ssh-bastion"
VPN = "ikev2"
IDP = "idp"
CA = "ca"
SEAT = "dcv"
RESERVE = "seat-manager"
PLACE = "place"
BOOKING = "cloud-booking"
DESKTOPS = (SEAT, RESERVE, PLACE, BOOKING)
SECTION_TYPES = frozenset({ENTRY, VPN, IDP, CA, *DESKTOPS})
# The role input that names who may claim a seat on a host.
SEAT_GROUP = "fundament.workstation.dcv_server.dcv_server_seat_group"
# The segment roles a person's machine sits on, a VPN pool aside.
PERSON_SEGMENTS = ("internal", "guest")

METHODS = {"key": "an SSH key", "password": "your password",
           "key+password": "an SSH key and your password", "none": "no login on a host"}


def user_meets(stype: ServiceType) -> bool:
    """A type the guide shows a user: a section's own, one they sign in to or log in at, one
    that holds an account, a share or a right of theirs, or acts for their agents."""
    return stype.name in SECTION_TYPES or bool(
        stype.sso or stype.deliveries or stype.persons or stype.exports or stype.own_auth
        or stype.oidc_gate or stype.agents or stype.user_rights or stype.directory)


def sentence(text: str | None) -> str:
    """A description the site wrote without its full stop, with one."""
    text = (text or "").strip()
    return text if not text or text[-1] in ".!?" else f"{text}."


def _of_type(site: Site, kind: str) -> list[Service]:
    return [s for _, s in sorted(site.services.items())
            if s.type == kind and providers(site, s.name)]


def _text(site: Site, kind: str) -> str:
    stype = site.catalogue.service_types.get(kind)
    return (stype.user_text or "") if stype else ""


def _unique(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(items))


def _public_names(site: Site, host: str) -> list[str]:
    """The names a user types for the host from outside: its public ones, else its own."""
    public = [n.fqdn for n in names(site, host) if n.public and not n.retired]
    return public or places.typed_names(site, host)[:1] or [host]


def on(site: Site, segment: str, groups: set[str]) -> bool:
    """Whether a member of the groups may sit on the segment: an internal or guest one, or a
    VPN pool whose identity their groups hold; never a management, backend, public or tunnel
    segment."""
    seg = site.segments.get(segment)
    if seg is None:
        return False
    if seg.role == "vpn":
        return seg.members is None or seg.members in groups
    return seg.role in PERSON_SEGMENTS


def _networks(site: Site, ref: Ref, groups: set[str],
              seen: frozenset[str] = frozenset()) -> list[str]:
    """The networks a flow's source stands for that a member of the groups may be on, by name;
    a host is no network."""
    if ref.kind == "internet":
        return ["the internet"]
    if ref.kind in ("segment", "portal"):
        return [ref.name] if on(site, ref.name, groups) else []
    if ref.kind == "foreign":
        return [f"{ref.name} (foreign)"]
    group = site.groups.get(ref.name) if ref.kind == "group" else None
    if group is None or ref.name in seen:
        return []
    return [*(s for s in group.segments if on(site, s, groups)),
            *(n for g in group.groups
              for n in _networks(site, Ref("group", g), groups, seen | {ref.name}))]


def _reached_from(site: Site, service: str, groups: set[str]) -> list[str]:
    target = Ref("service", service)
    return sorted(set(n for f in rendered_flows(site) if f.action == "allow"
                      and f.target == target for n in _networks(site, f.source, groups)))


def _urls(site: Site, service: str, groups: set[str]) -> list[str]:
    return [r["url"] for r in web(site, groups) if r["service"] == service]


# --- the sections -----------------------------------------------------------------------------

def portals(site: Site, groups: set[str]) -> list[dict[str, str]]:
    """The segments whose captive portal admits the groups (no `groups`: every account), with
    the address it signs a person in at."""
    out = []
    for _, seg in sorted(site.segments.items()):
        sso = (seg.portal or {}).get("sso") or {}
        admits = sso.get("groups")
        if seg.portal is not None and (not admits or set(admits) & groups):
            out.append({"segment": seg.name, "sso": bool(sso),
                        "origin": sso.get("origin", "")})
    return out


def _entry(site: Site, svc: Service, groups: set[str]) -> dict[str, Any]:
    by_host = {h: _public_names(site, h) for h in providers(site, svc.name)}
    return {"service": svc.name, "hosts": by_host,
            "names": _unique(n for found in by_host.values() for n in found),
            "from": _reached_from(site, svc.name, groups)}


def login(site: Site, name: str, groups: set[str], hosts: list[str]) -> dict[str, Any]:
    """How a member of the profile logs in: where the account lives; where the profile logs in
    on a host, the login methods of its persons and the SSH entry with the networks it is
    reached from; the VPN segments its groups hold, the certificates they may be issued, the
    captive portals that admit them, the web login."""
    kind = backend(site)
    default = site.people.default_profile
    methods = sorted({p.login_method for p in persons(site)
                      if (p.profile or default) == name}) if hosts else []
    vpn = [s.name for _, s in sorted(site.segments.items()) if s.members in groups]
    profiles = site.identity.realm.cert_profiles if site.identity.realm else {}
    return {
        "backend": kind, "realm": realm(site).name if kind == "directory" else "",
        "auth_types": list(realm(site).auth_types) if kind == "directory" else [],
        "methods": [METHODS.get(m, m) for m in methods],
        "entry": [_entry(site, s, groups) for s in _of_type(site, ENTRY)] if hosts else [],
        "entry_text": _text(site, ENTRY),
        "vpn": vpn,
        "vpn_via": _unique(n for s in _of_type(site, VPN) for h in providers(site, s.name)
                           for n in _public_names(site, h)) if vpn else [],
        "vpn_text": _text(site, VPN) if vpn else "",
        "certificates": [str(p.get("display_name") or p.get("description") or n)
                         for n, p in sorted(profiles.items())
                         if p.get("requires_group") in (None, *groups)],
        "issuers": [{"service": s.name, "text": _text(site, CA)} for s in _of_type(site, CA)],
        "portals": portals(site, groups),
        "web": [{"service": s.name, "urls": urls, "text": _text(site, IDP)}
                for s in _of_type(site, IDP) if (urls := _urls(site, s.name, groups))],
    }


# The predicates of the profile rows that give a host the site's people: the directory's client
# and server, the local users, the hosted directory's client.
ACCOUNTS = ("realm_member", "directory_provider", "local_accounts", "ldap_client")


def _has_accounts(site: Site, host: str) -> bool:
    """Whether a person `access` admits has an account on the host: without one the login is
    root's alone."""
    return (converged(site, host) and not site.hosts[host].parked
            and any(PREDICATES[p](site, host) for p in ACCOUNTS))


def administers(site: Site, groups: set[str]) -> bool:
    """Whether one of the groups is admitted to every host (`access: all`): an administrator's
    profile, whose ssh client config no guide carries."""
    return bool(groups & set(site.identity.access.get(ACCESS_ALL, ())))


def login_hosts(site: Site, groups: set[str]) -> list[dict[str, Any]]:
    """Per access entry that admits one of the groups: the class, what it is, its hosts with the
    site's accounts; an entry of none is left out."""
    out = []
    for cls, allowed in sorted(site.identity.access.items()):
        if not set(allowed) & groups:
            continue
        if cls == ACCESS_ALL:
            out.append({"class": "every host", "what": "Every host with the site's accounts.",
                        "hosts": [h for h in sorted(site.hosts) if _has_accounts(site, h)]})
            continue
        known = site.catalogue.classes.get(cls)
        out.append({"class": cls, "what": known.description if known else "",
                    "hosts": [h for h in hosts_with_class(site, cls) if _has_accounts(site, h)]})
    return [row for row in out if row["hosts"]]


@per_site
def _ssh_from(site: Site, source: Ref, host: str) -> list[Address]:
    """The host's attachments of its ssh endpoint the rules admit ssh to from the source, a
    segment or a host, as the controller's connection judges: a forced-command account's caller
    flow opens no session. A host goes out at its attachment on the target's own segment, where
    it has one."""
    svc = ssh_service(site, host)
    if svc is None:
        return []
    addrs = site_addresses(site)
    ep = next(e for e in site.services[svc].endpoints if e.name == "ssh")
    segs = endpoint_segments(addrs, ep, host)
    flows = tuple(f for f in rendered_flows(site) if f.origin != COMMAND_ORIGIN)
    out = [s for s in ref_sources(site, source) if s.segment and s.network.version == 4]
    return [a for a in host_addresses(addrs, host) if a.segment in segs and any(
        verdict(site, s.network, s.segment, host, a.address, a.segment, ep.proto, ep.ports.first,
                flows) is None for s in [n for n in out if n.segment == a.segment] or out)]


def _dns_names(site: Site, host: str) -> dict[str, Address]:
    """The host's names in the site's DNS, each with the attachment it leads to: the one the host
    answers to as itself, its name on each of its segments, its further ones; no BMC's and no
    publication's."""
    own = {a.address: a for a in host_addresses(site_addresses(site), host)}
    known = {n.fqdn: own[n.address] for n in names(site, host)
             if not n.retired and n.address in own}
    return {n: known[n] for n in (host_name_fqdn(site, host),
                                  *(name_on(site, host, a.segment) for a in own.values()),
                                  *places.typed_names(site, host)) if n in known}


def _way(site: Site, host: str, via: str, sources: list[Ref],
         groups: set[str]) -> dict[str, Any] | None:
    """The host's name at an attachment that admits ssh from one of the sources, and which do;
    the first on a segment a member of the groups may be on, so that a management zone is named
    only where no other name leads there; empty without one. None where no source is admitted."""
    at = {s.name: _ssh_from(site, s, host) for s in sources}
    if not any(at.values()):
        return None
    known = {n: a for n, a in _dns_names(site, host).items()
             if any(a in found for found in at.values())}
    name = next((n for n, a in known.items() if on(site, a.segment, groups)),
                next(iter(known), ""))
    return {"name": name, "via": via,
            "from": tuple(s for s, found in at.items() if known.get(name) in found)}


def _carrier(site: Site, host: str) -> str | None:
    """The host the model's own jump to this one goes through (`guests.connection`)."""
    try:
        conn = connection(site, host)
    except ModelError:
        return None
    return conn.via if conn.method == "ssh" else None


# Why the ssh client config has no block for a login host.
UNNAMED = "no name in the site's DNS leads to it"
ADMIN_ONLY = "reached from the admin network, not through the entry"
UNREACHED = "not reachable from where you are"


def ssh_ways(site: Site, groups: set[str], entries: dict[str, list[str]],
             hosts: list[str], own: bool = True
             ) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    """The way ssh takes to each login host that is no entry: through the first entry where the
    rules admit ssh from it; else directly where they admit it from a network a member of the
    groups may be on (not with `own` false: a part's networks are not where the person is);
    else by the model's own jump, through a carrier reached by either. And why each other host
    has none. `entries` are login hosts too, perhaps none."""
    entry = next(iter(entries), None)
    mine = [Ref("segment", s) for s in site.segments if on(site, s, groups)] if own else []
    admin = [Ref("segment", s.name) for s in site.segments.values() if s.role == "management"]
    tried = {h: [w for w in (_way(site, h, entry, [Ref("host", entry)], groups) if entry else None,
                             _way(site, h, "", mine, groups)) if w]
             for h in hosts if h not in entries}
    ways = {h: named[0] for h, found in tried.items() if (named := [w for w in found if w["name"]])}
    reached = {*entries, *ways}
    left = {}
    for h in (h for h in tried if h not in ways):
        if (via := _carrier(site, h)) in reached:
            found = _way(site, h, via, [Ref("host", via)], groups)
            if found and found["name"]:
                ways[h] = found
                continue
            tried[h] += [found] if found else []
        left[h] = (UNNAMED if tried[h] else ADMIN_ONLY
                   if entry and any(_ssh_from(site, s, h) for s in admin) else UNREACHED)
    return ways, left


def ssh_blocks(profile: str, entries: dict[str, list[str]], ways: dict[str, dict[str, Any]],
               more: Iterable[dict[str, Any]] = ()) -> list[dict[str, Any]]:
    """The blocks of a profile's ssh client config: each entry host by its names, which no jump
    leads to; each host with a way by the name it is reached at and its own name, through the
    host on the way by the name that one has in the file; then `more`, the parts' blocks. None
    where no host has a way. A name that would stand for two hosts, of the site or of a part, is
    refused: ssh takes the first block and says nothing of the second."""
    more = list(more)
    if not ways and not more:
        return []
    first = {**{h: w["name"] for h, w in ways.items()},
             **{h: known[0] for h, known in entries.items()}, "": "none"}
    out = [{"host": h, "names": known, "hostname": "", "jump": "none"}
           for h, known in entries.items()]
    out += [{"host": h, "names": [h], "hostname": known[0], "jump": "none"}
            for h, known in entries.items() if h not in known]
    out += [{"host": h, "names": _unique([w["name"], h]), "hostname": w["name"],
             "jump": first[w["via"]]} for h, w in sorted(ways.items())]
    out += more
    held: dict[str, set[str]] = {}
    for block in out:
        for name in block["names"]:
            held.setdefault(name.lower(), set()).add(block["host"])
    if twice := {n: sorted(hs) for n, hs in sorted(held.items()) if len(hs) > 1}:
        raise ModelError([f"the ssh config of the profile {profile}: {n} would stand for the "
                          f"hosts {' and '.join(hs)}" for n, hs in twice.items()])
    return out


def _grouped(rows: Iterable[tuple[Any, str]]) -> list[tuple[Any, list[str]]]:
    """(key, host) rows as each key's hosts, in order."""
    out: dict[Any, list[str]] = {}
    for key, host in rows:
        out.setdefault(key, []).append(host)
    return list(out.items())


# --- a part of the site -----------------------------------------------------------------------

def twin_name(part: str, host: str) -> str:
    """The name a person types for a twin or a travelling machine of the part: the names it has
    are its original's, which the site's block holds."""
    return f"{part}-{host}"


def typed_name(part: Site, host: str) -> str:
    """A host of the part by the name its block carries: a twin's or a travelling machine's
    `twin_name`, the part's own host by its own."""
    h = part.hosts[host]
    return twin_name(part.part.name, host) if h.twin or h.travelling else host


def way_in(site: Site, part: Site) -> dict[str, Any] | str:
    """How a person comes from the site's SSH entry into the part: the node's forward of a gate's
    ssh (a provider of the part's entry service), whose sources hold the entry's address, at the
    node's name in the site's DNS on the segment the entry stands on. Why there is none, else:
    across the site's appliance the file judges no way."""
    home = site_addresses(site)
    entries = [h for s in _of_type(site, ENTRY) for h in providers(site, s.name)]
    if not entries:
        return "the site has no SSH entry"
    for svc in _of_type(part, ENTRY):
        for fwd in (f for f in svc.forwards if f.endpoint == "ssh"):
            at = {a.address for a in host_addresses(site_addresses(part), fwd.via)
                  if a.segment == fwd.segment}
            node = [a for a in host_addresses(home, fwd.via) if a.address in at]
            known = [n.fqdn for n in names(site, fwd.via)
                     if not n.retired and node and n.address == node[0].address]
            sources = [s.network for r in fwd.sources for s in ref_sources(part, r)]
            for entry in entries:
                if known and any(a.segment == node[0].segment and any(
                        ipaddress.ip_address(a.address) in n for n in sources)
                        for a in host_addresses(home, entry)):
                    gate = providers(part, svc.name)[0]
                    return {"entry": entry, "gate": gate, "alias": typed_name(part, gate),
                            "node": fwd.via, "hostname": known[0], "port": fwd.port}
    return "no forward of the part's node takes the site's entry to its gate"


def part_ssh(site: Site, part: Site, groups: set[str],
             entries: dict[str, list[str]]) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """The part's blocks of a profile's file: the gate by its name, at the node's forward through
    the site's entry; each of the profile's login hosts there the part's rules admit ssh to from
    the gate, through it, by the name its block carries. And why each other one has none. None
    where the profile logs in at neither the site's entry nor the gate."""
    way = way_in(site, part)
    hosts = sorted({h for row in login_hosts(part, groups) for h in row["hosts"]})
    if isinstance(way, str) or way["entry"] not in entries or way["gate"] not in hosts:
        return [], {}
    p, gate = part.part.name, way["gate"]
    ways, left = ssh_ways(part, groups, {gate: [way["alias"]]}, hosts, own=False)
    typed = {h: [typed_name(part, h)] if typed_name(part, h) != h else _unique([w["name"], h])
             for h, w in ways.items()}
    first = {h: known[0] for h, known in typed.items()} | {gate: way["alias"]}
    out = [{"host": f"{gate} in part {p}", "names": [way["alias"]], "hostname": way["hostname"],
            "port": way["port"], "jump": entries[way["entry"]][0]}]
    out += [{"host": f"{h} in part {p}", "names": typed[h], "hostname": w["name"],
             "jump": first[w["via"]]} for h, w in sorted(ways.items())]
    return out, {typed_name(part, h): why for h, why in left.items()}


def fingerprint(key: str) -> str:
    """A public key as ssh shows it on a first connection: its type and SHA256 digest."""
    kind, blob = key.split()[:2]
    digest = base64.b64encode(hashlib.sha256(base64.b64decode(blob)).digest()).decode()
    word = "ECDSA" if kind.startswith("ecdsa") else kind.removeprefix("ssh-").upper()
    return f"{word} SHA256:{digest.rstrip('=')}"


def _reached_at(part: Site, gate: str, host: str) -> str:
    """The name the gate reaches the host's ssh at in the part's DNS; empty without one."""
    found = _ssh_from(part, Ref("host", gate), host)
    return next((n for n, a in _dns_names(part, host).items() if a in found), "")


def holds_homes(site: Site, share: Share) -> bool:
    """Whether the share holds the homes: its dataset is the homes parent, or it is mounted at
    /home or under it (`data`'s rule, `query.home_mounts`)."""
    ds = site.storage.datasets.get(share_dataset(site, share) or "")
    return (ds is not None and ds.homes is not None) or _home(share.mount_path)


def _writable_at(site: Site, share: Share, host: str) -> bool:
    """Whether the host mounts the share by a class of its own and nothing mounts it read-only:
    not the export, not the mount, not a bind."""
    # A class mounts what names it or a class it implies (`query.shares_for_class`).
    mounted = share.mount_path and set(share.classes) & expand_classes(
        site.catalogue, tuple(classes_of(site, host)))
    return bool(mounted) and export_options(site, share).get("rw", True) and (
        "ro" not in share.options and not any(b.ro for b in share.binds))


def way_home(site: Site, part: Site) -> dict[str, Any]:
    """The part's page "bring your data home": the way in, the host keys, and the rsync lines:
    your home from the gate, once, for whoever logged in there; each shared account of the
    part's `homes` from the part's own host the gate reaches where the account may log in, as
    the account in a second hop; each share of `shares` the gate mounts writable, no homes
    share. The other entries of `homes` are counted, never named: a person's login is no part
    of the guide."""
    p = part.part
    way = way_in(site, part)
    out: dict[str, Any] = {"part": p.name, "site": site.info.name, "why": "", "way": None,
                           "accounts": [], "shares": []}
    if isinstance(way, str):
        return {**out, "why": way}
    gate, alias = way["gate"], way["alias"]
    accounts = active_accounts(part)
    out.update(way=way, entry=_public_names(site, way["entry"])[0],
               home=f"rsync -a {alias}: ./{p.name}-home/",
               sent=sum(login not in accounts for login in p.homes))
    keys = [{"host": f"`{alias}`", "prompt": f"`[{way['hostname']}]:{way['port']}`", "of": gate}]
    own = [h for h in sorted(part.hosts) if h != p.node and typed_name(part, h) == h
           and _has_accounts(part, h)]
    for login in (h for h in p.homes if h in accounts):
        at = [h for h in own if admitted(part, h) & set(accounts[login].groups)
              and _reached_at(part, gate, h)]
        name = _reached_at(part, gate, at[0]) if at else ""
        out["accounts"].append({"account": login, "host": at[0] if at else "", "line": (
            f"rsync -a -e 'ssh -J {alias}' {login}@{name}: ./{p.name}-{login}/") if at else ""})
        if at and all(k["of"] != at[0] for k in keys):
            keys.append({"host": f"`{name}`", "prompt": f"`{name}`", "of": at[0]})
    for name in p.shares:
        share = part.storage.shares[name]
        if not holds_homes(part, share) and _writable_at(part, share, gate):
            out["shares"].append({"share": name, "path": share.mount_path,
                                  "line": f"rsync -a {alias}:{share.mount_path}/ "
                                          f"./{p.name}-{name}/"})
    # The key ssh asks a person to trust at each host, the part's own half, never its original's.
    for k in keys:
        key = part.host_key_public.get(k["of"])
        try:
            k["fingerprint"] = f"`{fingerprint(key)}`" if key else "not in the site yet"
        except ValueError:
            raise ModelError([f"public/parts/{p.name}/host/{k['of']}/ssh-host-key.pub is not "
                              "a public key: its type and base64 key are expected"]) from None
    out["keys"] = keys
    return out


def ssh_client(site: Site, name: str, groups: set[str], entry: list[dict[str, Any]],
               hosts: list[str], parts: Iterable[Site] = ()) -> dict[str, Any] | None:
    """The profile's ssh client config, from the entry and the login hosts its page shows, with
    the hosts it reaches without the entry and from where, and those it leaves out and why; a
    block more per part it reaches; None where it has no block. A jump logs in where it passes:
    a host of the entry that is no login host is none for the file."""
    entries = {h: known for e in entry for h, known in e["hosts"].items() if h in hosts}
    ways, left = ssh_ways(site, groups, entries, hosts) if entry else ({}, {})
    of_parts = [(p.part.name, *part_ssh(site, p, groups, entries)) for p in parts]
    blocks = ssh_blocks(name, entries, ways, (b for _, found, _ in of_parts for b in found))
    return {"file": f"{SSH}{name}.conf", "site": site.info.name, "blocks": blocks,
            "names": [n for b in blocks for n in b["names"]], "example": blocks[-1]["names"][-1],
            "entered": bool(entries),
            "direct": _grouped((w["from"], h) for h, w in sorted(ways.items()) if not w["via"]),
            "left": _grouped((why, h) for h, why in sorted(left.items())),
            "parts": [{"part": p, "names": [b["names"][-1] for b in found],
                       "left": _grouped((why, h) for h, why in sorted(gone.items()))}
                      for p, found, gone in of_parts if found]} if blocks else None


def _sudo(runas: str, command: str) -> str:
    who = "" if runas == "root" else "-u <user> " if runas in ("any", "ALL") else f"-u {runas} "
    return f"sudo {who}{'<any command>' if command == GRANT_ALL else command}"


def grants(site: Site, groups: set[str], hosts: list[str]) -> list[dict[str, Any]]:
    """The sudo rules the groups hold, as commands, with the login hosts they apply on."""
    held = {h: {g.name for g in grants_on(site, h)} for h in hosts}
    return [{"name": g.name, "what": g.description,
             "commands": [_sudo(g.runas, c) for c in g.commands],
             "hosts": [h for h in hosts if g.name in held[h]]}
            for g in sorted(active_grants(site).values(), key=lambda g: g.name)
            if g.group in groups]


def _named(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value} if value else set()
    return {str(v) for v in value or ()}


def rights(site: Site, groups: set[str]) -> list[dict[str, Any]]:
    """What the groups may do beyond logging in: each entitlement they stand for, where it
    lands; each service whose type gives the groups a param names a right (`user_rights`),
    the desktops' own aside."""
    out = [{"text": ent.user_text or ent.description,
            "where": ", ".join(entitlement_hosts(site, ent))}
           for ent in entitlements(site).values() if ent.group in groups]
    for svc in sorted(site.services.values(), key=lambda s: s.name):
        stype = site.catalogue.service_types[svc.type]
        if svc.type in DESKTOPS or not providers(site, svc.name):
            continue
        for param, text in stype.user_rights.items():
            if _named(svc.params.get(param)) & groups:
                where = [f"<{u}>" for u in _urls(site, svc.name, groups)] \
                    or providers(site, svc.name)
                out.append({"text": text, "where": f"{svc.name}, {', '.join(where)}"})
    return out


def _size(n: int) -> str:
    for unit, factor in (("T", 1 << 40), ("G", 1 << 30), ("M", 1 << 20)):
        if n >= factor and n % factor == 0:
            return f"{n // factor}{unit}"
    return f"{n} bytes"


def _target(target: tuple[str, str]) -> str:
    return "an off-site repository" if target[0] == "restic" else "rotating backup disks"


_DAYS = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday",
         "Fri": "Friday", "Sat": "Saturday", "Sun": "Sunday"}
_CALENDAR = re.compile(r"(?:(?P<day>[A-Z][a-z]{2}) )?\*-\*-\* "
                       r"(?P<hour>\d{1,2}(?:/\d+)?|\*):(?P<minute>\d{2})(?::00)?")


def calendar_words(spec: str) -> str:
    """A systemd calendar expression in words: a keyword as it is, a daily or weekly time, an
    hour step. Any other expression stays as it is, quoted."""
    if spec.isalpha():
        return spec
    m = _CALENDAR.fullmatch(spec)
    if m is None:
        return f"at `{spec}`"
    hour, minute = m["hour"], m["minute"]
    if m["day"] not in (None, *_DAYS):
        return f"at `{spec}`"
    if "/" in hour or hour == "*":
        start, _, step = hour.partition("/")
        if hour == "*":
            step = "1"
        if start not in ("*", "0", "00") or int(step) < 1:
            return f"at `{spec}`"
        every = "every hour" if step == "1" else f"every {step} hours"
        return every if minute == "00" else f"{every} at minute {minute}"
    when = f"at {int(hour):02d}:{minute}"
    return f"every {_DAYS[m['day']]} {when}" if m["day"] else f"daily {when}"


def kept(site: Site, dataset: str | None) -> str:
    """How the dataset under a share is kept, in words: the snapshots sanoid keeps of it, as
    its host's configuration renders them, and its backups. Not stated where that rendering
    refuses."""
    if dataset is None or dataset not in site.storage.datasets:
        return ""
    try:
        counts = sanoid_counts(site, dataset) or {}
    except ModelError:
        return ""
    parts = []
    if words := [f"{counts[unit]} {unit}" for unit in ("hourly", "daily", "monthly", "yearly")
                 if counts.get(unit)]:
        parts.append(f"snapshots kept: {', '.join(words)}")
    for entry in sorted(site.backups.entries.values(), key=lambda e: e.name):
        kind, roots = entry.source
        if kind == "zfs" and any(dataset == r or dataset.startswith(f"{r}/") for r in roots):
            when = calendar_words(entry.schedule)
            parts.append(f"backed up {when} to {_target(entry.target)}")
    return "; ".join(parts) or "no snapshots and no backup"


def share_dataset(site: Site, share: Share) -> str | None:
    """The dataset a share serves: the one it names; for a homes share (`_home`) that names
    none, the one homes parent on a pool its server could mount, its own or a container's
    node's (`check_storage`'s mount rule): the server binds that parent's per-person children
    outside the product. None where there is no such single dataset."""
    if share.dataset is not None or not _home(share.mount_path):
        return share.dataset
    svc = site.services.get(share.service)
    host = site.hosts.get(svc.provider_host) if svc and svc.provider_host else None
    if host is None:
        return None
    reach = {host.name}
    if host.kind != "vm" and host.placement is not None:
        reach.add(host.placement.parent)
    found = [ds.name for ds in site.storage.datasets.values() if ds.homes is not None
             and (pool := site.storage.pools.get(ds.name.split("/")[0])) and pool.host in reach]
    return found[0] if len(found) == 1 else None


def _server(site: Site, share: Any) -> str:
    """The name a client mounts from; none where the server has only an address."""
    try:
        server = share_server(site, share)
    except (IndexError, ModelError):
        return ""
    try:
        ipaddress.ip_address(server)
    except ValueError:
        return server
    return ""


def _home(path: str | None) -> bool:
    """A mount at /home or under it holds the homes (`query.home_mounts`)."""
    return path is not None and (path == "/home" or path.startswith("/home/"))


def data(site: Site, name: str, hosts: list[str]) -> dict[str, Any]:
    """Where the profile logs in: its home and scratch shares with their quotas and the other
    shares mounted there; anywhere, the shares of a server every person has an account on. Each
    with how its dataset is kept."""
    quotas = profile_quotas(site, name)
    on_hosts = {m.share for c in {c for h in hosts for c in classes_of(site, h)}
                for m in shares_for_class(site, c)}
    out: dict[str, Any] = {"homes": [], "scratch": [], "shares": [], "logs_in": bool(hosts),
                           "offsite": quotas.get("offsite") or ""}
    for share in sorted(site.storage.shares.values(), key=lambda s: s.name):
        ds = site.storage.datasets.get(share.dataset or "")
        svc = site.services[share.service]
        row = {"share": share.name, "path": share.mount_path or "",
               "classes": ", ".join(share.classes), "server": _server(site, share),
               "protocol": svc.type, "kept": kept(site, share_dataset(site, share))}
        mounted = bool(share.mount_path and share.name in on_hosts)
        if mounted and ((ds is not None and ds.homes is not None) or _home(share.mount_path)):
            out["homes"].append({**row, "quota": quotas.get("home") or ""})
        elif mounted and ds is not None and ds.scratch is not None:
            out["scratch"].append({**row, "quota": _size(ds.scratch.quota)})
        elif mounted or site.catalogue.service_types[svc.type].persons:
            out["shares"].append(row)
    return out


def desktops(site: Site, groups: set[str]) -> dict[str, Any]:
    """Where the site provides seats, reservations or bookable nodes: the seats the groups may
    claim, the seat managers they may reserve at, the estates they may book from."""
    # With a seat manager or place a seat is one it offers; without, the group.
    offered = place_seats(site) if _of_type(site, PLACE) else seat_manager_seats(site)
    seats = []
    for svc in _of_type(site, SEAT):
        for host in providers(site, svc.name):
            if offered is not None and host not in offered:
                continue
            try:
                group = params_for(site, host).get(SEAT_GROUP)
            except ModelError:
                group = None
            if group is not None and group.value in groups:
                seats.append(host)
    reserve = []
    for svc in _of_type(site, RESERVE):
        stype = site.catalogue.service_types[svc.type]
        for param, text in stype.user_rights.items():
            if _named(svc.params.get(param)) & groups:
                reserve.append({"service": svc.name,
                                "text": f"{text} {_text(site, RESERVE)}".strip(),
                                "urls": _urls(site, svc.name, groups)})
    # place states no right of its own for seats: who may claim one reserves it there, past
    # its gate.
    for svc in _of_type(site, PLACE):
        urls = _urls(site, svc.name, groups)
        if seats and urls:
            reserve.append({"service": svc.name, "text": _text(site, PLACE), "urls": urls})
    booking = [{"estate": e.name, "families": ", ".join(e.families), "service": e.booking}
               for _, e in sorted(site.cloud.estates.items()) if e.group in groups]
    return {"provided": any(_of_type(site, k) for k in DESKTOPS),
            "seats": _unique(seats), "seat_text": _text(site, SEAT),
            "reserve": reserve,
            "booking": booking, "booking_text": _text(site, BOOKING)}


def accounts(site: Site, name: str, groups: set[str]) -> dict[str, Any]:
    """The accounts the profile's onboarding creates (its deliveries switched on), the servers
    that hold one for every person, the relying parties the groups pass."""
    profile = site.people.profiles[name]
    made = []
    for entry, block in delivery_blocks(site):
        kind = entry.removeprefix("service type ")
        for delivery in block:
            if profile.deliveries.get(delivery):
                svcs = _of_type(site, kind)
                made.append({"delivery": delivery, "text": _text(site, kind),
                             "services": ", ".join(s.name for s in svcs),
                             "urls": [u for s in svcs for u in _urls(site, s.name, groups)]})
    held = [{"service": s.name, "text": _text(site, s.type)}
            for _, s in sorted(site.services.items())
            if site.catalogue.service_types[s.type].persons and providers(site, s.name)]
    parties = []
    for _, rp in sorted(site.identity.relying_parties.items()):
        if rp.groups is None or set(rp.groups) & groups:
            where = rp.acs or next(iter(rp.redirect_uris), "")
            parties.append({"name": rp.name, "protocol": rp.protocol.upper(),
                            "host": urlsplit(where).hostname or ""})
    return {"deliveries": made, "held": held, "parties": parties}


def approvals(site: Site, groups: set[str]) -> dict[str, Any] | None:
    """The services the groups' agents may ask, with the URL an agent reaches each by, and the
    release of pledge the site has pinned; None where the groups' agents may ask none."""
    asked = [{"service": f"{a.type}@{a.host}", "text": _text(site, a.type),
              "url": agent_url(site, a) or ""}
             for a in agent_services(site) if set(a.groups) & groups]
    return {"services": asked, "release": client_release(site),
            "site": site.info.name} if asked else None


def _passes(site: Site, svc: Service, auth: tuple[str, Any], groups: set[str]) -> str | None:
    """How a member of the groups passes a publication's gate; None where they do not."""
    kind, value = auth
    if kind == "oidc":
        admitted = gate_groups(site, svc.name, value)
        if admitted and not set(admitted) & groups:
            return None
        return "you sign in with your site account"
    if kind == "basic":
        return "a shared password the site gives you"
    if kind == "network":
        nets = [*(s for s in value.segments if on(site, s, groups)), *value.foreign]
        return f"from the networks {', '.join(nets)}" if nets else None
    own = site.catalogue.service_types[svc.type].own_auth
    return "its own login" if own else "open"


def web(site: Site, groups: set[str]) -> list[dict[str, Any]]:
    """The publications the groups pass, by address, each with what its type gives."""
    out = []
    for svc, pub, scheme, port in places.web_publications(site):
        how = None if pub.hidden else _passes(site, svc, pub.auth, groups)
        if how is None or (pub.listen and not on(site, pub.listen, groups)):
            continue
        if pub.listen:
            how += f"; on the network {pub.listen} only"
        url = places.url(site, pub, scheme, port)
        out.append({"url": url, "address": f"<{url}>", "service": svc.name,
                    "text": _text(site, svc.type), "access": how})
    return sorted(out, key=lambda r: r["url"])


def profile(site: Site, name: str, parts: Iterable[Site] = ()) -> dict[str, Any]:
    """One profile's page; `parts`, the loads of the site's parts, add to its ssh config."""
    spec = site.people.profiles[name]
    known = site.identity.groups
    held = {h: g for g in spec.groups if g in known for h in known[g].holds}
    groups = {*spec.groups, *held}
    where = login_hosts(site, groups)
    hosts = sorted({h for row in where for h in row["hosts"]})
    way = login(site, name, groups, hosts)
    # The entry's own line only for whom it admits: a jump logs in where it passes.
    way["entered"] = any(h in hosts for e in way["entry"] for h in e["hosts"])
    return {
        "name": name, "description": spec.description,
        "default": name == site.people.default_profile,
        "groups": [{"name": g, "what": known[g].description if g in known else ""}
                   for g in spec.groups],
        "held": [{"name": h, "role": role, "what": known[h].description}
                 for h, role in held.items()],
        "derived": backend(site) == "local",
        "login": way, "where": where,
        "ssh": ssh_client(site, name, groups, way["entry"], hosts, parts),
        "admin": administers(site, groups),
        "grants": grants(site, groups, hosts), "rights": rights(site, groups),
        "data": data(site, name, hosts), "desktops": desktops(site, groups),
        "accounts": accounts(site, name, groups), "approvals": approvals(site, groups),
        "web": web(site, groups),
    }


def contact(site: Site) -> str:
    address = site.info.contact or ""
    return f"[{address}](mailto:{address})" if "@" in address else address


def _render(env: Environment, template: str, **context: Any) -> str:
    return env.get_template(template).render(**context).rstrip("\n") + "\n"


def ssh_text(env: Environment, name: str, ssh: dict[str, Any]) -> str:
    """The profile's ssh client config as a file."""
    return _render(env, "user-ssh.conf.j2", profile=name, c=ssh)


def ssh_how(env: Environment, ssh: dict[str, Any]) -> str:
    """How a person installs the file and what it does not carry, as the profile's page says."""
    return _render(env, "user-ssh-how.md.j2", c=ssh)


def pages(env: Environment, site: Site, own: list[tuple[str, str]],
          parts: Iterable[Site] = ()) -> dict[str, str]:
    """The start page, one page per profile and the ssh client config of each that has one and
    is no administrator's, one page per part of the site (`parts`, their loads) on bringing data
    home; `own` is (title, path) of the site's pages for its users, copied under OWN, which the
    start page lists, the four named first."""
    parts = list(parts)
    first = [p for p, _ in OWN_PAGES]
    listed = sorted(own, key=lambda tp: (first.index(tp[1].removeprefix(OWN))
                                         if tp[1].removeprefix(OWN) in first else len(first),
                                         tp[1]))
    titles = dict(OWN_PAGES)
    own_links = [(titles.get(path.removeprefix(OWN), title), path) for title, path in listed]
    help_page = f"{OWN}help.md" if any(p == f"{OWN}help.md" for _, p in own) else None
    out = {}
    for name in sorted(site.people.profiles):
        p = profile(site, name, parts)
        out[f"{PROFILES}{name}.md"] = _render(
            env, "user-profile.md.j2", p=p, contact=contact(site),
            help=f"../{help_page}" if help_page else None)
        if p["ssh"] and not p["admin"]:
            out[p["ssh"]["file"]] = ssh_text(env, name, p["ssh"])
    for load in parts:
        out[f"{PARTS}{load.part.name}.md"] = _render(env, "user-part.md.j2",
                                                     h=way_home(site, load))
    out["index.md"] = _render(
        env, "user-index.md.j2", site=site.info.name, contact=contact(site),
        default=site.people.default_profile, own=own_links, help=help_page,
        profiles=[{"name": n, "page": f"{PROFILES}{n}.md", "what": p.description}
                  for n, p in sorted(site.people.profiles.items())],
        parts=[{"name": load.part.name, "page": f"{PARTS}{load.part.name}.md"}
               for load in parts])
    return out


def navigation(all_pages: dict[str, str], titles: dict[str, str]) -> list[Any]:
    """Start, the profiles by name, the parts by name, the site's pages by title."""
    paths = sorted(all_pages)
    nav: list[Any] = [{"Start": "index.md"}]
    if profiles := [{p.removeprefix(PROFILES).removesuffix(".md"): p} for p in paths
                    if p.startswith(PROFILES)]:
        nav.append({"Profiles": profiles})
    if parts := [{p.removeprefix(PARTS).removesuffix(".md"): p} for p in paths
                 if p.startswith(PARTS)]:
        nav.append({"Parts": parts})
    if own := [{titles[p]: p} for p in paths if p.startswith(OWN)]:
        nav.append({"The site's pages": own})
    return nav
