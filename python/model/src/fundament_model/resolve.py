"""Address and name resolution: the derivations the loader validates through.

Both functions collect problems instead of raising, so the loader can report
every one of them at once; the query layer raises them as a ModelError.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .addressing import hex_octet_address6, host_address, interface_address6
from .entities import BMC_PORT, Port, Site
from .errors import ModelError


@dataclass(frozen=True)
class Address:
    """One attachment resolved against the segment's binding."""
    owner: str
    kind: str
    segment: str
    index: int
    port: str | None
    label: str  # the DNS label: the owner, or <owner>-bmc for the BMC
    address: str
    address6: str | None
    cidr: str
    cidr6: str | None
    mac: str | None
    static: bool
    plain: bool
    retired: bool
    lease: bool  # the segment's DHCP server reserves it


@dataclass(frozen=True)
class Name:
    fqdn: str
    owner: str
    segment: str
    address: str
    address6: str | None


def effective_mac(ports: dict[str, Port], port: Port | None) -> str | None:
    """A port's MAC, or the MAC of the port it sits over (a bridge, a VLAN)."""
    seen: set[str] = set()
    while port is not None and port.name not in seen:
        if port.mac:
            return port.mac
        seen.add(port.name)
        port = ports.get(port.over) if port.over else None
    return None


def default_port(site: Site, segment: str) -> str | None:
    prefix = site.segments[segment].port
    return f"{prefix}0" if prefix else None


def resolve_addresses(site: Site) -> tuple[list[Address], list[str]]:
    problems: list[str] = []
    out: list[Address] = []
    pairs: dict[tuple[str, str, str | None], int] = {}
    for row in site.rows:
        where = f"attachments {row.segment} {row.index}"
        seg = site.segments.get(row.segment)
        if seg is None:
            problems.append(f"{where}: no such segment")
            continue
        host = site.hosts.get(row.owner)
        if host is None:
            problems.append(f"{where}: owner {row.owner} is no host of the site")
            continue
        ports = {p.name: p for p in host.ports} if host.ports is not None else None
        # An owner without a ports table (a device) has no port to name.
        port = row.port if row.port is not None or ports is None else default_port(
            site, row.segment)
        mac = None
        if row.port is not None and ports is None:
            problems.append(f"{where}: {row.owner} has no ports table, yet the row names "
                            f"port {row.port}")
            continue
        elif row.port is not None and row.port not in ports:
            problems.append(f"{where}: port {row.port} is not one of {row.owner}'s ports")
            continue
        elif row.mac is not None:
            if ports is not None:
                problems.append(f"{where}: a MAC lives on {row.owner}'s port, not on the row")
                continue
            mac = row.mac
        elif ports is not None and port in ports:
            mac = effective_mac(ports, ports[port])
        elif ports is not None and seg.dhcp and not row.static and not row.retired:
            # An unlisted default port is fine where nothing leases; on a
            # leased segment the MAC has to come from somewhere.
            problems.append(f"{where}: {row.owner} has no port {port}; name the port")
            continue
        key = (row.segment, row.owner, port)
        if key in pairs:
            problems.append(f"{where}: {row.owner}:{port} has a row on {row.segment} already "
                            f"(index {pairs[key]})")
            continue
        pairs[key] = row.index
        try:
            address = host_address(seg.network, row.index, where)
            address6 = None
            if seg.network6 is not None and row.ipv6 is not False:
                address6 = (interface_address6(seg.network6, row.ipv6, where)
                            if isinstance(row.ipv6, str)
                            else hex_octet_address6(address, seg.network6, where))
        except ValueError as exc:
            problems.append(str(exc))
            continue
        if seg.dhcp and mac is None and not row.static and not row.retired:
            problems.append(f"{where}: leased segment, but no MAC for {row.owner}: "
                            "name a port that has one")
            continue
        out.append(Address(
            owner=row.owner, kind=host.kind, segment=row.segment, index=row.index, port=port,
            label=f"{row.owner}-bmc" if port == BMC_PORT else row.owner,
            address=str(address), address6=str(address6) if address6 else None,
            cidr=f"{address}/{seg.network.prefixlen}",
            cidr6=f"{address6}/{seg.network6.prefixlen}" if address6 else None,
            mac=mac, static=row.static, plain=row.plain, retired=row.retired,
            # The gateway is the DHCP server itself and reserves nothing for itself.
            lease=(seg.dhcp and mac is not None and not row.retired
                   and row.index != seg.gateway),
        ))
    order = {name: n for n, name in enumerate(site.segments)}
    out.sort(key=lambda a: (order.get(a.segment, len(order)), a.index))
    return out, problems


def host_addresses(addresses: list[Address], host: str) -> list[Address]:
    """The addresses that are the host's own: not its BMC's, not retired."""
    return [a for a in addresses if a.owner == host and a.port != BMC_PORT and not a.retired]


def resolve_names(site: Site, addresses: list[Address]) -> tuple[list[Name], list[str]]:
    """Every name the site answers. An attachment on a segment with a zone is
    <label>.<zone>.<base>; `plain` adds <label>.<base>; a host's extra names
    are <name>.<base> at one of its attachments. A name written twice, case
    aside, fails naming both homes."""
    base = site.info.base_domain
    problems: list[str] = []
    homes: dict[str, str] = {}
    out: list[Name] = []

    def add(fqdn: str, rec: Address, source: str) -> None:
        other = homes.setdefault(fqdn.lower(), source)
        if other != source:
            problems.append(f"duplicate name {fqdn}: {other} and {source}")
            return
        out.append(Name(fqdn, rec.owner, rec.segment, rec.address, rec.address6))

    for rec in addresses:
        zone = site.segments[rec.segment].zone
        if rec.retired or zone is None:
            continue
        source = f"{rec.kind} {rec.owner} on {rec.segment}"
        add(f"{rec.label}.{zone}.{base}", rec, source)
        if rec.plain:
            add(f"{rec.label}.{base}", rec, source + " (plain)")

    for host in site.hosts.values():
        own = host_addresses(addresses, host.name)
        for extra in host.names:
            where = f"{host.kind} {host.name} name {extra.name}"
            if extra.at is None:
                hits = [a for a in own if site.segments[a.segment].dhcp]
            else:
                hits = [a for a in own if a.segment == extra.at]
            if len(hits) != 1:
                problems.append(f"{where}: {len(hits)} attachment(s) at "
                                f"{extra.at or 'a leased segment'}; say `at`")
                continue
            add(f"{extra.name}.{base}", hits[0], where)
    out.sort(key=lambda n: n.fqdn)
    return out, problems


def router(site: Site, addresses: list[Address], segment: str) -> Address | None:
    """The attachment at the segment's gateway index, when the site holds one."""
    gateway = site.segments[segment].gateway
    return next((a for a in addresses if a.segment == segment and a.index == gateway), None)


def _cached(site: Site, key: str, compute: Callable[[], list]) -> list:
    if key not in site.cache:
        site.cache[key] = compute()
    return site.cache[key]


def site_addresses(site: Site) -> list[Address]:
    """Every attachment of a loaded site, resolved once and kept on the site."""
    def compute() -> list[Address]:
        out, problems = resolve_addresses(site)
        if problems:
            raise ModelError(problems)
        return out
    return _cached(site, "addresses", compute)


def site_names(site: Site) -> list[Name]:
    def compute() -> list[Name]:
        out, problems = resolve_names(site, site_addresses(site))
        if problems:
            raise ModelError(problems)
        return out
    return _cached(site, "names", compute)
