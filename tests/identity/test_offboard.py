"""identity.offboard under the real ansible-playbook, and what only its files can state.

The run: a hosted site, a person it has no row for. The hosted directory fails (no store opens,
no provider is asked), the dashboards' host fails (nothing listens, no secret is read). The
second is still ended, and the run fails naming both. What a real directory or IdP does is the
hand check of doc/operate/offboard-person.md.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
IDENTITY = ROOT / "collections/ansible_collections/fundament/identity"
PLAYBOOK = IDENTITY / "playbooks/offboard.yml"
LEAVER = IDENTITY / "playbooks/tasks/leaver"
SITE = ROOT / "tests/model/fixtures/sites/example-hosted"


def test_offboard_goes_on_after_a_failed_holder_and_exits_nonzero(tmp_path: Path):
    python = {"ansible_connection": "local", "ansible_python_interpreter": sys.executable,
              "ansible_become": False}
    inventory = tmp_path / "inventory.yml"
    inventory.write_text(yaml.safe_dump({"all": {"hosts": {"docs": python}}}))
    (tmp_path / "home").mkdir()
    env = {**os.environ, "HOME": str(tmp_path / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections")}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", str(inventory),
         str(PLAYBOOK), "-e", "person=zed", "-e", f"fundament_site_dir={SITE}"],
        cwd=tmp_path, capture_output=True, text=True, env=env, check=False, timeout=300)
    said = done.stdout + done.stderr
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude "
                    "lets it")
    assert done.returncode != 0, said
    last = said[said.rindex("TASK [Fail with every holder not ended]"):]
    assert "hosted directory on localhost" in last, said
    assert "dashboards dashboards on docs" in last, said


def _names(path: Path) -> list[str]:
    return [t["name"] for t in yaml.safe_load(path.read_text())]


def test_no_passkey_session_or_consent_survives_or_the_run_fails():
    """The part of the property a file can state: the order of the ends, a read after them that
    also asks the engine's database where the API lists no user, and a failure for what is
    left. That the engine really drops them is the hand check."""
    ends = _names(LEAVER / "idp_end.yml")
    order = ["Clear the user cache", "Disable the local user", "Delete each passkey",
             "End the sessions", "Delete each grant"]
    assert [ends.index(n) for n in order] == sorted(ends.index(n) for n in order)
    tasks = yaml.safe_load((LEAVER / "idp.yml").read_text())
    names = [t["name"] for t in tasks]
    assert names.index("End the person at the IdP") < names.index("Read the passkeys")
    assert names.index("Read the passkeys") < names.index("Read the sessions and the grants")
    db = tasks[names.index("Read the engine's database for a user the API does not list")]
    assert "length == 0" in db["when"]
    last = tasks[-1]
    assert "ansible.builtin.fail" in last and "leaver_end" in str(last["when"])
    assert all(word in str(last["when"]) for word in ("passkeys", "sessions", "grants"))


def test_the_locked_user_filter_is_compared_by_the_converge():
    role = IDENTITY / "roles/keycloak"
    tasks = yaml.safe_load((role / "tasks/converge_federation.yml").read_text())
    wanted = next(t for t in tasks
                  if t.get("name") == "Compute the desired configuration")
    filter_var = "keycloak_federation_user_filter"
    assert filter_var in wanted["ansible.builtin.set_fact"]["kc_federation_wanted"][
        "customUserSearchFilter"][0]
    push = next(t for t in tasks if t.get("name") == "Push the configuration when it drifted")
    assert "combine(kc_federation_wanted)) != kc_federation.config" in str(push["when"])
    value = yaml.safe_load((role / "vars/main.yml").read_text())[filter_var]
    assert value == "(!(nsAccountLock=TRUE))"
    assert filter_var in (role / "templates/realm.json.j2").read_text()
