"""The installed release the runner ships with: its collection root, its product docs, its
source checkout when it runs from one, the docs extra's site builder, the versions it
reports, the commit it was built from and whether that is the release, the ansible-core
floor (runner brief B2, B5), and the site's release pin against this build (cli-iface).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from collections.abc import Iterable
from importlib.metadata import PackageNotFoundError, distribution, version
from pathlib import Path
from urllib.parse import unquote, urlparse

from packaging.specifiers import SpecifierSet
from packaging.version import Version

from fundament_model.profile_table import ROLE
from fundament_model.yamlio import MAX_META_BYTES, read_yaml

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


def doc_root() -> Path | None:
    """The product's hand-written `doc/` of this release: package data of an installed
    release (`product/doc`, `model/README.md` beside it as in the checkout), or the source
    checkout's; None where neither is at hand."""
    data = PACKAGE / "product" / "doc"
    if data.is_dir():
        return data
    checkout = _checkout()
    if checkout is not None and (checkout / "doc").is_dir():
        return checkout / "doc"
    return None


def zensical() -> str | None:
    """The static site builder of the `docs` extra: the release's own, beside its interpreter
    (a uv tool puts only `fundament` on PATH), else one on PATH; None without either."""
    own = Path(sys.executable).with_name("zensical")
    found = str(own) if own.is_file() else shutil.which("zensical")
    # Absolute: zensical runs with the tree as its working directory.
    return os.path.abspath(found) if found else None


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


def dependency_refusals(root: Path) -> list[str]:
    """Why the release at `root` lacks what fundament.core's galaxy.yml names, by name and
    range: the collection path is this root alone, so a missing one fails mid-play on a
    module's name, on the hosts that reach it."""
    base = root / "ansible_collections"
    out = []
    for name, wanted in sorted((read_yaml(root / GALAXY, MAX_META_BYTES).get("dependencies")
                                or {}).items()):
        where = f"collection {name} {wanted}"
        manifest = base.joinpath(*name.split("."), "MANIFEST.json")
        try:
            found = json.loads(manifest.read_text(encoding="utf-8"))["collection_info"]["version"]
        except (OSError, ValueError, KeyError, TypeError):
            out.append(f"{where}: not in the release's collections ({base}); in a source "
                       "checkout `make collections/vendor`, an installed release is incomplete")
            continue
        if wanted != "*" and Version(found) not in SpecifierSet(wanted):
            out.append(f"{where}: the release carries {found}")
    return out


# What fundament.linux.host_kit ships to every host from the controller: the host wheel
# `make kit` builds (untracked) and the environment's manifest and lock (tracked).
KIT = Path("ansible_collections", "fundament", "linux", "roles", "host_kit", "files")
KIT_ENV = ("envs/core/pyproject.toml", "envs/core/uv.lock")


def kit_refusals(root: Path) -> list[str]:
    """Why the release at `root` lacks the host kit, or []: without it host_kit fails on the
    first host, after the play started. A source checkout builds it with `make kit` (`make
    sync` and `make wheels` run it); an installed release without it is a broken wheel."""
    files = root / KIT
    missing = [f"{KIT}/{name}" for name in KIT_ENV if not (files / name).is_file()]
    if not any((files / "wheels").glob("fundament_host-*.whl")):
        missing.append(f"{KIT}/wheels/fundament_host-*.whl")
    if not missing:
        return []
    checkout = _checkout()
    source = checkout is not None and root == checkout / "collections"
    remedy = ("run `make wheels` (or `make kit`) in the product checkout" if source else
              "the installed fundament-cli wheel is broken: rebuild it with `make wheels` and "
              "reinstall it")
    return [f"host kit: {path} is missing from the release's collections ({root}); {remedy}"
            for path in missing]


def ansible_refusal() -> str | None:
    """Why the installed ansible-core cannot run the configuration, or None (B5)."""
    want = ".".join(map(str, ANSIBLE_MIN))
    try:
        found = version("ansible-core")
    except PackageNotFoundError:
        return f"ansible-core is not installed; the converge needs {want} or later"
    if Version(found).release[:2] < ANSIBLE_MIN:
        return (f"ansible-core {found} is installed; the converge's configuration is "
                f"enumerated against {want} and needs {want} or later")
    return None


def installed() -> str:
    """The fundament-cli version this release runs as; `0+source` from a tree not installed."""
    try:
        return version("fundament-cli")
    except PackageNotFoundError:
        return "0+source"


# Written by the wheel's build hook (python/cli/hatch_build.py); a source tree has none.
BUILD_INFO = PACKAGE / "build-info.json"


