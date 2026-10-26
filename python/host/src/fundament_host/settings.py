"""Two configuration channels and no third: the unit's environment and one schema'd file.

`env` is for what a unit passes in `Environment=`; `load_settings` reads the one settings
file of a program against the schema that lives with the program. A default in a schema
may only be harmless: a missing file switches the dangerous thing off, never on.
"""

from __future__ import annotations

import copy
import json
import logging
import os
import sys
from typing import Any

from ._missing import NO_DEFAULT

_log = logging.getLogger(__name__)

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}
_TYPES: tuple[type, ...] = (str, int, float, bool, list, dict)


class SettingsError(ValueError):
    """A settings file that does not meet its schema; one line per failure."""


def _fail(message: str) -> None:
    print(message, file=sys.stderr, flush=True)
    raise SystemExit(1)


def env(name: str, default: Any = NO_DEFAULT) -> Any:
    """A value from the environment, coerced to the default's type.

    Unset or empty is a copy of the default; unset without a default, or a value the type
    refuses, is one error line and exit 1, never a traceback and never a silent "".
    """
    raw = os.environ.get(name, "")
    if raw == "":
        if default is NO_DEFAULT:
            _fail(f"{name}: not set")
        return copy.deepcopy(default)
    if default is NO_DEFAULT or isinstance(default, str):
        return raw
    if isinstance(default, bool):
        word = raw.strip().lower()
        if word in _TRUE:
            return True
        if word in _FALSE:
            return False
        _fail(f"{name}: {raw!r} is not a boolean word")
    if isinstance(default, int):
        try:
            return int(raw.strip())
        except ValueError:
            _fail(f"{name}: {raw!r} is not an integer")
    if isinstance(default, float):
        try:
            return float(raw.strip())
        except ValueError:
            _fail(f"{name}: {raw!r} is not a number")
    if isinstance(default, list):
        return [item.strip() for item in raw.split(",") if item.strip()]
    return raw


def _schema_entry(key: str, spec: Any) -> tuple[type, Any]:
    if isinstance(spec, tuple):
        if len(spec) != 2:
            raise TypeError(f"schema {key}: expected (type, default)")
        kind, default = spec
    else:
        kind, default = spec, NO_DEFAULT
    if kind not in _TYPES:
        raise TypeError(f"schema {key}: {kind!r} is not one of str int float bool list dict")
    if default is not NO_DEFAULT and not _conforms(default, kind):
        raise TypeError(f"schema {key}: default {default!r} is not a {kind.__name__}")
    return kind, default


def _conforms(value: Any, kind: type) -> bool:
    if kind is bool:
        return isinstance(value, bool)
    if kind in (int, float):
        if isinstance(value, bool):
            return False
        return isinstance(value, int) if kind is int else isinstance(value, int | float)
    return isinstance(value, kind)


def load_settings(path: str | os.PathLike, schema: dict[str, Any]) -> dict[str, Any]:
    """The JSON object at `path`, validated against `schema`, defaults filled in.

    Schema: `key -> type` (required) or `key -> (type, default)`. Unknown keys, wrong
    types and missing required keys are reported together, one line each. A missing or
    unreadable file is one warning and the defaults when every key has one, else an error.
    """
    entries = {key: _schema_entry(key, spec) for key, spec in schema.items()}
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as exc:
        _log.warning("%s: %s; using defaults", path, exc)
        required = [key for key, (_kind, default) in entries.items() if default is NO_DEFAULT]
        if required:
            raise SettingsError(
                "\n".join(f"{path}: {key}: required and no file to read it from"
                          for key in required)) from None
        return {key: copy.deepcopy(default) for key, (_kind, default) in entries.items()}
    problems = [f"{path}: {key}: unknown key" for key in data if key not in entries]
    result: dict[str, Any] = {}
    for key, (kind, default) in entries.items():
        if key not in data:
            if default is NO_DEFAULT:
                problems.append(f"{path}: {key}: missing")
            else:
                result[key] = copy.deepcopy(default)
            continue
        value = data[key]
        if not _conforms(value, kind):
            problems.append(f"{path}: {key}: expected {kind.__name__}, got "
                            f"{type(value).__name__} {value!r}")
            continue
        result[key] = copy.deepcopy(value)
    if problems:
        raise SettingsError("\n".join(problems))
    return result
