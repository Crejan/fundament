"""Fixtures of the tool tests (the tools are run as programs, never imported)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
FIXTURES = ROOT / "tests" / "model" / "fixtures"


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
def repo(tmp_path: Path) -> Path:
    """A repository with one commit on main, the root checkout on agent/main
    and one linked worktree on agent/task (from agent/main)."""
    root = tmp_path / "repo"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    _git(root, "config", "user.email", "test@example.org")
    _git(root, "config", "user.name", "Test")
    (root / "README.md").write_text("fixture\n")
    (root / "Makefile").write_text("check:\n\t@true\n")
    _git(root, "add", "README.md", "Makefile")
    _git(root, "commit", "-q", "-m", "fixture")
    _git(root, "switch", "-q", "-c", "agent/main")
    wt = root / ".claude" / "worktrees" / "task"
    _git(root, "worktree", "add", "-q", str(wt), "-b", "agent/task", "agent/main")
    return root


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(item, call):
    """A captured section with a lone surrogate (a test feeds one to a program that logs it)
    cannot cross to the xdist controller, whose channel encodes UTF-8 strictly: the worker
    died on it. Escaped, the section still says what was logged."""
    report = yield
    report.sections = [(title, text.encode("utf-8", "backslashreplace").decode("utf-8"))
                       for title, text in report.sections]
    return report
