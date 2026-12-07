"""The IKEv2 responder of a managed Linux host (fundament.network.ikev2_responder): what it
derives from the model for the same segments, identities and VPN CA as the appliance's
(`opnsense.ipsec`), so a profile on a Mac works against either.

A connection per vpn segment with `members`, selected by the remote identity
`<login>@<segment>.vpn.<base domain>`, offering the segment's prefix as its pool; the forward
rules and the NAT that the flows from the pools state.
"""

from __future__ import annotations

import ipaddress
from typing import Any

from .entities import Site
from .errors import ModelError
from .masquerade import host_rules
from .policy import Rule, flows_from_pools
from .query import public_names
from .resolve import host_addresses, site_addresses
from .servers import segment_resolvers
from .vpn import box_segments, segment_domain


def reach(site: Site, host: str) -> frozenset[str]:
    """The segments the host forwards into: those it holds an address on and those its
    WireGuard peers are routed. A flow toward any other is left out, since the way there is
    not this host's."""
    own = {a.segment for a in host_addresses(site_addresses(site), host)}
    routed = {s for i in site.hosts[host].interfaces or () if i.type == "wireguard"
              for p in i.peers for s in p.allowed if s in site.segments}
    return frozenset(own | routed)


def pool_rules(site: Site, host: str) -> list[Rule]:
    """The IPv4 rules of the flows from the host's pools, in the order they render. The pool
    is IPv4 alone (`prefix6` is not handed out)."""
    return [r for r in flows_from_pools(site, host, box_segments(site, host), reach(site, host))
            if r.family == 4]


def pools(site: Site, host: str) -> list[Any]:
    """The prefixes of the pools the host terminates IKEv2 for."""
    return [site.segments[s].prefix for s in box_segments(site, host)]


def in_pool(source: str, prefixes: list[Any]) -> bool:
    return any(_inside(source, p) for p in prefixes)


def pool_flows(site: Site, host: str) -> list[dict[str, Any]]:
    """What the flows of the site allow a pool to reach on the host itself, which the forward
    chain leaves to the host's own firewall: one row per rule of `host_rules`, with the flow's
    name, the protocol and port (absent for any), the sources inside a pool and the host's own
    addresses the flow names, outside the pools (the host holds no address in a pool). ICMP is
    left out: the hub admits it from anywhere. The tunnel's selectors carry these addresses, and
    the hub's input chain admits the rows for what arrived through the tunnel."""
    prefixes = pools(site, host)
    rows: list[dict[str, Any]] = []
    for r in host_rules(site, host):
        sources = [s for s in r.sources if in_pool(s, prefixes)]
        dests = [d for d in r.destinations if not in_pool(d, prefixes)]
        if r.action != "allow" or r.family != 4 or r.proto == "icmp" or not sources or not dests:
            continue
        row = {"flow": r.flow,
               **({} if r.proto == "any" else {"proto": r.proto}),
               **({} if r.ports is None else {"port": (
                   str(r.ports.first) if r.ports.first == r.ports.last
                   else f"{r.ports.first}:{r.ports.last}")}),
               "from": sources, "to": dests}
        if row not in rows:
            rows.append(row)
    return rows


def connections(site: Site, host: str) -> list[dict[str, Any]]:
    """One connection per segment of the host that takes certificates: its pool and the
    resolvers its clients reach, the identity its clients show, and the destinations its
    tunnel carries: those its flows reach, and the host's own addresses they name (empty: the
    host's address the client dials alone)."""
    segments = box_segments(site, host)
    rules = pool_rules(site, host)
    own = pool_flows(site, host)
    out = []
    for seg in segments:
        prefix = site.segments[seg].prefix
        # A flow from a group of pools counts for each pool its sources include: the pool's
        # part of the flow is its destinations, whatever other pools the flow names.
        mine = [r for r in rules if r.action == "allow" and any(
            _inside(s, prefix) for s in r.sources)]
        selectors: list[str] = []
        for rule in mine:
            selectors.extend(["0.0.0.0/0"] if rule.exclude or not rule.destinations
                             else rule.destinations)
        for row in own:
            if any(_inside(s, prefix) for s in row["from"]):
                selectors.extend(row["to"])
        out.append({"name": seg, "identity": f"*@{segment_domain(site, seg)}",
                    "pool": str(prefix), "dns": list(segment_resolvers(site, seg)),
                    "local_ts": list(dict.fromkeys(selectors))})
    return out


# The systemd unit of strongSwan under `charon-systemd`, which the role enables and starts and the
# door watches.
UNIT = "strongswan"


def _inside(source: str, prefix: Any) -> bool:
    net = ipaddress.ip_network(source)
    return net.version == prefix.version and net.subnet_of(prefix)


def server_id(site: Site, host: str) -> str:
    """The IKE identity of the responder: the public name a client dials, which the server's
    certificate carries (the host's TLS certificate names every name of the host)."""
    names = public_names(site, host)
    if not names:
        raise ModelError([f"host {host}: terminates IKEv2 and has no public name; a client "
                          "checks the server's certificate against the name it dials"])
    return names[0]


def forward_rows(site: Site, host: str) -> list[dict[str, Any]]:
    """The forward chain's rows for the pools, in order: what a flow from a pool allows or
    blocks. Anything else from a pool is dropped, by the role."""
    return [{"flow": r.flow, "action": "accept" if r.action == "allow" else "drop",
             "proto": r.proto, "ports": ("" if r.ports is None else
                                         str(r.ports.first) if r.ports.first == r.ports.last
                                         else f"{r.ports.first}-{r.ports.last}"),
             "sources": list(r.sources),
             "destinations": [] if r.exclude else list(r.destinations),
             "exclude": list(r.exclude), "icmp_types": list(r.icmp_types), "log": r.log}
            for r in pool_rules(site, host)]


def masqueraded(site: Site, host: str) -> list[dict[str, Any]]:
    """The sources the host translates: a pool's traffic to the internet leaves with the host's
    address, which no route back reaches otherwise. Toward the site's own segments nothing is
    translated: a destination sees the pool, and routes it back."""
    out: list[dict[str, Any]] = []
    for r in pool_rules(site, host):
        row = {"sources": list(r.sources), "exclude": list(r.exclude)}
        if r.action == "allow" and r.exclude and row not in out:
            out.append(row)
    return out
