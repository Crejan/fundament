"""Queries over a loaded site. Pure functions: a site in, plain records out.

Every function takes the Site first and names hosts, services, segments and
classes by name. An unknown name raises ModelError; a loaded site has no
other problems left to find.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from .addressing import hex_octet_address6, pool_ranges
from .entities import (
    BMC_INTERFACE,
    KERBEROS_SEC,
    TUNNEL_ROLES,
    Catalogue,
    Endpoint,
    Host,
    OsDefinition,
    Receiver,
    Service,
    ServiceType,
    Share,
    Site,
)
from .errors import ModelError
from .memo import per_site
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
    # Labels on every target: `instance` is the model host name (never an address),
    # `placement` the parent of a guest, `classes` the host's classes, implied included,
    # sorted: the inventory's `fundament_classes`.
    instance: str = ""
    placement: str | None = None
    classes: tuple[str, ...] = ()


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
    clients: tuple[str, ...]  # prefixes
    sec: str
    dataset: str | None


def require_host(site: Site, host: str) -> Host:
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    return site.hosts[host]


def require_service(site: Site, service: str) -> Service:
    if service not in site.services:
        raise ModelError([f"no service {service} in site {site.info.name}"])
    return site.services[service]


def require_segment(site: Site, segment: str) -> None:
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
    return expand_classes(site.catalogue, require_host(site, host).classes)


def os_of(site: Site, host: str) -> OsDefinition | None:
    """The host's definition: its file's `os`, on a managed host without one the site's
    `default_os` (`Host.os` holds the resolved key). Nothing else derives it, an image follows
    it."""
    return site.catalogue.os_definitions.get(require_host(site, host).os or "")


def os_like(site: Site, host: str) -> str | None:
    """The product family whose rows and mappings the host's family takes: its `like`, else
    the family itself. Model-side only; on the host the facts stay the truth."""
    definition = os_of(site, host)
    if definition is None:
        return None
    return site.catalogue.os_families[definition.family].like or definition.family


def os_stated(host: Host) -> str:
    """The host's OS as a refusal names it: where it is the site's default, said so."""
    return f"os {host.os}" + (" (site.yml default_os)" if host.os_defaulted else "")


def os_unknown(catalogue: Catalogue, key: str, where: str) -> str:
    """The refusal of a key in neither table, for a host and an image alike."""
    return (f"{where}: os {key} is no definition (there are "
            f"{', '.join(sorted(catalogue.os_definitions))}); a site may add one in "
            "catalogue/os.yml")


def hosts_with_class(site: Site, cls: str) -> list[str]:
    """The hosts with the class, implied classes followed; a parked host takes part in
    no derived set (provider, access rule, grant)."""
    return sorted(h.name for h in site.hosts.values()
                  if not h.parked and cls in expand_classes(site.catalogue, h.classes))


def carries_guests(site: Site, host: str) -> bool:
    return any(h.placement and h.placement.parent == host for h in site.hosts.values())


def hypervisor(site: Site, host: str) -> bool:
    """A host that carries guests or has a class that may: never in a reboot tier."""
    cat = site.catalogue
    return carries_guests(site, host) or any(
        cat.classes[c].guests for c in expand_classes(cat, site.hosts[host].classes)
        if c in cat.classes)


def segments_with_role(site: Site, role: str) -> list[str]:
    return [s.name for s in site.segments.values() if s.role == role]


def addresses(site: Site, host: str) -> list[Address]:
    """Every attachment the host holds, its BMC's and retired ones included,
    in segment order then index."""
    require_host(site, host)
    return [a for a in site_addresses(site) if a.owner == host]


def address(site: Site, host: str, segment: str, interface: str | None = None,
            family: int = 4, cidr: bool = False) -> str:
    """The host's one address on the segment; the BMC's only when interface
    is `bmc`. Fails when none or several match: then name the interface."""
    require_host(site, host)
    require_segment(site, segment)
    hits = [a for a in site_addresses(site)
            if a.owner == host and a.segment == segment and not a.retired
            and (interface is None or a.interface == interface)
            and (interface == BMC_INTERFACE or a.interface != BMC_INTERFACE)]
    if len(hits) != 1:
        raise ModelError([f"{host} on {segment}: {len(hits)} attachment(s) match"
                          f"{f' interface {interface}' if interface else ''}"])
    rec = hits[0]
    value = (rec.cidr if cidr else rec.address) if family == 4 else (
        rec.cidr6 if cidr else rec.address6)
    if value is None:
        raise ModelError([f"{host} on {segment}: no IPv{family} address"])
    return value


def name_on(site: Site, host: str, segment: str) -> str | None:
    """The host's name on a segment, `<host>.<zone>.<base domain>`; None where the segment
    has no zone. The one formatter of a host's segment name outside the resolver."""
    zone = site.segments[segment].zone
    return f"{host}.{zone}.{site.info.base_domain}" if zone else None


