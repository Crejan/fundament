"""`files.atomic_write`: the mode is explicit, a failure leaves the target as it was."""

from __future__ import annotations

import os
import stat

import pytest

from fundament_host import files
from fundament_host.files import atomic_write


def _mode(path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def test_text_is_0644_under_umask_077(tmp_path, umask_077):
    target = tmp_path / "out.prom"
    atomic_write(target, "text\n")
    assert target.read_text() == "text\n" and _mode(target) == 0o644
    assert os.listdir(tmp_path) == ["out.prom"]


def test_bytes_at_a_requested_mode(tmp_path):
    target = tmp_path / "key"
    atomic_write(target, b"\x00\xff", mode=0o600)
    assert target.read_bytes() == b"\x00\xff" and _mode(target) == 0o600


def test_failure_removes_the_temp_file_and_keeps_the_target(tmp_path, monkeypatch):
    target = tmp_path / "out"
    target.write_text("old")

    def fail(fd):
        raise OSError("disk full")

    monkeypatch.setattr(files.os, "fsync", fail)
    with pytest.raises(OSError):
        atomic_write(target, "new")
    assert target.read_text() == "old"
    assert os.listdir(tmp_path) == ["out"]


