"""Kinds: the contract of a slot, checked on every read and write, never stored with the value.

| kind | value | bytes |
|---|---|---|
| text | str, one line | UTF-8; one trailing newline is stripped on read |
| record | dict of str to str | JSON object, keys sorted, every value a string |
| hash | str, a modular crypt string | UTF-8 |
| blob | bytes | as given |

Every error names the ref and the rule, never the value.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .errors import KindError

KINDS = ("text", "record", "hash", "blob")
_B64 = r"[./0-9A-Za-z]"
# The schemes a current system writes; MD5 ($1$), DES and anything without $id$ are refused.
_HASHES = {
    "y": re.compile(rf"^\$y\${_B64}+\${_B64}+\${_B64}{{43}}$"),
    "6": re.compile(rf"^\$6\$(rounds=\d+\$)?{_B64}{{1,16}}\${_B64}{{86}}$"),
    "5": re.compile(rf"^\$5\$(rounds=\d+\$)?{_B64}{{1,16}}\${_B64}{{43}}$"),
    "2b": re.compile(rf"^\$2b\$\d\d\${_B64}{{53}}$"),
    "2y": re.compile(rf"^\$2y\$\d\d\${_B64}{{53}}$"),
}
_SCHEME = re.compile(r"^\$([0-9a-z]+)\$")


def _fail(ref: str | None, kind: str, rule: str) -> KindError:
    return KindError(f"{ref or 'value'}: {kind}: {rule}")


def _line(ref: str | None, kind: str, value: Any) -> str:
    if not isinstance(value, str):
        raise _fail(ref, kind, f"expected a string, got {type(value).__name__}")
    if value.endswith("\n"):
        value = value[:-1]
    if not value:
        raise _fail(ref, kind, "empty")
    for char, name in (("\r", "a carriage return"), ("\0", "a NUL"), ("\n", "an inner newline")):
        if char in value:
            raise _fail(ref, kind, f"contains {name}")
    return value


def _hash(ref: str | None, value: Any) -> str:
    value = _line(ref, "hash", value)
    scheme = _SCHEME.match(value)
    if not scheme:
        raise _fail(ref, "hash", "not a modular crypt string ($id$...)")
    pattern = _HASHES.get(scheme.group(1))
    if pattern is None:
        raise _fail(ref, "hash", f"scheme ${scheme.group(1)}$ is not one of "
                    + " ".join(f"${s}$" for s in _HASHES))
    if not pattern.match(value):
        raise _fail(ref, "hash", f"malformed ${scheme.group(1)}$ fields")
    return value


def _record(ref: str | None, value: Any) -> dict[str, str]:
    if not isinstance(value, dict) or not value:
        raise _fail(ref, "record", "expected a non-empty mapping")
    for key, item in value.items():
        if not isinstance(key, str) or not key:
            raise _fail(ref, "record", "every key is a non-empty string")
        if not isinstance(item, str):
            raise _fail(ref, "record", f"field {key!r} is not a string "
                        f"({type(item).__name__}); every value is quoted")
    return dict(value)


def _kind(kind: str) -> str:
    if kind not in KINDS:
        raise KindError(f"kind {kind!r} is not one of {', '.join(KINDS)}")
    return kind


def encode(kind: str, value: Any, *, ref: str | None = None) -> bytes:
    """The stored bytes of a value of `kind`."""
    if _kind(kind) == "blob":
        if not isinstance(value, bytes | bytearray) or not value:
            raise _fail(ref, kind, "expected non-empty bytes")
        return bytes(value)
    if kind == "record":
        data = json.dumps(_record(ref, value), sort_keys=True, ensure_ascii=False)
        return (data + "\n").encode()
    text = _hash(ref, value) if kind == "hash" else _line(ref, kind, value)
    return text.encode()


def decode(kind: str, data: bytes, *, ref: str | None = None) -> Any:
    """The value of `kind` in stored bytes; raises KindError when they break the kind."""
    if not isinstance(data, bytes | bytearray):
        raise _fail(ref, _kind(kind), f"expected bytes, got {type(data).__name__}")
    if _kind(kind) == "blob":
        if not data:
            raise _fail(ref, kind, "empty")
        return bytes(data)
    try:
        text = bytes(data).decode("utf-8")
    except UnicodeDecodeError:
        raise _fail(ref, kind, "not UTF-8") from None
    if kind == "record":
        try:
            value = json.loads(text)
        except ValueError:
            raise _fail(ref, kind, "not a JSON object") from None
        return _record(ref, value)
    return _hash(ref, text) if kind == "hash" else _line(ref, kind, text)


def normalise(kind: str, data: bytes, *, ref: str | None = None) -> bytes:
    """Imported bytes in their stored form: checked, then encoded byte-stable."""
    return encode(kind, decode(kind, data, ref=ref), ref=ref)
