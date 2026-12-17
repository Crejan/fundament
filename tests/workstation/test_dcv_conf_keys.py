"""dcv_server edits the vendor's dcv.conf in place: the role's own task for the file, under the
real ansible-playbook, against a vendor file that holds keys the role does not name.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import configparser
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/workstation/roles/dcv_server"
TASK = "Set the keys of dcv.conf this role owns"
VENDOR = """\
[license]
# license-file = "port@host"

[log]
level = debug

[session-management]
create-session = true
max-concurrent-clients = 3

[connectivity]
web-port = 8443
idle-timeout = 30
"""


def _converge(tmp: Path, conf: Path, **inputs: object) -> str:
    """The role's one task for dcv.conf, pointed at `conf`; the play's recap."""
    task = next(t for t in yaml.safe_load((ROLE / "tasks/main.yml").read_text())
                if t.get("name") == TASK)
    task["community.general.ini_file"]["path"] = str(conf)
    task["community.general.ini_file"].pop("owner")
    task["community.general.ini_file"].pop("group")
    play = tmp / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "vars": {"dcv_server_license_endpoint": "", "dcv_server_session_owner": "",
                 "dcv_server_login_mode": "password_greeter", "dcv_server_disable_quic": False,
                 "dcv_server_token_verifier_port": 9999, "dcv_server_idle_timeout": 1080,
                 **inputs},
        "tasks": [task],
        "handlers": [{"name": task["notify"], "ansible.builtin.debug": {"msg": "restarted"}}],
    }]))
    (tmp / "home").mkdir(exist_ok=True)
    env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections")}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", "localhost,", str(play)],
        cwd=tmp, capture_output=True, text=True, env=env, check=False)
    said = done.stdout + done.stderr
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude "
                    "lets it")
    assert done.returncode == 0, said
    return said


def _read(conf: Path) -> configparser.ConfigParser:
    parsed = configparser.ConfigParser(interpolation=None)
    parsed.read(conf)
    return parsed


def _changed(said: str) -> int:
    return int(re.search(r"changed=(\d+)", said).group(1))


def test_a_vendor_key_the_product_does_not_set_survives_the_converge(tmp_path):
    conf = tmp_path / "dcv.conf"
    conf.write_text(VENDOR)

    first = _converge(tmp_path, conf, dcv_server_license_endpoint="27000@license.example.org",
                      dcv_server_session_owner="seat")
    kept = _read(conf)
    # What the vendor's file has and the role does not name.
    assert kept["log"]["level"] == "debug"
    assert kept["session-management"]["max-concurrent-clients"] == "3"
    assert kept["connectivity"]["web-port"] == "8443"
    # What the role names, as the inputs give it (the vendor's own values are replaced).
    assert kept["license"]["license-file"] == '"27000@license.example.org"'
    assert kept["session-management"]["create-session"] == "false"
    assert kept["security"]["auth-token-verifier"] == '"http://127.0.0.1:9999/verify"'
    assert kept["connectivity"]["idle-timeout"] == "1080"
    assert _changed(first) == 1

    assert _changed(_converge(tmp_path, conf, dcv_server_license_endpoint="27000@license.example.org",
                              dcv_server_session_owner="seat")) == 0

    # An input a site withdrew takes its key out; the vendor's keys stay.
    _converge(tmp_path, conf)
    withdrawn = _read(conf)
    assert not withdrawn.has_option("license", "license-file")
    assert not withdrawn.has_option("session-management", "create-session")
    assert withdrawn["connectivity"]["web-port"] == "8443"
