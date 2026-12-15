"""Cloud: a cloud VM's placement, cloud.yml (the template registry and the booking
estates), and their checks against providers, segments and services."""

from __future__ import annotations

from typing import Any

from ._check import DOTTED, NAME, REGION, Check
from ._parse import named, table
from .entities import CLOUD_PURPOSES, Candidate, Cloud, CloudPlacement, CloudTemplate, Estate, Site
from .resolve import Address

PLACEMENT_KEYS = ("provider", "account", "instance_type", "location", "spot", "image",
                  "os_volume", "description", "instance_name", "candidates")
ESTATE_REQUIRED = ("booking", "provider", "account", "service_id", "node_class", "families",
                   "warm", "notify", "group", "tunnel", "anchor", "endpoint", "zone")
# Product defaults of an estate (cloud/booking.md 2): a poll interval the provider's rate
# limit tolerates, a runaway backstop rather than a quota, how long a job is kept, the
# longest wait a booking may ask for.
ESTATE_DEFAULTS = {"concurrency": 20, "poll_seconds": 60, "retention_days": 30,
                   "max_wait_ceiling": 14}
WARM_KEYS = ("warm", "per_pair", "max")
# The kinds a booking service can move to: a computer the product converges.
STANDBY_KINDS = frozenset({"machine", "vm", "container", "cloud_vm"})


def _candidates_of(c: Check, raw: Any, here: str) -> tuple[Candidate, ...]:
    if not isinstance(raw, list) or not raw:
        c.add(f"{here}: candidates is a non-empty list of {{instance_type, location}}, first "
              "row preferred")
        return ()
    rows: list[Candidate] = []
    for n, row in enumerate(raw):
        where = f"{here} candidates row {n + 1}"
        if not c.mapping(row, where, ("instance_type", "location")):
            continue
        location = c.text(row, "location", where, pattern=REGION)
        if location == "auto":  # auto lets the provider's price decide, a list states the order
            c.add(f"{where}: location auto is no row: candidates name regions, the order is the "
                  "site's")
            continue
        found = Candidate(c.text(row, "instance_type", where) or "", location or "")
        if found in rows:
            c.add(f"{where}: {found.instance_type} in {found.location} is row "
                  f"{rows.index(found) + 1}'s already")
        else:
            rows.append(found)
    return tuple(rows)


def cloud_placement_of(c: Check, raw: Any, name: str, where: str) -> CloudPlacement | None:
    here = f"{where} placement"
    if not c.mapping(raw, here, ("provider", "account", "image", "os_volume"),
                     ("instance_type", "location", "candidates", *PLACEMENT_KEYS[4:9])):
        return None
    image = raw["image"]
    template = None
    if isinstance(image, dict):
        if c.mapping(image, f"{here} image", ("template",)):
            template = c.text(image, "template", f"{here} image", pattern=NAME)
        image = None
    elif not isinstance(image, str) or not image:
        c.add(f"{here}: image is a provider image name or {{template: <family>}}")
        image = None
    os_volume = raw["os_volume"]
    size = (c.integer(os_volume, "size", f"{here} os_volume", low=1)
            if c.mapping(os_volume, f"{here} os_volume", ("size",)) else None)
    # One combination or the site's list of them, never both: a list beside a type would leave
    # two statements of where the order goes.
    stated = [k for k in ("instance_type", "location") if raw.get(k) is not None]
    listed = "candidates" in raw
    if listed and stated:
        c.add(f"{here}: candidates replace {' and '.join(stated)}: state one combination or "
              "the list, not both")
    elif not listed and len(stated) < 2:
        absent = [k for k in ("instance_type", "location") if k not in stated]
        c.add(f"{here}: missing {' and '.join(absent)} (or candidates, the ordered list of "
              "{instance_type, location})")
    candidates = _candidates_of(c, raw["candidates"], here) if listed else ()
    one = not listed
    return CloudPlacement(
        provider=c.text(raw, "provider", here, pattern=NAME) or "",
        account=c.text(raw, "account", here, pattern=NAME) or "",
        instance_type=c.text(raw, "instance_type", here, default=None) or "" if one else "",
        location=c.text(raw, "location", here, pattern=REGION, default=None) or "" if one else "",
        spot=c.flag(raw, "spot", here), image=image, template=template, os_volume=size or 0,
        description=c.text(raw, "description", here, default=None),
        instance_name=c.text(raw, "instance_name", here, default=name, pattern=NAME) or name,
        candidates=candidates)


