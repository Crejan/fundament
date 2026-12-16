"""`fundament ssh`, `fundament ssh-config` and `fundament cp`: the session's configuration
resolved offline with `ssh -G -F` on the example fixture, a pct guest's argv, the agent's
lifetime against a stand-in for ssh where the sandbox allows its socket, the refusal in an
agent session, the steps a copy runs."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest
from secret_fakes import build_store, derived, home_at
from stand_in import stand_in

import fundament_secrets
from fundament_cli import cp, ssh_session
from fundament_cli.converge import release, ssh
from fundament_cli.converge.ansible_cfg import SSH_CONFIG
from fundament_model import load_site
from fundament_model.inventory import PCT_CONNECTION, inventory
from fundament_secrets.generators import SshKey

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}


@pytest.fixture(scope="module")
def site():
    return load_site(EXAMPLE)


@pytest.fixture(scope="module")
def inv(site):
    return inventory(site)


@pytest.fixture
def tools():
    return ssh.resolve_tools()


def key_line() -> str:
    return SshKey().generate({})[1].fields["public_key"]


def written(tmp_path: Path, inv, tools, modes) -> Path:
    path = tmp_path / SSH_CONFIG
    path.write_text(ssh.session_config(tmp_path, inv, EXAMPLE, "example", tools["ssh"], modes,
                                       tmp_path / "sockets" / "a"))
    return path


def resolved(tools, config: Path, target: str) -> dict[str, str]:
    r = subprocess.run([tools["ssh"], "-G", "-F", str(config), target], capture_output=True,
                       text=True, check=True, env={"PATH": os.environ["PATH"]})
    out: dict[str, str] = {}
    for line in r.stdout.splitlines():
        key, _, value = line.partition(" ")
        out.setdefault(key, value)
    return out


def test_ssh_config_pins_the_half_and_never_trusts_on_first_use(tmp_path, site, inv, tools):
    strict = ssh.play_targets(site, inv.groups["managed"])
    halves = {"hv1": [f"hv1 {ssh.key_of(key_line())}"]}
    carried = {"jump": [f"jump {ssh.key_of(key_line())}"]}
    modes = ssh.session_modes(inv, strict, halves, carried)
    assert modes == {"hv1": ssh.HALF, "jump": ssh.CARRIED, "robot1": ssh.SLOT}
    config = written(tmp_path, inv, tools, modes)
    seed, copy = str(tmp_path / "known_hosts.seed"), str(tmp_path / "known_hosts")
    o = resolved(tools, config, "hv1.example")
    assert o["hostname"] == inv.hosts["hv1"]["ansible_host"] and o["hostkeyalias"] == "hv1"
    assert o["user"] == "root" and o["stricthostkeychecking"] == "true"
    assert o["userknownhostsfile"] == f"{seed} {copy}"
    assert o["batchmode"] == "yes" and o["passwordauthentication"] == "no"
    assert o["kbdinteractiveauthentication"] == "no" and o["forwardagent"] == "no"
    assert o["identitiesonly"] == "yes" and o["controlmaster"] == "false"
    assert o["identityfile"] == f"{EXAMPLE}/public/site/automation-key.pub"
    assert o["identityagent"] == str(tmp_path / "sockets" / "a")
    o = resolved(tools, config, "robot1.example")
    assert o["userknownhostsfile"] == seed and o["stricthostkeychecking"] == "true"
    # A host the converge would trust on first use has no block: strict on the seed alone.
    o = resolved(tools, config, "anchor1.example")
    assert o["hostname"] == "anchor1.example" and "hostkeyalias" not in o
    assert o["stricthostkeychecking"] == "true" and o["userknownhostsfile"] == seed
    refusal = ssh_session.unpinned_refusal(EXAMPLE, ["anchor1"])
    assert "a session never trusts on first use" in refusal
    assert "import-known-hosts" in refusal and "--limit anchor1" in refusal


def test_ssh_config_builds_the_runners_jump_path(tmp_path, site, inv, tools):
    modes = {"robot1": ssh.SLOT, "jump": ssh.HALF}
    config = written(tmp_path, inv, tools, modes)
    jump = inv.hosts["robot1"]["fundament_jump"]
    o = resolved(tools, config, "robot1.example")
    assert o["hostname"] == inv.hosts["robot1"]["ansible_host"]
    assert o["user"] == inv.hosts["robot1"]["ansible_user"] and o["hostkeyalias"] == "robot1"
    assert o["proxycommand"] == f"{tools['ssh']} -F {config} -W '[%h]:%p' jump.example"
    o = resolved(tools, config, "jump.example")
    assert o["hostname"] == jump["address"] and o["user"] == jump["user"]
    assert o["hostkeyalias"] == jump["host"] and "proxycommand" not in o


def test_the_session_config_sets_nothing_outside_its_site(tmp_path, site, inv, tools):
    strict = ssh.play_targets(site, inv.groups["managed"])
    halves = {h: [f"{h} {ssh.key_of(key_line())}"] for h in ssh.ssh_hosts(inv)}
    config = written(tmp_path, inv, tools, ssh.session_modes(inv, strict, halves, {}))
    for name in ("other.example.org", "hv1", inv.hosts["hv1"]["ansible_host"], "example"):
        assert resolved(tools, config, name) == resolved(tools, Path(os.devnull), name), name


def test_pct_guest_runs_pct_on_its_node(site, inv):
    guests = sorted(h for h, v in inv.hosts.items()
                    if v.get("ansible_connection") == PCT_CONNECTION)
    assert guests, "the example has a pct guest"
    guest = guests[0]
    node, vmid = inv.hosts[guest]["fundament_parent"], inv.hosts[guest]["proxmox_vmid"]
    way = ssh_session.reach(site, inv, guest)
    assert way == ssh_session.Reach(node, vmid)
    assert ssh_session.hops(inv, way) == [node]
    config = Path("/s/ssh_config")
    assert ssh_session.session_argv("/bin/ssh", config, "example", way, [], False) == [
        "/bin/ssh", "-F", "/s/ssh_config", "-t", f"{node}.example", "--",
        "pct", "enter", str(vmid)]
    assert ssh_session.session_argv("/bin/ssh", config, "example", way,
                                    ["cat", "/etc/a b"], False) == [
        "/bin/ssh", "-F", "/s/ssh_config", f"{node}.example", "--",
        "pct", "exec", str(vmid), "--", "cat", "'/etc/a b'"]


def test_ssh_command_keeps_every_argument_as_given(site, inv):
    given = ["stat", "-c", "%U:%G %a %s", "/a b/it's", 'say "hi"', "$HOME", "*.log", "100%"]
    guest = sorted(h for h, v in inv.hosts.items()
                   if v.get("ansible_connection") == PCT_CONNECTION)[0]
    vmid = inv.hosts[guest]["proxmox_vmid"]
    config = Path("/s/ssh_config")
    for way in (ssh_session.Reach("hv1"), ssh_session.reach(site, inv, guest)):
        argv = ssh_session.session_argv("/bin/ssh", config, "example", way, given, False)
        remote = shlex.split(" ".join(argv[argv.index("--") + 1:]))
        assert remote == (given if way.vmid is None else
                          ["pct", "exec", str(vmid), "--", *given])


# -- a session against a stand-in for ssh ------------------------------------------------------


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV},
                          capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture
def world(monkeypatch, short_home):
    """A site checkout on a clean main in a home short enough for the session's sockets, with
    hv1's half committed, its automation key in a memory store."""
    top = short_home
    monkeypatch.delenv(ssh_session.AGENT_SESSION, raising=False)
    home_at(monkeypatch, top)
    (top / "secrets" / "s").mkdir(parents=True)
    site = top / "example"
    shutil.copytree(EXAMPLE, site)
    private, public = SshKey().generate({})
    (site / "public" / "site").mkdir(parents=True, exist_ok=True)
    (site / "public" / "site" / "automation-key.pub").write_bytes(public.public_half + b"\n")
    half = site / "public" / "host" / "hv1" / "ssh-host-key.pub"
    half.parent.mkdir(parents=True)
    half.write_text(key_line() + "\n")
    git(site, "init", "-q", "--template=", "-b", "main")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "site")
    store = build_store(top / "store-view", slots=(
        derived("site/automation-key", "blob", "stop"),),
        entities={"host": None, "service": None, "account": None, "person": None})
    store.put("site/automation-key", private, "blob")
    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda d, public_root=None, view=None, checkout=None: store)
    monkeypatch.setattr(release, "product_checkout", lambda: None)
    settings = top / ".config" / "fundament" / "secrets" / "converge"
    settings.mkdir(parents=True)
    (settings / "example.example.org.toml").write_text("agent_key_lifetime = 600\n")
    (settings / "example.example.org.toml").chmod(0o600)
    state = top / ".local" / "state" / "fundament" / "example.example.org"
    return {"top": top, "site": site, "state": state, "private": private}


