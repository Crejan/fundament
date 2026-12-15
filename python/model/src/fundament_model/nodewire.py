"""The wiring guards of a node whose /etc/network/interfaces the proxmox role writes: what the
file would put on one wire or give one port twice, found at load.

The role renders each interface once; nothing it renders can say a segment is on the wrong
wire, so the model refuses it first. A segment of role `public` is the outside, every other
the inside.
"""

from __future__ import annotations

from .entities import BMC_INTERFACE, Host, Interface, Site
from .resolve import Address, host_addresses


def beneath(by_name: dict[str, Interface], bridge: str) -> set[str]:
    """Every interface under a bridge: its ports, their members and parents, and so on down."""
    out: set[str] = set()
    todo = [i.name for i in by_name.values() if i.bridge == bridge]
    while todo:
        name = todo.pop()
        if name in out or name not in by_name:
            continue
        out.add(name)
        iface = by_name[name]
        todo += list(iface.members) + ([iface.parent] if iface.parent else [])
        todo += [i.name for i in by_name.values() if i.bridge == name]
    return out


def _nics(table: dict[str, Interface], bridge: str) -> set[str]:
    return {name for name in beneath(table, bridge) if table[name].type == "ethernet"}


def _sides(site: Site, host: Host, addrs: list[Address]) -> dict[str, set[bool]]:
    """Per bridge, whether it carries an outside segment (True), an inside one (False) or both."""
    sides: dict[str, set[bool]] = {}
    on = [(a.interface, a.segment) for a in host_addresses(addrs, host.name)]
    on += [(i.name, i.carries) for i in host.interfaces or () if i.carries]
    bridges = {i.name for i in host.interfaces or () if i.type == "bridge"}
    for name, segment in on:
        if name in bridges and segment in site.segments:  # an unknown one is another check's
            sides.setdefault(name, set()).add(site.segments[segment].role == "public")
    return sides


def outside_and_inside_share_no_nic(site: Site, host: Host, addrs: list[Address]) -> list[str]:
    """A physical port beneath a bridge of a public segment and beneath one of any other puts
    the one segment on the other's wire. A vlan id cannot be shared: its name is its id
    (`vlan20`), one interface to a name, one parent to an interface."""
    where = f"{host.kind} {host.name}"
    table = {i.name: i for i in host.interfaces or ()}
    sides = _sides(site, host, addrs)
    out = [b for b, s in sides.items() if True in s]
    inside = [b for b, s in sides.items() if False in s]
    problems = []
    for bridge in out:
        if bridge in inside:
            problems.append(f"{where}: bridge {bridge} carries a public segment and another "
                            "kind; the outside has a bridge of its own")
    for o in out:
        o_nics = _nics(table, o)
        for i in inside:
            if i != o and (shared := sorted(o_nics & _nics(table, i))):
                problems.append(f"{where}: bridges {o} (public) and {i} share the port "
                                f"{', '.join(shared)}; the outside and the inside use no port "
                                "in common")
    return problems


def a_port_is_used_once(host: Host) -> list[str]:
    """An interface is a member of one bond or a port of one bridge, not of two: the file
    renders it under both, and the second master takes it from the first."""
    where = f"{host.kind} {host.name}"
    masters: dict[str, list[str]] = {}
    for iface in host.interfaces or ():
        for member in iface.members:
            masters.setdefault(member, []).append(f"bond {iface.name}")
        if iface.bridge:
            masters.setdefault(iface.name, []).append(f"bridge {iface.bridge}")
    return [f"{where}: interface {name} is used by {' and '.join(by)}; a port has one master"
            for name, by in sorted(masters.items()) if len(by) > 1]


def a_node_interface_holds_one_address(host: Host, addrs: list[Address]) -> list[str]:
    """The role writes one address (v4 and v6 of one row) per interface; the attachment of a
    second segment on it would not reach the file."""
    where = f"{host.kind} {host.name}"
    on: dict[str, list[str]] = {}
    for rec in host_addresses(addrs, host.name):
        if rec.interface and rec.interface != BMC_INTERFACE:
            on.setdefault(rec.interface, []).append(rec.segment)
    return [f"{where}: interface {name} has attachments on {', '.join(segs)}; the node's "
            "/etc/network/interfaces gives an interface one address" for name, segs
            in sorted(on.items()) if len(set(segs)) > 1]


def wiring_problems(site: Site, host: Host, addrs: list[Address]) -> list[str]:
    return (outside_and_inside_share_no_nic(site, host, addrs) + a_port_is_used_once(host)
            + a_node_interface_holds_one_address(host, addrs))
