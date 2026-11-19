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
from typing import Any

from .entities import TUNNEL_TYPES, Site
from .errors import ModelError
from .load_net import IPSEC_KEY
from .policy import Rule, flows_between_segments, nat, routed_segments
from .query import dhcp_pool, live_names
from .query import names as names_of
from .resolve import host_addresses, router, site_addresses
from .servers import dhcp_options, segment_resolvers

_ACTIONS = {"allow": "pass", "deny": "block", "reject": "reject"}
_PROTOS = {"tcp": "TCP", "udp": "UDP", "icmp": "ICMP", "icmpv6": "IPV6-ICMP", "esp": "ESP",
           "any": "any"}
_ICMP_TYPES = {"echo-request": "echoreq", "echo-reply": "echorep"}
_ALIAS = re.compile(r"[^A-Za-z0-9_]")
# An alias name is at most 32 characters, its digest what keeps two flows' apart.
_ALIAS_DIGEST = 8
# Both services default to off and to no interface, so without these the subnets and overrides
# would stand with nobody answering. The whole node: an omitted key keeps what the box had.
UNBOUND_GENERAL = {"enabled": "1", "port": "53", "dnssec": "0", "local_zone_type": "transparent",
                   "regdhcp": "0", "regdhcpstatic": "0"}
SOURCE_NAT = {"snat_mode": "hybrid"}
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


def _rule_fields(site: Site, rule: Rule, sequence: int, interface: str, prefix: str, tag: str,
                 aliases: dict[str, dict[str, Any]]) -> dict[str, Any]:
    fields: dict[str, Any] = {
        "enabled": "1", "statetype": "keep", "quick": "1", "interfacenot": "0",
        "direction": "in", "sequence": str(sequence), "action": _ACTIONS[rule.action],
        "interface": interface, "ipprotocol": "inet" if rule.family == 4 else "inet6",
        "protocol": _PROTOS[rule.proto], "source_net": _network(prefix, tag, rule.flow,
                                                                rule.sources, aliases),
        "source_not": "0", "destination_net": _network(prefix, tag, rule.flow, rule.destinations,
                                                       aliases),
        "destination_not": "0",
        "destination_port": str(rule.ports).replace("-", ":") if rule.ports else "",
        "log": "1" if rule.log else "0"}
    if rule.exclude:
        # Every address but these: the internet is what the site's own prefixes are not.
        fields["destination_net"] = _alias(prefix, tag, f"{rule.flow}_not", "network",
                                           rule.exclude, aliases)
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
    listener there."""
    served = served_segments(site, host)
    # Not where another appliance gateways: the crossing there is that one's.
    routed = set(routed_segments(site))
    attached = {s: k for s, k in attached_segments(site, host).items()
                if s in served or s not in routed}
    every = ",".join(served.values())
    aliases = {} if aliases is None else aliases
    rules: list[dict[str, Any]] = []
    sequence = 0
    for rule in flows_between_segments(site, own=host):
        if rule.interface is not None and rule.interface not in attached:
            continue
        sequence += 1
        interface = attached[rule.interface] if rule.interface else every
        where = rule.interface or "any"
        what = f"{rule.proto}-{rule.ports}" if rule.ports else rule.proto
        # By what the rule is, not by its place, so a flow added above keeps the others' items.
        seed = f"{prefix}rule-{rule.flow}-{where}-{rule.family}-{what}"
        rules.append(_item(seed, tag, f"{rule.flow} {where} {what}",
                           _rule_fields(site, rule, sequence, interface, prefix, tag,
                                        aliases)))
    return rules, list(aliases.values())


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


def _tunnel_toward(site: Site, host: str, segment: str) -> str | None:
    """The key of the appliance's tunnel a segment is reached through: its gateway row on a
    tunnel interface, or a wireguard peer the segment is routed to."""
    table = {i.name: i for i in site.hosts[host].interfaces or ()}
    rec = router(site, site_addresses(site), segment)
    if rec is not None and rec.owner == host and table[rec.interface or ""].type in TUNNEL_TYPES:
        return table[rec.interface or ""].key
    return next((i.key for i in table.values() if i.type == "wireguard" and i.key
                 and any(segment in p.allowed for p in i.peers)), None)


def _routed_back(site: Site, host: str, segment: str, destination: str) -> list[Any] | None:
    """The prefixes every spoke a destination behind a WireGuard tunnel reaches routes back
    into it: the tunnel segment it sits on, and what its peer entry for the appliance allows.
    None where the destination is behind no WireGuard tunnel of the appliance."""
    table = {i.name: i for i in site.hosts[host].interfaces or ()}
    tunnel = _tunnel_toward(site, host, segment)
    wg = next((i for i in table.values() if i.key == tunnel and i.type == "wireguard"), None)
    if wg is None:
        return None
    net = ipaddress.ip_network(destination)
    spokes = {a.owner for a in site_addresses(site) if a.segment == segment and a.owner != host
              and ipaddress.ip_address(a.address) in net}
    spokes |= {p.host for p in wg.peers if segment in p.allowed}
    if not spokes:
        return None
    covered = None
    for spoke in spokes:
        mine = {a.segment for a in host_addresses(site_addresses(site), spoke)} & {segment}
        mine |= {s for i in site.hosts[spoke].interfaces or () if i.type == "wireguard"
                 for p in i.peers if p.host == host for s in p.allowed}
        covered = mine if covered is None else covered & mine
    return [site.segments[s].prefix for s in covered or ()]


def _segment_of(site: Site, network: str) -> str | None:
    net = ipaddress.ip_network(network)
    return next((s.name for s in site.segments.values()
                 if net.version == 4 and net.subnet_of(s.prefix)), None)


def _tunnel_sources(site: Site, host: str) -> list[tuple[str, str, str, str]]:
    """(flow, tunnel key, source, destination) of every IPv4 pass into a WireGuard tunnel
    whose spokes do not route the source back: the far side knows only the tunnel's
    prefix and its peer's allowed ranges, so the source leaves on the tunnel address."""
    out = []
    for rule in flows_between_segments(site, own=host):
        if rule.family != 4 or rule.action != "allow" or rule.portal or not rule.sources:
            continue
        for dest in rule.destinations:
            segment = _segment_of(site, dest)
            back = None if segment is None else _routed_back(site, host, segment, dest)
            if back is None:
                continue
            key = _tunnel_toward(site, host, segment) or ""
            out += [(rule.flow, key, src, dest) for src in rule.sources
                    if not any(ipaddress.ip_network(src).subnet_of(p) for p in back)]
    return list(dict.fromkeys(out))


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
        tunnel = _tunnel_toward(site, host, segment)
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
    for flow, tunnel, source, dest in _tunnel_sources(site, host):
        out.append(_item(f"{prefix}snat-tunnel-{flow}-{tunnel}-{source}-{dest}", tag,
                         f"{flow} {source} into {tunnel}", {
            "enabled": "1", "nonat": "0", "interface": tunnel, "ipprotocol": "inet",
            "protocol": "any", "source_net": source, "source_not": "0",
            "destination_net": dest, "destination_not": "0", "target": "", "log": "0"}))
    return [dict(i, fields=dict(i["fields"], sequence=str(n)))
            for n, i in enumerate(out, start=1)]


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
    return [dict(i, fields=dict(i["fields"], sequence=str(n)))
            for n, i in enumerate(out, start=1)]