def cloud_of(c: Check, data: Any) -> Cloud:
    where = "cloud.yml"
    if data is None or not c.mapping(data, where, (), ("templates", "estates")):
        return Cloud()
    templates = []
    raw_rows = data.get("templates") or []
    if not isinstance(raw_rows, list):
        c.add(f"{where}: templates is a list of {{provider, families, name, version?, "
              "region?, note?}}")
        raw_rows = []
    for n, row in enumerate(raw_rows):
        here = f"{where} template {n}"
        if not c.mapping(row, here, ("provider", "families", "name"),
                         ("version", "region", "note")):
            continue
        templates.append(CloudTemplate(
            provider=c.text(row, "provider", here, pattern=NAME) or "",
            families=c.names(row, "families", here, pattern=NAME),
            name=c.text(row, "name", here) or "",
            version=str(row["version"]) if row.get("version") is not None else None,
            region=c.text(row, "region", here, default=None, pattern=REGION),
            note=c.text(row, "note", here, default=None)))
    estates: dict[str, Estate] = {}
    for name, raw in table(c, data, "estates", where):
        here = f"estate {name}"
        if not named(c, name, here) or not c.mapping(
                raw, here, ESTATE_REQUIRED,
                ("standby", "management_peer", "automation_keys", *ESTATE_DEFAULTS)):
            continue
        warm = raw["warm"]
        if c.mapping(warm, f"{here} warm", WARM_KEYS):
            warm = {k: c.integer(warm, k, f"{here} warm", low=0) or 0 for k in WARM_KEYS}
            # `max` bounds the whole warm plan (booking.md 30): no part asks for more.
            over = [k for k in ("warm", "per_pair") if warm[k] > warm["max"]]
            if over:
                c.add(f"{here} warm: {', '.join(over)} above max {warm['max']}, the bound of "
                      "the whole pool")
        else:
            warm = {}
        notify = raw["notify"]
        receiver = (c.text(notify, "receiver", f"{here} notify", pattern=NAME)
                    if c.mapping(notify, f"{here} notify", ("receiver",)) else None)
        numbers = {k: c.integer(raw, k, here, default=v, low=1) or v
                   for k, v in ESTATE_DEFAULTS.items()}
        estates[name] = Estate(
            name=name, booking=c.text(raw, "booking", here, pattern=NAME) or "",
            standby=c.text(raw, "standby", here, default=None, pattern=NAME),
            management_peer=c.text(raw, "management_peer", here, default=None, pattern=NAME),
            provider=c.text(raw, "provider", here, pattern=NAME) or "",
            account=c.text(raw, "account", here, pattern=NAME) or "",
            service_id=c.text(raw, "service_id", here) or "",
            node_class=c.text(raw, "node_class", here, pattern=NAME) or "",
            families=c.names(raw, "families", here, pattern=NAME), warm=warm, **numbers,
            notify=receiver or "", group=c.text(raw, "group", here, pattern=NAME) or "",
            tunnel=c.text(raw, "tunnel", here, pattern=NAME) or "",
            anchor=c.text(raw, "anchor", here, pattern=NAME) or "",
            endpoint=c.text(raw, "endpoint", here, pattern=DOTTED) or "",
            zone=c.text(raw, "zone", here, pattern=DOTTED) or "",
            automation_keys=c.flag(raw, "automation_keys", here))
    return Cloud(tuple(templates), estates)


