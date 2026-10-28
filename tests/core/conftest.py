"""Fixtures of the core collection tests: the role on disk, ansible's loader and templar."""

from __future__ import annotations

import os
import socket
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COLLECTION = ROOT / "collections" / "ansible_collections" / "fundament" / "core"
ROLE = COLLECTION / "roles" / "host_kit"

# Ansible writes its local temp at import time; the Makefile points it here as well.
os.environ.setdefault("ANSIBLE_LOCAL_TEMP", str(ROOT / ".cache" / "ansible-tmp"))
os.environ.setdefault("ANSIBLE_REMOTE_TMP", str(ROOT / ".cache" / "ansible-tmp"))


@pytest.fixture(scope="session")
def role() -> Path:
    return ROLE


@pytest.fixture(scope="session")
def collection() -> Path:
    return COLLECTION


@pytest.fixture(scope="session")
def argument_spec() -> dict:
    return yaml.safe_load((ROLE / "meta" / "argument_specs.yml").read_text())


@pytest.fixture(scope="session")
def defaults() -> dict:
    return yaml.safe_load((ROLE / "defaults" / "main.yml").read_text())


@pytest.fixture(scope="session")
def role_vars() -> dict:
    return yaml.safe_load((ROLE / "vars" / "main.yml").read_text())


@pytest.fixture(scope="session")
def tasks():
    """The tasks of a role file as ansible loads them (expressions trusted), by name prefix."""
    from ansible.parsing.dataloader import DataLoader

    loader = DataLoader()
    files = {name: loader.load_from_file(str(ROLE / "tasks" / f"{name}.yml"),
                                         trusted_as_template=True)
             for name in ("main", "env", "restart_stale")}

    def find(file: str, prefix: str) -> dict:
        matches = [task for task in files[file] if str(task.get("name", "")).startswith(prefix)]
        assert len(matches) == 1, (prefix, [t.get("name") for t in matches])
        return matches[0]

    return find


@pytest.fixture
def render():
    """Render a trusted expression with the given variables through ansible's templar."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    def do(value, **variables):
        return Templar(loader=DataLoader(), variables=variables).template(value)

    return do


@pytest.fixture
def can_bind() -> bool:
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
    except PermissionError:
        return False
    finally:
        sock.close()
    return True

