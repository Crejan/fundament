"""The installed release the runner ships with: its collection root, its source checkout
when it runs from one, the versions it reports, the ansible-core floor (runner brief B2, B5).
"""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1]  # .../fundament_cli
GALAXY = Path("ansible_collections", "fundament", "core", "galaxy.yml")
# The settings of the generated configuration are enumerated against this release line.
ANSIBLE_MIN = (2, 21)
PACKAGES = ("fundament-cli", "fundament-model", "fundament-secrets", "ansible-core")


def product_checkout() -> Path | None:
    """The product's source checkout when the runner is imported from one
    (`<checkout>/python/cli/src/fundament_cli` beside `<checkout>/collections`), else None;
    the boundary check holds it to the same rule as the site."""
    return _checkout()


def _checkout() -> Path | None:
    root = PACKAGE.parents[3]
    if PACKAGE == root / "python" / "cli" / "src" / "fundament_cli" and (
            root / "collections" / GALAXY).is_file():
        return root
    return None


def collection_root() -> Path:
    """The collections path of this release: package data of an installed release, or the
    source checkout's `collections/`; never the environment or the site (B2)."""
    data = PACKAGE / "collections"
    if (data / GALAXY).is_file():
        return data
    checkout = _checkout()
    if checkout is not None:
        return checkout / "collections"
    raise RuntimeError(f"no fundament collection beside {PACKAGE}: the release is incomplete")


def _parse(text: str) -> tuple[int, ...]:
    out = []
    for part in text.split(".")[:2]:
        digits = "".join(c for c in part if c.isdigit()) if part else ""
        out.append(int(digits or 0))
    return tuple(out)


def ansible_refusal() -> str | None:
    """Why the installed ansible-core cannot run the configuration, or None (B5)."""
    want = ".".join(map(str, ANSIBLE_MIN))
    try:
        found = version("ansible-core")
    except PackageNotFoundError:
        return f"ansible-core is not installed; the converge needs {want} or later"
    if _parse(found) < ANSIBLE_MIN:
        return (f"ansible-core {found} is installed; the converge's configuration is "
                f"enumerated against {want} and needs {want} or later")
    return None


def versions() -> dict[str, str]:
    out = {}
    for name in PACKAGES:
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            out[name] = "not installed"
    return out
