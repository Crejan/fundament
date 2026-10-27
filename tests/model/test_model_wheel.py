"""The model's distributions carry the built role catalogue, or are not built at all."""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "python" / "model"
ROLES = MODEL / "src" / "fundament_model" / "catalogue" / "roles.yml"


def _uv() -> str:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    return uv


def _build(kind: str, out: Path) -> Path:
    env = dict(os.environ)
    env.setdefault("UV_CACHE_DIR", str(ROOT / ".cache" / "uv"))
    # Without isolation the backend is the dev environment's hatchling, pinned by the lock.
    subprocess.run([_uv(), "build", f"--{kind}", "--no-build-isolation", "--out-dir", str(out),
                    str(MODEL)], check=True, capture_output=True, env=env, cwd=ROOT)
    (built,) = out.glob("*.whl" if kind == "wheel" else "*.tar.gz")
    return built


def test_the_wheel_carries_the_role_catalogue(tmp_path):
    with zipfile.ZipFile(_build("wheel", tmp_path)) as archive:
        data = archive.read("fundament_model/catalogue/roles.yml").decode()
    assert data == ROLES.read_text()


def test_the_sdist_carries_it_for_the_wheel_built_from_it(tmp_path):
    with tarfile.open(_build("sdist", tmp_path)) as archive:
        names = archive.getnames()
    assert any(n.endswith("src/fundament_model/catalogue/roles.yml") for n in names), names


def test_a_build_without_the_role_catalogue_fails(tmp_path):
    copy = tmp_path / "model"
    shutil.copytree(MODEL, copy, ignore=shutil.ignore_patterns("roles.yml", "__pycache__"))
    hatchling = Path(shutil.which("hatchling") or ROOT / ".venv" / "bin" / "hatchling")
    result = subprocess.run([str(hatchling), "build", "-t", "wheel", "-d", str(tmp_path / "out")],
                            capture_output=True, text=True, cwd=copy)
    assert result.returncode != 0
    assert "roles.yml is missing: run `make catalogue/roles`" in result.stderr
    assert not list(tmp_path.glob("out/*.whl"))
