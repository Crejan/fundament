"""The host_kit role: inputs, constants, hygiene, and its expressions rendered from inputs."""

from __future__ import annotations

import base64
import hashlib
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
}
TRIPLES = {"x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"}
ROOT = Path(__file__).resolve().parents[2]


def _role_files(role: Path):
    for path in sorted(role.rglob("*")):
        # The plugin tests import the collection's Python; outside make that writes bytecode
        # here, which is no file of the role and not text.
        if path.is_file() and "wheels" not in path.parts and "__pycache__" not in path.parts:
            yield path


def test_argument_spec_names_every_input(argument_spec):
    options = argument_spec["argument_specs"]["main"]["options"]
    assert {name: spec["type"] for name, spec in options.items()} == INPUTS
    for name, spec in options.items():
        assert "default" in spec and spec["description"].strip(), name
    assert argument_spec["argument_specs"]["main"]["description"]


def test_defaults_equal_the_argument_spec(argument_spec, defaults):
    options = argument_spec["argument_specs"]["main"]["options"]
    assert defaults == {name: spec["default"] for name, spec in options.items()}


def test_ansible_validator_accepts_the_defaults(argument_spec, defaults):
    from ansible.module_utils.common.arg_spec import ArgumentSpecValidator

    options = argument_spec["argument_specs"]["main"]["options"]
    result = ArgumentSpecValidator(options).validate(defaults)
    assert result.error_messages == []
    assert result.validated_parameters["host_kit_keep_builds"] == 2
    assert ArgumentSpecValidator(options).validate({**defaults, "host_kit_keep_builds": "x"}) \
        .error_messages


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


def test_pins_hold_against_the_floor_and_the_lock(defaults, role_vars, role):
    floor = tomllib.loads((ROOT / "python" / "host" / "pyproject.toml").read_text())
    floor = tuple(int(p) for p in floor["project"]["requires-python"].removeprefix(">=").split("."))
    pin = tuple(int(p) for p in role_vars["host_kit_python_version"].split("."))
    assert len(pin) == 3 and pin >= floor
    manifest = tomllib.loads((role / "files" / "envs" / "core" / "pyproject.toml").read_text())
    assert manifest["project"]["dependencies"] == []
    assert manifest["tool"]["uv"]["package"] is False
    env_floor = manifest["project"]["requires-python"]
    assert pin >= tuple(int(p) for p in env_floor.removeprefix(">=").split("."))
    lock = (role / "files" / "envs" / "core" / "uv.lock").read_text()
    assert f'requires-python = "{env_floor}"' in lock
    assert lock.count("[[package]]") == 1
    assert set(role_vars["host_kit_uv_sha256"]) == TRIPLES
    assert all(re.fullmatch(r"[0-9a-f]{64}", digest)
               for digest in role_vars["host_kit_uv_sha256"].values())
    assert re.fullmatch(r"\d+\.\d+\.\d+", role_vars["host_kit_uv_version"])
    assert role_vars["host_kit_uv_upstream"] == "https://github.com/astral-sh/uv/releases/download"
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


def test_every_role_file_is_yaml_or_the_manifest(role):
    for path in _role_files(role):
        if path.suffix == ".yml":
            yaml.safe_load(path.read_text())
        else:
            assert path.name in ("pyproject.toml", "uv.lock"), path


def test_nothing_resolves_at_run_time_and_no_shell(collection):
    for path in _role_files(collection):
        text = path.read_text()
        assert "uv run" not in text, path
        # A unit runs a built entry point, never a resolver.
        for line in text.splitlines():
            if line.startswith("ExecStart="):
                assert not re.search(r"\buvx?\b", line), (path, line)
        assert "ansible.builtin.shell" not in text and "shell:" not in text, path
        for line in text.splitlines():
            if "'pip'" in line:
                assert "'--no-deps'" in line and "'--no-index'" in line, line


def test_no_file_carries_an_interpreter_path(collection):
    for path in _role_files(collection):
        text = path.read_text()
        assert not re.search(r"^#!", text, re.MULTILINE), path
        assert not re.search(r"(/opt|/usr)[\w./-]*/bin/python", text), path


