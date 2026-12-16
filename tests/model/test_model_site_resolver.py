"""A site that runs its own resolver on a managed host states a service type flagged
`resolver`: the product's resolver contract holds for it and the product installs no Unbound."""

from __future__ import annotations

from typing import Any

from fundament_model.derived import derive_flows
from fundament_model.profile_table import params_for
from fundament_model.resolve import site_addresses
from fundament_model.servers import resolvers, segment_resolvers

PRODUCT_ROLES = ("fundament.network.unbound_resolver", "fundament.network.unbound_stub_zones")
OWN_TYPE = (
    "site-resolver:\n  description: The site's own resolver.\n  endpoints:\n"
    "    dns-udp: {port: 53, proto: udp}\n    dns-tcp: {port: 53, proto: tcp}\n"
    "  units: [site-resolver.service]\n  resolver: true\n  params:\n"
    "    upstreams: {type: list, default: []}\n")


def _own_resolver(copy: Any) -> None:
    """The second site's resolver, on hv1, as a service of a site type flagged `resolver`."""
    copy.append("catalogue/service-types.yml", OWN_TYPE)
    copy.replace("services.yml", "resolver:\n  type: dns\n", "resolver:\n  type: site-resolver\n")


def _roles(site: Any, host: str) -> set[str]:
    return {key.rpartition(".")[0] for key in params_for(site, host)}


def _contract(site: Any) -> dict[str, Any]:
    """What the model hands out and derives for a resolver, whatever the type's name."""
    flows = [f for f in derive_flows(site, site_addresses(site)) if f.origin in ("dns", "dns-zone")]
    return {
        "hosts": {h: resolvers(site, h) for h in site.hosts},
        "segments": {s: segment_resolvers(site, s) for s in site.segments},
        "flows": flows,
        "endpoints": [(e.proto, e.ports.first) for e in site.services["resolver"].endpoints]}


def test_the_product_installs_no_resolver_beside_a_sites_own(copy_two):
    product = copy_two.load()
    assert set(PRODUCT_ROLES) <= _roles(product, "hv1")
    _own_resolver(copy_two)
    own = copy_two.load()
    assert not set(PRODUCT_ROLES) & _roles(own, "hv1")


def test_a_sites_own_resolver_keeps_the_resolver_contract(copy_two):
    product = _contract(copy_two.load())
    _own_resolver(copy_two)
    own = _contract(copy_two.load())
    assert own == product
    assert own["flows"] and ("udp", 53) in own["endpoints"] and ("tcp", 53) in own["endpoints"]
