"""Derived values memoised per loaded site: a site does not change after `load_site`, and
the loader's checks, the findings and every reader after them ask the same questions."""

from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any


def _hashable(value: Any) -> Any:
    return tuple(value) if isinstance(value, list) else value


def _copy(value: Any) -> Any:
    """A fresh outer container, so a caller that extends or updates what it got does not
    change what the next caller gets."""
    if isinstance(value, list | dict | set):
        return value.copy()
    if isinstance(value, tuple):
        return tuple(_copy(v) for v in value)
    return value


def per_site[F: Callable[..., Any]](fn: F) -> F:
    """`fn(site, *args)` computed once per site and arguments, kept in `site.cache`; a raised
    error is not kept. A list argument counts as its tuple."""
    name = f"{fn.__module__}.{fn.__qualname__}"

    @functools.wraps(fn)
    def memoised(site: Any, *args: Any, **kwargs: Any) -> Any:
        key = (name, tuple(_hashable(a) for a in args),
               tuple(sorted((k, _hashable(v)) for k, v in kwargs.items())))
        try:
            found = site.cache[key]
        except KeyError:
            found = site.cache[key] = fn(site, *args, **kwargs)
        return _copy(found)

    return memoised  # type: ignore[return-value]
