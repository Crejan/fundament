"""A host's own network: uplink, routes, default route, unattached ports, WireGuard peers,
a travelling node's roaming uplink.

Each query takes the site and a host. The loader runs the same checks on the
addresses it resolves, so a loaded site answers every query.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from ._check import Check
from ._parse import check_ref
from .entities import BMC_INTERFACE, TUNNEL_TYPES, Host, Interface, Ref, Site
from .errors import ModelError
from .nodewire import wiring_problems
from .resolve import Address, host_addresses, site_addresses
from .sources import peer_networks


@dataclass(frozen=True)
class Route:
    prefix: str
    gateway: str


@dataclass(frozen=True)
class Roaming:
    """What a travelling node's roaming uplink takes and fences (`roaming_uplink`)."""
    wired: bool
    wireless: bool
    ports: tuple[str, ...]  # the home ports: never an uplink, lldp's only ports
    sources: tuple[str, ...]  # IPv4 prefixes the node masquerades out of it, collapsed


@dataclass(frozen=True)
class Peer:
    """One WireGuard peer of an interface, resolved against the model."""
    host: str
    interface: str  # the peer's wireguard interface
    allowed: tuple[str, ...]  # prefixes routed to the peer
    endpoint: str | None  # the address or public name the peer is dialled on
    port: int | None  # the peer's listen port
    keepalive: int | None


def _host(site: Site, host: str) -> Host:
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    return site.hosts[host]


def carried_by(host: Host) -> dict[str, str]:
    """Segment -> the bridge that carries it for the host's guests, no address held."""
    return {i.carries: i.name for i in host.interfaces or () if i.carries}


def tunnel_interfaces(host: Host) -> set[str]:
    """The interfaces the host dials itself (TUNNEL_TYPES). An attachment on one is
    the host's own, so a guest's needs no bridge on its node and gives it no NIC."""
    return {i.name for i in host.interfaces or () if i.type in TUNNEL_TYPES}


def carried(site: Site, host: str) -> dict[str, str]:
    return carried_by(_host(site, host))


def in_use(host: Host, addrs: list[Address]) -> set[str]:
    """The interfaces an attachment names or a bridge carries a segment on, and every one
    beneath them: a vlan's parent, a bridge's ports, a bond's members."""
    table = {i.name: i for i in host.interfaces or ()}
    todo = [a.interface for a in addrs if a.owner == host.name and a.interface]
    todo += list(carried_by(host).values())
    out: set[str] = set()
    while todo:
        name = todo.pop()
        if name in out or name not in table:
            continue
        out.add(name)
        iface = table[name]
        todo += list(iface.members) + ([iface.parent] if iface.parent else [])
        todo += [i.name for i in table.values() if i.bridge == name]
    return out


def leased(addrs: list[Address], host: str) -> list[Address]:
    return [a for a in host_addresses(addrs, host) if a.lease and not a.static]


def uplink_of(host: Host, addrs: list[Address]) -> str | None:
    flagged = [i.name for i in host.interfaces or () if i.uplink]
    if flagged:
        return flagged[0]
    leases = leased(addrs, host.name)
    return leases[0].interface if len(leases) == 1 else None


def gatewayed(site: Site, addrs: list[Address], host: str) -> list[Address]:
    """The host's attachments on segments with a gateway that is not the host itself."""
    out = []
    for rec in host_addresses(addrs, host):
        seg = site.segments[rec.segment]
        if seg.gateway is not None and seg.gateway != rec.index:
            out.append(rec)
    return out


def default_of(site: Site, host: Host, addrs: list[Address]) -> Address | None:
    """The declared segment's attachment; else the uplink's lease; else the one
    static attachment behind a gateway."""
    candidates = gatewayed(site, addrs, host.name)
    if host.default_route is not None:
        return next((a for a in candidates if a.segment == host.default_route), None)
    up = uplink_of(host, addrs)
    lease = next((a for a in candidates if a.lease and a.interface == up), None)
    if lease is not None:
        return lease
    static = [a for a in candidates if a.static]
    return static[0] if len(static) == 1 else None


