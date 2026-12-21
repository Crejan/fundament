"""Where a cloud VM sends the site's private names (fundament.network.split_dns): a Linux resolver
of the site alone answers them, every other name is also asked of the resolvers the provider's
network hands out. The guests of an Incus host follow their host: the bridge's dnsmasq asks the
host's resolver.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass

from .dns_zone import forwards as zone_forwards
from .entities import Site, is_resolver
from .query import (
    expand_classes,
    live_names,
    providers,
    public_names,
    require_host,
    resolver_choice,
    resolver_owner,
)
from .resolve import site_addresses
from .servers import resolvers


@dataclass(frozen=True)
class SplitDns:
    servers: tuple[str, ...]  # the resolver's addresses as the host reaches it
    domains: tuple[str, ...]  # the names that go there, each with what is under it


def private_domains(site: Site, behind: Collection[str]) -> tuple[str, ...]:
    """The domains of the names the resolver hosts `behind` answer and the public DNS does not:
    the zone of each live name (a name directly under the base domain stands for itself, so the
    base domain's public names stay public) and each zone they forward. A cloud VM's public name
    is never among them, and a zone that holds one is stated name by name: a host that dials it
    must not depend on the site's resolver for it."""
    base = site.info.base_domain
    public = [n for h, host in site.hosts.items() if host.kind == "cloud_vm"
              for n in public_names(site, h)]
    names = [n.fqdn for n in live_names(site)]
    found: set[str] = {z.fqdn for h in behind for z in zone_forwards(site, h)}
    for name in names:
        if name in public:
            continue
        zone = name.partition(".")[2]
        whole = zone.endswith(f".{base}") and not any(_under(p, zone) for p in public)
        found.add(zone if whole else name)
    return tuple(sorted(d for d in found if not any(d != o and _under(d, o) for o in found)))


def _proxmox_node(site: Site, host: str) -> bool:
    return "hypervisor" in expand_classes(site.catalogue, site.hosts[host].classes)


def split_dns(site: Site, host: str) -> SplitDns | None:
    """What a cloud VM sends to a Linux resolver of the site: its own over loopback where it
    provides one and chose none, else those the model hands it. None where there is no such
    resolver, where the host's mesh client writes the resolver, on a Proxmox node (its
    resolver file is a plain file the node role writes with systemd-resolved masked, so there is
    nothing to route by: `node_resolvers` puts the same servers first in that file) and on the image
    builder of an estate: its disk is the booked nodes', which have no way to the resolver."""
    require_host(site, host)
    return None if _proxmox_node(site, host) else _split(site, host)


def node_resolvers(site: Site, host: str) -> tuple[str, ...]:
    """The servers of a Proxmox node's resolver file: those `split_dns` would route the site's
    private names to, then the network's. A server that is down is skipped at once (the
    connection is refused), so the second one answers while the first is not up yet."""
    own = _split(site, host)
    return tuple(dict.fromkeys((*(own.servers if own else ()), *resolvers(site, host))))


def _split(site: Site, host: str) -> SplitDns | None:
    h = require_host(site, host)
    if (h.kind != "cloud_vm" or resolver_owner(site, host) != "product"
            or any(e.node_class in h.classes for e in site.cloud.estates.values())):
        return None
    linux = {p for s in site.services.values() if is_resolver(site, s)
             for p in providers(site, s.name) if site.hosts[p].kind != "appliance"}
    if host in linux and resolver_choice(site, host) is None:
        found, behind = ["127.0.0.1"], {host}
    else:
        owners = {a.address: a.owner for a in site_addresses(site)}
        found = [r for r in resolvers(site, host) if owners.get(r) in linux]
        behind = {owners[r] for r in found}
    return SplitDns(tuple(found), private_domains(site, behind)) if found else None


def _under(name: str, parent: str) -> bool:
    return name == parent or name.endswith(f".{parent}")
