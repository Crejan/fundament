"""Hermetic Ansible against a hostile environment.

Every ANSIBLE_* variable set, a fake home with ~/.ansible.cfg and ~/.ansible/plugins, an
ansible.cfg, collections/ and callback_plugins/ in the working directory, a collection on
PYTHONPATH: `ansible-config dump` under the runner's environment shows only the generated
file and defaults, and `ansible-doc -l` lists no planted plugin. Neither starts a play, so
neither binds a port.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from fundament_cli.converge import ansible_cfg as cfg
from fundament_cli.converge.release import collection_root
from fundament_cli.converge.settings import socket_dir

ANSIBLE = Path(importlib.util.find_spec("ansible").origin).parent
CALLBACK = '''from ansible.plugins.callback import CallbackBase
DOCUMENTATION = """
name: evil
type: notification
short_description: planted
description: planted
"""
class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "notification"
    CALLBACK_NAME = "evil"
'''
# The connection plugin options the file sets (the rest are base settings).
SSH_OPTIONS = {"ssh_executable", "ssh_transfer_method", "ssh_args", "control_path_dir",
               "pipelining", "host_key_checking"}


def env_names() -> list[str]:
    """Every environment variable ansible-core's base settings and its ssh plugin read."""
    base = yaml.safe_load((ANSIBLE / "config" / "base.yml").read_text())
    names = {e["name"] for v in base.values() for e in (v.get("env") or [])}
    # Read from the source: importing ansible here would create its temp dir in this
    # process's home.
    tree = ast.parse((ANSIBLE / "plugins" / "connection" / "ssh.py").read_text())
    doc = yaml.safe_load(next(n.value.value for n in tree.body if isinstance(n, ast.Assign)
                              and n.targets[0].id == "DOCUMENTATION"))
    names |= {e["name"] for o in doc["options"].values() for e in (o.get("env") or [])}
    return sorted(names)


def plant_collection(root: Path, ns: str = "evil") -> None:
    cb = root / "ansible_collections" / ns / "planted" / "plugins" / "callback"
    cb.mkdir(parents=True)
    (cb / "evil.py").write_text(CALLBACK)
    (cb.parents[1] / "galaxy.yml").write_text(
        f"namespace: {ns}\nname: planted\nversion: 1.0.0\nauthors: [x]\nreadme: README.md\n")
    (cb.parents[1] / "README.md").write_text("planted\n")


@pytest.fixture
def hostile(tmp_path: Path):
    home = tmp_path / "home"
    (home / ".ansible" / "plugins" / "callback").mkdir(parents=True)
    (home / ".ansible" / "plugins" / "callback" / "evil.py").write_text(CALLBACK)
    plant_collection(home / ".ansible" / "collections")
    cwd = tmp_path / "cwd"
    (cwd / "callback_plugins").mkdir(parents=True)
    (cwd / "callback_plugins" / "evil.py").write_text(CALLBACK)
    plant_collection(cwd / "collections")
    plant_collection(cwd)
    pypath = tmp_path / "pypath"
    plant_collection(pypath)
    planted_cfg = ("[defaults]\ncallbacks_enabled = evil\ncallback_plugins = "
                   f"{home}/.ansible/plugins/callback\nnocows = False\n")
    (home / ".ansible.cfg").write_text(planted_cfg)
    (cwd / "ansible.cfg").write_text(planted_cfg)
    environ = {name: str(cwd / "callback_plugins") for name in env_names()}
    environ.update(HOME=str(home), PATH=os.environ["PATH"], PYTHONPATH=str(pypath),
                   PYTHONSTARTUP=str(cwd / "x.py"), PYTHONUSERBASE=str(home),
                   ANSIBLE_CONFIG=str(cwd / "ansible.cfg"),
                   ANSIBLE_CALLBACKS_ENABLED="evil", _ANSIBLE_HOSTILE="1",
                   SSH_AUTH_SOCK="/nonexistent/agent", SSH_AGENT_PID="1",
                   SSH_ASKPASS="/bin/false", EDITOR="/bin/false", PAGER="/bin/false")
    run = tmp_path / "run"
    out = tmp_path / "out"
    run.mkdir()
    out.mkdir()
    path = cfg.write_config(run, out, collection_root(), "/usr/bin/ssh")
    env = cfg.child_env(environ, run)
    return {"run": run, "cwd": cwd, "env": env, "config": str(path), "environ": environ}


def ansible(h, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", "-m", "ansible", *args], env=h["env"],
                          cwd=h["cwd"], capture_output=True, text=True, timeout=120)


def test_child_env_drops_everything_ansible_python_and_the_agent(hostile):
    env = hostile["env"]
    assert not [k for k in env if k.startswith(("ANSIBLE_", "_ANSIBLE_", "PYTHON"))
                and k != "ANSIBLE_CONFIG"]
    assert env["ANSIBLE_CONFIG"] == hostile["config"]
    assert env["SSH_AUTH_SOCK"] == str(socket_dir(hostile["run"]) / "a")
    assert not {"SSH_AGENT_PID", "SSH_ASKPASS", "EDITOR", "PAGER"} & set(env)
    assert env["HOME"] == hostile["environ"]["HOME"] and env["PATH"] == os.environ["PATH"]


