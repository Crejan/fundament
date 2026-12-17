"""The Aerleon export: a site as Aerleon's definitions and policies.

A pure function of the model. Networks: one named set per segment, per host
(all its own addresses), per source group and class source (`class-<name>`,
naming its member sets) and per
service (its providers' addresses on its endpoint segments). Services: one
set per site service and protocol, ranges included. Policies: one input
policy per host the flows reach, from `flows_to`, and one forward policy per
appliance, from `flows_between_segments`, its terms matched on the
appliance's interface on the ingress segment.

Each policy holds one filter per address family, never a `mixed` one:
Aerleon 1.18 renders ICMP inside a mixed nftables filter for both families,
and an nftables term whose source set has no address of the filter's family
loses its source match and accepts from anywhere. The rule layer already
drops a family without sources, so a term is written only into a family it
has addresses in. Terms keep our order: order class, blocking before allow,
the order the flows are written in, derived flows after declared ones.

A derived flow narrows its target (one provider, one endpoint, one segment),
so its term names a network and a service set of its own (`flow-<name>`)
holding exactly its rules' destinations and ports. The internet is `internet`
(every address) with the site's prefixes (`site`) as `destination-exclude`.
A flow to an interface matches on the interface (`source-interface` on the
host's input filter) and on the interface's own addresses where it has any.
A DHCP server's derived flow has two more terms on the server's interface on
the segment: `<flow>-broadcast-udp` from `unspecified` to `broadcast` (a
client without a lease has no address in the segment's prefix) and
`<flow>-rebind-udp` from the segment to `broadcast` (a rebinding client).
"""

from __future__ import annotations

import ipaddress
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import yaml

from .derived import rendered_flows
from .destinations import flow_sources
from .entities import ANY, CLASS_INTERFACE, INTERNET, PORT_PROTOS, Flow, Ref, Site
from .errors import ModelError
from .policy import (
    BROADCAST,
    UNSPECIFIED,
    Rule,
    flows_between_segments,
    flows_to,
    routed_segments,
)
from .query import endpoint_segments, hosts_with_class, providers
from .resolve import host_addresses, router, site_addresses
from .sources import leaves, mesh_prefixes, ref_sources

ACTIONS = {"allow": "accept", "deny": "deny", "reject": "reject"}
FAMILIES = {4: "inet", 6: "inet6"}
# Aerleon 1.18's nftables generator knows accept and drop only.
NO_REJECT = frozenset({"nftables"})
# The DHCP broadcast term's two addresses (RFC 2131 4.1), one named set each.
UNSPECIFIED_SET = "unspecified"
BROADCAST_SET = "broadcast"
BROADCAST_TERMS = {"init": "broadcast", "rebind": "rebind"}  # the term name per phase
# Header options per policy kind; {family} and {name} are filled per filter.
DEFAULT_TARGETS = {
    "input": {"nftables": "{family} input"},
    "forward": {"nftables": "{family} forward"},
}


@dataclass(frozen=True)
class AerleonExport:
    definitions: dict[str, Any]  # {"networks": {...}, "services": {...}}
    policies: dict[str, dict[str, Any]]  # policy name -> {"filename", "filters"}


def token(kind: str, name: str) -> str:
    """A named set; a host's address on a segment (`address`, `<host>/<segment>`) is
    `address-<host>-<segment>`."""
    return f"{kind}-{name.replace('/', '-')}"


def _addresses(values: list[str]) -> list[dict[str, str]]:
    return [{"address": v} for v in dict.fromkeys(values)]


def _host_values(site: Site, host: str, segments: list[str] | None = None) -> list[str]:
    out = []
    for rec in host_addresses(site_addresses(site), host):
        if segments is None or rec.segment in segments:
            out.append(f"{rec.address}/32")
            if rec.address6:
                out.append(f"{rec.address6}/128")
    return out