CLOUD_HUB = "cloud-hub"


def hub_tunnel_attachment(site: Site, host: str) -> Address | None:
    """The host's own attachment on a WireGuard interface that sits on a tunnel segment, the
    admin VPN's before the node pool's: the address a tunnel hub's management is reached on."""
    wireguard = {i.name for i in require_host(site, host).interfaces or ()
                 if i.type == "wireguard"}
    own = host_addresses(site_addresses(site), host)
    return next((a for role in TUNNEL_ROLES for a in own
                 if site.segments[a.segment].role == role and a.interface in wireguard), None)


def fqdn_attachment(site: Site, host: str) -> Address | None:
    """The attachment the host's FQDN names: its own first one (not the BMC's, not retired),
    in the site's segment order, on a segment with a zone (design note base-roles 1.3)."""
    require_host(site, host)
    return next((a for a in host_addresses(site_addresses(site), host)
                 if site.segments[a.segment].zone is not None), None)


def names_attachment(site: Site, host: str) -> Address | None:
    """The attachment a node's names map to (`bindings.hosts_address`), and so the network
    Proxmox detects as its `local_network`: on its cluster's link segment, else its FQDN's."""
    cluster = next((c for c in site.virt.clusters.values() if host in c.members), None)
    if cluster is None:
        return fqdn_attachment(site, host)
    return next((a for a in host_addresses(site_addresses(site), host)
                 if a.segment == cluster.link), None)


def fqdn(site: Site, host: str) -> str | None:
    """The host's FQDN: its label on `fqdn_attachment`, the same string the resolver
    answers (`names`); None where no attachment is on a zoned segment."""
    rec = fqdn_attachment(site, host)
    if rec is None:
        return None
    return f"{rec.label}.{site.segments[rec.segment].zone}.{site.info.base_domain}"


def realm_attachment(site: Site, host: str,
                     addresses: list[Address] | None = None) -> Address | None:
    """The attachment the realm reaches the host on: its own first one on a segment
    of a directory service's endpoints, in the service's order; else its first on a zoned
    segment (its FQDN's). `addresses`: the resolver's, while the site still loads."""
    require_host(site, host)
    own = host_addresses(site_addresses(site) if addresses is None else addresses, host)
    cat = site.catalogue
    for svc in site.services.values():
        stype = cat.service_types.get(svc.type)
        if stype is None or not stype.directory or not providers(site, svc.name):
            continue
        for ep in svc.endpoints:
            for segment in ep.segments:
                rec = next((a for a in own if a.segment == segment), None)
                if rec is not None:
                    return rec
    return next((a for a in own if site.segments[a.segment].zone is not None), None)


def realm_name(site: Site, host: str, addresses: list[Address] | None = None) -> str | None:
    """The host's name in the realm, what a principal, a join, a member's hostname and a TLS
    name of the directory say: the host's `realm.name` where it states one; else
    its name on `realm_attachment`, the base-domain name of a `plain` row, the zone's name
    otherwise; `<host>.<domain>` under the realm's `domain` where that segment has no zone;
    None without one."""
    h = require_host(site, host)
    if h.realm_name is not None:
        return h.realm_name
    rec = realm_attachment(site, host, addresses)
    zone = site.segments[rec.segment].zone if rec is not None else None
    if zone is not None:
        return (f"{rec.label}.{site.info.base_domain}" if rec.plain
                else f"{rec.label}.{zone}.{site.info.base_domain}")
    realm = site.identity.realm
    return f"{host}.{realm.domain}" if realm is not None and realm.domain is not None else None


def live_names(site: Site) -> list[Name]:
    """Every name a resolver answers: the site's names less the retired ones, one row per
    FQDN. The product's resolver renderer and the `site_names` binding read
    this and nothing else."""
    seen: set[str] = set()
    out = []
    for name in site_names(site):
        if name.retired or name.fqdn in seen:
            continue
        seen.add(name.fqdn)
        out.append(name)
    return out


def names(site: Site, host: str) -> list[Name]:
    """Every name that resolves to the host or its BMC, sorted by fqdn."""
    require_host(site, host)
    return [n for n in site_names(site) if n.owner == host]


