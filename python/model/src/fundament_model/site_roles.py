"""The tree check of a site's roles (`<site>/collections`, or the directory `site.yml
site_roles` names: `shared_root`), run by the converge before any run file and by
`fundament-catalogue-roles --site`, never by the load: a stray `library/` must not stop the
secret CLI or the state report (decision 43's reason).

An allow-list by path, so a new plugin type or a case variant is refused unread: a role is
tasks, handlers, defaults, vars, templates, files and meta. Then the content rules, then
the role-surface check with no exception. None of this is the C2 boundary, which is that
the controller child never loads a site role (it runs on its host, `fundament.linux.site_role`);
it holds if a defect ever lets the child load one, and keeps one role, one stage.
"""

from __future__ import annotations

import os
import re
import signal
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from ._check import ROLE
from .rolesurface import (
    ACTIONS,
    ROLE_INCLUDES,
    TASK_LISTS,
    Deadline,
    action_module,
    include_target,
    surface_problems,
)
from .yamlio import RoleLoader, load_bounded

# The whole tree check: a real role takes milliseconds, and no list of slow inputs can be
# complete, so one clock bounds them all (a site commit must not stall every converge).
DEADLINE_SECONDS = 30.0
COLLECTIONS = "collections"
# fix-3: the site.yml key naming a collections directory the sites of one repository share.
SITE_ROLES = "site_roles"
ANSIBLE_COLLECTIONS = "ansible_collections"
# A path component: plain, so no `{{` reaches a controller-side path. A name with a leading
# dot is a tool's or an editor's and is skipped by every walk here, never read as a role.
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
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        here = Path(folder).relative_to(root).parts
        for name in sorted(dirs + [f for f in files if not f.startswith(".")]):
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
    """The data of a role's YAML file; one that does not parse is a problem naming it."""
    try:
        return load_bounded(path, RoleLoader)
    except Deadline:
        raise Deadline(rel) from None
    except (OSError, ValueError, yaml.YAMLError) as exc:  # UnicodeDecodeError is a ValueError
        problems.append(f"{rel}: unreadable ({str(exc).splitlines()[0]})")
        return None


def _escapes(target: Any, path: Path, role_dir: Path) -> bool:
    """Does an existing file a task include may resolve to lie outside tasks/ and handlers/?
    Ansible also looks beside the role's own directories, so `files/x.yml` counts. Everything
    else stays with the task rules, which the surface check applies to these two only."""
    if not isinstance(target, str):
        return False
    inside = [str(role_dir / d) + os.sep for d in ("tasks", "handlers")]
    for base in (path.parent, role_dir / "tasks", role_dir):
        found = os.path.normpath(base / target)
        if os.path.exists(found) and not found.startswith(tuple(inside)):
            return True
    return False


def _task_refusals(data: Any, path: Path, role_dir: Path) -> Iterator[str]:
    """A role runs alone on its stage: no other role, no collection search (Q3); and its task
    files are tasks/ and handlers/, the ones these rules read."""
    if not isinstance(data, list):
        return
    for task in data:
        if not isinstance(task, dict):
            continue
        for key, arg in task.items():
            if key in ("collections", "roles"):
                yield f"{key}: in a site role: no role dependency, no other role, no collections"
            elif key in ROLE_INCLUDES or (key in ACTIONS and action_module(arg) in ROLE_INCLUDES):
                yield f"{key} in a site role: no role dependency, no other role, no collections"
            elif _escapes(include_target(key, arg), path, role_dir):
                yield f"{key} of a file outside tasks/ and handlers/"
        for key in TASK_LISTS:
            yield from _task_refusals(task.get(key), path, role_dir)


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
                problems += [f"{shown}: {refused}"
                             for refused in _task_refusals(data, path, role_dir)]
            elif path == role_dir / "meta" / "main.yml" and isinstance(data, dict):
                problems += [f"{shown}: key {key}: a site role's meta/main.yml holds "
                             f"{', '.join(sorted(META_KEYS))} only"
                             for key in sorted(map(str, data)) if key not in META_KEYS]
    if problems:  # no walk over a document refused above
        return problems
    return surface_problems(root, role_dir, name)


