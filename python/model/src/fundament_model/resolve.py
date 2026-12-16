"""Address and name resolution: the derivations the loader validates through.

Both resolvers collect problems instead of raising, so the loader can report
every one of them at once; `site_addresses` and `site_names` raise them as a
ModelError and keep the result on the site.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ._check import DOTTED
from .addressing import hex_octet_address6, host_address, interface_address6
from .entities import BMC_INTERFACE, Interface, Site, is_resolver
from .errors import ModelError


@dataclass(frozen=True)
class Address:
    """One attachment resolved against the segment's prefixes."""
    owner: str
    kind: str
    segment: str
    index: int
    interface: str | None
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
    retired: bool = False  # kept so nobody takes it; not answered
    public: bool = False  # also published as a public record
    vpn: bool = False  # the public name a VPN client dials
    suffix: str | None = None  # the extra suffix of the `dns` service it answers under


def effective_mac(interfaces: dict[str, Interface], iface: Interface | None) -> str | None:
    """An interface's MAC: its own, a vlan's parent's, a bridge's first port's."""
    seen: set[str] = set()
    while iface is not None and iface.name not in seen:
        if iface.mac:
            return iface.mac
        seen.add(iface.name)
        if iface.type == "vlan" and iface.parent:
            iface = interfaces.get(iface.parent)
        elif iface.type == "bridge":
            iface = next((i for i in interfaces.values() if i.bridge == iface.name), None)
        else:
            iface = None
    return None


