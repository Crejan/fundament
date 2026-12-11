"""SSH of the run: ssh_config resolved offline with `ssh -G -F`, the known_hosts files, the
host-key scan through a fake ssh, the agent where the sandbox allows its socket."""

from __future__ import annotations

import base64
import os
import shutil
import socket
import subprocess
from pathlib import Path

import pytest
from secret_fakes import home_at
from stand_in import stand_in

from fundament_cli.converge import ssh
from fundament_cli.converge.settings import socket_dir
from fundament_model import host_keys, load_site
from fundament_model.inventory import inventory
from fundament_secrets.generators import SshKey

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"


@pytest.fixture(scope="module")
def site():
    return load_site(EXAMPLE)


@pytest.fixture(scope="module")
def inv(site):
    return inventory(site)


@pytest.fixture
def tools():
    return ssh.resolve_tools()


@pytest.fixture
def config(tmp_path, site, inv, tools):
    modes = {h: ssh.SLOT for h in ssh.play_targets(site, inv.groups["managed"])}
    path = tmp_path / ssh.SSH_CONFIG
    path.write_text(ssh.ssh_config(tmp_path, inv, EXAMPLE, tools["ssh"], modes))
    return path


def resolved(tools, config: Path, *target: str) -> dict[str, str]:
    r = subprocess.run([tools["ssh"], "-G", "-F", str(config), *target], capture_output=True,
                       text=True, check=True, env={"PATH": os.environ["PATH"]})
    out: dict[str, str] = {}
    for line in r.stdout.splitlines():
        key, _, value = line.partition(" ")
        out.setdefault(key, value)
    return out


def test_play_targets_are_hosts_with_a_login_outside_managed(site, inv):
    assert ssh.play_targets(site, inv.groups["managed"]) == {"robot1"}


def test_every_ssh_host_resolves_to_its_alias_and_the_run_options(tmp_path, inv, tools,
                                                                  config):
    for host, variables in inv.hosts.items():
        if not variables.get("ansible_host") or variables.get("ansible_connection"):
            continue
        o = resolved(tools, config, "-l", variables["ansible_user"], variables["ansible_host"])
        assert o["hostkeyalias"] == host
        assert o["identitiesonly"] == "yes" and o["batchmode"] == "yes"
        assert o["identityfile"] == f"{EXAMPLE}/public/site/automation-key.pub"
        assert o["identityagent"] == str(socket_dir(tmp_path) / "a")
        assert o["forwardagent"] == "no" and o["globalknownhostsfile"] == "/dev/null"
        assert o["passwordauthentication"] == "no" and o["canonicalizehostname"] == "false"
        assert o["updatehostkeys"] == "false" and o["hashknownhosts"] == "no"
        if host == "robot1":
            assert o["stricthostkeychecking"] == "true"
            assert o["userknownhostsfile"] == str(tmp_path / "known_hosts.seed")
            jump = variables["fundament_jump"]
            assert o["proxycommand"] == (f"{tools['ssh']} -F {config} -l {jump['user']} "
                                         f"-W '[%h]:%p' {jump['address']}")
        else:
            assert o["stricthostkeychecking"] == "accept-new"
            assert o["userknownhostsfile"] == str(tmp_path / "known_hosts")
            assert "proxycommand" not in o


def test_the_jump_hop_takes_its_own_alias_and_the_same_options(inv, tools, config):
    jump = inv.hosts["robot1"]["fundament_jump"]
    o = resolved(tools, config, "-l", jump["user"], jump["address"])
    assert o["hostkeyalias"] == jump["host"] and o["identitiesonly"] == "yes"
    assert "proxycommand" not in o


def key_line(comment: str = "") -> tuple[str, str]:
    _private, public = SshKey().generate({"comment": comment})
    line = public.fields["public_key"]
    return line, ssh.key_of(line)


def test_strict_lines_take_every_key_of_the_slot_value():
    a, _ = key_line("one")
    b, _ = key_line()
    lines = ssh.strict_lines("robot1", f"{a}\n# note\n{b}\n".encode())
    assert [line.split()[0] for line in lines] == ["robot1", "robot1"]
    assert [line.split()[2] for line in lines] == [a.split()[1], b.split()[1]]


def test_known_hosts_merge_and_first_contact(tmp_path, site):
    state, run = tmp_path / "state", tmp_path / "run"
    state.mkdir()
    run.mkdir()
    old, _ = key_line()
    other, _ = key_line()
    (state / "known_hosts").write_text(f"hv1 {old}\nnot-a-model-host {other}\n")
    kh = ssh.KnownHosts(run, state)
    kh.prepare(["robot1 ssh-ed25519 AAAA"], set(site.hosts))
    assert kh.carried == {"hv1": [f"hv1 {old}"]}
    assert (run / "known_hosts").read_text() == (state / "known_hosts").read_text()
    assert (run / "known_hosts.seed").read_text() == "robot1 ssh-ed25519 AAAA\n"
    new, blob = key_line()
    with open(run / "known_hosts", "a") as handle:
        handle.write(f"jump {new}\n")
    site_dir = tmp_path / "site"
    (site_dir / "public" / "host" / "jump").mkdir(parents=True)
    (site_dir / "public" / "host" / "jump" / "ssh-host-key.pub").write_text(new + "\n")
    contacts = kh.merge_back(set(site.hosts), host_keys(site), site_dir)
    assert contacts == [ssh.FirstContact("jump", ssh.fingerprint(blob), True)]
    carried = (state / "known_hosts").read_text().splitlines()
    assert carried == [f"not-a-model-host {other}", f"hv1 {old}", f"jump {new}"]
    assert (state / "known_hosts").stat().st_mode & 0o777 == 0o600
    assert sorted(p.name for p in state.iterdir()) == ["known_hosts"]


