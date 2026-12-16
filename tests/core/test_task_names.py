"""The names a task uses that only a real run resolves: a check run skips the task or reports no
change, so a name that no longer exists stops the first real run. Static: every role's task and
handler files, every playbook and the task files beside the playbooks. A path or name built from
a variable is judged as far as its fixed text goes (`{{ x }}.j2` must match `*.j2`) and one that
starts with a variable is not judged."""

from __future__ import annotations

import glob
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COLLECTIONS = ROOT / "collections" / "ansible_collections"
PRODUCT = COLLECTIONS / "fundament"
TASK_LISTS = ("block", "rescue", "always", "tasks", "pre_tasks", "post_tasks", "handlers")
EXPRESSION_KEYS = {"when", "failed_when", "changed_when", "until", "that"}
VARIABLE = re.compile(r"\{\{.*?\}\}|\{%.*?%\}", re.S)

ROLE_DIRS = sorted(p for c in PRODUCT.glob("*/roles") for p in c.iterdir()
                   if p.is_dir() and not p.name.startswith("."))
PLAYBOOKS = sorted(PRODUCT.glob("*/playbooks/*.yml"))
PLAYBOOK_TASKS = sorted(PRODUCT.glob("*/playbooks/tasks/**/*.yml"))
# (task file, directory its relative names are looked up from: the role or the playbooks).
TASK_FILES = ([(f, r) for r in ROLE_DIRS for kind in ("tasks", "handlers")
               for f in sorted((r / kind).glob("**/*.yml"))]
              + [(f, next(p for p in f.parents if p.name == "playbooks"))
                 for f in PLAYBOOKS + PLAYBOOK_TASKS])
UNJUDGED: list[str] = []


def _data(path: Path):
    return yaml.safe_load(path.read_text()) or []


def _items(node):
    """Every dict of a task list, plays and blocks included, depth first."""
    if isinstance(node, list):
        for item in node:
            yield from _items(item)
    elif isinstance(node, dict):
        yield node
        for key in TASK_LISTS:
            yield from _items(node.get(key))


def _action(task: dict, *names: str):
    """The argument of the task's action among `names` (short or ansible.builtin), or None."""
    for key, value in task.items():
        if isinstance(key, str) and key.removeprefix("ansible.builtin.") in names:
            return value
    return None


def _arg(value, key: str):
    """A free-form string is the module's `key`."""
    if isinstance(value, dict):
        return value.get(key)
    return value if isinstance(value, str) else None


def _found(name: str, places: list[Path], where: str) -> bool | None:
    """Whether `name` is a file in one of `places`; None where it starts with a variable."""
    if not isinstance(name, str) or name.startswith(("/", "~")):
        return None
    if name.startswith("{{"):
        UNJUDGED.append(f"{where}: {name}")
        return None
    pattern = VARIABLE.sub("*", name)
    return any(glob.glob(str(place / pattern)) for place in places)


def _role_dir(name: str, base: Path) -> Path | None:
    """A role by name: `<namespace>.<collection>.<role>`, or a role of the base's collection."""
    parts = name.split(".")
    if len(parts) == 3:
        return COLLECTIONS / parts[0] / parts[1] / "roles" / parts[2]
    if len(parts) == 1:
        collection = next(p for p in (base, *base.parents) if (p / "galaxy.yml").exists())
        return collection / "roles" / name
    return None


def _role_names(path: Path):
    """Every role a file names: include_role, import_role, a play's roles, meta dependencies."""
    for item in _items(_data(path)):
        for key in ("include_role", "import_role"):
            if (spec := _action(item, key)) is not None:
                yield _arg(spec, "name")
        for role in item.get("roles") or []:
            yield role.get("role") or role.get("name") if isinstance(role, dict) else role


def _missing_file(task: dict, path: Path, base: Path):
    """The (action, name) of each file the task names that is nowhere it is looked up."""
    here = path.parent
    lookups = []
    for action, source in (("copy", "files"), ("unarchive", "files"), ("template", "templates")):
        spec = _action(task, action)
        if isinstance(spec, dict) and spec.get("src") and not spec.get("remote_src"):
            lookups.append((action, spec["src"], source))
    if (spec := _action(task, "script")) is not None:
        command = _arg(spec, "cmd")
        lookups.append(("script", command.split()[0] if isinstance(command, str) and command
                        else None, "files"))
    for action, source in (("include_vars", "vars"), ("include_tasks", "tasks"),
                           ("import_tasks", "tasks")):
        if (spec := _action(task, action)) is not None:
            lookups.append((action, _arg(spec, "file"), source))
            if isinstance(spec, dict) and spec.get("dir"):
                lookups.append((action, spec["dir"], source))
    for action, name, source in lookups:
        if name is None:
            continue
        places = [here, here / source, base, base / source]
        if source == "vars":
            places.append(base / "defaults")
        if _found(name, places, f"{path.relative_to(ROOT)} {action}") is False:
            yield action, name
    for key in ("include_role", "import_role"):
        spec = _action(task, key)
        if not isinstance(spec, dict) or not spec.get("name") or "{{" in spec["name"]:
            continue
        role = _role_dir(spec["name"], base)
        for arg, folder in (("tasks_from", "tasks"), ("vars_from", "vars"),
                            ("defaults_from", "defaults"), ("handlers_from", "handlers")):
            name = spec.get(arg)
            if name is None or role is None:
                continue
            stem = VARIABLE.sub("*", str(name))
            suffixed = ([stem] if stem.endswith((".yml", ".yaml"))
                        else [f"{stem}.yml", f"{stem}.yaml"])
            if not any(glob.glob(str(role / folder / s)) for s in suffixed):
                yield f"{key} {spec['name']} {arg}", name


