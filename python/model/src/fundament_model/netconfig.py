"""An endpoint's network as its configuration files see it: pins and netplan. Each function
raises ModelError on what the host would come up off the network with; the hypervisor's
/etc/network/interfaces is `fundament.virt.proxmox`'s.
"""

from __future__ import annotations

import ipaddress
from typing import Any

from .entities import BMC_INTERFACE, Host, Site
from .errors import ModelError
from .hostnet import uplink_of
from .resolve import host_addresses, site_addresses

_PHYSICAL = ("ethernet", "wireless")


def _table(site: Site, host: str) -> Host:
    h = site.hosts.get(host)
    if h is None:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    return h


def pins(site: Site, host: str) -> dict[str, dict[str, Any]]:
    """Name -> how the port is matched and tuned: the physical ports only. A bond or a bridge is
    a virtual device, a .link matching a member's MAC would rename the member; the BMC's NIC is
    nobody's to rename."""
    out: dict[str, dict[str, Any]] = {}
    for iface in _table(site, host).interfaces or ():
        if iface.type not in _PHYSICAL or iface.name == BMC_INTERFACE:
            continue
        pin: dict[str, Any] = {}
        if iface.mac:
            pin["mac"] = iface.mac.lower()
        elif iface.match and iface.match.get("driver"):
            pin["driver"] = iface.match["driver"]
            if iface.match.get("wireless"):
                pin["type"] = "wlan"
        elif iface.match and iface.match.get("original_name"):
            pin["original_name"] = iface.match["original_name"]
        else:
            raise ModelError([f"{host} interface {iface.name}: nothing to pin by (mac or match)"])
        if iface.description:
            pin["description"] = iface.description
        pin.update(iface.coalesce or {})
        out[iface.name] = pin
    return out


def _addresses(site: Site, host: str) -> dict[str, dict[str, str]]:
    """Interface -> {cidr, cidr6} of each static attachment and each `static` of the table.
    Fails on two addresses for one interface."""
    out: dict[str, dict[str, str]] = {}
    for iface in _table(site, host).interfaces or ():
        if iface.static:
            out[iface.name] = {"cidr": iface.static, "cidr6": ""}
    for rec in host_addresses(site_addresses(site), host):
        if not rec.static or not rec.interface:
            continue
        if rec.interface in out:
            raise ModelError([f"{host}: two addresses on {rec.interface}: "
                              f"{out[rec.interface]['cidr']} and {rec.cidr}"])
        out[rec.interface] = {"cidr": rec.cidr, "cidr6": rec.cidr6 or ""}
    return out


def _stanza(iface: Any, address: dict[str, str] | None) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if address:
        out["addresses"] = [a for a in (address["cidr"], address["cidr6"]) if a]
    if iface.dhcp:
        # IPv4 only: a router advertisement on an experiment port must not add a default route.
        out["dhcp4"] = True
    if iface.mtu is not None:
        out["mtu"] = iface.mtu
    return out


def _uplink() -> dict[str, Any]:
    """What the uplink's stanza states so that networkd does what NetworkManager did with it."""
    # networkd refuses override blocks that differ; two dicts, or the dump writes an alias.
    def overrides() -> dict[str, Any]:
        # 90 stays ahead of another wired port (100) and of Wi-Fi, behind a VPN (50).
        return {"route-metric": 90, "use-domains": True}

    # Reservations go by MAC, networkd's own identifier is a DUID; and it would ignore
    # advertisements on a host that forwards IPv6.
    return {"renderer": "networkd", "dhcp4": True, "dhcp6": True, "critical": True,
            "dhcp-identifier": "mac", "accept-ra": True,
            "dhcp4-overrides": overrides(), "dhcp6-overrides": overrides()}


def netplan(site: Site, host: str, bond_parameters: dict[str, Any]) -> dict[str, Any]:
    """The `network` key of the host's netplan. The uplink, a NIC or a bond, and a bond's
    members are networkd's, out of NetworkManager's reach; it leases on both families and is
    critical. Every other port is NetworkManager's and gets a stanza only when the model says so,
    then `optional`: an unplugged cable must not hold the boot, and a port without one stays the
    user's, since a declared NIC gets a profile a user's nmcli would fight with."""
    h = _table(site, host)
    rows = {i.name: i for i in h.interfaces or () if i.name != BMC_INTERFACE}
    up = uplink_of(h, site_addresses(site))
    if up is None or up not in rows:
        raise ModelError([f"{host}: no uplink interface; the host would come up off the network"])
    addresses = _addresses(site, host)
    members = {m for i in rows.values() for m in i.members}
    ethernets: dict[str, Any] = {}
    bonds: dict[str, Any] = {}
    for name, iface in rows.items():
        if iface.type == "bond":
            missing = [m for m in iface.members if m not in rows]
            if missing:
                raise ModelError([f"{host}: bond {name} names {', '.join(missing)}, not ports"])
            # Without a pinned MAC an 802.3ad bond inherits the first enslaved member's, and the
            # lease, the reservation and the directory record move across reboots.
            if not iface.mac:
                raise ModelError([f"{host}: bond {name} has no mac to pin; say member 0's"])
            bonds[name] = {"interfaces": list(iface.members), "macaddress": iface.mac.lower(),
                           "parameters": dict(bond_parameters),
                           **_stanza(iface, addresses.get(name))}
        elif iface.type in _PHYSICAL:
            if name in members or name == up:
                ethernets[name] = {}
            elif stanza := _stanza(iface, addresses.get(name)):
                ethernets[name] = {**stanza, "optional": True}
    uplink = bonds.get(up, ethernets.get(up))
    if uplink is None:
        raise ModelError([f"{host}: uplink {up} is neither a physical port nor a bond"])
    uplink.update(_uplink())
    for member in uplink.get("interfaces", ()):
        ethernets[member] = {"renderer": "networkd"}
    out: dict[str, Any] = {"version": 2, "renderer": "NetworkManager", "ethernets": ethernets}
    if bonds:
        out["bonds"] = bonds
    return out


def uplink_egress(site: Site, host: str) -> dict[str, Any]:
    """The ports the uplink leaves by, a bond's members or the port itself, and the one source
    MAC its frames carry: the bond's, pinned to member 0's, or the port's. The netplan states no
    VLAN, bridge or guest port on the uplink, so nothing else leaves it."""
    h = _table(site, host)
    up = uplink_of(h, site_addresses(site))
    row = next((i for i in h.interfaces or () if i.name == up), None)
    if row is None:
        raise ModelError([f"{host}: no uplink interface; the host would come up off the network"])
    if not row.mac:
        raise ModelError([f"{host}: uplink {up} has no mac; the egress filter lets no other "
                          "source MAC leave it, say the port's"])
    return {"ports": list(row.members) or [up], "mac": row.mac.lower()}


def address_cidr(value: str) -> str | None:
    """Why `value` is not an interface address with its prefix length, or None."""
    if "/" not in value:
        return "no prefix length"
    try:
        ipaddress.ip_interface(value)
    except ValueError as exc:
        return str(exc)
    return None
