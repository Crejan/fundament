"""A site's origin: another site of its repository (`site.yml origin`) that the site takes
hosts and identity from as `origin.yml` says, composed at load before validation. The origin
loads first, as itself and under its own rules; nothing of the site writes to it, and its
store is never read.

A visitor is an origin machine, not parked, of a listed class, with an attachment on a mapped
segment. Here it is a device holding that attachment's MAC at the origin index plus the
segment's offset, under its origin FQDN: never a converge target of the site, with no slot of
it; its origin converges it. BMC attachments stay behind. A stand-in is an origin host taken
whole and converged here, placed on the site's parent and storage, under its origin FQDN; its
slots are the site's. `identity: origin` takes the origin's `identity.yml` whole; persons and
people stay the site's.
"""

from __future__ import annotations

import base64
import ipaddress
from dataclasses import dataclass, field, replace
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding

from ._check import NAME, Check
from ._parse import named
from .bindings import ca_names
from .entities import BMC_INTERFACE, Host, Identity, Row, Site
from .firewalls import firewall_off, firewall_role
from .masquerade import host_rules
from .params import split_key
from .policy import admin_sources
from .profile_table import input_roles
from .query import expand_classes, fqdn
from .resolve import host_addresses, site_addresses

ORIGIN = "origin"
ORIGIN_FILE = "origin.yml"
VISITOR_KIND = "machine"
SSH = "ssh"  # the product service type and endpoint a visitor's own sshd answers on


@dataclass(frozen=True)
class StandIns:
    """`origin.yml stand_ins`: the origin hosts converged here, each placed on this site's
    `parent` with its root disk on `storage` (None: the parent's default), and the note an
    entry gives in place of its origin note."""
    parent: str
    storage: str | None
    hosts: tuple[str, ...]
    notes: dict[str, str] = field(default_factory=dict)


def _stand_in_hosts(c: Check, raw: dict, where: str) -> tuple[tuple[str, ...], dict[str, str]]:
    """`hosts`: each entry an origin guest's name, or `{<name>: {note}}`."""
    entries, notes = raw.get("hosts"), {}
    if isinstance(entries, list):
        names = []
        for entry in entries:
            if isinstance(entry, dict) and len(entry) == 1:
                [(entry, spec)] = entry.items()
                here = f"{where} hosts {entry}"
                if c.mapping(spec, here, ("note",)) and (note := c.text(spec, "note", here)):
                    notes[str(entry)] = note
            names.append(entry)
        entries = names
    return c.names({"hosts": entries}, "hosts", where, pattern=NAME), notes


@dataclass(frozen=True)
class Mapping:
    """`origin.yml`: the classes whose machines visit, each mapped segment's index offset, the
    stand-ins, and whether identity is the origin's."""
    classes: tuple[str, ...] = ()
    offsets: dict[str, int] = field(default_factory=dict)
    identity: bool = False
    stand_ins: StandIns | None = None


def _stand_ins(c: Check, raw: Any) -> StandIns | None:
    where = f"{ORIGIN_FILE} stand_ins"
    if raw is None or not c.mapping(raw, where, ("placement", "hosts")):
        return None
    hosts, notes = _stand_in_hosts(c, raw, where)
    here = f"{where} placement"
    placement = raw["placement"]
    if not c.mapping(placement, here, ("parent",), ("storage",)):
        return None
    parent = c.text(placement, "parent", here, pattern=NAME)
    storage = c.text(placement, "storage", here, default=None, pattern=NAME)
    return StandIns(parent, storage, hosts, notes) if parent else None


def mapping_of(c: Check, data: Any) -> Mapping:
    if data is None:
        return Mapping()
    if not c.mapping(data, ORIGIN_FILE, (), ("visitors", "identity", "stand_ins")):
        return Mapping()
    identity = c.text(data, "identity", ORIGIN_FILE, default=None, choices=(ORIGIN,))
    stand_ins = _stand_ins(c, data.get("stand_ins"))
    raw = data.get("visitors")
    where = f"{ORIGIN_FILE} visitors"
    if raw is None or not c.mapping(raw, where, ("classes", "segments")):
        return Mapping(identity=identity == ORIGIN, stand_ins=stand_ins)
    classes = c.names(raw, "classes", where, pattern=NAME)
    offsets: dict[str, int] = {}
    if not isinstance(raw["segments"], dict) or not raw["segments"]:
        c.add(f"{where}: segments is a mapping of segment name to {{offset?}}")
    else:
        for segment, spec in raw["segments"].items():
            here = f"{where} segment {segment}"
            spec = {} if spec is None else spec
            if named(c, segment, here) and c.mapping(spec, here, (), ("offset",)):
                offsets[segment] = c.integer(spec, "offset", here, default=0, low=0) or 0
    return Mapping(classes, offsets, identity == ORIGIN, stand_ins)