def _networks(site: Site) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for seg in site.segments.values():
        out[token("segment", seg.name)] = {"values": _addresses(
            [str(p) for p in (seg.prefix, seg.prefix6) if p is not None])}
    for host in sorted(site.hosts):
        values = _host_values(site, host)
        if values:
            out[token("host", host)] = {"values": _addresses(values)}
    for group in site.groups.values():
        values: list[dict[str, str]] = [{"name": token("segment", s)} for s in group.segments]
        values += [{"name": token("host", h)} for h in group.hosts
                   if token("host", h) in out]
        for member in group.groups:
            values += (_addresses(["0.0.0.0/0", "::/0"]) if member == ANY
                       else [{"name": token("group", member)}])
        out[token("group", group.name)] = {"values": values}
    addrs = site_addresses(site)
    for svc in site.services.values():
        values = [v for host in providers(site, svc.name) for ep in svc.endpoints
                  for v in _host_values(site, host, endpoint_segments(addrs, ep, host))]
        if values:
            out[token("service", svc.name)] = {"values": _addresses(values)}
    for row in site.foreign.values():
        out[token("foreign", row.name)] = {"values": _addresses([str(n) for n in row.prefixes])}
    for name in sorted(site.info.providers):
        if mesh_prefixes(site, name):
            out[token("mesh", name)] = {
                "values": _addresses([str(n) for n in mesh_prefixes(site, name)])}
    flows = rendered_flows(site)
    if any(f.target.kind == "internet" for f in flows):
        out[INTERNET] = {"values": _addresses(["0.0.0.0/0", "::/0"])}
        out["site"] = {"values": _addresses(
            [str(p) for s in site.segments.values() for p in (s.prefix, s.prefix6) if p])}
    for flow in flows:
        if flow.source.kind == "class":
            out[token("class", flow.source.name)] = {"values": [
                {"name": token("host", leaf.name)} for leaf in leaves(site, flow.source)
                if token("host", leaf.name) in out]}
        if _narrowed_source(site, flow):
            out[token("from", flow.name)] = {"values": _addresses(
                [str(s.network) for s in flow_sources(site, flow)])}
        if flow.source.kind == "address":
            host, _, seg = flow.source.name.partition("/")
            out[token("address", flow.source.name)] = {"values": _addresses(
                _host_values(site, host, [seg]))}
        if flow.target.kind == "class":
            values = [v for host in hosts_with_class(site, flow.target.name)
                      for v in _host_values(site, host)]
            if values:
                out[token("class", flow.target.name)] = {"values": _addresses(values)}
        if flow.target.kind == "interface":
            host, _, name = flow.target.name.partition("/")
            values = [v for rec in host_addresses(addrs, host) if rec.interface == name
                      for v in (f"{rec.address}/32",
                                *([f"{rec.address6}/128"] if rec.address6 else []))]
            if values:
                out[_interface_token(flow)] = {"values": _addresses(values)}
    for flow in flows:
        if _narrowed(flow):
            values = [d for r in _flow_rules(site, flow) if not r.broadcast
                      for d in r.destinations]
            if values:
                out[token("flow", flow.name)] = {"values": _addresses(values)}
    if any(r.broadcast for rules in _all_rules(site).values() for r in rules):
        out[UNSPECIFIED_SET] = {"values": _addresses([UNSPECIFIED])}
        out[BROADCAST_SET] = {"values": _addresses([BROADCAST])}
    return out


def _narrowed(flow: Flow) -> bool:
    """A derived flow's target, or a declared one's service with hosts, endpoints or
    segments, is narrowed: a network set of its own."""
    narrowing = (flow.hosts, flow.endpoints, flow.segments) != (None, None, None)
    return flow.target.kind in ("service", "segment") and (
        flow.origin is not None or narrowing)


def _narrowed_source(site: Site, flow: Flow) -> bool:
    """The flow admits less than its source's whole sets: a source host's address on a
    segment that cannot reach the flow's destinations is left out (`flow_sources`)."""
    return set(flow_sources(site, flow)) != set(ref_sources(site, flow.source))


def _interface_token(flow: Flow) -> str:
    return token("interface", flow.target.name.replace("/", "-"))


def _flow_rules(site: Site, flow: Flow) -> list[Rule]:
    """Every rule a flow yields anywhere: on its hosts and on the appliance."""
    return _all_rules(site)[flow.name]


def _forward_rules(site: Site) -> list[Rule]:
    """The appliance's forward set without what only the OPNsense renderer matches: an Aerleon
    term has no host name, and the segment's whole prefix would admit more than a portal's
    signed-in clients."""
    return [r for r in flows_between_segments(site) if not (r.fqdn or r.portal)]


