"""Cloud queries: the template registry, a provider's ingress rules, the node tunnel."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from .derived import all_flows
from .entities import NODE_KEEPALIVE, CloudTemplate, Ref, Site
from .errors import ModelError
from .policy import Rule, flows_to
from .resolve import site_addresses
from .sources import leaves


@dataclass(frozen=True)
class ManagementPeer:
    host: str  # the active booking host
    address: str  # its /32 on the tunnel


@dataclass(frozen=True)
class NodeTunnel:
    """What a booked node's tunnel is made of and what the anchor reconciler assumes."""
    prefix: str  # the pool node /32s are allocated from at run time
    anchor: str
    anchor_address: str
    endpoint: str  # the anchor's public name
    port: int
    destinations: tuple[str, ...]  # /32s the flows from the tunnel segment reach
    management_peer: ManagementPeer
    keepalive: int


def cloud_templates(site: Site, family: str, region: str | None = None
                    ) -> list[CloudTemplate]:
    """The registry rows a node of the family may be booked from, in a region or any."""
    return [r for r in site.cloud.templates if family in r.families
            and (region is None or r.region in (None, region))]


def provider_ingress(site: Site, provider: str) -> dict[str, list[Rule]]:
    """Per cloud VM of a provider with the ingress capability, the rules its flows give
    it, for the driver to render into the provider's firewall; none without it."""
    spec = site.info.providers.get(provider)
    if spec is None or spec.get("type") != "cloud":
        raise ModelError([f"no cloud provider {provider} in site {site.info.name}"])
    if not spec.get("ingress", False):
        return {}
    return {h.name: flows_to(site, h.name) for h in sorted(site.hosts.values(),
                                                           key=lambda h: h.name)
            if h.cloud is not None and h.cloud.provider == provider}


def node_tunnel(site: Site, estate: str) -> NodeTunnel:
    found = site.cloud.estates.get(estate)
    if found is None:
        raise ModelError([f"no estate {estate} in site {site.info.name}"])
    seg = site.segments[found.tunnel]
    addrs = site_addresses(site)
    rows = sorted((a for a in addrs if a.segment == found.tunnel), key=lambda a: a.index)
    anchor_svc = site.services[found.anchor]
    port = next(e.ports.first for e in anchor_svc.endpoints if e.ports is not None)
    # Consumption is a flow: the flows whose source stands for the tunnel segment.
    tunnel = Ref("segment", found.tunnel)
    flows = {f.name for f in all_flows(site) if f.action == "allow"
             and f.source.kind in ("group", "segment") and tunnel in leaves(site, f.source)}
    destinations: set[str] = set()
    for host in sorted(site.hosts):
        for rule in flows_to(site, host):
            if rule.flow in flows and rule.family == 4:
                destinations |= {d for d in rule.destinations if d.endswith("/32")}
    return NodeTunnel(
        prefix=str(seg.prefix), anchor=rows[0].owner, anchor_address=rows[0].address,
        endpoint=f"{found.endpoint}.{site.info.base_domain}", port=port,
        destinations=tuple(sorted(destinations, key=ipaddress.ip_network)),
        management_peer=ManagementPeer(rows[1].owner, f"{rows[1].address}/32"),
        keepalive=NODE_KEEPALIVE)

