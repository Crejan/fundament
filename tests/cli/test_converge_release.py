"""The installed release carries the core collection (review 1 finding 6, runner brief B2):
the CLI wheel ships it as package data, and the runner finds it there; a source checkout
finds collections/ instead."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from fundament_cli.converge import release

ROOT = Path(__file__).resolve().parents[2]
CORE = "fundament_cli/collections/ansible_collections/fundament/core"
PROBE = ("import sys; sys.path.insert(0, sys.argv[1]); "
         "from fundament_cli.converge import release; "
         "print(release.collection_root()); print(release.product_checkout())")


@pytest.fixture(scope="module")
def wheel(tmp_path_factory) -> Path:
    uv = shutil.which("uv")
    if uv is None:
        pytest.skip("uv is not on PATH")
    out = tmp_path_factory.mktemp("wheel")
    env = {**os.environ, "UV_CACHE_DIR": os.environ.get("UV_CACHE_DIR",
                                                        str(ROOT / ".cache" / "uv"))}
    subprocess.run([uv, "build", "--wheel", "--no-build-isolation", "--out-dir", str(out),
                    str(ROOT / "python" / "cli")], check=True, capture_output=True, env=env,
                   cwd=ROOT)
    (built,) = out.glob("*.whl")
    return built


def test_the_wheel_carries_the_core_collection(wheel):
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
    for path in ("galaxy.yml", "meta/runtime.yml", "playbooks/converge.yml",
                 "plugins/inventory/site.py", "plugins/callback/report.py",
                 "plugins/action/preflight.py"):
        assert f"{CORE}/{path}" in names, path
    assert not [n for n in names if "__pycache__" in n]


def test_an_installed_release_finds_its_collection_as_package_data(wheel, tmp_path):
    site = tmp_path / "site-packages"
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(site)
    r = subprocess.run([sys.executable, "-c", PROBE, str(site)], capture_output=True,
                       text=True, check=True, env={"PATH": os.environ["PATH"]})
    root, checkout = r.stdout.splitlines()
    assert root == str(site / "fundament_cli" / "collections") and checkout == "None"


def test_a_source_checkout_finds_collections():
    assert release.collection_root() == ROOT / "collections"
    assert release.product_checkout() == ROOT
