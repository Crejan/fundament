"""SSH of the run: ssh_config resolved offline with `ssh -G -F`, the known_hosts files, the
host-key scan through a fake ssh, the agent where the sandbox allows its socket."""

from __future__ import annotations

import base64
import os
import shlex
import socket
import subprocess
from pathlib import Path

import pytest
from secret_fakes import home_at

from fundament_cli.converge import ssh
from fundament_cli.converge.errors import Refused
from fundament_cli.converge.settings import socket_dir
from fundament_model import host_keys, load_site
from fundament_model.inventory import Inventory, inventory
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
    strict = ssh.play_targets(site, inv.groups["managed"])
    path = tmp_path / ssh.SSH_CONFIG
    path.write_text(ssh.ssh_config(tmp_path, inv, EXAMPLE, tools["ssh"], strict))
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
            assert o["userknownhostsfile"] == str(tmp_path / "known_hosts.strict")
            jump = variables["fundament_jump"]
            assert o["proxycommand"] == (f"{tools['ssh']} -F {config} -l {jump['user']} "
                                         f"-W [%h]:%p {jump['address']}")
        else:
            assert o["stricthostkeychecking"] == "accept-new"
            assert o["userknownhostsfile"] == str(tmp_path / "known_hosts")
            assert "proxycommand" not in o


def test_the_jump_hop_takes_its_own_alias_and_the_same_options(inv, tools, config):
    jump = inv.hosts["robot1"]["fundament_jump"]
    o = resolved(tools, config, "-l", jump["user"], jump["address"])
    assert o["hostkeyalias"] == jump["host"] and o["identitiesonly"] == "yes"
    assert "proxycommand" not in o


def test_the_hop_forwards_an_ipv6_target(tmp_path, tools):
    """Review 1 finding 5: `-W %h:%p` cannot carry an IPv6 address; `[%h]:%p` can."""
    inv = Inventory(hosts={
        "j": {"ansible_host": "192.0.2.67", "ansible_user": "root"},
        "t": {"ansible_host": "2001:db8::5", "ansible_user": "op",
              "fundament_jump": {"host": "j", "address": "192.0.2.67", "user": "root"}}},
        groups={}, all_vars={}, unreachable={})
    config = tmp_path / ssh.SSH_CONFIG
    config.write_text(ssh.ssh_config(tmp_path, inv, EXAMPLE, tools["ssh"], frozenset()))
    proxy = resolved(tools, config, "2001:db8::5")["proxycommand"]
    hop = proxy.replace("%h", "2001:db8::5").replace("%p", "22").split()
    assert subprocess.run([*hop[:-1], "-G", hop[-1]], capture_output=True).returncode == 0
    bare = [w.replace("[2001:db8::5]", "2001:db8::5") for w in hop]
    assert subprocess.run([*bare[:-1], "-G", bare[-1]], capture_output=True).returncode != 0


def test_an_address_outside_the_model_gets_no_alias(tools, config):
    o = resolved(tools, config, "203.0.113.9")
    assert "hostkeyalias" not in o and o["stricthostkeychecking"] == "accept-new"


def test_two_ssh_hosts_sharing_an_address_are_refused(tmp_path):
    inv = Inventory(hosts={"a": {"ansible_host": "192.0.2.1"},
                           "b": {"ansible_host": "192.0.2.1"},
                           "c": {"ansible_host": "192.0.2.1", "ansible_connection": "x"}},
                    groups={}, all_vars={}, unreachable={})
    with pytest.raises(Refused, match="ssh hosts a and b share the address 192.0.2.1"):
        ssh.ssh_config(tmp_path, inv, EXAMPLE, "/usr/bin/ssh", frozenset())


def key_line(comment: str = "") -> tuple[str, bytes]:
    _private, public = SshKey().generate({"comment": comment})
    line = public.fields["public_key"]
    return line, ssh.key_of(line)[1]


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
    kh.prepare(["robot1 ssh-ed25519 AAAA"])
    assert (run / "known_hosts").read_text() == (state / "known_hosts").read_text()
    assert (run / "known_hosts.strict").read_text() == "robot1 ssh-ed25519 AAAA\n"
    new, blob = key_line()
    with open(run / "known_hosts", "a") as handle:
        handle.write(f"jump {new}\n")
    site_dir = tmp_path / "site"
    (site_dir / "public" / "host" / "jump").mkdir(parents=True)
    (site_dir / "public" / "host" / "jump" / "ssh-host-key.pub").write_text(new + "\n")
    contacts = kh.merge_back(set(site.hosts), host_keys(site), site_dir)
    assert contacts == [ssh.FirstContact("jump", ssh.fingerprint(blob), True)]
    carried = (state / "known_hosts").read_text().splitlines()
    assert carried == [f"hv1 {old}", f"jump {new}", f"not-a-model-host {other}"]
    assert (state / "known_hosts").stat().st_mode & 0o777 == 0o600


