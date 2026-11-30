"""Round-trip YAML for the model files a command edits: comments, order and quoting survive."""

from __future__ import annotations

import io
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.comments import CommentedMap, CommentedSeq


def _yaml() -> YAML:
    y = YAML(typ="rt")
    y.preserve_quotes = True
    y.width = 4096  # a long description stays on its line
    y.indent(mapping=2, sequence=4, offset=2)
    return y


def load(text: str) -> Any:
    return _yaml().load(text)


def dump(data: Any) -> str:
    out = io.StringIO()
    _yaml().dump(data, out)
    return out.getvalue()


def flow(mapping: dict[str, Any]) -> CommentedMap:
    """A mapping written on one line, `{key: value, ...}`, the attachment tables' shape."""
    out = CommentedMap(mapping)
    out.fa.set_flow_style()
    return out


def block_seq(items: list[Any]) -> CommentedSeq:
    return CommentedSeq(items)
