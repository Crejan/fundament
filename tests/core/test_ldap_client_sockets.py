"""ldap_client_starts_only_the_sockets_its_sssd_ships: the socket tasks of ldap_client under the
real ansible-playbook. The systemd module is a stand-in that fails as systemd does for a unit
no package ships ("Could not find the requested service", the error of the first real run on
Ubuntu 26.04); the stat and the loop are the role's own. What it cannot model: SSSD itself and
which sockets a given release ships, which is why the unit directory is the test's (an extra
var: a role var outranks a play's).

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/linux/roles/ldap_client"
SOCKETS = ["sssd-nss.socket", "sssd-pam.socket", "sssd-pam-priv.socket", "sssd-ssh.socket"]

ACTION = '''
from pathlib import Path

from ansible.plugins.action import ActionBase


class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        unit = self._task.args["name"]
        if not (Path(task_vars["unit_dir"]) / unit).is_file():
            return result | {"failed": True,
                             "msg": f"Could not find the requested service {unit}: host"}
        return result | {"changed": True}
'''


def _run(tmp: Path, shipped: list[str]) -> str:
    roles = tmp / "roles"
    shutil.copytree(ROLE, roles / "ldap_client")
    (roles / "ldap_client/meta/argument_specs.yml").unlink()
    sockets = roles / "ldap_client/tasks/sockets.yml"
    sockets.write_text(re.sub(r"ansible\.builtin\.systemd_service:", "stand_in.host.unit:",
                              sockets.read_text()))
    plugins = tmp / "collections/ansible_collections/stand_in/host/plugins/action"
    plugins.mkdir(parents=True)
    (plugins / "unit.py").write_text(ACTION)
    units = tmp / "units"
    units.mkdir()
    for name in shipped:
        (units / name).write_text("")
    play = tmp / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "vars": {"ldap_client_install": {"changed": False}},
        "tasks": [{"ansible.builtin.import_role": {"name": "ldap_client",
                                                   "tasks_from": "sockets"}}]}]))
    (tmp / "home").mkdir()
    env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(roles),
           "ANSIBLE_COLLECTIONS_PATH": f"{tmp / 'collections'}:{ROOT / 'collections'}"}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-v", "-i", "localhost,",
         "-e", f"unit_dir={units}", "-e", f"ldap_client_unit_dir={units}", str(play)],
        cwd=tmp, capture_output=True, text=True, env=env, check=False)
    said = done.stdout + done.stderr
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude "
                    "lets it")
    assert done.returncode == 0, said
    return said


def test_ldap_client_starts_only_the_sockets_its_sssd_ships(tmp_path_factory):
    without = _run(tmp_path_factory.mktemp("without"),
                   [s for s in SOCKETS if "priv" not in s])
    started = re.findall(r"(?m)^changed: \[localhost\] => \(item=(\S+)\)", without)
    assert started == [s for s in SOCKETS if "priv" not in s], without
    assert "this SSSD ships no sssd-pam-priv.socket" in without
    full = _run(tmp_path_factory.mktemp("full"), SOCKETS)
    assert re.findall(r"(?m)^changed: \[localhost\] => \(item=(\S+)\)", full) == SOCKETS, full
    assert "this SSSD ships no" not in full
