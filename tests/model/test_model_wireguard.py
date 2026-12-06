"""A wireguard interface is rendered from the model: addresses, listen port, peers and their
public halves, and no slot of its private key is left unread."""

from __future__ import annotations

import pytest

from fundament_model import ModelError
from fundament_model.bindings import Lookup, Refusal, bind_wireguard
from fundament_model.people import converged
from fundament_model.slot_reads import unread_slots


def tunnels(site, host):
    return {t["name"]: t for t in bind_wireguard(site, host)["wireguard_tunnels"]}


def test_a_spoke_dials_its_peer_by_the_models_endpoint_and_routes(site):
    wg0 = tunnels(site, "spoke1")["wg0"]
    (peer,) = wg0["peers"]
    # A host that dials holds a host route; the peer's own tunnel address leads its routes.
    assert wg0["addresses"] == ["198.51.100.138/32", "2001:db8:0:40::138/128"]
    assert peer["name"] == "fw" and peer["endpoint"] == "198.51.100.194:51820"
    assert peer["keepalive"] == 25
    assert peer["allowed"][:2] == ["198.51.100.129/32", "2001:db8:0:40::129/128"]
    assert "192.0.2.0/26" in peer["allowed"] and "listen_port" not in wg0


def test_the_node_tunnel_joins_its_anchor_and_its_management_peer(site):
    anchor = tunnels(site, "anchor1")["wgn"]
    # A listener holds its segment's prefix, and the management peer is the one peer it lists.
    assert anchor["listen_port"] == 51820 and anchor["addresses"] == ["198.51.100.65/27"]
    assert [p["allowed"] for p in anchor["peers"]] == [["198.51.100.66/32"]]
    assert "endpoint" not in anchor["peers"][0]
    manager = tunnels(site, "spoke1")["wgb"]["peers"][0]
    assert manager["name"] == "anchor1" and manager["endpoint"].endswith(":51820")
    assert manager["allowed"][0] == "198.51.100.65/32"


def test_every_private_key_is_a_lookup_of_the_interfaces_own_slot(site):
    keys = bind_wireguard(site, "spoke1")["wireguard_keys"]
    assert keys == {"wg0": Lookup("host/spoke1/wireguard-wg0"),
                    "wgb": Lookup("host/spoke1/wireguard-wgb")}


def test_every_wireguard_key_slot_of_a_converged_host_is_read_by_the_role(site, second):
    # The appliance's own slot waits for its converge area; a host the product does not
    # converge runs no role.
    for loaded in (site, second):
        idle = {h for h in loaded.hosts if not converged(loaded, h)}
        unread = [f for f in unread_slots(loaded) if "wireguard" in f]
        assert all(any(f"host/{h}/" in f for h in idle) for f in unread)


def test_a_peer_without_its_public_half_refuses_the_tunnel_and_names_the_file(copy):
    (copy.root / "public/host/fw/wireguard-wg0.pub").unlink()
    refused = bind_wireguard(copy.load(), "spoke1")["wireguard_tunnels"]
    assert isinstance(refused, Refusal)
    assert "public/host/fw/wireguard-wg0.pub is missing" in refused.why
    assert "fundament secret init host/fw/wireguard-wg0" in refused.why


def test_a_half_that_is_no_wireguard_key_is_a_finding(copy):
    (copy.root / "public/host/fw/wireguard-wg0.pub").write_text("not a key\n")
    with pytest.raises(ModelError, match="wireguard-wg0.pub is not one whole WireGuard public key"):
        copy.load()