def test_role_reads_no_hostvars_groups_or_model(role):
    for path in (role / "tasks").glob("*.yml"):
        text = path.read_text()
        for forbidden in ("hostvars", "groups[", "groups.", "inventory_hostname", "lookup('vars'",
                          "delegate_to: ", "play_hosts"):
            assert forbidden not in text, (path, forbidden)


def test_role_has_no_dependencies(role):
    meta = yaml.safe_load((role / "meta" / "main.yml").read_text())
    assert meta["dependencies"] == []


def _files(*entries):
    return [{"path": path, "checksum": digest, "mtime": mtime}
            for path, digest, mtime in entries]


def test_build_id_renders_from_inputs_only(tasks, render):
    task = tasks("env", "Name the")
    variables = {
        "host_kit_root": "/opt/fundament",
        "host_kit_env_name": "core",
        "host_kit_python_version": "3.14.9",
        "host_kit_uv_version": "0.13.5",
        "host_kit_env_manifest_files": {"files": _files(
            ("/one/files/envs/core/uv.lock", "aa", 1), ("/one/files/envs/core/pyproject.toml",
                                                        "bb", 1))},
        "host_kit_env_wheel_files": {"files": _files(("/one/files/wheels/x-1.whl", "cc", 1))},
    }
    entries = render(task["vars"]["host_kit_env_entries"], **variables)
    assert entries == ["uv.lock:aa", "pyproject.toml:bb", "wheels/x-1.whl:cc"]
    build_id = render(task["ansible.builtin.set_fact"]["host_kit_env_build_id"],
                      host_kit_env_entries=entries, **variables)
    expected = hashlib.sha1(
        b"pyproject.toml:bb|uv.lock:aa|wheels/x-1.whl:cc|3.14.9|0.13.5").hexdigest()
    assert build_id == expected
    assert render(task["ansible.builtin.set_fact"]["host_kit_env_root"], **variables) \
        == "/opt/fundament"
    assert render(task["ansible.builtin.set_fact"]["host_kit_env_root"],
                  **{**variables, "host_kit_env_name": "booking"}) == "/opt/fundament/envs/booking"
    moved = {**variables, "host_kit_env_wheel_files": {"files": _files(
        ("/two/files/wheels/x-1.whl", "cc", 9))}}
    assert render(task["vars"]["host_kit_env_entries"], **moved) == entries
    renamed = {**variables, "host_kit_env_wheel_files": {"files": _files(
        ("/one/files/wheels/x-2.whl", "cc", 1))}}
    assert render(task["vars"]["host_kit_env_entries"], **renamed) != entries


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


def test_prefix_is_normalised_once_and_read_nowhere_else(tasks, render, role):
    task = tasks("main", "Normalise the prefix")
    expression = task["ansible.builtin.set_fact"]["host_kit_root"]
    for given in ("/opt/fundament", "/opt/fundament/", "/opt/fundament//"):
        assert render(expression, host_kit_prefix=given) == "/opt/fundament"
    for path in (role / "tasks").glob("*.yml"):
        text = path.read_text()
        # main.yml: the derivation, and the fail message naming the input and its value.
        uses = text.count("host_kit_prefix")
        assert uses == (3 if path.name == "main.yml" else 0), path
    task = tasks("main", "Refuse inputs")
    guard = task["ansible.builtin.assert"]["that"]
    ok = {**task["vars"], **GOOD}
    for given in ("/opt/fundament", "/opt/fundament/", "/opt/fundament//", "/a", "/opt/f.d/x"):
        root = render(expression, host_kit_prefix=given)
        assert _conditional(guard, **ok, host_kit_root=root, host_kit_keep_builds=1), given
    for given in BAD_PATHS + ("/opt/fundament\n",):  # a folded YAML scalar ends in a newline
        root = render(expression, host_kit_prefix=given)
        if root:
            assert not _conditional(guard, **ok, host_kit_root=root, host_kit_keep_builds=1), \
                given
    assert _conditional(guard, **ok, host_kit_root="/opt/.hidden", host_kit_keep_builds=1)
    assert not _conditional(guard, **ok, host_kit_root="/opt/fundament", host_kit_keep_builds=0)


GOOD = {"host_kit_uv_bin": "/usr/local/bin/uv", "host_kit_textfile_dir": "/var/lib/t",
        "host_kit_uv_extra_args": ["--index-url=https://mirror.example.org/simple"]}
