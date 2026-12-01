"""Services: bindings of catalogue types to providers, their endpoints and what they serve."""

from __future__ import annotations

from typing import Any

from ._check import NAME, Check
from ._parse import check_ref, named, pointers_of, ref_of
from .entities import (
    ANY,
    Catalogue,
    Endpoint,
    Exposure,
    Forward,
    Monitoring,
    Ref,
    Service,
    Site,
)
from .load_edge import publish_of, tls_of
from .params import bind
from .query import endpoint_segments, hosts_with_class, scrape_via, serving
from .query import providers as query_providers
from .resolve import host_addresses
from .sources import ref_sources


# The rule packs, the scrape configuration and a dashboard match these types' job by name.
PINNED_JOB_TYPES = ("node-exporter", "prometheus", "identity")


def _monitoring(c: Check, raw: Any, base: dict | None, where: str,
                type_name: str | None = None) -> Monitoring | None:
    if raw is False or (raw is None and base is None):
        return None
    if (type_name in PINNED_JOB_TYPES and base and isinstance(raw, dict)
            and raw.get("exporter", base["exporter"]) != base["exporter"]):
        c.add(f"{where}: exporter is the job the rule packs match and a {type_name} service "
              f"keeps {base['exporter']}, not {raw['exporter']}")
        return None
    if raw is not None and not c.mapping(raw, where, (), ("exporter", "endpoint", "path", "via")):
        return None
    merged = {**(base or {}), **(raw or {})}
    if not c.mapping(merged, where, ("exporter", "endpoint", "path"), ("via",)):
        return None
    return Monitoring(exporter=c.text(merged, "exporter", where, pattern=NAME) or "",
                      endpoint=str(merged["endpoint"]), path=str(merged["path"]),
                      via=c.names(merged, "via", where))


def _forward_sources(c: Check, raw: Any, where: str) -> tuple[Ref, ...]:
    """A forward's `from`: one form or a list of them, each a segment, a foreign row or a
    source group; `any` only alone."""
    listed = raw if isinstance(raw, list) else [raw]
    refs = [ref_of(c, v, where, ("group", "segment", "foreign")) for v in listed]
    if not listed or None in refs:
        if not listed:
            c.add(f"{where}: an empty list admits nobody; name a source or {ANY}")
        return ()
    if Ref("group", ANY) in refs and len(refs) > 1:
        c.add(f"{where}: {ANY} stands alone, not in a list")
        return ()
    if len(set(refs)) != len(refs):
        c.add(f"{where}: a source is listed twice")
        return ()
    return tuple(refs)