def _segment_problems(site: Site, origin: Site, mapping: Mapping) -> list[str]:
    """A mapped segment both sites hold under one zone, and one base domain: what lets a
    visitor keep its origin FQDN."""
    where, name = f"{ORIGIN_FILE} visitors", origin.info.name
    out = [f"{where} classes: {cls} is no class of origin {name}"
           for cls in mapping.classes if cls not in origin.catalogue.classes]
    for segment in mapping.offsets:
        mine, theirs = site.segments.get(segment), origin.segments.get(segment)
        if mine is None or theirs is None:
            out.append(f"{where} segment {segment}: no segment of "
                       f"{'this site' if mine is None else f'origin {name}'}")
        elif mine.zone != theirs.zone:
            out.append(f"{where} segment {segment}: zone {mine.zone or 'none'} here, "
                       f"{theirs.zone or 'none'} in origin {name}; a visitor keeps its origin "
                       "FQDN, so a mapped segment carries the origin's zone")
    if mapping.offsets and site.info.base_domain != origin.info.base_domain:
        out.append(f"{where}: base domain {site.info.base_domain} here, "
                   f"{origin.info.base_domain} in origin {name}; a visitor keeps its origin FQDN")
    return out


def _visitor(c: Check, site: Site, origin: Site, mapping: Mapping, name: str
             ) -> tuple[Row, ...]:
    """The rows the origin machine `name` holds here, or none where it is no visitor or a
    problem names why it cannot be one."""
    offsets = mapping.offsets
    held = [a for a in host_addresses(site_addresses(origin), name) if a.segment in offsets]
    if not held:
        return ()
    where = f"visitor {name} (origin {origin.info.name})"
    segments = [a.segment for a in held]
    for segment in sorted({s for s in segments if segments.count(s) > 1}):
        c.add(f"{where}: {segments.count(segment)} attachments on {segment} in its origin; a "
              "visitor is a device, with one attachment per segment")
    for a in held:
        if a.static:
            c.add(f"{where}: its attachment on {a.segment} is static in its origin, so it keeps "
                  "its origin address; a visitor leases the mapped one by its MAC")
        elif a.mac is None:
            c.add(f"{where}: its attachment on {a.segment} has no MAC in its origin; a visitor "
                  "leases the mapped address by its MAC")
    if len(set(segments)) != len(segments) or any(a.static or a.mac is None for a in held):
        return ()
    origin_rows = {(r.segment, r.index): r for r in origin.rows}
    rows = tuple(Row(segment=a.segment, index=a.index + offsets[a.segment], owner=name,
                     interface=None, static=False, plain=a.plain, retired=False,
                     ipv6=origin_rows[(a.segment, a.index)].ipv6, mac=a.mac) for a in held)
    order = list(site.segments)
    zoned = sorted((r for r in rows if site.segments[r.segment].zone),
                   key=lambda r: order.index(r.segment))
    here = (f"{name}.{site.segments[zoned[0].segment].zone}.{site.info.base_domain}"
            if zoned else None)
    if here != (there := fqdn(origin, name)):
        c.add(f"{where}: its FQDN would be {here or 'none'} here, {there or 'none'} in its "
              "origin; a visitor keeps its origin FQDN, so map the segment that FQDN is on")
        return ()
    return rows


def visitors(c: Check, site: Site, origin: Site, mapping: Mapping
             ) -> tuple[dict[str, Host], tuple[Row, ...]]:
    """The origin's visitors as devices of the site, and their rows."""
    if problems := _segment_problems(site, origin, mapping):
        c.problems += problems
        return {}, ()
    listed = set(mapping.classes)
    hosts: dict[str, Host] = {}
    rows: list[Row] = []
    for name in sorted(origin.hosts):
        h = origin.hosts[name]
        if h.kind != VISITOR_KIND or h.parked or not listed & expand_classes(
                origin.catalogue, h.classes):
            continue
        if carried := _visitor(c, site, origin, mapping, name):
            hosts[name] = Host(
                name=name, kind="device", classes=(), hardware=None, interfaces=None,
                names=(), placement=None, routes=(), default_route=None, accept_ra=True,
                passthrough=(), kernel_hold=None, network_managed=True, disposable=False,
                bios={}, presence=None, origin=origin.info.name)
            rows += carried
    return hosts, tuple(rows)


def _first_zoned(site: Site, rows: tuple[Row, ...]) -> str | None:
    """The zone `query.fqdn` would name for a host holding `rows` here: its first own
    attachment on a zoned segment, by the site's segment order and index."""
    order = list(site.segments)
    own = sorted((r for r in rows if r.interface != BMC_INTERFACE and not r.retired
                  and site.segments[r.segment].zone),
                 key=lambda r: (order.index(r.segment), r.index))
    return site.segments[own[0].segment].zone if own else None


