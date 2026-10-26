"""Queries over a loaded site. Pure functions: a site in, plain records out.

Every function takes the Site first and names hosts, services, segments and
classes by name. An unknown name raises ModelError; a loaded site has no
other problems left to find.
"""

from __future__ import annotations

from dataclasses import dataclass

from .addressing import hex_octet_address6, pool_ranges
from .entities import BMC_PORT, Catalogue, Endpoint, Host, Service, Site
from .errors import ModelError
from .resolve import Address, Name, host_addresses, site_addresses, site_names
from .sources import ref_sources


@dataclass(frozen=True)
class ScrapeTarget:
    service: str
    job: str  # the exporter, what the scraper groups targets by
    host: str
    segment: str
    address: str
    port: int
    path: str


@dataclass(frozen=True)
class Mount:
    """A share as a client of a class mounts it."""
    share: str
    server: str  # the provider's name on the service's segment
    export: str
    path: str
    sec: str
    options: tuple[str, ...]


@dataclass(frozen=True)
class Export:
    """A share as its server exports it."""
    share: str
    path: str
    clients: tuple[str, ...]  # networks
    sec: str
    dataset: str | None


def _host(site: Site, host: str) -> Host:
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    return site.hosts[host]


def _service(site: Site, service: str) -> Service:
    if service not in site.services:
        raise ModelError([f"no service {service} in site {site.info.name}"])
    return site.services[service]


def _segment(site: Site, segment: str) -> None:
    if segment not in site.segments:
        raise ModelError([f"no segment {segment} in site {site.info.name}"])


def expand_classes(catalogue: Catalogue, classes: tuple[str, ...] | list[str]) -> frozenset[str]:
    """The classes and every class they imply, transitively."""
    out: set[str] = set()
    todo = list(classes)
    while todo:
        cls = todo.pop()
        if cls in out:
            continue
        out.add(cls)
        spec = catalogue.classes.get(cls)
        todo.extend(spec.implies if spec else ())
    return frozenset(out)


def classes_of(site: Site, host: str) -> frozenset[str]:
    return expand_classes(site.catalogue, _host(site, host).classes)


def profiles(site: Site, host: str) -> tuple[str, ...]:
    """The profiles of every class the host has, implied ones included, sorted."""
    names = {p for cls in classes_of(site, host) if cls in site.catalogue.classes
             for p in site.catalogue.classes[cls].profiles}
    return tuple(sorted(names))


def hosts_with_class(site: Site, cls: str) -> list[str]:
    return sorted(h.name for h in site.hosts.values()
                  if cls in expand_classes(site.catalogue, h.classes))


def segments_with_role(site: Site, role: str) -> list[str]:
    return [s.name for s in site.segments.values() if role in s.roles]


def addresses(site: Site, host: str) -> list[Address]:
    """Every attachment the host holds, its BMC's and retired ones included,
    in segment order then index."""
    _host(site, host)
    return [a for a in site_addresses(site) if a.owner == host]


def address(site: Site, host: str, segment: str, port: str | None = None,
            family: int = 4, cidr: bool = False) -> str:
    """The host's one address on the segment; the BMC's only when port is
    `bmc`. Fails when none or several match: then name the port."""
    _host(site, host)
    _segment(site, segment)
    hits = [a for a in site_addresses(site)
            if a.owner == host and a.segment == segment and not a.retired
            and (port is None or a.port == port) and (port == BMC_PORT or a.port != BMC_PORT)]
    if len(hits) != 1:
        raise ModelError([f"{host} on {segment}: {len(hits)} attachment(s) match"
                          f"{f' port {port}' if port else ''}"])
    rec = hits[0]
    value = (rec.cidr if cidr else rec.address) if family == 4 else (
        rec.cidr6 if cidr else rec.address6)
    if value is None:
        raise ModelError([f"{host} on {segment}: no IPv{family} address"])
    return value


def names(site: Site, host: str) -> list[Name]:
    """Every name that resolves to the host or its BMC, sorted by fqdn."""
    _host(site, host)
    return [n for n in site_names(site) if n.owner == host]


def containers(site: Site, parent: str) -> list[Host]:
    """The guests (containers and VMs) placed on a host, by vmid."""
    _host(site, parent)
    guests = [h for h in site.hosts.values() if h.placement and h.placement.parent == parent]
    return sorted(guests, key=lambda h: h.placement.vmid)


