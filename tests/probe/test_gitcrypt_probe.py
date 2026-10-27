"""The git-crypt transaction probe as a program, against its local bare remote."""

import shutil
from pathlib import Path

import pytest

CASES = "abcdef"

pytestmark = pytest.mark.skipif(shutil.which("git-crypt") is None,
                                reason="git-crypt is not installed")


def test_all_six_cases_pass(run_tool, tmp_path: Path):
    r = run_tool("probe/gitcrypt.py", "--work", str(tmp_path / "work"))
    assert r.returncode == 0, r.stdout + r.stderr
    lines = [line for line in r.stdout.splitlines() if line.startswith("case ")]
    assert [line[5] for line in lines] == list(CASES)
    for line in lines:
        assert " -> PASS " in line, line


def test_wipes_the_work_directory(run_tool, tmp_path: Path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "stale").write_text("left over\n")
    r = run_tool("probe/gitcrypt.py", "--work", str(work))
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (work / "stale").exists()