FAKE_SSH = """#!/bin/sh
# Records a host key into the UserKnownHostsFile option, as key exchange does.
for arg in "$@"; do
  case "$arg" in UserKnownHostsFile=*) file="${arg#UserKnownHostsFile=}";; esac
done
file="${file#\\\"}"; file="${file%\\\"}"  # ssh reads an -o value as a config line
{ printf 'robot1 '; cat "${0%/*}/key"; } > "$file"  # the test's key, beside the link
echo "$@" > "$(dirname "$file")/../argv"
exit 255
"""


def test_the_scan_reports_and_deletes_the_key(tmp_path):
    line, blob = key_line()
    (tmp_path / "key").write_text(line + "\n")
    fake = stand_in(tmp_path / "fake-ssh", FAKE_SSH)
    run = tmp_path / "run"
    run.mkdir()
    prints = ssh.scan(run, {"ssh": fake}, "robot1", "198.51.100.10")
    assert prints == [ssh.fingerprint(blob)]
    assert list((run / "scan").iterdir()) == []
    argv = (run / "argv").read_text().split()
    assert argv[:2] == ["-F", str(run / "ssh_config")]
    assert f'IdentityAgent="{socket_dir(run) / 'a'}"' in argv
    assert "PubkeyAuthentication=no" in argv and "StrictHostKeyChecking=accept-new" in argv
    assert argv[-2:] == ["198.51.100.10", "true"]


def can_unix_socket(directory: Path) -> bool:
    sock = socket.socket(socket.AF_UNIX)
    path = directory / "probe"
    try:
        sock.bind(str(path))
    except (PermissionError, OSError):
        return False
    finally:
        sock.close()
        path.unlink(missing_ok=True)
    return True


@pytest.fixture
def short_run(monkeypatch):
    """A run directory short enough for a socket path, where unix sockets may bind: the
    temp directory, else /tmp/claude (the one socket directory an agent sandbox allows)."""
    import tempfile

    for base in (None, "/tmp/claude"):
        if base is not None and not os.path.isdir(base):
            continue
        try:
            top = Path(os.path.realpath(tempfile.mkdtemp(prefix="f", dir=base)))
        except OSError:
            continue
        run = top / "r"
        run.mkdir(mode=0o700)
        if len(str(top)) <= 29 and can_unix_socket(run):
            home_at(monkeypatch, top)  # the socket directory lies under the home
            yield run
            shutil.rmtree(top, ignore_errors=True)
            return
        shutil.rmtree(top, ignore_errors=True)
    pytest.skip("no directory here takes a unix socket (can_unix_socket); run "
                "unsandboxed: make test")


def test_the_agent_holds_exactly_the_key_and_is_gone_after_stop(short_run, tools, tmp_path):
    private, public = SshKey().generate({})
    site_dir = tmp_path / "site"
    (site_dir / "public" / "site").mkdir(parents=True)
    (site_dir / "public" / "site" / "automation-key.pub").write_bytes(public.public_half + b"\n")
    agent = ssh.Agent(short_run, tools)
    agent.start()
    try:
        agent.add(private, 60)
        agent.verify(site_dir)
        assert len(agent.keys()) == 1
        pid = agent.process.pid
    finally:
        agent.stop()
    assert not (socket_dir(short_run) / "a").exists()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)
    for path in short_run.rglob("*"):
        if path.is_file():
            assert private not in path.read_bytes()
            assert base64.b64encode(private) not in path.read_bytes()


# ssh-agent with its socket file there well before anything listens on it, as between its own
# bind() and listen() on a busy controller.
LATE_AGENT = """#!/usr/bin/env python3
import os, socket, sys, time
path = sys.argv[sys.argv.index("-a") + 1]
early = socket.socket(socket.AF_UNIX)
early.bind(path)
time.sleep(0.5)
os.unlink(path)
with open(os.path.join(os.path.dirname(sys.argv[0]), "real-agent")) as handle:
    real = handle.read()
os.execv(real, [real, *sys.argv[1:]])
"""


def test_a_run_adds_its_key_only_to_an_agent_that_listens(short_run, tools, tmp_path):
    late = stand_in(tmp_path / "bin" / "ssh-agent", LATE_AGENT)
    (tmp_path / "bin" / "real-agent").write_text(tools["ssh-agent"])
    private, _ = SshKey().generate({})
    agent = ssh.Agent(short_run, {**tools, "ssh-agent": late})
    agent.start()
    try:
        agent.add(private, 60)
        assert len(agent.keys()) == 1
    finally:
        agent.stop()


