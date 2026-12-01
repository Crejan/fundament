"""identity.offboard under the real ansible-playbook: the directory step fails (no site is
given, so no store opens and no provider is asked), the signer's revoke fails (its interpreter
does not exist, so nothing runs on this machine). The signer is still attempted, and the run
fails naming both.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PLAYBOOK = ROOT / "collections/ansible_collections/fundament/identity/playbooks/offboard.yml"


def test_one_holders_failure_does_not_skip_the_next(tmp_path: Path):
    inventory = tmp_path / "inventory.yml"
    inventory.write_text(yaml.safe_dump({"type_ca": {"hosts": {"signer1": {
        "ansible_connection": "local",
        "ansible_python_interpreter": str(tmp_path / "no-python")}}}}))
    (tmp_path / "home").mkdir()
    env = {**os.environ, "HOME": str(tmp_path / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections")}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", str(inventory),
         str(PLAYBOOK), "-e", "person=leaver"],
        cwd=tmp_path, capture_output=True, text=True, env=env, check=False, timeout=300)
    said = done.stdout + done.stderr
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude "
                    "lets it")
    assert done.returncode != 0, said
    last = said[said.rindex("TASK [Fail with every holder that was not done]"):]
    assert "the account at the hosted directory, from localhost" in last, said
    signer = "the certificates of the person at the online signer on signer1: not revoked"
    assert signer in last, said
