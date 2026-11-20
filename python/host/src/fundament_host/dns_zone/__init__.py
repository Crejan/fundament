"""A zone a source fills: the sync job and its source adapters.

The contract between them is an exec: `fundament-dns-source-<driver> <settings>` prints a
JSON list of `{name, type, value}` on stdout and exits 0, or exits nonzero. A name is
relative to the zone, `@` the apex. A new source is one adapter.
"""

from __future__ import annotations

import ipaddress
import json
import re
from typing import Any

from ..settings import load_settings

RECORD_TYPES = ("A", "AAAA", "CNAME")
_LABEL = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
_NAME = re.compile(rf"{_LABEL}(\.{_LABEL})*")
# The settings the role writes per zone, /etc/fundament/dns-zone/<service>.json.
SCHEMA: dict[str, Any] = {
    "zone": str, "ttl": int, "nameserver": str, "driver": str, "zone_file": str,
    "state_file": str, "nsd_conf": str, "source": dict,
}


def settings(path: str) -> dict[str, Any]:
    return load_settings(path, SCHEMA)


def record(raw: Any) -> tuple[str, str, str] | str:
    """A source's row as (name, type, value), or why it is not one."""
    if not isinstance(raw, dict) or set(raw) != {"name", "type", "value"}:
        return f"{raw!r}: not {{name, type, value}}"
    name = str(raw["name"]).strip().lower().rstrip(".") or "@"
    kind, value = str(raw["type"]).upper(), str(raw["value"]).strip()
    if name != "@" and not _NAME.fullmatch(name):
        return f"{name!r}: no relative DNS name"
    if kind not in RECORD_TYPES:
        return f"{name}: type {kind} is none of {', '.join(RECORD_TYPES)}"
    if kind == "CNAME":
        value = value.lower().rstrip(".")
        if not _NAME.fullmatch(value):
            return f"{name}: {value!r} is no DNS name"
        return name, kind, f"{value}."
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return f"{name}: {value!r} is no address"
    if address.version != (4 if kind == "A" else 6):
        return f"{name}: {value} is no IPv{4 if kind == 'A' else 6} address"
    return name, kind, str(address)


def dump(records: list[dict[str, str]]) -> str:
    return json.dumps(records, sort_keys=True)
