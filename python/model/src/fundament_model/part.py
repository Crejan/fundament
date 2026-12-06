"""A part of a site: a setup that travels, described in one file of the site that holds it
(`parts/<name>.yml`) and loaded as a load of its own, `<site>/<name>` (`split_path`,
`loader.load_site`). From outside it is one site with a part; inside it is two loads: the
site's leaves the part's host files out and reads nothing of `parts/`, the part's holds the
part's own hosts, the site's guests it runs a twin of and the site's machines that travel to
it, on its own address ranges.

The file says what makes the part (`part_of`) and states its own rows in the form of the
site file of that name. The rest follows from the site: its settings, catalogue, identity,
persons and people, its segments renumbered (`segment_rows`), its services whose provider
is in the part (`service_rows`), the shares listed (`storage_rows`), its images
(`virt_rows`). The rows that keep the part from its site are derived, never written
(`isolation_rows`). A part has no CA (`ca_problems`).

A twin is a guest of the site taken whole and converged here, placed on the part's node,
under its FQDN in the site; its slots are the part's. A travelling machine is a machine of
the site, not parked, of a listed class: here a device holding its MAC at its index plus the
offset, under its FQDN in the site, never a converge target of the part. BMC attachments
stay behind.
"""

from __future__ import annotations

import ipaddress
from dataclasses import replace
from typing import Any

from fundament_secrets.refs import PARTS
from fundament_secrets.site import split_part as split_path  # noqa: F401  the model's name

from ._check import NAME, SITE_NAME, SITE_NAME_RULE, SITE_NAMES_TAKEN, Check
from ._parse import prefix_of, ref_of
from .derived import rendered_flows
from .entities import BMC_INTERFACE, Host, Part, Ref, Row, Segment, Site
from .firewalls import firewall_off, firewall_role
from .homes import home_logins, homes_parents
from .masquerade import host_rules
from .params import role_values, split_key
from .people import active_deliveries
from .policy import admin_sources
from .profile_table import input_roles
from .query import expand_classes, fqdn, providers
from .resolve import host_addresses, site_addresses
from .sources import ref_sources

PARTS_DIR = PARTS
TRAVELLING_KIND = "machine"
SSH = "ssh"  # the product service type and endpoint a travelling machine's own sshd answers on
TAG_OFFSET = "tag_offset"
# What a ranged segment leaves in its site: its IPv6 plan and whatever a device or a service
# of the site gives the segment there. A part states a segment whole to say otherwise.
SEGMENT_STAYS = ("prefix6", "gateway6", "slaac", "portal", "pool", "note")
# The foreign row and the flows the load derives; no row of the file carries their names.
SITE_ROW = "site"
APART = "apart-"
# The file's keys: what makes the part, then its own rows in the form of a site file.
MAKING = ("twins", "twin_storage", "travels", "ranges", "homes", "shares", "not_needed",
          "controller")
SECTIONS = ("segments", "attachments", "services", "storage", "virt", "values", "policy")


def name_problem(name: str, taken: tuple[str, ...]) -> str | None:
    """Why `name` is no part's name: it is the name of the part's load, as a site's is of its
    own, and the last component of its path, where no directory of the site may lie."""
    if not SITE_NAME.fullmatch(name):
        return f"{name!r} is no part name ({SITE_NAME_RULE})"
    if name in SITE_NAMES_TAKEN:
        return f"no part is named {name}: {SITE_NAMES_TAKEN[name]}"
    if name in taken:
        return f"no part is named {name}: {name}/ is a directory of the site"
    return None


def _twins(c: Check, raw: dict, where: str) -> tuple[tuple[str, ...], dict[str, str]]:
    """`twins`: each entry a guest of the site by name, or `{<name>: {note}}`."""
    entries, notes = raw.get("twins"), {}
    if isinstance(entries, list):
        names = []
        for entry in entries:
            if isinstance(entry, dict) and len(entry) == 1:
                [(entry, spec)] = entry.items()
                here = f"{where} twins {entry}"
                if c.mapping(spec, here, ("note",)) and (note := c.text(spec, "note", here)):
                    notes[str(entry)] = note
            names.append(entry)
        entries = names
    return c.names({"twins": entries}, "twins", where, pattern=NAME), notes


