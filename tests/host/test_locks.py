"""`locks`: a holder named to the loser, release truncates, nothing inherits the descriptor."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time

import pytest

from fundament_host import locks
from fundament_host.locks import EXIT_BUSY, LockBusy, lock
from fundament_host.names import UNIT_ENV


def test_holder_record_names_unit_and_pid(tmp_path, monkeypatch):
    path = tmp_path / "x.lock"
    monkeypatch.setenv(UNIT_ENV, "job.service")
    with lock(path, wait_sec=0) as held:
        assert held.held
        assert path.read_text() == f"job.service pid {os.getpid()}\n"
        assert not os.get_inheritable(held._fd)
    assert path.read_text() == ""
    assert not held.held
    held.release()


def test_holder_falls_back_to_argv0(tmp_path, monkeypatch):
    monkeypatch.delenv(UNIT_ENV, raising=False)
    monkeypatch.setattr(sys, "argv", ["/usr/local/bin/prog", "--x"])
    with lock(tmp_path / "x.lock", wait_sec=0):
        assert (tmp_path / "x.lock").read_text().startswith("prog pid ")


def test_second_taker_is_told_the_holder(tmp_path, caplog):
    path = tmp_path / "x.lock"
    with lock(path, wait_sec=0), caplog.at_level(logging.INFO):
        started = time.monotonic()
        with pytest.raises(LockBusy) as info:
            lock(path, wait_sec=0.3)
        assert time.monotonic() - started < 2
    assert f"pid {os.getpid()}" in info.value.holder
    assert info.value.path == str(path) and info.value.wait_sec == 0.3
    assert "waiting up to 0.3 s" in caplog.text
    assert EXIT_BUSY == 75


def test_wait_succeeds_when_the_holder_releases(tmp_path):
    path = tmp_path / "x.lock"
    child = subprocess.Popen(
        [sys.executable, "-c",
         "import sys, time; from fundament_host.locks import lock\n"
         "with lock(sys.argv[1], wait_sec=0): print('held', flush=True); time.sleep(0.6)",
         str(path)], stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline() == "held\n"
        started = time.monotonic()
        with lock(path, wait_sec=5):
            assert 0.3 < time.monotonic() - started < 4
    finally:
        child.wait(timeout=10)


def test_empty_record_at_the_end_of_the_wait_earns_one_more_try(tmp_path, monkeypatch):
    path = tmp_path / "x.lock"
    held = lock(path, wait_sec=0)
    os.ftruncate(held._fd, 0)
    tries = []
    real = locks._try

    def spy(fd):
        taken = real(fd)
        tries.append(taken)
        if len(tries) == 1:
            held.release()
        return taken

    monkeypatch.setattr(locks, "_try", spy)
    lock(path, wait_sec=0).release()
    assert tries == [False, True]


def test_flock_1_shares_the_lock_and_names_itself(tmp_path):
    """The shell side: `exec 9<>file; flock 9; echo name >&9` is seen by a Python taker."""
    flock = shutil.which("flock")
    if flock is None:
        pytest.skip("flock(1) is not installed on this controller")
    path = tmp_path / "x.lock"
    child = subprocess.Popen(
        ["sh", "-c", 'exec 9<>"$1"; flock 9; printf "shell pid $$\n" >&9; '
                     'echo held; read line; : >"$1"', "sh", str(path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline() == "held\n"
        with pytest.raises(LockBusy) as info:
            lock(path, wait_sec=0)
        assert info.value.holder.startswith("shell pid ")
        child.stdin.write("go\n")
        child.stdin.close()
        child.wait(timeout=10)
        lock(path, wait_sec=0).release()
    finally:
        if child.poll() is None:
            child.kill()


def test_descriptor_is_closed_on_failure(tmp_path):
    path = tmp_path / "x.lock"
    with lock(path, wait_sec=0):
        before = len(os.listdir("/dev/fd"))
        with pytest.raises(LockBusy):
            lock(path, wait_sec=0)
        assert len(os.listdir("/dev/fd")) == before
