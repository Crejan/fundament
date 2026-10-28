"""Decision 46, ruling 2: nothing from site data enters the run's ssh_config, ansible.cfg or
an argv unquoted. The writer checks every site string itself, whatever the load checked.

The guiding review's `q1-user` reproduction on the writer side: a hand-built Inventory (not
loaded, so the model's check never ran) carries each payload; ssh_config refuses it, and
`ssh -G` on a benign configuration shows the runner's own ProxyCommand only.
"""

from __future__ import annotations

import os
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

from fundament_cli.converge import ssh
from fundament_cli.converge.errors import Refused
from fundament_cli.converge.settings import path_refusal
from fundament_cli.converge.targets import Targets, write_run_files
from fundament_model import Inventory

PAYLOADS = [
    "x$(touch M)",
    "x -W [%h]:%p 192.0.2.1\nHost *\n  ProxyCommand /usr/bin/touch M\n#",
    "a b",
]


@pytest.fixture(scope="module")
def ssh_bin() -> str:
    found = shutil.which("ssh")
    if found is None:
        pytest.skip("no ssh on PATH")
    return found


def hand_built(user: str = "robot", address: str = "192.0.2.10",
               target: str = "192.0.2.11", alias: str = "robot2") -> Inventory:
    return Inventory(hosts={
        "robot1": {"ansible_host": address, "ansible_user": user},
        alias: {"ansible_host": target, "ansible_user": "robot",
                "fundament_jump": {"host": "robot1", "address": address, "user": user}}},
        groups={}, all_vars={}, unreachable={})


def write(tmp_path: Path, inv: Inventory, ssh_bin: str) -> Path:
    config = tmp_path / ssh.SSH_CONFIG
    config.write_text(ssh.ssh_config(tmp_path, inv, tmp_path / "site", ssh_bin, {}))
    return config


@pytest.mark.parametrize("user", PAYLOADS, ids=["substitution", "newline-host-block", "space"])
def test_the_writer_refuses_a_jump_user_that_is_no_word(tmp_path, ssh_bin, user):
    with pytest.raises(Refused, match="jump user .* cannot be written into the run's ssh"):
        ssh.ssh_config(tmp_path, hand_built(user=user), tmp_path, ssh_bin, {})


@pytest.mark.parametrize("address", ["192.0.2.1 -oProxyCommand=x", "192.0.2.*", "host.example",
                                     "-oProxyCommand=x", "192.0.2.1\nHost *"])
def test_the_writer_refuses_an_address_that_is_no_ip(tmp_path, ssh_bin, address):
    with pytest.raises(Refused):
        ssh.ssh_config(tmp_path, hand_built(address=address), tmp_path, ssh_bin, {})
    with pytest.raises(Refused):
        ssh.ssh_config(tmp_path, hand_built(target=address), tmp_path, ssh_bin, {})


@pytest.mark.parametrize("alias", ["Robot2", "robot_2", "r b", "r\n"])
def test_the_writer_refuses_an_alias_that_is_no_host_name(tmp_path, ssh_bin, alias):
    with pytest.raises(Refused):
        ssh.ssh_config(tmp_path, hand_built(alias=alias), tmp_path, ssh_bin, {})


REFUSED = ["", "a" * 256, " a", "a b", "a\tb", "a\nb", "a\rb", "a\x00b", "a\x7fb", "a%h",
           "a$b", "${HOME}", 'a"b', "a'b", "a\\b", "a;b", "a&b", "a|b", "a<b", "a>b", "a(b",
           "a)b", "a{b", "a}b", "a*", "a?", "a[b", "a]b", "!a", "~a", "a,b", "a#b", "a`b`",
           "a@b", "-x", "-oProxyCommand=x", ".a", "x\n"]


@pytest.mark.parametrize("value", REFUSED)
def test_config_word_refuses_everything_but_a_name_or_an_address(value):
    with pytest.raises(Refused, match="cannot be written into the run's ssh configuration"):
        ssh.config_word(value, "w")


@pytest.mark.parametrize("value", ["robot", "_svc", "ec2_user", "a" * 255, "192.0.2.1",
                                   "2001:db8::5", "a.b-c", "op-1"])
def test_config_word_takes_names_and_addresses(value):
    assert ssh.config_word(value, "w") == value


def resolved(ssh_bin: str, config: Path, target: str) -> list[str]:
    r = subprocess.run([ssh_bin, "-G", "-F", str(config), target], capture_output=True,
                       text=True, check=True, env={"PATH": os.environ["PATH"]}, timeout=30)
    return r.stdout.splitlines()