def part_of(c: Check, name: str, site: str, data: Any) -> Part | None:
    """`parts/<name>.yml`, what makes the part; its sections are parsed by the loader as the
    site files they stand for."""
    where = f"{PARTS_DIR}/{name}.yml"
    if not c.mapping(data, where, ("node",), (*MAKING, *SECTIONS)):
        return None
    node = c.text(data, "node", where, pattern=NAME)
    twins, notes = _twins(c, data, where)
    classes, offset = (), 0
    travels = data.get("travels")
    if travels is not None and c.mapping(travels, f"{where} travels", ("classes",), ("offset",)):
        classes = c.names(travels, "classes", f"{where} travels", pattern=NAME)
        offset = c.integer(travels, "offset", f"{where} travels", default=0, low=0) or 0
    ranges: dict[str, str] = {}
    tag_offset = 0
    if raw := _table(c, data.get("ranges"), f"{where} ranges"):
        tag_offset = c.integer(raw, TAG_OFFSET, f"{where} ranges", default=0, low=0) or 0
        for segment, prefix in raw.items():
            here = f"{where} ranges {segment}"
            if segment == TAG_OFFSET:
                continue
            if not isinstance(segment, str) or not NAME.fullmatch(segment):
                c.add(f"{here}: a segment of the site by name, or {TAG_OFFSET}")
            elif prefix_of(c, prefix, here, 4) is not None:
                ranges[segment] = str(prefix).strip()
    not_needed: dict[str, str] = {}
    raw = _table(c, data.get("not_needed"), f"{where} not_needed")
    for service in raw:
        reason = c.text(raw, service, f"{where} not_needed")
        if reason and isinstance(service, str) and NAME.fullmatch(service):
            not_needed[service] = reason
        elif reason:
            c.add(f"{where} not_needed: {service!r} is no service name")
    homes = data.get("homes") or []
    if not isinstance(homes, list) or not all(isinstance(h, str) and h for h in homes):
        c.add(f"{where}: homes is not a list of names")
        homes = []
    controller = None
    if data.get("controller") is not None:
        controller = ref_of(c, data["controller"], f"{where} controller", ("group", "segment"))
    if node is None:
        return None
    return Part(name=name, site=site, node=node, twins=twins,
                twin_storage=c.text(data, "twin_storage", where, default=None, pattern=NAME),
                twin_notes=notes, classes=classes, offset=offset, ranges=ranges,
                tag_offset=tag_offset, homes=tuple(homes),
                shares=c.names(data, "shares", where, pattern=NAME), not_needed=not_needed,
                controller=controller)


def device(name: str, **flags: Any) -> Host:
    """What a host file of `kind: device` alone gives: a name for its rows, no class, no
    interfaces table, nothing converged."""
    return Host(name=name, kind="device", classes=(), hardware=None, interfaces=None,
                names=(), placement=None, routes=(), default_route=None, accept_ra=True,
                passthrough=(), kernel_hold=None, network_managed=True, disposable=False,
                bios={}, presence=None, **flags)


def controller_of(c: Check, part: Part, home: Site, segments: set[str], groups: set[str]
                  ) -> Ref | None:
    """Where the controller runs in the part: what the file states, else the site's. The
    site's may name a segment or a group the part has none of: refused, naming the key."""
    if part.controller is not None or home.info.controller is None:
        return part.controller
    ref = home.info.controller
    if ref.name not in (segments if ref.kind == "segment" else groups):
        have = ", ".join(sorted(segments)) or "none"
        c.add(f"{PARTS_DIR}/{part.name}.yml: the controller of site {part.site} is "
              f"{ref.kind} {ref.name}, which the part does not have; write controller: "
              f"{{segment: <one of {have}>}}, or a group of the part's policy")
    return ref


def home_problems(part: Part, home: Site) -> list[str]:
    """`homes`: each entry a login the site knows, a person's or an account's, and where the
    site has a homes parent one with a home below it: the pack sends datasets."""
    known = set(home.persons) | set(home.identity.accounts)
    where = f"{PARTS_DIR}/{part.name}.yml homes"
    have = home_logins(home) if homes_parents(home) else known
    return [f"{where}: {login} is no person and no account of site {part.site}"
            if login not in known else
            f"{where}: {login} has no home in site {part.site}: neither an enabled person nor "
            "an account whose home lies in a share of a homes parent"
            for login in part.homes if login not in known or login not in have]


def _travels(part: Part, home: Site, name: str) -> bool:
    """A machine of the site of a travelling class, not parked."""
    h = home.hosts[name]
    return h.kind == TRAVELLING_KIND and not h.parked and bool(
        set(part.classes) & expand_classes(home.catalogue, h.classes))