def test_every_file_a_task_names_exists():
    """The source of copy, template, script and unarchive, the file of include_vars, include_tasks
    and import_tasks, and the tasks_from, vars_from, defaults_from and handlers_from of a role
    that include_role or import_role runs: a missing one stops the task only when it runs."""
    missing = []
    for path, base in TASK_FILES:
        for task in _items(_data(path)):
            missing += [f"{path.relative_to(ROOT)}: {action} {name}"
                        for action, name in _missing_file(task, path, base)]
        if path in PLAYBOOKS:
            for play in _data(path):
                target = play.get("import_playbook") if isinstance(play, dict) else None
                if isinstance(target, str) and not target.startswith("{{") \
                        and not (path.parent / target).exists():
                    missing.append(f"{path.relative_to(ROOT)}: import_playbook {target}")
    assert missing == []


def test_every_role_a_task_or_meta_includes_exists():
    """A role that include_role, import_role, a play's roles or a role's meta dependencies name."""
    missing = []
    for path, base in TASK_FILES:
        for name in _role_names(path):
            if isinstance(name, str) and "{{" not in name:
                role = _role_dir(name, base)
                if role is None or not role.is_dir():
                    missing.append(f"{path.relative_to(ROOT)}: {name}")
    for role_dir in ROLE_DIRS:
        meta = role_dir / "meta" / "main.yml"
        for dependency in (yaml.safe_load(meta.read_text()) or {}).get("dependencies") or [] \
                if meta.exists() else []:
            name = dependency.get("role") or dependency.get("name") \
                if isinstance(dependency, dict) else dependency
            if isinstance(name, str) and "{{" not in name:
                role = _role_dir(name, role_dir)
                if role is None or not role.is_dir():
                    missing.append(f"{role_dir.relative_to(ROOT)}/meta/main.yml: {name}")
    assert missing == []


# -- the modules, filters, tests and lookups -------------------------------------------


def test_every_module_a_playbook_task_file_names_resolves():
    """The roles' own files are loaded by test_roles and the playbooks by
    test_playbooks_load; the task files beside the playbooks, which a play includes by name and
    no syntax check reads, go through the same loader: it refuses a module or an action it cannot
    resolve, and an import_tasks whose file is not there."""
    from ansible.inventory.manager import InventoryManager
    from ansible.parsing.dataloader import DataLoader
    from ansible.playbook.helpers import load_list_of_blocks
    from ansible.playbook.play import Play
    from ansible.vars.manager import VariableManager
    from collection_loader import init_collections

    init_collections()
    loader = DataLoader()
    manager = VariableManager(loader=loader, inventory=InventoryManager(loader=loader,
                                                                        sources="localhost,"))
    play = Play.load({"hosts": "all", "gather_facts": False}, variable_manager=manager,
                     loader=loader)
    failed = []
    for path in PLAYBOOK_TASKS:
        try:
            load_list_of_blocks(loader.load_from_file(str(path), trusted_as_template=True),
                                play=play, variable_manager=manager, loader=loader)
        except Exception as error:
            failed.append(f"{path.relative_to(ROOT)}: {str(error).splitlines()[0]}")
    assert failed == []


FILTER = re.compile(r"\|\s*(\w+\.\w+\.\w+)")
TEST = re.compile(r"\bis\s+(?:not\s+)?(\w+\.\w+\.\w+)")
LOOKUP = re.compile(r"\b(?:lookup|query|q)\(\s*['\"]([\w.]+)['\"]")


def _expressions(node, key=None):
    """The strings of a YAML tree that are Jinja: those with a delimiter, and the bare
    expressions of when, failed_when, changed_when, until and assert's that."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _expressions(v, k)
    elif isinstance(node, list):
        for v in node:
            yield from _expressions(v, key)
    elif isinstance(node, str) and (key in EXPRESSION_KEYS or VARIABLE.search(node)):
        yield node


def _template_expressions(path: Path):
    text = re.sub(r"\{#.*?#\}", "", path.read_text(), flags=re.S)
    yield from VARIABLE.findall(text)


def test_every_collection_filter_test_and_lookup_a_template_names_resolves():
    """A filter or test written with its full collection name, and every lookup or query by
    name, in a task, a default, a variable, a playbook or a template."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.plugins.loader import lookup_loader
    from ansible.template import Templar
    from collection_loader import init_collections

    init_collections()
    environment = Templar(loader=DataLoader()).environment

    def known(table, name):
        try:
            table[name]
        except Exception:
            return False
        return True

    unknown = set()
    for base in [*ROLE_DIRS, *PRODUCT.glob("*/playbooks")]:
        for path in sorted(base.rglob("*")):
            if path.parent.name == "__pycache__" or not path.is_file():
                continue
            if path.suffix in (".yml", ".yaml"):
                expressions = [e for d in _yaml_docs(path) for e in _expressions(d)]
            elif path.suffix in (".j2", ".jinja2") or path.parent.name == "templates":
                expressions = list(_template_expressions(path))
            else:
                continue
            for expression in expressions:
                found = [(environment.filters, n) for n in FILTER.findall(expression)]
                found += [(environment.tests, n) for n in TEST.findall(expression)]
                found += [(None, n) for n in LOOKUP.findall(expression)]
                for table, name in found:
                    ok = (lookup_loader.find_plugin_with_context(name).resolved
                          if table is None else known(table, name))
                    if not ok:
                        unknown.add(f"{path.relative_to(ROOT)}: {name}")
    assert sorted(unknown) == []


def _yaml_docs(path: Path):
    try:
        return list(yaml.safe_load_all(path.read_text()))
    except yaml.YAMLError:
        return []