# Review of fixes 3, S1: each is refused at load (path type) and by the role's guard.
BAD_PATHS = ("-c", "-a", "-l", "uv", "bin/uv", "/opt//fundament", "/opt/./fundament",
             "/opt/fundament/..", "opt/fundament", "./x", "/", "", "/opt/fundament/.", "/..",
             "/opt/.hidden/..", "/usr/bin/u v", "/usr/bin/uv;id", "/usr/bin/$x")


@pytest.mark.parametrize("option", ["host_kit_uv_bin", "host_kit_textfile_dir"])
@pytest.mark.parametrize("value", BAD_PATHS)
def test_s1_the_guard_refuses_a_path_that_is_not_canonical(tasks, option, value):
    task = tasks("main", "Refuse inputs")
    variables = {**task["vars"], **GOOD, "host_kit_root": "/opt/fundament",
                 "host_kit_keep_builds": 1, option: value}
    assert not _conditional(task["ansible.builtin.assert"]["that"], **variables), value


@pytest.mark.parametrize("args", [["a b"], ["--x\n"], [""], ["\t"]])
def test_s1_the_guard_refuses_extra_args_that_are_not_one_word(tasks, args):
    task = tasks("main", "Refuse inputs")
    variables = {**task["vars"], **GOOD, "host_kit_root": "/opt/fundament",
                 "host_kit_keep_builds": 1, "host_kit_uv_extra_args": args}
    assert not _conditional(task["ansible.builtin.assert"]["that"], **variables), args


@pytest.mark.parametrize("value", BAD_PATHS)
def test_s1_a_non_canonical_path_param_is_refused_at_load(tmp_path, value):
    from fundament_model import ModelError, load_site

    site = tmp_path / "example"
    shutil.copytree(ROOT / "tests" / "model" / "fixtures" / "sites" / "example", site)
    profiles = site / "catalogue" / "profiles.yml"
    data = yaml.safe_load(profiles.read_text())
    data["classes"].setdefault("managed", {}).setdefault("params", {})[
        "fundament.linux.host_kit.host_kit_uv_bin"] = value
    profiles.write_text(yaml.safe_dump(data))
    with pytest.raises(ModelError, match="host_kit_uv_bin: .* is not a path \\(not a canonical "
                                         "absolute path"):
        load_site(site)


def test_trailing_slash_prefix_prunes_nothing_live(tasks, render):
    """kit.md 5, prune by name: with the normalised root, the live paths match find's."""
    normalise = tasks("main", "Normalise the prefix")["ansible.builtin.set_fact"]
    root = render(normalise["host_kit_root"], host_kit_prefix="/opt/fundament/")
    leftovers = _files((root + "/uv-0.13.5", "", 1), (root + "/uv-0.13.5.tar.gz", "", 1))
    assert render(tasks("main", "Remove superseded uv")["loop"], host_kit_root=root,
                  host_kit_uv_version="0.13.5", host_kit_uv_leftovers={"files": leftovers}) == []
    env_root = render(tasks("env", "Name the")["ansible.builtin.set_fact"]["host_kit_env_root"],
                      host_kit_root=root, host_kit_env_name="core")
    build = render(tasks("env", "Compute the build directory")["ansible.builtin.set_fact"]
                   ["host_kit_env_build"], host_kit_env_root=env_root, host_kit_env_build_id="live")
    assert build == "/opt/fundament/builds/live"
    prune = tasks("env", "Prune builds")
    variables = {"host_kit_env_build": build, "host_kit_keep_builds": 1,
                 "host_kit_env_builds": {"files": _files((build, "", 5))},
                 "host_kit_env_complete": {"files": _files((build + "/done", "", 5))}}
    for name, expression in prune["vars"].items():
        variables[name] = render(expression, **variables)
    assert render(prune["loop"], **variables) == []