def present(part: Part, home: Site, own: dict[str, Host]) -> tuple[set[str], frozenset[str]]:
    """Who is in the part, before it is composed: its own hosts, its twins and the site's
    machines of a travelling class by name, and the classes its own hosts and twins carry.
    A travelling machine is a device here and carries none."""
    twins = [home.hosts[t] for t in part.twins if t in home.hosts]
    names = {*own, *(t.name for t in twins), *(n for n in home.hosts if _travels(part, home, n))}
    classes = expand_classes(home.catalogue, [c for h in (*own.values(), *twins)
                                              for c in h.classes if c in home.catalogue.classes])
    return names, classes


def _table(c: Check, data: Any, where: str) -> dict:
    """A section that is a mapping of name to row, or a table of the site's file."""
    if data is None:
        return {}
    if not isinstance(data, dict):
        c.add(f"{where}: a mapping of name to row")
        return {}
    return data


def segment_rows(c: Check, part: Part, of_site: Any, stated: Any) -> dict[str, Any]:
    """The part's segments as `segments.yml` holds them: each segment of `ranges`, the site's
    row with the part's prefix, its VLAN tag plus `tag_offset`, without what stays
    (SEGMENT_STAYS) and searching only zones the part holds; then the rows the file states
    whole. The site's order first: a host's FQDN goes by it."""
    where = f"{PARTS_DIR}/{part.name}.yml"
    of_site, stated = _table(c, of_site, "segments.yml"), _table(c, stated, f"{where} segments")
    out: dict[str, Any] = {}
    for name in part.ranges:
        if name not in of_site:
            c.add(f"{where} ranges: {name} is no segment of site {part.site}")
        elif name in stated:
            c.add(f"{where}: segment {name} has a range and a row under segments; a segment "
                  "follows the site's by its range, or is stated whole")
    for name, row in of_site.items():
        if name in stated:
            out[name] = stated[name]
        elif name in part.ranges and isinstance(row, dict):
            mine = {k: v for k, v in row.items() if k not in SEGMENT_STAYS}
            mine["prefix"] = part.ranges[name]
            if isinstance(row.get("vlan"), int):
                mine["vlan"] = row["vlan"] + part.tag_offset
            out[name] = mine
    out.update({name: row for name, row in stated.items() if name not in out})
    zones = {row.get("zone") for row in out.values() if isinstance(row, dict)}
    for name in part.ranges:
        row = out.get(name)
        if isinstance(row, dict) and isinstance(row.get("search"), list):
            row["search"] = [z for z in row["search"] if z in zones]
    return out


def _kept(names: Any, have: set[str]) -> list | None:
    """A list of segments cut to the part's; None where it named some and none is left."""
    if not isinstance(names, list):
        return names
    kept = [s for s in names if s in have]
    return None if names and not kept else kept


def _cut(row: dict, have: set[str]) -> dict | None:
    """A followed service row cut to the segments the part has, in every member that names
    segments: `segments`, an endpoint's `segments`, `monitoring.via`, `exposure`, a
    forward's `segment`, a publication's `listen` and its network sources. None where no
    segment is left on which the service, or one of its endpoints, is offered. An `exposure`,
    a forward or a publication that stands on a segment the part lacks goes alone; `via`
    left empty goes too, and the scrape then takes the endpoint's segments."""
    out = dict(row)
    if "segments" in out and (kept := _kept(out["segments"], have)) is None:
        return None
    elif "segments" in out:
        out["segments"] = kept
    if isinstance(out.get("endpoints"), dict):
        endpoints = {}
        for name, spec in out["endpoints"].items():
            if isinstance(spec, dict) and "segments" in spec:
                if (kept := _kept(spec["segments"], have)) is None:
                    return None
                spec = {**spec, "segments": kept}
            endpoints[name] = spec
        out["endpoints"] = endpoints
    monitoring = out.get("monitoring")
    if isinstance(monitoring, dict) and isinstance(monitoring.get("via"), list):
        out["monitoring"] = {**monitoring, "via": [s for s in monitoring["via"] if s in have]}
    if isinstance(out.get("exposure"), dict) and out["exposure"].get("segment") not in have:
        del out["exposure"]
    if isinstance(out.get("forwards"), list):
        forwards = []
        for entry in out["forwards"]:
            listed = entry.get("segment") if isinstance(entry, dict) else None
            if isinstance(listed, list) and listed and listed[0] in have:
                forwards.append({**entry, "segment": [s for s in listed if s in have]})
            elif not isinstance(listed, list) and (not isinstance(entry, dict)
                                                   or listed in have):
                forwards.append(entry)
        out["forwards"] = forwards
    if isinstance(out.get("publish"), list):
        publish = []
        for entry in out["publish"]:
            if not isinstance(entry, dict):
                publish.append(entry)
                continue
            if entry.get("listen") is not None and entry["listen"] not in have:
                continue
            network = entry["auth"].get("network") if isinstance(entry.get("auth"), dict) \
                else None
            if isinstance(network, dict) and isinstance(network.get("segments"), list):
                kept = [s for s in network["segments"] if s in have]
                if not kept and not network.get("foreign"):
                    continue
                entry = {**entry, "auth": {**entry["auth"],
                                           "network": {**network, "segments": kept}}}
            publish.append(entry)
        out["publish"] = publish
    return out


