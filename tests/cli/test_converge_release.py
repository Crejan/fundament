"""The installed release carries its collections:
the CLI wheel ships it as package data, and the runner finds it there; a source checkout
finds collections/ instead."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest
import yaml
from packaging.specifiers import SpecifierSet
from packaging.version import Version

from fundament_cli.converge import release
from fundament_model import product_catalogue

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


def test_the_wheel_carries_every_product_role(wheel, tmp_path):
    """Without force-include a source checkout still passes, and only an installed release
    breaks."""
    with zipfile.ZipFile(wheel) as archive:
        archive.extractall(tmp_path)
    root = tmp_path / "fundament_cli" / "collections"
    assert release.role_refusals(product_catalogue().roles, root) == []
    assert release.dependency_refusals(root) == []
    for dependency in ("community/proxmox", "community/general", "ansible/posix"):
        assert (root / "ansible_collections" / dependency / "MANIFEST.json").is_file()


def _release_with(tmp_path: Path, versions: dict[str, str]) -> Path:
    base = tmp_path / "ansible_collections"
    shutil.copytree(ROOT / "collections" / "ansible_collections" / "fundament" / "core",
                    base / "fundament" / "core")
    for name, found in versions.items():
        manifest = base.joinpath(*name.split("."), "MANIFEST.json")
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"collection_info": {"version": found}}))
    return tmp_path


def _pins() -> dict[str, str]:
    galaxy = ROOT / "collections" / "ansible_collections" / "fundament" / "core" / "galaxy.yml"
    return yaml.safe_load(galaxy.read_text())["dependencies"]


def _locked() -> dict[str, str]:
    lock = json.loads((ROOT / "collections" / "requirements.lock.json").read_text())
    return {row["name"]: row["version"] for row in lock["collections"]}


def test_the_lock_holds_every_pin_inside_its_range():
    for name, wanted in _pins().items():
        assert Version(_locked()[name]) in SpecifierSet(wanted), name


def test_the_lock_holds_what_its_collections_depend_on():
    """--no-deps installs the lock alone: a transitive dependency left out stays missing."""
    base = ROOT / "collections" / "ansible_collections"
    for name in _locked():
        manifest = json.loads(base.joinpath(*name.split("."), "MANIFEST.json").read_text())
        assert set(manifest["collection_info"]["dependencies"]) <= set(_locked()), name


def test_a_missing_dependency_is_refused_by_name_and_range(tmp_path):
    versions = {n: v for n, v in _locked().items() if n != "community.general"}
    [refusal] = release.dependency_refusals(_release_with(tmp_path, versions))
    assert f"collection community.general {_pins()['community.general']}: not in" in refusal


def test_a_dependency_outside_its_range_is_refused(tmp_path):
    root = _release_with(tmp_path, {**_locked(), "ansible.posix": "0.1.0"})
    [refusal] = release.dependency_refusals(root)
    assert "ansible.posix" in refusal and "the release carries 0.1.0" in refusal


def test_every_collection_of_the_os_table_is_in_the_release():
    """And a family without one is known, nothing shipped; product keys follow the convention."""
    cat = product_catalogue()
    named = {f.collection for f in cat.os_families.values() if f.collection is not None}
    assert named == {"fundament.linux"}
    base = release.collection_root() / "ansible_collections"
    assert all((base / c.replace(".", "/") / "galaxy.yml").is_file() for c in named)
    for key, row in cat.os_definitions.items():
        assert key == "-".join(filter(None, (row.family, row.release, row.variant)))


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


# -- the roles a run may resolve -------------------------------


@pytest.fixture
def release_root(tmp_path: Path) -> Path:
    root = tmp_path.resolve() / "release"
    linux = root / "ansible_collections" / "fundament" / "linux"
    (linux / "roles" / "host_kit").mkdir(parents=True)
    (linux / "galaxy.yml").write_text("namespace: fundament\nname: linux\n")
    return root


def test_a_release_role_resolves(release_root):
    assert release.role_refusals(["fundament.linux.host_kit"], release_root) == []


def test_the_real_release_resolves_its_product_roles():
    assert release.role_refusals(["fundament.linux.host_kit"], release.collection_root()) == []


@pytest.mark.parametrize("role, rule", [
    ("/tmp/evilrole", "role '/tmp/evilrole': not a collection role name"),
    ("../evilrole", "role '../evilrole': not a collection role name"),
    ("evilrole", "role 'evilrole': not a collection role name"),
    ("fundament.host_kit", "role 'fundament.host_kit': not a collection role name"),
    ("example.site.kiosk", "role example.site.kiosk: namespace example is not in the "
                           "release's collections"),
    ("fundament.linux.lectern", "role fundament.linux.lectern: no role directory"),
])
def test_a_role_outside_the_release_is_refused_by_name(release_root, role, rule):
    [refusal] = release.role_refusals([role], release_root)
    assert refusal.startswith(rule), refusal


def test_a_role_in_a_collection_without_metadata_is_refused(release_root):
    """The role's own collection is a release collection."""
    loose = release_root / "ansible_collections" / "fundament" / "loose" / "roles" / "x"
    loose.mkdir(parents=True)
    [refusal] = release.role_refusals(["fundament.loose.x"], release_root)
    assert "is no collection of the release (no galaxy.yml or MANIFEST.json)" in refusal