def _tree(root: Path) -> list[str]:
    problems = list(_path_problems(root))
    if problems:  # the role checks read files; nothing outside the allow-list is opened
        return problems
    for role_dir in sorted(root.glob(f"{ANSIBLE_COLLECTIONS}/*/*/roles/*")):
        if any(part.startswith(".") for part in role_dir.relative_to(root).parts):
            continue
        namespace, collection, short = role_dir.parts[-4], role_dir.parts[-3], role_dir.name
        name = f"{namespace}.{collection}.{short}"
        if not ROLE.fullmatch(name):
            problems.append(f"{role_dir.relative_to(root).as_posix()}: {name} is not a "
                            "collection role name <namespace>.<collection>.<role>")
            continue
        problems += _role_problems(root, role_dir, name)
    return problems


def tree_problems(root: Path | str, seconds: float = DEADLINE_SECONDS) -> list[str]:
    """Every problem of the tree at `root`, a site's `collections/`, each naming its path.
    Bounded by the clock: the main thread's SIGALRM, which interrupts a regex mid-scan; the
    runner and `fundament-catalogue-roles` run this there and use no other alarm."""
    def expired(_signum, _frame):
        raise Deadline("the walk of the tree")

    previous = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        return _tree(Path(root))
    except Deadline as exc:
        return [f"{exc}: the tree check did not end within {seconds:g} seconds, here; a real "
                "role takes milliseconds"]
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def site_role_problems(site_dir: Path | str, roles: Path | str | None = None) -> list[str]:
    """Every problem of the site's roles: the tree at `roles` (the directory
    `loader.site_roles_root` resolved), by default the site's own `collections/`; a site
    without one has none."""
    root = Path(roles) if roles is not None else Path(site_dir) / COLLECTIONS
    if not root.exists() and not root.is_symlink():
        return []
    if root.is_symlink() or not root.is_dir():
        return [f"{root.name}: a link or no directory"]
    return tree_problems(root)


# fix-3: sites of one repository share their roles.
def repository_of(site_dir: Path) -> Path | None:
    """The site's repository: the nearest directory, the site itself included, that holds a
    `.git` entry (a plain directory, or the file of a worktree); None outside any."""
    for folder in (site_dir, *site_dir.parents):
        if os.path.lexists(folder / ".git"):
            return folder
    return None


def shared_root(site_dir: Path, rel: str, key: str = SITE_ROLES,
                what: str = "shared roles") -> tuple[Path | None, str | None]:
    """The directory `site_roles: <rel>` names, resolved relative to the site without a link
    on the way, inside the site's repository and beside the site: a shared directory is
    another site's as well, so it is reached through plain, committed paths only, as the
    site's own `collections/` is. `key` and `what` name another site.yml key under the same
    rules (`origin`, the origin site). `site_dir` is its real path. One problem, or the path."""
    where = f"{key} {rel}"
    beside = "a shared directory" if key == SITE_ROLES else what
    if os.path.isabs(rel) or rel.startswith("~"):
        return None, f"{where}: an absolute path; a relative path inside the site's repository"
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or not all(p == ".." or COMPONENT.fullmatch(p) for p in parts):
        return None, (f"{where}: a path of plain components (letters, digits, . _ -) and "
                      "`..`, relative to the site")
    repository = repository_of(site_dir)
    if repository is None:
        return None, f"{where}: the site lies in no repository (no .git above it)"
    path = site_dir
    for part in parts:
        path = path.parent if part == ".." else path / part
        if path.is_symlink():
            return None, f"{where}: {path} is a link; no link on the way to {what}"
    if not path.is_relative_to(repository):
        return None, f"{where}: {path} lies outside the site's repository {repository}"
    if site_dir.is_relative_to(path):
        return None, f"{where}: {path} holds the site; {beside} lies beside it"
    if path.is_relative_to(site_dir):
        return None, (f"{where}: {path} lies inside the site; " + (
            f"a site's own roles are its {COLLECTIONS}/" if key == SITE_ROLES
            else f"{beside} lies beside it"))
    if not path.is_dir():
        return None, f"{where}: {path} is no directory"
    return path, None
