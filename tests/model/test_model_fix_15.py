"""fix-15: a mesh peer whose node role writes the resolver file writes it again after its DNS
switch, with the node role's values; a peer the product writes no resolver file on gets none."""

from __future__ import annotations

from fundament_model.bindings import bind_mesh_peer, bind_proxmox


def test_a_node_peer_carries_the_node_roles_resolver(second):
    node, peer = bind_proxmox(second, "hv1"), bind_mesh_peer(second, "hv1")
    assert node["proxmox_dns_servers"]
    assert peer["mesh_peer_resolver_servers"] == node["proxmox_dns_servers"]
    assert peer["mesh_peer_resolver_search"] == node["proxmox_dns_search"]


def test_a_peer_whose_resolver_is_the_mesh_gets_no_file(copy_two):
    copy_two.append("hosts/hv1.yml", "resolver: overlay\n")
    peer = bind_mesh_peer(copy_two.load(), "hv1")
    assert peer["mesh_peer_resolver_servers"] == [] == peer["mesh_peer_resolver_search"]


def test_a_peer_without_the_node_role_gets_no_file(copy_two):
    copy_two.append("services.yml", "mesh-desk:\n  type: mesh-peer\n  provided_by: {host: desk1}\n"
                    "  params: {provider: overlay}\n")
    peer = bind_mesh_peer(copy_two.load(), "desk1")
    assert peer["mesh_peer_resolver_servers"] == []
