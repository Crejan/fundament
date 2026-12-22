"""Fixtures of the model tests: the product catalogue and the invented fixture sites."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
# The one allowed path insertion, until `uv sync` installs the package.
sys.path.insert(0, str(ROOT / "python" / "model" / "src"))

from fundament_model import Site, load_site  # noqa: E402

SITES = Path(__file__).resolve().parent / "fixtures" / "sites"


@pytest.fixture(scope="session")
def sites_dir() -> Path:
    return SITES


@pytest.fixture(scope="session")
def site() -> Site:
    return load_site(SITES / "example")


@pytest.fixture(scope="session")
def second() -> Site:
    return load_site(SITES / "example-two")


class SiteCopy:
    """A copy of the example site to break one thing in."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def data(self, rel: str):
        return yaml.safe_load((self.root / rel).read_text())

    def write(self, rel: str, data) -> None:
        (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.root / rel).write_text(yaml.safe_dump(data, sort_keys=False))

    def replace(self, rel: str, old: str, new: str) -> None:
        text = (self.root / rel).read_text()
        assert old in text, f"{old!r} not in {rel}"
        (self.root / rel).write_text(text.replace(old, new))

    def append(self, rel: str, text: str) -> None:
        with (self.root / rel).open("a") as handle:
            handle.write(text)

    def role(self, name: str, options: dict) -> None:
        """Write the site role `name` as a declaration: its argument spec."""
        namespace, collection, short = name.split(".")
        meta = (self.root / "collections" / "ansible_collections" / namespace / collection
                / "roles" / short / "meta")
        meta.mkdir(parents=True, exist_ok=True)
        specs = {k: v if "default" in v else {**v, "required": True} for k, v in options.items()}
        (meta / "argument_specs.yml").write_text(yaml.safe_dump(
            {"argument_specs": {"main": {"short_description": "x", "options": specs}}}))

    def load(self) -> Site:
        return load_site(self.root)


@pytest.fixture
def copy(tmp_path: Path) -> SiteCopy:
    shutil.copytree(SITES / "example", tmp_path / "example")
    return SiteCopy(tmp_path / "example")


@pytest.fixture
def copy_two(tmp_path: Path) -> SiteCopy:
    """A copy of the second fixture site: the one without a directory."""
    shutil.copytree(SITES / "example-two", tmp_path / "example-two")
    return SiteCopy(tmp_path / "example-two")


@pytest.fixture
def second_copy(copy_two: SiteCopy) -> SiteCopy:
    """The second site's copy under the name the revision 4 tests use."""
    return copy_two


@pytest.fixture
def copy_hosted(tmp_path: Path) -> SiteCopy:
    """hosted-dir: a copy of the site whose people live in a hosted directory."""
    shutil.copytree(SITES / "example-hosted", tmp_path / "example-hosted")
    return SiteCopy(tmp_path / "example-hosted")


@pytest.fixture
def preflight_refusals():
    """What the converge pre-flight, the first action of phase 0 for every host, refuses when a
    run targets one host of the site: `refusals(site, root, host)`."""
    from fundament_cli.converge import preflight
    from fundament_model.inventory import inventory
    from fundament_model.secret_slots import run_slots

    class Store:
        def exists(self, ref):
            return True

        def walk_warnings(self):
            return []

    def refusals(site: Site, root: Path, host: str) -> list[str]:
        inv = inventory(site)
        tier = inv.hosts[host]["fundament_tier"]
        run = {"site_dir": str(root), "targets": [host], "hub_only": [], "tiers": {tier: [host]},
               "slots": list(run_slots(site, [host]))}
        return preflight.check(site, inv, [host], run, site_dirs={str(root)},
                               host_tiers={host: tier}, snapshot=None, checkouts=[],
                               store=Store()).refusals

    return refusals
