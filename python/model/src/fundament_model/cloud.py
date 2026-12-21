"""Cloud queries: the template registry, a provider's ingress rules, the node tunnel."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass

from .derived import all_flows
from .edge import public_dns_inputs
from .entities import NODE_KEEPALIVE, CloudTemplate, Ref, Site
from .errors import ModelError
from .operations import presence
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
    # None where the tunnel holds the anchor's row alone; the WireGuard binding then adds no peer
    management_peer: ManagementPeer | None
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


def tunnel_destinations(site: Site, tunnel: str, service: str | None = None
                        ) -> tuple[str, ...]:
    """The /32s the allow flows from the tunnel segment (or a group holding it) reach, in
    address order; with `service`, those of the flows to it alone. Consumption is a flow."""
    seg = Ref("segment", tunnel)
    flows = {f.name for f in all_flows(site) if f.action == "allow"
             and f.source.kind in ("group", "segment") and seg in leaves(site, f.source)}
    found: set[str] = set()
    for host in sorted(site.hosts):
        for rule in flows_to(site, host):
            if rule.flow in flows and rule.family == 4 and service in (None, rule.service):
                found |= {d for d in rule.destinations if d.endswith("/32")}
    return tuple(sorted(found, key=ipaddress.ip_network))


def node_tunnel(site: Site, estate: str) -> NodeTunnel:
    found = site.cloud.estates.get(estate)
    if found is None:
        raise ModelError([f"no estate {estate} in site {site.info.name}"])
    seg = site.segments[found.tunnel]
    addrs = site_addresses(site)
    rows = sorted((a for a in addrs if a.segment == found.tunnel), key=lambda a: a.index)
    anchor_svc = site.services[found.anchor]
    port = next(e.ports.first for e in anchor_svc.endpoints if e.ports is not None)
    return NodeTunnel(
        prefix=str(seg.prefix), anchor=rows[0].owner, anchor_address=rows[0].address,
        endpoint=f"{found.endpoint}.{site.info.base_domain}", port=port,
        destinations=tunnel_destinations(site, found.tunnel),
        management_peer=ManagementPeer(rows[1].owner, f"{rows[1].address}/32")
        if len(rows) > 1 else None,
        keepalive=NODE_KEEPALIVE)


def _version(row: CloudTemplate) -> tuple[int, ...]:
    return tuple(int(p) for p in (row.version or "").split(".") if p.isdigit())


def newest_template(site: Site, family: str, provider: str, region: str | None
                    ) -> CloudTemplate | None:
    """The family's newest registry row of the provider in a region or any: by version, numeric
    parts compared as numbers; a row without one is the oldest, a later row wins a tie."""
    rows = [r for r in cloud_templates(site, family, region) if r.provider == provider]
    return max(reversed(rows), key=_version) if rows else None


def estate_templates(site: Site, estate: str) -> list[dict[str, str]]:
    """The booking service's template map: per family of the estate and per region its rows
    name (none: any region), the newest row's image name. The family is the instance-type
    prefix a booking asks for; the service prefers a region's row over the any-region one."""
    found = site.cloud.estates.get(estate)
    if found is None:
        raise ModelError([f"no estate {estate} in site {site.info.name}"])
    out = []
    for family in found.families:
        rows = [r for r in site.cloud.templates
                if family in r.families and r.provider == found.provider]
        for region in sorted({r.region or "" for r in rows}):
            same = [r for r in rows if (r.region or "") == region]
            out.append({"prefix": family, "region": region,
                        "name": max(reversed(same), key=_version).name})
    return out


def account_token_ref(provider: str, account: str) -> str:
    """The token slot of one account of a cloud provider."""
    return f"site/provider/{provider}/{account}/token"


def provider_credential(site: Site, provider: str, account: str) -> dict[str, str]:
    """A cloud provider's driver and the token slot of one of its accounts."""
    spec = site.info.providers.get(provider)
    if spec is None or spec.get("type") != "cloud" or account not in spec["accounts"]:
        raise ModelError([f"no cloud provider {provider} with an account {account} in site "
                          f"{site.info.name}"])
    return {"driver": spec["driver"], "api_base": spec.get("api_base", ""),
            "image_prefix": spec["image_prefix"],
            "token_ref": account_token_ref(provider, account)}


def provision_inputs(site: Site, host: str) -> dict[str, object]:
    """What a provider driver runs on for a cloud VM: its credential, its placement as the
    driver's inputs, the names of its dynamic public records and the DNS driver that fills them."""
    found = site.hosts.get(host)
    if found is None or found.cloud is None:
        raise ModelError([f"host {host} is no cloud VM with a placement in site {site.info.name}"])
    p = found.cloud
    data = [v for v in site.storage.volumes.values() if v.host == host]
    if len(data) > 1:
        raise ModelError([f"host {host}: the driver attaches one data volume at create, the "
                          f"model holds {len(data)}"])
    auto = p.location == "auto"
    # A template is a volume in one location, which the load holds every row to.
    where = p.rows[0].location
    template = None
    if p.template is not None:
        template = newest_template(site, p.template, p.provider, where)
        if template is None:
            raise ModelError([f"host {host}: no registry row of family {p.template} on "
                              f"{p.provider} in {where}"])
    spec = site.info.providers[p.provider]
    dns = public_dns_inputs(site, host) if any(
        v.get("type") == "public-dns" for v in site.info.providers.values()) else None
    return {
        **provider_credential(site, p.provider, p.account),
        "dns": dns,
        "inputs": {
            "hostname": p.instance_name,
            "instance_type": "" if auto else p.instance_type,
            "location": "" if auto else p.location,
            "candidates": [{"instance_type": r.instance_type, "location": r.location}
                           for r in p.candidates],
            "autoselect": auto,
            "is_spot": p.spot,
            "image_name": p.image or "",
            "template_volume": template.name if template is not None else "",
            "description": p.description or "",
            "os_volume_size": p.os_volume,
            "data_volume_size": data[0].size if data else 0,
            "data_volume_type": (data[0].type or "NVMe") if data else "NVMe",
            "data_volume_name": data[0].name if data else "",
            "ssh_key_name": spec.get("ssh_key", ""),
            # A short-lived VM is born with a host key the controller made for it.
            "throwaway_host_key": presence(site, host) == "ephemeral",
        },
    }