def service_rows(c: Check, part: Part, of_site: Any, stated: Any, hosts: set[str],
                 classes: frozenset[str], segments: set[str]) -> dict[str, Any]:
    """The part's services as `services.yml` holds them: each service of the site whose
    provider is in the part (`hosts`, or a host of one of `classes`), cut to the part's
    `segments` (`_cut`: one offered on none of them is left out), but the ones the part
    names as not needed; then the rows the file states, one named like a site's in its
    place."""
    where = f"{PARTS_DIR}/{part.name}.yml"
    of_site, stated = _table(c, of_site, "services.yml"), _table(c, stated, f"{where} services")
    for name in sorted(part.not_needed):
        if name not in of_site:
            c.add(f"{where} not_needed: {name} is no service of site {part.site}")
        elif name in stated:
            c.add(f"{where}: service {name} is stated and not needed; one of them")
    out = {}
    for name, row in of_site.items():
        by = row.get("provided_by") if isinstance(row, dict) else None
        if name in part.not_needed or not isinstance(by, dict):
            continue
        if by.get("host") in hosts or by.get("class") in classes:
            if (cut := _cut(row, segments)) is not None:
                out[name] = cut
    return {**out, **stated}


def storage_rows(c: Check, part: Part, of_site: Any, stated: Any) -> dict[str, Any] | None:
    """The part's storage as `storage.yml` holds it: the rows the file states, and each share
    of `shares` as the site states it. Pools and datasets are the part's own to state."""
    where = f"{PARTS_DIR}/{part.name}.yml"
    theirs = _table(c, (of_site or {}).get("shares") if isinstance(of_site, dict) else None,
                    "storage.yml shares")
    if stated is not None and not isinstance(stated, dict):
        return stated  # the parser names the shape
    out = dict(stated or {})
    shares = dict(_table(c, out.get("shares"), f"{where} storage shares"))
    for name in part.shares:
        if name not in theirs:
            c.add(f"{where} shares: {name} is no share of site {part.site}")
        elif name in shares:
            c.add(f"{where}: share {name} is listed under shares and stated under storage; "
                  "one of them")
        else:
            shares[name] = theirs[name]
    if shares:
        out["shares"] = shares
    return out or None


def virt_rows(c: Check, part: Part, of_site: Any, stated: Any) -> dict[str, Any] | None:
    """The part's virt rows as `virt.yml` holds them: the rows the file states, over the
    site's images. Storages, clusters and guest backups name nodes: the part's own."""
    where = f"{PARTS_DIR}/{part.name}.yml"
    theirs = _table(c, (of_site or {}).get("images") if isinstance(of_site, dict) else None,
                    "virt.yml images")
    if stated is not None and not isinstance(stated, dict):
        return stated
    out = dict(stated or {})
    images = {**theirs, **_table(c, out.get("images"), f"{where} virt images")}
    if images:
        out["images"] = images
    return out or None


def class_values(c: Check, part: Part, site: Site, stated: Any) -> dict[str, dict[str, Any]]:
    """`values`: class -> `<role>.<option>` -> value, the level above the site's class values
    on every host of the part."""
    where = f"{PARTS_DIR}/{part.name}.yml values"
    out = {}
    for cls, values in _table(c, stated, where).items():
        if cls not in site.catalogue.classes:
            c.add(f"{where}: {cls} is no class of site {part.site}")
        else:
            out[str(cls)] = role_values(c, site.catalogue.roles, values, f"{where} class {cls}")
    return out


def _site_prefixes(home: Site) -> list[Any]:
    """What the part is kept from, the derived foreign row and what `_lacking` reads: every
    prefix of the site's segments, and on a public segment, whose prefix is its uplink's,
    the site's own addresses. Nothing wider: a range the site keeps without a segment is
    the part's `policy` to deny."""
    out = []
    for seg in home.segments.values():
        if seg.role != "public":
            out += [p for p in (seg.prefix, seg.prefix6) if p is not None]
    out += [ipaddress.ip_network(a) for rec in site_addresses(home)
            if home.segments[rec.segment].role == "public"
            for a in (rec.address, rec.address6) if a]
    return sorted(set(out), key=lambda n: (n.version, n))