def provider_problems(site: Site) -> list[str]:
    """A cloud provider entry: its accounts, regions and switches."""
    problems = []
    for name, spec in site.info.providers.items():
        if spec.get("type") != "cloud":
            continue
        where = f"site {site.info.name} provider {name}"
        accounts = spec.get("accounts")
        if not isinstance(accounts, dict) or not accounts:
            problems.append(f"{where}: accounts is a mapping of account name to {{purpose}}")
        else:
            for account, entry in accounts.items():
                if not isinstance(entry, dict) or set(entry) != {"purpose"} or (
                        entry["purpose"] not in CLOUD_PURPOSES):
                    problems.append(f"{where} account {account}: {{purpose}}, one of "
                                    f"{', '.join(sorted(CLOUD_PURPOSES))}")
        regions = spec.get("regions")
        if regions is not None and not (isinstance(regions, list) and all(
                isinstance(r, str) and REGION.fullmatch(r) for r in regions)):
            problems.append(f"{where}: regions is a list of region names")
        for flag in ("ipv4_only", "ingress"):
            if not isinstance(spec.get(flag, False), bool):
                problems.append(f"{where}: {flag} is true or false")
    return problems


def _cloud(site: Site, name: str) -> dict[str, Any] | None:
    spec = site.info.providers.get(name)
    return spec if spec is not None and spec.get("type") == "cloud" else None


def _region(site: Site, provider: dict[str, Any], region: str, where: str) -> list[str]:
    regions = provider.get("regions")
    if region != "auto" and isinstance(regions, list) and region not in regions:
        return [f"{where}: region {region} is not one of the provider's {', '.join(regions)}"]
    return []


def check_cloud(site: Site, addresses: list[Address]) -> list[str]:
    """Placements against their provider and the registry; estates against their
    services, segments, groups and receivers; the node tunnel's rows."""
    problems = provider_problems(site)
    cloud = site.cloud
    rows: dict[tuple[str, str, str | None], str] = {}
    for row in cloud.templates:
        where = f"cloud.yml template {row.name}"
        provider = _cloud(site, row.provider)
        if provider is None:
            problems.append(f"{where}: provider {row.provider} is no cloud provider")
            continue
        if row.region is not None:
            problems += _region(site, provider, row.region, where)
        prefix = str(provider.get("image_prefix") or "")
        if not row.name.startswith(prefix):  # the driver finds the product's volumes by it
            problems.append(f"{where}: the name does not start with {row.provider}'s "
                            f"image_prefix {prefix!r}")
        for family in row.families:  # a booking picks one row, never by file order
            other = rows.setdefault((row.provider, family, row.region), row.name)
            if other != row.name:
                problems.append(f"{where}: family {family} of {row.provider} in "
                                f"{row.region or 'every region'} is row {other}'s already")
    names: dict[tuple[str, str, str], str] = {}
    for host in site.hosts.values():
        where = f"{host.kind} {host.name}"
        if host.kind == "cloud_vm" and host.cloud is None:
            problems.append(f"{where}: a cloud_vm needs a placement {{provider, account, "
                            "instance_type, location (or candidates), image, os_volume}}")
        place = host.cloud
        if place is None:
            continue
        provider = _cloud(site, place.provider)
        if provider is None:
            problems.append(f"{where}: provider {place.provider} is no cloud provider")
            continue
        if place.account not in (provider.get("accounts") or {}):
            problems.append(f"{where}: account {place.account} is no account of "
                            f"{place.provider}")
        for row in place.rows:
            problems += _region(site, provider, row.location, f"{where} placement")
        # A name-keyed driver would converge two model hosts onto one instance.
        other = names.setdefault((place.provider, place.account, place.instance_name),
                                 host.name)
        if other != host.name:
            problems.append(f"{where}: instance_name {place.instance_name} is {other}'s "
                            f"already in {place.provider} account {place.account}")
        if place.template is not None and not any(
                r.provider == place.provider and place.template in r.families
                for r in cloud.templates):
            problems.append(f"{where}: template {place.template}: no registry row of "
                            f"{place.provider} carries that family")
        # The driver resolves the template volume's id in the location before it orders: one
        # location, so every row of a list names it.
        if place.template is not None and len({r.location for r in place.rows}) > 1:
            problems.append(
                f"{where} placement: image {{template: {place.template}}} is a volume in one "
                "location, and the candidates name "
                f"{', '.join(sorted({r.location for r in place.rows}))}: every row names that "
                "one location, or the image is a provider image name")
        if place.template is not None and place.location == "auto":
            problems.append(
                f"{where} placement: location auto takes no image {{template: {place.template}}}"
                ": a template is a volume in a location, and auto picks the location only at "
                "the order; state a region as location, or a provider image name as image")
    for vol in site.storage.volumes.values():
        host = site.hosts.get(vol.host)
        if vol.type is not None and host is not None and host.kind != "cloud_vm":
            problems.append(f"volume {vol.name}: a type is a cloud data volume's; {vol.host} "
                            "is no cloud_vm")
    tunnels: dict[str, str] = {}
    for estate in cloud.estates.values():
        problems += _check_estate(site, estate, addresses, tunnels)
    for seg in site.segments.values():
        if seg.role == "node-tunnel":
            problems += _check_tunnel(site, seg.name, addresses)
    return problems