def stand_ins(c: Check, site: Site, origin: Site, mapping: Mapping
              ) -> tuple[dict[str, Host], tuple[Row, ...]]:
    """The origin hosts `stand_ins` names, each whole with this site's parent, storage and
    note where its entry gives one, and their origin attachments on the segments this site
    holds (index, static, plain kept)."""
    spec = mapping.stand_ins
    if spec is None:
        return {}, ()
    where, name = f"{ORIGIN_FILE} stand_ins", origin.info.name
    if spec.parent not in site.hosts:
        c.add(f"{where} placement: parent {spec.parent} is no host of this site")
        return {}, ()
    hosts: dict[str, Host] = {}
    rows: list[Row] = []
    for host in spec.hosts:
        h = origin.hosts.get(host)
        here = f"stand-in {host} (origin {name})"
        if h is None:
            c.add(f"{where} hosts: {host} is no host of origin {name}")
            continue
        if h.placement is None:
            c.add(f"{here}: a {h.kind} without a placement in its origin; a stand-in is a guest "
                  "this site places on its own parent")
            continue
        carried = tuple(r for r in origin.rows if r.owner == host and r.segment in site.segments)
        zone = _first_zoned(site, carried)
        there = fqdn(origin, host)
        mine = f"{host}.{zone}.{site.info.base_domain}" if zone else None
        if mine != there:
            c.add(f"{here}: its FQDN would be {mine or 'none'} here, {there or 'none'} in its "
                  "origin; a stand-in keeps its origin FQDN, so its zoned segment is this site's "
                  "under the same zone and base domain")
            continue
        hosts[host] = replace(h, stand_in=name, note=spec.notes.get(host, h.note),
                              placement=replace(h.placement, parent=spec.parent,
                                                storage=spec.storage, efi_storage=None))
        rows += carried
    return hosts, tuple(rows)


def compose(c: Check, site: Site, origin: Site, mapping: Mapping, identity: Identity | None,
            own_identity: bool) -> Site:
    """The site with the origin's visitors and stand-ins and, where the mapping says, its
    identity. A host or an attachment of the site's own that one of them would take is
    refused: one home per host. `identity`: the origin's `identity.yml`, parsed;
    `own_identity`: the site holds one."""
    name = origin.info.name
    hosts, rows = visitors(c, site, origin, mapping)
    standing, standing_rows = stand_ins(c, site, origin, mapping)
    what = {**{h: "a visitor" for h in hosts}, **{h: "a stand-in" for h in standing}}
    for host in sorted(set(hosts) & set(standing)):
        c.add(f"host {host}: a visitor and a stand-in from origin {name}; a host has one home")
    hosts = {**hosts, **standing}
    for host in sorted(set(hosts) & set(site.hosts)):
        c.add(f"host {host}: {what[host]} from origin {name} as well; a host has one home, so "
              f"hosts/{host}.yml goes")
    taken = {(r.segment, r.index): r.owner for r in site.rows}
    for row in site.rows:
        if row.owner in hosts:
            c.add(f"attachments {row.segment} {row.index}: {row.owner} is {what[row.owner]} from "
                  f"origin {name}; its attachments come from there")
    rows += standing_rows
    for row in rows:
        owner = taken.setdefault((row.segment, row.index), row.owner)
        if owner != row.owner:
            index = ("its origin index plus the offset" if what[row.owner] == "a visitor"
                     else "its origin index")
            c.add(f"attachments {row.segment} {row.index}: {owner}'s, and "
                  f"{what[row.owner][2:]} {row.owner}'s from origin {name} ({index})")
    out = replace(site, origin=origin, rows=site.rows + rows, hosts={
        **site.hosts, **{n: h for n, h in hosts.items() if n not in site.hosts}})
    if not mapping.identity:
        return out
    if own_identity:
        c.add(f"identity.yml: {ORIGIN_FILE} takes identity from origin {name}; the site holds "
              "none of its own")
    if site.info.realm != origin.info.realm:
        c.add(f"site {site.info.name}: realm {site.info.realm}, but {ORIGIN_FILE} takes the "
              f"identity of origin {name}, whose realm is {origin.info.realm}")
    return replace(out, identity=replace(identity or Identity({}, {}), origin=name))


