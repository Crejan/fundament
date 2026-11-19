"""The booking-managed WireGuard peer set on the host that owns the licensing
tunnel.

Two callers, both unattended: an SSH forced command the booking service drives,
and a oneshot that replays the set after wg-quick. Both are on the path that
licenses a running DCV session, so what happens when one `wg set` misbehaves is
the whole point of these cases - a peer that fails must cost that peer and
nothing else.

`wg` and `ip` are stand-in programs the helper really starts, bound where it
would bind the installed ones; what is read is the calls they received, the
reply on stdout, the state file and the exit status.
"""

import importlib.machinery
import importlib.util
import io
import json
import logging
import os
import pathlib
import re
import subprocess
import sys

import pytest
from stand_in import stand_in

import fundament_host

ROOT = pathlib.Path(__file__).resolve().parents[2]
ROLES = ROOT / "collections/ansible_collections/fundament/workstation/roles"
ROLE = ROLES / "license_peers"
SCRIPT = ROLE / "files/fundament-license-peers"

KEY_A = "00cmPsixxvYrQdUPskEOTLXg+yUibzcx9SQMhWaB+QI="
KEY_B = "rI2xHYzeY5Eqj0WfRFZapOAPg4fPHbr8F7scFOgrnGI="
KEY_STATIC = "yAnLdG7VTZBk7wGqM3rWpEo9cPmkTv0nKQx1YbHsJlE="


def _load(name, path):
    """The file ships without a .py suffix, so it needs the loader by name."""
    loader = importlib.machinery.SourceFileLoader(name, str(path))
    spec = importlib.util.spec_from_loader(name, loader)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    loader.exec_module(module)
    return module


# The helper takes over the root logger on import; give it back, the host library's own tests
# count its handlers.
_root_handlers = list(logging.getLogger().handlers)
peers = _load("fundament_license_peers", SCRIPT)
logging.getLogger().handlers[:] = _root_handlers


def peer(key, ip):
    return {"pubkey": key, "ip": ip}


class Host:
    """A licensing host as far as the helper sees one."""

    def __init__(self, tmp_path, monkeypatch):
        self.dir = tmp_path
        self.calls = tmp_path / "calls.jsonl"
        self.rules = tmp_path / "rules.json"
        self.state = tmp_path / "wg0-booking-peers.json"
        self.static = tmp_path / "wg0-static-peers.json"
        self.misbehave()
        # Five seconds: the stand-ins are scanned once ever (`stand_in`), but a Python start
        # under a full parallel run takes up to about a second at its tail, so one second
        # timed out a call that does not hang.
        tools = {name: fundament_host.tool(self._stand_in(name), timeout=5) for name in ("wg", "ip")}
        self.asked = []
        monkeypatch.setattr(peers, "STATE", str(self.state))
        monkeypatch.setattr(peers, "STATIC", str(self.static))
        monkeypatch.setattr(peers, "tool", lambda name, timeout: (self.asked.append((name, timeout)), tools[name])[1])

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
        """Fragments of a command line whose command exits 1, or never returns."""
        self.rules.write_text(json.dumps({"fail": list(fail), "hang": list(hang)}))

    def run(self, verb, desired=None):
        return peers.main(verb, io.StringIO(desired if isinstance(desired, str) else json.dumps(desired)))

    def started(self, word=None):
        if not self.calls.exists():
            return []
        calls = [json.loads(line) for line in self.calls.read_text().splitlines()]
        return [call for call in calls if word is None or word in call]

    def live(self):
        return json.loads(self.state.read_text())


@pytest.fixture
def host(tmp_path, monkeypatch):
    return Host(tmp_path, monkeypatch)


# --- what a good run does ----------------------------------------------------

def test_apply_sets_the_peer_its_route_and_remembers_it(host, capsys):
    assert host.run("apply", [peer(KEY_A, "10.100.0.5")]) == 0
    assert host.started() == [
        ["wg", "set", "wg0", "peer", KEY_A, "allowed-ips", "10.100.0.5/32"],
        ["ip", "route", "replace", "10.100.0.5/32", "dev", "wg0"],
    ]
    assert host.live() == [peer(KEY_A, "10.100.0.5")]
    assert capsys.readouterr().out == "applied 1 peers, removed 0\n"


