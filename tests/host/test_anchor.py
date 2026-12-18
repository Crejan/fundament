"""The anchor's root half: what `fundament-anchor-apply` applies, removes and remembers.

It is on the path that licenses a running session, so a peer that fails must cost that peer and
nothing else. `wg` and `ip` are stand-in programs the program really starts; what is read is
the calls they received, the reply on stdout, the state file and the exit status.
"""

import io
import json
import sys

import pytest
from stand_in import stand_in

import fundament_host
from fundament_host import anchor

KEY_A = "00cmPsixxvYrQdUPskEOTLXg+yUibzcx9SQMhWaB+QI="
KEY_B = "rI2xHYzeY5Eqj0WfRFZapOAPg4fPHbr8F7scFOgrnGI="
POOL = "198.51.100.64/27"


def peer(key, ip):
    return {"pubkey": key, "ip": ip}


A = peer(KEY_A, "198.51.100.70")
B = peer(KEY_B, "198.51.100.71")


class Anchor:
    def __init__(self, tmp_path, monkeypatch):
        self.dir = tmp_path
        self.calls = tmp_path / "calls.jsonl"
        self.rules = tmp_path / "rules.json"
        self.state = tmp_path / "wg0-booking-peers.json"
        self.misbehave()
        settings = tmp_path / "settings.json"
        settings.write_text(json.dumps({"interface": "wg0", "pool": POOL, "reserved": []}))
        # A hanging stand-in costs the whole timeout; a stand-in that answers takes milliseconds.
        tools = {name: fundament_host.tool(self._stand_in(name), timeout=1)
                 for name in ("wg", "ip")}
        monkeypatch.setattr(anchor, "SETTINGS", str(settings))
        monkeypatch.setattr(anchor, "STATE_DIR", str(tmp_path))
        monkeypatch.setattr(anchor, "tool", lambda name, timeout: tools[name])

    def _stand_in(self, name):
        return stand_in(self.dir / name, (
            f"#!{sys.executable}\n"
            "import json, os, sys, time\n"
            "here = os.path.dirname(os.path.abspath(sys.argv[0]))\n"
            f"call = [{name!r}] + sys.argv[1:]\n"
            f"open(os.path.join(here, {self.calls.name!r}), 'a').write(json.dumps(call) + '\\n')\n"
            f"rules = json.load(open(os.path.join(here, {self.rules.name!r})))\n"
            "text = ' '.join(call)\n"
            "if any(part in text for part in rules['hang']):\n"
            "    time.sleep(30)\n"
            "if any(part in text for part in rules['fail']):\n"
            "    sys.exit('RTNETLINK answers: no')\n"))

    def misbehave(self, fail=(), hang=()):
        self.rules.write_text(json.dumps({"fail": list(fail), "hang": list(hang)}))

    def run(self, verb, desired=None):
        return anchor.apply(verb, io.StringIO(json.dumps(desired)))

    def started(self):
        if not self.calls.exists():
            return []
        return [json.loads(line) for line in self.calls.read_text().splitlines()]

    def live(self):
        return json.loads(self.state.read_text())


@pytest.fixture
def host(tmp_path, monkeypatch):
    return Anchor(tmp_path, monkeypatch)


def test_apply_sets_the_peer_its_route_and_remembers_it(host, capsys):
    assert host.run("apply", [A]) == 0
    assert host.started() == [
        ["wg", "set", "wg0", "peer", KEY_A, "allowed-ips", "198.51.100.70/32"],
        ["ip", "route", "replace", "198.51.100.70/32", "dev", "wg0"],
    ]
    assert host.live() == [A]
    assert capsys.readouterr().out == "applied 1 peers, removed 0\n"


def test_a_peer_no_longer_wanted_is_removed_with_its_route(host):
    host.state.write_text(json.dumps([A]))
    assert host.run("apply", []) == 0
    assert host.started() == [["wg", "set", "wg0", "peer", KEY_A, "remove"],
                              ["ip", "route", "del", "198.51.100.70/32", "dev", "wg0"]]
    assert host.live() == []


@pytest.mark.parametrize("how", ["fail", "hang"])
def test_a_peer_that_fails_or_hangs_costs_only_itself(host, capsys, how):
    """A `wg set` that never returns is the same to the loop as one that failed: the next peer
    is still tried and the failed one is not remembered as live."""
    host.misbehave(**{how: [KEY_A]})
    assert host.run("apply", [A, B]) == 0
    assert host.live() == [B]
    assert "applied 1 peers, removed 0, FAILED 1" in capsys.readouterr().out


def test_a_route_that_hangs_is_reported_and_the_peer_still_counts(host, capsys):
    host.misbehave(hang=["route"])
    host.run("apply", [A])
    assert host.live() == [A]
    assert "route for 198.51.100.70 timed out" in capsys.readouterr().out


def test_a_replay_that_loses_a_peer_fails_its_unit(host):
    """A boot that brought back half the peers must not leave a green unit."""
    host.state.write_text(json.dumps([A, B]))
    host.misbehave(fail=[KEY_B])
    assert host.run("replay") == 1
    host.misbehave()
    assert host.run("replay") == 0


def test_a_set_with_one_malformed_entry_is_refused_whole_and_touches_nothing(host):
    """Left out, the entry's peer would be removed."""
    with pytest.raises(anchor.Refused):
        host.run("apply", [A, peer("nonsense", "198.51.100.71")])
    assert host.started() == [] and not host.state.exists()


def test_a_state_file_that_cannot_be_read_is_said(host, caplog):
    """Read as "no peers yet" silently, a stale peer would never be removed again."""
    host.state.write_text("{ torn")
    assert host.run("apply", [A]) == 0
    warned = [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]
    assert len(warned) == 1 and "wg0-booking-peers.json ignored" in warned[0]
    assert host.live() == [A]


def test_a_state_that_cannot_be_written_is_a_refusal_the_service_sees(host):
    host.state.mkdir()
    with pytest.raises(anchor.Refused, match="not written"):
        host.run("apply", [A])


def test_the_state_is_replaced_atomically_and_root_only(host):
    host.state.write_text("[]")
    host.run("apply", [A])
    assert host.state.stat().st_mode & 0o777 == 0o600
    assert not [p.name for p in host.dir.iterdir() if p.name.startswith(".")]