def settle(site: Site, mapping: Mapping) -> Site:
    """The validated site with each stand-in's origin values (`params`) for a role it does not
    run here dropped (the booking values of a service the site does not provide), and its
    origin note unless it runs every role its origin host runs, since the note may tell of
    one it does not: which roles it runs is known once the site validates. A note its
    `origin.yml` entry gives stays. `stand_in_findings` names the values that went."""
    noted = mapping.stand_ins.notes if mapping.stand_ins else {}
    hosts = dict(site.hosts)
    for name, h in site.hosts.items():
        if h.stand_in is None:
            continue
        runs = {e.role for e in input_roles(site, name)}
        params = {k: v for k, v in h.params.items() if split_key(k)[0] in runs}
        whole = runs >= {e.role for e in input_roles(site.origin, name)}
        note = h.note if name in noted or whole else None
        if (params, note) != (h.params, h.note):
            hosts[name] = replace(h, params=params, note=note)
    return replace(site, hosts=hosts) if hosts != site.hosts else site


def stand_in_findings(site: Site) -> list[str]:
    """One line per stand-in that leaves something of its origin host behind: its values for
    roles it does not run here (`settle`), its attachments on segments this site does not
    hold."""
    origin = site.origin
    if origin is None:
        return []
    out = []
    for name in sorted(n for n, h in site.hosts.items() if h.stand_in == origin.info.name):
        dropped = sorted(set(origin.hosts[name].params) - set(site.hosts[name].params))
        if dropped:
            roles = sorted({split_key(k)[0] for k in dropped})
            out.append(f"stand-in {name}: {len(dropped)} value(s) of origin {origin.info.name} "
                       f"for {', '.join(roles)}, which it does not run here, dropped "
                       f"({', '.join(dropped)})")
        home = sorted({r.segment for r in origin.rows
                       if r.owner == name and r.segment not in site.segments})
        if home:
            out.append(f"stand-in {name}: its attachments on {', '.join(home)} stay in origin "
                       f"{origin.info.name}; this site holds no such segment")
    return out


def visitor_ssh_findings(site: Site) -> list[str]:
    """One line per visitor whose firewall in its origin is on and admits a prefix of this
    site's `admin-sources` to its sshd by no rule: this site's controller cannot reach it
    where it visits. The origin renders the rules; the line only reports."""
    origin = site.origin
    if origin is None:
        return []
    sources = [ipaddress.ip_network(p) for p in admin_sources(site)]
    stype = origin.catalogue.service_types.get(SSH)
    ssh = next((e for e in stype.endpoints if e.name == SSH), None) if stype else None
    if not sources or ssh is None or ssh.ports is None:
        return []
    out = []
    for name in sorted(h.name for h in site.hosts.values() if h.origin == origin.info.name):
        if firewall_role(origin, name) is None or firewall_off(origin, name) is not None:
            continue
        nets = [ipaddress.ip_network(s) for r in host_rules(origin, name)
                if r.action == "allow" and r.proto in (ssh.proto, "any") and (
                    r.ports is None or r.ports.first <= ssh.ports.first <= r.ports.last)
                for s in r.sources]
        missing = [str(p) for p in sources
                   if not any(p.version == n.version and p.subnet_of(n) for n in nets)]
        if missing:
            out.append(f"visitor {name}: its firewall in origin {origin.info.name} admits "
                       f"{', '.join(missing)} of this site's admin-sources to no ssh; this "
                       "site's controller cannot reach it where it visits until the origin's "
                       "flows admit them")
    return out


@dataclass(frozen=True)
class VisitorTrust:
    """What a client here takes beside the site's own trust to verify a visitor, whose host
    certificates its origin's CA signs: the origin's SSH CA as one known_hosts line for the
    visitors' names, and the origin's root, its DER as one base64 string as a bound value
    carries a certificate. Either is None where the origin has not committed its half."""
    origin: str
    ssh: str | None
    root: str | None


def visitor_trust(site: Site) -> VisitorTrust | None:
    """The origin's CA halves for this site's visitors, from the origin's committed files
    (`Site.origin.ssh_ca_public`, `site_ca_cert`); None without an origin or a visitor. The
    line's patterns are the names each visitor is reached by here and no other, so the
    origin's CA vouches for no host of this site, a stand-in under its origin name included.
    A root takes no pattern: it verifies whatever its CA signed."""
    origin = site.origin
    if origin is None:
        return None
    visitors = sorted(n for n, h in site.hosts.items() if h.origin == origin.info.name)
    if not visitors:
        return None
    key, pem = origin.ssh_ca_public, origin.site_ca_cert
    patterns = ",".join(n for v in visitors for n in ca_names(site, v))
    return VisitorTrust(
        origin=origin.info.name,
        ssh=f"@cert-authority {patterns} {' '.join(key.split()[:2])}" if key else None,
        root=base64.b64encode(x509.load_pem_x509_certificate(pem.encode("ascii")).public_bytes(
            Encoding.DER)).decode("ascii") if pem else None)
