"""Segments, attachments and hosts: the address plan and what holds it."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from ._check import DOTTED, NAME, OS_KEY, SITE_NAME, Check
from ._parse import kernel_block, named, pointers_of, prefix_of, ref_of
from .addressing import host_address
from .entities import (
    BECOME,
    BIOS_KEYS,
    BMC_INTERFACE,
    BOND_MODES,
    EGRESS,
    GUEST_KINDS,
    HOST_KINDS,
    INTERFACE_ROLES,
    INTERFACE_TYPES,
    MANAGED,
    OUTBOUND,
    PRESENCE,
    SEGMENT_ROLES,
    TUNNEL_TYPES,
    ExtraName,
    FarEnd,
    Host,
    Interface,
    RoamingUplink,
    Row,
    Segment,
    Site,
    WireguardPeer,
)
from .load_cloud import cloud_placement_of
from .load_virt import placement_of
from .netconfig import address_cidr
from .nodewire import beneath
from .params import role_values
from .query import expand_classes, os_stated, os_unknown
from .yamlio import read_yaml


def _gateway6(c: Check, spec: dict, where: str) -> str | None:
    value = spec.get("gateway6")
    if value is None:
        return None
    try:
        address = ipaddress.IPv6Address(str(value))
    except ValueError:
        address = None
    if address is None:
        c.add(f"{where}: gateway6 {value!r} is not an IPv6 address")
        return None
    prefix6 = spec.get("prefix6")
    if prefix6 is None:
        c.add(f"{where}: gateway6 without prefix6")
        return None
    # A declared router wins over the derived one; a global one lies on the segment.
    try:
        inside = address in ipaddress.IPv6Network(str(prefix6))
    except ValueError:
        inside = True  # the prefix's own check reports it
    if not address.is_link_local and not inside:
        c.add(f"{where}: gateway6 {address} is neither link-local nor in prefix6 {prefix6}")
        return None
    return str(address)


def _portal(c: Check, spec: dict, where: str) -> dict[str, Any] | None:
    raw = spec.get("portal")
    if raw is None:
        return None
    if not c.mapping(raw, f"{where} portal", ("zone", "template"), ("sso", "zone_id", "landing")):
        return None
    if spec.get("role") != "guest":
        c.add(f"{where}: a captive portal gates a guest segment")
    out: dict[str, Any] = {k: c.text(raw, k, f"{where} portal") or "" for k in ("zone",
                                                                                 "template")}
    # network collection: the appliance's number for the zone, and where a login lands.
    if raw.get("zone_id") is not None:
        out["zone_id"] = c.integer(raw, "zone_id", f"{where} portal", default=0, low=0)
    if raw.get("landing") is not None:
        out["landing"] = c.text(raw, "landing", f"{where} portal")
    sso = raw.get("sso")
    # The portal logs a guest in at the IdP: one client per portal (idp 7).
    # google-sso: groups, the identity groups the portal admits; none, every account the
    # issuer signs in.
    # origin and logout_return are derived from the portal zone and the base domain where the
    # site states none (`domain.portal_sso`); `port` is the origin's, where it is not 443.
    if sso is not None and c.mapping(sso, f"{where} portal sso", (),
                                     ("origin", "logout_return", "port", "groups")):
        out["sso"] = {k: c.text(sso, k, f"{where} portal sso") for k in
                      ("origin", "logout_return") if sso.get(k) is not None}
        if sso.get("port") is not None:
            if sso.get("origin") is not None:
                c.add(f"{where} portal sso: port belongs to a derived origin; state origin "
                      "or port, not both")
            out["sso"]["port"] = c.integer(sso, "port", f"{where} portal sso", default=None,
                                           low=1, high=65535)
        if "groups" in sso:
            out["sso"]["groups"] = c.names(sso, "groups", f"{where} portal sso")
    return out


def _members(c: Check, spec: dict, where: str) -> str | None:
    """A vpn segment's identity group: the persons whose certificates it admits."""
    members = c.text(spec, "members", where, default=None, pattern=NAME)
    if members is not None and spec.get("role") != "vpn":
        c.add(f"{where}: members name a vpn segment's identity group")
    return members


# Every host address derives from a segment, so a prefix here would make a managed host
# the controller itself (loopback names Ansible's implicit localhost) or no unicast host
# (decision 48, ruling 2).
NOT_ROUTABLE = tuple(ipaddress.ip_network(n) for n in (
    "127.0.0.0/8", "0.0.0.0/8", "169.254.0.0/16", "224.0.0.0/4", "240.0.0.0/4",
    "::1/128", "::/128", "fe80::/10", "ff00::/8"))