def _forwards(c: Check, raw: Any, endpoints: list[Endpoint], where: str) -> tuple[Forward, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        c.add(f"{where}: forwards is a list of {{endpoint, via, segment, from, port?}}")
        return ()
    by_name = {e.name: e for e in endpoints}
    out = []
    for n, entry in enumerate(raw):
        here = f"{where} forward {n}"
        if not c.mapping(entry, here, ("endpoint", "via", "segment", "from"), ("port",)):
            continue
        ep = by_name.get(entry["endpoint"])
        if ep is None or ep.ports is None or ep.ports.first != ep.ports.last:
            c.add(f"{here}: endpoint {entry['endpoint']} is no one-port endpoint of the service")
            continue
        via = c.text(entry, "via", here, pattern=NAME)
        # net-rest: a list is the address's segment first, then the segments taking it too.
        listed = entry["segment"] if isinstance(entry["segment"], list) else [entry["segment"]]
        named = [c.text({"segment": s}, "segment", here, pattern=NAME) for s in listed]
        segment = named[0] if named and all(named) else None
        if not listed or (all(named) and len(set(named)) != len(named)):
            c.add(f"{here}: segment is a segment or a list of distinct segments")
            segment = None
        port = c.integer(entry, "port", here, default=ep.ports.first, low=1, high=65535)
        sources = _forward_sources(c, entry["from"], f"{here} from")
        if via and segment and port and sources:
            out.append(Forward(ep.name, via, segment, port, sources, tuple(named[1:])))
    return tuple(out)


def services_of(c: Check, data: Any, catalogue: Catalogue) -> dict[str, Service]:
    out: dict[str, Service] = {}
    if data is None:
        return out
    if not isinstance(data, dict):
        c.add("services.yml: expected a mapping of service name to service")
        return out
    for name, raw in data.items():
        where = f"service {name}"
        if not named(c, name, where):
            continue
        if not c.mapping(raw, where, ("type", "provided_by"),
                         ("segments", "endpoints", "exposure", "tls", "monitoring", "units",
                          "params", "forwards", "backup", "publish", "secrets", "note")):
            continue
        type_name = c.text(raw, "type", where)
        stype = catalogue.service_types.get(type_name) if type_name else None
        if type_name and stype is None:
            c.add(f"{where}: unknown service type {type_name}")
        by = raw["provided_by"]
        provider_host = provider_class = None
        if isinstance(by, dict) and len(by) == 1 and set(by) <= {"host", "class"}:
            provider_host = c.text(by, "host", where, default=None)
            provider_class = c.text(by, "class", where, default=None)
        else:
            c.add(f"{where}: provided_by is {{host: <name>}} or {{class: <name>}}")
        segments = c.names(raw, "segments", where)
        specs: dict[str, dict] = {}
        for e in stype.endpoints if stype else ():
            specs[e.name] = {"proto": e.proto}
            if e.icmp_types:
                specs[e.name]["icmp_types"] = list(e.icmp_types)
            if e.ports is not None:
                specs[e.name]["port"] = str(e.ports) if e.ports.first != e.ports.last else (
                    e.ports.first)
        overrides = raw.get("endpoints") or {}
        if not isinstance(overrides, dict):
            c.add(f"{where}: endpoints is a mapping of endpoint name to "
                  "{port, proto, segments}")
            overrides = {}
        for ep_name, override in overrides.items():
            here = f"{where} endpoint {ep_name}"
            if not named(c, ep_name, here) or not c.mapping(
                    override, here, (), ("port", "proto", "segments", "icmp_types")):
                continue
            merged = {**specs.get(ep_name, {}), **override}
            if "proto" not in merged:
                c.add(f"{here}: not an endpoint of type {type_name}; give proto and port")
                continue
            specs[ep_name] = merged
        endpoints = []
        for ep_name, spec in specs.items():
            here = f"{where} endpoint {ep_name}"
            parsed = c.endpoint(spec, here)
            if parsed:
                own = c.names(spec, "segments", here) if "segments" in spec else segments
                endpoints.append(Endpoint(name, ep_name, *parsed, own,
                                          c.icmp_types(spec, parsed[0], here)))
        tls = tls_of(c, raw.get("tls"), where)
        exposure = None
        if raw.get("exposure") is not None:
            if c.mapping(raw["exposure"], f"{where} exposure", ("segment", "index")):
                segment = c.text(raw["exposure"], "segment", f"{where} exposure")
                index = c.integer(raw["exposure"], "index", f"{where} exposure", low=1)
                if segment and index:
                    exposure = Exposure(segment, index)
        unstated: list[str] = []
        out[name] = Service(
            name=name, type=type_name or "", provider_host=provider_host,
            provider_class=provider_class, endpoints=tuple(endpoints), exposure=exposure,
            tls=tls[0],
            monitoring=_monitoring(c, raw.get("monitoring"),
                                   stype.monitoring if stype else None, f"{where} monitoring",
                                   type_name),
            units=(c.names(raw, "units", where) if "units" in raw
                   else stype.units if stype else ()),
            params=bind(c, stype.params, raw.get("params"), where, unstated) if stype else {},
            forwards=_forwards(c, raw.get("forwards"), endpoints, where),
            backup=c.text(raw, "backup", where, default=None, pattern=NAME),
            publish=publish_of(c, raw.get("publish"), where), delivery=tls[1],
            secrets=pointers_of(c, raw.get("secrets"), where), unstated=tuple(unstated),
            note=c.text(raw, "note", where, default=None))
    return out


def validate_services(c: Check, site: Site, addresses: list) -> None:
    cat = site.catalogue
    for svc in site.services.values():
        where = f"service {svc.name}"
        providers: list[str] = []
        if svc.provider_host is not None:
            if svc.provider_host in site.hosts:
                providers = [svc.provider_host]
            else:
                c.add(f"{where}: provided_by host {svc.provider_host} is no host")
        elif svc.provider_class is not None:
            if svc.provider_class not in cat.classes:
                c.add(f"{where}: provided_by class {svc.provider_class} is not in the catalogue")
            else:
                providers = hosts_with_class(site, svc.provider_class)
                if not providers:
                    c.add(f"{where}: provided_by class {svc.provider_class}, "
                          "but no host has that class")
        for ep in svc.endpoints:
            here = f"{where} endpoint {ep.name}"
            unknown = [s for s in ep.segments if s not in site.segments]
            if unknown:
                c.add(f"{here}: no segment {', '.join(unknown)}")
                continue
            for host in providers:
                own = {a.segment for a in host_addresses(addresses, host)}
                missing = [s for s in ep.segments if s not in own]
                if missing:
                    c.add(f"{here}: provider {host} holds no address on {', '.join(missing)}")
                elif not own:
                    c.add(f"{here}: provider {host} holds no address")
        if svc.exposure is not None:
            here = f"{where} exposure"
            seg = site.segments.get(svc.exposure.segment)
            if seg is None or seg.role != "public":
                c.add(f"{here}: {svc.exposure.segment} is no segment with role public")
            elif not any(r.segment == seg.name and r.index == svc.exposure.index
                         for r in site.rows):
                c.add(f"{here}: no attachment at {seg.name} {svc.exposure.index}")
        for fwd in svc.forwards:
            here = f"{where} forward {fwd.endpoint}"
            if fwd.via not in site.hosts:
                c.add(f"{here}: via {fwd.via} is no host")
            elif not any(a.segment == fwd.segment for a in host_addresses(addresses, fwd.via)):
                c.add(f"{here}: {fwd.via} holds no address on {fwd.segment}")
            elif fwd.via in providers and site.hosts[fwd.via].kind != "appliance":
                c.add(f"{here}: {fwd.via} provides the service itself; a forward crosses hosts")
            elif fwd.via in providers and fwd.segment not in endpoint_segments(
                    addresses, next(e for e in svc.endpoints if e.name == fwd.endpoint),
                    fwd.via):
                # The appliance's own port remap lands on its own address there.
                c.add(f"{here}: {fwd.via} provides {fwd.endpoint} on no address on "
                      f"{fwd.segment}")
            if fwd.entries and fwd.via in site.hosts:
                if site.hosts[fwd.via].kind != "appliance":
                    c.add(f"{here}: only an appliance takes a forward on several segments, each "
                          f"on its interface; {fwd.via} is no appliance")
                for seg in fwd.entries if site.hosts[fwd.via].kind == "appliance" else ():
                    if not any(a.segment == seg for a in host_addresses(addresses, fwd.via)):
                        c.add(f"{here}: {fwd.via} holds no address on {seg}")
            for source in fwd.sources:
                check_ref(c, site, source, f"{here} from")
        mesh = svc.params.get("provider") if svc.type == "mesh-peer" else None
        if mesh is not None and site.info.providers.get(mesh, {}).get("type") != "mesh":
            c.add(f"{where}: provider {mesh} is no provider of type mesh in site.yml")
        if svc.type == "mesh-peer":  # home-fix-b: the routed segments are segments
            for seg in svc.params.get("routes") or ():
                if seg not in site.segments:
                    c.add(f"{where}: routes {seg} is no segment")
        if svc.monitoring is not None:
            here = f"{where} monitoring"
            ep = next((e for e in svc.endpoints if e.name == svc.monitoring.endpoint), None)
            if ep is None or ep.ports is None or ep.ports.first != ep.ports.last:
                c.add(f"{here}: endpoint {svc.monitoring.endpoint} is no one-port endpoint "
                      "of the service")
                continue
            via = scrape_via(svc, ep)
            unknown = [s for s in via if s not in site.segments]
            if unknown:
                c.add(f"{here}: via names no segment {', '.join(unknown)}")
                continue
            for host in providers:
                own = {a.segment for a in host_addresses(addresses, host)}
                if not (own & set(via) if via else len(own) == 1):
                    c.add(f"{here}: provider {host} holds no address on "
                          f"{', '.join(via) if via else 'exactly one segment'}; say via")


def check_forwards(c: Check, site: Site, addresses: list) -> None:
    """A forward's port on its via host's address is free: no endpoint the via host
    provides on that segment, no other forward, takes the same protocol and port."""
    taken: dict[tuple[str, str, str, int], str] = {}
    for svc in site.services.values():
        for fwd in svc.forwards:
            if fwd.via not in site.hosts:
                continue  # refused by validate_services
            ep = next(e for e in svc.endpoints if e.name == fwd.endpoint)
            here = f"service {svc.name} forward {fwd.endpoint}"
            # A limit no rule can state must not read as one: the rules are IPv4.
            for source in fwd.sources:
                known = source.name in {"segment": site.segments, "foreign": site.foreign,
                                        "group": site.groups}[source.kind]
                if known and not any(s.network.version == 4
                                     for s in ref_sources(site, source)):
                    c.add(f"{here}: from {source.name} holds no IPv4 prefix")
            for segment in (fwd.segment, *fwd.entries):
                for other in site.services.values():
                    if fwd.via not in query_providers(site, other.name):
                        continue
                    for oep in other.endpoints:
                        if (oep.proto == ep.proto and oep.ports is not None
                                and oep.ports.first <= fwd.port <= oep.ports.last
                                and segment in endpoint_segments(addresses, oep, fwd.via)):
                            c.add(f"{here}: port {fwd.port}/{ep.proto} on {fwd.via} {segment} "
                                  f"is {other.name}'s endpoint {oep.name} there")
                key = (fwd.via, segment, ep.proto, fwd.port)
                first = taken.setdefault(key, f"{svc.name} forward {fwd.endpoint}")
                if first != f"{svc.name} forward {fwd.endpoint}":
                    c.add(f"{here}: port {fwd.port}/{ep.proto} on {fwd.via} {segment} is taken "
                          f"by {first}")


def validate_dhcp(c: Check, site: Site, addresses: list) -> None:
    """Who serves each pool: exactly one DHCP provider on a segment with a
    pool, none on one without, at most one boot provider and only where
    there is a pool."""
    for seg in site.segments.values():
        where = f"segment {seg.name}"
        servers = serving(site, addresses, seg.name, lambda t: t.leases)
        boot = serving(site, addresses, seg.name, lambda t: bool(t.boot_files))
        if seg.dhcp and len(servers) != 1:
            c.add(f"{where}: has a pool, but {len(servers)} DHCP provider(s) have an endpoint "
                  "on it; it needs one")
        if not seg.dhcp and servers:
            c.add(f"{where}: no pool, yet service {servers[0][0]} serves DHCP on it")
        if seg.pool is not None:
            # home-fix-a: a device leases the range; the product reserves nothing on it, so
            # no modelled address may lie inside.
            provider, first, last = seg.pool
            device = site.hosts.get(provider)
            if device is None or device.kind != "device":
                c.add(f"{where} pool: provider {provider} is no host of kind device; a model "
                      "host that leases is a dhcp service")
            for rec in addresses:
                if rec.segment == seg.name and first <= rec.index <= last:
                    c.add(f"{where} pool: {rec.owner}'s attachment {rec.index} lies in the "
                          f"range {first}-{last} that {provider} leases")
        if boot and not seg.dhcp:
            c.add(f"{where}: no pool, yet service {boot[0][0]} boots clients on it")
        if len(boot) > 1:
            c.add(f"{where}: {len(boot)} boot providers; a pool hands out one next server")
    for svc in site.services.values():
        stype = site.catalogue.service_types.get(svc.type)
        if stype is None or not (stype.leases or stype.boot_files):
            continue
        for ep in svc.endpoints:
            if not ep.segments:
                c.add(f"service {svc.name} endpoint {ep.name}: a {svc.type} endpoint names "
                      "its segments")


