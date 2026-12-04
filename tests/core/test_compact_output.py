"""The converge's console output (`fundament.core.compact`): what changes or fails shows in
full, nothing of a no_log task does, the log keeps every line, and a site role's inner run
shows its changes without handing a secret to a diff."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import jinja2
import pytest
import yaml
from collection_loader import init_collections

from fundament_cli.converge import ansible_cfg as cfg
from fundament_cli.converge import release

ROOT = Path(__file__).resolve().parents[2]
SITE_ROLE = ROOT / "collections/ansible_collections/fundament/linux/roles/site_role"


def test_live_a_change_shows_in_full_and_a_no_log_task_shows_no_value(tmp_path):
    """The real ansible-playbook under the converge's configuration, its output piped."""
    run, out = tmp_path / "run", tmp_path / "out"
    run.mkdir()
    out.mkdir()
    (tmp_path / "plain").write_text("old line\n")
    (tmp_path / "hidden").write_text("OLD-SECRET\n")
    copy = {"dest": "{{ here }}/hidden", "content": "NEW-SECRET\n", "mode": "0600"}
    (tmp_path / "play.yml").write_text(yaml.safe_dump([{
        "name": "A play", "hosts": "alpha", "gather_facts": False, "tasks": [
            {"name": "Change nothing", "ansible.builtin.command": "true", "changed_when": False},
            {"name": "Skip", "ansible.builtin.command": "true", "when": False},
            {"name": "Say a secret", "no_log": True,
             "ansible.builtin.debug": {"msg": "SAID-SECRET"}},
            {"name": "Write the file", "notify": "Tell", "ansible.builtin.copy": {
                "dest": "{{ here }}/plain", "content": "new line\n", "mode": "0600"}},
            {"name": "Write a secret", "no_log": True, "ansible.builtin.copy": copy},
            {"name": "Write secrets in a loop", "no_log": True, "loop": ["ITEM-SECRET"],
             "ansible.builtin.copy": copy | {"content": "{{ item }}\n"}},
            {"name": "Fail on a secret", "no_log": True, "ignore_errors": True,
             "ansible.builtin.fail": {"msg": "FAILED-SECRET"}},
        ], "handlers": [{"name": "Tell", "ansible.builtin.debug": {"msg": "told"},
                         "changed_when": True}]}]))
    (tmp_path / "hosts.yml").write_text(yaml.safe_dump({"all": {"hosts": {"alpha": {
        "ansible_connection": "local", "ansible_python_interpreter": sys.executable,
        "here": str(tmp_path)}}}}))
    conf = cfg.write_config(run, out, release.collection_root(), shutil.which("ssh"),
                            cfg.COMPACT_OUTPUT)
    # The run's one inventory source is the model's; this play brings its own.
    conf.write_text(conf.read_text()
                    .replace("enable_plugins = fundament.core.site",
                             "enable_plugins = ansible.builtin.yaml")
                    .replace(f"inventory = {run / cfg.INVENTORY}",
                             f"inventory = {tmp_path / 'hosts.yml'}"))
    done = subprocess.run(
        [sys.executable, "-I", "-m", "ansible", "playbook", str(tmp_path / "play.yml"),
         *cfg.mode_flags(diff=True)],
        env=cfg.child_env(os.environ, run) | {"HOME": str(tmp_path)}, cwd=run,
        capture_output=True, text=True, check=False, timeout=300)
    said = done.stdout + done.stderr
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox")
    assert done.returncode == 0, said
    lines = done.stdout.splitlines()
    assert "TASK [Change nothing] ok" in lines and "TASK [Skip] skipped" in lines
    # The one ok line is the no_log debug task's, which ran and so shows in full.
    said_secret = done.stdout.partition("TASK [Say a secret] *")[2].partition("TASK [")[0]
    assert said_secret.split("\n", 1)[1].split() == ["ok:", "[alpha]"]
    assert [line for line in lines if line.startswith(("ok: [", "skipping: ["))] == ["ok: [alpha]"]
    changed = done.stdout.partition("TASK [Write the file] *")[2].partition("TASK [")[0]
    assert "-old line" in changed and "+new line" in changed and "changed: [alpha]" in changed
    assert "RUNNING HANDLER [Tell] *" in done.stdout and '"msg": "told"' in done.stdout
    assert "fatal: [alpha]: FAILED!" in done.stdout
    log = (out / cfg.LOG).read_text()
    assert "SECRET" not in said
    # No diff and no item in the log either; the failed task's error text there is ansible-core's.
    assert not [value for value in ("OLD-SECRET", "NEW-SECRET", "ITEM-SECRET") if value in log]
    for kept in ("TASK [Change nothing] *", "ok: [alpha]", "skipping: [alpha]", "+new line"):
        assert kept in log
    assert json.loads((out / cfg.PLAY_REPORT).read_text())["recap"]["alpha"]["changed"] == 4


INNER = """
PLAY [Site role x] *************

TASK [x : Look] ****************
ok: [h]

TASK [x : Write] ***************
--- before: /etc/x
+++ after: /etc/x
@@ -1 +1 @@
-a
+b\x1b]0;title\x07

changed: [h]

TASK [x : Each] ****************
ok: [h] => (item=1)
skipping: [h] => (item=2)

RUNNING HANDLER [x : restart] **
changed: [h]

PLAY RECAP *********************
h : ok=4 changed=2
"""


def test_the_inner_run_shows_its_changed_tasks_alone_and_no_control_character():
    init_collections()
    from ansible_collections.fundament.core.plugins.callback.compact import inner_shown

    assert inner_shown(INNER) == [
        "PLAY [Site role x] *************",
        "TASK [x : Write] ***************", "--- before: /etc/x", "+++ after: /etc/x",
        "@@ -1 +1 @@", "-a", "+b\\x1b]0;title\\x07", "changed: [h]",
        "RUNNING HANDLER [x : restart] **", "changed: [h]"]
    assert inner_shown("PLAY [x] **\n\nTASK [x : Look] **\nok: [h]\n") == []


@pytest.mark.parametrize(("diff_mode", "takes_secrets", "diffs"), [
    (True, False, True), (True, True, False), (False, False, False)])
def test_a_site_role_that_takes_secrets_gets_no_inner_diff(diff_mode, takes_secrets, diffs):
    template = jinja2.Environment(trim_blocks=True).from_string(
        (SITE_ROLE / "templates" / "ansible.cfg.j2").read_text())
    text = template.render(
        site_role_stage="/s", site_role_log="/l", site_role_remote=False,
        ansible_diff_mode=diff_mode, site_role_copy={"takes_secrets": takes_secrets})
    assert ("[diff]\nalways = True" in text) is diffs
