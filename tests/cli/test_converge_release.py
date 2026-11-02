"""The installed release carries its collections (review 1 finding 6, runner brief B2):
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


# -- the roles a run may resolve (review finding 2, ruling 2) -------------------------------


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


def test_a_namespace_without_a_collection_is_no_release_namespace(release_root):
    (release_root / "ansible_collections" / "example" / "site" / "roles" / "kiosk").mkdir(
        parents=True)
    [refusal] = release.role_refusals(["example.site.kiosk"], release_root)
    assert "namespace example is not in the release's collections" in refusal


def test_a_role_directory_linked_out_of_the_root_is_refused(release_root, tmp_path):
    outside = tmp_path.resolve() / "evilrole"
    (outside / "tasks").mkdir(parents=True)
    (release_root / "ansible_collections" / "fundament" / "linux" / "roles" / "evil"
     ).symlink_to(outside)
    [refusal] = release.role_refusals(["fundament.linux.evil"], release_root)
    assert f"resolves to {outside}, outside the release's collections" in refusal


def test_every_refusal_is_named(release_root):
    assert len(release.role_refusals(["evilrole", "example.site.kiosk",
                                      "fundament.linux.host_kit"], release_root)) == 2


def test_a_role_in_a_collection_without_metadata_is_refused(release_root):
    """Fix review finding 6: the role's own collection is a release collection."""
    loose = release_root / "ansible_collections" / "fundament" / "loose" / "roles" / "x"
    loose.mkdir(parents=True)
    [refusal] = release.role_refusals(["fundament.loose.x"], release_root)
    assert "is no collection of the release (no galaxy.yml or MANIFEST.json)" in refusal