def default_interface(site: Site, host: Host, addrs: list[Address]) -> str | None:
    """The interface the default route leaves by: the declared attachment's, else, on a
    rented VM, the provider-assigned port `default_route` names. The provider's address and
    gateway are never the model's, so a VM states its way out as that interface alone."""
    rec = default_of(site, host, addrs)
    if rec is not None:
        return rec.interface
    if host.kind == "cloud_vm" and host.default_route is not None \
            and address_source(site, host.name).get(host.default_route) == PROVIDER_ASSIGNED:
        return host.default_route
    return None


def rented_vm_attachment_findings(site: Site) -> list[str]:
    """A rented VM (`cloud_vm`, `network_managed: false`) that holds an attachment on a segment
    of role `public`. The provider's address is never a model value, and every reader of "the
    host's addresses" (a responder's traffic selectors, a hub's firewall, its guests' firewalls,
    the lock) would take the placeholder; the VM names its provider-assigned port in
    `default_route` instead. A finding: no site's load breaks at a repin."""
    addrs = site_addresses(site)
    out = []
    for name in sorted(site.hosts):
        host = site.hosts[name]
        if host.kind != "cloud_vm" or host.network_managed:
            continue
        for rec in host_addresses(addrs, name):
            if site.segments[rec.segment].role != "public":
                continue
            port = f"interface {rec.interface}" if rec.interface else "an interface"
            out.append(f"cloud_vm {name}: {port} holds an attachment on segment {rec.segment}, "
                       "a public segment; the provider's address is never a model value: name "
                       "its provider-assigned port in default_route and state no attachment "
                       "and no segment for it")
    return out


def check_network(site: Site, addrs: list[Address]) -> list[str]:
    """What only resolved addresses show: appliance keys, far ends, peers, routes, the
    default route and the uplink."""
    from .profile_table import runs_row  # profile_table imports the bindings, which import us

    problems: list[str] = []
    for host in site.hosts.values():
        where = f"{host.kind} {host.name}"
        own = host_addresses(addrs, host.name)
        for iface in host.interfaces or ():
            here = f"{where} interface {iface.name}"
            # A port's role is independent of how it is addressed (an attachment, a
            # static address, nothing); lldp follows the role, `unattached` the address.
            if iface.key and host.kind != "appliance":
                problems.append(f"{here}: an interface key belongs to an appliance")
            if iface.far_end is not None:
                switch = site.hosts.get(iface.far_end.switch)
                if switch is None or switch.kind not in ("device", "appliance"):
                    problems.append(f"{here}: far_end switch {iface.far_end.switch} is no "
                                    "device or appliance of the site")
            for peer in iface.peers:
                other = site.hosts.get(peer.host)
                if other is None or not any(i.type == "wireguard"
                                            for i in other.interfaces or ()):
                    problems.append(f"{here}: peer {peer.host} is no host with a wireguard "
                                    "interface")
                    continue
                for seg in peer.allowed:
                    if seg not in site.segments:
                        problems.append(f"{here}: peer {peer.host} allowed: no segment {seg}")
                for name in peer.addresses:
                    c = Check()
                    check_ref(c, site, Ref("address", name), f"{here}: peer {peer.host} allowed")
                    problems += c.problems
                if peer.endpoint is not None and not any(
                        a.segment == peer.endpoint for a in host_addresses(addrs, peer.host)):
                    problems.append(f"{here}: peer {peer.host} holds no address on "
                                    f"{peer.endpoint} to be dialled on")
                if peer.endpoint_name is not None and not any(
                        n.name == peer.endpoint_name and n.public and not n.retired
                        for n in other.names):
                    problems.append(f"{here}: peer {peer.host} has no public name "
                                    f"{peer.endpoint_name} (`names`, `public: true`, not "
                                    "retired) to be dialled by")
        nets = [ipaddress.ip_network(a.cidr, strict=False) for a in own]
        nets += [ipaddress.ip_network(a.cidr6, strict=False) for a in own if a.cidr6]
        for prefix, gateway in host.routes:
            if not any(ipaddress.ip_address(gateway) in n for n in nets):
                problems.append(f"{where}: route {prefix} via {gateway}, which is on none of "
                                "its segments")
        candidates = gatewayed(site, addrs, host.name)
        if host.default_route is not None:
            if not any(a.segment == host.default_route for a in candidates) \
                    and default_interface(site, host, addrs) is None:
                problems.append(f"{where}: default_route {host.default_route} is no segment "
                                "the host holds an address on behind a gateway"
                                + (", nor a provider-assigned port of the VM"
                                   if host.kind == "cloud_vm" else ""))
        elif len({a.segment for a in candidates if a.static}) > 1:
            problems.append(f"{where}: static attachments on "
                            f"{', '.join(sorted({a.segment for a in candidates if a.static}))} "
                            "each have a gateway; say default_route")
        if len(leased(addrs, host.name)) > 1 and not any(i.uplink for i in host.interfaces
                                                         or ()):
            problems.append(f"{where}: leases on two segments; mark the uplink interface")
        if len(set(host.passthrough)) != len(host.passthrough):
            problems.append(f"{where}: passthrough lists an address twice")
        if host.roaming_uplink is not None:
            problems += _roaming_problems(site, host, addrs)
        if host.network_managed and runs_row(site, host.name, PROXMOX):
            problems += wiring_problems(site, host, addrs)
        if host.subscription and not runs_row(site, host.name, PROXMOX):
            problems.append(f"{where}: subscription is a Proxmox node's: the host runs no "
                            f"{PROXMOX} row")
    return problems