def public_names(site: Site, host: str) -> list[str]:
    """The names the host answers on in public, what a VPN client checks the server's
    certificate against; the first is the one a client dials: the one the model marks `vpn`,
    which a host with more than one has to (vpn.check_vpn). A cloud VM's are its own rows,
    <name>.<base domain>: the provider's address is no attachment of the site, so the resolver's
    names never hold them, and public DNS answers them with a dynamic record
    (edge.public_records)."""
    h = require_host(site, host)
    if h.kind == "cloud_vm":
        found = [n for n in h.names if n.public and not n.retired]
        return [f"{n.name}.{site.info.base_domain}" for n in sorted(found, key=lambda n: not n.vpn)]
    held = [n for n in names(site, host) if n.public and not n.retired]
    return [n.fqdn for n in sorted(held, key=lambda n: not n.vpn)]


def containers(site: Site, parent: str) -> list[Host]:
    """The guests (containers and VMs) placed on a host, by vmid."""
    require_host(site, parent)
    guests = [h for h in site.hosts.values() if h.placement and h.placement.parent == parent]
    return sorted(guests, key=lambda h: h.placement.vmid)


def alert_receiver(site: Site, kind: str) -> Receiver | None:
    """The receiver of the kind the alerting provider sends through: the first declared."""
    return next((r for r in site.observability.receivers.values() if r.kind == kind), None)


@per_site
def providers(site: Site, service: str) -> list[str]:
    svc = require_service(site, service)
    if svc.provider_host is not None:
        return [svc.provider_host]
    return hosts_with_class(site, svc.provider_class)


def _backend_bridge(site: Site, host: str, cls: str) -> Address | None:
    """The host's address on a bridge interface on a segment of role backend, where it carries
    class `cls`; None for any other host."""
    h = require_host(site, host)
    if cls not in expand_classes(site.catalogue, h.classes):
        return None
    bridges = {i.name for i in h.interfaces or () if i.type == "bridge"}
    return next((a for a in host_addresses(site_addresses(site), host)
                 if a.interface in bridges and site.segments[a.segment].role == "backend"), None)


def incus_bridge(site: Site, host: str) -> Address | None:
    """The managed bridge of an Incus host (class `incus-host`): its address on a bridge
    interface on a segment of role backend, where Incus' own dnsmasq serves the guests DHCP and
    DNS. None for any other host."""
    return _backend_bridge(site, host, "incus-host")


def hub_guest_bridge(site: Site, host: str) -> Address | None:
    """The bridge of the guests of a cloud hub that is a Proxmox node (classes `cloud-hub` and
    `hypervisor`): its address on a bridge interface on a segment of role backend, static, with
    no DHCP server behind it. None for any other host."""
    h = require_host(site, host)
    if "hypervisor" not in expand_classes(site.catalogue, h.classes):
        return None
    return _backend_bridge(site, host, "cloud-hub")


def services_on(site: Site, host: str) -> list[str]:
    require_host(site, host)
    return sorted(s for s in site.services if host in providers(site, s))


def _desktops(site: Site) -> list[str]:
    """The providers of a `dcv` service, minus the hosts of a booking estate's node class,
    whose DCV is baked for booked nodes and has a licence of its own."""
    node_classes = {e.node_class for e in site.cloud.estates.values()}
    hosts: list[str] = []
    for svc in site.services.values():
        if svc.type != "dcv":
            continue
        hosts += [h for h in providers(site, svc.name)
                  if h not in hosts and not node_classes & set(require_host(site, h).classes)]
    return hosts


def place_seats(site: Site) -> list[str]:
    """The hosts place offers as seats, none without a place."""
    if not any(s.type == "place" and providers(site, s.name) for s in site.services.values()):
        return []
    return _desktops(site)


def seat_manager_seats(site: Site) -> list[str] | None:
    """The hosts the seat manager offers as seats, none without a seat manager: the desktops
    that sit on one of its trusted segments, where it states any (its token verifier is
    called from there)."""
    manager = next((s for s in site.services.values()
                    if s.type == "seat-manager" and providers(site, s.name)), None)
    if manager is None:
        return None
    trusted = set(manager.params.get("trusted_segments") or [])
    addresses = site_addresses(site)
    return [h for h in _desktops(site)
            if not trusted or trusted & {a.segment for a in host_addresses(addresses, h)}]


