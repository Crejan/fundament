"""The appliance as the OPNsense converge takes it: items, service roots, subnet patches.

Each item is {uuid, description, fields}, its uuid derived from a seed: `setBase` upserts a
caller's uuid, so the seed IS the item's identity, and a changed seed writes a second item.
Field names are the appliance's own, spelled as its config export spells them; a list field
is joined by lines at the last step, the converge's, since no bound string spans a line. Rules are
`flows_between_segments` with the box's own inbound set, in their order: `quick` means first match
wins, so `sequence` is the policy; it is sent and never compared.
"""

from __future__ import annotations

import hashlib
import ipaddress
import re
from collections import Counter
from dataclasses import dataclass, replace
from typing import Any

from . import dns_zone
from .entities import PortRange, Site
from .errors import ModelError
from .load_net import IPSEC_KEY
from .masquerade import tunnel_sources, tunnel_toward
from .policy import Rule, flows_between_segments, nat, routed_segments
from .query import dhcp_pool, live_names, public_names
from .resolve import host_addresses, router, site_addresses
from .servers import dhcp_options, segment_resolvers
from .vpn import box_segments, segment_domain

_ACTIONS = {"allow": "pass", "deny": "block", "reject": "reject"}
_PROTOS = {"tcp": "TCP", "udp": "UDP", "tcp/udp": "TCP/UDP", "icmp": "ICMP",
           "icmpv6": "IPV6-ICMP", "esp": "ESP", "any": "any"}
_FAMILIES = {(4,): "inet", (6,): "inet6", (4, 6): "inet46"}
_ICMP_TYPES = {"echo-request": "echoreq", "echo-reply": "echorep"}
_ALIAS = re.compile(r"[^A-Za-z0-9_]")
# An alias name is at most 32 characters, its digest what keeps two flows' apart.
_ALIAS_DIGEST = 8
# What makes a NAT row the same row on the appliance: interface, match and translation.
_OUTBOUND_IDENTITY = ("interface", "ipprotocol", "protocol", "source_net", "destination_net",
                      "destination_port", "target")
_FORWARD_IDENTITY = ("interface", "ipprotocol", "protocol", "source.network",
                     "destination.network", "destination.port", "target", "local-port")
# Both services default to off and to no interface, so without these the subnets and overrides
# would stand with nobody answering. The whole node: an omitted key keeps what the box had.
UNBOUND_GENERAL = {"enabled": "1", "port": "53", "dnssec": "0", "local_zone_type": "transparent",
                   "regdhcp": "0", "regdhcpstatic": "0"}
SOURCE_NAT = {"snat_mode": "hybrid"}
# No instance starts while the service is off.
WIREGUARD_GENERAL = {"enabled": "1"}
KEA_GENERAL = {"enabled": "1", "valid_lifetime": "4000", "fwrules": "1", "manual_config": "0",
               "dhcp_socket_type": "raw"}


def opnsense_uuid(seed: str) -> str:
    """A deterministic uuid OPNsense takes as its own. The upsert validates with `Type::isUUID`,
    whose regex is RFC 4122 version 4 and nothing else, so the digest is laid out with the
    version and the variant nibble forced; a version 5 hash is rejected."""
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return "-".join((digest[0:8], digest[8:12], "4" + digest[12:15],
                     "89ab"[int(digest[15], 16) % 4] + digest[16:19], digest[19:31]))


def opnsense_refid(seed: str) -> str:
    """A trust item's reference, what an IPsec local or remote names it by: 13 hex digits,
    the shape OPNsense mints with uniqid() and its mask takes. The caller's value stands, so
    the reference is derived like the uuid and nothing is read back to resolve it."""
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:13]


def served_segments(site: Site, host: str) -> dict[str, str]:
    """Segment -> the appliance's interface key on it: every segment it gateways, in the host's
    interface order. A gateway on an interface without a key fails."""
    h = site.hosts[host]
    table = {i.name: i for i in h.interfaces or ()}
    addrs = site_addresses(site)
    out: dict[str, str] = {}
    for seg in site.segments:
        rec = router(site, addrs, seg)
        if rec is None or rec.owner != host:
            continue
        iface = table.get(rec.interface or "")
        if iface is None or iface.key is None:
            raise ModelError([f"{host}: gateway of {seg} on {rec.interface}, which has no key"])
        out[seg] = iface.key
    return out


def attached_segments(site: Site, host: str) -> dict[str, str]:
    """Segment -> the appliance's interface key on it: every segment it holds an address on
    through a keyed interface, gateway or not (an uplink's listeners)."""
    keys = {i.name: i.key for i in site.hosts[host].interfaces or () if i.key}
    out = {r.segment: keys[r.interface] for r in host_addresses(site_addresses(site), host)
           if r.interface in keys}
    return {**out, **served_segments(site, host)}


def _item(seed: str, tag: str, label: str, fields: dict[str, Any],
          descr: str = "description") -> dict[str, Any]:
    description = f"{tag} {label}"
    return {"uuid": opnsense_uuid(seed), "description": description,
            "fields": {**fields, descr: description}}