def hosts(site: Site, tag: str, prefix: str) -> list[dict[str, Any]]:
    """An Unbound override per live name of the site, seeded by its FQDN."""
    out = []
    for name in live_names(site):
        hostname, _, domain = name.fqdn.partition(".")
        out.append(_item(f"{prefix}host-{name.fqdn}", tag, name.fqdn, {
            "enabled": "1", "hostname": hostname, "domain": domain, "rr": "A",
            "server": name.address}))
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


def public_names(site: Site, host: str) -> list[str]:
    """The names the appliance answers on in public: what a VPN client dials and checks the
    server's certificate against, the first being its IKE identity."""
    return [n.fqdn for n in names_of(site, host) if n.public and not n.retired]


def ca_ref(prefix: str) -> str:
    return opnsense_refid(f"{prefix}ca-site")


def cert_ref(prefix: str) -> str:
    return opnsense_refid(f"{prefix}cert-ipsec")


def trust_authorities(site: Site, tag: str, prefix: str) -> list[dict[str, Any]]:
    """The site CA's certificate as an authority, without its key. `existing` is what the
    appliance reads back for an authority with a certificate, so it compares clean."""
    # The public half is read after the load's checks; the binding refuses a run without it.
    if not site.info.site_ca or site.site_ca_cert is None:
        return []
    description = f"{tag} site CA"
    return [{"uuid": opnsense_uuid(f"{prefix}ca-site"), "description": description,
             "fields": {"descr": description, "refid": ca_ref(prefix), "action": "existing",
                        "crt_payload": site.site_ca_cert}}]


# A key the appliance makes for itself and every IKEv2 client takes.
_CERT_KEY = {"key_type": "prime256v1", "digest": "sha256", "cert_type": "server_cert"}


def server_certificates(site: Site, host: str, tag: str, prefix: str) -> list[dict[str, Any]]:
    """The IKEv2 server's certificate, where the box terminates IPsec: its key and request
    are made on the appliance (`external`), the site CA signs the request on the controller
    for the box's public names. `fields` is the request; `names` what the signature carries."""
    if not site.info.site_ca or not ipsec_segments(site, host):
        return []
    names = public_names(site, host)
    if not names:
        raise ModelError([f"host {host}: terminates IPsec and has no public name; a client "
                          "checks the server's certificate against the name it dials"])
    description = f"{tag} IKEv2 server"
    return [{"uuid": opnsense_uuid(f"{prefix}cert-ipsec"), "description": description,
             "names": names,
             "fields": {"descr": description, "refid": cert_ref(prefix), "action": "external",
                        **_CERT_KEY, "commonname": names[0], "altnames_dns": "\n".join(names)}}]


