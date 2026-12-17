"""The environment a target syncs holds the workspace's members at the tree's version."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "sync_env.py"

ROOT_PYPROJECT = """\
[project]
name = "root"
version = "{version}"
requires-python = ">=3.12"
dependencies = ["member"]
[tool.uv.workspace]
members = ["python/*"]
[tool.uv.sources]
member = {{ workspace = true }}
"""

MEMBER_PYPROJECT = """\
[project]
name = "member"
dynamic = ["version"]
requires-python = ">=3.12"
[build-system]
requires = ["hatchling>=1.25"]
build-backend = "hatchling.build"
[tool.hatch.version]
path = "../../pyproject.toml"
[tool.hatch.build.targets.wheel]
packages = ["src/member"]
"""


def run(tree: Path, *command: str) -> str:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    done = subprocess.run(command, cwd=tree, env=env, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout


def installed(tree: Path) -> str:
    listed = json.loads(run(tree, "uv", "pip", "list", "--editable", "--format", "json"))
    return {p["name"]: p["version"] for p in listed}["member"]


def test_a_tree_synced_before_a_version_change_is_installed_at_the_trees_version(tmp_path):
    """A real uv workspace, offline: the member's version is dynamic, as the product's are, and
    a plain `uv sync` keeps the old one installed."""
    tree = tmp_path / "tree"
    (tree / "tools").mkdir(parents=True)
    (tree / "python" / "member" / "src" / "member").mkdir(parents=True)
    shutil.copy(TOOL, tree / "tools" / "sync_env.py")
    (tree / "python" / "member" / "pyproject.toml").write_text(MEMBER_PYPROJECT)
    (tree / "python" / "member" / "src" / "member" / "__init__.py").touch()
    sync = [sys.executable, "tools/sync_env.py", "--offline", "--locked"]

    (tree / "pyproject.toml").write_text(ROOT_PYPROJECT.format(version="0.1.0"))
    run(tree, "uv", "lock", "--offline")
    run(tree, *sync)
    assert installed(tree) == "0.1.0"

    (tree / "pyproject.toml").write_text(ROOT_PYPROJECT.format(version="0.2.0"))
    run(tree, "uv", "lock", "--offline")
    run(tree, "uv", "sync", "--offline", "--locked")
    assert installed(tree) == "0.1.0", "a plain uv sync now refreshes it: drop sync_env"
    run(tree, *sync)
    assert installed(tree) == "0.2.0"
