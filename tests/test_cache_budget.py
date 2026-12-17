"""A check's runs do not pile up in the checkout's .cache/."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

TOOL = Path(__file__).resolve().parents[1] / "tools" / "cache_budget.py"
PAD = 2 * 1024 * 1024


def _wheel(directory: Path, seed: int) -> Path:
    """A stand-in for the CLI wheel: the product's package name, bytes that do not compress."""
    directory.mkdir(parents=True)
    path = directory / "fundament_cli-0.0.0-py3-none-any.whl"
    info = "fundament_cli-0.0.0.dist-info"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("fundament_cli/__init__.py", "")
        archive.writestr("fundament_cli/pad.bin", os.urandom(PAD) + bytes([seed]))
        archive.writestr(f"{info}/METADATA", "Metadata-Version: 2.1\nName: fundament-cli\n"
                         "Version: 0.0.0\n")
        archive.writestr(f"{info}/WHEEL", "Wheel-Version: 1.0\nGenerator: test\n"
                         "Root-Is-Purelib: true\nTag: py3-none-any\n")
        archive.writestr(f"{info}/RECORD", "")
    return path


def _size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def test_a_landing_check_leaves_no_more_behind_than_its_last_run(tmp_path):
    """The workload is what filled the guest: an install of a built wheel from a copy of dist/
    under a path that differs per run. Each run's end leaves the cache no larger than the run
    before did."""
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    root = tmp_path / "checkout"
    member = root / "python" / "cli"
    member.mkdir(parents=True)
    (member / "pyproject.toml").write_text('[project]\nname = "fundament-cli"\n')
    env = {**os.environ, "UV_CACHE_DIR": str(root / ".cache" / "uv")}
    after = []
    for run in range(3):
        wheel = _wheel(tmp_path / f"run{run}" / "dist", run)
        done = subprocess.run([uv, "pip", "install", "--no-deps", "--target",
                               str(tmp_path / f"run{run}" / "site"), str(wheel)],
                              env=env, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        end = subprocess.run([sys.executable, str(TOOL), "end", "--root", str(root)],
                             env=env, capture_output=True, text=True)
        assert end.returncode == 0, end.stderr
        after.append(_size(root / ".cache"))
    assert after[1] <= after[0] and after[2] <= after[0], after
    assert after[0] < PAD, after  # nothing of the wheel itself stays