def _not_routable(net: Any) -> Any:
    """The first refused range `net` overlaps, or None."""
    if net is None:
        return None
    return next((r for r in NOT_ROUTABLE if r.version == net.version and net.overlaps(r)),
                None)


def _pool(c: Check, spec: dict, prefix: Any, where: str) -> tuple[str, int, int] | None:
    """`pool: {provider: <device>, first: <index>, last: <index>}`: a range a device
    leases, which the product documents and keeps its attachments out of."""
    raw = spec.get("pool")
    if raw is None:
        return None
    here = f"{where} pool"
    if not c.mapping(raw, here, ("provider", "first", "last")):
        return None
    provider = c.text(raw, "provider", here, pattern=NAME)
    first = c.integer(raw, "first", here, low=1)
    last = c.integer(raw, "last", here, low=1)
    if provider is None or first is None or last is None:
        return None
    if first > last:
        c.add(f"{here}: first {first} is above last {last}")
        return None
    for index in (first, last):
        try:
            host_address(prefix, index, here)
        except ValueError as exc:
            c.add(str(exc))
            return None
    return provider, first, last


def segments_of(c: Check, data: Any) -> dict[str, Segment]:
    out: dict[str, Segment] = {}
    if not isinstance(data, dict) or not data:
        c.add("segments.yml: expected a mapping of segment name to segment")
        return out
    for name, spec in data.items():
        where = f"segment {name}"
        if not named(c, name, where):
            continue
        if not c.mapping(spec, where, ("prefix", "role"),
                         ("prefix6", "vlan", "gateway", "zone", "interface_prefix", "dhcp",
                          "gateway6", "search", "egress", "masquerade", "portal", "members",
                          "gateway_access", "pool", "slaac", "note")):
            continue
        prefix = prefix_of(c, spec["prefix"], f"{where} prefix", 4)
        prefix6 = (prefix_of(c, spec["prefix6"], f"{where} prefix6", 6)
                   if spec.get("prefix6") else None)
        role = c.text(spec, "role", where, choices=SEGMENT_ROLES)
        gateway = c.integer(spec, "gateway", where, default=None)
        if prefix is None or role is None:
            continue
        for net in (prefix, prefix6):
            if (hit := _not_routable(net)) is not None:
                c.add(f"{where}: {net} overlaps {hit}, which no site host may be addressed "
                      "in (loopback, unspecified, link-local, multicast or reserved)")
        if prefix6 is not None and prefix.prefixlen < 24:
            c.add(f"{where}: IPv6 by the hex-octet rule needs a /24 or longer, "
                  f"{prefix} would give two indices one octet")
        if spec.get("masquerade") and role != "backend":
            c.add(f"{where}: masquerade is the NAT of a backend segment through its gateway host")
        if gateway is not None:
            try:
                host_address(prefix, gateway, f"{where} gateway")
            except ValueError as exc:
                c.add(str(exc))
        pool = _pool(c, spec, prefix, where)
        if pool is not None and spec.get("dhcp"):
            c.add(f"{where}: dhcp and pool together; the product's DHCP server leases the "
                  "segment, or a device does")
        out[name] = Segment(
            name=name, role=role, prefix=prefix, prefix6=prefix6, pool=pool,
            vlan=c.integer(spec, "vlan", where, default=None, low=1, high=4094),
            gateway=gateway, zone=c.text(spec, "zone", where, default=None, pattern=DOTTED),
            interface_prefix=c.text(spec, "interface_prefix", where, default=None, pattern=NAME),
            dhcp=c.flag(spec, "dhcp", where),
            gateway6=_gateway6(c, spec, where),
            search=c.names(spec, "search", where, pattern=DOTTED) if "search" in spec else None,
            egress=c.text(spec, "egress", where, default=None, choices=EGRESS),
            masquerade=c.flag(spec, "masquerade", where),
            portal=_portal(c, spec, where), members=_members(c, spec, where),
            gateway_access=c.flag(spec, "gateway_access", where, default=True),
            slaac=c.flag(spec, "slaac", where), note=c.text(spec, "note", where, default=None))
    segs = list(out.values())
    zones = {s.zone for s in segs if s.zone}
    for seg in segs:
        for zone in seg.search or ():
            if zone not in zones:
                c.add(f"segment {seg.name}: search zone {zone} is no segment's zone")
    for i, a in enumerate(segs):
        for b in segs[i + 1:]:
            if a.prefix.overlaps(b.prefix):
                c.add(f"segment {a.name}: {a.prefix} overlaps segment {b.name}'s {b.prefix}")
            if a.prefix6 and b.prefix6 and a.prefix6.overlaps(b.prefix6):
                c.add(f"segment {a.name}: {a.prefix6} overlaps segment {b.name}'s {b.prefix6}")
            if a.vlan is not None and a.vlan == b.vlan:
                c.add(f"segment {a.name}: vlan {a.vlan} is segment {b.name}'s already")
    return out


