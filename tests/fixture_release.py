"""A release collection root for runs against the fixture sites: the product's collections,
copies, so `release.role_refusals` resolves the product roles the fixture
profiles name and the role that runs their site roles. Shared by the CLI tests; a uniquely
named module, since `from conftest import` picks whichever loaded first."""

from __future__ import annotations

import shutil
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = ROOT / "collections" / "ansible_collections" / "fundament"


def fixture_release(base: Path) -> Path:
    """`<base>/release` holding copies (no links: a role must lie inside the root)."""
    root = base / "release"
    for collection in PRODUCT.iterdir():
        shutil.copytree(collection, root / "ansible_collections" / "fundament" / collection.name,
                        ignore=shutil.ignore_patterns("__pycache__"))
    # The vendored ones by their manifest alone: what the release check reads, in no time.
    for manifest in PRODUCT.parent.glob("*/*/MANIFEST.json"):
        if manifest.parts[-3] != "fundament":
            target = root.joinpath("ansible_collections", *manifest.parts[-3:])
            target.parent.mkdir(parents=True)
            shutil.copyfile(manifest, target)
    return root


def can_unix_socket(directory: Path) -> bool:
    """Whether a run's agent socket can be made there."""
    sock = socket.socket(socket.AF_UNIX)
    try:
        sock.bind(str(directory / "probe"))
    except OSError:
        return False
    finally:
        sock.close()
        (directory / "probe").unlink(missing_ok=True)
    return True
