"""YAML reading for model files."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .errors import ModelError


class _StrictLoader(yaml.SafeLoader):
    """SafeLoader that refuses a key written twice: PyYAML keeps the last one
    silently, and two rows on one index is exactly what a table must not hide."""


def _mapping(loader: _StrictLoader, node: yaml.MappingNode, deep: bool = False) -> Any:
    seen: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            duplicate = key in seen
            seen.add(key)
        except TypeError:
            continue  # an unhashable key fails in construct_mapping with its own message
        if duplicate:
            raise ModelError([f"{loader.name}:{key_node.start_mark.line + 1}: "
                              f"key {key!r} written twice"])
    return yaml.SafeLoader.construct_mapping(loader, node, deep)


_StrictLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)

# What a document may expand to, aliases counted at every use: far above any model file or
# role, far below what hangs a reader that walks the tree (an alias bomb in site data).
MAX_NODES = 100_000


def _expanded(node: yaml.Node, sizes: dict[int, int], open_: set[int]) -> int:
    if id(node) in sizes:
        return sizes[id(node)]
    if id(node) in open_:
        raise ValueError("an alias refers to a node that contains it")
    open_.add(id(node))
    size = 1
    if isinstance(node, yaml.SequenceNode):
        size += sum(_expanded(n, sizes, open_) for n in node.value)
    elif isinstance(node, yaml.MappingNode):
        size += sum(_expanded(k, sizes, open_) + _expanded(v, sizes, open_)
                    for k, v in node.value)
    if size > MAX_NODES:
        raise ValueError(f"it expands to more than {MAX_NODES} nodes through its aliases")
    open_.discard(id(node))
    sizes[id(node)] = size
    return size


def expansion_problem(node: yaml.Node | None) -> str | None:
    """Why a composed document may not be walked as a tree, or None."""
    if node is None:
        return None
    try:
        _expanded(node, {}, set())
    except ValueError as exc:
        return str(exc)
    except RecursionError:
        return "it nests too deep"
    return None


def read_yaml(path: Path) -> Any:
    """The data of one model file; an empty file is None."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ModelError([f"{path}: {exc.strerror}"]) from exc
    loader = _StrictLoader(text)
    loader.name = str(path)
    try:
        node = loader.get_single_node()
        if (problem := expansion_problem(node)) is not None:
            raise ModelError([f"{path}: {problem}"])
        return None if node is None else loader.construct_document(node)
    except yaml.YAMLError as exc:
        raise ModelError([f"{path}: not YAML: {exc}"]) from exc
    except RecursionError:
        raise ModelError([f"{path}: it nests too deep"]) from None
    finally:
        loader.dispose()