def rows_of(c: Check, tables: dict[str, Any]) -> tuple[Row, ...]:
    """The attachment rows of each segment's table, as its file holds it."""
    rows = []
    for segment, data in tables.items():
        data = data or {}
        if not isinstance(data, dict):
            c.add(f"attachments {segment}: a table is a mapping of index to row")
            continue
        for key, raw in data.items():
            where = f"attachments {segment} {key}"
            if isinstance(key, bool) or not isinstance(key, int):
                c.add(f"{where}: an index is an integer")
                continue
            if not c.mapping(raw, where, ("owner",),
                             ("interface", "static", "plain", "retired", "ipv6", "mac")):
                continue
            owner = c.text(raw, "owner", where, pattern=NAME)
            ipv6 = raw.get("ipv6")
            if ipv6 is not None and ipv6 is not False and not isinstance(ipv6, str):
                c.add(f"{where}: ipv6 is false or an interface id like ::a")
                ipv6 = None
            if owner is None:
                continue
            rows.append(Row(
                segment=segment, index=key, owner=owner,
                interface=c.text(raw, "interface", where, default=None, pattern=NAME),
                static=c.flag(raw, "static", where), plain=c.flag(raw, "plain", where),
                retired=c.flag(raw, "retired", where), ipv6=ipv6,
                mac=c.mac(raw["mac"], where) if raw.get("mac") is not None else None))
    return tuple(rows)


_KEY = re.compile(r"(wan|lan|opt[1-9][0-9]*)")
# OPNsense's IPsec group: policy-based tunnels arrive on it with no assignment, and its rules
# are written there.
IPSEC_KEY = "enc0"
_PCI = re.compile(r"([0-9a-f]{4}:)?[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")
INTERFACE_KEYS = ("name", "type", "mac", "members", "parent", "bridge", "description", "mtu",
                  "dhcp", "coalesce", "match", "mode", "primary", "uplink", "role", "far_end",
                  "key", "listen_port", "peers", "static", "carries",
                  "mac_from", "shared_mac", "why", "sealed")


