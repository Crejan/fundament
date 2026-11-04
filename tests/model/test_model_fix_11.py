"""fix-11: a site runs several DNS services, a host or its class chooses one, a mesh provider
with `dns` is one, and every resolver writer is bound from one owner."""

from __future__ import annotations

import pytest

from fundament_model import ModelError, resolver_owner, resolvers
from fundament_model.bindings import bind_mesh_peer, bind_proxmox

SECOND = ("resolver-b:\n  type: dns\n  provided_by: {host: store}\n"
          "  params: {upstreams: [203.0.113.54]}\n")


def _choose(copy, host: str, name: str) -> None:
    copy.append(f"hosts/{host}.yml", f"resolver: {name}\n")


def test_no_choice_keeps_the_derivation_and_the_client_off(second):
    assert second.info.providers["overlay"]["dns"] == {"domain": "mesh.example.net"}
    assert {resolver_owner(second, h) for h in second.hosts} == {"product"}
    assert bind_mesh_peer(second, "hv1")["mesh_peer_dns"] is False
    assert bind_proxmox(second, "hv1")["proxmox_resolver_owner"] == "product"


def test_a_host_chooses_one_of_several_dns_services(copy_two):
    copy_two.append("services.yml", SECOND)
    both = copy_two.load()
    assert resolvers(both, "fw") == ("198.51.100.10", "198.51.100.66")
    _choose(copy_two, "fw", "resolver-b")
    assert resolvers(copy_two.load(), "fw") == ("198.51.100.66",)


def test_a_class_chooses_and_the_host_wins(copy_two):
    copy_two.append("services.yml", SECOND)
    copy_two.append("catalogue/classes.yml", "  resolver: resolver\n")
    assert resolvers(copy_two.load(), "desk1") == ("198.51.100.10",)
    _choose(copy_two, "desk1", "resolver-b")
    assert resolvers(copy_two.load(), "desk1") == ("198.51.100.66",)


def test_the_mesh_resolver_leaves_the_file_to_the_client(copy_two):
    _choose(copy_two, "hv1", "overlay")
    loaded = copy_two.load()
    assert resolvers(loaded, "hv1") == () and resolver_owner(loaded, "hv1") == "mesh"
    assert bind_mesh_peer(loaded, "hv1")["mesh_peer_dns"] is True
    assert bind_proxmox(loaded, "hv1")["proxmox_resolver_owner"] == "mesh"


@pytest.mark.parametrize("host, name, why", [
    ("hv2", "overlay", "is a mesh the host is no peer of"),
    ("hv1", "resolver", "is the host's own"),
    ("hv2", "sshd", "is a ssh service, not a dns one"),
    ("hv2", "far-box", "is a provider that brings no resolver"),
    ("hv2", "nowhere", "is no dns service and no provider of the site"),
    ("hv2", "resolver-b", "is not reached from the host"),
])
def test_a_choice_the_host_cannot_reach_is_refused(copy_two, host, name, why):
    copy_two.append("services.yml", SECOND)
    _choose(copy_two, host, name)
    with pytest.raises(ModelError, match=f"host {host}: resolver {name} {why}"):
        copy_two.load()


def test_a_mesh_dns_block_names_its_domain(copy_two):
    copy_two.replace("site.yml", "dns: {domain: mesh.example.net}", "dns: {}")
    with pytest.raises(ModelError, match="provider overlay dns: missing domain"):
        copy_two.load()