def isolation_rows(c: Check, part: Part, home: Site, segments: dict[str, Segment],
                   stated: Any) -> Any:
    """The part's policy as `policy.yml` holds it: the rows the file states, behind the rows
    that keep the part from its site. From every segment of the part to every prefix of the
    site and its public addresses: deny, logged, early and first, so ahead of every pass.
    They are no rows of the file: one named like them is refused, and nothing there removes
    them. A segment stated on a prefix of the site is the site's own network (the node's home
    side) and is no source."""
    where = f"{PARTS_DIR}/{part.name}.yml"
    if stated is not None and not isinstance(stated, dict):
        return stated
    out = dict(stated or {})
    flows = _table(c, out.get("flows"), f"{where} policy flows")
    foreign = _table(c, out.get("foreign"), f"{where} policy foreign")
    targets = _site_prefixes(home)
    for name in part.ranges:
        seg = segments.get(name)
        hit = next((t for t in targets if seg is not None and t.version == 4
                    and t.overlaps(seg.prefix)), None)
        if hit is not None:
            c.add(f"{where} ranges {name}: {seg.prefix} overlaps {hit} of site {part.site}; "
                  "a part's ranges lie outside its site's")
    derived = {f"{APART}{seg.name}": {
        "from": {"segment": seg.name}, "to": {"foreign": SITE_ROW}, "action": "deny",
        "log": True, "order": "early",
        "description": f"Derived: the part never reaches its site {part.site}."}
        for seg in segments.values()
        if not any(t.version == 4 and t.overlaps(seg.prefix) for t in targets)}
    for name in sorted({SITE_ROW} & set(foreign)) + sorted(set(derived) & set(flows)):
        c.add(f"{where} policy: {name} is the name of a row the load derives, which keeps the "
              f"part from site {part.site}; name the row otherwise")
    if targets:
        out["foreign"] = {SITE_ROW: {
            "prefixes": [str(t) for t in targets],
            "description": f"Site {part.site}: its prefixes and public addresses."}, **foreign}
        out["flows"] = {**derived, **flows}
    return out


def _segment_problems(site: Site, home: Site, mapped: list[str]) -> list[str]:
    """A segment both loads hold under one zone: what lets a travelling machine keep its
    FQDN."""
    part = site.part
    where = f"{PARTS_DIR}/{part.name}.yml travels"
    out = [f"{where} classes: {cls} is no class of site {part.site}"
           for cls in part.classes if cls not in home.catalogue.classes]
    for segment in mapped:
        mine, theirs = site.segments[segment], home.segments[segment]
        if mine.zone != theirs.zone:
            out.append(f"{where}: segment {segment} has zone {mine.zone or 'none'} here, "
                       f"{theirs.zone or 'none'} in site {part.site}; a travelling machine "
                       "keeps its FQDN, so the segment carries the site's zone")
    return out


def _travelling(c: Check, site: Site, home: Site, mapped: list[str], name: str
                ) -> tuple[Row, ...]:
    """The rows the site's machine `name` holds here, or none where it does not travel or a
    problem names why it cannot."""
    part = site.part
    held = [a for a in host_addresses(site_addresses(home), name) if a.segment in mapped]
    if not held:
        return ()
    where = f"travelling machine {name} (site {part.site})"
    segments = [a.segment for a in held]
    for segment in sorted({s for s in segments if segments.count(s) > 1}):
        c.add(f"{where}: {segments.count(segment)} attachments on {segment} in its site; "
              "here it is a device, with one attachment per segment")
    for a in held:
        if a.static:
            c.add(f"{where}: its attachment on {a.segment} is static in its site, so it keeps "
                  "that address; a travelling machine leases the part's by its MAC")
        elif a.mac is None:
            c.add(f"{where}: its attachment on {a.segment} has no MAC in its site; a "
                  "travelling machine leases the part's address by its MAC")
    if len(set(segments)) != len(segments) or any(a.static or a.mac is None for a in held):
        return ()
    home_rows = {(r.segment, r.index): r for r in home.rows}
    rows = tuple(Row(segment=a.segment, index=a.index + part.offset, owner=name,
                     interface=None, static=False, plain=a.plain, retired=False,
                     ipv6=home_rows[(a.segment, a.index)].ipv6, mac=a.mac) for a in held)
    order = list(site.segments)
    zoned = sorted((r for r in rows if site.segments[r.segment].zone),
                   key=lambda r: order.index(r.segment))
    here = (f"{name}.{site.segments[zoned[0].segment].zone}.{site.info.base_domain}"
            if zoned else None)
    if here != (there := fqdn(home, name)):
        c.add(f"{where}: its FQDN would be {here or 'none'} here, {there or 'none'} in its "
              "site; a travelling machine keeps its FQDN, so the part holds the segment that "
              "FQDN is on")
        return ()
    return rows