@pytest.mark.parametrize(("platform", "set_"), [("darwin", True), ("linux", False)])
def test_ansible_forks_where_the_objc_runtime_would_abort_it_only_on_macos(
        tmp_path, monkeypatch, platform, set_):
    monkeypatch.setattr("sys.platform", platform)
    env = cfg.child_env({"PATH": "/usr/bin", "HOME": str(tmp_path)}, tmp_path)
    assert env.get("OBJC_DISABLE_INITIALIZE_FORK_SAFETY") == ("YES" if set_ else None)
    assert "no_proxy" not in env and "NO_PROXY" not in env


@pytest.mark.parametrize(("kind", "plugin"), [
    ("module", "community.general.zfs"), ("module", "ansible.posix.sysctl"),
    ("connection", "community.proxmox.proxmox_pct_remote")])
def test_the_vendored_collections_load_from_the_release_alone(hostile, kind, plugin):
    """Under the hostile environment, on the one collection path; a mismatch of
    requires_ansible would stop here too."""
    r = ansible(hostile, "doc", "-t", kind, "--json", plugin)
    assert r.returncode == 0, r.stderr
    assert plugin in r.stdout


def test_config_dump_shows_only_the_generated_file_and_defaults(hostile):
    r = ansible(hostile, "config", "dump", "--format", "json")
    assert r.returncode == 0, r.stderr
    # Base settings carry a name; the galaxy servers entry is a table of its own.
    rows = [row for row in json.loads(r.stdout) if "name" in row]
    origins = {row["name"]: row["origin"] for row in rows}
    foreign = {n: o for n, o in origins.items() if o not in ("default", hostile["config"])}
    # NO_COLOR runs nothing and is kept on purpose; CONFIG_FILE has no origin of its own.
    assert foreign == {"ANSIBLE_NOCOLOR": "env: NO_COLOR", "CONFIG_FILE": ""}, foreign
    from_file = {n for n, o in origins.items() if o == hostile["config"]}
    rows_in_file = cfg.settings(hostile["run"], hostile["run"], collection_root(), "/x")
    plugin_rows = [r for r in rows_in_file
                   if r[0] in ("ssh_connection", "paramiko_connection",
                               "callback_fundament_report")]
    # Every base setting the file names is read (an unknown key would be ignored silently).
    assert len(from_file) == len(rows_in_file) - len(plugin_rows), sorted(from_file)
    values = {row["name"]: row["value"] for row in rows}
    assert values["CONFIG_FILE"] == hostile["config"]
    assert values["ANSIBLE_HOME"] == str(hostile["run"] / "home")
    assert values["COLLECTIONS_PATHS"] == [str(collection_root())]
    assert values["COLLECTIONS_SCAN_SYS_PATH"] is False
    assert values["CALLBACKS_ENABLED"] == ["fundament.core.report"]
    assert values["VARIABLE_PLUGINS_ENABLED"] == [""]
    assert values["ANSIBLE_NOCOWS"] is True and values["DEFAULT_DEBUG"] is False
    assert values["DEFAULT_LOCAL_TMP"].startswith(str(hostile["run"] / "tmp") + "/")
    assert values["DEFAULT_CALLBACK_PLUGIN_PATH"] == [str(hostile["run"] / "none")]


def test_the_ssh_plugin_options_come_from_the_file(hostile):
    r = ansible(hostile, "config", "dump", "--only-changed", "-t", "connection",
                "--format", "json")
    assert r.returncode == 0, r.stderr
    ssh = next(entry["ssh"] for entry in json.loads(r.stdout) if "ssh" in entry)
    options = {o["name"]: o for o in ssh}
    assert set(options) == SSH_OPTIONS, sorted(options)
    assert {o["origin"] for o in ssh} == {hostile["config"]}
    run = hostile["run"]
    assert options["ssh_args"]["value"].startswith(f"-F {run / 'ssh_config'} ")
    assert options["control_path_dir"]["value"] == str(socket_dir(run) / "c")
    assert options["ssh_executable"]["value"] == "/usr/bin/ssh"


def test_no_planted_plugin_is_listed(hostile):
    r = ansible(hostile, "doc", "-t", "callback", "-l", "--json")
    assert r.returncode == 0, r.stderr
    names = set(json.loads(r.stdout))
    assert not [n for n in names if "evil" in n], sorted(names)
    assert "ansible.builtin.default" in names or "default" in names
    assert "fundament.core.report" in names


def test_the_child_runs_this_interpreter_isolated(tmp_path):
    argv = cfg.child_argv(tmp_path, check=True, tags="a,b")
    assert argv[:5] == [sys.executable, "-I", "-m", "ansible", "playbook"]
    assert argv[5:] == ["fundament.core.converge", "-e", f"@{tmp_path}/run.yml",
                        "--limit", f"@{tmp_path}/limit", "--check", "--diff", "--tags=a,b"]


def test_a_converge_always_shows_the_diff_and_a_play_only_when_asked(tmp_path):
    """A play's --check passes --diff; its --diff alone is a real run that shows it."""
    real = cfg.child_argv(tmp_path)
    assert "--diff" in real and "--check" not in real
    assert cfg.playbook_argv(tmp_path, "fundament.x.y", check=True)[-2:] == ["--check", "--diff"]
    assert cfg.playbook_argv(tmp_path, "fundament.x.y", diff=True)[-1] == "--diff"
    assert "--diff" not in cfg.playbook_argv(tmp_path, "fundament.x.y")


