"""The installed release the runner ships with: its collection root, its source checkout
when it runs from one, the versions it reports, the ansible-core floor (runner brief B2, B5).
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from fundament_model.profile_table import ROLE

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


def _is_collection(path: Path) -> bool:
    return (path / "galaxy.yml").is_file() or (path / "MANIFEST.json").is_file()


def role_refusals(roles: Iterable[str], root: Path) -> list[str]:
    """Why each role may not run from the release at `root`, by name: a role is a
    collection role name in one of the release's namespaces whose directory lies inside
    the root. Site Ansible content is not loaded (C2), and a name Ansible cannot resolve
    as a collection role it would try as a path."""
    base = root / "ansible_collections"
    real_root = os.path.realpath(root)
    out = []
    for role in sorted(set(roles)):
        if not ROLE.fullmatch(role):
            out.append(f"role {role!r}: not a collection role name "
                       "<namespace>.<collection>.<role>")
            continue
        namespace, collection, name = role.split(".")
        space = base / namespace
        if not space.is_dir() or not any(_is_collection(c) for c in space.iterdir()
                                         if c.is_dir()):
            out.append(f"role {role}: namespace {namespace} is not in the release's "
                       f"collections ({base}); site Ansible content is not loaded (C2)")
            continue
        if not _is_collection(space / collection):
            out.append(f"role {role}: {space / collection} is no collection of the release "
                       "(no galaxy.yml or MANIFEST.json)")
            continue
        path = space / collection / "roles" / name
        if not path.is_dir():
            out.append(f"role {role}: no role directory {path} in the release")
            continue
        real = os.path.realpath(path)
        if os.path.commonpath([real, real_root]) != real_root:
            out.append(f"role {role}: {path} resolves to {real}, outside the release's "
                       f"collections {real_root}")
    return out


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
