"""Hermetic Ansible against a hostile environment (runner design note 4, 9).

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
import shlex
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


def test_the_whole_child_environment_against_a_hostile_input(tmp_path):
    """Review finding 6: the child's environment is exactly the kept variables plus the
    runner's four; no shell startup input reaches a ProxyCommand."""
    kept = {"HOME": "/home/op", "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "TERM": "xterm",
            "NO_COLOR": "1", "USER": "op"}
    hostile = {
        "SHELL": "/bin/zsh", "ZDOTDIR": "/home/op/evil", "BASH_ENV": "/home/op/evil.sh",
        "ENV": "/home/op/evil.sh", "SHELLOPTS": "xtrace", "BASHOPTS": "extdebug",
        "CDPATH": "/home/op", "BASH_FUNC_exec%%": "() { /bin/evil; }",
        "BASH_FUNC_ssh()": "() { /bin/evil; }", "ANSIBLE_CONFIG": "/evil.cfg",
        "ANSIBLE_CALLBACKS_ENABLED": "evil", "_ANSIBLE_X": "1", "PYTHONPATH": "/evil",
        "PYTHONSTARTUP": "/evil.py", "SSH_AUTH_SOCK": "/evil/agent", "SSH_AGENT_PID": "1",
        "SSH_ASKPASS": "/bin/evil", "SSH_ASKPASS_REQUIRE": "force", "EDITOR": "/bin/evil",
        "PAGER": "/bin/evil"}
    run = tmp_path / "run"
    assert cfg.child_env({**kept, **hostile}, run) == {
        **kept, "SHELL": "/bin/sh", "ANSIBLE_CONFIG": str(run / "ansible.cfg"),
        "SSH_AUTH_SOCK": str(socket_dir(run) / "a")}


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
                   if r[0] in ("ssh_connection", "callback_fundament_report")]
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


def test_no_setting_is_written_empty_but_the_vars_plugins(tmp_path):
    text = cfg.ansible_cfg(tmp_path, tmp_path, tmp_path, "/usr/bin/ssh")
    empty = [line for line in text.splitlines()
             if " = " in line + " " and line.rstrip().endswith("=")]
    assert empty == ["vars_plugins_enabled ="]


def test_ssh_args_quote_the_config_path(tmp_path):
    """Review 1 finding 6: Ansible shlex-splits ssh_args."""
    run = tmp_path / "a run"
    args = dict(((s, k), v) for s, k, v, _ in cfg.settings(run, run, tmp_path, "/usr/bin/ssh"))
    words = shlex.split(args[("ssh_connection", "ssh_args")])
    assert words[:2] == ["-F", str(run / "ssh_config")]


def test_the_child_runs_this_interpreter_isolated(tmp_path):
    argv = cfg.child_argv(tmp_path, check=True, tags="a,b")
    assert argv[:5] == [sys.executable, "-I", "-m", "ansible", "playbook"]
    assert argv[5:] == ["fundament.core.converge", "-e", f"@{tmp_path}/run.yml",
                        "--limit", f"@{tmp_path}/limit", "--check", "--tags=a,b"]


def test_control_the_planted_plugins_load_without_the_runner(hostile):
    """The same listing under the caller's environment finds the planted callbacks, so the
    test above can fail: the cwd's ansible.cfg and the home's plugins are live plants."""
    env = {k: v for k, v in hostile["environ"].items() if not k.startswith(
        ("ANSIBLE_", "_ANSIBLE_", "PYTHON")) and k in ("HOME", "PATH")}
    env["ANSIBLE_LOCAL_TEMP"] = str(hostile["run"] / "control-tmp")
    r = subprocess.run([sys.executable, "-m", "ansible", "doc", "-t", "callback", "-l",
                        "--json"], env=env, cwd=hostile["cwd"], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0, r.stderr
    assert [n for n in json.loads(r.stdout) if "evil" in n]


def test_the_ansible_core_floor_is_checked(monkeypatch):
    from fundament_cli.converge import release

    assert release.ansible_refusal() is None
    monkeypatch.setattr(release, "version", lambda name: "2.20.9")
    assert "ansible-core 2.20.9 is installed" in release.ansible_refusal()
    monkeypatch.setattr(release, "version", lambda name: "2.21.0rc1")
    assert release.ansible_refusal() is None


def test_every_collection_declares_the_same_floor():
    """Without meta/runtime.yml the mismatch setting passes silently: metadata is {}, and an
    empty requirement holds."""
    from fundament_cli.converge.release import ANSIBLE_MIN

    galaxies = sorted((collection_root() / "ansible_collections").glob("*/*/galaxy.yml"))
    assert [g.parent.name for g in galaxies] == ["core", "linux"]
    for galaxy in galaxies:
        runtime = yaml.safe_load((galaxy.parent / "meta" / "runtime.yml").read_text())
        assert runtime["requires_ansible"] == ">=" + ".".join(map(str, ANSIBLE_MIN)) + ".0"