def test_a_peer_no_longer_wanted_is_removed_with_its_route(host):
    host.state.write_text(json.dumps([peer(KEY_A, "10.100.0.5")]))
    assert host.run("apply", []) == 0
    assert host.started() == [["wg", "set", "wg0", "peer", KEY_A, "remove"],
                              ["ip", "route", "del", "10.100.0.5/32", "dev", "wg0"]]
    assert host.live() == []


def test_replay_reapplies_the_persisted_set_and_the_static_peers(host):
    host.state.write_text(json.dumps([peer(KEY_A, "10.100.0.5")]))
    host.static.write_text(json.dumps([peer(KEY_STATIC, "10.100.0.2")]))
    assert host.run("replay", None) == 0
    assert [call[4] for call in host.started("allowed-ips")] == [KEY_A, KEY_STATIC]
    assert host.started("remove") == []


def test_a_static_peer_is_never_removed(host):
    """It is not in the managed set, so a reconcile that drops everything must
    still leave the booking host's own tunnel up - even where the managed
    state has come to list it."""
    host.static.write_text(json.dumps([peer(KEY_STATIC, "10.100.0.2")]))
    host.state.write_text(json.dumps([peer(KEY_STATIC, "10.100.0.2"), peer(KEY_A, "10.100.0.5")]))
    host.run("apply", [])
    assert [call[4] for call in host.started("remove")] == [KEY_A]


# --- one peer's failure costs that peer --------------------------------------

@pytest.mark.parametrize("how", ["fail", "hang"])
def test_a_peer_that_fails_or_hangs_costs_only_itself(host, capsys, how):
    """A `wg set` that never returns is the same thing to the loop as one that
    failed: this peer did not apply, the next one still must, and the peer that
    did not apply is not remembered as live."""
    host.misbehave(**{how: [KEY_A]})
    assert host.run("apply", [peer(KEY_A, "10.100.0.5"), peer(KEY_B, "10.100.0.6")]) == 0
    assert host.live() == [peer(KEY_B, "10.100.0.6")]
    assert "applied 1 peers, removed 0, FAILED 1" in capsys.readouterr().out


def warned(caplog):
    return [r.getMessage() for r in caplog.records if r.levelname == "WARNING"]


def test_why_a_peer_failed_is_in_the_journal_at_warning(host, caplog):
    """`FAILED 1` was all there was: wg's own complaint went nowhere a
    `journalctl -p warning` could find."""
    host.misbehave(fail=[KEY_A])
    host.run("apply", [peer(KEY_A, "10.100.0.5")])
    assert len(warned(caplog)) == 1
    assert re.search(r" set wg0 peer .* exited 1: RTNETLINK answers: no$", warned(caplog)[0])


def test_a_route_that_hangs_is_reported_and_the_peer_still_counts(host, capsys):
    """`wg set` applied; only the kernel /32 did not. The peer is live."""
    host.misbehave(hang=["route"])
    host.run("apply", [peer(KEY_A, "10.100.0.5")])
    assert host.live() == [peer(KEY_A, "10.100.0.5")]
    assert "route for 10.100.0.5 timed out" in capsys.readouterr().out


@pytest.mark.parametrize("lost", [KEY_B, KEY_STATIC], ids=["a-managed-peer", "the-static-peer"])
def test_a_replay_that_loses_a_peer_fails_its_unit(host, lost):
    """It exited 0 whatever happened: a boot that brought back half the
    licensing peers left a green unit and nodes without a licence."""
    host.state.write_text(json.dumps([peer(KEY_A, "10.100.0.5"), peer(KEY_B, "10.100.0.6")]))
    host.static.write_text(json.dumps([peer(KEY_STATIC, "10.100.0.2")]))
    host.misbehave(fail=[lost])
    assert host.run("replay", None) == 1
    host.misbehave()
    assert host.run("replay", None) == 0


# --- what arrives over SSH is checked ----------------------------------------

