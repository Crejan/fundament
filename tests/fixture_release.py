"""A release collection root for runs against the fixture sites: the product's core
collection and the invented fixture roles (namespace `example`) as a second collection, so
`release.role_refusals` resolves every role the fixture profiles name. Shared by the CLI
tests; a uniquely named module, since `from conftest import` picks whichever loaded first."""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / "collections" / "ansible_collections" / "fundament" / "core"
FIXTURE_ROLES = ROOT / "tests" / "model" / "fixtures" / "roles" / "ansible_collections"


def fixture_release(base: Path) -> Path:
    """`<base>/release` holding copies (no links: a role must lie inside the root)."""
    root = base / "release"
    collections = root / "ansible_collections"
    shutil.copytree(CORE, collections / "fundament" / "core",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(FIXTURE_ROLES / "example", collections / "example")
    (collections / "example" / "site" / "galaxy.yml").write_text(
        "namespace: example\nname: site\nversion: 1.0.0\nreadme: README.md\nauthors: [x]\n")
    (collections / "example" / "site" / "README.md").write_text("Fixture roles.\n")
    return root
