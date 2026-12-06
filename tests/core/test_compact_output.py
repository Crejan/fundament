"""The converge's console output (`fundament.core.compact`): what changes or fails shows in
full, nothing of a no_log task does, the log keeps every line, and a site role's inner run
shows its changes without handing a secret to a diff."""

from __future__ import annotations

import json
import os
import pty
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import jinja2
import pytest
import yaml
from collection_loader import init_collections

from fundament_cli.converge import ansible_cfg as cfg
from fundament_cli.converge import release

ROOT = Path(__file__).resolve().parents[2]
SITE_ROLE = ROOT / "collections/ansible_collections/fundament/linux/roles/site_role"


def converge_playbook(tmp_path, play: dict) -> tuple[list[str], dict, Path, Path]:
    """The real ansible-playbook of `play` under the converge's configuration: its argv and
    environment, the run and the output directory."""
    run, out = tmp_path / "run", tmp_path / "out"
    run.mkdir()
    out.mkdir()
    (tmp_path / "play.yml").write_text(yaml.safe_dump([{
        "name": "A play", "hosts": "alpha", "gather_facts": False, **play}]))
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
    argv = [sys.executable, "-I", "-m", "ansible", "playbook", str(tmp_path / "play.yml"),
            *cfg.mode_flags(diff=True)]
    return argv, cfg.child_env(os.environ, run) | {"HOME": str(tmp_path)}, run, out


def on_a_terminal(argv: list[str], env: dict, cwd: Path) -> tuple[int, str]:
    """The exit code and what a colour terminal got of stdout and stderr, without colours."""
    ours, theirs = pty.openpty()
    env = {k: v for k, v in env.items() if k != "NO_COLOR"} | {"TERM": "xterm"}
    child = subprocess.Popen(argv, env=env, cwd=cwd, stdin=subprocess.DEVNULL,
                             stdout=theirs, stderr=theirs)
    os.close(theirs)
    deadline = threading.Timer(300, child.kill)
    deadline.start()
    got = b""
    try:
        # The end of a terminal is an error on Linux, an empty read on macOS.
        while chunk := os.read(ours, 4096):
            got += chunk
    except OSError:
        pass
    finally:
        child.wait()
        deadline.cancel()
        os.close(ours)
    return child.returncode, re.sub(r"\x1b\[[0-9;]*m", "", got.decode())


def test_a_warning_never_cuts_a_row_of_marks(tmp_path):
    """A warning reaches the terminal with a task's result, from a worker past the result
    (a registered value ansible-core converts) or from the controller outside any."""
    def ok(name):
        return {"name": name, "ansible.builtin.command": "true", "changed_when": False}

    (tmp_path / "plain").write_text("")
    argv, env, run, out = converge_playbook(tmp_path, {"tasks": [
        ok("One"), ok("Two"),
        {"name": "Find in a file", "ansible.builtin.find": {"paths": ["{{ here }}/plain"]}},
        ok("Three"), ok("Four"),
        ok("Register markup") | {"register": {"markup": "'a' | escape"}},
        ok("Five"), ok("Six"),
        {"name": "Add a host", "changed_when": False,
         "ansible.builtin.add_host": {"name": "beta", "groups": "not-a-name"}},
        ok("Seven"), ok("Eight")]})
    code, said = on_a_terminal(argv, env, run)
    if "Local RPC server did not start" in said:
        pytest.skip("ansible-playbook cannot start in the sandbox")
    assert code == 0, said
    lines = said.splitlines()
    warned = ("is not a directory", "Type 'Markup' is unsupported", "found in group names")
    for warning in warned:
        line, = (line for line in lines if warning in line)
        assert line.startswith("[WARNING]: "), said
        assert warning in (out / cfg.LOG).read_text()
    rows = [line for line in lines if "\u25a0" in line]
    assert [set(row) for row in rows] == [{"\u25a0"}] * 4, said
    assert sum(map(len, rows)) == 11, said


def test_live_a_change_shows_in_full_and_a_no_log_task_shows_no_value(tmp_path):
    """The real ansible-playbook under the converge's configuration, its output piped."""
    (tmp_path / "plain").write_text("old line\n")
    (tmp_path / "hidden").write_text("OLD-SECRET\n")
    copy = {"dest": "{{ here }}/hidden", "content": "NEW-SECRET\n", "mode": "0600"}
    argv, env, run, out = converge_playbook(tmp_path, {"tasks": [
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
                     "changed_when": True}]})
    done = subprocess.run(argv, env=env, cwd=run, capture_output=True, text=True, check=False,
                          timeout=300)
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


@pytest.mark.parametrize(("takes_secrets", "shown"), [(False, True), (True, False)],
                         ids=["a_role_without_secrets_shows_it", "a_role_with_a_secret_shows_none"])
def test_a_site_role_with_a_secret_shows_no_inner_debug_message(tmp_path, takes_secrets, shown):
    """The real outer and inner run. The converge decides by the words `since it takes
    secrets` in the play line site_role's template writes, so the role's own template writes
    the inner play, and the debug message of a role held to no_log by nobody stays off the
    terminal."""
    stage = tmp_path / "stage"
    (stage / "roles" / "inner" / "tasks").mkdir(parents=True)
    (stage / "roles" / "inner" / "tasks" / "main.yml").write_text(yaml.safe_dump([
        {"name": "Say it", "ansible.builtin.debug": {"msg": "INNER-DEBUG-MESSAGE"}}]))
    templates = SITE_ROLE / "templates"
    values = {"site_role_name": "inner", "site_role_short": "inner", "site_role_stage": str(stage),
              "site_role_log": str(stage / "inner.log"), "site_role_remote": False,
              "ansible_diff_mode": True, "site_role_copy": {"takes_secrets": takes_secrets}}
    for name in ("play.yml", "ansible.cfg"):
        (stage / name).write_text(jinja2.Environment(trim_blocks=True).from_string(
            (templates / f"{name}.j2").read_text()).render(**values))
    argv, env, run, _out = converge_playbook(tmp_path, {"tasks": [{
        "name": "Run the role", "vars": {"fundament_inner_run": True},
        "ansible.builtin.command": {"argv": [sys.executable, "-I", "-m", "ansible", "playbook",
                                             "-i", "alpha,", "-c", "local", "play.yml"],
                                    "chdir": str(stage)},
        "environment": {"ANSIBLE_CONFIG": str(stage / "ansible.cfg")},
        "changed_when": False}]})
    for stream in (False, True):
        if stream:
            code, said = on_a_terminal(argv, env, run)
        else:
            done = subprocess.run(argv, env=env, cwd=run, capture_output=True, text=True,
                                  check=False, timeout=300)
            code, said = done.returncode, done.stdout + done.stderr
        if "Local RPC server did not start" in said:
            pytest.skip("ansible-playbook cannot start in the sandbox")
        assert code == 0, said
        # An ok task alone is one mark on a terminal, one line in a pipe.
        assert ("TASK [Run the role]" in said) is (shown or not stream), said
        assert ("INNER-DEBUG-MESSAGE" in said) is shown, said
