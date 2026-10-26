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

CATALOGUE = ROOT / "model" / "catalogue"
SITES = Path(__file__).resolve().parent / "fixtures" / "sites"


@pytest.fixture(scope="session")
def catalogue_dir() -> Path:
    return CATALOGUE


@pytest.fixture(scope="session")
def sites_dir() -> Path:
    return SITES


@pytest.fixture(scope="session")
def site() -> Site:
    return load_site(SITES / "example", CATALOGUE)


@pytest.fixture(scope="session")
def second() -> Site:
    return load_site(SITES / "example-two", CATALOGUE)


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

    def load(self) -> Site:
        return load_site(self.root, CATALOGUE)


@pytest.fixture
def copy(tmp_path: Path) -> SiteCopy:
    shutil.copytree(SITES / "example", tmp_path / "example")
    return SiteCopy(tmp_path / "example")
