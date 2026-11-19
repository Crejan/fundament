"""YAML reading for model files."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any

import yaml

from .errors import ModelError

# libyaml's parser where PyYAML was built with it (a wheel without it lacks CSafeLoader): the
# pure-Python one was most of a cold product catalogue.
_SAFE = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


class _StrictLoader(_SAFE):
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

class UnsafeText(str):
    """A `!unsafe` value of a role's file: Ansible never renders it."""


class RoleLoader(_SAFE):
    """A role's YAML as the role-surface check reads it, Ansible's two tags included."""


RoleLoader.add_constructor("!unsafe", lambda loader, node: UnsafeText(loader.construct_scalar(node))
                           if isinstance(node, yaml.ScalarNode) else UnsafeText(""))
RoleLoader.add_constructor("!vault", lambda loader, node: str(loader.construct_scalar(node)))

# A site's YAML file is small: the product's largest catalogue file is 14 KB, no fixture model
# file reaches 100 KB. At this size a file costs some ten seconds and some 400 MB to compose, so
# no commit stops a reader, the process that holds the store included, for longer.
MAX_BYTES = 1 << 20
# Scalar characters at each alias use: room for a file's own text and as much again. A reader
# that lexes each use (lookup_shaped) spends about a second per MiB.
MAX_CHARS = 2 << 20
# Aliases counted at every use: far above any model file or role, far below what hangs a
# reader that walks the tree (an alias bomb).
MAX_NODES = 100_000
# Levels a document nests, aliases followed: a site's YAML nests a few, and every later walker
# recurses (yaml.dump of a site role's params fails from about 330).
MAX_DEPTH = 64
# A role's meta/ file, read at every load whether a row names the role or not: the product's
# largest is 5.3 KB. One blob per role must not cost a whole MAX_BYTES each.
MAX_META_BYTES = 64 << 10
# All of a site's YAML one load reads: the fixture is 20 KB, a site of a thousand hosts some
# MiB. Composing costs up to 6 s per MiB, in the runner and again in the child that holds the
# store, so this holds a load to under a minute however many files a commit adds.
MAX_LOAD_BYTES = 8 << 20
_LOAD: ContextVar[list | None] = ContextVar("fundament_model_yaml_load", default=None)


@contextmanager
def load_budget(site_dir: Path) -> Iterator[None]:
    """While this holds, the reader counts the bytes it reads under `site_dir`."""
    token = _LOAD.set([site_dir, 0])
    try:
        yield
    finally:
        _LOAD.reset(token)


def _spend(path: Any, size: int) -> None:
    load = _LOAD.get()
    if load is None or not isinstance(path, Path) or not path.is_relative_to(load[0]):
        return
    load[1] += size
    if load[1] > MAX_LOAD_BYTES:
        raise ValueError(f"this file takes the load to {load[1]} bytes of the site's YAML, over "
                         f"its budget of {MAX_LOAD_BYTES}")


def _expanded(node: yaml.Node, sizes: dict[int, tuple[int, int, int]], open_: set[int]
              ) -> tuple[int, int, int]:
    """(nodes, scalar characters, height) of `node` with its aliases expanded."""
    if id(node) in sizes:
        return sizes[id(node)]
    if id(node) in open_:
        raise ValueError("an alias refers to a node that contains it")
    open_.add(id(node))
    nodes, chars, height = 1, len(node.value) if isinstance(node, yaml.ScalarNode) else 0, 0
    children: Any = ()
    if isinstance(node, yaml.SequenceNode):
        children = node.value
    elif isinstance(node, yaml.MappingNode):
        children = [n for pair in node.value for n in pair]
        for key, _ in node.value:  # a key lands in problems and report lines as it stands
            if isinstance(key, yaml.ScalarNode) and ("\n" in key.value or "\0" in key.value):
                raise ValueError(f"the key {key.value[:60]!r} holds a newline or a NUL")
    for child in children:
        more, text, high = _expanded(child, sizes, open_)
        nodes, chars, height = nodes + more, chars + text, max(height, high + 1)
    if nodes > MAX_NODES:
        raise ValueError(f"it expands to more than {MAX_NODES} nodes through its aliases")
    if chars > MAX_CHARS:
        raise ValueError(f"it expands to more than {MAX_CHARS} characters through its aliases")
    open_.discard(id(node))
    sizes[id(node)] = nodes, chars, height
    return nodes, chars, height


def _deepest(node: yaml.Node, sizes: dict[int, tuple[int, int, int]]) -> str:
    """The first keys on the way to the deepest level: they name the option."""
    keys: list[str] = []
    while len(keys) < 8 and sizes[id(node)][2]:
        if isinstance(node, yaml.MappingNode):
            key, node = max(node.value, key=lambda pair: sizes[id(pair[1])][2])
            keys.append(str(getattr(key, "value", "?"))[:60])
        else:
            node = max(node.value, key=lambda child: sizes[id(child)][2])
    return ".".join(keys)


def load_bounded(path: Any, loader_class: type = _StrictLoader, ceiling: int = MAX_BYTES) -> Any:
    """The one reader of a site's YAML (a test holds every other parser call to this): the
    bytes against a ceiling and the load's budget before anything is parsed, then the composed
    document against its limits before it is built. An empty file is None. Raises OSError,
    yaml.YAMLError, or ValueError for a limit, bad UTF-8 and a value no type holds."""
    with path.open("rb") as handle:
        raw = handle.read(ceiling + 1)
    if len(raw) > ceiling:
        raise ValueError(f"more than {ceiling} bytes; this file is smaller")
    _spend(path, len(raw))
    loader = loader_class(raw.decode("utf-8"))
    loader.name = str(path)
    try:
        node = loader.get_single_node()
        if node is None:
            return None
        sizes: dict[int, tuple[int, int, int]] = {}
        if _expanded(node, sizes, set())[2] > MAX_DEPTH:
            raise ValueError(f"it nests deeper than {MAX_DEPTH} levels, under "
                             f"{_deepest(node, sizes)}")
        return loader.construct_document(node)
    except RecursionError:
        raise ValueError("it nests too deep") from None
    finally:
        loader.dispose()


def read_yaml(path: Path, ceiling: int = MAX_BYTES) -> Any:
    """The data of one model file; an empty file is None. Every failure names the file."""
    try:
        return load_bounded(path, ceiling=ceiling)
    except OSError as exc:
        raise ModelError([f"{path}: {exc.strerror}"]) from exc
    except yaml.YAMLError as exc:
        raise ModelError([f"{path}: not YAML: {exc}"]) from exc
    except ValueError as exc:
        raise ModelError([f"{path}: {exc}"]) from exc
