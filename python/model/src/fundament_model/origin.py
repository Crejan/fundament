"""A site's origin: another site of its repository (`site.yml origin`) that the site takes
hosts and identity from as `origin.yml` says, composed at load before validation. The origin
loads first, as itself and under its own rules; nothing of the site writes to it, and its
store is never read.

A visitor is an origin machine, not parked, of a listed class, with an attachment on a mapped
segment. Here it is a device holding that attachment's MAC at the origin index plus the
segment's offset, under its origin FQDN: never a converge target of the site, with no slot of
it; its origin converges it. BMC attachments stay behind. `identity: origin` takes the origin's
`identity.yml` whole; persons and people stay the site's.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field, replace
from typing import Any

from ._check import NAME, Check
from ._parse import named
from .entities import Host, Identity, Row, Site
from .firewalls import firewall_off, firewall_role
from .masquerade import host_rules
from .policy import admin_sources
from .query import expand_classes, fqdn
from .resolve import host_addresses, site_addresses

ORIGIN = "origin"
ORIGIN_FILE = "origin.yml"
VISITOR_KIND = "machine"
SSH = "ssh"  # the product service type and endpoint a visitor's own sshd answers on


@dataclass(frozen=True)
class Mapping:
    """`origin.yml`: the classes whose machines visit, each mapped segment's index offset, and
    whether identity is the origin's."""
    classes: tuple[str, ...] = ()
    offsets: dict[str, int] = field(default_factory=dict)
    identity: bool = False


def mapping_of(c: Check, data: Any) -> Mapping:
    if data is None:
        return Mapping()
    if not c.mapping(data, ORIGIN_FILE, (), ("visitors", "identity")):
        return Mapping()
    identity = c.text(data, "identity", ORIGIN_FILE, default=None, choices=(ORIGIN,))
    raw = data.get("visitors")
    where = f"{ORIGIN_FILE} visitors"
    if raw is None or not c.mapping(raw, where, ("classes", "segments")):
        return Mapping(identity=identity == ORIGIN)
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
    return Mapping(classes, offsets, identity == ORIGIN)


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


def compose(c: Check, site: Site, origin: Site, mapping: Mapping, identity: Identity | None,
            own_identity: bool) -> Site:
    """The site with the origin's visitors and, where the mapping says, its identity. A host
    or an attachment of the site's own that a visitor would take is refused: one home per
    host. `identity`: the origin's `identity.yml`, parsed; `own_identity`: the site holds one."""
    name = origin.info.name
    hosts, rows = visitors(c, site, origin, mapping)
    for host in sorted(set(hosts) & set(site.hosts)):
        c.add(f"host {host}: a visitor from origin {name} as well; a host has one home, so "
              f"hosts/{host}.yml goes")
    taken = {(r.segment, r.index): r.owner for r in site.rows}
    for row in site.rows:
        if row.owner in hosts:
            c.add(f"attachments {row.segment} {row.index}: {row.owner} is a visitor from origin "
                  f"{name}; its attachments come from there")
    for row in rows:
        if (owner := taken.get((row.segment, row.index))) is not None and owner != row.owner:
            c.add(f"attachments {row.segment} {row.index}: {owner}'s, and visitor {row.owner}'s "
                  f"from origin {name} (its origin index plus the offset)")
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
