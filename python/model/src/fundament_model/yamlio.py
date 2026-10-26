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


def read_yaml(path: Path) -> Any:
    """The data of one model file; an empty file is None."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ModelError([f"{path}: {exc.strerror}"]) from exc
    loader = _StrictLoader(text)
    loader.name = str(path)
    try:
        return loader.get_single_data()
    except yaml.YAMLError as exc:
        raise ModelError([f"{path}: not YAML: {exc}"]) from exc
    finally:
        loader.dispose()
