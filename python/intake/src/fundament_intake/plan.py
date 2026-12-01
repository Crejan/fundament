"""A model write as data: the files' old and new text and the secret moves, shown first and
applied in a second step. A plan is checked when it is made: the site with its files changed
loads, so an applied plan never leaves a site the loader refuses."""

from __future__ import annotations

import difflib
import shutil
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fundament_model import ModelError, load_site, site_roles_root
from fundament_model.entities import Site
from fundament_model.site_roles import repository_of

from .errors import MODEL, IntakeError

STALE = "stale"  # a file changed between plan and apply


@dataclass(frozen=True)
class FileChange:
    path: str  # relative to the site directory, `/`-separated
    old: str | None  # None: the file is new
    new: str | None  # None: the file goes

    def diff(self) -> str:
        return "".join(difflib.unified_diff(
            (self.old or "").splitlines(True), (self.new or "").splitlines(True),
            "/dev/null" if self.old is None else f"a/{self.path}",
            "/dev/null" if self.new is None else f"b/{self.path}"))


@dataclass(frozen=True)
class SecretChange:
    ref: str
    kind: str
    replace: bool  # the slot holds a value the change rewrites
    what: str  # what moves, never the value
    value: bytes | None = field(repr=False, compare=False, default=None)  # None: deleted

    def to_dict(self) -> dict[str, Any]:
        return {"ref": self.ref, "kind": self.kind, "replace": self.replace, "what": self.what}


@dataclass(frozen=True)
class Plan:
    site_dir: Path
    summary: str
    files: tuple[FileChange, ...]
    secrets: tuple[SecretChange, ...] = ()
    data: dict[str, Any] = field(default_factory=dict)  # what the operation found and derived
    next_steps: tuple[str, ...] = ()

    def diff(self) -> str:
        return "".join(f.diff() for f in self.files)

    def to_dict(self) -> dict[str, Any]:
        return {"summary": self.summary, "site": str(self.site_dir),
                "files": [{"path": f.path, "diff": f.diff(), "new": f.new is not None and
                           f.old is None} for f in self.files],
                "secrets": [s.to_dict() for s in self.secrets], "data": self.data,
                "next_steps": list(self.next_steps)}


def read_text(site_dir: Path, rel: str) -> str | None:
    path = site_dir / rel
    return path.read_text(encoding="utf-8") if path.is_file() else None


def _scratch(site_dir: Path, tmp: Path) -> Path:
    """The site's working tree copied under `tmp` at its path in its repository, with the
    shared roles it reads beside itself at theirs and a `.git` marking the copy's top, as the
    converge's snapshot lays it out: the load resolves `site_roles` here as in place. Its
    parts lie inside its directory and come along. The copied site's directory."""
    repository = repository_of(site_dir)
    ignore = shutil.ignore_patterns(".git")
    if repository is None or repository == site_dir:
        copy = top = tmp / site_dir.name
    else:
        top = tmp / "repository"
        copy = top / site_dir.relative_to(repository)
    shutil.copytree(site_dir, copy, symlinks=True, ignore=ignore)
    if repository is None:
        return copy
    try:
        shared = site_roles_root(site_dir)
    except ModelError:
        shared = None  # the scratch load names the refusal as the load in place would
    if shared is not None and not shared.is_relative_to(site_dir):
        shutil.copytree(shared, top / shared.relative_to(repository), symlinks=True,
                        ignore=ignore)
    (top / ".git").mkdir()
    return copy


def changed_site(site_dir: Path, files: tuple[FileChange, ...]) -> Site:
    """The site as it loads with `files` applied, in a scratch copy; ModelError names why not."""
    with tempfile.TemporaryDirectory(prefix="fundament-intake-") as tmp:
        copy = _scratch(site_dir.resolve(), Path(tmp))
        for f in files:
            target = copy / f.path
            if f.new is None:
                target.unlink(missing_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(f.new, encoding="utf-8")
        return load_site(copy)


def checked(site_dir: Path, files: tuple[FileChange, ...]) -> Site:
    try:
        return changed_site(site_dir, files)
    except ModelError as exc:
        raise IntakeError(MODEL, "the site would not load with this change",
                          tuple(exc.problems)) from None


def apply_plan(plan: Plan, open_store: Callable[[Path], Any] | None = None) -> list[str]:
    """Write the plan's files, then its secrets; the paths and refs written. A file that
    changed since the plan was made stops the run before anything is written. Secrets come
    after the files: a new host's slots derive only once its file exists."""
    for f in plan.files:
        if read_text(plan.site_dir, f.path) != f.old:
            raise IntakeError(STALE, f"{f.path} changed since the plan was made; plan again")
    done = []
    for f in plan.files:
        target = plan.site_dir / f.path
        if f.new is None:
            target.unlink()
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(f.new, encoding="utf-8")
        done.append(f.path)
    if plan.secrets:
        if open_store is None:
            from fundament_secrets.store import open_store
        store = open_store(plan.site_dir)
        for s in plan.secrets:
            if s.value is None:
                store.delete(s.ref)
            else:
                store.put(s.ref, s.value, s.kind, replace=s.replace)
            done.append(s.ref)
    return done