def _peers(c: Check, raw: Any, here: str) -> tuple[WireguardPeer, ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        c.add(f"{here}: peers is a list of {{host, allowed, endpoint?, keepalive?}}")
        return ()
    out = []
    for n, peer in enumerate(raw):
        where = f"{here} peer {n}"
        if not c.mapping(peer, where, ("host", "allowed"), ("endpoint", "keepalive")):
            continue
        endpoint = peer.get("endpoint")
        if endpoint is not None and not c.mapping(endpoint, f"{where} endpoint", (),
                                                  ("segment", "name")):
            endpoint = None
        if endpoint is not None and len(endpoint) != 1:
            c.add(f"{where} endpoint: say `segment` (the peer's address there) or `name` (one "
                  "of its public names), one of the two")
            endpoint = None
        host = c.text(peer, "host", where, pattern=NAME)
        if host:
            segments, addresses = _allowed(c, peer, where)
            out.append(WireguardPeer(
                host=host, allowed=segments,
                endpoint=c.text(endpoint, "segment", f"{where} endpoint")
                if endpoint and "segment" in endpoint else None,
                endpoint_name=c.text(endpoint, "name", f"{where} endpoint", pattern=NAME)
                if endpoint and "name" in endpoint else None,
                keepalive=c.integer(peer, "keepalive", where, default=None, low=1),
                addresses=addresses))
    return tuple(out)


def _allowed(c: Check, peer: dict, where: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """A peer's `allowed`: segment names, and `{host, segment}` for one host's address on one
    segment (the flow source's word, Ref `address`)."""
    raw = peer.get("allowed")
    if not isinstance(raw, list) or not any(isinstance(v, dict) for v in raw):
        return c.names(peer, "allowed", where), ()
    segments = c.names({"allowed": [v for v in raw if not isinstance(v, dict)]}, "allowed",
                       where)
    refs = [ref_of(c, v, f"{where} allowed", ("address",)) for v in raw if isinstance(v, dict)]
    names = [r.name for r in refs if r is not None]
    dup = sorted({n for n in names if names.count(n) > 1})
    if dup:
        c.add(f"{where}: allowed lists {', '.join(dup)} twice")
    return segments, tuple(dict.fromkeys(names))


def _static_address(c: Check, spec: dict, here: str) -> str | None:
    """network collection: an address a port holds without a segment; never with a lease."""
    value = c.text(spec, "static", here, default=None)
    if value is None:
        return None
    why = address_cidr(value)
    if why is not None:
        c.add(f"{here}: static {value!r} is not an address with its prefix length ({why})")
        return None
    if spec.get("dhcp"):
        c.add(f"{here}: static and dhcp; a port holds its address one way")
    return value


def _interface(c: Check, spec: dict, here: str) -> Interface | None:
    if not c.mapping(spec, here, ("name", "type"), INTERFACE_KEYS):
        return None
    name = c.text(spec, "name", here, pattern=NAME)
    kind = c.text(spec, "type", here, choices=INTERFACE_TYPES)
    if name is None or kind is None:
        return None
    coalesce = spec.get("coalesce")
    if coalesce is not None:
        if c.mapping(coalesce, f"{here} coalesce", ("rx_usecs", "tx_usecs")):
            coalesce = {k: c.integer(coalesce, k, f"{here} coalesce", low=0)
                        for k in ("rx_usecs", "tx_usecs")}
        else:
            coalesce = None
    match = spec.get("match")
    if match is not None:
        ok = (c.mapping(match, f"{here} match", ("driver",), ("wireless",))
              if isinstance(match, dict) and "original_name" not in match
              else c.mapping(match, f"{here} match", ("original_name",)))
        if ok and "driver" in match:
            c.text(match, "driver", f"{here} match")
            c.flag(match, "wireless", f"{here} match")
        elif ok:
            c.text(match, "original_name", f"{here} match")
        match = dict(match) if ok else None
    far_end = spec.get("far_end")
    if far_end is not None:
        if c.mapping(far_end, f"{here} far_end", ("switch", "port"), ("bundle",)):
            far_end = FarEnd(c.text(far_end, "switch", f"{here} far_end", pattern=NAME) or "",
                             str(far_end["port"]),
                             c.text(far_end, "bundle", f"{here} far_end", default=None))
        else:
            far_end = None
    key = c.text(spec, "key", here, default=None)
    if key is not None and not (_KEY.fullmatch(key) or (key == IPSEC_KEY and kind == "ipsec")):
        c.add(f"{here}: key {key!r} is wan, lan or opt<N> ({IPSEC_KEY} on an ipsec interface)")
    return Interface(
        name=name, type=kind,
        mac=c.mac(spec["mac"], here) if spec.get("mac") is not None else None,
        members=c.names(spec, "members", here),
        parent=c.text(spec, "parent", here, default=None),
        bridge=c.text(spec, "bridge", here, default=None),
        description=c.text(spec, "description", here, default=None),
        mtu=c.integer(spec, "mtu", here, default=None, low=576, high=65535),
        dhcp=c.flag(spec, "dhcp", here), coalesce=coalesce, match=match,
        mode=c.text(spec, "mode", here, default=None, choices=BOND_MODES),
        primary=c.text(spec, "primary", here, default=None),
        uplink=c.flag(spec, "uplink", here),
        role=c.text(spec, "role", here, default=None, choices=INTERFACE_ROLES),
        far_end=far_end, key=key,
        listen_port=c.integer(spec, "listen_port", here, default=None, low=1, high=65535),
        peers=_peers(c, spec.get("peers"), here), static=_static_address(c, spec, here),
        carries=c.text(spec, "carries", here, default=None, pattern=NAME),
        mac_from=c.text(spec, "mac_from", here, default=None, pattern=NAME),
        shared_mac=c.flag(spec, "shared_mac", here),
        why=c.text(spec, "why", here, default=None), sealed=c.flag(spec, "sealed", here))


def _interfaces(c: Check, raw: Any, where: str, rendered: bool = True
                ) -> tuple[Interface, ...]:
    """`rendered`: a renderer writes the host's interfaces. An appliance without a placement
    keeps its own, so nothing of the model pins a bond's MAC there."""
    if not isinstance(raw, list):
        c.add(f"{where}: interfaces is a list of {{name, type, ...}}")
        return ()
    out = []
    for n, spec in enumerate(raw):
        here = f"{where} interface {spec.get('name', n) if isinstance(spec, dict) else n}"
        iface = _interface(c, spec, here)
        if iface is not None:
            out.append(iface)
    by_name = {i.name: i for i in out}
    names = [i.name for i in out]
    for name in sorted({n for n in names if names.count(n) > 1}):
        c.add(f"{where}: interface {name} written twice")
    keys = [i.key for i in out if i.key]
    for key in sorted({k for k in keys if keys.count(k) > 1}):
        c.add(f"{where}: interface key {key} written twice")
    if sum(i.uplink for i in out) > 1:
        c.add(f"{where}: more than one interface is the uplink")
    for iface in out:
        here = f"{where} interface {iface.name}"
        for ref in (*iface.members, *(r for r in (iface.parent, iface.bridge) if r)):
            if ref not in by_name:
                c.add(f"{here}: {ref} is not an interface")
        if (iface.type == "vlan") != (iface.parent is not None):
            c.add(f"{here}: a vlan has a parent, and only a vlan")
        if (iface.type == "bond") != bool(iface.members):
            c.add(f"{here}: a bond has members, and only a bond")
        if iface.type == "bond" and not iface.mac and rendered:
            # An unpinned bond takes the MAC of whichever member enslaves first.
            c.add(f"{here}: a bond pins its MAC; give member 0's")
        if iface.type != "bond" and (iface.mode or iface.primary):
            c.add(f"{here}: mode and primary belong to a bond")
        if iface.primary and iface.primary not in iface.members:
            c.add(f"{here}: primary {iface.primary} is not a member")
        if iface.bridge and iface.bridge in by_name and by_name[iface.bridge].type != "bridge":
            c.add(f"{here}: bridge {iface.bridge} is a {by_name[iface.bridge].type}")
        if iface.type == "vlan" and iface.mac:
            c.add(f"{here}: a vlan has no MAC of its own")
        if iface.type in TUNNEL_TYPES and iface.mac:
            c.add(f"{here}: a tunnel ({iface.type}) has no NIC and no MAC of its own")
        if iface.match and iface.mac:
            c.add(f"{here}: match is for an interface without a MAC to pin by; not both")
        if iface.match and iface.type not in ("ethernet", "wireless"):
            c.add(f"{here}: only a physical port or a radio is matched")
        if iface.type == "wireless" and not (iface.mac or iface.match):
            c.add(f"{here}: a radio is pinned by its MAC or matched by its driver")
        if iface.type != "wireguard" and (iface.listen_port or iface.peers):
            c.add(f"{here}: listen_port and peers belong to a wireguard interface")
        if iface.carries and iface.type != "bridge":
            c.add(f"{here}: carries {iface.carries} on a {iface.type}; only a bridge carries a "
                  "segment")
        if iface.carries and (iface.dhcp or iface.static or iface.role):
            c.add(f"{here}: carries {iface.carries}, so it holds no address and has no role")
        if iface.sealed and iface.role != "field":
            c.add(f"{here}: sealed closes a field port; this interface has no role field")
        if iface.mac_from and iface.type != "bridge":
            c.add(f"{here}: mac_from on a {iface.type}; only a bridge takes a port's MAC")
        elif iface.mac_from and iface.mac:
            c.add(f"{here}: mac and mac_from; a bridge pins its MAC one way")
        elif iface.mac_from:
            source = by_name.get(iface.mac_from)
            if iface.mac_from not in beneath(by_name, iface.name) or source is None \
                    or not source.mac:
                c.add(f"{here}: mac_from {iface.mac_from} is no port beneath {iface.name} "
                      "with a MAC of its own")
        if iface.shared_mac and not (iface.mac and iface.type == "ethernet"):
            c.add(f"{here}: shared_mac on an interface without a MAC of its own")
        if iface.shared_mac and not iface.why:
            c.add(f"{here}: shared_mac without why; the operator says what shares it")
        if iface.why and not iface.shared_mac:
            c.add(f"{here}: why explains shared_mac and nothing else")
    return tuple(out)


def _routes(c: Check, raw: Any, where: str) -> tuple[tuple[str, str], ...]:
    if raw is None:
        return ()
    if not isinstance(raw, list):
        c.add(f"{where}: routes is a list of {{prefix, gateway}}")
        return ()
    out = []
    for n, route in enumerate(raw):
        here = f"{where} route {n}"
        if not c.mapping(route, here, ("prefix", "gateway")):
            continue
        try:
            prefix = ipaddress.ip_network(str(route["prefix"]), strict=True)
            gateway = ipaddress.ip_address(str(route["gateway"]))
        except ValueError as exc:
            c.add(f"{here}: {exc}")
            continue
        if prefix.version != gateway.version:
            c.add(f"{here}: {prefix} and gateway {gateway} are of two families")
            continue
        out.append((str(prefix), str(gateway)))
    return tuple(out)


def _pci(c: Check, data: dict, key: str, where: str) -> tuple[str, ...]:
    out = []
    for value in c.names(data, key, where):
        if not _PCI.fullmatch(value):
            c.add(f"{where}: {key} {value!r} is not a PCI address like 0000:41:00.0")
            continue
        out.append(value if value.count(":") == 2 else f"0000:{value}")
    return tuple(out)


def bios_of(c: Check, raw: Any, where: str) -> dict[str, Any]:
    if raw is None:
        return {}
    if not c.mapping(raw, f"{where} bios", (), tuple(sorted(BIOS_KEYS))):
        return {}
    for key, value in raw.items():
        if not isinstance(value, (bool, int, str)):
            c.add(f"{where} bios: {key} is a plain value")
    return dict(raw)


def _params(c: Check, raw: Any, where: str) -> dict[str, Any]:
    """A host's per-host role values; checked against the roles once the catalogue is known."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        c.add(f"{where}: params is a mapping of <role>.<option> to value")
        return {}
    return dict(raw)


def _login(c: Check, raw: Any, where: str) -> dict[str, Any] | None:
    if raw is None:
        return None
    here = f"{where} login"
    if not c.mapping(raw, here, ("user", "become"), ("requiretty",)):
        return None
    return {"user": c.login(raw, "user", here) or "",
            "become": c.text(raw, "become", here, choices=BECOME) or "none",
            "requiretty": c.flag(raw, "requiretty", here)}


def _reach(c: Check, raw: Any, where: str) -> str | None:
    if raw is None or not c.mapping(raw, f"{where} reach", ("via",)):
        return None
    return c.text(raw, "via", f"{where} reach", pattern=NAME)


def _roaming(c: Check, raw: Any, where: str) -> RoamingUplink | None:
    here = f"{where} roaming_uplink"
    if raw is None or not c.mapping(raw, here, (), ("wired", "wireless", "away")):
        return None
    found = RoamingUplink(c.flag(raw, "wired", here), c.flag(raw, "wireless", here),
                          c.flag(raw, "away", here))
    if not (found.wired or found.wireless):
        c.add(f"{here}: says neither wired nor wireless; an uplink of neither kind takes nothing")
    return found


HOST_KEYS = ("classes", "hardware", "interfaces", "names", "placement", "routes",
             "default_route", "accept_ra", "passthrough", "kernel_hold", "network_managed",
             "disposable", "bios", "presence", "secrets", "params", "login", "reach", "parked",
             "planned", "os", "kernel", "console", "resolver", "realm", "serial", "board_serial",
             "note", "roaming_uplink", "subscription", "outbound", "part")


def host_of(c: Check, name: str, path: Path) -> Host | None:
    where = f"host {name}"
    if not named(c, name, where):
        return None
    data = read_yaml(path)
    if not c.mapping(data, where, ("kind",), HOST_KEYS):
        return None
    kind = c.text(data, "kind", where, choices=HOST_KINDS)
    extra = []
    raw_names = data.get("names") or []
    if not isinstance(raw_names, list):
        c.add(f"{where}: names is a list of {{name, at}}")
        raw_names = []
    for entry in raw_names:
        if c.mapping(entry, f"{where} names", ("name",), ("at", "retired", "public", "zoned",
                                                       "vpn")):
            label = c.text(entry, "name", f"{where} names", pattern=DOTTED)
            if label:
                here = f"{where} name {label}"
                extra.append(ExtraName(label, c.text(entry, "at", here, default=None),
                                       c.flag(entry, "retired", here),
                                       c.flag(entry, "public", here),
                                       c.flag(entry, "zoned", here), c.flag(entry, "vpn", here)))
    placement = cloud = None
    if data.get("placement") is not None and data.get("kind") == "cloud_vm":
        cloud = cloud_placement_of(c, data["placement"], name, where)
    elif data.get("placement") is not None:
        placement = placement_of(c, data["placement"], data.get("kind"), where)
    console = data.get("console")
    console_via = None
    if console is not None and c.mapping(console, f"{where} console", ("via",)):
        console_via = c.text(console, "via", f"{where} console", pattern=NAME)
    realm_name, reenrol = None, False
    raw_realm = data.get("realm")
    if raw_realm is not None and c.mapping(raw_realm, f"{where} realm", (), ("name", "reenrol")):
        realm_name = c.text(raw_realm, "name", f"{where} realm", default=None, pattern=DOTTED)
        if realm_name is not None and "." not in realm_name:
            c.add(f"{where} realm: name {realm_name} is the host's whole name in the realm, "
                  "its domain included")
            realm_name = None
        reenrol = c.flag(raw_realm, "reenrol", f"{where} realm")
    hold = data.get("kernel_hold")
    if hold is not None:
        if c.mapping(hold, f"{where} kernel_hold", ("series", "reason")):
            hold = {k: str(hold[k]) for k in ("series", "reason")}
        else:
            hold = None
    if kind is None:
        return None
    return Host(
        name=name, kind=kind, classes=c.names(data, "classes", where),
        hardware=c.text(data, "hardware", where, default=None),
        interfaces=(_interfaces(c, data["interfaces"], where,
                                rendered=not (kind == "appliance" and placement is None))
                    if "interfaces" in data else None),
        names=tuple(extra), placement=placement,
        routes=_routes(c, data.get("routes"), where),
        default_route=c.text(data, "default_route", where, default=None, pattern=NAME),
        accept_ra=c.flag(data, "accept_ra", where, default=True),
        passthrough=_pci(c, data, "passthrough", where), kernel_hold=hold,
        # A cloud VM keeps the provider's network: the product writes none on it.
        network_managed=c.flag(data, "network_managed", where,
                               default=data.get("kind") != "cloud_vm"),
        disposable=c.flag(data, "disposable", where),
        bios=bios_of(c, data.get("bios"), where),
        presence=c.text(data, "presence", where, default=None, choices=PRESENCE),
        outbound=c.text(data, "outbound", where, default=None, choices=OUTBOUND),
        secrets=pointers_of(c, data.get("secrets"), where),
        params=_params(c, data.get("params"), where),
        kernel=kernel_block(c, data.get("kernel"), where,
                            ("flavour", "isolated_cpus", "cmdline")),
        login=_login(c, data.get("login"), where),
        reach=_reach(c, data.get("reach"), where),
        parked=c.flag(data, "parked", where), planned=c.flag(data, "planned", where),
        cloud=cloud,
        os=c.text(data, "os", where, default=None, pattern=OS_KEY), console_via=console_via,
        resolver=c.text(data, "resolver", where, default=None, pattern=NAME),
        realm_name=realm_name, reenrol=reenrol,
        serial=_serial(c, data, "serial", where),
        board_serial=_serial(c, data, "board_serial", where),
        note=c.text(data, "note", where, default=None),
        roaming_uplink=_roaming(c, data.get("roaming_uplink"), where),
        subscription=c.flag(data, "subscription", where),
        part=c.text(data, "part", where, default=None, pattern=SITE_NAME))


def _serial(c: Check, data: dict, key: str, where: str) -> str | None:
    """intake: a serial is text, quoted where YAML would read a number."""
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        c.add(f"{where}: {key} is a non-empty string; quote it")
        return None
    return value


def validate_planned(c: Check, site: Site) -> None:
    """A planned host is one that is not there yet, so nothing that is reached may depend on
    it to be reached: not a parked or a device host (the states exclude each other), and no
    host reached through it (a guest's node, a play target's carrier) installed before it."""
    for host in site.hosts.values():
        if host.planned and host.parked:
            c.add(f"host {host.name}: planned and parked; a host is one or the other "
                  "(parked: kept out of every derived set, planned: kept in them)")
        if host.planned and host.kind == "device":
            c.add(f"host {host.name}: a device is no host of a run, so it is never planned")
        carrier = host.placement.parent if host.placement is not None else host.reach
        if carrier in site.hosts and site.hosts[carrier].planned and not host.planned:
            c.add(f"host {host.name}: reached through {carrier}, which is planned; plan "
                  f"{host.name} too, or install {carrier} first")


def validate_consoles(c: Check, site: Site) -> None:
    """A console hangs on a site host's serial port, never on itself."""
    for host in site.hosts.values():
        via = host.console_via
        if via is None:
            continue
        if via not in site.hosts:
            c.add(f"host {host.name}: console via {via} is no host of the site")
        elif via == host.name:
            c.add(f"host {host.name}: console via itself; name the host whose serial port it "
                  "hangs on")


def with_default_os(c: Check, site: Site) -> Site:
    """The site with `default_os` on every managed host that states no `os`, parked ones
    included, so that every reader of `Host.os` takes one resolved value. A key no table
    holds is refused here once and given to no host."""
    key, cat = site.info.default_os, site.catalogue
    if key is None:
        return site
    if key not in cat.os_definitions:
        c.add(os_unknown(cat, key, "site.yml default_os"))
        return site
    return replace(site, hosts={
        name: replace(host, os=key, os_defaulted=True)
        if host.os is None and MANAGED in expand_classes(cat, host.classes) else host
        for name, host in site.hosts.items()})


def validate_hosts(c: Check, site: Site) -> None:
    cat = site.catalogue
    vmids: dict[int, str] = {}
    for host in site.hosts.values():
        where = f"{host.kind} {host.name}"
        for cls in host.classes:
            if cls not in cat.classes:
                c.add(f"{where}: class {cls} is not in the catalogue")
        for cls in sorted(expand_classes(cat, host.classes)):
            spec = cat.classes.get(cls)
            if spec and spec.kinds is not None and host.kind not in spec.kinds:
                c.add(f"{where}: class {cls} is for {', '.join(spec.kinds)}, not {host.kind}")
        if host.hardware is not None:
            hardware = cat.hardware.get(host.hardware)
            if hardware is None:
                c.add(f"{where}: hardware {host.hardware} is not in the catalogue")
            else:
                if hardware.bmc is None and any(i.name == BMC_INTERFACE
                                                for i in host.interfaces or ()):
                    c.add(f"{where}: interface {BMC_INTERFACE}, but hardware {hardware.name} "
                          "has no BMC")
                for key, value in sorted(host.bios.items()):
                    if key in hardware.bios and hardware.bios[key] != value:
                        c.add(f"{where}: bios {key} {value!r} contradicts hardware "
                              f"{hardware.name}, which requires {hardware.bios[key]!r}")
        elif host.bios:
            c.add(f"{where}: a BIOS policy needs the host's hardware profile")
        role_values(c, cat.roles, host.params, where)
        managed = MANAGED in expand_classes(cat, host.classes)
        if host.os is None:
            if managed and site.info.default_os is None:
                c.add(f"{where}: managed, so it states os: <definition> in its host file or "
                      "takes default_os: <definition> of site.yml, which states none "
                      f"({', '.join(sorted(cat.os_definitions))})")
        elif host.os not in cat.os_definitions:
            c.add(os_unknown(cat, host.os, where))
        elif managed:
            family = cat.os_families[cat.os_definitions[host.os].family]
            for cls in sorted(expand_classes(cat, host.classes)):
                spec = cat.classes.get(cls)
                # A family nothing ships and nothing resembles gets what the site's classes
                # name; every other one must find its key.
                if spec and spec.os_profiles and (
                        family.collection is not None or family.like is not None
                ) and family.name not in spec.os_profiles and family.like not in spec.os_profiles:
                    c.add(f"{where}: class {cls} has profiles for "
                          f"{', '.join(sorted(spec.os_profiles))}, none for family {family.name}"
                          + (f" ({os_stated(host)}; the host file may state its own os)"
                             if host.os_defaulted else ""))
        if managed and (host.login is not None or host.reach is not None):
            c.add(f"{where}: login and reach are for a play target outside the converge; a "
                  "managed host is reached as root by the converge")
        if host.reach is not None and host.reach not in site.hosts:
            c.add(f"{where}: reach via {host.reach}, which is no host")
        if host.reach is not None and host.login is None:
            c.add(f"{where}: reach without login; a carrier hop needs the login it leads to")
        if host.passthrough and host.kind != "machine":
            c.add(f"{where}: passthrough belongs to a machine")
        if host.disposable and host.kind == "device":
            c.add(f"{where}: a device is not converged, so not disposable")
        if host.kind in GUEST_KINDS and host.placement is None:
            c.add(f"{where}: a {host.kind} needs a placement")
        if host.kind not in (*GUEST_KINDS, "appliance") and host.placement is not None:
            c.add(f"{where}: only a container, a vm or a router VM has a placement")
        if host.placement is not None:
            parent = site.hosts.get(host.placement.parent)
            if parent is None:
                c.add(f"{where}: placement parent {host.placement.parent} is no host")
            elif parent.kind not in ("machine", "cloud_vm") or not any(
                    cat.classes[cls].guests for cls in expand_classes(cat, parent.classes)
                    if cls in cat.classes):
                c.add(f"{where}: parent {parent.name} is no machine or cloud VM of a class that "
                      "carries guests")
            other = vmids.setdefault(host.placement.vmid, host.name)
            if other != host.name:
                c.add(f"{where}: vmid {host.placement.vmid} is {other}'s already")
    # One MAC on two hosts is a refusal unless both NIC rows carry `shared_mac` and
    # the hosts share no segment (a licence hostid on two L2 domains): the operator's
    # acknowledgement, never a default. An attachment row's MAC never shares.
    macs: dict[str, tuple[str, str | None, bool]] = {}
    segments_of_host: dict[str, set[str]] = {}
    for row in site.rows:
        segments_of_host.setdefault(row.owner, set()).add(row.segment)

    def seen(mac: str, here: str, host: str | None = None, shared: bool = False) -> None:
        other = macs.setdefault(mac, (here, host, shared))
        if other[0] == here:
            return
        common = sorted(segments_of_host.get(other[1] or "", set())
                        & segments_of_host.get(host or "", set()))
        if other[2] and shared and not common:
            return
        why = (f"; both carry shared_mac, yet the hosts share segment {', '.join(common)}"
               if other[2] and shared else "; shared_mac with a why on both rows admits it "
               "where the hosts share no segment")
        c.add(f"duplicate mac {mac}: {other[0]} and {here}{why}")

    for host in site.hosts.values():
        for iface in host.interfaces or ():
            # A bridge or a bond carries a member's MAC: no duplicate.
            if iface.mac and iface.type == "ethernet":
                seen(iface.mac, f"{host.kind} {host.name} interface {iface.name}", host.name,
                     iface.shared_mac)
    for row in site.rows:
        if row.mac:
            seen(row.mac, f"attachments {row.segment} {row.index} ({row.owner})", row.owner)


