"""Fixtures of the secret store tests: a store over in-memory providers, no model."""

from __future__ import annotations

from pathlib import Path

import pytest
from secret_fakes import SLOTS, build_store

from fundament_secrets import Store


@pytest.fixture
def make_store(tmp_path: Path):
    def make(slots=SLOTS, routes=(), entities=None, shared=None):
        return build_store(tmp_path / "site", slots, routes, entities, shared)
    return make


@pytest.fixture
def store(make_store) -> Store:
    return make_store()