def test_a_malformed_entry_is_skipped_not_fatal(host, capsys):
    """Of the wrong shape or of the wrong type: a number where a key belongs
    was a TypeError out of the regex, and the whole set went unapplied."""
    host.run("apply", [peer("nonsense", "10.100.0.6"), peer(KEY_B, "999.0.0.1"),
                       {"pubkey": 5, "ip": "10.100.0.5"}, "text", peer(KEY_A, "10.100.0.5")])
    assert host.live() == [peer(KEY_A, "10.100.0.5")]
    assert capsys.readouterr().out.count("skipped bad peer") == 4


@pytest.mark.parametrize("stdin", ["", "{not json", '{"pubkey": "x"}'])
def test_a_set_that_is_no_set_is_refused_in_one_line_and_touches_nothing(host, stdin):
    with pytest.raises(SystemExit) as refused:
        host.run("apply", stdin)
    assert "refused" in str(refused.value)
    assert host.started() == [] and not host.state.exists()


# --- the state file ----------------------------------------------------------

def test_the_state_is_replaced_atomically_and_root_only(host):
    """A fixed `.tmp` name is one file for two concurrent applies, and the mode
    was whatever the umask happened to be, in /etc/wireguard."""
    host.state.write_text("[]")
    host.run("apply", [peer(KEY_A, "10.100.0.5")])
    assert host.state.stat().st_mode & 0o777 == 0o600
    assert not [p.name for p in host.dir.iterdir() if p.name.startswith(".")]


def test_a_state_file_that_cannot_be_read_is_said(host, caplog):
    """It read as "no peers yet", silently: nothing stale was ever removed
    again, and a returned node kept its place on the licensing tunnel."""
    host.state.write_text("{ torn")
    assert host.run("apply", [peer(KEY_A, "10.100.0.5")]) == 0
    assert len(warned(caplog)) == 1 and "wg0-booking-peers.json ignored" in warned(caplog)[0]
    assert host.live() == [peer(KEY_A, "10.100.0.5")]


def test_a_state_that_cannot_be_written_is_a_refusal_the_service_sees(host):
    host.state.mkdir()
    with pytest.raises(SystemExit) as refused:
        host.run("apply", [peer(KEY_A, "10.100.0.5")])
    assert "not written" in str(refused.value)


# --- where the tools come from -----------------------------------------------

def test_the_tools_are_asked_for_by_name_with_a_deadline(host):
    """A bare name, which the library resolves over its own fixed PATH: an SSH
    forced command inherits whatever PATH the client's side sent."""
    host.run("apply", [])
    assert host.asked == [("wg", peers.COMMAND_TIMEOUT), ("ip", peers.COMMAND_TIMEOUT)]


def test_a_tool_that_is_not_installed_says_so_and_applies_nothing(monkeypatch):
    def absent(name, timeout):
        raise fundament_host.CommandFailed([name], "is not installed", answered=False)

    monkeypatch.setattr(peers, "tool", absent)
    with pytest.raises(SystemExit, match="wg: is not installed; no peer was applied"):
        peers.main("apply", io.StringIO("[]"))


def test_nothing_is_configured_through_the_environment():
    """The environment of a forced command is partly the caller's."""
    source = SCRIPT.read_text()
    assert "import os" not in source and not re.search(r"\benv\(", source)


# --- the role that puts it on a host ------------------------------------------

def test_the_replay_unit_follows_wg_quick():
    unit = (ROLE / "templates/fundament-license-peers.service.j2").read_text()
    assert "SyslogIdentifier=fundament-license-peers\n" in unit
    assert "PartOf=wg-quick@wg0.service\n" in unit  # a wg-quick restart drops every runtime peer


def test_the_helper_starts_as_a_program():
    """The unit names the kit's on a host; here the test's interpreter stands
    in. An unknown verb is refused before a tool is bound, so it needs neither
    wg nor root - and would say "wg is not installed" if that order changed."""
    done = subprocess.run([sys.executable, str(SCRIPT), "flush"], capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], "PYTHONPATH": str(ROOT / "python/host/src")}, timeout=30)
    assert done.returncode == 1 and "unknown verb 'flush'" in done.stderr
