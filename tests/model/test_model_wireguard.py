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


def _cloud_centre(copy):
    """A second cloud VM, the centre of a star: its address is the provider's, so its public name
    is the only thing a spoke can dial. The VM spoke1 and the appliance both dial it."""
    centre = copy.data("hosts/spoke1.yml")
    centre["interfaces"] = [
        {"name": "eth0", "type": "ethernet", "mac": "02:00:00:00:05:09"},
        {"name": "wg0", "type": "wireguard", "listen_port": 51821,
         "peers": [{"host": "spoke1", "allowed": ["remote"]},
                   {"host": "fw", "allowed": ["office"]}]}]
    centre["names"] = [{"name": "hub", "public": True}]
    copy.write("hosts/hub2.yml", centre)
    copy.append("attachments/remote.yml", "11: {owner: hub2, interface: wg0, static: true}\n")
    (copy.root / "public/host/hub2").mkdir()
    (copy.root / "public/host/hub2/wireguard-wg0.pub").write_text(
        (copy.root / "public/host/spoke1/wireguard-wg0.pub").read_text())
    copy.replace("hosts/spoke1.yml", "keepalive: 25}", "keepalive: 25}\n"
                 "      - {host: hub2, allowed: [remote], endpoint: {name: hub}, keepalive: 25}")
    copy.replace("hosts/fw.yml", "      - {host: spoke1, allowed: [remote]}",
                 "      - {host: spoke1, allowed: [remote]}\n"
                 "      - {host: hub2, allowed: [remote], endpoint: {name: hub}}")


def test_a_spoke_dials_a_cloud_centre_by_its_public_name(copy):
    """The centre holds no address of the model, so the endpoint is its public name, the dynamic
    record the DNS play writes, for a Linux spoke and for the appliance that dials out."""
    from fundament_model import public_dns_inputs, wireguard_peers

    _cloud_centre(copy)
    site = copy.load()
    peers = {p["name"]: p for p in tunnels(site, "spoke1")["wg0"]["peers"]}
    assert peers["hub2"]["endpoint"] == "hub.example.org:51821"
    assert peers["fw"]["endpoint"] == "198.51.100.194:51820"
    [dialled] = [p for p in wireguard_peers(site, "fw", "wg0") if p.host == "hub2"]
    assert (dialled.endpoint, dialled.port) == ("hub.example.org", 51821)
    assert "hub.example.org" in public_dns_inputs(site, "hub2")["names"]

    # A name the centre does not publish is no way to dial it.
    copy.replace("hosts/hub2.yml", "name: hub", "name: elsewhere")
    with pytest.raises(ModelError, match="peer hub2 has no public name hub"):
        copy.load()
