"""The tree check of a site's roles (`<site>/collections`), run by the converge before any
run file and by `fundament-catalogue-roles --site`, never by the load: a stray `library/`
must not stop the secret CLI or the state report (decision 43's reason).

An allow-list by path, so a new plugin type or a case variant is refused unread: a role is
tasks, handlers, defaults, vars, templates, files and meta. Then the content rules, then
the role-surface check with no exception. None of this is the C2 boundary, which is that
the controller child never loads a site role (it runs on its host, `fundament.core.site_role`);
it holds if a defect ever lets the child load one, and keeps one role, one stage.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from ._check import ROLE
from .rolesurface import (
    ACTIONS,
    ROLE_INCLUDES,
    TASK_LISTS,
    action_module,
    role_yaml,
    surface_problems,
)
from .yamlio import expansion_problem

COLLECTIONS = "collections"
ANSIBLE_COLLECTIONS = "ansible_collections"
# A path component: plain, so no `{{` reaches a controller-side path, never a dot file.
COMPONENT = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*")
COLLECTION_FILES = frozenset({"galaxy.yml", "README.md"})
ROLE_FILES = frozenset({"README.md"})
YAML_DIRS = frozenset({"tasks", "handlers", "defaults", "vars"})
FREE_DIRS = frozenset({"templates", "files"})
META_FILES = frozenset({"main.yml", "argument_specs.yml", "fundament.yml"})
YAML_SUFFIXES = (".yml", ".yaml", ".json")
META_KEYS = frozenset({"galaxy_info"})
# ansible_collections, <namespace>, <collection>, roles, <role>: the depth of a role's top.
ROLE_DEPTH = 5


def _file_allowed(parts: tuple[str, ...]) -> bool:
    """A file at `parts` under `collections/`."""
    depth = len(parts)
    if depth < 4 or parts[0] != ANSIBLE_COLLECTIONS:
        return False
    if depth == 4:
        return parts[3] in COLLECTION_FILES
    if parts[3] != "roles" or depth == ROLE_DEPTH:
        return False
    top = parts[ROLE_DEPTH]
    if depth == ROLE_DEPTH + 1:
        return top in ROLE_FILES
    if top in FREE_DIRS:
        return True
    if top in YAML_DIRS:
        return parts[-1].endswith(YAML_SUFFIXES)
    return top == "meta" and depth == ROLE_DEPTH + 2 and parts[-1] in META_FILES


def _dir_allowed(parts: tuple[str, ...]) -> bool:
    """A directory at `parts` under `collections/`."""
    depth = len(parts)
    if parts[0] != ANSIBLE_COLLECTIONS:
        return False
    if depth <= 3:
        return True
    if parts[3] != "roles":
        return False
    if depth <= ROLE_DEPTH:
        return True
    return parts[ROLE_DEPTH] in YAML_DIRS | FREE_DIRS or (
        depth == ROLE_DEPTH + 1 and parts[ROLE_DEPTH] == "meta")


def _path_problems(root: Path) -> Iterator[str]:
    for folder, dirs, files in os.walk(root):
        here = Path(folder).relative_to(root).parts
        for name in sorted(dirs + files):
            parts, rel = (*here, name), "/".join((*here, name))
            path = Path(folder) / name
            if not COMPONENT.fullmatch(name):
                yield (f"{rel}: the name holds more than letters, digits, . _ - or starts with "
                       "a dot")
            elif path.is_symlink() or not (path.is_dir() or path.is_file()):
                yield f"{rel}: a link or no plain file; a site role holds plain files only"
            elif not (_dir_allowed(parts) if path.is_dir() else _file_allowed(parts)):
                yield (f"{rel}: not part of a site role; a role is tasks/, handlers/, "
                       "defaults/, vars/ (.yml, .yaml, .json), templates/, files/, and "
                       f"meta/ ({', '.join(sorted(META_FILES))})")


def _parsed(path: Path, rel: str, problems: list[str]) -> Any:
    """The data of a role's YAML file; a document no reader may walk is a problem."""
    try:
        text = path.read_text(encoding="utf-8")
        problem = expansion_problem(yaml.compose(text, Loader=yaml.SafeLoader))
        if problem is None:
            return role_yaml(text)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        problem = f"unreadable ({str(exc).splitlines()[0]})"
    except RecursionError:
        problem = "it nests too deep"
    problems.append(f"{rel}: {problem}")
    return None


def _task_refusals(data: Any) -> Iterator[str]:
    """A role runs alone on its stage: no other role, no collection search (Q3)."""
    if not isinstance(data, list):
        return
    for task in data:
        if not isinstance(task, dict):
            continue
        for key, arg in task.items():
            if key in ("collections", "roles"):
                yield f"{key}:"
            elif key in ROLE_INCLUDES or (key in ACTIONS and action_module(arg) in ROLE_INCLUDES):
                yield str(key)
        for key in TASK_LISTS:
            yield from _task_refusals(task.get(key))


def _role_problems(root: Path, role_dir: Path, name: str) -> list[str]:
    rel = role_dir.relative_to(root).as_posix()
    problems: list[str] = []
    if not (role_dir / "meta" / "argument_specs.yml").is_file():
        problems.append(f"{rel}: no meta/argument_specs.yml; every role declares its inputs")
    for sub in sorted(YAML_DIRS | {"meta"}):
        for path in sorted((role_dir / sub).rglob("*")):
            if not path.is_file():
                continue
            data = _parsed(path, path.relative_to(root).as_posix(), problems)
            shown = path.relative_to(root).as_posix()
            if sub in ("tasks", "handlers"):
                problems += [f"{shown}: {refused} in a site role: no role dependency, no other "
                             "role, no collections" for refused in _task_refusals(data)]
            elif path == role_dir / "meta" / "main.yml" and isinstance(data, dict):
                problems += [f"{shown}: key {key}: a site role's meta/main.yml holds "
                             f"{', '.join(sorted(META_KEYS))} only"
                             for key in sorted(map(str, data)) if key not in META_KEYS]
    if problems:  # no walk over a document refused above
        return problems
    return surface_problems(root, role_dir, name)


def tree_problems(root: Path | str) -> list[str]:
    """Every problem of the tree at `root`, a site's `collections/`, each naming its path."""
    root = Path(root)
    problems = list(_path_problems(root))
    if problems:  # the role checks read files; nothing outside the allow-list is opened
        return problems
    for role_dir in sorted(root.glob(f"{ANSIBLE_COLLECTIONS}/*/*/roles/*")):
        namespace, collection, short = role_dir.parts[-4], role_dir.parts[-3], role_dir.name
        name = f"{namespace}.{collection}.{short}"
        if not ROLE.fullmatch(name):
            problems.append(f"{role_dir.relative_to(root).as_posix()}: {name} is not a "
                            "collection role name <namespace>.<collection>.<role>")
            continue
        problems += _role_problems(root, role_dir, name)
    return problems


def site_role_problems(site_dir: Path | str) -> list[str]:
    """Every problem of the site's own roles; a site without `collections/` has none."""
    root = Path(site_dir) / COLLECTIONS
    if not root.exists() and not root.is_symlink():
        return []
    if root.is_symlink() or not root.is_dir():
        return [f"{COLLECTIONS}: a link or no directory"]
    return tree_problems(root)
