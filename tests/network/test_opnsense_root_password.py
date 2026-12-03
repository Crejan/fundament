"""A delivered box's root password: the role's own task file under the real ansible-playbook,
against a stand-in of the box's user API and configuration download, as OPNsense's source
(stable/26.1) says them. What an appliance really answers is the hand check of
doc/operate/repin.md.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from ansible_collections.fundament.network.plugins.filter import opnsense as f
from passlib.hash import bcrypt

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/network/roles/opnsense_converge"
PASSWORD = "Made up, and long enough"
BOX = '''import json
from pathlib import Path

from ansible.plugins.action import ActionBase
from passlib.hash import bcrypt

CONFIG = """<?xml version="1.0"?>
<opnsense><system><user uuid="r"><uid>0</uid><name>root</name>
<password>{}</password></user></system></opnsense>
"""


class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        args = self._task.args
        state = Path(task_vars["boxes"], task_vars["inventory_hostname"] + ".json")
        box, url = json.loads(state.read_text()), args["url"]
        done = {"changed": False, "status": 200}
        if url.endswith("/user/search"):
            return done | {"json": {"rows": [{"uuid": "r", "name": "root"}]}}
        if url.endswith("/user/get/r"):
            user = {"name": "root", "uid": "0", "pwd_changed_at": str(box["writes"])}
            return done | {"json": {"user": user}}
        if url.endswith("/backup/download/this"):
            return done | {"content": CONFIG.format(box["hash"])}
        assert url.endswith("/user/set/r"), url
        password = str(args["body"]["user"]["password"])
        box = {"hash": bcrypt.using(rounds=4, ident="2y").hash(password),
               "writes": box["writes"] + 1}
        state.write_text(json.dumps(box))
        return done | {"json": {"result": "saved"}}
'''
SECRET = '''from ansible.plugins.lookup import LookupBase


class LookupModule(LookupBase):
    def run(self, terms, variables=None, **kwargs):
        return [True if kwargs.get("exists") else variables["slot_value"]]
'''


def _sha512(value: str) -> str:
    """As the box makes it under password-policy compliance."""
    return subprocess.run(["openssl", "passwd", "-6", "-stdin"], input=value, text=True,
                          capture_output=True, check=True).stdout.strip()


def test_an_unchanged_password_is_not_written_again(tmp_path: Path):
    """Two runs per box. One that holds the slot's password, in either form it stores, is never
    written; one changed by hand is written once; a form no run can verify is written, said,
    and not skipped."""
    ours = bcrypt.using(rounds=4, ident="2y")
    boxes = {"bcrypt": ours.hash(PASSWORD), "compliance": _sha512(PASSWORD),
             "byhand": ours.hash("another one"), "unknown": "$5$made$up"}
    plugins = tmp_path / "collections/ansible_collections/stand_in/box/plugins"
    for kind, name, source in (("action", "uri", BOX), ("lookup", "secret", SECRET)):
        (plugins / kind).mkdir(parents=True)
        (plugins / kind / f"{name}.py").write_text(source)
    tasks = (ROLE / "tasks" / "root_password.yml").read_text()
    copy = tmp_path / "root_password.yml"
    copy.write_text(tasks.replace("ansible.builtin.uri:", "stand_in.box.uri:")
                    .replace("'fundament.core.secret'", "'stand_in.box.secret'"))
    for host, held in boxes.items():
        (tmp_path / f"{host}.json").write_text(json.dumps({"hash": held, "writes": 0}))
    inventory = tmp_path / "inventory.yml"
    inventory.write_text(yaml.safe_dump({"all": {"hosts": dict.fromkeys(boxes, {}), "vars": {
        "ansible_connection": "local", "boxes": str(tmp_path),
        "slot_value": PASSWORD, "opnsense_converge_url": "https://box.example.org",
        "opnsense_converge_api_key": "k", "opnsense_converge_api_secret": "s",
        "opnsense_converge_root_password_slot": "host/fw/root-password",
        "opnsense_converge_firmware_read": {"json": {"product": {"product_version": "26.1"}}}}}}))
    run = {"ansible.builtin.include_tasks": str(copy)}
    play = tmp_path / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "all", "gather_facts": False, "tasks": [run, run],
        "vars_files": [str(ROLE / "defaults/main.yml"), str(ROLE / "vars/main.yml")]}]))
    (tmp_path / "home").mkdir()
    env = {**os.environ, "HOME": str(tmp_path / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_COLLECTIONS_PATH": f"{tmp_path / 'collections'}:{ROOT / 'collections'}"}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-v", "-i", str(inventory),
         str(play)], cwd=tmp_path, capture_output=True, text=True, env=env, check=False,
        timeout=300)
    said = done.stdout + done.stderr
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude "
                    "lets it")
    assert done.returncode == 0, said
    writes = {host: json.loads((tmp_path / f"{host}.json").read_text())["writes"]
              for host in boxes}
    assert writes == {"bcrypt": 0, "compliance": 0, "byhand": 1, "unknown": 1}, said
    assert "a hash starting $5$, which this run cannot verify" in said
    assert PASSWORD not in said and not any(held in said for held in boxes.values())


def _config(held: str) -> str:
    return (f"<opnsense><system><user><uid>0</uid><name>root</name><password>{held}</password>"
            "</user></system></opnsense>")


def test_only_a_verified_hash_counts_as_the_slot_s_password():
    state = f.opnsense_root_password_state
    # The box reads 72 bytes of a password under bcrypt, so a longer one stays unchanged.
    held = bcrypt.using(rounds=4, ident="2y").hash("a" * 72)
    assert state(_config(held), "a" * 100) == {"state": "same"}
    for held in ("", "*", "$1$made$up", "$6$cut", "$2y$11$cut", "made-up"):
        found = state(_config(held), "made-up")
        assert found["state"] == "unverifiable" and "made" not in found["form"], held
    # A cut download, and a configuration without the one root, decide nothing.
    for config in (_config("$6$x")[:-12], "<opnsense><system/></opnsense>", ""):
        assert state(config, "made-up") == {"state": "unread"}