def travelling(c: Check, site: Site, home: Site) -> tuple[dict[str, Host], tuple[Row, ...]]:
    """The site's machines that travel, as devices of the part, and their rows on the
    segments both loads hold by one name."""
    part = site.part
    mapped = [s for s in site.segments if s in home.segments]
    if problems := _segment_problems(site, home, mapped if part.classes else []):
        c.problems += problems
        return {}, ()
    hosts: dict[str, Host] = {}
    rows: list[Row] = []
    for name in sorted(home.hosts):
        if not _travels(part, home, name):
            continue
        if carried := _travelling(c, site, home, mapped, name):
            hosts[name] = device(name, travelling=True)
            rows += carried
    return hosts, tuple(rows)


def _first_zoned(site: Site, rows: tuple[Row, ...]) -> str | None:
    """The zone `query.fqdn` would name for a host holding `rows` here: its first own
    attachment on a zoned segment, by the segment order and index."""
    order = list(site.segments)
    own = sorted((r for r in rows if r.interface != BMC_INTERFACE and not r.retired
                  and site.segments[r.segment].zone),
                 key=lambda r: (order.index(r.segment), r.index))
    return site.segments[own[0].segment].zone if own else None


def twins(c: Check, site: Site, home: Site) -> tuple[dict[str, Host], tuple[Row, ...]]:
    """The site's guests `twins` names, each whole on the part's node and twin storage, with
    the note its entry gives, and their attachments on the segments both loads hold by one
    name (index, static, plain kept)."""
    part = site.part
    where = f"{PARTS_DIR}/{part.name}.yml"
    hosts: dict[str, Host] = {}
    rows: list[Row] = []
    for host in part.twins:
        h = home.hosts.get(host)
        here = f"twin {host} (site {part.site})"
        if h is None:
            c.add(f"{where} twins: {host} is no host of site {part.site}")
            continue
        if h.placement is None:
            c.add(f"{here}: a {h.kind} without a placement in its site; a twin is a guest "
                  "the part places on its node")
            continue
        carried = tuple(r for r in home.rows if r.owner == host and r.segment in site.segments)
        zone = _first_zoned(site, carried)
        there = fqdn(home, host)
        mine = f"{host}.{zone}.{site.info.base_domain}" if zone else None
        if mine != there:
            c.add(f"{here}: its FQDN would be {mine or 'none'} here, {there or 'none'} in its "
                  "site; a twin keeps its FQDN, so the part holds its zoned segment under the "
                  "same zone")
            continue
        hosts[host] = replace(h, twin=True, note=part.twin_notes.get(host, h.note),
                              placement=replace(h.placement, parent=part.node,
                                                storage=part.twin_storage, efi_storage=None))
        rows += carried
    return hosts, tuple(rows)


def compose(c: Check, site: Site, home: Site) -> Site:
    """The part with its twins and the machines that travel to it. A host or an attachment
    of the part's own that one of them would take is refused: one home per host."""
    part = site.part
    where = f"{PARTS_DIR}/{part.name}.yml"
    if part.node not in site.hosts:
        c.add(f"{where}: node {part.node} is no host of the part; its host file says "
              f"part: {part.name}")
    hosts, rows = travelling(c, site, home)
    standing, standing_rows = twins(c, site, home)
    what = {**{h: "a travelling machine" for h in hosts}, **{h: "a twin" for h in standing}}
    for host in sorted(set(hosts) & set(standing)):
        c.add(f"host {host}: a travelling machine and a twin; a host has one home")
    hosts = {**hosts, **standing}
    for host in sorted(set(hosts) & set(site.hosts)):
        c.add(f"host {host}: {what[host]} from site {part.site} as well; a host has one home, "
              f"so hosts/{host}.yml goes")
    taken = {(r.segment, r.index): r.owner for r in site.rows}
    for row in site.rows:
        if row.owner in hosts:
            c.add(f"attachments {row.segment} {row.index}: {row.owner} is {what[row.owner]} "
                  f"from site {part.site}; its attachments come from there")
    rows += standing_rows
    for row in rows:
        owner = taken.setdefault((row.segment, row.index), row.owner)
        if owner != row.owner:
            index = ("its index in the site plus the offset"
                     if what[row.owner] == "a travelling machine" else "its index in the site")
            c.add(f"attachments {row.segment} {row.index}: {owner}'s, and "
                  f"{what[row.owner][2:]} {row.owner}'s from site {part.site} ({index})")
    return replace(site, rows=site.rows + rows, hosts={
        **site.hosts, **{n: h for n, h in hosts.items() if n not in site.hosts}})


