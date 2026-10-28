"""Typed parameters, one mechanism for every entry that takes them.

A declaration is `name -> {type, choices?, default?, fields?}`; without a default it
is required, and a `record` declares its `fields` in the same form. Service types,
rule packs and deliveries write declarations in their catalogue entry; a role's are
read from its `meta/argument_specs.yml` into `catalogue/roles.yml` (`rolespecs`).
A binding gets every declared parameter back, defaults filled in; values are checked
against the declared type and nothing undeclared passes. Role values are keyed
`<role>.<option>` wherever they are written (profile-table classes, hardware and cpu
rows, hosts).
"""

from __future__ import annotations

import re
from typing import Any

from ._check import Check
from .entities import PARAM_TYPES, ParamSpec, RoleSpec

_MISSING = object()
# Parameter names are keys a role reads, so snake case like a role input.
_PARAM = re.compile(r"^[a-z][a-z0-9_]*$")
SPEC_KEYS = ("choices", "default", "description", "fields")
# What makes a param value a lookup once a role renders it: a secret is bound by the slot
# model (the projection's own lookups), never by a site value (decision 46, ruling 3).
# The value is tokenized by Jinja's own lexer, so a region ends where Jinja ends it (a `}}`
# inside a string literal does not): a `name` token lookup, query or q that is not an
# attribute (after `.`) is refused, whatever the call's position or argument, since the
# argument can be concatenated into the plugin's name. A value Jinja cannot tokenize is
# refused (fail closed), and so is Ansible's `#jinja2:` override header, which changes
# the delimiters this lexer assumes.
_LOOKUP_NAMES = frozenset({"lookup", "query", "q"})
_OVERRIDE = "#jinja2:"
SECRET_PLUGIN = "fundament.core.secret"


def _lexed_lookup(text: str) -> bool:
    from jinja2 import Environment, TemplateSyntaxError

    previous = None
    try:
        for _line, kind, token in Environment().lex(text):
            if kind == "whitespace":
                continue
            if kind == "name" and token in _LOOKUP_NAMES and previous != ("operator", "."):
                return True
            previous = (kind, token)
    except TemplateSyntaxError:
        return True
    return False


def lookup_shaped(value: Any) -> bool:
    """A string, or any string inside a list or mapping (keys included), that names a
    lookup as Jinja tokenizes it, cannot be tokenized, carries Ansible's override header,
    or names the secret plugin anywhere."""
    if isinstance(value, str):
        return SECRET_PLUGIN in value or _OVERRIDE in value or _lexed_lookup(value)
    if isinstance(value, dict):
        return any(lookup_shaped(k) or lookup_shaped(v) for k, v in value.items())
    if isinstance(value, list | tuple):
        return any(lookup_shaped(v) for v in value)
    return False


def lookup_problem(c: Check, value: Any, where: str) -> bool:
    """Record the refusal of a lookup-shaped value; True when it was one."""
    if lookup_shaped(value):
        c.add(f"{where}: the value is a lookup expression; a secret is bound by the slot "
              "model, never by a param")
        return True
    return False


def _value(spec: ParamSpec, value: Any) -> tuple[bool, Any]:
    """(fits, the value with a record's field defaults filled in)."""
    kind = spec.type
    if kind == "str":
        return isinstance(value, str), value
    if kind == "int":
        return isinstance(value, int) and not isinstance(value, bool), value
    if kind == "bool":
        return isinstance(value, bool), value
    if kind == "list":
        return isinstance(value, list) and all(isinstance(v, str) and v for v in value), value
    if kind == "map":
        return isinstance(value, dict) and all(isinstance(k, str) for k in value), value
    if kind == "record":
        fields = spec.fields or {}
        if not isinstance(value, dict) or not set(value) <= set(fields):
            return False, value
        out = {}
        for name, field in fields.items():
            if name not in value:
                if field.required:
                    return False, value
                out[name] = field.default
                continue
            ok, out[name] = _value(field, value[name])
            if not ok:
                return False, value
        return True, out
    return value in (spec.choices or ()), value  # enum