def test_uv_leftovers_are_pruned_by_exact_name(tasks, render):
    task = tasks("main", "Remove superseded uv")
    leftovers = _files(("/opt/fundament/uv-0.13.5", "", 1), ("/opt/fundament/uv-0.13.5.tar.gz",
                                                             "", 1),
                       ("/opt/fundament/uv-0.13.50", "", 1), ("/opt/fundament/uv-0.1305", "", 1),
                       ("/opt/fundament/uv-0.12.9.tar.gz", "", 1))
    removed = render(task["loop"], host_kit_root="/opt/fundament", host_kit_uv_version="0.13.5",
                     host_kit_uv_leftovers={"files": leftovers})
    assert removed == ["/opt/fundament/uv-0.13.50", "/opt/fundament/uv-0.1305",
                       "/opt/fundament/uv-0.12.9.tar.gz"]


def _conditional(conditions, **variables) -> bool:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    templar = Templar(loader=DataLoader(), variables=variables)
    return all(templar.evaluate_conditional(cond) for cond in conditions)


def test_uv_install_runs_only_when_the_probe_differs(tasks):
    task = tasks("main", "Install the pinned uv")
    base = {"ansible_check_mode": False, "host_kit_uv_version": "0.13.5"}
    assert not _conditional(task["when"], host_kit_uv_probe={"rc": 0, "stdout":
                                                             "uv 0.13.5 (abc 2026-10-21)"},
                            **base)
    assert _conditional(task["when"], host_kit_uv_probe={"rc": 0, "stdout": "uv 0.13.4 (x)"},
                        **base)
    assert _conditional(task["when"], host_kit_uv_probe={"rc": 127, "stdout": ""}, **base)
    assert not _conditional(task["when"], host_kit_uv_probe={"rc": 127, "stdout": ""},
                            **{**base, "ansible_check_mode": True})


def test_restart_stale_compares_the_process_environment(tasks, role_vars):
    task = tasks("restart_stale", "Restart")
    live = "abc123"

    def environ(*entries):
        return {"content": base64.b64encode("\x00".join(entries).encode() + b"\x00").decode()}

    common = {"host_kit_build": live, **role_vars, "host_kit_unit_pid": {"stdout": "42\n"}}
    assert not _conditional(task["when"], host_kit_unit_environ=environ(
        "PATH=/usr/bin", f"{names.BUILD_ENV}={live}"), **common)
    assert _conditional(task["when"], host_kit_unit_environ=environ(
        "PATH=/usr/bin", f"{names.BUILD_ENV}=old"), **common)
    assert _conditional(task["when"], host_kit_unit_environ=environ(
        f"X{names.BUILD_ENV}={live}", f"{names.BUILD_ENV}={live}x"), **common)
    assert _conditional(task["when"], host_kit_unit_environ=environ("PATH=/usr/bin"), **common)
    assert not _conditional(task["when"], host_kit_unit_environ={}, **common)
    assert not _conditional(task["when"], host_kit_unit_environ=environ("PATH=/x"),
                            **{**common, "host_kit_unit_pid": {"stdout": "0\n"}})


def test_the_sync_environment_is_a_literal_mapping_and_the_mirror_an_argument(tasks, render):
    """Decision 58: literal names in environment:, so no name is conditional; the mirror
    rides on the sync's argv only when set."""
    for name in ("Sync the", "Install the wheels"):
        env = tasks("env", name)["environment"]
        assert list(env) == ["UV_PROJECT_ENVIRONMENT", "UV_CACHE_DIR", "UV_PYTHON_INSTALL_DIR",
                             "UV_PYTHON_PREFERENCE", "UV_PYTHON_DOWNLOADS", "UV_NO_PROGRESS"]
        assert {k: render(v, host_kit_root="/opt/fundament",
                          host_kit_env_venv="/opt/fundament/builds/abc/venv")
                for k, v in env.items()} == {
            "UV_PROJECT_ENVIRONMENT": "/opt/fundament/builds/abc/venv",
            "UV_CACHE_DIR": "/opt/fundament/cache",
            "UV_PYTHON_INSTALL_DIR": "/opt/fundament/python",
            "UV_PYTHON_PREFERENCE": "only-managed", "UV_PYTHON_DOWNLOADS": "automatic",
            "UV_NO_PROGRESS": "1"}
    sync = tasks("env", "Sync the")
    common = dict(host_kit_uv_bin="/usr/local/bin/uv", host_kit_python_version="3.14.9",
                  host_kit_env_build="/opt/fundament/builds/b", host_kit_uv_extra_args=[])
    argv = render(sync["ansible.builtin.command"]["argv"], host_kit_python_mirror="", **common)
    assert "--python-install-mirror" not in argv
    argv = render(sync["ansible.builtin.command"]["argv"],
                  host_kit_python_mirror="https://mirror.example.org/python", **common)
    assert argv[-2:] == ["--python-install-mirror", "https://mirror.example.org/python"]


