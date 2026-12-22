"""What the role `ufw_base` does with the rules it wrote and the model no longer states, against
the guest's own ufw and iptables in a user and network namespace (ufw's files are a copy)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COLLECTIONS = ROOT / "collections"
INSIDE = Path(__file__).with_name("ufw_base_namespace.py")
ANSIBLE_PLAYBOOK = Path(sys.executable).with_name("ansible-playbook")
PATH = os.pathsep.join([os.environ["PATH"], "/usr/sbin", "/sbin"])
SSH = {"proto": "tcp", "port": 22, "from": ["192.0.2.1"]}
STATED = [SSH, {"proto": "udp", "port": "53:60", "interface": "lo", "from": ["192.0.2.3/32"]}]
DROPPED = [{"proto": "tcp", "port": 22, "from": ["192.0.2.2"]},
           {"proto": "tcp", "port": 8080, "from": ["192.0.2.50"]}]
MARK = "comment 'fundament:ufw_base:"


def _unavailable() -> str | None:
    for tool in ("unshare", "ip", "ufw", "iptables"):
        if shutil.which(tool, path=PATH) is None:
            return f"no {tool} on PATH"
    if not (Path("/usr/share/ufw/iptables/user.rules").exists() and ANSIBLE_PLAYBOOK.exists()):
        return "no ufw package files or no ansible-playbook beside the interpreter"
    probe = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "ip", "link", "add",
                            "x0", "type", "dummy"], capture_output=True, env={**os.environ,
                                                                              "PATH": PATH})
    return None if probe.returncode == 0 else "no user and network namespaces to create"


def _play(path: Path, rules: list) -> str:
    path.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "roles": ["fundament.linux.ufw_base"], "vars": {"ufw_base_rules": rules}}]))
    return str(path)


@pytest.fixture(scope="module")
def host(tmp_path_factory) -> dict:
    if (why := _unavailable()) is not None:
        pytest.skip(why)
    scratch = tmp_path_factory.mktemp("ufw")
    plan = {"scratch": str(scratch), "ansible_playbook": str(ANSIBLE_PLAYBOOK),
            "v1": _play(scratch / "v1.yml", [*STATED, *DROPPED]),
            "v2": _play(scratch / "v2.yml", STATED),
            "no_ssh": _play(scratch / "no_ssh.yml", STATED[1:])}
    (scratch / "plan.json").write_text(json.dumps(plan))
    env = {**os.environ, "PATH": PATH, "ANSIBLE_COLLECTIONS_PATH": str(COLLECTIONS)}
    run = subprocess.run(["unshare", "--user", "--map-root-user", "--net", "--mount",
                          sys.executable, "-I", str(INSIDE), str(scratch / "plan.json")],
                         capture_output=True, text=True, timeout=300, env=env)
    assert run.returncode == 0, run.stdout + run.stderr
    return json.loads(run.stdout.splitlines()[-1])


def _marked(lines: list[str]) -> list[str]:
    return [line for line in lines if MARK in line]


def test_a_hosts_firewall_admits_only_what_the_model_states(host):
    """One test, so that one worker pays the namespace run.

    A rule the role wrote and the inputs no longer state is gone from ufw's list and from the
    live chain after the run; a rule that is not the role's stays and is named in the run's
    output; an unmarked rule of an older release that the inputs state is marked in place, and
    the ssh accept is never missing; a dry run changes nothing and prints what the run does;
    a second run changes nothing; inputs without the ssh accept are refused before any change."""
    ssh_before = [line for line in host["seeded"] if "port 22 " in line]
    assert len(ssh_before) == 1 and MARK not in ssh_before[0]
    assert host["first"]["failed"] == 0
    assert len(_marked(host["first"]["held"])) == 4
    assert [line for line in host["first"]["held"] if MARK not in line
            and "9999" not in line and "9998" not in line] == []

    dry = host["dry"]
    assert dry["failed"] == 0 and dry["held"] == host["first"]["held"]
    assert dry["out"].count("ufw delete allow from 192.0.2.50 to any port 8080 proto tcp") == 1
    assert "ufw delete allow from 192.0.2.2 to any port 22 proto tcp" in dry["out"]
    assert "9999" in dry["out"] and "9998" in dry["out"]

    second = host["second"]
    assert second["failed"] == 0
    assert [line for line in _marked(second["held"])
            if "8080" in line or "192.0.2.2 " in line] == []
    assert len(_marked(second["held"])) == 2
    assert any("192.0.2.99" in line and "operators own" in line for line in second["held"])
    assert any("192.0.2.98" in line and "9998" in line for line in second["held"])
    assert "9999" in second["out"] and "9998" in second["out"]
    assert not any("8080" in line or "192.0.2.50" in line or "192.0.2.2/" in line
                   for line in second["live"])
    assert any("-s 192.0.2.1/32" in line and "--dport 22" in line for line in second["live"])
    assert any("192.0.2.99/32" in line and "--dport 9999" in line for line in second["live"])

    assert host["again_changed"] == 0
    assert host["third_changed"] == 0
    assert host["refused"]["failed"] != 0
    assert host["refused"]["held"] == second["held"]