def _all_rules(site: Site) -> dict[str, list[Rule]]:
    if "flow-rules" not in site.cache:
        rules: dict[str, list[Rule]] = defaultdict(list)
        for host in sorted(site.hosts):
            for r in flows_to(site, host):
                rules[r.flow].append(r)
        for r in _forward_rules(site):
            rules[r.flow].append(r)
        site.cache["flow-rules"] = rules
    return site.cache["flow-rules"]


def _port_set(ranges, proto: str) -> list[dict[str, Any]]:
    return [{"port": r.first if r.first == r.last else str(r), "protocol": proto}
            for r in sorted(set(ranges))]


def _services(site: Site) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for svc in site.services.values():
        for proto in sorted(PORT_PROTOS):
            ranges = [e.ports for e in svc.endpoints if e.proto == proto]
            if ranges:
                out[f"{svc.name}-{proto}"] = _port_set(ranges, proto)
    for flow in rendered_flows(site):
        if _narrowed(flow) or flow.ports:
            for proto in sorted(PORT_PROTOS):
                ranges = [r.ports for r in _flow_rules(site, flow) if r.proto == proto]
                if ranges:
                    out[f"flow-{flow.name}-{proto}"] = _port_set(ranges, proto)
    return out


def _source_tokens(site: Site, flow: Flow, rule: Rule, forward: bool) -> list[str]:
    """The named sets a term's source-address lists: the flow's own source
    on an input term; on a forward term, its members that enter on the
    interface, and the gateway host whose masquerade a member arrives behind
    (`policy._masqueraded`). No list matches any source."""
    interface = rule.interface
    if not forward:
        if flow.source == Ref("group", ANY):
            return []
        if _narrowed_source(site, flow):
            return [token("from", flow.name)]
        return [token(flow.source.kind, flow.source.name)]
    if flow.source.kind in ("foreign", "mesh"):
        return [token(flow.source.kind, flow.source.name)]
    if flow.target.kind == "internet" and interface is None:
        return []
    if interface is None:
        return []  # the rule layer keys only `any` sources to no interface
    addrs = site_addresses(site)
    out = []
    for leaf in leaves(site, flow.source):
        if leaf.kind == "segment" and leaf.name == interface:
            out.append(token("segment", leaf.name))
        elif leaf.kind == "host" and any(a.segment == interface
                                         for a in host_addresses(addrs, leaf.name)):
            out.append(token("host", leaf.name))
        elif leaf.kind == "address" and leaf.name.endswith(f"/{interface}"):
            out.append(token("address", leaf.name))
    entering = [s.network for s in flow_sources(site, flow) if s.segment == interface]
    # One term per flow and interface: the sources of each of its rules there.
    arriving = dict.fromkeys(v for r in _flow_rules(site, flow) if r.interface == interface
                             and r.family == rule.family for v in r.sources)
    for value in arriving:
        net = ipaddress.ip_network(value)
        if any(net.subnet_of(n) for n in entering if n.version == net.version):
            continue
        gate = next((a.owner for a in addrs if a.segment == interface and a.address
                     and ipaddress.ip_network(a.address) == net), None)
        if gate is not None and token("host", gate) not in out:
            out.append(token("host", gate))
    return out


def _term(site: Site, flow: Flow, rule: Rule, iface_name: str | None,
          forward: bool) -> dict[str, Any]:
    suffix = "" if rule.proto == "any" else f"-{rule.proto}"
    # An egress flow is its segment's own: `egress-<segment>`, no second segment suffix.
    where = (f"-{BROADCAST_TERMS[rule.broadcast]}" if rule.broadcast
             else "" if flow.origin == "egress"
             else f"-{rule.interface}" if rule.interface else "")
    term: dict[str, Any] = {"name": f"{flow.name}{where}{suffix}"}
    if flow.description:
        term["comment"] = flow.description
    if iface_name:
        term["source-interface"] = iface_name
    sources = ([UNSPECIFIED_SET] if rule.broadcast == "init"
               else [token("segment", s) for s in flow.segments or ()] if rule.broadcast
               else _source_tokens(site, flow, rule, forward))
    # A block on an interface whose segment lacks the family matches on the interface alone.
    if sources and not (forward and all(s.endswith("/0") for s in rule.sources)):
        term["source-address"] = " ".join(sources)
    narrowed = _narrowed(flow)
    if rule.broadcast:
        term["destination-address"] = BROADCAST_SET
    elif flow.target.kind == "internet":
        term["destination-address"] = INTERNET
        term["destination-exclude"] = "site"
    elif flow.target.kind in ("interface", CLASS_INTERFACE):
        if rule.destinations:
            term["destination-address"] = _interface_token(flow)
    elif narrowed:
        term["destination-address"] = token("flow", flow.name)
    else:
        term["destination-address"] = token(flow.target.kind, flow.target.name)
    if rule.proto in PORT_PROTOS:
        term["destination-port"] = (f"flow-{flow.name}-{rule.proto}" if narrowed or flow.ports
                                    else f"{flow.target.name}-{rule.proto}")
    if rule.proto != "any":
        term["protocol"] = rule.proto
    if rule.icmp_types:
        term["icmp-type"] = " ".join(rule.icmp_types)
    term["action"] = ACTIONS[flow.action]
    if flow.log:
        term["logging"] = True
    return term


