"""Nothing from site data enters the run's ssh_config, ansible.cfg or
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
from fundament_model import Inventory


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