def ca_problems(site: Site) -> list[str]:
    """A part has no CA, neither its own nor its site's: what would ask for one is refused,
    never left waiting for a public half. The SSH host certificates and an appliance's trust
    area are off by themselves (the predicate `site_ca`, `opnsense.written_areas`)."""
    from .bindings import host_tls
    from .ca import CA_TYPE
    from .edge import SITE_CA_TLS

    part = site.part
    why = f"a part has no CA, and part {part.name} runs without site {part.site}'s"
    out = [f"service {s.name}: type {CA_TYPE} signs for a site CA; {why}"
           for s in site.services.values() if s.type == CA_TYPE]
    out += [f"service {s.name}: tls {SITE_CA_TLS} takes a certificate of a site CA; {why}"
            for s in site.services.values() if s.tls == SITE_CA_TLS]
    out += [f"host {host}: it would hold a host certificate of a site CA (its class, an "
            f"xprtsec share it serves or mounts, or an approval service it provides); {why}"
            for host in sorted(site.hosts) if host_tls(site, host)]
    return out


def directory_problems(site: Site) -> list[str]:
    """A twin that provides the directory takes its identity from the site: its converge
    restores the site's realm or bootstraps another with a CA and id ranges of its own, and
    only the row's `restored_copy` tells which. A row that does not state it is refused."""
    from .people import directory_services
    from .query import providers

    out = []
    for name in directory_services(site):
        if site.services[name].params.get("restored_copy"):
            continue
        twins = [h for h in providers(site, name) if site.hosts[h].twin]
        if twins:
            out.append(
                f"service {name}: part {site.part.name} runs a twin of the site's directory "
                f"server ({', '.join(twins)}) and the row does not state `params.restored_copy: "
                "true`; the twin would bootstrap a new realm instead of the site's restored copy")
    return out


def settle(site: Site, home: Site) -> Site:
    """The validated part with each twin's values (`params`) for a role it does not run here
    dropped (the booking values of a service the part does not provide), and its note in the
    site unless it runs every role its original runs, since the note may tell of one it does
    not: which roles it runs is known once the part validates. A note its `twins` entry
    gives stays. `_left_behind` names the values that went."""
    noted = site.part.twin_notes
    hosts = dict(site.hosts)
    for name, h in site.hosts.items():
        if not h.twin:
            continue
        runs = {e.role for e in input_roles(site, name)}
        params = {k: v for k, v in h.params.items() if split_key(k)[0] in runs}
        whole = runs >= {e.role for e in input_roles(home, name)}
        note = h.note if name in noted or whole else None
        if (params, note) != (h.params, h.note):
            hosts[name] = replace(h, params=params, note=note)
    return replace(site, hosts=hosts) if hosts != site.hosts else site


def _left_behind(site: Site, home: Site) -> list[str]:
    """One line per twin that leaves something of its original behind: its values for roles
    it does not run here (`settle`), its attachments on segments the part does not hold."""
    part = site.part
    out = []
    for name in sorted(n for n, h in site.hosts.items() if h.twin):
        dropped = sorted(set(home.hosts[name].params) - set(site.hosts[name].params))
        if dropped:
            roles = sorted({split_key(k)[0] for k in dropped})
            out.append(f"twin {name}: {len(dropped)} value(s) of site {part.site} for "
                       f"{', '.join(roles)}, which it does not run here, dropped "
                       f"({', '.join(dropped)})")
        stays = sorted({r.segment for r in home.rows
                        if r.owner == name and r.segment not in site.segments})
        if stays:
            out.append(f"twin {name}: its attachments on {', '.join(stays)} stay in site "
                       f"{part.site}; the part holds no such segment")
    return out