def endpoints(site: Site, service: str) -> tuple[Endpoint, ...]:
    return require_service(site, service).endpoints


def endpoint_segments(addresses: list[Address], ep: Endpoint, host: str) -> list[str]:
    """The segments an endpoint is on at one provider: its own list, or every
    segment the provider holds an address on."""
    if ep.segments:
        return list(ep.segments)
    return list(dict.fromkeys(a.segment for a in host_addresses(addresses, host)))


def serving(site: Site, addresses: list[Address], segment: str,
            kind: Callable[[ServiceType], bool]) -> list[tuple[str, Address]]:
    """(service, provider address) of every provider of a service whose type
    `kind` accepts and that has an endpoint on the segment."""
    out = []
    for svc in site.services.values():
        stype = site.catalogue.service_types.get(svc.type)
        if stype is None or not kind(stype):
            continue
        for host in providers(site, svc.name):
            if any(segment in endpoint_segments(addresses, ep, host) for ep in svc.endpoints):
                out += [(svc.name, a) for a in host_addresses(addresses, host)
                        if a.segment == segment]
    return out


def gateway(site: Site, segment: str) -> tuple[str | None, str | None]:
    """The segment's gateway address and IPv6 address (None where it has none). A declared
    `gateway6` is the IPv6 one, a link-local one reached on the attachment's own
    interface; else the hex-octet address of the gateway index."""
    require_segment(site, segment)
    seg = site.segments[segment]
    if seg.gateway is None:
        return None, seg.gateway6
    v4 = seg.prefix.network_address + seg.gateway
    if seg.gateway6 is not None:
        return str(v4), seg.gateway6
    v6 = hex_octet_address6(v4, seg.prefix6, f"gateway of {segment}") if seg.prefix6 else None
    return str(v4), str(v6) if v6 else None


def device_pool(site: Site, segment: str) -> tuple[str, str, str] | None:
    """(provider, first address, last address) of the range a device leases on
    the segment; None where none does."""
    require_segment(site, segment)
    seg = site.segments[segment]
    if seg.pool is None:
        return None
    provider, first, last = seg.pool
    return provider, str(seg.prefix.network_address + first), str(seg.prefix.network_address + last)


def dhcp_pool(site: Site, segment: str) -> list[tuple[str, str]]:
    """The segment's pool: every index but the gateway, the rows the DHCP server
    holds no reservation for, and the static ones, whose reservation lies outside
    the pool. A leasing row's reservation stays inside, since the server never
    hands a reserved address to another client."""
    require_segment(site, segment)
    seg = site.segments[segment]
    if not seg.dhcp:
        raise ModelError([f"segment {segment}: has no pool (dhcp: false)"])
    gaps = {seg.gateway} if seg.gateway is not None else set()
    gaps |= {a.index for a in site_addresses(site) if a.segment == segment
              and (a.static or not a.lease)}
    return pool_ranges(seg.prefix, gaps)


def scrape_via(svc: Service, ep: Endpoint) -> tuple[str, ...]:
    """The segments a scraper reaches the service's providers on, in order;
    empty: the provider's only segment."""
    if svc.monitoring and svc.monitoring.via:
        return svc.monitoring.via
    return ep.segments


def scrape_targets(site: Site) -> list[ScrapeTarget]:
    """One target per provider of every service with a monitoring block: the
    provider's address on the first `via` segment it holds one on."""
    out = []
    for svc in site.services.values():
        if svc.monitoring is None:
            continue
        ep = next(e for e in svc.endpoints if e.name == svc.monitoring.endpoint)
        for host in providers(site, svc.name):
            own = host_addresses(site_addresses(site), host)
            via = scrape_via(svc, ep) or tuple(dict.fromkeys(a.segment for a in own))
            rec = next(a for seg in via for a in own if a.segment == seg)
            placed = site.hosts[host].placement
            out.append(ScrapeTarget(svc.name, svc.monitoring.exporter, host, rec.segment,
                                    rec.address, ep.ports.first, svc.monitoring.path, host,
                                    placed.parent if placed else None,
                                    tuple(sorted(classes_of(site, host)))))
    return sorted(out, key=lambda t: (t.job, t.service, t.host))


def share_server(site: Site, share: Share) -> str:
    """The name clients mount from: the provider's name on the segment of the service's first
    endpoint, or its address there on a segment without names; a Kerberos share's is the
    provider's realm name, since the client asks for the ticket of the name it mounts."""
    svc = site.services[share.service]
    host, segment = svc.provider_host, svc.endpoints[0].segments[0]
    if share.sec in KERBEROS_SEC and site.identity.realm is not None and (
            name := realm_name(site, host)) is not None:
        return name
    return name_on(site, host, segment) or address(site, host, segment)


