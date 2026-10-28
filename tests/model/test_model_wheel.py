"""The model's distributions carry the role catalogue built from collections/, or are not
built at all."""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

import pytest

from fundament_model.rolespecs import collect, render

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "python" / "model"
ROLES = MODEL / "src" / "fundament_model" / "catalogue" / "roles.yml"
# The builds run without isolation: the backend is the project environment's, pinned by
# the lock; uv and make name it UV_PROJECT_ENVIRONMENT, else it is the checkout's .venv.
ENV = Path(os.environ.get("UV_PROJECT_ENVIRONMENT") or ROOT / ".venv")
HATCHLING = ENV / "bin" / "hatchling"


def _hatchling() -> Path:
    if not HATCHLING.is_file():
        pytest.skip(f"no hatchling in the project environment {ENV}")
    return HATCHLING


def _uv() -> str:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    _hatchling()
    return uv


def _build(kind: str, out: Path) -> Path:
    env = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(ENV)}
    env.setdefault("UV_CACHE_DIR", str(ROOT / ".cache" / "uv"))
    # uv picks the build interpreter by discovery, never from UV_PROJECT_ENVIRONMENT: name it,
    # or a checkout without .venv builds on the system python, which has no hatchling.
    subprocess.run([_uv(), "build", f"--{kind}", "--no-build-isolation", "--python",
                    str(ENV / "bin" / "python"), "--out-dir", str(out), str(MODEL)],
                   check=True, capture_output=True, env=env, cwd=ROOT)
    (built,) = out.glob("*.whl" if kind == "wheel" else "*.tar.gz")
    return built


@pytest.fixture(scope="module", autouse=True)
def built_catalogue():
    """The build reads the product's roles.yml: write it as `make catalogue/roles` does."""
    text = render(collect(ROOT / "collections"))
    if not ROLES.is_file() or ROLES.read_text() != text:
        ROLES.write_text(text)


def test_the_wheel_carries_the_build_of_the_roles(tmp_path):
    with zipfile.ZipFile(_build("wheel", tmp_path)) as archive:
        data = archive.read("fundament_model/catalogue/roles.yml").decode()
    assert data == render(collect(ROOT / "collections"))  # a regeneration, not the file


def test_the_sdist_carries_it_for_the_wheel_built_from_it(tmp_path):
    with tarfile.open(_build("sdist", tmp_path)) as archive:
        names = archive.getnames()
    assert any(n.endswith("src/fundament_model/catalogue/roles.yml") for n in names), names


def _tree(tmp_path: Path, roles: str | None) -> Path:
    """The model package and the collections in the repository's layout."""
    model = tmp_path / "python" / "model"
    shutil.copytree(MODEL, model, ignore=shutil.ignore_patterns(
        "roles.yml", "__pycache__", "dist", "build"))
    shutil.copytree(ROOT / "collections", tmp_path / "collections",
                    ignore=shutil.ignore_patterns("wheels"))
    if roles is not None:
        (model / ROLES.relative_to(MODEL)).write_text(roles)
    return model


def _hatch(model: Path, out: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(_hatchling()), "build", "-t", "wheel", "-d", str(out)],
                          capture_output=True, text=True, cwd=model)


@pytest.mark.parametrize("roles, problem", [
    (None, "roles.yml is missing: run `make catalogue/roles`"),
    ("stale: {params: {}, per_host: []}\n", "roles.yml differs from a build of"),
    ("[not, a, mapping]\n", "roles.yml is not a mapping of role to declaration"),
    ("a: [\n", "roles.yml does not parse"),
])
def test_a_build_without_the_built_catalogue_fails(tmp_path, roles, problem):
    result = _hatch(_tree(tmp_path, roles), tmp_path / "out")
    assert result.returncode != 0
    assert problem in result.stderr
    assert not list(tmp_path.glob("out/*.whl"))


def test_a_build_of_the_regenerated_catalogue_passes(tmp_path):
    model = _tree(tmp_path, render(collect(ROOT / "collections")))
    assert _hatch(model, tmp_path / "out").returncode == 0
