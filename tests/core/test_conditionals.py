"""Every conditional of the product collections yields a boolean.

ansible-core 2.19 and later refuse a `when`, `that`, `until`, `changed_when` or `failed_when`
whose result is not a boolean ("Conditionals must have a boolean result"), and only when the
task runs: a list that is truthy when non-empty fails on the host, not in a test. This reads
every task file, handler, role `meta/` and playbook, parses each conditional as ansible does
(a bare expression in ansible's own Jinja environment) and decides its type from the tree.

Boolean is: a constant `true`/`false`, a comparison (`in` included), a test (`is ...`), `not`,
`| bool`, `and`/`or`/`x if c else y` over booleans, `| default(d)` of a boolean with a boolean
`d`, the attributes below, and a variable whose every binding is boolean: a role option of
`type: bool`, or a `set_fact`, `vars` or `vars/main.yml` value that is one boolean expression.
Anything else (a bare list, string or dict, `default([])`, a `register`, a loop variable, a
template inside the expression) is a finding.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from jinja2 import nodes
from jinja2.exceptions import TemplateSyntaxError
from jinja2.parser import Parser

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT / "collections" / "ansible_collections" / "fundament"
KEYS = frozenset({"when", "that", "until", "changed_when", "failed_when"})

# Booleans whatever the variables hold.
MAGIC = frozenset({"ansible_check_mode", "ansible_diff_mode"})
RESULT_ATTRS = frozenset({"changed", "failed", "skipped"})
STAT_ATTRS = frozenset({"exists", "isdir", "isreg", "islnk", "executable"})
BOOL_FILTERS = frozenset({"bool", "ansible.builtin.bool"})
DEFAULT_FILTERS = frozenset({"default", "d", "ansible.builtin.default"})
BOOL_METHODS = frozenset({"startswith", "endswith"})
SET_FACT = frozenset({"set_fact", "ansible.builtin.set_fact"})

BOOL_TAG = "tag:yaml.org,2002:bool"


def _environment():
    from ansible._internal._templating._jinja_bits import AnsibleEnvironment

    return AnsibleEnvironment()


def _files(*kinds: str) -> list[Path]:
    """The YAML files of every product collection under playbooks/, meta/ and the role
    directories named."""
    out = []
    for collection in sorted(p for p in PRODUCT.iterdir() if not p.name.startswith(".")):
        out += sorted(collection.glob("playbooks/**/*.yml")) + sorted(collection.glob("meta/*.yml"))
        for kind in kinds:
            out += sorted(collection.glob(f"roles/*/{kind}/**/*.yml"))
    return out


def _documents(path: Path):
    return [d for d in yaml.compose_all(path.read_text()) if d is not None]


def _pairs(node):
    """Every (key, value) node pair of every mapping under node."""
    if isinstance(node, yaml.MappingNode):
        for key, value in node.value:
            yield key, value
            yield from _pairs(value)
    elif isinstance(node, yaml.SequenceNode):
        for value in node.value:
            yield from _pairs(value)


def _bindings() -> dict[str, list]:
    """Every name the product binds, to its value nodes; True or False for a role option of
    type bool or not, None for a register or a loop variable."""
    found: dict[str, list] = {}
    for spec in sorted(PRODUCT.glob("*/roles/*/meta/argument_specs.yml")):
        options = yaml.safe_load(spec.read_text())["argument_specs"]["main"].get("options") or {}
        for name, option in options.items():
            found.setdefault(name, []).append(option.get("type") == "bool")
    for path in _files("tasks", "handlers", "vars"):
        for document in _documents(path):
            if path.parent.name == "vars" and isinstance(document, yaml.MappingNode):
                for key, value in document.value:
                    found.setdefault(key.value, []).append(value)
            for key, value in _pairs(document):
                if key.value in SET_FACT | {"vars"} and isinstance(value, yaml.MappingNode):
                    for name, bound in value.value:
                        if name.value != "cacheable":
                            found.setdefault(name.value, []).append(bound)
                elif key.value in ("register", "loop_var") and isinstance(value, yaml.ScalarNode):
                    found.setdefault(value.value, []).append(None)
    return found


def _is_bool(node: nodes.Node, names: set[str]) -> bool:
    if isinstance(node, nodes.Const):
        return isinstance(node.value, bool)
    if isinstance(node, (nodes.Compare, nodes.Test, nodes.Not)):
        return True
    if isinstance(node, (nodes.And, nodes.Or)):
        return _is_bool(node.left, names) and _is_bool(node.right, names)
    if isinstance(node, nodes.CondExpr):
        return (node.expr2 is not None and _is_bool(node.expr1, names)
                and _is_bool(node.expr2, names))
    if isinstance(node, nodes.Filter):
        if node.name in DEFAULT_FILTERS:
            return (node.node is not None and _is_bool(node.node, names)
                    and all(_is_bool(a, names) for a in node.args[:1]))
        return node.name in BOOL_FILTERS
    if isinstance(node, nodes.Name):
        return node.name in MAGIC or node.name in names
    if isinstance(node, nodes.Call):
        return isinstance(node.node, nodes.Getattr) and node.node.attr in BOOL_METHODS
    if isinstance(node, nodes.Getattr):
        return node.attr in RESULT_ATTRS or (
            node.attr in STAT_ATTRS and isinstance(node.node, nodes.Getattr)
            and node.node.attr == "stat")
    return False


def _yields_bool(source: str, names: set[str], environment) -> bool:
    """The conditional parsed as ansible compiles it (Environment.compile_expression), a
    template inside it a syntax error, is boolean."""
    parser = Parser(environment, source, state="variable")
    try:
        expression = parser.parse_expression()
    except TemplateSyntaxError:
        return False
    return parser.stream.eos and _is_bool(expression, names)


def _binds_bool(value, names: set[str], environment) -> bool:
    """A bound value is boolean: a YAML boolean, or one `{{ }}` and nothing around it, which
    ansible renders to the expression's native value."""
    if value is None or isinstance(value, bool):
        return bool(value)
    if not isinstance(value, yaml.ScalarNode):
        return False
    if value.tag == BOOL_TAG:
        return True
    try:
        body = environment.parse(value.value).body
    except TemplateSyntaxError:
        return False
    return (len(body) == 1 and isinstance(body[0], nodes.Output) and len(body[0].nodes) == 1
            and not isinstance(body[0].nodes[0], nodes.TemplateData)
            and _is_bool(body[0].nodes[0], names))