def _policy(site: Site, name: str, rules: list[Rule], targets: dict[str, str],
            iface_names: dict[str, str] | None) -> dict[str, Any] | None:
    """One policy; `iface_names` (segment -> appliance interface) makes it a
    forward policy."""
    flows = {f.name: f for f in rendered_flows(site)}
    forward = iface_names is not None
    by_family: dict[int, dict[tuple, dict[str, Any]]] = defaultdict(dict)
    for rule in rules:  # already in our order; ports of one proto share one term
        key = (rule.flow, rule.interface, rule.proto, rule.icmp_types, rule.broadcast)
        if key not in by_family[rule.family]:
            # On a host, a flow to an interface matches traffic arriving on it.
            iface = (iface_names or {}).get(rule.interface or "") if forward else rule.interface
            by_family[rule.family][key] = _term(site, flows[rule.flow], rule, iface, forward)
    filters = []
    for family in sorted(by_family):
        header = {"targets": {target: options.format(family=FAMILIES[family],
                                                     name=f"{name}-{family}")
                              for target, options in targets.items()}}
        filters.append({"header": header, "terms": list(by_family[family].values())})
    return {"filename": name, "filters": filters} if filters else None


def aerleon_export(site: Site, targets: dict[str, dict[str, str]] | None = None
                   ) -> AerleonExport:
    """The site as Aerleon definitions and policies. `targets` maps a policy
    kind (`input`, `forward`) to Aerleon header targets and their options."""
    targets = targets or DEFAULT_TARGETS
    for flow in rendered_flows(site):
        blocked = NO_REJECT & {t for kind in targets.values() for t in kind}
        if flow.action == "reject" and blocked:
            raise ModelError([f"flow {flow.name}: reject has no rendering on "
                              f"{', '.join(sorted(blocked))} in Aerleon; use deny"])
    policies: dict[str, dict[str, Any]] = {}
    for host in sorted(site.hosts):
        if site.hosts[host].kind == "device":
            continue  # a device runs no filter of ours
        policy = _policy(site, token("host", host), flows_to(site, host),
                         targets.get("input", {}), None)
        if policy:
            policies[policy["filename"]] = policy
    addrs = site_addresses(site)
    routers: dict[str, dict[str, str]] = defaultdict(dict)
    for segment in routed_segments(site):
        rec = router(site, addrs, segment)
        routers[rec.owner][segment] = rec.interface
    rules = _forward_rules(site)
    for appliance, iface_names in sorted(routers.items()):
        own = [r for r in rules if r.interface is None or r.interface in iface_names]
        policy = _policy(site, token("forward", appliance), own,
                         targets.get("forward", {}), iface_names)
        if policy:
            policies[policy["filename"]] = policy
    return AerleonExport({"networks": _networks(site), "services": _services(site)}, policies)


def render(export: AerleonExport, site: Site) -> dict[str, str]:
    """The export as the files `aclgen` reads: def/<site>.yaml and pol/<policy>.yaml."""
    files = {f"def/{site.info.name}.yaml": _dump(export.definitions)}
    files.update({f"pol/{name}.yaml": _dump(policy) for name, policy in export.policies.items()})
    return files


def _dump(data: Any) -> str:
    return yaml.safe_dump(data, sort_keys=False, width=100)
