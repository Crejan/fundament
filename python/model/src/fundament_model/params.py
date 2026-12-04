"""Typed parameters, one mechanism for every entry that takes them.

A declaration is `name -> {type, choices?, default?, fields?}`; without a default it
is required, and a `record` declares its `fields` in the same form. Service types,
rule packs and deliveries write declarations in their catalogue entry; a role's are
read from its `meta/argument_specs.yml` (`rolespecs`).
A binding gets every declared parameter back, defaults filled in; values are checked
against the declared type and nothing undeclared passes. Role values are keyed
`<role>.<option>` wherever they are written (profile-table classes, hardware and cpu
rows, hosts).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from ._check import DOTTED, Check
from .entities import PARAM_TYPES, ParamSpec, RoleSpec

_MISSING = object()
# Parameter names are keys a role reads, so snake case like a role input.
_PARAM = re.compile(r"[a-z][a-z0-9_]*")
SPEC_KEYS = ("choices", "default", "description", "fields", "signed")
# A service type's required param only its role reads: the model derives nothing from it, so
# a binding may leave it out and each provider host carries a finding instead (the accepted
# rule for a required role option no level sets).
ROLE_ONLY = "role_only"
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
# An argument list option and the flags its role's binding gives: a level giving one as well
# starts the program with it twice, which node_exporter's flag parser refuses (it exits).
_BOUND_FLAGS = {
    "fundament.observability.node_exporter.node_exporter_extra_args":
        re.compile(r"--(no-)?collector\.mountstats(=.*)?"),
}


# By value: an alias is one string, and each use reaches here (a full load budget of aliased
# strings took 197 s). A string holds no secret: a value of a site's model.
@lru_cache(maxsize=4096)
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


# A URL path: unreserved characters per segment, so no `%`, brace, quote or control
# character, and with them no template language of any kind (decision 48, ruling 1).
_URL_PATH = re.compile(r"(/[A-Za-z0-9._~-]+)*")
_PORT = re.compile(r"(:[0-9]{1,5})?")
_URL_CHARS = re.compile(r"[!-~]+")


# A canonical absolute path: plain characters per segment, no empty, . or .. segment, no
# trailing /; it starts with / so it is never an option word (review of fixes 3, S1).
_PATH = re.compile(r"(/[A-Za-z0-9._+-]+)+")


def path_problem(value: str) -> str | None:
    """Why a `path` value is not a canonical absolute path, or None."""
    if not _PATH.fullmatch(value) or any(s in (".", "..") for s in value.split("/")):
        return ("not a canonical absolute path (/ then segments of letters, digits, . _ + -; "
                "no empty, . or .. segment, no trailing /)")
    return None


def _legacy_ipv4(host: str) -> bool:
    """A host name the resolver reads as an IPv4 address although it is no dotted quad:
    `0`, `2130706433`, `0x7f.0.0.1`, `127.1`, `017700000001` (inet_aton's forms)."""
    import socket

    last = host.rsplit(".", 1)[-1]
    if last.isdigit() or last.startswith("0x"):
        return True
    try:
        socket.inet_aton(host)
    except OSError:
        return False
    return True


def _not_remote(ip: Any) -> str | None:
    """Why an address is no remote unicast host, or None; an IPv6 address embedding an
    IPv4 one (mapped, compatible, NAT64, 6to4) is judged by both."""
    import ipaddress

    seen = [ip]
    if ip.version == 6:
        low = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
        if ip.ipv4_mapped is not None or int(ip) >> 32 == 0 \
                or ip in ipaddress.IPv6Network("64:ff9b::/96"):
            seen.append(low)
        if ip.sixtofour is not None:  # 2002:AABB:CCDD::/48 carries AA.BB.CC.DD
            seen.append(ip.sixtofour)
    for each in seen:
        if each.is_loopback or each.is_unspecified or each.is_link_local \
                or each.is_multicast or each.is_reserved:
            return (f"{ip} is not a remote host (loopback, unspecified, link-local, "
                    "multicast or reserved)")
    return None


def url_problem(value: str, signed: bool = False) -> str | None:
    """Why a `url` value is not an https URL a host may fetch from, or None; "" is the
    unset value. A `signed` option, whose role checks a signature over what it fetches,
    admits http too (decision 51)."""
    import ipaddress
    from urllib.parse import urlsplit

    if value == "":
        return None
    # Before urlsplit, which drops tabs and line breaks without a word.
    if not _URL_CHARS.fullmatch(value):
        return "a URL here is printable ASCII without spaces"
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError as exc:
        return f"not a URL ({exc})"
    if parts.scheme != "https" and not (signed and parts.scheme == "http"):
        return ("the scheme is neither https nor http (a signed option)" if signed
                else "the scheme is not https")
    if "?" in value or "#" in value:
        return "a URL here carries no query or fragment"
    netloc = parts.netloc
    if "@" in netloc:
        return "a URL here carries no user info"
    if netloc.startswith("["):
        literal, _, rest = netloc[1:].partition("]")
        try:
            ip: Any = ipaddress.IPv6Address(literal)
        except ValueError:
            return f"[{literal}] is not an IPv6 literal"
    else:
        literal, _, port_text = netloc.partition(":")
        rest = f":{port_text}" if _ else ""
        if not DOTTED.fullmatch(literal):
            return f"{netloc!r} is not a lowercase DNS name or address"
        try:
            ip = ipaddress.IPv4Address(literal)
        except ValueError:
            ip = None
        if ip is None and _legacy_ipv4(literal):
            return (f"{literal} is an IPv4 address in a legacy form (inet_aton reads it); "
                    "write a dotted quad")
        if literal == "localhost" or literal.endswith(".localhost"):
            return f"{literal} is not a remote host"
    if not _PORT.fullmatch(rest) or (port is not None and not 1 <= port <= 65535):
        return f"{netloc!r}: a port is 1..65535"
    if ip is not None and (why := _not_remote(ip)) is not None:
        return why
    path = parts.path
    if not _URL_PATH.fullmatch(path) or any(s in (".", "..") for s in path.split("/")):
        return "the path is /-separated segments of letters, digits, . _ ~ -, no . or .."
    return None


def _foreign(value: Any) -> str | None:
    """The type a `map` value may not hold, or None: YAML's !!set, !!binary, !!omap and dates
    are no data a role can be given, and a set hides its members from every value check."""
    if value is None or isinstance(value, str | int | float | bool):
        return None
    if isinstance(value, list):
        return next((t for t in map(_foreign, value) if t), None)
    if isinstance(value, dict):
        return next((t for k, v in value.items() for t in (_foreign(k), _foreign(v)) if t), None)
    return type(value).__name__


def _foreign_problem(foreign: str) -> str:
    return (f"it holds a {foreign}; a map holds strings, numbers, booleans, nulls, lists and "
            "mappings")


def _value(spec: ParamSpec, value: Any) -> tuple[bool, Any]:
    """(fits, the value with a record's field defaults filled in)."""
    kind = spec.type
    if kind == "str":
        return isinstance(value, str), value
    if kind == "url":
        return isinstance(value, str) and url_problem(value, spec.signed) is None, value
    if kind == "path":
        return isinstance(value, str) and path_problem(value) is None, value
    if kind == "int":
        return isinstance(value, int) and not isinstance(value, bool), value
    if kind == "bool":
        return isinstance(value, bool), value
    if kind == "list":
        return isinstance(value, list) and all(isinstance(v, str) and v for v in value), value
    if kind == "map":
        return (isinstance(value, dict) and all(isinstance(k, str) for k in value)
                and _foreign(value) is None), value
    if kind == "rows":  # a list of mappings, a role's own schema (a list of str is `list`)
        return (isinstance(value, list) and all(isinstance(v, dict) for v in value)
                and _foreign(value) is None), value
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
        why = (url_problem(value, spec.signed) if spec.type == "url" else path_problem(value)
               if spec.type == "path" else None) if isinstance(value, str) else None
        if spec.type == "map" and (foreign := _foreign(value)):
            why = _foreign_problem(foreign)
        c.add(f"{where}: {value!r} is not a {_spelled(spec)}" + (f" ({why})" if why else ""))
    return out


def _spec(c: Check, name: Any, spec: Any, here: str, role_only: bool) -> ParamSpec | None:
    if not (isinstance(name, str) and _PARAM.fullmatch(name)):
        c.add(f"{here}: not a valid parameter name")
        return None
    if not c.mapping(spec, here, ("type",), SPEC_KEYS + ((ROLE_ONLY,) if role_only else ())):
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
    signed = spec.get("signed", False)
    if signed is not False and (kind != "url" or signed is not True):
        c.add(f"{here}: signed: true belongs to a url")
        return None
    marked = spec.get(ROLE_ONLY, False)
    if marked is not False and (marked is not True or "default" in spec):
        c.add(f"{here}: {ROLE_ONLY}: true belongs to a param without a default")
        return None
    out = ParamSpec(name, kind, choices, None, True, fields, signed, marked)
    default = spec.get("default", _MISSING)
    if default is _MISSING:
        return out
    ok, filled = _value(out, default)
    if not ok:
        foreign = _foreign(default) if kind == "map" else None
        c.add(f"{here}: default {default!r} is not a {_spelled(out)}"
              + (f" ({_foreign_problem(foreign)})" if foreign else ""))
        return None
    return ParamSpec(name, kind, choices, filled, False, fields, signed)


def parse_specs(c: Check, raw: Any, where: str, role_only: bool = False) -> dict[str, ParamSpec]:
    """The declarations of a `params` block (or a record's `fields`); `role_only` admits the
    marker, a service type's."""
    out: dict[str, ParamSpec] = {}
    if raw is None:
        return out
    if not isinstance(raw, dict):
        c.add(f"{where} params: a mapping of name to {{type, choices?, default?, fields?}}")
        return out
    for name, spec in raw.items():
        parsed = _spec(c, name, spec, f"{where} param {name}", role_only)
        if parsed is not None:
            out[name] = parsed
    return out


def bind(c: Check, specs: dict[str, ParamSpec], given: Any, where: str,
         unstated: list[str] | None = None) -> dict[str, Any]:
    """A binding's `params` against the declarations: every declared one, defaults filled in.
    A `role_only` param left out is appended to `unstated` and has no value."""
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
            if spec.required and spec.role_only and unstated is not None:
                unstated.append(name)
            elif spec.required:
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


# Inputs a site stated before an entitlement brought their group: the refusal names it.
_ENTITLEMENT_INPUTS = {
    "fundament.network.workstation_network.workstation_network_group": "network-admin",
    "fundament.network.workstation_network.workstation_network_groups": "network-admin"}


def split_key(key: str) -> tuple[str, str]:
    """`<role>.<option>` -> (role, option); a role name has dots, an option none."""
    role, _, option = key.rpartition(".")
    return role, option


def role_values(c: Check, roles: dict[str, RoleSpec], raw: Any, where: str) -> dict[str, Any]:
    """A `params` map of `<role>.<option>` values, each checked against the role's
    declaration; any level, a host included, may set any option its binding does not."""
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
        ent = _ENTITLEMENT_INPUTS.get(str(key))
        whose = (f"; the group is that of entitlement {ent}, which identity.yml maps to a group "
                 "of the site's" if ent else "")
        if spec is None or option not in spec.params:
            c.add((f"{here}: no role in the catalogue declares {key}" if spec is None
                   else f"{here}: role {role} declares no option {option}") + whose)
            continue
        if option in spec.written:
            c.add(f"{here}: {option} is bound: role {role}'s binding or secret slot is its one "
                  "writer, no level sets it" + whose)
            continue
        filled = check_value(c, spec.params[option], value, here)
        if lookup_problem(c, filled, here):  # after filling: a record's field defaults too
            continue
        flag = _BOUND_FLAGS.get(str(key))
        given = [a for a in filled if isinstance(a, str) and flag.fullmatch(a)] if flag else []
        if given:
            c.add(f"{here}: {', '.join(given)} is given by role {role}'s binding on every "
                  "scraped host that mounts NFS; delete it from the value")
            continue
        out[str(key)] = filled
    return out


def spec_defaults(spec: ParamSpec) -> list[Any]:
    """Every default a declaration carries, a record's field defaults included."""
    out = [] if spec.required else [spec.default]
    for field in (spec.fields or {}).values():
        out += spec_defaults(field)
    return out