def _alias(prefix: str, tag: str, label: str, kind: str, members: tuple[str, ...],
           aliases: dict[str, dict[str, Any]]) -> str:
    """A list as a named alias, one per distinct content."""
    digest = hashlib.sha256("\n".join(members).encode("utf-8")).hexdigest()[:_ALIAS_DIGEST]
    name = f"{_ALIAS.sub('_', label)[:32 - _ALIAS_DIGEST - 1]}_{digest}"
    aliases.setdefault(name, _item(f"{prefix}alias-{name}", tag, f"{label} ({kind})", {
        "enabled": "1", "name": name, "type": kind, "content": list(members)}))
    return name


def _network(prefix: str, tag: str, flow: str, networks: tuple[str, ...],
             aliases: dict[str, dict[str, Any]]) -> str:
    if not networks:
        return "any"
    if len(networks) == 1:
        return networks[0]
    return _alias(prefix, tag, flow, "network", networks, aliases)


def portal_table(site: Site, segment: str) -> str:
    """The captive portal's table of signed-in clients, an alias OPNsense keeps per zone."""
    return f"__captiveportal_zone_{(site.segments[segment].portal or {}).get('zone_id', 0)}"


@dataclass(frozen=True)
class _Cell:
    """One appliance rule in the making: the policy rule it started from (its flags), where it
    sits, and the match the merges widen. A merge only joins cells whose cross product is the
    union of what they matched: ports, protocols and families never meet a wrong partner, and
    interfaces join only where their sources are identical, so no merge admits a new match."""
    at: int  # the first policy rule's place: blocks stay before the passes
    run: int  # the run of one flow's rules, contiguous in the policy order
    rule: Rule
    kind: str  # out, any, listen or pass: the box's own traffic and listeners stay apart
    segments: tuple[str | None, ...]
    families: tuple[int, ...]
    proto: str
    ports: tuple[PortRange, ...]
    sources: tuple[str, ...]
    destinations: tuple[str, ...]
    exclude: tuple[str, ...]


def _flags(c: _Cell) -> tuple[Any, ...]:
    """What never merges: one flow run, its kind, action, log, portal, ICMP types, name."""
    r = c.rule
    return (c.run, c.kind, r.flow, r.action, r.outbound, r.log, r.portal, r.icmp_types, r.fqdn)


def _union(*parts: tuple[Any, ...]) -> tuple[Any, ...]:
    return tuple(dict.fromkeys(x for p in parts for x in p))


def _fold(cells: list[_Cell], key, merge) -> list[_Cell]:
    """Cells grouped by `key` (None: alone) and each group joined by `merge`, in policy order."""
    groups: dict[Any, list[_Cell]] = {}
    for c in cells:
        k = key(c)
        groups.setdefault(("alone", c.at) if k is None else (_flags(c), k), []).append(c)
    out = [merge(g) if len(g) > 1 else g[0] for g in groups.values()]
    return sorted(out, key=lambda c: c.at)


def _merge_ports(g: list[_Cell]) -> _Cell:
    return replace(g[0], ports=tuple(sorted(_union(*(c.ports for c in g)),
                                            key=lambda p: (p.first, p.last))))


def _merge_protos(g: list[_Cell]) -> _Cell:
    return replace(g[0], proto="tcp/udp")


def _merge_families(g: list[_Cell]) -> _Cell:
    return replace(g[0], families=(4, 6), sources=_union(*(c.sources for c in g)),
                   destinations=_union(*(c.destinations for c in g)),
                   exclude=_union(*(c.exclude for c in g)))


def _merge_segments(g: list[_Cell]) -> _Cell:
    return replace(g[0], segments=_union(*(c.segments for c in g)))


def _merged(cells: list[_Cell]) -> list[_Cell]:
    """Ports, then TCP with UDP, then IPv4 with IPv6, then interfaces."""
    cells = _fold(cells, lambda c: (c.segments, c.families, c.proto, c.sources, c.destinations,
                                    c.exclude) if c.proto in ("tcp", "udp") and c.ports else None,
                  _merge_ports)
    cells = _fold(cells, lambda c: (c.segments, c.families, c.ports, c.sources, c.destinations,
                                    c.exclude) if c.proto in ("tcp", "udp") else None,
                  _merge_protos)
    # Each family's own sources and destinations in one alias: a packet of one family never
    # matches the other's networks, so the union is exact. Both sides any, or both addressed;
    # one cell per family, or two destinations of one family would meet the other's sources.
    by_family = Counter((_flags(c), c.segments, c.proto, c.ports, c.families) for c in cells)
    cells = _fold(cells, lambda c: (c.segments, c.proto, c.ports, bool(c.sources),
                                    bool(c.destinations), bool(c.exclude))
                  if by_family[(_flags(c), c.segments, c.proto, c.ports, c.families)] == 1
                  else None, _merge_families)
    return _fold(cells, lambda c: (c.families, c.proto, c.ports, c.destinations, c.exclude,
                                   c.sources) if c.kind in ("pass", "listen") else None,
                 _merge_segments)


def _port(p: PortRange) -> str:
    return str(p).replace("-", ":")