def _spelled(spec: ParamSpec) -> str:
    if spec.type == "record":
        return f"record of {', '.join(spec.fields or {}) or 'no fields'}"
    if spec.choices:
        return f"enum of {', '.join(map(str, spec.choices))}"
    return spec.type


def check_value(c: Check, spec: ParamSpec, value: Any, where: str) -> Any:
    """`value` against `spec`, filled in; a problem names the spelled type."""
    ok, out = _value(spec, value)
    if not ok:
        c.add(f"{where}: {value!r} is not a {_spelled(spec)}")
    return out


def _spec(c: Check, name: Any, spec: Any, here: str) -> ParamSpec | None:
    if not (isinstance(name, str) and _PARAM.match(name)):
        c.add(f"{here}: not a valid parameter name")
        return None
    if not c.mapping(spec, here, ("type",), SPEC_KEYS):
        return None
    kind = c.text(spec, "type", here, choices=PARAM_TYPES)
    if kind is None:
        return None
    choices = spec.get("choices")
    if (kind == "enum") != (choices is not None):
        c.add(f"{here}: choices belong to an enum, and an enum has them")
        return None
    if choices is not None:
        if not isinstance(choices, list) or not choices or not all(
                isinstance(v, (str, int)) and not isinstance(v, bool) for v in choices):
            c.add(f"{here}: choices is a non-empty list of strings or numbers")
            return None
        choices = tuple(choices)
    fields = spec.get("fields")
    if (kind == "record") != (fields is not None):
        c.add(f"{here}: fields belong to a record, and a record has them")
        return None
    if fields is not None:
        fields = parse_specs(c, fields, here)
    out = ParamSpec(name, kind, choices, None, True, fields)
    default = spec.get("default", _MISSING)
    if default is _MISSING:
        return out
    ok, filled = _value(out, default)
    if not ok:
        c.add(f"{here}: default {default!r} is not a {_spelled(out)}")
        return None
    return ParamSpec(name, kind, choices, filled, False, fields)


def parse_specs(c: Check, raw: Any, where: str) -> dict[str, ParamSpec]:
    """The declarations of a `params` block (or a record's `fields`)."""
    out: dict[str, ParamSpec] = {}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        c.add(f"{where} params: a mapping of name to {{type, choices?, default?, fields?}}")
        return out
    for name, spec in raw.items():
        parsed = _spec(c, name, spec, f"{where} param {name}")
        if parsed is not None:
            out[name] = parsed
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
        ok, value = _value(spec, given[name])
        if not ok:
            c.add(f"{where}: param {name} {given[name]!r} is not a {_spelled(spec)}")
            continue
        out[name] = value
    return out


def split_key(key: str) -> tuple[str, str]:
    """`<role>.<option>` -> (role, option); a role name has dots, an option none."""
    role, _, option = key.rpartition(".")
    return role, option


def role_values(c: Check, roles: dict[str, RoleSpec], raw: Any, where: str,
                per_host: bool = False) -> dict[str, Any]:
    """A `params` map of `<role>.<option>` values, each checked against the role's
    declaration; `per_host` admits only the options the role declares per host."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        c.add(f"{where}: params is a mapping of <role>.<option> to value")
        return {}
    out: dict[str, Any] = {}
    for key, value in raw.items():
        here = f"{where} param {key}"
        role, option = split_key(str(key))
        spec = roles.get(role)
        if spec is None or option not in spec.params:
            c.add(f"{here}: no role in roles.yml declares {key}" if spec is None
                  else f"{here}: role {role} declares no option {option}")
            continue
        if per_host and option not in spec.per_host:
            c.add(f"{here}: role {role} does not declare {option} per host (meta/fundament.yml "
                  "per_host); a host sets only those")
            continue
        filled = check_value(c, spec.params[option], value, here)
        if lookup_problem(c, filled, here):  # after filling: a record's field defaults too
            continue
        out[str(key)] = filled
    return out


def spec_defaults(spec: ParamSpec) -> list[Any]:
    """Every default a declaration carries, a record's field defaults included."""
    out = [] if spec.required else [spec.default]
    for field in (spec.fields or {}).values():
        out += spec_defaults(field)
    return out