def _check_tunnel(site: Site, name: str, addresses: list[Address]) -> list[str]:
    """Every node-tunnel segment, an estate's or not: the anchor's row at the first host
    index and at most one more, the management peer's (a booking host that reaches
    the anchor routed or on its bridge needs none), all on wireguard interfaces, and room for
    at least one node /32 beyond them."""
    where = f"segment {name}"
    out = []
    rows = sorted((a for a in addresses if a.segment == name), key=lambda a: a.index)
    if len(rows) not in (1, 2) or rows[0].index != 1:
        out.append(f"{where}: a node tunnel holds the anchor's row at host index 1 and at "
                   f"most the management peer's; found {len(rows)}")
    for rec in rows:
        iface = next((i for i in site.hosts[rec.owner].interfaces or ()
                      if i.name == rec.interface), None)
        if iface is None or iface.type != "wireguard":
            out.append(f"{where}: {rec.owner}'s row is not on a wireguard interface")
    hosts = site.segments[name].prefix.num_addresses - 2
    if hosts < max(len(rows), 1) + 1:
        out.append(f"{where}: prefix {site.segments[name].prefix} leaves no node address "
                   "beyond the tunnel's rows")
    return out


def _check_estate(site: Site, estate: Estate, addresses: list[Address],
                  tunnels: dict[str, str]) -> list[str]:
    where = f"estate {estate.name}"
    out = []
    booking = site.services.get(estate.booking)
    if booking is None or booking.type != "cloud-booking":
        out.append(f"{where}: booking {estate.booking} is no cloud-booking service")
    anchor = site.services.get(estate.anchor)
    if anchor is None or anchor.type != "node-anchor":
        out.append(f"{where}: anchor {estate.anchor} is no node-anchor service")
    provider = _cloud(site, estate.provider)
    if provider is None:
        out.append(f"{where}: provider {estate.provider} is no cloud provider")
    elif estate.account not in (provider.get("accounts") or {}):
        out.append(f"{where}: account {estate.account} is no account of {estate.provider}")
    for family in estate.families:
        if not any(r.provider == estate.provider and family in r.families
                   for r in site.cloud.templates):
            out.append(f"{where}: family {family}: no registry row of {estate.provider}")
    node_class = site.catalogue.classes.get(estate.node_class)
    if node_class is None:
        out.append(f"{where}: node_class {estate.node_class} is not in the catalogue")
    elif node_class.kinds is not None and "cloud_vm" not in node_class.kinds:
        out.append(f"{where}: node_class {estate.node_class} admits no cloud_vm "
                   f"({', '.join(node_class.kinds)}); the nodes are cloud VMs")
    group = site.identity.groups.get(estate.group)
    if group is None or group.gid is None:
        out.append(f"{where}: group {estate.group} is no identity group with a gid (the "
                   "nodes' group)")
    if estate.notify not in site.observability.receivers:
        out.append(f"{where}: notify receiver {estate.notify} is no receiver")
    zones = [p.get("zone") for p in site.info.providers.values() if p.get("type") == "public-dns"]
    fqdn = f"{estate.endpoint}.{site.info.base_domain}"
    if not zones:
        out.append(f"{where}: the anchor's endpoint {estate.endpoint} is a public record; "
                   "the site names no public-dns provider")
    elif not any(fqdn == z or fqdn.endswith(f".{z}") for z in zones if isinstance(z, str)):
        out.append(f"{where}: endpoint {fqdn} is in no public zone ({', '.join(map(str, zones))})")
    seg = site.segments.get(estate.tunnel)
    if seg is None or seg.role != "node-tunnel":
        out.append(f"{where}: tunnel {estate.tunnel} is no segment of role node-tunnel")
        return out
    other = tunnels.setdefault(estate.tunnel, estate.name)
    if other != estate.name:
        out.append(f"{where}: tunnel {estate.tunnel} is estate {other}'s already")
    if seg.dhcp:
        out.append(f"{where}: tunnel {estate.tunnel}: node addresses are allocated at run "
                   "time, not leased")
    rows = sorted((a for a in addresses if a.segment == estate.tunnel), key=lambda a: a.index)
    anchors = [anchor.provider_host] if anchor is not None and anchor.provider_host else []
    bookers = [booking.provider_host] if booking is not None and booking.provider_host else []
    # One row for the anchor at the first host index, and where the booking host reaches
    # the anchor only through the tunnel one for the management peer (decision 33;
    # optional): its own fact, the booking host unless the estate names the
    # standby, which may hold the tunnel while the booking service runs elsewhere.
    # The row count and interfaces are the segment's check (_check_tunnel); here who.
    if rows and rows[0].index == 1 and rows[0].owner not in anchors:
        out.append(f"{where}: tunnel {estate.tunnel}'s first host index holds the anchor's "
                   "row")
    peers = [estate.management_peer] if estate.management_peer is not None else bookers
    if estate.management_peer is not None and estate.management_peer not in (
            *bookers, estate.standby):
        out.append(f"{where}: management_peer {estate.management_peer} is neither the "
                   f"booking host ({', '.join(bookers) or 'none'}) nor its standby "
                   f"({estate.standby or 'none'})")
    elif estate.management_peer is not None and len(rows) < 2:
        out.append(f"{where}: management_peer {estate.management_peer} holds no row on "
                   f"tunnel {estate.tunnel}; give it the second row or leave it out")
    elif len(rows) == 2 and rows[1].owner not in peers:
        out.append(f"{where}: tunnel {estate.tunnel}'s second row is the management peer's "
                   f"({', '.join(peers) or 'the booking host'}), not {rows[1].owner}'s; "
                   "an estate whose peer is the standby says management_peer")
    if estate.standby is not None:
        standby = site.hosts.get(estate.standby)
        if standby is None:
            out.append(f"{where}: standby {estate.standby} is no host")
        elif standby.kind not in STANDBY_KINDS:
            out.append(f"{where}: standby {estate.standby} is a {standby.kind}; the booking "
                       f"service moves to a {', '.join(sorted(STANDBY_KINDS))}")
        elif estate.standby in bookers:
            out.append(f"{where}: standby {estate.standby} is the active booking host")
    return out