# -- known hosts seeded from the site's public halves ---------


def test_ssh_resolves_each_trust_mode(tmp_path, site, inv, tools):
    """A host with a half is strict on the seed then the carried file; one without
    inherits accept-new on the carried file; a play target is strict on the seed only."""
    modes = {"robot1": ssh.SLOT, "hv1": ssh.HALF}
    config = tmp_path / ssh.SSH_CONFIG
    config.write_text(ssh.ssh_config(tmp_path, inv, EXAMPLE, tools["ssh"], modes))
    seed, carried = str(tmp_path / "known_hosts.seed"), str(tmp_path / "known_hosts")

    def resolved_host(host):
        v = inv.hosts[host]
        return resolved(tools, config, "-l", v["ansible_user"], v["ansible_host"])

    o = resolved_host("hv1")
    assert o["stricthostkeychecking"] == "true"
    assert o["userknownhostsfile"] == f"{seed} {carried}"
    o = resolved_host("robot1")
    assert o["stricthostkeychecking"] == "true" and o["userknownhostsfile"] == seed
    o = resolved_host("anchor1")
    assert o["stricthostkeychecking"] == "accept-new" and o["userknownhostsfile"] == carried


def write_half(site_dir: Path, host: str, text: str) -> Path:
    path = site_dir / "public" / "host" / host / "ssh-host-key.pub"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return path


def test_the_seed_lines_of_a_half(tmp_path):
    site_dir = tmp_path.resolve() / "site"
    line, key = key_line("hv1 key")
    write_half(site_dir, "hv1", line + "\n")
    assert ssh.half_lines(site_dir, "hv1", "host/hv1/ssh-host-key") == [f"hv1 {key}"]
    assert ssh.half_lines(site_dir, "store", "host/store/ssh-host-key") == []


def test_the_probe_comparison():
    """A host with a half is accepted on its half or its
    own carried line; anything else is refused before the play, naming what it
    presented and the lines it failed."""
    half, half_blob = key_line()
    old, old_blob = key_line()
    impostor, impostor_blob = key_line()
    fp = ssh.fingerprint
    halves, carried = {"hv1": [f"hv1 {half}"]}, {"hv1": [f"hv1 {old}"]}
    assert ssh.accepted("hv1", [fp(half_blob)], halves, carried)[0] == ssh.HALF
    assert ssh.accepted("hv1", [fp(old_blob)], halves, carried)[0] == ssh.PRE_DELIVERY
    word, line = ssh.accepted("hv1", [fp(impostor_blob)], halves, carried)
    assert word is None
    assert line == (f"hv1 presented {fp(impostor_blob)}, which is neither its public half "
                    f"({fp(half_blob)}) nor the line carried for it ({fp(old_blob)})")
    assert ssh.accepted("hv1", [fp(old_blob)], halves, {})[0] is None
    assert ssh.accepted("hv1", [], halves, carried)[0] == ssh.UNPROBED
    # --rekey takes a key only from a host with a half, and never over its half or line.
    assert ssh.accepted("hv1", [fp(impostor_blob)], halves, carried, rekey=True)[0] == ssh.REKEY
    assert ssh.accepted("hv1", [fp(half_blob)], halves, carried, rekey=True)[0] == ssh.HALF
    assert ssh.accepted("jump", [fp(impostor_blob)], halves, {"jump": [f"jump {old}"]},
                        rekey=True)[0] is None


def test_a_container_born_with_its_slot_key_reads_half_at_first_contact():
    """ws-8ug: a guest its node created with the slot key, half committed, nothing carried, is
    strict on the half before the play and its first probe reads `half`: no refusal, no
    --rekey. Born with its own key it is refused."""
    half, half_blob = key_line()
    _own, own_blob = key_line()
    fp = ssh.fingerprint
    halves = {"ct1": [f"ct1 {half}"]}
    assert ssh.trust({"ct1": None}, frozenset(), halves, {}) == (
        {"ct1": ssh.HALF}, {"ct1": ssh.HALF})
    assert ssh.accepted("ct1", [fp(half_blob)], halves, {})[0] == ssh.HALF
    assert ssh.accepted("ct1", [fp(own_blob)], halves, {})[0] is None


def test_delivered_host_drops_its_carried_line(tmp_path, site):
    """A host whose probe showed its half loses the line carried from before delivery; every
    other line stays."""
    state, run = tmp_path / "state", tmp_path / "run"
    state.mkdir()
    run.mkdir()
    old, _ = key_line()
    kept, _ = key_line()
    (state / "known_hosts").write_text(f"hv1 {old}\njump {kept}\n")
    kh = ssh.KnownHosts(run, state)
    kh.prepare([], set(site.hosts))
    kh.merge_back(set(site.hosts), host_keys(site), tmp_path, drop=frozenset({"hv1"}))
    assert (state / "known_hosts").read_text() == f"jump {kept}\n"


# -- the runner's own ssh tools run in the scrubbed environment -----