def _ssh_unadmitted(site: Site, home: Site) -> list[str]:
    """One line per travelling machine whose firewall in the site is on and admits a prefix
    of the part's `admin-sources` to its sshd by no rule: nobody administering the part
    reaches it there. The site renders the rules; the line only reports."""
    part = site.part
    sources = [ipaddress.ip_network(p) for p in admin_sources(site)]
    stype = home.catalogue.service_types.get(SSH)
    ssh = next((e for e in stype.endpoints if e.name == SSH), None) if stype else None
    if not sources or ssh is None or ssh.ports is None:
        return []
    out = []
    for name in sorted(h.name for h in site.hosts.values() if h.travelling):
        if firewall_role(home, name) is None or firewall_off(home, name) is not None:
            continue
        nets = [ipaddress.ip_network(s) for r in host_rules(home, name)
                if r.action == "allow" and r.proto in (ssh.proto, "any") and (
                    r.ports is None or r.ports.first <= ssh.ports.first <= r.ports.last)
                for s in r.sources]
        missing = [str(p) for p in sources
                   if not any(p.version == n.version and p.subnet_of(n) for n in nets)]
        if missing:
            out.append(f"travelling machine {name}: its firewall in site {part.site} admits "
                       f"{', '.join(missing)} of the part's admin-sources to no ssh; nobody "
                       "administering the part reaches it there until the site's flows admit "
                       "them")
    return out


def without_deliveries(site: Site) -> Site:
    """People are the site's, whole. A delivery whose type has no provider in the part is
    off here, with its params, in every profile and for every person: nothing of it is
    refused and nothing is written for it."""
    declared = {n for st in site.catalogue.service_types.values() for n in st.deliveries}
    off = declared - set(active_deliveries(site))
    if not off:
        return site
    profiles = {name: replace(p, deliveries={d: on and d not in off
                                             for d, on in p.deliveries.items()},
                              params={d: v for d, v in p.params.items() if d not in off})
                for name, p in site.people.profiles.items()}
    persons = {login: replace(p, deliveries={d: v for d, v in p.deliveries.items()
                                             if d not in off})
               for login, p in site.persons.items()}
    return replace(site, people=replace(site.people, profiles=profiles), persons=persons)


def _reached(home: Site, host: str, kept_from: list[Any]) -> bool:
    """Whether the part reaches the site's `host` though it is kept from the site: one of the
    host's addresses lies outside what the part is kept from, or the host is a cloud VM with
    a public name, which stands on the provider's address and on none the model holds. Any
    other host's public name stands on an address of a public segment, one of the site's
    own, which the part is kept from."""
    held = [ipaddress.ip_address(a) for rec in host_addresses(site_addresses(home), host)
            for a in (rec.address, rec.address6) if a]
    if any(not any(a.version == n.version and a in n for n in kept_from) for a in held):
        return True
    h = home.hosts[host]
    return h.kind == "cloud_vm" and any(n.public and not n.retired for n in h.names)


def _lacking(site: Site, home: Site) -> list[str]:
    """It works without the site: one line per service of the site that a travelling machine
    reaches there by the site's rendered flows and the part neither holds (by a twin, by a
    host of its own) nor gets with a travelling machine that provides it, nor names in
    `not_needed`, and from every provider of which the part is kept (`_reached`, by the set
    the isolation reads). It sees flows, not what a program does on its own."""
    part = site.part
    kept_from = _site_prefixes(home)
    machines = {name: [ipaddress.ip_address(a) for rec in host_addresses(
        site_addresses(home), name) for a in (rec.address, rec.address6) if a]
        for name, h in site.hosts.items() if h.travelling}
    reached: dict[str, set[str]] = {}
    for flow in rendered_flows(home):
        if flow.action != "allow" or flow.target.kind != "service":
            continue
        service = flow.target.name
        serving = flow.hosts if flow.hosts is not None else providers(home, service)
        if service in site.services or service in part.not_needed or set(serving) & set(
                machines) or any(_reached(home, host, kept_from) for host in serving):
            continue
        nets = [s.network for s in ref_sources(home, flow.source)]
        reached.setdefault(service, set()).update(
            name for name, held in machines.items()
            if any(a.version == n.version and a in n for a in held for n in nets))
    return [f"part {part.name}: service {service} of site {part.site}, which "
            f"{', '.join(sorted(names))} reach(es) there, has no twin and no provider in the "
            "part, which is kept from every provider there; state it under services, or name "
            "it under not_needed with the reason"
            for service, names in sorted(reached.items()) if names]


def together(site: Site, home: Site) -> Site:
    """The loaded part with the lines only the two loads together can say, kept on
    `Site.part`: the part holds no host or address of its site to say them from later."""
    lines = _lacking(site, home) + _ssh_unadmitted(site, home) + _left_behind(site, home)
    return replace(site, part=replace(site.part, findings=tuple(lines)))


def part_findings(site: Site) -> list[str]:
    """What a part's load says of the part against its site (`together`): a service of the
    site a travelling machine reaches and the part lacks, a travelling machine the site's
    firewall keeps from the part's admin sources, what a twin leaves behind."""
    return list(site.part.findings) if site.part is not None else []
