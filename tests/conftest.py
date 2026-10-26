"""Shared fixtures: the tools are run as programs, never imported."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"


def run_tool(name: str, *args: str, stdin: str = "", env: dict | None = None,
             cwd: Path | None = None) -> subprocess.CompletedProcess:
    full = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", **(env or {})}
    return subprocess.run([sys.executable, str(TOOLS / name), *args], input=stdin,
                          capture_output=True, text=True, env=full,
                          cwd=str(cwd or ROOT), check=False)


def hook_payload(**tool_input) -> str:
    return json.dumps({"tool_input": tool_input, "cwd": str(ROOT)})


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True,
                          text=True, check=True).stdout.strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repository on main with one commit and one linked worktree."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "test@example.org")
    git(root, "config", "user.name", "Test")
    (root / "README.md").write_text("fixture\n")
    git(root, "add", "README.md")
    git(root, "commit", "-q", "-m", "fixture")
    wt = root / ".claude" / "worktrees" / "task"
    git(root, "worktree", "add", "-q", str(wt), "-b", "agent/task", "main")
    return root
