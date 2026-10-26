"""Ask ZFS through a bound `Tool`; failure semantics are the tool's.

A hung `zfs list` once read as "no datasets" and published a green backup of nothing: a
timeout raises whatever default the caller named.
"""

from __future__ import annotations

from typing import Any

from ._missing import NO_DEFAULT
from .query import CommandFailed, Tool


def datasets(tool: Tool, root: str, *, depth: int | None = None,
             default: Any = NO_DEFAULT) -> list[str]:
    """`zfs list -H -o name -r [-d depth] root`: the dataset and its descendants."""
    args: list[Any] = ["list", "-H", "-o", "name", "-r"]
    if depth is not None:
        args += ["-d", depth]
    return tool.lines(*args, root, default=default)


def newest_snapshot(tool: Tool, dataset: str, *, prefix: str = "",
                    default: Any = NO_DEFAULT) -> str | None:
    """The newest snapshot of the dataset itself whose name starts with `prefix`, or None."""
    try:
        lines = tool.lines("list", "-H", "-t", "snapshot", "-o", "name", "-s", "creation",
                           "-d", 1, dataset)
    except CommandFailed as failure:
        return Tool._take(default, failure)
    matching = [line for line in lines
                if line.startswith(dataset + "@") and line.split("@", 1)[1].startswith(prefix)]
    return matching[-1] if matching else None