def test_a_first_contact_that_differs_from_the_public_half_says_so(tmp_path, site):
    state, run = tmp_path / "state", tmp_path / "run"
    state.mkdir()
    run.mkdir()
    kh = ssh.KnownHosts(run, state)
    kh.prepare([])
    presented, _ = key_line()
    (run / "known_hosts").write_text(f"hv1 {presented}\n")
    site_dir = tmp_path / "site"
    (site_dir / "public" / "host" / "hv1").mkdir(parents=True)
    (site_dir / "public" / "host" / "hv1" / "ssh-host-key.pub").write_text(key_line()[0])
    [contact] = kh.merge_back(set(site.hosts), host_keys(site), site_dir)
    assert contact.host == "hv1" and contact.matches_public is False


FAKE_SSH = """#!/bin/sh
# Records a host key into the UserKnownHostsFile option, as key exchange does.
for arg in "$@"; do
  case "$arg" in UserKnownHostsFile=*) file="${arg#UserKnownHostsFile=}";; esac
done
echo "robot1 KEY" > "$file"
echo "$@" > "$(dirname "$file")/../argv"
exit 255
"""


def test_the_scan_reports_and_deletes_the_key(tmp_path):
    line, blob = key_line()
    fake = tmp_path / "fake-ssh"
    fake.write_text(FAKE_SSH.replace("KEY", line))
    fake.chmod(0o755)
    run = tmp_path / "run"
    run.mkdir()
    prints = ssh.scan(run, {"ssh": str(fake)}, "robot1", "198.51.100.10")
    assert prints == [ssh.fingerprint(blob)]
    assert list((run / "scan").iterdir()) == []
    argv = (run / "argv").read_text().split()
    assert argv[:2] == ["-F", str(run / "ssh_config")]
    assert f"IdentityAgent={socket_dir(run) / 'a'}" in argv
    assert "PubkeyAuthentication=no" in argv and "StrictHostKeyChecking=accept-new" in argv
    assert argv[-2:] == ["198.51.100.10", "true"]


def test_missing_tools_are_refused(tmp_path):
    with pytest.raises(Refused, match="ssh, ssh-agent, ssh-add, ssh-keygen not found"):
        ssh.resolve_tools(path=str(tmp_path))


def test_a_stale_run_directory_is_removed(tmp_path, tools):
    stale = tmp_path / "run" / "old"
    stale.mkdir(parents=True)
    (stale / "known_hosts").write_text("x")
    ssh.clear_stale(stale, tools)
    assert not stale.exists()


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
    import shutil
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


def test_the_agent_is_gone_after_sigterm_of_a_stale_runner(short_run, tools, monkeypatch):
    agent = ssh.Agent(short_run, tools)
    agent.start()
    pid = agent.process.pid
    agent.process = None  # the runner died without stopping it
    if ssh._process_command(pid) is None:  # no ps in this sandbox: what ps would print
        monkeypatch.setattr(ssh, "_process_command", lambda p: (
            f"{tools['ssh-agent']} -D -a {agent.socket}" if p == pid else None))
    ssh.clear_stale(short_run, tools)
    os.waitpid(pid, 0)
    assert not short_run.exists()


def test_paths_with_spaces_are_quoted(tmp_path, inv, tools, monkeypatch):
    """Review 1 finding 6: a space in the site, run or home path stays one argument."""
    home = tmp_path / "a home"
    monkeypatch.setattr("fundament_cli.converge.settings.caller_home", lambda: home)
    run, site_dir = tmp_path / "the run", tmp_path / "the site"
    run.mkdir()
    config = run / ssh.SSH_CONFIG
    config.write_text(ssh.ssh_config(run, inv, site_dir, tools["ssh"], frozenset({"robot1"})))
    o = resolved(tools, config, "-l", "robot", inv.hosts["robot1"]["ansible_host"])
    assert o["identityfile"] == f"{site_dir}/public/site/automation-key.pub"
    assert o["identityagent"] == str(socket_dir(run) / "a")
    assert o["userknownhostsfile"] == str(run / "known_hosts.strict")
    hop = shlex.split(o["proxycommand"])
    assert hop[:3] == [tools["ssh"], "-F", str(config)]
    o = resolved(tools, config, "203.0.113.9")
    assert o["userknownhostsfile"] == str(run / "known_hosts")


@pytest.mark.parametrize("bad", ["100%", 'a"b', "a\nb"])
def test_paths_ssh_cannot_carry_are_refused(bad):
    assert ssh.path_refusal(f"/x/{bad}") is not None
    assert ssh.path_refusal("/x/with space") is None


def test_a_stale_pid_naming_another_process_is_not_signalled(short_run, tools):
    """Review 1 finding 7: after a reboot the pid may belong to anyone; only an ssh-agent
    bound to the run's socket is stopped, else only the files go."""
    other = subprocess.Popen(["sleep", "30"])
    try:
        sockets = socket_dir(short_run)
        sockets.mkdir(parents=True)
        (sockets / "a").write_text("")  # a socket file left behind
        (short_run / ssh.AGENT_PID).write_text(f"{other.pid}\n")
        ssh.clear_stale(short_run, tools)
        assert other.poll() is None and not short_run.exists() and not sockets.exists()
    finally:
        other.kill()
        other.wait()


def test_process_command_never_raises():
    assert ssh._process_command(os.getpid()) is None or "python" in ssh._process_command(
        os.getpid()).lower()
    assert ssh._process_command(2**22 + 7) is None