PROXMOX = "fundament.virt.proxmox"


def physical_ports(host: Host) -> list[str]:
    """The table's Ethernet ports, the BMC's and a matched radio aside."""
    return [i.name for i in host.interfaces or () if i.type == "ethernet"
            and i.name != BMC_INTERFACE and not (i.match or {}).get("wireless")]


def guest_bridges(site: Site, node: Host, addrs: list[Address]) -> set[str]:
    """The node's bridges a guest NIC sits on, as `guests.guest` places them."""
    bridges = {**carried_by(node), **{a.segment: a.interface
                                      for a in host_addresses(addrs, node.name)}}
    out: set[str] = set()
    for guest in site.hosts.values():
        if guest.placement is None or guest.placement.parent != node.name:
            continue
        tunnels = tunnel_interfaces(guest)
        out |= {bridges[a.segment] for a in host_addresses(addrs, guest.name)
                if a.interface not in tunnels and a.segment in bridges}
    return out


def _released(site: Site, host: Host, addrs: list[Address]) -> str | None:
    """The one Ethernet port beneath the home default route's bridge, which `away` releases."""
    default = default_of(site, host, addrs)
    table = {i.name: i for i in host.interfaces or ()}
    bridge = table.get(default.interface) if default is not None else None
    if bridge is None or bridge.type != "bridge":
        return None
    ports = [i.name for i in table.values() if i.bridge == default.interface]
    return ports[0] if len(ports) == 1 and ports[0] in physical_ports(host) else None


def released_port(site: Site, host: str) -> str | None:
    """The home port a node `away` hands to its roaming uplink; None at home."""
    h = _host(site, host)
    if h.roaming_uplink is None or not h.roaming_uplink.away:
        return None
    return _released(site, h, site_addresses(site))


def _roaming_problems(site: Site, host: Host, addrs: list[Address]) -> list[str]:
    from .profile_table import runs_row  # profile_table imports the bindings, which import us

    where = f"{host.kind} {host.name}: roaming_uplink"
    out = []
    if host.roaming_uplink.away and _released(site, host, addrs) is None:
        out.append(f"{where}: away releases the home default route's port, and the default "
                   "route's bridge is over no single Ethernet port of the table")
    if not (host.network_managed and runs_row(site, host.name, PROXMOX)):
        out.append(f"{where}: only on a node whose /etc/network/interfaces {PROXMOX} writes "
                   "(a hypervisor whose network is managed); networkd beside another writer "
                   "is untried")
    default = default_of(site, host, addrs)
    if default is not None and default.interface in guest_bridges(site, host, addrs):
        out.append(f"{where}: the default route's bridge {default.interface} carries a guest "
                   "port, so it never loses carrier and the home route never yields to the "
                   "uplink; put the guests on another bridge")
    return out


def uplink(site: Site, host: str) -> str:
    """The endpoint's uplink: the flagged interface, else the one that leases."""
    found = uplink_of(_host(site, host), site_addresses(site))
    if found is None:
        raise ModelError([f"{host}: no uplink (no lease and no interface marked uplink)"])
    return found