FAKE_SSH = """#!/bin/sh
# What the session hands ssh: the argv, the agent's keys and pid; then the remote's exit.
here="${0%/*}"
printf '%s\\n' "$@" > "$here/argv"
"$SSH_ADD" -L > "$here/keys"
dir="$(sed -n 2p "$here/argv" | xargs dirname)"
cp "$dir/agent.pid" "$here/agent.pid"
cp "$dir/known_hosts.seed" "$here/seed"
exit 7
"""


@pytest.fixture
def fake_ssh(world, monkeypatch, tools):
    fake = stand_in(world["top"] / "bin" / "ssh", FAKE_SSH)
    monkeypatch.setenv("SSH_ADD", tools["ssh-add"])
    monkeypatch.setattr(ssh, "resolve_tools", lambda path=None: {**tools, "ssh": fake})
    return world["top"] / "bin"


def test_the_session_agent_is_gone_when_ssh_exits(world, fake_ssh, capsys):
    code = ssh_session.ssh_main(["--site", str(world["site"]), "hv1", "--", "true"])
    err = capsys.readouterr().err
    assert code == 7, err
    argv = (fake_ssh / "argv").read_text().splitlines()
    assert argv[2:] == ["hv1.example", "--", "true"]
    assert len((fake_ssh / "keys").read_text().splitlines()) == 1
    pid = int((fake_ssh / "agent.pid").read_text())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    assert list((world["state"] / "ssh").glob("s-*")) == []
    assert not (world["top"] / ".local" / "state" / "fundament" / "secrets" / ".s").exists() \
        or list((world["top"] / ".local" / "state" / "fundament" / "secrets" / ".s").iterdir()) \
        == []
    [out] = (world["state"] / "out").iterdir()
    record = json.loads((out / "report.json").read_text())
    assert record["exit"] == 7 and record["host"] == "hv1" and record["verb"] == "ssh"
    assert record["key"].startswith("SHA256:") and record["start"] and record["end"]
    assert {"boundary", "snapshot", "load", "store_open", "host_keys", "key_load", "ssh",
            "before_connect", "teardown"} <= set(record["timing"])
    assert all(isinstance(v, float) and v >= 0 for v in record["timing"].values())
    assert f"fundament ssh: hv1 exit 7; record {out}/report.json" in err
    for path in world["state"].rglob("*"):
        if path.is_file():
            assert world["private"] not in path.read_bytes()


