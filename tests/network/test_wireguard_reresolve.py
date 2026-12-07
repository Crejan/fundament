"""A peer dialled by name is resolved again while its handshake is stale: from the model's binding
through the role's settings file to the program the timer runs. The stand-in answers as `wg show`
and `wg set` do."""

from __future__ import annotations

import json
from pathlib import Path

import jinja2
import pytest
from host.fake_command import calls, fake

from fundament_host import wg_reresolve
from fundament_model.bindings import bind_wireguard

ROLE = (Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/network/roles/wireguard")
NOW = 1_000_000
STALE = NOW - wg_reresolve.STALE_AFTER - 1
OLD = "192.0.2.1:51820"


def listed(tunnels: list[dict]) -> list[dict]:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(ROLE / "templates")),
                             trim_blocks=True, undefined=jinja2.StrictUndefined)
    text = env.get_template("wg-reresolve.json.j2").render(wireguard_tunnels=tunnels)
    return json.loads(text)["peers"]


def tick(tmp_path: Path, peers: list[dict], answers: dict) -> tuple[int, list[list[str]]]:
    wg = fake(tmp_path / "wg", answers)
    settings = tmp_path / "wg-reresolve.json"
    settings.write_text(json.dumps({"peers": peers, "wg_command": wg}))
    code = wg_reresolve.main(["--settings", str(settings)], clock=lambda: NOW)
    return code, [argv for argv, _env, _at in calls(tmp_path / "wg") if argv[0] == "set"]


def answers(key: str, stamp: int, **more) -> dict:
    return {"latest-handshakes": {"out": f"{key}\t{stamp}\n"},
            "endpoints": {"out": f"{key}\t{OLD}\n"}, "set": {}, **more}


def test_a_spoke_finds_its_hub_again_at_a_new_address(site, tmp_path):
    tunnels = bind_wireguard(site, "spoke1")["wireguard_tunnels"]
    dialled = {p["name"]: p for t in tunnels for p in t["peers"]}
    # The peer dialled by an address is not listed at all.
    assert "endpoint_named" not in dialled["fw"]
    (peer,) = listed(tunnels)
    assert peer == {"interface": "wgb", "public_key": dialled["anchor1"]["public_key"],
                    "endpoint": dialled["anchor1"]["endpoint"]}
    code, sets = tick(tmp_path, [peer], answers(peer["public_key"], STALE))
    assert code == 0
    assert sets == [["set", "wgb", "peer", peer["public_key"], "endpoint", peer["endpoint"]]]


PEER = {"interface": "wg0", "public_key": "A" * 43 + "=", "endpoint": "hub.example.org:51820"}


@pytest.mark.parametrize(("stamp", "set_again"), [
    (NOW - wg_reresolve.STALE_AFTER, False),  # fresh
    (STALE, True),
    (0, True),  # never a handshake: the tunnel came up while the peer was away
])
def test_only_a_stale_peer_is_resolved_again(tmp_path, stamp, set_again):
    code, sets = tick(tmp_path, [PEER], answers(PEER["public_key"], stamp))
    assert code == 0 and bool(sets) is set_again


def test_a_peer_the_interface_does_not_hold_is_never_added(tmp_path):
    # `wg set` would add it, without allowed addresses.
    code, sets = tick(tmp_path, [PEER], answers("B" * 43 + "=", STALE))
    assert code == 1 and sets == []


def test_a_name_that_does_not_resolve_fails_the_run_at_once(tmp_path):
    unresolved = {"set": {"rc": 1, "err": "Temporary failure in name resolution\n"}}
    code, sets = tick(tmp_path, [PEER, PEER], answers(PEER["public_key"], STALE, **unresolved))
    # Every peer is still asked, and wg is told not to wait and retry on its own.
    assert code == 1 and len(sets) == 2
    env = next(env for argv, env, _at in calls(tmp_path / "wg") if argv[0] == "set")
    assert env["WG_ENDPOINT_RESOLUTION_RETRIES"] == "0"
