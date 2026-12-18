"""The wg-quick file the role writes: the interface, then one block per peer."""

import pathlib

import jinja2

ROLE = (pathlib.Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/network/roles/wireguard")
KEY = "A" * 43 + "="
PEER = "B" * 43 + "="


def render(item, keys):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROLE / "templates")),
                             trim_blocks=True, undefined=jinja2.StrictUndefined,
                             keep_trailing_newline=True)
    return env.get_template("wg.conf.j2").render(item=item, wireguard_keys=keys)


def test_a_dialling_interface_has_its_peer_with_endpoint_and_keepalive():
    text = render({"name": "wg0", "addresses": ["192.0.2.5/32"],
                   "peers": [{"name": "hub", "public_key": PEER, "allowed": ["192.0.2.1/32"],
                              "endpoint": "198.51.100.7:51820", "keepalive": 25}]},
                  {"wg0": KEY + "\n"})
    assert text.splitlines()[1:] == [
        "[Interface]", f"PrivateKey = {KEY}", "Address = 192.0.2.5/32", "",
        "[Peer]", "# hub", f"PublicKey = {PEER}", "AllowedIPs = 192.0.2.1/32",
        "Endpoint = 198.51.100.7:51820", "PersistentKeepalive = 25"]


def test_a_listener_without_peers_is_an_interface_alone():
    text = render({"name": "wgn", "addresses": ["192.0.2.1/24"], "listen_port": 51820,
                   "peers": []}, {"wgn": KEY})
    assert "ListenPort = 51820" in text and "[Peer]" not in text


def test_a_tunnel_comes_up_where_its_peers_name_does_not_resolve():
    # wg-quick resolves an Endpoint when it brings the interface up and stops where the name does
    # not answer: a peer dialled by name has no Endpoint in the file, the reresolve program sets it.
    text = render({"name": "wg0", "addresses": ["192.0.2.5/32"],
                   "peers": [{"name": "hub", "public_key": PEER, "allowed": ["192.0.2.1/32"],
                              "endpoint": "hub.example.org:51820", "endpoint_named": True,
                              "keepalive": 25}]},
                  {"wg0": KEY})
    assert "Endpoint" not in text and "PersistentKeepalive = 25" in text