def _boolean_names(environment) -> set[str]:
    bindings, names = _bindings(), set(MAGIC)
    while more := {n for n, values in bindings.items() if n not in names
                   and all(_binds_bool(v, names, environment) for v in values)}:
        names |= more
    return names


def _conditionals():
    """(path, line, key, node) of every conditional, once per place in the file."""
    seen = set()
    for path in _files("tasks", "handlers", "meta"):
        for document in _documents(path):
            for key, value in _pairs(document):
                if key.value not in KEYS:
                    continue
                for item in value.value if isinstance(value, yaml.SequenceNode) else [value]:
                    place = (path, item.start_mark.line, item.start_mark.column, key.value)
                    if place not in seen:
                        seen.add(place)
                        yield path.relative_to(ROOT), item.start_mark.line + 1, key.value, item


def _boolean(item, names: set[str], environment) -> bool:
    """A conditional's node: a YAML boolean, or a string expression that yields one."""
    if not isinstance(item, yaml.ScalarNode):
        return False
    return item.tag == BOOL_TAG or (item.tag == "tag:yaml.org,2002:str"
                                    and _yields_bool(item.value, names, environment))


@pytest.mark.xfail(strict=True, reason="the conditionals are made boolean per collection next")
def test_every_conditional_is_a_boolean():
    environment = _environment()
    names = _boolean_names(environment)
    conditionals = list(_conditionals())
    assert len(conditionals) > 1000, "the scan no longer reads the collections"
    found = [f"{path}:{line} {key}: {getattr(item, 'value', '<not a string>')}"
             for path, line, key, item in conditionals
             if not _boolean(item, names, environment)]
    assert not found, "\n".join(found)


@pytest.mark.parametrize(("source", "boolean"), [
    ("_gone_users or _gone_groups", False),
    ("_gone_users | length > 0 or _gone_groups | length > 0", True),
    ("_job.finished", False),
    ("_job is finished", True),
    ("_seen | default([])", False),
    ("_probe.stat.exists | default(false)", True),
    ("{{ _probe is changed }}", False),
])
def test_the_check_tells_a_boolean_from_a_truthy_value(source, boolean):
    assert _yields_bool(source, set(MAGIC), _environment()) is boolean