def default_interface(site: Site, segment: str) -> str | None:
    prefix = site.segments[segment].interface_prefix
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
        table = {i.name: i for i in host.interfaces} if host.interfaces is not None else None
        # An owner without an interfaces table (a device) has no interface to name.
        name = row.interface if row.interface is not None or table is None else (
            default_interface(site, row.segment))
        mac = None
        if row.interface is not None and table is None:
            problems.append(f"{where}: {row.owner} has no interfaces table, yet the row names "
                            f"interface {row.interface}")
            continue
        elif row.interface is not None and row.interface not in table:
            problems.append(f"{where}: interface {row.interface} is not one of "
                            f"{row.owner}'s interfaces")
            continue
        elif row.mac is not None:
            if table is not None:
                problems.append(f"{where}: a MAC lives on {row.owner}'s interface, "
                                "not on the row")
                continue
            mac = row.mac
        elif table is not None and name in table:
            mac = effective_mac(table, table[name])
        elif table is not None and seg.dhcp and not row.static and not row.retired:
            # An unlisted default interface is fine where nothing leases; on a
            # leased segment the MAC has to come from somewhere.
            problems.append(f"{where}: {row.owner} has no interface {name}; name the interface")
            continue
        key = (row.segment, row.owner, name)
        if key in pairs:
            problems.append(f"{where}: {row.owner}:{name} has a row on {row.segment} already "
                            f"(index {pairs[key]})")
            continue
        pairs[key] = row.index
        try:
            address = host_address(seg.prefix, row.index, where)
            address6 = None
            if seg.prefix6 is not None and row.ipv6 is not False:
                address6 = (interface_address6(seg.prefix6, row.ipv6, where)
                            if isinstance(row.ipv6, str)
                            else hex_octet_address6(address, seg.prefix6, where))
        except ValueError as exc:
            problems.append(str(exc))
            continue
        if seg.dhcp and mac is None and not row.static and not row.retired:
            problems.append(f"{where}: leased segment, but no MAC for {row.owner}: "
                            "name an interface that has one")
            continue
        out.append(Address(
            owner=row.owner, kind=host.kind, segment=row.segment, index=row.index,
            interface=name, label=f"{row.owner}-bmc" if name == BMC_INTERFACE else row.owner,
            address=str(address), address6=str(address6) if address6 else None,
            cidr=f"{address}/{seg.prefix.prefixlen}",
            cidr6=f"{address6}/{seg.prefix6.prefixlen}" if address6 else None,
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
    return [a for a in addresses if a.owner == host and a.interface != BMC_INTERFACE
            and not a.retired]


def _suffixes(site: Site) -> list[str]:
    """The extra answer suffixes of every `dns` service that has a provider."""
    out: list[str] = []
    for svc in site.services.values():
        if is_resolver(site, svc) and (svc.provider_host or svc.provider_class):
            out += [x for x in svc.params.get("suffixes", []) if x not in out]
    return out


def extra_fqdn(site: Site, extra: Any, rec: Address) -> str | None:
    """An extra name at its attachment: under the segment's zone where `zoned`, else under
    the base domain; None for a zoned name on a segment without a zone (home-fix-a2)."""
    zone = site.segments[rec.segment].zone
    if extra.zoned:
        return f"{extra.name}.{zone}.{site.info.base_domain}" if zone else None
    return f"{extra.name}.{site.info.base_domain}"


def resolve_names(site: Site, addresses: list[Address]) -> tuple[list[Name], list[str]]:
    """Every name the site answers. An attachment on a segment with a zone is
    <label>.<zone>.<base>; `plain` adds <label>.<base>; a host's extra names
    are <name>.<base> at one of its attachments, flagged when retired or
    public; a cloud VM's public names and its publications under them are left to public
    DNS. Each name also answers under every suffix of the `dns` service.
    A name written twice, case aside, fails naming both homes."""
    base = site.info.base_domain
    problems: list[str] = []
    homes: dict[str, str] = {}
    out: list[Name] = []

    def add(fqdn: str, rec: Address, source: str, retired: bool = False,
            public: bool = False, vpn: bool = False) -> None:
        other = homes.setdefault(fqdn.lower(), source)
        if other != source:
            problems.append(f"duplicate name {fqdn}: {other} and {source}")
            return
        out.append(Name(fqdn, rec.owner, rec.segment, rec.address, rec.address6, retired,
                        public, vpn))

    zoned: set[str] = set()  # every attachment name on a zoned segment
    fqdns: dict[str, str] = {}  # a label's first zoned name (the host's FQDN) -> the label
    for rec in addresses:
        zone = site.segments[rec.segment].zone
        if rec.retired or zone is None:
            continue
        source = f"{rec.kind} {rec.owner} on {rec.segment}"
        add(f"{rec.label}.{zone}.{base}", rec, source)
        zoned.add(f"{rec.label}.{zone}.{base}")
        if rec.label not in fqdns.values():
            fqdns[f"{rec.label}.{zone}.{base}"] = rec.label
        if rec.plain:
            add(f"{rec.label}.{base}", rec, source + " (plain)")

    if site.identity.realm is not None:
        from .people import realm_member  # the identity queries import this module
        from .query import realm_attachment, realm_name

        # A member's realm name resolves at the attachment the realm reaches it on, else at its
        # FQDN's, unless a row says it already.
        for host in site.hosts.values():
            if not realm_member(site, host.name):
                continue
            name = realm_name(site, host.name, addresses)
            rec = realm_attachment(site, host.name, addresses)
            if rec is None or site.segments[rec.segment].zone is None:
                rec = next((a for a in host_addresses(addresses, host.name)
                            if site.segments[a.segment].zone is not None), None)
            if name is not None and rec is not None and name not in homes:
                add(name, rec, f"{rec.kind} {host.name} (realm)")

    for host in site.hosts.values():
        own = host_addresses(addresses, host.name)
        for extra in host.names:
            where = f"{host.kind} {host.name} name {extra.name}"
            if extra.public and host.kind == "cloud_vm":
                # The provider's address, no attachment of the site; the record is
                # dynamic (`edge.public_records`), written by the driver's play, answered by
                # no resolver of the site.
                if extra.at is not None or extra.zoned:
                    problems.append(f"{where}: a public name of a cloud VM is the provider's "
                                    "address; it sits at no attachment and in no zone")
                continue
            if extra.at is None:
                hits = [a for a in own if site.segments[a.segment].dhcp]
            else:
                hits = [a for a in own if a.segment == extra.at]
            if len(hits) != 1:
                problems.append(f"{where}: {len(hits)} attachment(s) at "
                                f"{extra.at or 'a leased segment'}; say `at`")
                continue
            if extra.public and site.segments[hits[0].segment].role != "public":
                problems.append(f"{where}: a public name sits at a segment with role public")
                continue
            fqdn = extra_fqdn(site, extra, hits[0])
            if fqdn is None:
                problems.append(f"{where}: zoned, but segment {hits[0].segment} has no zone")
                continue
            add(fqdn, hits[0], where, extra.retired, extra.public, extra.vpn)
    for svc in site.services.values():
        for pub in svc.publish:
            host = svc.provider_host if pub.via == "self" else (
                site.services[pub.via].provider_host if pub.via in site.services else None)
            own = host_addresses(addresses, host) if host else []
            if not own:
                continue  # the edge check names the publication
            # A cloud VM's live public name is answered by public DNS (the dynamic record),
            # so a publication under it at the VM derives no site name either; `listen`
            # binds the publication to a segment and keeps its name.
            public = {e.name for e in site.hosts[host].names if e.public and not e.retired
                      } if site.hosts[host].kind == "cloud_vm" and pub.listen is None else set()
            for name in (*pub.names, *pub.aliases):
                if name in public:
                    continue
                fqdn = f"{name}.{base}"
                # cli-iface: the proxy serves its own name, so a publication at a `path`
                # under a name the serving host already holds at this address is admitted;
                # without a path, or as an alias, the name is taken and refused as any.
                held = next((n for n in out if n.fqdn.lower() == fqdn.lower()), None)
                if (pub.path is not None and name in pub.names and held is not None
                        and held.owner == host and held.address == own[0].address):
                    continue
                add(fqdn, own[0], f"service {svc.name} publication {name}")
        if svc.type == "reverse-proxy" and svc.provider_host is not None:
            own = host_addresses(addresses, svc.provider_host)
            for name in svc.params.get("redirects", {}):
                if own and isinstance(name, str) and DOTTED.fullmatch(name):
                    add(f"{name}.{base}", own[0], f"service {svc.name} redirect {name}")
    # Under a suffix a host's FQDN is its label alone (`<host>.<suffix>`, not
    # `<host>.<zone>.<suffix>`); its names on further zoned segments derive nothing there.
    # home-fix-a2: every other name under the base is its first label too (`nas.home.<base>`
    # answers as `nas.<suffix>`). Two names that meet under a suffix at one owner and address
    # are one; at two, the suffix cannot answer.
    for suffix in _suffixes(site):
        short: dict[str, Name] = {}
        for name in list(out):
            if name.suffix is not None or name.retired or not name.fqdn.endswith("." + base):
                continue
            if name.fqdn in zoned and name.fqdn not in fqdns:
                continue  # the label's FQDN is on another segment
            fqdn = f"{name.fqdn.split('.')[0]}.{suffix}"
            other = short.get(fqdn.lower())
            if other is not None:
                if (other.owner, other.address) != (name.owner, name.address):
                    problems.append(f"duplicate name {fqdn}: {other.fqdn} and {name.fqdn} both "
                                    f"answer under suffix {suffix}")
                continue
            short[fqdn.lower()] = Name(fqdn, name.owner, name.segment, name.address,
                                      name.address6, suffix=suffix)
        out += short.values()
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
