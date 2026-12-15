"""The product has one version, moved by a release."""

from __future__ import annotations

import subprocess
import sys
import tomllib
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_every_package_and_collection_carries_the_products_version():
    """The packages as their build backend names them, not as their file spells it; the
    collections as their galaxy.yml does."""
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    packages = sorted((ROOT / "python").glob("*/pyproject.toml"))
    galaxies = sorted((ROOT / "collections" / "ansible_collections" / "fundament").glob(
        "*/galaxy.yml"))
    assert packages and galaxies
    for pyproject in packages:
        done = subprocess.run([sys.executable, "-m", "hatchling", "version"],
                              cwd=pyproject.parent, capture_output=True, text=True, check=True)
        assert done.stdout.strip() == version, pyproject.parent.name
    for galaxy in galaxies:
        assert str(yaml.safe_load(galaxy.read_text())["version"]) == version, galaxy.parent.name
