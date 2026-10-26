"""Fixtures of the host library tests: everything runs on the controller, nothing binds."""

from __future__ import annotations

import os
import socket
import stat
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGE = ROOT / "python" / "host" / "src" / "fundament_host"


@pytest.fixture
def package_dir() -> Path:
    return PACKAGE


@pytest.fixture
def script(tmp_path: Path):
    """Write an executable shell script and return its absolute path."""
    def make(name: str, body: str) -> str:
        path = tmp_path / name
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)
    return make


@pytest.fixture
def loopback():
    """A listening loopback socket on an ephemeral port, or a skip when the sandbox refuses."""
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
    except PermissionError as exc:
        sock.close()
        pytest.skip(f"the sandbox refuses binding a local port: {exc}")
    sock.listen(8)
    yield sock
    sock.close()


@pytest.fixture
def umask_077():
    old = os.umask(0o077)
    yield
    os.umask(old)
