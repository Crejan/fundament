"""SSH of the run: ssh_config resolved offline with `ssh -G -F`, the known_hosts files, the
host-key scan through a fake ssh, the agent where the sandbox allows its socket."""

from __future__ import annotations

import base64
import os
import shlex
import shutil
import signal
import socket
import subprocess
import time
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
# How long a stale agent may take to exit on TERM before the test fails.
STALE_STOP_SEC = 10.0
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


def test_the_hop_forwards_an_ipv6_target(tmp_path, tools):
    """Review 1 finding 5: `-W %h:%p` cannot carry an IPv6 address; `[%h]:%p` can."""
    inv = Inventory(hosts={
        "j": {"ansible_host": "192.0.2.67", "ansible_user": "root"},
        "t": {"ansible_host": "2001:db8::5", "ansible_user": "op",
              "fundament_jump": {"host": "j", "address": "192.0.2.67", "user": "root"}}},
        groups={}, all_vars={}, unreachable={})
    config = tmp_path / ssh.SSH_CONFIG
    config.write_text(ssh.ssh_config(tmp_path, inv, EXAMPLE, tools["ssh"], {}))
    proxy = resolved(tools, config, "2001:db8::5")["proxycommand"]
    hop = shlex.split(proxy.replace("%h", "2001:db8::5").replace("%p", "22"))  # as sh does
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
        ssh.ssh_config(tmp_path, inv, EXAMPLE, "/usr/bin/ssh", {})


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


def test_operator_lines_are_never_an_alias_s_and_stay_as_they_are(tmp_path, site):
    """Marker, pattern and host-list lines are carried untouched and read as nobody's;
    an alias's own line is carried once, however many runs merge it back."""
    state, run = tmp_path / "state", tmp_path / "run"
    state.mkdir()
    (own, _), (revoked, revoked_key), (wild, _), (multi, _), (hashed, _) = (
        key_line() for _ in range(5))
    operator = [f"@revoked hv1 {revoked}", f"* {wild}", f"jump,legacy {multi}",
                f"|1|c2FsdA==|aG1hYw== {hashed}"]
    (state / "known_hosts").write_text("\n".join([*operator, f"hv1 {own}", ""]))
    for i in range(3):
        run_i = run / str(i)
        run_i.mkdir(parents=True)
        kh = ssh.KnownHosts(run_i, state)
        kh.prepare([], set(site.hosts))
        assert kh.carried == {"hv1": [f"hv1 {own}"]}
        kh.merge_back(set(site.hosts), host_keys(site), tmp_path / "site")
    assert (state / "known_hosts").read_text().splitlines() == [*operator, f"hv1 {own}"]
    words = ssh.trust(host_keys(site), frozenset(), {}, kh.carried)[1]
    assert words["hv1"] == ssh.CARRIED and words["jump"] == ssh.FIRST_USE
    # A hashed line may pin any host; the report says so instead of first use.
    assert ssh.trust(host_keys(site), frozenset(), {}, kh.carried, kh.hashed)[1]["jump"] == (
        ssh.HASHED)
    assert ssh.accepted("hv1", [ssh.fingerprint(revoked_key)], {}, kh.carried)[0] is None


def test_a_first_contact_that_differs_from_the_public_half_says_so(tmp_path, site):
    state, run = tmp_path / "state", tmp_path / "run"
    state.mkdir()
    run.mkdir()
    kh = ssh.KnownHosts(run, state)
    kh.prepare([], set(site.hosts))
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
file="${file#\\\"}"; file="${file%\\\"}"  # ssh reads an -o value as a config line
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
    assert f'IdentityAgent="{socket_dir(run) / 'a'}"' in argv
    assert "PubkeyAuthentication=no" in argv and "StrictHostKeyChecking=accept-new" in argv
    assert argv[-2:] == ["198.51.100.10", "true"]


def test_missing_tools_are_refused(tmp_path):
    with pytest.raises(Refused, match="ssh, ssh-agent, ssh-add not found"):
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


def test_the_agent_is_gone_after_sigterm_of_a_stale_runner(short_run, tools):
    """Review finding 15: the identity check under test runs as it is; a regression fails
    at the deadline instead of hanging in waitpid."""
    agent = ssh.Agent(short_run, tools)
    agent.start()
    pid = agent.process.pid
    agent.process = None  # the runner died without stopping it
    try:
        if ssh._process_command(pid) is None:
            pytest.skip("neither /proc nor ps reads a process's command here; the stale "
                        "agent's identity cannot be checked: run unsandboxed: make test")
        ssh.clear_stale(short_run, tools)
        deadline = time.monotonic() + STALE_STOP_SEC
        while os.waitpid(pid, os.WNOHANG) == (0, 0):
            if time.monotonic() > deadline:
                pytest.fail(f"the stale agent {pid} still runs {STALE_STOP_SEC} s after "
                            "clear_stale")
            time.sleep(0.05)
        assert not short_run.exists()
    finally:
        try:
            os.kill(pid, signal.SIGKILL)
            os.waitpid(pid, 0)
        except (ProcessLookupError, ChildProcessError):
            pass


