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
from typing import Any

from .entities import Site
from .errors import ModelError
from .load_net import IPSEC_KEY
from .policy import Rule, flows_between_segments
from .query import dhcp_pool, live_names
from .query import names as names_of
from .resolve import host_addresses, router, site_addresses
from .servers import dhcp_options, segment_resolvers

_ACTIONS = {"allow": "pass", "deny": "block", "reject": "reject"}
_PROTOS = {"tcp": "TCP", "udp": "UDP", "icmp": "ICMP", "icmpv6": "IPV6-ICMP", "any": "any"}
_ICMP_TYPES = {"echo-request": "echoreq", "echo-reply": "echorep"}
_ALIAS = re.compile(r"[^A-Za-z0-9_]")
# An alias name is at most 32 characters, its digest what keeps two flows' apart.
_ALIAS_DIGEST = 8
# Both services default to off and to no interface, so without these the subnets and overrides
# would stand with nobody answering. The whole node: an omitted key keeps what the box had.
UNBOUND_GENERAL = {"enabled": "1", "port": "53", "dnssec": "0", "local_zone_type": "transparent",
                   "regdhcp": "0", "regdhcpstatic": "0"}
KEA_GENERAL = {"enabled": "1", "valid_lifetime": "4000", "fwrules": "1", "manual_config": "0",
               "dhcp_socket_type": "raw"}


def opnsense_uuid(seed: str) -> str:
    """A deterministic uuid OPNsense takes as its own. The upsert validates with `Type::isUUID`,
    whose regex is RFC 4122 version 4 and nothing else, so the digest is laid out with the
    version and the variant nibble forced; a version 5 hash is rejected."""
    digest = hashlib.sha256(seed.encode("utf-8")).hexdigest()
    return "-".join((digest[0:8], digest[8:12], "4" + digest[12:15],
                     "89ab"[int(digest[15], 16) % 4] + digest[16:19], digest[19:31]))


class Unconvergeable(ModelError):
    """The areas a site names cannot be derived for this box: the binding refuses the run,
    the site still loads (an appliance that keeps hand-made IPsec names other areas)."""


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


def _item(seed: str, tag: str, label: str, fields: dict[str, Any]) -> dict[str, Any]:
    description = f"{tag} {label}"
    return {"uuid": opnsense_uuid(seed), "description": description,
            "fields": {**fields, "description": description}}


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


def _rule_fields(rule: Rule, sequence: int, interface: str, prefix: str, tag: str,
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
    if rule.icmp_types:
        fields["icmptype"] = ",".join(_ICMP_TYPES.get(t, t) for t in rule.icmp_types)
    return fields


def rules_and_aliases(site: Site, host: str, tag: str, prefix: str
                      ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(the rule items, in `sequence` order; the aliases they name)."""
    served = served_segments(site, host)
    every = ",".join(served.values())
    aliases: dict[str, dict[str, Any]] = {}
    rules: list[dict[str, Any]] = []
    sequence = 0
    for rule in flows_between_segments(site, own=host):
        if rule.interface is not None and rule.interface not in served:
            continue
        sequence += 1
        interface = served[rule.interface] if rule.interface else every
        where = rule.interface or "any"
        what = f"{rule.proto}-{rule.ports}" if rule.ports else rule.proto
        # By what the rule is, not by its place, so a flow added above keeps the others' items.
        seed = f"{prefix}rule-{rule.flow}-{where}-{rule.family}-{what}"
        rules.append(_item(seed, tag, f"{rule.flow} {where} {what}",
                           _rule_fields(rule, sequence, interface, prefix, tag, aliases)))
    return rules, list(aliases.values())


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
    if not site.info.site_ca:
        return []
    if site.site_ca_cert is None:
        raise ModelError([f"site {site.info.name}: site_ca is on and public/site/ca/x509.pub is "
                          "missing; run the secret gate and commit the public half"])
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
    if not ipsec_segments(site, host):
        return []
    if not site.info.site_ca:
        pools = ", ".join(ipsec_segments(site, host))
        raise Unconvergeable([f"host {host}: terminates IPsec for {pools} and the site has no "
                              "CA (site.yml site_ca: true); or leave trust and ipsec out of "
                              "opnsense_converge_areas"])
    names = public_names(site, host)
    if not names:
        raise Unconvergeable([f"host {host}: terminates IPsec and has no public name; a client "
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
    if not segments:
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


def items(site: Site, host: str, tag: str, prefix: str, areas: list[str]) -> dict[str, Any]:
    """Area -> its items, of the areas the model owns on this box. `trust` and `ipsec` stand
    for several endpoints each and are left out where they derive nothing."""
    rules, aliases = rules_and_aliases(site, host, tag, prefix)
    every = {"alias": aliases, "rule": rules, "host": hosts(site, tag, prefix),
             "subnet4": subnets(site, host, tag, prefix),
             "reservation": reservations(site, host, tag, prefix)}
    out = {area: every[area] for area in areas if area in every}
    if "ipsec" in areas and ipsec_segments(site, host) and "trust" not in areas:
        raise Unconvergeable([f"host {host}: the ipsec area needs the trust area (its "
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
    """The two services' roots over the served interfaces. wan is out on purpose: nothing on it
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
    return {area: every[area] for area in areas if area in every}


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
