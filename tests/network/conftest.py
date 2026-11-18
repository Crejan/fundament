"""Fixtures of the network collection's tests: the filters load through ansible's loader."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "python" / "model" / "src"))

from collection_loader import init_collections  # noqa: E402

init_collections()

from fundament_model import Site, load_site  # noqa: E402


@pytest.fixture(scope="session")
def site() -> Site:
    return load_site(ROOT / "tests" / "model" / "fixtures" / "sites" / "example")


@pytest.fixture(scope="session")
def second() -> Site:
    return load_site(ROOT / "tests" / "model" / "fixtures" / "sites" / "example-two")