def providers(site: Site, service: str) -> list[str]:
    svc = _service(site, service)
    if svc.provider_host is not None:
        return [svc.provider_host]
    return hosts_with_class(site, svc.provider_class)


def services_on(site: Site, host: str) -> list[str]:
    _host(site, host)
    return sorted(s for s in site.services if host in providers(site, s))


def endpoints(site: Site, service: str) -> tuple[Endpoint, ...]:
    return _service(site, service).endpoints


def gateway(site: Site, segment: str) -> tuple[str | None, str | None]:
    """The segment's gateway address and IPv6 address (None where it has none)."""
    _segment(site, segment)
    seg = site.segments[segment]
    if seg.gateway is None:
        return None, None
    v4 = seg.network.network_address + seg.gateway
    v6 = hex_octet_address6(v4, seg.network6, f"gateway of {segment}") if seg.network6 else None
    return str(v4), str(v6) if v6 else None


def dhcp_pool(site: Site, segment: str) -> list[tuple[str, str]]:
    """The leased segment's pool: every index but the gateway and the rows the
    DHCP server holds no reservation for. A reserved row stays inside, since
    the server never hands a reserved address to another client."""
    _segment(site, segment)
    seg = site.segments[segment]
    if not seg.dhcp:
        raise ModelError([f"segment {segment}: not leased (dhcp: false)"])
    gaps = {seg.gateway} if seg.gateway is not None else set()
    gaps |= {a.index for a in site_addresses(site) if a.segment == segment and not a.lease}
    return pool_ranges(seg.network, gaps)


def scrape_via(svc: Service, ep: Endpoint) -> tuple[str, ...]:
    """The segments a scraper reaches the service's providers on, in order."""
    if svc.monitoring and svc.monitoring.via:
        return svc.monitoring.via
    return (ep.segment,) if ep.segment else ()


def scrape_targets(site: Site) -> list[ScrapeTarget]:
    """One target per provider of every service with a monitoring block: the
    provider's address on the first `via` segment it holds one on."""
    out = []
    for svc in site.services.values():
        if svc.monitoring is None:
            continue
        ep = next(e for e in svc.endpoints if e.name == svc.monitoring.endpoint)
        via = scrape_via(svc, ep)
        for host in providers(site, svc.name):
            own = host_addresses(site_addresses(site), host)
            rec = next(a for seg in via for a in own if a.segment == seg)
            out.append(ScrapeTarget(svc.name, svc.monitoring.exporter, host, rec.segment,
                                    rec.address, ep.port, svc.monitoring.path))
    return sorted(out, key=lambda t: (t.job, t.service, t.host))


def _share_server(site: Site, service: str) -> tuple[str, str]:
    """(host, name clients mount from): the provider's name on the segment of
    the service's first endpoint, or its address there on a segment without names."""
    svc = site.services[service]
    host, segment = svc.provider_host, svc.endpoints[0].segment
    zone = site.segments[segment].zone
    if zone is None:
        return host, address(site, host, segment)
    return host, f"{host}.{zone}.{site.info.base_domain}"


def shares_for_class(site: Site, cls: str) -> list[Mount]:
    """The shares a host of the class mounts: those naming the class or one it implies."""
    if cls not in site.catalogue.classes:
        raise ModelError([f"class {cls} is not in the catalogue"])
    have = expand_classes(site.catalogue, (cls,))
    out = []
    for share in site.storage.shares.values():
        if have & set(share.classes):
            _, server = _share_server(site, share.service)
            out.append(Mount(share.name, server, share.export, share.mount_path, share.sec,
                             share.options))
    return sorted(out, key=lambda m: m.path)


def exports_on(site: Site, host: str) -> list[Export]:
    """The shares the host serves, each with its clients as networks."""
    _host(site, host)
    out = []
    for share in site.storage.shares.values():
        if site.services[share.service].provider_host != host:
            continue
        nets = {s.network for s in ref_sources(site, share.clients)}
        clients = tuple(str(n) for n in sorted(nets, key=lambda n: (n.version, n)))
        out.append(Export(share.name, share.export, clients, share.sec, share.dataset))
    return sorted(out, key=lambda e: e.path)