def test_ssh_rekey_accepts_the_presented_key_for_one_session_only(world, fake_ssh, monkeypatch,
                                                                  capsys):
    """A host whose committed half is not its live key (its slot key is not installed yet)
    presents another: --rekey pins that key in the session's seed, prints the probe's line with
    its fingerprint, and leaves nothing behind: no carried line, no changed half, a next session
    without it pins the half again. A host without a half cannot be rekeyed."""
    fresh = key_line()
    monkeypatch.setattr(ssh, "scan_keys", lambda run, tools, host, address: [ssh.key_of(fresh)])
    half = world["site"] / "public" / "host" / "hv1" / "ssh-host-key.pub"
    before = half.read_text()
    site = str(world["site"])
    assert ssh_session.ssh_main(["--site", site, "--rekey", "hv1", "hv1", "--", "true"]) == 7
    err = capsys.readouterr().err
    assert f"hv1 {ssh.key_of(fresh)}\n" in (fake_ssh / "seed").read_text()
    assert ssh.fingerprint(ssh.key_of(fresh)) in err
    assert "accepted for this run only by --rekey" in err
    assert not (world["state"] / "known_hosts").exists()
    assert half.read_text() == before
    (fake_ssh / "seed").unlink()
    assert ssh_session.ssh_main(["--site", site, "hv1", "--", "true"]) == 7
    assert ssh.key_of(fresh) not in (fake_ssh / "seed").read_text()
    assert ssh_session.ssh_main(["--site", site, "--rekey", "anchor1", "hv1"]) == 2
    assert "--rekey anchor1: not a host this session connects to" in capsys.readouterr().err


def test_a_session_with_its_slots_present_does_not_refresh_the_store(world, fake_ssh):
    store = fundament_secrets.open_store(None)
    reads = []
    for name in ("exists", "get"):
        original = getattr(store, name)
        setattr(store, name, lambda ref, *a, _o=original, **k: reads.append(ref) or _o(ref,
                                                                                       *a, **k))
    store.refresh = lambda: pytest.fail("a session refreshed the store")
    assert ssh_session.ssh_main(["--site", str(world["site"]), "hv1", "--", "true"]) == 7
    # hv1 pins from its committed half; the play target robot1 is no hop of the session, so
    # its host-key slot is not read.
    assert reads == ["site/automation-key"]


