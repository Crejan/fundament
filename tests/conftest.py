"""Fixtures of the tool tests (the tools are run as programs, never imported), and the
generated files every test session needs first."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
FIXTURES = ROOT / "tests" / "model" / "fixtures"


def pytest_sessionstart(session) -> None:
    """The fixture sites' `catalogue/roles.yml` is untracked and generated: build it from
    the fixture roles as `make catalogue/roles` does, so a bare `pytest` on a fresh
    checkout loads them. Unchanged content is not rewritten."""
    from fundament_model.rolespecs import collect, render

    text = render(collect(FIXTURES / "roles"))
    for catalogue in sorted((FIXTURES / "sites").glob("*/catalogue")):
        out = catalogue / "roles.yml"
        if not out.is_file() or out.read_text() != text:
            out.write_text(text)


def _run_tool(name: str, *args: str, stdin: str = "", env: dict | None = None,
              cwd: Path | None = None) -> subprocess.CompletedProcess:
    full = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    return subprocess.run([sys.executable, str(TOOLS / name), *args], input=stdin,
                          capture_output=True, text=True, env=full,
                          cwd=str(cwd or ROOT), check=False)


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True,
                          text=True, check=True).stdout.strip()


@pytest.fixture
def root() -> Path:
    return ROOT


@pytest.fixture
def run_tool():
    return _run_tool


@pytest.fixture
def git():
    return _git


@pytest.fixture
def hook_payload():
    def make(**tool_input) -> str:
        return json.dumps({"tool_input": tool_input, "cwd": str(ROOT)})
    return make


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository on main with one commit, a develop branch and one linked
    worktree on agent/task (from develop)."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.org")
    _git(root, "config", "user.name", "Test")
    (root / "README.md").write_text("fixture\n")
    (root / "Makefile").write_text("check:\n\t@true\n")
    _git(root, "add", "README.md", "Makefile")
    _git(root, "commit", "-q", "-m", "fixture")
    _git(root, "branch", "develop", "main")
    wt = root / ".claude" / "worktrees" / "task"
    _git(root, "worktree", "add", "-q", str(wt), "-b", "agent/task", "develop")
    return root