def build_record() -> dict | None:
    """What the wheel's build hook recorded: `commit`, `dirty` (the checkout held changes git
    did not have) and `tag_commit` (the commit the tag `v<version>` pointed at, or None);
    None from a source tree, which records none."""
    try:
        data = json.loads(BUILD_INFO.read_text(encoding="utf-8"))
        return {"commit": str(data["commit"]), "dirty": bool(data["dirty"]),
                "tag_commit": data["tag_commit"] and str(data["tag_commit"])}
    except (OSError, ValueError, KeyError, TypeError):
        return None


def why_not_release(wanted: str | None = None) -> list[str]:
    """Why this build is not the release `wanted` (its own version when None), or [] when it
    is: the tag `v<version>` points exactly at the commit it was built from and the tree
    held no changes. A release is a tag on the operator's main, so a build from anything
    else, a source tree included, says why it is none."""
    found = installed()
    if wanted is not None and wanted != found:
        return [f"another release than {wanted}"]
    built = build_record()
    if built is None:
        return ["a source tree, no build commit"]
    why = []
    if built["tag_commit"] is None:
        why.append(f"no tag v{found}")
    elif built["tag_commit"] != built["commit"]:
        why.append(f"tag v{found} is on another commit")
    if built["dirty"]:
        why.append("changed files")
    return why


# Written by tools/probe/install_release.py into the tool's environment: the one thing that tells
# an install of the published wheels from a build. It names the wheel it installed, and holds
# only while the installed package says it came from that file (PEP 610): an install of a build
# after it names another one, and the tool says nothing of publication.
INSTALL_RECORD = Path(sys.prefix) / "fundament-release.json"


def published() -> str | None:
    """The sha256 of the SHA256SUMS of the published release this tool was installed from
    (what the site pins as `release_sha256`), or None for a build, for a record of another
    version and for one of an earlier install."""
    try:
        data = json.loads(INSTALL_RECORD.read_text(encoding="utf-8"))
        found = str(data["sha256"])
        came_from = json.loads(distribution("fundament-cli").read_text("direct_url.json") or "{}")
        same = unquote(urlparse(str(came_from.get("url", ""))).path) == str(data["wheel"])
        return found if same and data["release"] == installed() and re.fullmatch(
            "[0-9a-f]{64}", found) else None
    except (OSError, ValueError, KeyError, TypeError, PackageNotFoundError):
        return None


def identity() -> str:
    """`fundament <version> (<what it is>)`: what `fundament --version` and the head of
    `fundament check` print, and what a site's repin commit names. A release installed from
    its published wheels says so between the release and the commit:
    `release v0.8.0, published wheels sha256:<64 digits>, built from <commit>`."""
    built = build_record()
    where = f"built from {built['commit']}" if built else ""
    if why := why_not_release():
        what = f"not a release: {', '.join(why)}"
        text = f"{what}; {where}" if where else what
    else:
        sums = published()
        text = f"release v{installed()}, " + (
            f"published wheels sha256:{sums}, " if sums else "") + where
    return f"fundament {installed()} ({text})"


# A run against another fundament state is asked for on the run (`fundament --other-release
# <command> ...`, read by the dispatcher), never by a field of the site, so nothing
# experimental stays committed.
OTHER_RELEASE = "--other-release"
_asked = False
_warned: list[str] = []


def ask_other_release(asked: bool) -> None:
    """The dispatcher's word for the run: whether a build other than the site's pin may run."""
    global _asked
    _asked = asked
    _warned.clear()


def pin_difference(pinned: str) -> str | None:
    """How this build differs from the release the site pins, or None where it is that
    release: the pin, the installed version and commit, and why it is no such release."""
    if not (why := why_not_release(pinned)):
        return None
    built = build_record()
    commit = built["commit"] if built else "no build commit"
    return (f'site.yml release "{pinned}", installed fundament {installed()} ({commit}): '
            + ", ".join(why))


def pin_refusal(pinned: str) -> str | None:
    """Why the run may not go on against the site's pin, or None where this build is the
    release it pins or the run asked for another fundament state (`pin_warning`). The site
    moves its pin by hand after reading the release's changes (doc/operate/repin.md)."""
    if (found := pin_difference(pinned)) is None or _asked:
        return None
    return (f"{found}; a run takes the release it pins: install fundament {pinned}, or run "
            f"it all the same with `fundament {OTHER_RELEASE} <command> ...`, which warns")


def pin_warning(pinned: str) -> str | None:
    """The warning of a run that asked for another fundament state and got one, or None; the
    run says it first, in its record and last (`warned`)."""
    if (found := pin_difference(pinned)) is None or not _asked:
        return None
    line = f"other fundament state than the site pins: {found}"
    if line not in _warned:
        _warned.append(line)
    return line


def warned() -> list[str]:
    """The warnings this run raised, for the last lines of its output."""
    return list(_warned)


def versions() -> dict[str, str]:
    out = {}
    for name in PACKAGES:
        try:
            out[name] = version(name)
        except PackageNotFoundError:
            out[name] = "not installed"
    return out