def test_a_session_to_a_play_target_still_needs_its_slot(world, fake_ssh, capsys):
    assert ssh_session.ssh_main(["--site", str(world["site"]), "robot1"]) == 3
    assert "play target host key(s) not imported: robot1" in capsys.readouterr().err
    assert not (fake_ssh / "argv").exists()


def test_fundament_ssh_is_refused_in_an_agent_session(world, fake_ssh, monkeypatch, capsys):
    monkeypatch.setenv(ssh_session.AGENT_SESSION, "1")
    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda *a, **k: pytest.fail("store opened"))
    assert ssh_session.ssh_main(["--site", str(world["site"]), "hv1"]) == 2
    assert "refused: fundament ssh is the operator's" in capsys.readouterr().err
    assert not (fake_ssh / "argv").exists() and not (world["state"] / "ssh").exists()
    # ssh-config reads no store: an agent may run it.
    assert ssh_session.config_main(["--site", str(world["site"])]) == 0
    out = capsys.readouterr().out
    assert "Host hv1.example" in out and "pinned from the store at the session" in out
    assert cp.main(["--site", str(world["site"]), str(world["site"] / "site.yml"),
                    "hv1:/etc/x"]) == 2
    assert "refused: fundament cp is the operator's" in capsys.readouterr().err


# -- fundament cp ------------------------------------------------------------------------------


def live(way: ssh_session.Reach) -> ssh_session.Live:
    return ssh_session.Live("example", Path("/site"), Path("/s/ssh_config"),
                            {"ssh": "/bin/ssh"}, {}, way, {"host": "h"})


def test_cp_places_a_file_with_owner_and_mode_in_one_step(tmp_path):
    key = tmp_path / "host.key"
    key.write_text("not a key\n")
    copy = cp.Copy(True, "/etc/player/tls/host.key", str(key), "player-svc", "player-svc",
                   "0600")
    install = ["install", "-m", "0600", "-o", "player-svc", "-g", "player-svc", "/dev/stdin",
               "/etc/player/tls/host.key"]
    # An ssh host with rsync: a file with owner or mode streams all the same, set at once.
    steps, notes = cp.plan(live(ssh_session.Reach("hv1")), copy, "/usr/bin/rsync", True, False,
                           "0644")
    assert steps == [cp.Step(["/bin/ssh", "-F", "/s/ssh_config", "hv1.example", "--", *install],
                             stdin=key)]
    assert notes == []
    # A pct guest: the same command inside pct exec on its node, the file on stdin.
    guest = ssh_session.Reach("hv1", 203)
    steps, _ = cp.plan(live(guest), copy, "/usr/bin/rsync", True, False, "0644")
    assert steps == [cp.Step(["/bin/ssh", "-F", "/s/ssh_config", "hv1.example", "--",
                              "pct", "exec", "203", "--", *install], stdin=key)]
    # A directory goes by rsync through pct exec, then owner and mode over the session.
    tree = cp.Copy(True, "/etc/player/tls", str(tmp_path), "player-svc", None, "0640")
    steps, _ = cp.plan(live(guest), tree, "/usr/bin/rsync", True, True, "0644")
    assert [s.argv for s in steps] == [
        ["/usr/bin/rsync", "-c", "-r", "--rsync-path=", "-e",
         "/bin/ssh -F /s/ssh_config hv1.example pct exec 203 --", f"{tmp_path}/",
         "rsync:/etc/player/tls"],
        ["/bin/ssh", "-F", "/s/ssh_config", "hv1.example", "--", "pct", "exec", "203", "--",
         "sh", "-c", "'chown -R player-svc /etc/player/tls && find /etc/player/tls -type f "
                     "-exec chmod 0640 {} +'"]]


def test_cp_never_trusts_a_host_on_first_use(world, fake_ssh, capsys):
    source = world["top"] / "file"
    source.write_text("x\n")
    code = cp.main(["--site", str(world["site"]), str(source), "anchor1:/etc/x"])
    err = capsys.readouterr().err
    assert code == 2, err
    assert "a session never trusts on first use" in err and "anchor1" in err
    assert not (fake_ssh / "argv").exists()
    assert list((world["state"] / "ssh").glob("s-*")) == []
