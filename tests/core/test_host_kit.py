"""The host_kit role: inputs, constants, hygiene, and its expressions rendered from inputs."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
import yaml

from fundament_host import names, selftest

INPUTS = {
    "host_kit_prefix": "path",
    "host_kit_uv_bin": "path",
    "host_kit_uv_mirror": "str",
    "host_kit_python_mirror": "str",
    "host_kit_uv_extra_args": "list",
    "host_kit_textfile_dir": "path",
    "host_kit_keep_builds": "int",
    "host_kit_require_tls_trust": "bool",
    "host_kit_uv_version": "str",
    "host_kit_uv_sha256": "dict",
    "host_kit_uv_upstream": "str",
    "host_kit_python_version": "str",
}
TRIPLES = {"x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"}
ROOT = Path(__file__).resolve().parents[2]


def test_argument_spec_names_every_input(argument_spec):
    options = argument_spec["argument_specs"]["main"]["options"]
    assert {name: spec["type"] for name, spec in options.items()} == INPUTS
    for name, spec in options.items():
        assert "default" in spec and spec["description"].strip(), name
    assert argument_spec["argument_specs"]["main"]["description"]


def test_defaults_equal_the_argument_spec(argument_spec, defaults):
    options = argument_spec["argument_specs"]["main"]["options"]
    assert defaults == {name: spec["default"] for name, spec in options.items()}


def test_role_constants_match_the_library(role_vars, tasks):
    assert role_vars["host_kit_build_env"] == names.BUILD_ENV
    assert role_vars["host_kit_metric_file"] == names.METRIC_PREFIX + "host_kit.prom"
    assert role_vars["host_kit_metric_file"] == selftest.BUILD_INFO.removesuffix("_build_info") \
        + ".prom"
    scripts = tomllib.loads((ROOT / "python" / "host" / "pyproject.toml").read_text())
    entry = next(iter(scripts["project"]["scripts"]))
    build = tasks("main", "Build the core environment")
    assert f"['{entry}', '--check']" in build["vars"]["host_kit_env_check"]
    metric = tasks("main", "Publish the build-info metric")
    assert metric["ansible.builtin.command"]["argv"][0].endswith(f"/current/venv/bin/{entry}")


def test_pins_hold_against_the_floor_and_the_lock(defaults, role):
    floor = tomllib.loads((ROOT / "python" / "host" / "pyproject.toml").read_text())
    floor = tuple(int(p) for p in floor["project"]["requires-python"].removeprefix(">=").split("."))
    pin = tuple(int(p) for p in defaults["host_kit_python_version"].split("."))
    assert len(pin) == 3 and pin >= floor
    manifest = tomllib.loads((role / "files" / "envs" / "core" / "pyproject.toml").read_text())
    assert manifest["project"]["dependencies"] == []
    assert manifest["tool"]["uv"]["package"] is False
    env_floor = manifest["project"]["requires-python"]
    assert pin >= tuple(int(p) for p in env_floor.removeprefix(">=").split("."))
    lock = (role / "files" / "envs" / "core" / "uv.lock").read_text()
    assert f'requires-python = "{env_floor}"' in lock
    assert lock.count("[[package]]") == 1
    assert set(defaults["host_kit_uv_sha256"]) == TRIPLES
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest)
               for digest in defaults["host_kit_uv_sha256"].values())
    assert re.fullmatch(r"\d+\.\d+\.\d+", defaults["host_kit_uv_version"])
    assert defaults["host_kit_uv_upstream"] == "https://github.com/astral-sh/uv/releases/download"
    assert defaults["host_kit_keep_builds"] >= 1


def test_core_lock_is_current(role):
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    env = {**os.environ}
    env.setdefault("UV_CACHE_DIR", str(ROOT / ".cache" / "uv"))
    result = subprocess.run([uv, "lock", "--check", "--project",
                             str(role / "files" / "envs" / "core")],
                            capture_output=True, text=True, env=env)
    assert result.returncode == 0, result.stderr


def test_role_reads_no_hostvars_groups_or_model(role):
    for path in (role / "tasks").glob("*.yml"):
        text = path.read_text()
        for forbidden in ("hostvars", "groups[", "groups.", "inventory_hostname", "lookup('vars'",
                          "delegate_to: ", "play_hosts"):
            assert forbidden not in text, (path, forbidden)


def _files(*entries):
    return [{"path": path, "checksum": digest, "mtime": mtime}
            for path, digest, mtime in entries]


def test_prune_keeps_the_live_build_and_the_newest_predecessors(tasks, render):
    task = tasks("env", "Prune builds")
    live = "/opt/fundament/builds/live"
    builds = _files((live, "", 50), ("/opt/fundament/builds/old", "", 10),
                    ("/opt/fundament/builds/newer", "", 20),
                    ("/opt/fundament/builds/broken", "", 40))
    complete = _files(("/opt/fundament/builds/live/done", "", 50),
                      ("/opt/fundament/builds/old/done", "", 10),
                      ("/opt/fundament/builds/newer/done", "", 20))
    variables = {"host_kit_env_build": live, "host_kit_keep_builds": 2,
                 "host_kit_env_builds": {"files": builds},
                 "host_kit_env_complete": {"files": complete}}
    for name, expression in task["vars"].items():
        variables[name] = render(expression, **variables)
    assert variables["host_kit_env_incomplete"] == ["/opt/fundament/builds/broken"]
    assert variables["host_kit_env_predecessors"] == ["/opt/fundament/builds/newer",
                                                      "/opt/fundament/builds/old"]
    assert render(task["loop"], **variables) == ["/opt/fundament/builds/broken",
                                                 "/opt/fundament/builds/old"]
    assert render(task["loop"], **{**variables, "host_kit_keep_builds": 1}) == [
        "/opt/fundament/builds/broken", "/opt/fundament/builds/newer",
        "/opt/fundament/builds/old"]
    assert render(task["loop"], **{**variables, "host_kit_keep_builds": 3}) == [
        "/opt/fundament/builds/broken"]


def test_role_in_check_mode_builds_nothing(tmp_path, can_bind, collection):
    """kit.md 5: the real role in check mode on a host without the build."""
    if not can_bind:
        pytest.skip("ansible-playbook needs a local port for its RPC manager; the sandbox "
                    "refuses binding")
    wheels = collection / "roles" / "host_kit" / "files" / "wheels"
    if not list(wheels.glob("*.whl")):
        pytest.skip("no wheel built; run `make wheels`")
    prefix = tmp_path / "prefix"
    play = tmp_path / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "vars": {"ansible_facts": {"system": "Linux", "architecture": "x86_64"}},
        "roles": [{"role": "fundament.linux.host_kit",
                   "host_kit_prefix": str(prefix),
                   "host_kit_uv_bin": str(tmp_path / "uv"),
                   "host_kit_textfile_dir": str(tmp_path / "textfile")}],
    }]))
    env = {**os.environ, "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections"),
           "ANSIBLE_STDOUT_CALLBACK": "minimal", "ANSIBLE_NOCOLOR": "1"}
    playbook = Path(sys.executable).parent / "ansible-playbook"
    result = subprocess.run([str(playbook), "--check", "-i", "localhost,", str(play)],
                            capture_output=True, text=True, env=env, cwd=ROOT)
    assert result.returncode == 0, result.stdout + result.stderr
    assert not prefix.exists() and not (tmp_path / "uv").exists()
    assert not (tmp_path / "textfile").exists()


