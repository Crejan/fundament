"""What a mesh provider's routing peers do to the sources a routed segment sees.

A `mesh-peer` service whose `routes` name a segment makes its host a routing peer for it; the
management masquerades what a routing peer forwards (`MASQUERADE`), so a host on that segment
sees the routing peer's address on the segment, never a mesh address. A rule toward such a
segment names those addresses where its source is the mesh (`seen_by`); toward any other
segment, the mesh's prefix.
"""

from __future__ import annotations

import ipaddress

from .entities import Site
from .query import providers
from .resolve import host_addresses, site_addresses
from .sources import mesh_prefixes

# The name prefix that marks an object of the mesh's management as the product's.
MARK = "fundament:"
# The routing peers hide the mesh's addresses behind their own on the routed segment. Set by
# the operator's answer (Q4 a): the house router needs no static route for the mesh prefix.
MASQUERADE = True


def routing_peers(site: Site, provider: str) -> dict[str, list[str]]:
    """Routed segment -> the hosts that route it for the provider, by name."""
    out: dict[str, list[str]] = {}
    for svc in site.services.values():
        if svc.type != "mesh-peer" or svc.params.get("provider") != provider:
            continue
        for host in providers(site, svc.name):
            for seg in svc.params.get("routes") or ():
                if host not in out.setdefault(seg, []):
                    out[seg].append(host)
    return {seg: sorted(hosts) for seg, hosts in sorted(out.items())}


def seen_by(site: Site, provider: str, segment: str, host: str | None) -> tuple | None:
    """The networks a host on `segment` sees the provider's traffic arrive from, where that is
    not simply the provider's prefix; None where it is.

    A routing peer forwards what the mesh sends into its segment and masquerades it, so a host
    there sees the routing peers' addresses on the segment, /32 and /128. A host that is itself
    a routing peer of the segment also gets mesh traffic directly, from the prefix, and from
    the other routing peers' addresses."""
    peers = routing_peers(site, provider).get(segment) if MASQUERADE else None
    if not peers:
        return None
    out = [n for p in peers if p != host for n in _addresses(site, p, segment)]
    if host in peers:
        out = [*mesh_prefixes(site, provider), *out]
    return tuple(dict.fromkeys(out))


def _addresses(site: Site, host: str, segment: str) -> list:
    return [ipaddress.ip_network(a) for rec in host_addresses(site_addresses(site), host)
            if rec.segment == segment for a in (rec.address, rec.address6) if a]