def _v4(nets: list) -> tuple[str, ...]:
    """The IPv4 ones, collapsed: an nft interval set refuses overlapping elements."""
    found = [ipaddress.ip_network(str(n)) for n in nets]
    return tuple(str(n) for n in ipaddress.collapse_addresses(n for n in found
                                                              if n.version == 4))


def roaming_uplink(site: Site, host: str) -> Roaming:
    """A travelling node's roaming uplink: the home ports (the table's physical ports but the
    one `away` releases; the wired match leaves them out) and the masquerade sources (the
    segments the node masquerades). IPv6 never leaves by it."""
    from .policy import nat  # the policy layer reads this module

    h = _host(site, host)
    if h.roaming_uplink is None:
        raise ModelError([f"host {host}: no roaming_uplink"])
    released = released_port(site, host)
    sources = [n.source for n in nat(site, host) if n.kind == "masquerade"]
    return Roaming(h.roaming_uplink.wired, h.roaming_uplink.wireless,
                   tuple(p for p in physical_ports(h) if p != released), _v4(sources))


def routes(site: Site, host: str) -> tuple[Route, ...]:
    return tuple(Route(p, g) for p, g in _host(site, host).routes)


def default_route(site: Site, host: str) -> Address | None:
    """The attachment the default route leaves through; its segment's gateway is the hop."""
    return default_of(site, _host(site, host), site_addresses(site))


def accept_ra(site: Site, host: str) -> list[str]:
    """The interfaces that accept router advertisements and autoconfigure: the one carrying
    the management attachment and each carrying an attachment on a `slaac` segment, unless
    the host turns them off. Nothing else follows from it: no address, record or rule."""
    h = _host(site, host)
    if not h.accept_ra:
        return []
    found = [a.interface for a in host_addresses(site_addresses(site), host)
             if a.interface and (site.segments[a.segment].role == "management"
                                 or site.segments[a.segment].slaac)]
    return list(dict.fromkeys(found))


def unattached(site: Site, host: str, role: str | None = None) -> list[Interface]:
    """The interfaces no attachment uses, directly or beneath, and none with an address of its
    own; `role` narrows them."""
    h = _host(site, host)
    used = in_use(h, site_addresses(site))
    return [i for i in h.interfaces or () if i.name not in used and i.name != BMC_INTERFACE
            and not i.static and (role is None or i.role == role)]


PROVIDER_ASSIGNED = "provider"
LEASED = "dhcp"
_ADDRESSED_TYPES = ("ethernet", "bond", "wireless")


def address_source(site: Site, host: str) -> dict[str, str]:
    """How each interface gets an address the site does not hold, by interface name: `dhcp`
    (the network hands it out: the port leases, or it is the host's flagged uplink) or `provider`
    (an ethernet port of a `cloud_vm` with no attachment: the provider assigns it, public or
    private). A port with a `role` or an address of its own is not listed."""
    h = _host(site, host)
    up = next((i.name for i in h.interfaces or () if i.uplink), None)
    out: dict[str, str] = {}
    for iface in unattached(site, host):
        if iface.role is not None or iface.type not in _ADDRESSED_TYPES:
            continue
        if iface.dhcp or iface.name == up:
            out[iface.name] = LEASED
        elif h.kind == "cloud_vm" and iface.type == "ethernet":
            out[iface.name] = PROVIDER_ASSIGNED
    return out


def wireguard_peers(site: Site, host: str, interface: str) -> list[Peer]:
    h = _host(site, host)
    iface = next((i for i in h.interfaces or () if i.name == interface), None)
    if iface is None or iface.type != "wireguard":
        raise ModelError([f"{host}: no wireguard interface {interface}"])
    addrs = site_addresses(site)
    out = []
    for peer in iface.peers:
        other = site.hosts[peer.host]
        wg = next(i for i in other.interfaces or () if i.type == "wireguard")
        allowed = [str(n) for n in peer_networks(site, host, interface, peer)]
        endpoint = None
        if peer.endpoint is not None:
            endpoint = next(a.address for a in host_addresses(addrs, peer.host)
                            if a.segment == peer.endpoint)
        elif peer.endpoint_name is not None:
            endpoint = f"{peer.endpoint_name}.{site.info.base_domain}"
        out.append(Peer(peer.host, wg.name, tuple(allowed), endpoint, wg.listen_port,
                        peer.keepalive))
    return out
