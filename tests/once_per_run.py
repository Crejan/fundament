"""A fixture value built once for the whole run, not once on every worker that gets one of its
tests. A module-scoped fixture runs once per worker; the landing run spreads the tests of a slow
file over every worker (tests/conftest.py), so a fixture that runs real plays was paid by each of
them."""

from __future__ import annotations

import fcntl
import os
import pickle
from collections.abc import Callable
from pathlib import Path

import pytest


def once_per_run[T](tmp_path_factory: pytest.TempPathFactory, name: str,
                    build: Callable[[Path], T]) -> T:
    """`build(directory)` runs once under a lock, in a directory every worker's temporary
    directory sits beside; the others read what it returned (a value that pickles). A build that
    raises leaves nothing, so the next worker that asks builds again and fails the same way."""
    base = tmp_path_factory.getbasetemp()
    shared = (base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base) / f"once-{name}"
    shared.mkdir(exist_ok=True)
    with open(shared / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        result = shared / "result.pickle"
        if result.exists():
            return pickle.loads(result.read_bytes())
        value = build(shared / "work")
        result.write_bytes(pickle.dumps(value))
        return value