def test_ssh_shows_the_runners_proxycommand_only(tmp_path, ssh_bin):
    """ssh -G resolves without connecting: one proxycommand, the runner's, quoted for sh."""
    config = write(tmp_path, hand_built(user="_svc-1"), ssh_bin)
    lines = resolved(ssh_bin, config, "192.0.2.11")
    proxies = [line for line in lines if line.startswith("proxycommand ")]
    expected = (f"{shlex.quote(ssh_bin)} -F {shlex.quote(str(config))} -l _svc-1 "
                "-W '[%h]:%p' 192.0.2.10")
    assert proxies == [f"proxycommand {expected}"]
    assert "hostkeyalias robot2" in lines
    words = shlex.split(expected.replace("%h", "192.0.2.11").replace("%p", "22"))
    assert words[-4:] == ["_svc-1", "-W", "[192.0.2.11]:22", "192.0.2.10"]
    # The jump itself and any other address: no proxy at all.
    for target in ("192.0.2.10", "198.51.100.7"):
        assert not [x for x in resolved(ssh_bin, config, target)
                    if x.startswith("proxycommand ")]


def test_the_proxycommand_hop_is_no_glob_for_sh(tmp_path, ssh_bin):
    """Trap 2: unquoted, `[%h]:%p` expands to `[192.0.2.11]:22`, a sh glob that a file
    named like one of its characters plus `:22` in the working directory replaced."""
    config = write(tmp_path, hand_built(), ssh_bin)
    [proxy] = [x[len("proxycommand "):] for x in resolved(ssh_bin, config, "192.0.2.11")
               if x.startswith("proxycommand ")]
    assert "-W '[%h]:%p'" in proxy
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    (cwd / "1:22").write_text("")  # what the unquoted glob would match
    command = proxy.replace("%h", "192.0.2.11").replace("%p", "22")
    for line, kept in ((command, True), (command.replace("'[192.0.2.11]:22'",
                                                          "[192.0.2.11]:22"), False)):
        words = subprocess.run(["/bin/sh", "-c", "printf '%s\\n' " + line], cwd=cwd,
                               capture_output=True, text=True, check=True).stdout.split()
        assert ("[192.0.2.11]:22" in words) is kept, words


def test_the_scan_quotes_each_option_value(tmp_path, monkeypatch):
    """A space in the state path stays one -o value (trap 3). Replaces subprocess.run, the
    OS boundary, only to read the argv."""
    from secret_fakes import home_at

    home_at(monkeypatch, tmp_path.resolve() / "a home")
    run = tmp_path.resolve() / "a state" / "run" / "r1"
    run.mkdir(parents=True)
    seen: list[list[str]] = []
    monkeypatch.setattr(ssh.subprocess, "run",
                        lambda argv, **kw: seen.append(argv) or subprocess.CompletedProcess(
                            argv, 255, b"", b""))
    ssh.scan(run, {"ssh": "/usr/bin/ssh"}, "robot1", "192.0.2.10")
    [argv] = seen
    options = [argv[i + 1] for i, a in enumerate(argv) if a == "-o"]
    assert f'UserKnownHostsFile="{run}/scan/robot1"' in options
    assert any(o.startswith('IdentityAgent="') and o.endswith('/a"') for o in options)
    assert argv[-2:] == ["192.0.2.10", "true"]
    with pytest.raises(Refused):
        ssh.scan(run, {"ssh": "/usr/bin/ssh"}, "robot1", "-oProxyCommand=x")


@pytest.mark.parametrize("bad, char", [("$HOME", "'$'"), ("${X}", "'$'"), ("a;b", "';'"),
                                       ("a ;b", "';'"), ("a%b", "'%'"), ('a"b', "'\"'"),
                                       ("a\nb", "'\\n'")])
def test_path_refusal_covers_ssh_expansion_and_ansible_cfg_comments(bad, char):
    """`$` is ssh's ${ENV} in path options, ` ;` an inline comment in ansible.cfg."""
    problem = path_refusal(f"/x/{bad}")
    assert problem is not None and char in problem, problem
    assert path_refusal("/x/with space") is None


def test_the_limit_writer_takes_host_names_only(tmp_path):
    variables = {"fundament_run": {}}
    write_run_files(tmp_path, tmp_path, variables, Targets(("anchor1",), ()))
    assert (tmp_path / "limit").read_text() == "anchor1\n"
    for bad in ("a b", "a,b", "!a", "a\nb", "a:b", "A1", "a*"):
        with pytest.raises(Refused, match="is not a model host name"):
            write_run_files(tmp_path, tmp_path, variables, Targets((bad,), ()))


def test_the_seed_writer_takes_host_names_only():
    line = "ssh-ed25519 " + "AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
    assert ssh.strict_lines("robot1", line) == [f"robot1 {line}"]
    for bad in ("robot1 *", "Robot1", "r\nb", "*"):
        with pytest.raises(Refused):
            ssh.strict_lines(bad, line)