def shares_for_class(site: Site, cls: str) -> list[Mount]:
    """The shares a host of the class mounts: those naming the class or one it implies."""
    if cls not in site.catalogue.classes:
        raise ModelError([f"class {cls} is not in the catalogue"])
    have = expand_classes(site.catalogue, (cls,))
    out = []
    for share in site.storage.shares.values():
        if have & set(share.classes):
            out.append(Mount(share.name, share_server(site, share), share.export,
                             share.mount_path, share.sec, share.options))
    return sorted(out, key=lambda m: m.path)


def home_mounts(site: Site, host: str) -> list[Mount]:
    """The shares a class of the host mounts at /home or under it: homes that are not
    local (no mkhomedir, no home key fallback, a shared ticket copy where sec is krb5)."""
    require_host(site, host)
    found = {m.share: m for cls in sorted(classes_of(site, host)) if cls in site.catalogue.classes
             for m in shares_for_class(site, cls)
             if m.path == "/home" or m.path.startswith("/home/")}
    return sorted(found.values(), key=lambda m: m.path)


def exports_on(site: Site, host: str) -> list[Export]:
    """The shares the host serves, each with its clients as prefixes."""
    require_host(site, host)
    out = []
    for share in site.storage.shares.values():
        if site.services[share.service].provider_host != host:
            continue
        nets = {s.network for s in ref_sources(site, share.clients)}
        clients = tuple(str(n) for n in sorted(nets, key=lambda n: (n.version, n)))
        out.append(Export(share.name, share.export, clients, share.sec, share.dataset))
    return sorted(out, key=lambda e: e.path)


def active_types(site: Site) -> frozenset[str]:
    """The service types with at least one provider: their catalogue blocks are active."""
    return frozenset(svc.type for svc in site.services.values() if providers(site, svc.name))


def active_classes(site: Site) -> frozenset[str]:
    """The classes at least one host has, implied ones included: their blocks are active."""
    return frozenset(cls for h in site.hosts.values()
                     for cls in expand_classes(site.catalogue, h.classes))


def ssh_service(site: Site, host: str) -> str | None:
    """The service with an `ssh` endpoint the host provides: where its sshd is reached."""
    return next((svc.name for svc in site.services.values()
                 if host in providers(site, svc.name)
                 and any(e.name == "ssh" for e in svc.endpoints)), None)


# The DNS service a host uses. A site may run several: every `dns` service, and every
# `mesh` provider whose client brings a resolver (`dns: {domain}`). The host or its class
# chooses one by name; without a choice the host asks every `dns` service it reaches.
RESOLVER_OWNERS = ("product", "mesh")


@dataclass(frozen=True)
class ResolverChoice:
    kind: str  # "service": a `dns` service; "mesh": a mesh provider's client
    name: str


def resolver_choice(site: Site, host: str) -> ResolverChoice | None:
    """The DNS service the host chose: its own `resolver`, else its classes' (the declared
    ones before the implied, as `presence`); None: no choice, the derivation over every
    `dns` service decides. A name of a service is a service, else a provider."""
    h = require_host(site, host)
    name = h.resolver
    if name is None:
        cat = site.catalogue
        for classes in (h.classes, sorted(expand_classes(cat, h.classes) - set(h.classes))):
            found = [cat.classes[c].resolver for c in classes
                     if c in cat.classes and cat.classes[c].resolver]
            if found:
                name = found[0]
                break
    if name is None:
        return None
    return ResolverChoice("service" if name in site.services else "mesh", name)


def resolver_owner(site: Site, host: str) -> str:
    """Who writes the host's resolver configuration: `mesh` where the host uses its mesh
    client's resolver (the client writes it, every product role leaves it alone), else
    `product`. The one function every role that writes a resolver file is bound from."""
    choice = resolver_choice(site, host)
    return "mesh" if choice is not None and choice.kind == "mesh" else "product"


def share_clients(site: Site, share: Share) -> list[str]:
    """site-ca: the hosts a class of which mounts the share, its server never: the hosts
    an mtls share admits by their certificates."""
    server = site.services[share.service].provider_host if share.service in site.services \
        else None
    return sorted(h for h, host in site.hosts.items() if h != server
                  and expand_classes(site.catalogue, host.classes) & set(share.classes))