def test_sync_and_install_argv_render(tasks, render):
    sync = tasks("env", "Sync the")
    argv = render(sync["ansible.builtin.command"]["argv"], host_kit_uv_bin="/usr/local/bin/uv",
                  host_kit_python_version="3.14.9", host_kit_env_build="/opt/fundament/builds/b",
                  host_kit_uv_extra_args=["--index-url", "https://pypi.example.org/simple"],
                  host_kit_python_mirror="")
    assert argv == ["sh", "-c", 'umask 022 && exec "$0" "$@"', "/usr/local/bin/uv", "sync",
                    "--locked", "--no-dev", "--python", "3.14.9", "--project",
                    "/opt/fundament/builds/b", "--index-url", "https://pypi.example.org/simple"]
    install = tasks("env", "Install the wheels")
    argv = render(install["ansible.builtin.command"]["argv"], host_kit_uv_bin="/usr/local/bin/uv",
                  host_kit_env_build="/opt/fundament/builds/b",
                  host_kit_env_venv="/opt/fundament/builds/b/venv",
                  host_kit_env_wheel_files={"files": _files(("/c/wheels/a.whl", "", 1),
                                                            ("/c/wheels/b.whl", "", 1))})
    assert argv == ["sh", "-c", 'umask 022 && exec "$0" "$@"', "/usr/local/bin/uv", "pip",
                    "install", "--no-deps", "--no-index", "--python",
                    "/opt/fundament/builds/b/venv/bin/python",
                    "/opt/fundament/builds/b/wheels/a.whl", "/opt/fundament/builds/b/wheels/b.whl"]
    prove = tasks("env", "Prove the")
    argv = render(prove["ansible.builtin.command"]["argv"],
                  host_kit_env_venv="/opt/fundament/builds/b/venv",
                  host_kit_env_check=["fundament-host-selftest", "--check", "--require-tls-trust"])
    assert argv == ["/opt/fundament/builds/b/venv/bin/fundament-host-selftest", "--check",
                    "--require-tls-trust"]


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


PINS = ("host_kit_uv_version", "host_kit_uv_sha256", "host_kit_uv_upstream",
        "host_kit_python_version")


def test_the_release_pins_are_role_vars_a_site_cannot_set(argument_spec, defaults, role_vars):
    """Decision 48, ruling 1: the pins build paths, the URL and the build id; role vars
    outrank host vars and the catalogue offers no such option."""
    from importlib.resources import files

    options = argument_spec["argument_specs"]["main"]["options"]
    roles = yaml.safe_load(files("fundament_model").joinpath("catalogue/roles.yml").read_text())
    params = roles["fundament.linux.host_kit"]["params"]
    for pin in PINS:
        assert pin in role_vars and pin not in defaults and pin not in options, pin
        assert pin not in params, pin
    assert "host_kit_uv_url" not in params and "host_kit_uv_url" not in defaults
    assert params["host_kit_uv_mirror"]["type"] == "url"
    assert params["host_kit_python_mirror"]["type"] == "url"


@pytest.mark.parametrize(("mirror", "url"), [
    ("", "https://github.com/astral-sh/uv/releases/download/0.13.5/"
         "uv-x86_64-unknown-linux-gnu.tar.gz"),
    ("https://mirror.example.org/uv", "https://mirror.example.org/uv/0.13.5/"
                                       "uv-x86_64-unknown-linux-gnu.tar.gz"),
])
def test_the_uv_url_is_concatenated_without_substitution(tasks, render, role_vars, mirror, url):
    task = tasks("main", "Install the pinned uv")["block"][1]
    assert task["name"] == "Download the uv release tarball"
    expression = task["ansible.builtin.get_url"]["url"]
    assert ".format" not in expression and "replace" not in expression
    assert render(expression, **role_vars, host_kit_uv_mirror=mirror,
                  host_kit_triple="x86_64-unknown-linux-gnu") == url
