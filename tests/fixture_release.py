"""A release collection root for runs against the fixture sites: the product's collections,
copies, so `release.role_refusals` resolves the product roles the fixture
profiles name and the role that runs their site roles. Shared by the CLI tests; a uniquely
named module, since `from conftest import` picks whichever loaded first."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = ROOT / "collections" / "ansible_collections" / "fundament"


def fixture_release(base: Path) -> Path:
    """`<base>/release` holding copies (no links: a role must lie inside the root)."""
    root = base / "release"
    for collection in ("core", "linux", "virt", "identity", "cloud", "edge"):
        shutil.copytree(PRODUCT / collection,
                        root / "ansible_collections" / "fundament" / collection,
                        ignore=shutil.ignore_patterns("__pycache__"))
    return root
