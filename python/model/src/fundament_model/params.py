"""Typed parameters, one mechanism for every catalogue entry that takes them.

A service type or a rule pack declares `params: name -> {type, choices?, default?}`;
a declaration without a default is required. A binding (a service, a pack in
`observability.yml`) sets `params:` and gets every declared one back, defaults
filled in. Values are checked against the declared type; nothing undeclared passes.
"""

from __future__ import annotations

import re
from typing import Any

from ._check import Check
from .entities import PARAM_TYPES, ParamSpec

_MISSING = object()
# Parameter names are keys a role reads, so snake case like a role input.
_PARAM = re.compile(r"^[a-z][a-z0-9_]*$")


def _fits(spec_type: str, choices: tuple | None, value: Any) -> bool:
    if spec_type == "str":
        return isinstance(value, str) and bool(value)
    if spec_type == "int":
        return isinstance(value, int) and not isinstance(value, bool)
    if spec_type == "bool":
        return isinstance(value, bool)
    if spec_type == "list":
        return isinstance(value, list) and all(isinstance(v, str) and v for v in value)
    if spec_type == "map":
        return isinstance(value, dict) and all(isinstance(k, str) for k in value)
    return value in (choices or ())  # enum


def parse_specs(c: Check, raw: Any, where: str) -> dict[str, ParamSpec]:
    """The declarations of a catalogue entry's `params` block."""
    out: dict[str, ParamSpec] = {}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        c.add(f"{where} params: a mapping of name to {{type, choices?, default?}}")
        return out
    for name, spec in raw.items():
        here = f"{where} param {name}"
        if not (isinstance(name, str) and _PARAM.match(name)):
            c.add(f"{here}: not a valid parameter name")
            continue
        if not c.mapping(spec, here, ("type",), ("choices", "default", "description")):
            continue
        kind = c.text(spec, "type", here, choices=PARAM_TYPES)
        if kind is None:
            continue
        choices = spec.get("choices")
        if (kind == "enum") != (choices is not None):
            c.add(f"{here}: choices belong to an enum, and an enum has them")
            continue
        if choices is not None:
            if not isinstance(choices, list) or not choices or not all(
                    isinstance(v, (str, int)) and not isinstance(v, bool) for v in choices):
                c.add(f"{here}: choices is a non-empty list of strings or numbers")
                continue
            choices = tuple(choices)
        default = spec.get("default", _MISSING)
        if default is not _MISSING and not _fits(kind, choices, default):
            c.add(f"{here}: default {default!r} is not a {kind}"
                  f"{' of ' + ', '.join(map(str, choices)) if choices else ''}")
            continue
        out[name] = ParamSpec(name, kind, choices, None if default is _MISSING else default,
                              default is _MISSING)
    return out


def bind(c: Check, specs: dict[str, ParamSpec], given: Any, where: str) -> dict[str, Any]:
    """A binding's `params` against the declarations: every declared one, defaults filled in."""
    if given is None:
        given = {}
    if not isinstance(given, dict):
        c.add(f"{where}: params is a mapping of name to value")
        return {}
    unknown = sorted(str(k) for k in given if k not in specs)
    if unknown:
        c.add(f"{where}: unknown param(s) {', '.join(unknown)} "
              f"(declared: {', '.join(specs) or 'none'})")
    out: dict[str, Any] = {}
    for name, spec in specs.items():
        if name not in given:
            if spec.required:
                c.add(f"{where}: param {name} is required ({spec.type}, no default)")
            else:
                out[name] = spec.default
            continue
        value = given[name]
        if not _fits(spec.type, spec.choices, value):
            c.add(f"{where}: param {name} {value!r} is not a {spec.type}"
                  f"{' of ' + ', '.join(map(str, spec.choices)) if spec.choices else ''}")
            continue
        out[name] = value
    return out
