"""an_encrypted_volume_is_open_again_after_a_reboot: the host side of a volume (`guest_volumes`)
under the real ansible-playbook, its modules a stand-in that records what each is asked.

What a reboot needs is the unlock generator, a crypttab line that names the volume by its UUID and
points at the key file the role deployed, and the mount persisted in fstab. The generator is the
package `systemd-cryptsetup` where systemd ships it apart (Debian 13, Ubuntu 26.04): asked for when
the host lacks the file, never where it has it.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/virt/roles/guest_volumes"
MODULES = ("apt", "stat", "copy", "file", "crypttab", "mount", "luks_volume")

ACTION = r'''
import json
from pathlib import Path

from ansible.plugins.action import ActionBase


class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        module = self._task.action.rpartition(".")[2]
        args = dict(self._task.args)
        log = Path(self._templar.template(task_vars["stand_in_log"]))
        with log.open("a") as f:
            f.write(json.dumps({"module": module, "args": args}) + "\n")
        if module == "stat":
            return result | {"stat": {"exists": self._templar.template(task_vars["generator"])}}
        if module == "luks_volume":
            return result | {"changed": True, "uuid": "uuid-1"}
        return result | {"changed": True}
'''


def _converge(tmp: Path, generator: bool) -> list[dict]:
    role = tmp / "roles" / "guest_volumes"
    shutil.copytree(ROLE, role)
    (role / "meta" / "argument_specs.yml").unlink()
    for path in (role / "tasks").glob("*.yml"):
        text = re.sub(r"(?m)^(\s+)(?:ansible\.builtin|ansible\.posix|community\.general|"
                      r"fundament\.linux)\.(\w+):",
                      lambda m: f"{m[1]}stand_in.host.{m[2]}:" if m[2] in MODULES else m[0],
                      path.read_text())
        path.write_text(text.replace(
            "lookup('fundament.core.secret', guest_volumes_volume.value.slot)", "'not-a-key'"))
    plugins = tmp / "collections/ansible_collections/stand_in/host/plugins/action"
    plugins.mkdir(parents=True)
    for module in MODULES:
        (plugins / f"{module}.py").write_text(ACTION)
    log = tmp / "log.jsonl"
    play = tmp / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "vars": {"stand_in_log": str(log), "generator": generator,
                 "guest_volumes_volumes": {"vault": {
                     "mount": "/srv/vault", "size": 20, "device": "", "slot": "host/hv/luks-vault",
                     "subdirs": ["files"]}}},
        "tasks": [{"ansible.builtin.include_role": {"name": "guest_volumes"}}]}]))
    (tmp / "home").mkdir()
    env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(tmp / "roles"),
           "ANSIBLE_COLLECTIONS_PATH": f"{tmp / 'collections'}:{ROOT / 'collections'}"}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", "localhost,", str(play)],
        cwd=tmp, capture_output=True, text=True, env=env, check=False)
    assert done.returncode == 0, done.stdout + done.stderr
    return [json.loads(line) for line in log.read_text().splitlines()]


@pytest.mark.parametrize("generator", [False, True],
                         ids=["generator-apart", "generator-in-systemd"])
def test_an_encrypted_volume_is_open_again_after_a_reboot(tmp_path, generator):
    calls = _converge(tmp_path, generator)
    asked = [c["args"] for c in calls if c["module"] == "apt"]
    assert ({"name": "systemd-cryptsetup", "state": "present"} in asked) is not generator
    [key] = [c["args"] for c in calls if c["module"] == "copy"]
    [line] = [c["args"] for c in calls if c["module"] == "crypttab"]
    assert line["password"] == key["dest"] == "/root/.vault-luks.key"
    assert line["backing_device"] == "UUID=uuid-1"
    assert {"luks", "nofail"} <= set(line["opts"].split(",")) and line["state"] == "present"
    [mount] = [c["args"] for c in calls if c["module"] == "mount"]
    assert (mount["src"], mount["path"], mount["state"]) == (
        "/dev/mapper/vault", "/srv/vault", "mounted")