def _rule_fields(site: Site, c: _Cell, sequence: int, interface: str, prefix: str, tag: str,
                 aliases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rule = c.rule
    ports = (_port(c.ports[0]) if len(c.ports) == 1 else
             _alias(prefix, tag, f"{rule.flow}_ports", "port", tuple(map(_port, c.ports)),
                    aliases) if c.ports else "")
    fields: dict[str, Any] = {
        "enabled": "1", "statetype": "keep", "quick": "1", "interfacenot": "0",
        "direction": "out" if rule.outbound else "in", "sequence": str(sequence),
        "action": _ACTIONS[rule.action],
        "interface": interface, "ipprotocol": _FAMILIES[c.families],
        "protocol": _PROTOS[c.proto], "source_net": _network(prefix, tag, rule.flow,
                                                             c.sources, aliases),
        "source_not": "0", "destination_net": _network(prefix, tag, rule.flow, c.destinations,
                                                       aliases),
        "destination_not": "0", "destination_port": ports, "log": "1" if rule.log else "0"}
    if c.exclude:
        # Every address but these: the internet is what the site's own prefixes are not.
        fields["destination_net"] = _alias(prefix, tag, f"{rule.flow}_not", "network",
                                           c.exclude, aliases)
        fields["destination_not"] = "1"
    if rule.fqdn:
        # A host alias holds names; the appliance resolves them, both families in one.
        fields["destination_net"] = _alias(prefix, tag, rule.flow, "host", (rule.fqdn,),
                                           aliases)
    if rule.portal:
        fields["source_net"] = portal_table(site, rule.portal)
    if rule.icmp_types:
        fields["icmptype"] = ",".join(_ICMP_TYPES.get(t, t) for t in rule.icmp_types)
    return fields


def rules_and_aliases(site: Site, host: str, tag: str, prefix: str,
                      aliases: dict[str, dict[str, Any]] | None = None
                      ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(the rule items, in `sequence` order from 1; the aliases they name). A rule on an
    interface the appliance holds an address on without gatewaying it is the box's own
    listener there. One flow's rules join into as few items as the appliance expresses
    (_merged); the order between flows stays the policy's."""
    served = served_segments(site, host)
    # Not where another appliance gateways: the crossing there is that one's.
    routed = set(routed_segments(site))
    attached = {s: k for s, k in attached_segments(site, host).items()
                if s in served or s not in routed}
    every = ",".join(dict.fromkeys(served.values()))
    # The box's own traffic leaves by whichever interface routes to the destination.
    leaving = ",".join(dict.fromkeys(attached.values()))
    own = {str(ipaddress.ip_interface(v).ip) for a in host_addresses(site_addresses(site), host)
           for v in (a.address, a.address6) if v}
    aliases = {} if aliases is None else aliases
    cells: list[_Cell] = []
    run, last = 0, None
    for at, rule in enumerate(flows_between_segments(site, own=host)):
        if rule.interface is not None and rule.interface not in attached:
            continue
        if rule.flow != last:
            run, last = run + 1, rule.flow
        listens = rule.destinations and all(
            str(ipaddress.ip_network(d).network_address) in own for d in rule.destinations)
        kind = ("out" if rule.outbound else "any" if rule.interface is None
                else "listen" if listens or rule.interface not in served else "pass")
        cells.append(_Cell(at, run, rule, kind, (rule.interface,), (rule.family,), rule.proto,
                           (rule.ports,) if rule.ports else (), rule.sources, rule.destinations,
                           rule.exclude))
    cells = _merged(cells)
    seeds = [_seed(c) for c in cells]
    twice = {s for s, n in Counter(seeds).items() if n > 1}
    rules: list[dict[str, Any]] = []
    for sequence, (c, seed) in enumerate(zip(cells, seeds, strict=True), start=1):
        if seed in twice:
            # One flow, kind, family set and protocol twice: what tells them apart is where
            # they apply and what they match.
            seed += "-" + hashlib.sha256(repr((c.segments, c.ports, c.destinations,
                                               c.exclude)).encode()).hexdigest()[:8]
        interface = (leaving if c.rule.outbound else every if c.kind == "any" else
                     ",".join(dict.fromkeys(attached[s] for s in c.segments)))
        where = ("out" if c.rule.outbound else "any" if c.kind == "any"
                 else ",".join(c.segments))
        what = c.proto + (f"-{','.join(map(str, c.ports))}" if c.ports else "")
        rules.append(_item(f"{prefix}{seed}", tag, f"{c.rule.flow} {where} {what}",
                           _rule_fields(site, c, sequence, interface, prefix, tag, aliases)))
    return rules, list(aliases.values())


def _seed(c: _Cell) -> str:
    """By what the rule is, not by its place or its ports, so a flow added above keeps the
    others' items and a port added to a flow rewrites its item in place."""
    direction = "out" if c.rule.outbound else "in"
    return (f"rule-{c.rule.flow}-{direction}-{''.join(map(str, c.families))}-"
            f"{c.proto.replace('/', '')}")


def _leaves_site(site: Site, rule: Rule) -> bool:
    """An IPv4 pass toward an address outside the site: the internet, a name, a foreign
    row's prefix."""
    if rule.family != 4 or rule.action != "allow":
        return False
    if rule.exclude or rule.fqdn or not rule.destinations:
        return True
    own = [s.prefix for s in site.segments.values()]
    return any(not any(ipaddress.ip_network(d).subnet_of(p) for p in own)
               and not ipaddress.ip_network(d).is_multicast for d in rule.destinations)


def public_interfaces(site: Site, host: str) -> dict[str, str]:
    """Segment -> key of the appliance's interfaces on a `public` segment: where the site
    leaves for the internet."""
    return {s: k for s, k in attached_segments(site, host).items()
            if site.segments[s].role == "public"}


def _sources(prefix: str, tag: str, label: str, sources: tuple[str, ...],
             aliases: dict[str, dict[str, Any]]) -> str:
    return _network(prefix, tag, label, sources, aliases) if sources else "any"


def outbound(site: Site, host: str, tag: str, prefix: str,
             aliases: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Source NAT: each served segment with a pass out of the site, masqueraded on every
    public interface (the interface's address: an empty target); each forward the
    appliance publishes into a tunnel, masqueraded on the tunnel, so the reply comes back
    through it rather than by the listener's own default route; each pass into a WireGuard
    tunnel from a source its spokes do not route back, masqueraded on the tunnel. IPv4 only."""
    served = served_segments(site, host)
    leaving = list(dict.fromkeys(
        r.interface for r in flows_between_segments(site, own=host)
        if r.interface in served and _leaves_site(site, r)))
    out = []
    for seg in leaving:
        if site.segments[seg].role == "public":
            continue
        for public, key in public_interfaces(site, host).items():
            out.append(_item(f"{prefix}snat-{seg}-{public}", tag, f"{seg} out {public}", {
                "enabled": "1", "nonat": "0", "interface": key, "ipprotocol": "inet",
                "protocol": "any", "source_net": str(site.segments[seg].prefix),
                "source_not": "0", "destination_net": "any", "destination_not": "0",
                "target": "", "log": "0"}))
    own = {a.address for a in host_addresses(site_addresses(site), host)}
    for n in nat(site, host):
        if n.kind != "dnat" or n.to_address in own:
            continue
        segment = next(a.segment for a in site_addresses(site) if a.address == n.to_address)
        tunnel = tunnel_toward(site, host, segment, n.to_address)
        if tunnel is None:
            continue
        label = f"{n.service} {n.proto} {n.port} into {tunnel}"
        out.append(_item(f"{prefix}snat-forward-{n.service}-{n.segment}-{n.proto}-{n.port}",
                         tag, label, {
            "enabled": "1", "nonat": "0", "interface": tunnel, "ipprotocol": "inet",
            "protocol": n.proto.upper(),
            "source_net": _sources(prefix, tag, f"{n.service}_from", n.sources, aliases),
            "source_not": "0", "destination_net": n.to_address, "destination_not": "0",
            "destination_port": str(n.to_port), "target": "", "log": "0"}))
    for flow, tunnel, source, dest in tunnel_sources(site, host):
        out.append(_item(f"{prefix}snat-tunnel-{flow}-{tunnel}-{source}-{dest}", tag,
                         f"{flow} {source} into {tunnel}", {
            "enabled": "1", "nonat": "0", "interface": tunnel, "ipprotocol": "inet",
            "protocol": "any", "source_net": source, "source_not": "0",
            "destination_net": dest, "destination_not": "0", "target": "", "log": "0"}))
    return _numbered(_unique(out, _OUTBOUND_IDENTITY))


def forwards(site: Site, host: str, tag: str, prefix: str,
             aliases: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Destination NAT: each forward that names the appliance, its published port on the
    appliance's address on the forward's segment to the listener, on that segment's interface
    and on each further segment's it is taken on (an IPsec pool's: the IPsec group). `pass`
    lets the redirected traffic through, so no filter rule is written beside it."""
    attached = attached_segments(site, host)
    dnats = [n for n in nat(site, host) if n.kind == "dnat"]
    # A forward taken on several segments names the segment in each one's description.
    several = {k for k, v in Counter((n.service, n.proto, n.port) for n in dnats).items()
               if v > 1}
    out = []
    for n in dnats:
        if n.segment not in attached:
            raise ModelError([f"host {host}: forward of {n.service} on {n.segment}, where no "
                              "interface of the appliance has a key"])
        on = f" on {n.segment}" if (n.service, n.proto, n.port) in several else ""
        out.append(_item(f"{prefix}dnat-{n.service}-{n.segment}-{n.proto}-{n.port}", tag,
                         f"{n.service} {n.proto} {n.port}{on}", {
            "disabled": "0", "nordr": "0", "interface": attached[n.segment],
            "ipprotocol": "inet", "protocol": n.proto,
            "source.network": _sources(prefix, tag, f"{n.service}_from", n.sources, aliases),
            "source.not": "0", "destination.network": n.address,
            "destination.port": str(n.port), "destination.not": "0",
            "target": n.to_address, "local-port": str(n.to_port), "pass": "pass",
            "log": "0"}, descr="descr"))
    return _numbered(_unique(out, _FORWARD_IDENTITY))


def _unique(items: list[dict[str, Any]], identity: tuple[str, ...]) -> list[dict[str, Any]]:
    """The first item per identity: two segments behind one interface key (two IPsec pools on
    the IPsec group) derive the same row, which the appliance holds once."""
    seen: set[tuple[Any, ...]] = set()
    out = []
    for item in items:
        key = tuple(item["fields"].get(k) for k in identity)
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def _numbered(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(i, fields=dict(i["fields"], sequence=str(n)))
            for n, i in enumerate(items, start=1)]


def hosts(site: Site, tag: str, prefix: str) -> list[dict[str, Any]]:
    """An Unbound override per live name of the site, seeded by its FQDN."""
    out = []
    for name in live_names(site):
        hostname, _, domain = name.fqdn.partition(".")
        out.append(_item(f"{prefix}host-{name.fqdn}", tag, name.fqdn, {
            "enabled": "1", "hostname": hostname, "domain": domain, "rr": "A",
            "server": name.address}))
    return out


def zone_forwards(site: Site, host: str, tag: str, prefix: str) -> list[dict[str, Any]]:
    """dns-zone: a query forward per zone and server address, where the box is a resolver.
    The appliance's Unbound marks a forwarded domain insecure and private by itself."""
    out = []
    for zone in dns_zone.forwards(site, host):
        for address in zone.addresses:
            out.append(_item(f"{prefix}zone-{zone.fqdn}-{address}", tag,
                             f"{zone.fqdn} {address}", {
                "enabled": "1", "type": "forward", "domain": zone.fqdn, "server": address,
                "port": "53", "verify": "", "forward_tcp_upstream": "0",
                "forward_first": "0"}))
    return out


def subnet_uuid(segment: str, prefix: str) -> str:
    return opnsense_uuid(f"{prefix}subnet-{segment}")


def _boot(site: Site, segment: str) -> dict[str, str]:
    """The fields that put UEFI network boot on the segment's next server without a proxy-DHCP.
    match-client-id off: firmware, EFI shell, installer and OS each present another client-id for
    one MAC, and Kea would hold the reserved address for the previous one for a whole lease."""
    options = dhcp_options(site, segment)
    if options.next_server is None:
        return {}
    files = dict(options.boot_files)
    boot_file = files.get("efi") or next(iter(files.values()), "")
    return {"next_server": options.next_server, "option_data.boot_file_name": boot_file,
            "match-client-id": "0"}


def subnets(site: Site, host: str, tag: str, prefix: str) -> list[dict[str, Any]]:
    """A Kea subnet per served segment that leases."""
    out = []
    for seg in served_segments(site, host):
        spec = site.segments[seg]
        if not spec.dhcp:
            continue
        options = dhcp_options(site, seg)
        data = {"routers": options.routers or "",
                "domain_name_servers": ",".join(options.dns), "ntp_servers": ",".join(options.ntp),
                "domain_name": options.domain_name or "", "domain_search": ",".join(options.search)}
        fields: dict[str, Any] = {
            "subnet": str(spec.prefix), "option_data": data,
            "pools": [f"{a} - {b}" for a, b in dhcp_pool(site, seg)]}
        boot = _boot(site, seg)
        if boot:
            data["boot_file_name"] = boot["option_data.boot_file_name"]
            fields.update({"next_server": boot["next_server"],
                           "match-client-id": boot["match-client-id"]})
        out.append({"uuid": subnet_uuid(seg, prefix), "description": f"{tag} {seg}",
                    "fields": {**fields, "description": f"{tag} {seg}"}})
    return out


def reservations(site: Site, host: str, tag: str, prefix: str) -> list[dict[str, Any]]:
    """A reservation per leasing attachment on a served segment; the seed is the row's segment
    and label, so a swapped NIC updates the item in place."""
    served = served_segments(site, host)
    rows = sorted((a for a in site_addresses(site) if a.lease and a.segment in served
                   and not a.retired), key=lambda a: [int(p) for p in a.address.split(".")])
    return [_item(f"{prefix}reservation-{r.segment}-{r.label}", tag, r.label, {
        "subnet": subnet_uuid(r.segment, prefix), "hw_address": (r.mac or "").lower(),
        "ip_address": r.address, "hostname": r.label}) for r in rows]


def owned(site: Site, host: str, prefix: str) -> dict[str, list[str]]:
    """intake: owner -> the uuids of its reservations and DNS overrides, seeded as
    `reservations` and `hosts` seed them, so a run narrowed to one owner writes that host's
    items and nothing else."""
    served = served_segments(site, host)
    out: dict[str, list[str]] = {}
    for r in site_addresses(site):
        if r.lease and r.segment in served and not r.retired:
            out.setdefault(r.owner, []).append(
                opnsense_uuid(f"{prefix}reservation-{r.segment}-{r.label}"))
    for name in live_names(site):
        out.setdefault(name.owner, []).append(opnsense_uuid(f"{prefix}host-{name.fqdn}"))
    return {owner: sorted(set(uuids)) for owner, uuids in sorted(out.items())}


def ipsec_segments(site: Site, host: str) -> list[str]:
    """The vpn segments the appliance terminates over IPsec: their gateway row is on an
    `ipsec` interface of the box."""
    table = {i.name: i for i in site.hosts[host].interfaces or ()}
    addrs = site_addresses(site)
    out = []
    for seg in served_segments(site, host):
        rec = router(site, addrs, seg)
        if (site.segments[seg].role == "vpn" and rec is not None
                and table[rec.interface or ""].type == "ipsec"):
            out.append(seg)
    return out


def ca_ref(prefix: str) -> str:
    return opnsense_refid(f"{prefix}ca-site")


def vpn_ca_ref(prefix: str) -> str:
    return opnsense_refid(f"{prefix}ca-vpn")


def cert_ref(prefix: str) -> str:
    return opnsense_refid(f"{prefix}cert-ipsec")


def intermediate_ref(prefix: str) -> str:
    return opnsense_refid(f"{prefix}ca-intermediate")


def written_areas(site: Site, areas: list[str]) -> list[str]:
    """The areas the converge role writes on a box of this load: a part's never the trust
    area, which imports a site CA, and a part has none."""
    return [a for a in areas if a != "trust"] if site.part is not None else areas


def signer_crl(site: Site, host: str, tag: str, prefix: str,
               areas: list[str]) -> dict[str, Any]:
    """step-ca: the online signer's CRL, fetched from it on the controller at converge and
    imported onto its authority, which the IPsec responder checks client certificates by.
    Empty without a ca service, a trust area or a segment of the box that takes
    certificates."""
    from .ca import crl_url, signer

    if "trust" not in areas or signer(site) is None or not box_segments(site, host):
        return {}
    return {"caref": intermediate_ref(prefix), "url": crl_url(site),
            "root": site.site_ca_vpn or "", "signer": site.site_ca_intermediate or "",
            "descr": f"{tag} online signer CRL"}


def trust_authorities(site: Site, host: str, tag: str, prefix: str) -> list[dict[str, Any]]:
    """The authorities the box holds, certificates without keys: the site CA, under which its
    own server certificate stands, and where it takes persons' certificates the VPN CA and the
    online signer under that. `existing` is what the appliance reads back for an authority
    with a certificate, so it compares clean."""
    from .ca import signer

    # The public halves are read after the load's checks; the binding refuses a run without.
    held = [("ca-site", ca_ref(prefix), "site CA", site.site_ca_cert)]
    if box_segments(site, host):
        held.append(("ca-vpn", vpn_ca_ref(prefix), "VPN CA", site.site_ca_vpn))
        # step-ca: the online signer issues persons' certificates and signs their CRL.
        if signer(site) is not None:
            held.append(("ca-intermediate", intermediate_ref(prefix), "online signer",
                         site.site_ca_intermediate))
    out = []
    for seed, ref, label, certificate in held:
        if certificate is None:
            continue
        description = f"{tag} {label}"
        out.append({"uuid": opnsense_uuid(f"{prefix}{seed}"), "description": description,
                    "fields": {"descr": description, "refid": ref, "action": "existing",
                               "crt_payload": certificate}})
    return out


# A key the appliance makes for itself and every IKEv2 client takes.
_CERT_KEY = {"key_type": "prime256v1", "digest": "sha256", "cert_type": "server_cert"}


def server_certificates(site: Site, host: str, tag: str, prefix: str) -> list[dict[str, Any]]:
    """The IKEv2 server's certificate, where the box takes persons over IKEv2: its key and request
    are made on the appliance (`external`), the site CA signs the request on the controller
    for the box's public names. `fields` is the request; `names` what the signature carries."""
    if not box_segments(site, host):
        return []
    names = public_names(site, host)
    if not names:
        raise ModelError([f"host {host}: terminates IPsec and has no public name; a client "
                          "checks the server's certificate against the name it dials"])
    description = f"{tag} IKEv2 server"
    return [{"uuid": opnsense_uuid(f"{prefix}cert-ipsec"), "description": description,
             "names": names,
             "fields": {"descr": description, "refid": cert_ref(prefix), "action": "external",
                        **_CERT_KEY, "commonname": names[0], "altnames_dns": names}}]


def _traffic_selectors(site: Site, host: str, segment: str) -> str:
    """What a tunnel from this pool carries: the destinations the policy lets the pool reach,
    every address where a flow reaches the internet."""
    pools = [site.segments[s].prefix for s in ipsec_segments(site, host)]
    out: list[str] = []
    for rule in flows_between_segments(site, own=host):
        if rule.interface != segment or rule.action != "allow":
            continue
        if rule.exclude or not rule.destinations:
            out.append("0.0.0.0/0" if rule.family == 4 else "::/0")
            continue
        # The box's own row on a pool is the policy's name for it, no address the tunnel
        # reaches: it lives on the IPsec group.
        out.extend(d for d in rule.destinations if not any(
            ipaddress.ip_network(d, strict=False).subnet_of(p) for p in pools
            if p.version == ipaddress.ip_network(d, strict=False).version))
    return ",".join(dict.fromkeys(out))


# Entries of OPNsense's fixed proposal list (`IPsecProposalField`, stable/26.1), never its
# `default`, which on strongSwan 6.0.x still admits 3DES and SHA-1. X25519 first, then MODP 2048
# for the profiles made before; the child's second entry is the same without PFS. No entry of
# 26.1 holds ML-KEM, so the appliance offers no hybrid exchange (`vpn.responder_hybrid`).
IKE_PROPOSALS = "aes256gcm16-sha256-x25519,aes256-sha256-modp2048"
ESP_PROPOSALS = "aes256gcm16-x25519,aes256gcm16,aes256-sha256"


def ipsec(site: Site, host: str, tag: str, prefix: str) -> dict[str, list[dict[str, Any]]]:
    """One IKEv2 connection per segment of the box that takes certificates: its pool (its
    prefix, the resolvers its clients reach), the server's certificate as local
    authentication, as remote a certificate under the VPN CA that names this segment's
    identity, and a child with what the policy lets this pool reach. So a certificate opens
    the pools of the segments it names and no other; whom it names is asked when it is
    issued (fundament_model.vpn)."""
    segments = box_segments(site, host)
    if not segments:
        return {}
    names = public_names(site, host)
    out: dict[str, list[dict[str, Any]]] = {
        area: [] for area in ("ipsec_pool", "ipsec_connection", "ipsec_local",
                              "ipsec_remote", "ipsec_child")}
    for seg in segments:
        pool = {"uuid": opnsense_uuid(f"{prefix}ipsec-pool-{seg}"), "description": seg,
                "fields": {"enabled": "1", "name": seg,
                           "addrs": str(site.segments[seg].prefix),
                           "dns": ",".join(segment_resolvers(site, seg))}}
        # send_cert: macOS sends no certificate request, and by default the box then sends
        # none.
        connection = _item(f"{prefix}ipsec-connection-{seg}", tag, f"IKEv2 {seg}", {
            "enabled": "1", "version": "2", "mobike": "1", "unique": "replace",
            "send_cert": "always", "local_addrs": "", "remote_addrs": "",
            "proposals": IKE_PROPOSALS, "pools": pool["uuid"]})
        out["ipsec_pool"].append(pool)
        out["ipsec_connection"].append(connection)
        for what, fields in (
                ("local", {"round": "0", "auth": "pubkey", "id": names[0] if names else "",
                           "certs": cert_ref(prefix)}),
                ("remote", {"round": "0", "auth": "pubkey",
                            "id": f"*@{segment_domain(site, seg)}",
                            "cacerts": vpn_ca_ref(prefix)}),
                ("child", {"mode": "tunnel", "start_action": "none",
                           "esp_proposals": ESP_PROPOSALS,
                           "local_ts": _traffic_selectors(site, host, seg)})):
            out[f"ipsec_{what}"].append(_item(
                f"{prefix}ipsec-{what}-{seg}", tag, f"IKEv2 {what} {seg}",
                {"enabled": "1", "connection": connection["uuid"], **fields}))
    return out


_WG_DEVICE = re.compile(r"wg(\d+)")
_WG_NAME = re.compile(r"[0-9A-Za-z._-]{1,64}")


def wireguard(site: Site, host: str, prefix: str) -> dict[str, list[dict[str, Any]]]:
    """The appliance's WireGuard instances and their peers, from the interfaces of type
    `wireguard` the model states on it: one instance per interface, one peer per entry of
    the interface's `peers`, everything the Linux hosts' tunnels read (the same derivation).
    The device an instance makes is `wg<instance>`, so the interface's name carries its
    number. The private key is no field here: `secrets` names the slot the run reads it
    from, and the public half is the committed file's. Peers come first in the order of
    writing, a server names them."""
    from .bindings import Refusal, wireguard_tunnel

    table = [i for i in site.hosts[host].interfaces or () if i.type == "wireguard"]
    addrs = host_addresses(site_addresses(site), host)
    clients: list[dict[str, Any]] = []
    servers: list[dict[str, Any]] = []
    for iface in table:
        where = f"host {host}: wireguard interface {iface.name}"
        device = _WG_DEVICE.fullmatch(iface.name)
        if device is None:
            raise ModelError([f"{where}: the appliance names the device of an instance "
                              "wg<number>, so the interface is named so"])
        tunnel = wireguard_tunnel(site, host, iface, addrs)
        if isinstance(tunnel, Refusal):
            raise ModelError([tunnel.why])
        peers = []
        for peer in tunnel["peers"]:
            if not _WG_NAME.fullmatch(peer["name"]):
                raise ModelError([f"{where}: peer {peer['name']} is no name the appliance "
                                  "takes (letters, digits, dot, dash and underscore, 64 at most)"])
            fields = {"enabled": "1", "name": peer["name"], "pubkey": peer["public_key"],
                      "tunneladdress": ",".join(peer["allowed"])}
            if "endpoint" in peer:
                address, _, port = peer["endpoint"].rpartition(":")
                fields["serveraddress"] = address.strip("[]")
                fields["serverport"] = port
            if peer.get("keepalive"):
                fields["keepalive"] = str(peer["keepalive"])
            clients.append({"uuid": opnsense_uuid(f"{prefix}wireguard-client-{iface.name}-"
                                                  f"{peer['name']}"),
                            "description": peer["name"], "fields": fields})
            peers.append(clients[-1]["uuid"])
        fields = {"enabled": "1", "name": iface.name, "instance": device.group(1),
                  "pubkey": site.wireguard_public[(host, iface.name)],
                  "tunneladdress": ",".join(tunnel["addresses"]), "disableroutes": "0",
                  "peers": ",".join(peers)}
        if "listen_port" in tunnel:
            fields["port"] = str(tunnel["listen_port"])
        if "mtu" in tunnel:
            fields["mtu"] = str(tunnel["mtu"])
        servers.append({"uuid": opnsense_uuid(f"{prefix}wireguard-server-{iface.name}"),
                        "description": iface.name, "fields": fields,
                        "secrets": {"privkey": f"host/{host}/wireguard-{iface.name}"}})
    return {"wg_client": clients, "wg_server": servers}


def items(site: Site, host: str, tag: str, prefix: str, areas: list[str]) -> dict[str, Any]:
    """Area -> its items, of the areas the model owns on this box. `trust`, `ipsec` and
    `wireguard` stand for several endpoints each and are left out where they derive nothing."""
    shared: dict[str, dict[str, Any]] = {}
    rules, _ = rules_and_aliases(site, host, tag, prefix, shared)
    every = {"rule": rules,
             "outbound": outbound(site, host, tag, prefix, shared) if "outbound" in areas
             else [],
             "forward": forwards(site, host, tag, prefix, shared) if "forward" in areas
             else [],
             "host": hosts(site, tag, prefix),
             "unbound_forward": zone_forwards(site, host, tag, prefix),
             "subnet4": subnets(site, host, tag, prefix),
             "reservation": reservations(site, host, tag, prefix)}
    every["alias"] = list(shared.values())
    out = {area: every[area] for area in areas if area in every}
    if "ipsec" in areas and box_segments(site, host) and "trust" not in areas:
        raise ModelError([f"host {host}: the ipsec area needs the trust area (its "
                          "certificates)"])
    if "trust" in areas:
        grouped = {"ca": trust_authorities(site, host, tag, prefix),
                   "cert": server_certificates(site, host, tag, prefix)
                   if "ipsec" in areas else []}
        out.update({k: v for k, v in grouped.items() if v})
    if "ipsec" in areas:
        out.update(ipsec(site, host, tag, prefix))
    if "wireguard" in areas:
        out.update({k: v for k, v in wireguard(site, host, prefix).items() if v})
    return out


def settings(site: Site, host: str, areas: list[str]) -> dict[str, Any]:
    """The two services' roots over the served interfaces, and the source NAT mode where the
    model owns the outbound rules. wan is out on purpose: nothing on it
    asks this box for an address or a name; so is the IPsec group, which is no assigned
    interface the services could bind."""
    served = {s: k for s, k in served_segments(site, host).items()
              if k not in ("wan", IPSEC_KEY)}
    leasing = [k for s, k in served.items() if site.segments[s].dhcp]
    every: dict[str, Any] = {}
    if served:
        every["unbound_general"] = {**UNBOUND_GENERAL,
                                    "active_interface": ",".join(dict.fromkeys(served.values()))}
    if leasing:
        every["kea_general"] = {**KEA_GENERAL, "interfaces": ",".join(dict.fromkeys(leasing))}
    out = {area: every[area] for area in areas if area in every}
    if "wireguard" in areas and any(i.type == "wireguard"
                                    for i in site.hosts[host].interfaces or ()):
        out["wg_general"] = dict(WIREGUARD_GENERAL)
    if "outbound" in areas and outbound(site, host, "", "", {}):
        # Hybrid: the rules written here first, the box's automatic ones after them; in the
        # default automatic mode a written source NAT rule is not applied at all.
        out["source_nat"] = dict(SOURCE_NAT)
    return out


def patches(site: Site, host: str, areas: list[str]) -> dict[str, Any]:
    """Where the subnets are hand-made: the boot fields of each serving segment, by prefix; the
    converge finds the uuid. Nothing else on a hand-made subnet is touched."""
    if "subnet4" in areas or "reservation" not in areas:
        return {}
    out = []
    for seg in served_segments(site, host):
        if site.segments[seg].dhcp and (boot := _boot(site, seg)):
            out.append({"cidr": str(site.segments[seg].prefix),
                        "description": f"{seg} (network boot)", "fields": boot})
    return {"subnet4": out} if out else {}


def subnet_prefixes(site: Site, host: str, prefix: str) -> dict[str, str]:
    """The derived subnet uuid -> its prefix, what a reservation resolves against."""
    return {subnet_uuid(seg, prefix): str(site.segments[seg].prefix)
            for seg in served_segments(site, host) if site.segments[seg].dhcp}


def seed_interfaces(site: Site, host: str) -> list[dict[str, str]]:
    """The NICs of a router VM in NIC order, entry N being the guest's vtnetN: the ethernet ports
    with a key; a vlan or a tunnel on them is the converge's. An address from the static
    attachment on the port."""
    addrs = {a.interface: a for a in host_addresses(site_addresses(site), host) if a.interface}
    out = []
    for iface in site.hosts[host].interfaces or ():
        if iface.type != "ethernet" or iface.key is None:
            continue
        rec = addrs.get(iface.name)
        address, _, length = (rec.cidr.partition("/") if rec else ("", "", ""))
        out.append({"name": iface.key, "descr": rec.segment.upper() if rec else iface.key.upper(),
                    "ipaddr": address, "subnet": length})
    return out