def test_paths_with_spaces_are_quoted(tmp_path, inv, tools, monkeypatch):
    """Review 1 finding 6: a space in the site, run or home path stays one argument."""
    home = tmp_path / "a home"
    monkeypatch.setattr("fundament_cli.converge.settings.caller_home", lambda: home)
    run, site_dir = tmp_path / "the run", tmp_path / "the site"
    run.mkdir()
    config = run / ssh.SSH_CONFIG
    config.write_text(ssh.ssh_config(run, inv, site_dir, tools["ssh"], {"robot1": ssh.SLOT}))
    o = resolved(tools, config, "-l", "robot", inv.hosts["robot1"]["ansible_host"])
    assert o["identityfile"] == f"{site_dir}/public/site/automation-key.pub"
    assert o["identityagent"] == str(socket_dir(run) / "a")
    assert o["userknownhostsfile"] == str(run / "known_hosts.seed")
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


# -- known hosts seeded from the site's public halves (review finding 4, ruling 4) ---------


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


def test_a_linked_half_is_refused(tmp_path):
    site_dir = tmp_path.resolve() / "site"
    elsewhere = tmp_path.resolve() / "elsewhere.pub"
    elsewhere.write_text(key_line()[0] + "\n")
    path = site_dir / "public" / "host" / "hv1" / "ssh-host-key.pub"
    path.parent.mkdir(parents=True)
    path.symlink_to(elsewhere)
    with pytest.raises(Refused, match="is a link or not a regular file"):
        ssh.half_lines(site_dir, "hv1", "host/hv1/ssh-host-key")


def test_a_linked_directory_above_the_half_is_refused(tmp_path):
    site_dir = tmp_path.resolve() / "site"
    elsewhere = tmp_path.resolve() / "elsewhere"
    write_half(elsewhere, "hv1", key_line()[0] + "\n")
    (site_dir / "public").mkdir(parents=True)
    (site_dir / "public" / "host").symlink_to(elsewhere / "public" / "host")
    with pytest.raises(Refused, match="is a link or not a regular file"):
        ssh.half_lines(site_dir, "hv1", "host/hv1/ssh-host-key")


def test_a_half_without_a_key_is_refused(tmp_path):
    site_dir = tmp_path.resolve() / "site"
    write_half(site_dir, "hv1", "not a key\n")
    with pytest.raises(Refused, match="holds no public key"):
        ssh.half_lines(site_dir, "hv1", "host/hv1/ssh-host-key")


def test_trust_words_before_the_play(site):
    keys = host_keys(site)
    half, _ = key_line()
    other, _ = key_line()
    modes, words = ssh.trust(keys, frozenset({"robot1"}), {"hv1": [f"hv1 {half}"]},
                             {"hv1": [f"hv1 {other}"], "store": [f"store {other}"]})
    assert modes == {"robot1": ssh.SLOT, "hv1": ssh.HALF}
    assert (words["robot1"], words["hv1"], words["store"], words["desk1"]) == (
        "slot", "half", "carried", "first-use")


