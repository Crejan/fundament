"""A host's network as its configuration files see it: pins, netplan, /etc/network/interfaces.

`port_rows` flattens the host's interfaces and attachments into one row per port, the shape
both renderers take. A row is a physical port ({name, mac}, or a radio {name, driver, type}), a
bond ({name, members, mode?, primary?}) or a bridge ({name, over, vlan?, mac?}). Each function
raises ModelError on what the host would come up off the network with.
"""

from __future__ import annotations

import ipaddress
from typing import Any

from .entities import BMC_INTERFACE, Host, Site
from .errors import ModelError
from .hostnet import uplink_of
from .resolve import effective_mac, host_addresses, site_addresses

# ifupdown2's names for netplan's bond parameters, in the order a stanza lists them.
_BOND_OPTIONS = (("mode", "bond-mode"), ("mii-monitor-interval", "bond-miimon"),
                 ("lacp-rate", "bond-lacp-rate"), ("transmit-hash-policy", "bond-xmit-hash-policy"))
_LINK_MONITOR = "mii-monitor-interval"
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


def netplan(site: Site, host: str, bond_parameters: dict[str, Any]) -> dict[str, Any]:
    """The `network` key of the host's netplan. The uplink, a NIC or a bond, leases on both
    families and is critical. Every other port gets a stanza only when the model says so, then
    `optional`: an unplugged cable must not hold the boot, and a port without one stays the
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
    uplink.update({"dhcp4": True, "dhcp6": True, "critical": True})
    out: dict[str, Any] = {"version": 2, "renderer": "NetworkManager", "ethernets": ethernets}
    if bonds:
        out["bonds"] = bonds
    return out


def port_rows(site: Site, host: str) -> list[dict[str, Any]]:
    """One row per port for `interfaces_file`; a vlan's tag and parent go on the bridge above it,
    the tag read from the attached segment."""
    h = _table(site, host)
    table = {i.name: i for i in h.interfaces or ()}
    tags = {rec.interface: site.segments[rec.segment].vlan
            for rec in host_addresses(site_addresses(site), host) if rec.interface}
    rows: list[dict[str, Any]] = []
    for name, iface in table.items():
        if name == BMC_INTERFACE or iface.type in ("wireguard", "vlan"):
            continue
        row: dict[str, Any] = {"name": name}
        if iface.type == "bond":
            row["members"] = list(iface.members)
            row.update({k: v for k, v in (("mode", iface.mode), ("primary", iface.primary)) if v})
        elif iface.type == "bridge":
            port = next((i for i in table.values() if i.bridge == name), None)
            vlan = table[port.parent] if port is not None and port.type == "vlan" and port.parent \
                else None
            row["over"] = vlan.name if vlan is not None else (port.name if port else "")
            if vlan is not None and tags.get(name) is not None:
                row["vlan"] = tags[name]
            mac = iface.mac or effective_mac(table, iface)
            if iface.mac and mac:
                row["mac"] = mac
        elif iface.type == "wireless":
            row.update({"driver": (iface.match or {}).get("driver", ""), "type": "wlan"})
        rows.append(row)
    return rows


def _bond(port: dict[str, Any], parameters: dict[str, Any]) -> list[str]:
    """A bond without `mode` is the LACP set; any other mode keeps the set's link monitor and
    nothing LACP-only. `primary` names the member taken back whenever it returns."""
    if port.get("mode") and port["mode"] != parameters.get("mode"):
        params = {"mode": port["mode"]}
        if _LINK_MONITOR in parameters:
            params[_LINK_MONITOR] = parameters[_LINK_MONITOR]
    else:
        params = parameters
    out = [f"auto {port['name']}", f"iface {port['name']} inet manual",
           f"    bond-slaves {' '.join(port['members'])}"]
    for key, option in _BOND_OPTIONS:
        if key in params:
            out.append(f"    {option} {params[key]}")
        if key == "mode" and port.get("primary"):
            out += [f"    bond-primary {port['primary']}", "    bond-primary-reselect always"]
    return [*out, ""]


def interfaces_file(rows: list[dict[str, Any]], addresses: dict[str, dict[str, str]],
                    bond_parameters: dict[str, Any], main_bridge: str,
                    state: dict[str, Any] | None = None) -> str:
    """The /etc/network/interfaces text of a hypervisor. `main_bridge` holds the host's address
    and the default route; `state` is {gateway, gateway6, wan_uplink, wifi_uplink, wifi_metric,
    accept_ra, static_routes}. Every physical port gets `iface <name> inet manual`, as Proxmox
    writes it; a radio gets nothing, wpa_supplicant runs it and an ifup from a stanza would purge
    its lease. A bridge with `vlan` bridges `vlan<tag>` on `over`; an empty `over` has no port.
    Once a cabled uplink is named the default route leaves the main bridge, and where the uplink
    is the untagged port it is over, the bridge gives that port up: the bridge and the DHCP client
    would otherwise claim one device."""
    state = dict(state or {})
    problems = _interfaces_problems(rows, addresses, main_bridge)
    if problems:
        raise ModelError(problems)
    wan = str(state.get("wan_uplink") or "")
    wifi = str(state.get("wifi_uplink") or "")
    accept_ra = state.get("accept_ra", True)
    out = ["# /etc/network/interfaces - Managed by fundament, from the host's interfaces",
           "", "auto lo", "iface lo inet loopback", ""]
    for port in rows:
        if "over" in port or port.get("members") or "type" in port or port["name"] == wan:
            continue
        cidr = (addresses.get(port["name"]) or {}).get("cidr")
        if cidr:
            out += [f"auto {port['name']}", f"iface {port['name']} inet static",
                    f"    address {cidr}"]
        else:
            out.append(f"iface {port['name']} inet manual")
    out.append("")
    for port in rows:
        if port.get("members"):
            out += _bond(port, bond_parameters)
    for port in rows:
        if "over" not in port:
            continue
        name, over, tag = port["name"], port.get("over") or "", str(port.get("vlan") or "")
        main = name == main_bridge
        if tag:
            out += [f"auto vlan{tag}", f"iface vlan{tag} inet manual",
                    f"    vlan-raw-device {over}", ""]
        bridge_ports = f"vlan{tag}" if tag else (over or "none")
        if main and wan and wan == over and not tag:
            bridge_ports = "none"
        address = addresses.get(name) or {}
        out.append(f"auto {name}")
        if address.get("cidr"):
            out += [f"iface {name} inet static", f"    address {address['cidr']}"]
        else:
            out.append(f"iface {name} inet manual")
        if main and not wan:
            out.append(f"    gateway {state.get('gateway')}")
            if wifi:
                # The bridge loses carrier with its port; the kernel keeps using a linkdown route.
                out.append(f"    post-up sysctl -q -w net.ipv4.conf.{name}."
                           "ignore_routes_with_linkdown=1")
        out += [f"    bridge-ports {bridge_ports}", "    bridge-stp off", "    bridge-fd 0"]
        if port.get("mac"):
            out.append(f"    hwaddress ether {str(port['mac']).strip().lower()}")
        if main:
            out += [f"    post-up ip route replace {r['network']} via {r['gateway']}"
                    for r in state.get("static_routes") or []]
        elif over and not accept_ra:
            out.append(f"    post-up sysctl -q -w net.ipv6.conf.{name}.accept_ra=0 "
                       f"net.ipv6.conf.{name}.autoconf=0")
        out.append("")
        if address.get("cidr6"):
            out += [f"iface {name} inet6 static", f"    address {address['cidr6']}"]
            if main and state.get("gateway6"):
                out.append(f"    gateway {state['gateway6']}")
            out.append("")
    if wan:
        # allow-hotplug, not auto: `auto` on an absent device fails the boot-time ifup.
        out += ["# The cabled uplink: whatever is plugged in, DHCP.",
                f"allow-hotplug {wan}", f"iface {wan} inet dhcp"]
        if wifi:
            out.append(f"    post-up sysctl -q -w net.ipv4.conf.{wan}."
                       "ignore_routes_with_linkdown=1")
        out.append("")
    if wifi:
        out += [f"# Wi-Fi fallback uplink {wifi}: wpa_supplicant's, not in this file. Its default "
                f"route carries metric {state.get('wifi_metric')}, so a cabled one wins.", ""]
    out.append("source /etc/network/interfaces.d/*")
    return "\n".join(out) + "\n"


def _interfaces_problems(rows: list[dict[str, Any]], addresses: dict[str, dict[str, str]],
                         main_bridge: str) -> list[str]:
    names = {r["name"] for r in rows}
    out = []
    for row in rows:
        name = row["name"]
        missing = [m for m in row.get("members") or [] if m not in names]
        if missing:
            out.append(f"bond {name} names member(s) {', '.join(missing)} that are not ports")
        if row.get("primary") and row["primary"] not in (row.get("members") or []):
            out.append(f"bond {name}: primary {row['primary']} is not one of its members")
        if "over" in row:
            if row.get("vlan") and not row["over"]:
                out.append(f"bridge {name} has vlan {row['vlan']} but no port to tag it on")
            if row["over"] and row["over"] not in names:
                out.append(f"bridge {name} is over {row['over']}, which is not a port")
    out += [f"an address is given for {name}, which is not a port"
            for name in addresses if name not in names]
    main = next((r for r in rows if r["name"] == main_bridge), None)
    if main is None or "over" not in main or not (addresses.get(main_bridge) or {}).get("cidr"):
        out.append(f"no bridge {main_bridge} holding the host's address; the host would come up "
                   "off the network")
    return out


def address_cidr(value: str) -> str | None:
    """Why `value` is not an interface address with its prefix length, or None."""
    if "/" not in value:
        return "no prefix length"
    try:
        ipaddress.ip_interface(value)
    except ValueError as exc:
        return str(exc)
    return None