def _traffic_selectors(site: Site, host: str, segments: list[str]) -> str:
    """What a client's tunnel carries: the destinations the policy lets the pools reach,
    every address where a flow reaches the internet."""
    pools = [site.segments[s].prefix for s in segments]
    out: list[str] = []
    for rule in flows_between_segments(site, own=host):
        if rule.interface not in segments or rule.action != "allow":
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


def ipsec(site: Site, host: str, tag: str, prefix: str) -> dict[str, list[dict[str, Any]]]:
    """One IKEv2 connection for the vpn segments the box terminates: a pool per segment (its
    prefix, the resolvers its clients reach), the server's certificate as local
    authentication, client certificates of the site CA as remote, one child. Who is admitted
    is who holds a certificate: the issuance (vpn_client_cert) checks the members group."""
    segments = ipsec_segments(site, host)
    if not site.info.site_ca or not segments:
        return {}
    names = public_names(site, host)
    conn = opnsense_uuid(f"{prefix}ipsec-connection")
    pools = []
    for seg in segments:
        pools.append({"uuid": opnsense_uuid(f"{prefix}ipsec-pool-{seg}"), "description": seg,
                      "fields": {"enabled": "1", "name": seg,
                                 "addrs": str(site.segments[seg].prefix),
                                 "dns": ",".join(segment_resolvers(site, seg))}})

    def child_item(what: str, fields: dict[str, Any]) -> dict[str, Any]:
        return _item(f"{prefix}ipsec-{what}", tag, f"IKEv2 {what}",
                     {"enabled": "1", "connection": conn, **fields})

    return {
        "ipsec_pool": pools,
        "ipsec_connection": [_item(f"{prefix}ipsec-connection", tag, "IKEv2", {
            "enabled": "1", "version": "2", "mobike": "1", "unique": "replace",
            "send_cert": "always", "local_addrs": "", "remote_addrs": "",
            "pools": ",".join(p["uuid"] for p in pools)})],
        "ipsec_local": [child_item("local", {
            "round": "0", "auth": "pubkey", "id": names[0] if names else "",
            "certs": cert_ref(prefix)})],
        "ipsec_remote": [child_item("remote", {
            "round": "0", "auth": "pubkey", "cacerts": ca_ref(prefix)})],
        "ipsec_child": [child_item("child", {
            "mode": "tunnel", "start_action": "none",
            "local_ts": _traffic_selectors(site, host, segments)})],
    }


# An area a site names in opnsense_converge_areas -> the endpoints it owns.
AREA_GROUPS = {"trust": ("ca", "cert"), "ipsec": ("ipsec_pool", "ipsec_connection",
                                                   "ipsec_local", "ipsec_remote", "ipsec_child")}


def inactive(site: Site, areas: list[str]) -> list[str]:
    """The grouped areas a site names that derive nothing on it, and why: without a site CA
    `trust` and `ipsec` stay off, and IPsec made by hand on the appliance stays as it is."""
    if site.info.site_ca:
        return []
    return [f"{area}: inactive: no site CA" for area in areas if area in AREA_GROUPS]


def items(site: Site, host: str, tag: str, prefix: str, areas: list[str]) -> dict[str, Any]:
    """Area -> its items, of the areas the model owns on this box. `trust` and `ipsec` stand
    for several endpoints each, derive only on a site with a CA and are left out where they
    derive nothing."""
    shared: dict[str, dict[str, Any]] = {}
    rules, _ = rules_and_aliases(site, host, tag, prefix, shared)
    every = {"rule": rules,
             "outbound": outbound(site, host, tag, prefix, shared) if "outbound" in areas
             else [],
             "forward": forwards(site, host, tag, prefix, shared) if "forward" in areas
             else [],
             "host": hosts(site, tag, prefix), "subnet4": subnets(site, host, tag, prefix),
             "reservation": reservations(site, host, tag, prefix)}
    every["alias"] = list(shared.values())
    out = {area: every[area] for area in areas if area in every}
    if site.info.site_ca and "ipsec" in areas and ipsec_segments(site, host) \
            and "trust" not in areas:
        raise ModelError([f"host {host}: the ipsec area needs the trust area (its "
                          "certificates)"])
    if "trust" in areas:
        grouped = {"ca": trust_authorities(site, tag, prefix),
                   "cert": server_certificates(site, host, tag, prefix)
                   if "ipsec" in areas else []}
        out.update({k: v for k, v in grouped.items() if v})
    if "ipsec" in areas:
        out.update(ipsec(site, host, tag, prefix))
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
                                    "active_interface": ",".join(served.values())}
    if leasing:
        every["kea_general"] = {**KEA_GENERAL, "interfaces": ",".join(leasing)}
    out = {area: every[area] for area in areas if area in every}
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