def test_the_probe_comparison():
    """Condition (b) of decision 45: a host with a half is accepted on its half or its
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


def test_a_carried_line_accepts_its_own_alias_only():
    """A line carried for host A never accepts the same key for host B."""
    half_a, _ = key_line()
    half_b, _ = key_line()
    shared, blob = key_line()
    halves = {"a": [f"a {half_a}"], "b": [f"b {half_b}"]}
    carried = {"a": [f"a {shared}"]}
    presented = [ssh.fingerprint(blob)]
    assert ssh.accepted("a", presented, halves, carried)[0] == ssh.PRE_DELIVERY
    word, line = ssh.accepted("b", presented, halves, carried)
    assert word is None and line.endswith("nor the line carried for it (none)")


def test_the_probe_of_a_host_with_only_a_carried_line():
    """Fix review finding 3: a carried-only host is probed too; a changed key is refused
    before the play, not at its first task."""
    old, old_blob = key_line()
    changed, changed_blob = key_line()
    carried = {"store": [f"store {old}"]}
    fp = ssh.fingerprint
    assert ssh.accepted("store", [fp(old_blob)], {}, carried)[0] == ssh.CARRIED
    word, line = ssh.accepted("store", [fp(changed_blob)], {}, carried)
    assert word is None
    assert line == (f"store presented {fp(changed_blob)}, which is neither its public half "
                    f"(none) nor the line carried for it ({fp(old_blob)})")


LIVE_SSHD = """Port {port}
ListenAddress 127.0.0.1
HostKey {key}
PidFile {dir}/sshd.pid
UsePAM no
StrictModes no
"""


def can_bind() -> bool:
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
    except OSError:
        return False
    finally:
        sock.close()
    return True


SSHD = next((p for p in ("/usr/sbin/sshd", "/usr/local/sbin/sshd") if os.path.exists(p)), None)


@pytest.mark.skipif(not can_bind() or SSHD is None or not shutil.which("ssh-keygen"),
                    reason="a live probe needs an sshd on a local port, which this sandbox "
                    "refuses (can_bind) or lacks; run unsandboxed: make test")
def test_live_an_impostor_with_a_half_is_refused_by_the_probe(short_run, tools, tmp_path):
    """The probe against a real sshd whose host key is not the half: refused."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    key = tmp_path / "host_key"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)],
                   check=True)
    config = tmp_path / "sshd_config"
    config.write_text(LIVE_SSHD.format(port=port, key=key, dir=tmp_path))
    sshd = subprocess.Popen([SSHD, "-D", "-e", "-f", str(config)], stderr=subprocess.DEVNULL)
    try:
        time.sleep(1.0)
        (short_run / ssh.SSH_CONFIG).write_text(
            f"Host 127.0.0.1\n  HostKeyAlias hv1\n  Port {port}\n  BatchMode yes\n")
        prints = ssh.scan(short_run, tools, "hv1", "127.0.0.1", timeout=10)
        presented = (key.with_suffix(".pub")).read_text()
        assert prints == [ssh.fingerprint(ssh.key_of(presented))]
        half, _ = key_line()
        assert ssh.accepted("hv1", prints, {"hv1": [f"hv1 {half}"]}, {})[0] is None
        assert ssh.accepted("hv1", prints, {"hv1": [f"hv1 {presented.strip()}"]},
                            {})[0] == ssh.HALF
        assert list((short_run / "scan").iterdir()) == []  # the scan file is gone
    finally:
        sshd.terminate()
        sshd.wait()


# -- the runner's own ssh tools run in the scrubbed environment (fix review finding 2) -----


HOSTILE = {"SHELL": "/bin/zsh", "ZDOTDIR": "/nonexistent/z", "BASH_ENV": "/nonexistent/b",
           "ENV": "/nonexistent/e", "BASH_FUNC_ssh%%": "() { :; }", "SHELLOPTS": "xtrace",
           "SSH_AUTH_SOCK": "/nonexistent/agent", "PYTHONPATH": "/nonexistent"}


def test_every_ssh_tool_the_runner_runs_gets_the_scrubbed_environment(tmp_path, monkeypatch):
    """A ProxyCommand hop of a scan or probe runs under $SHELL -c: never the operator's."""
    from fundament_cli.converge.ansible_cfg import child_env, tool_env

    for name, value in HOSTILE.items():
        monkeypatch.setenv(name, value)
    home_at(monkeypatch, tmp_path.resolve())
    run = tmp_path.resolve() / "run"
    run.mkdir()
    seen: list[tuple[str, dict]] = []

    class Process:
        pid = os.getpid()
        returncode = 0
        stderr = None

        def poll(self):
            return None

        def terminate(self):
            pass

        def wait(self, timeout=None):
            return 0

    def fake_run(argv, **kwargs):
        seen.append((Path(argv[0]).name, kwargs.get("env")))
        return subprocess.CompletedProcess(argv, 0, "" if kwargs.get("text") else b"",
                                           "" if kwargs.get("text") else b"")

    def fake_popen(argv, **kwargs):
        seen.append((Path(argv[0]).name, kwargs.get("env")))
        Path(argv[-1]).touch()  # the agent's socket
        return Process()

    monkeypatch.setattr(ssh.subprocess, "run", fake_run)
    monkeypatch.setattr(ssh.subprocess, "Popen", fake_popen)
    tools = {t: f"/usr/bin/{t}" for t in ssh.TOOLS}
    ssh.scan(run, tools, "hv1", "192.0.2.10")
    agent = ssh.Agent(run, tools)
    agent.start()
    agent.add(b"key", 60)
    agent.keys()
    agent.stop()
    ssh.clear_stale(run, tools)
    agent_socket = socket_dir(run) / "a"
    want = tool_env(os.environ, agent_socket)
    seen = [(name, env) for name, env in seen if name.startswith("ssh")]  # not ps
    assert [name for name, _ in seen] == ["ssh", "ssh-agent", "ssh-add", "ssh-add", "ssh-add",
                                          "ssh-add"]
    for name, env in seen:
        assert env == want, name
    assert want["SHELL"] == "/bin/sh" and want["SSH_AUTH_SOCK"] == str(agent_socket)
    assert not {"ZDOTDIR", "BASH_ENV", "ENV", "BASH_FUNC_ssh%%", "SHELLOPTS",
                "PYTHONPATH"} & set(want)
    # one function: the child's environment is the same plus its configuration
    assert child_env(os.environ, run) == {**want, "ANSIBLE_CONFIG": str(run / "ansible.cfg")}
