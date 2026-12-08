"""A role reads no name of its own that nothing sets.

A misspelled input stays unseen until the task runs, and under no_log not even then. Held for
the names a role owns, `<role>_*` and its private `_*` ones: each read in a task, handler,
template, default or var is an option, a default, a var, or bound by the role itself."""

from __future__ import annotations

from pathlib import Path

import jinja2
import pytest
import yaml
from jinja2 import nodes

PRODUCT = Path(__file__).resolve().parents[2] / "collections" / "ansible_collections" / "fundament"
ROLES = sorted(p for p in PRODUCT.glob("*/roles/*") if p.is_dir())
CONDITIONALS = {"when", "changed_when", "failed_when", "until", "that"}
ENVIRONMENT = jinja2.Environment(extensions=["jinja2.ext.do", "jinja2.ext.loopcontrols"])
# (role, name) -> why nothing in the role sets it.
EXEMPT = {
    ("host_kit", "host_kit_unit"): "the argument of tasks/restart_stale.yml, the including "
                                   "task's to pass",
    ("nut", "nut_fast_cadence"): "a known fault: the task that reads the live timer is missing",
}


class _Loader(yaml.SafeLoader):
    pass


_Loader.add_multi_constructor("!", lambda loader, suffix, node: None)


def _name(role: Path) -> str:
    return f"{role.parent.parent.name}.{role.name}"


def _jinja(source: str, read: set[str], bound: set[str]) -> None:
    for node in ENVIRONMENT.parse(source).find_all(nodes.Name):
        (read if node.ctx == "load" else bound).add(node.name)


def _walk(node, read: set[str], bound: set[str], key: str = "") -> None:
    if isinstance(node, dict):
        for name, value in node.items():
            word = str(name).rsplit(".", 1)[-1]
            if word in ("set_fact", "vars") and isinstance(value, dict):
                bound.update(map(str, value))
            elif word in ("register", "loop_var", "index_var"):
                bound.add(str(value))
            _walk(value, read, bound, word)
    elif isinstance(node, list):
        for value in node:
            _walk(value, read, bound, key)
    elif isinstance(node, str):
        if "{{" in node or "{%" in node:
            _jinja(node, read, bound)
        elif key in CONDITIONALS:
            _jinja("{{ (" + node + ") }}", read, bound)


def _unset(role: Path) -> set[str]:
    read: set[str] = set()
    bound: set[str] = set()
    spec = yaml.safe_load((role / "meta" / "argument_specs.yml").read_text())
    for entry in spec["argument_specs"].values():
        bound.update(entry.get("options") or {})
    for folder in ("defaults", "vars", "tasks", "handlers"):
        for path in (role / folder).rglob("*.yml"):
            data = yaml.load(path.read_text(), _Loader)
            if folder in ("defaults", "vars"):
                bound.update(data or {})
            _walk(data, read, bound)
    for path in (role / "templates").rglob("*"):
        if path.is_file():
            _jinja(path.read_text(), read, bound)
    own = (f"{role.name}_", "_")
    return {name for name in read - bound if name.startswith(own)}


@pytest.mark.parametrize("role", ROLES, ids=_name)
def test_a_role_reads_no_name_of_its_own_that_nothing_sets(role):
    unset = _unset(role)
    exempt = {name for owner, name in EXEMPT if owner == role.name}
    assert unset - exempt == set(), "read, and set by nothing in the role"
    assert exempt - unset == set(), "an exemption that no longer applies"
