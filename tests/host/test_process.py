"""`process`: resolution over the system path, stdin, deadlines, the bounded reap."""

from __future__ import annotations

import io
import os
import signal
import subprocess
import sys
import time

import pytest

from fundament_host import process
from fundament_host.process import NOT_RUN, TIMED_OUT, Result, run, which


def test_which_resolves_bare_names_over_the_system_path_only(monkeypatch):
    monkeypatch.setenv("PATH", "/nonexistent")
    assert which("sh") in ("/bin/sh", "/usr/bin/sh")
    assert which("surely-not-installed-anywhere") is None


def test_which_refuses_a_path():
    assert which("/bin/sh") is None
    assert which("bin/sh") is None
    assert which("") is None


def test_run_reads_both_streams_and_normalises_line_ends():
    result = run(["sh", "-c", "printf 'a\\r\\nb\\rc\\n'; echo err >&2"], timeout=10)
    assert result.ok
    assert result.stdout == "a\nb\nc\n"
    assert result.stderr == "err\n"
    assert result.returncode == 0 and result.started and not result.timed_out


def test_run_relative_path_is_refused():
    with pytest.raises(ValueError):
        run(["bin/sh", "-c", "true"], timeout=1)


def test_run_not_installed_is_not_run_not_started():
    result = run(["surely-not-installed-anywhere"], timeout=1)
    assert result == Result(NOT_RUN, "", "surely-not-installed-anywhere: not installed",
                            False, False)
    assert not result.ok


def test_run_exec_refused_is_not_run(tmp_path):
    plain = tmp_path / "plain"
    plain.write_text("not executable")
    result = run([str(plain)], timeout=1)
    assert result.returncode == NOT_RUN and not result.started
    assert str(plain) in result.stderr


def test_run_stdin_is_devnull_without_input():
    result = run(["sh", "-c", "cat; echo done"], timeout=5)
    assert result.ok and result.stdout == "done\n"


def test_run_input_reaches_stdin_text_and_bytes_and_large():
    assert run(["cat"], timeout=5, input="secret\n").stdout == "secret\n"
    assert run(["cat"], timeout=5, input=b"raw").stdout == "raw"
    big = "x" * (3 * 1024 * 1024) + "\n"
    result = run(["sh", "-c", "wc -c"], timeout=20, input=big)
    assert result.ok and result.stdout.strip() == str(len(big))


def test_run_input_to_a_child_that_stops_reading_is_not_an_error():
    result = run(["sh", "-c", "exit 3"], timeout=5, input="y" * (1024 * 1024))
    assert result.started and result.returncode == 3 and not result.timed_out


def test_run_exit_124_from_the_child_is_not_a_timeout():
    result = run(["sh", "-c", "exit 124"], timeout=5)
    assert result.returncode == TIMED_OUT and not result.timed_out and result.started


def test_run_signalled_child_reports_negative_signal():
    result = run(["sh", "-c", "kill -TERM $$"], timeout=5)
    assert result.returncode == -signal.SIGTERM and not result.timed_out


def test_run_ends_when_the_child_exits_although_a_grandchild_holds_the_pipe():
    started = time.monotonic()
    result = run(["sh", "-c", "(sleep 3) & echo hi"], timeout=10)
    assert result.ok and result.stdout == "hi\n"
    assert time.monotonic() - started < 2


def test_run_deadline_kills_the_whole_group():
    started = time.monotonic()
    result = run(["sh", "-c", "sleep 20 & echo $! ; wait"], timeout=0.5)
    assert result.timed_out and result.returncode == TIMED_OUT and not result.abandoned
    assert time.monotonic() - started < 3
    grandchild = int(result.stdout.strip())
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        try:
            os.kill(grandchild, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        raise AssertionError("the grandchild outlived the deadline")


def test_run_opt_out_of_session_kills_the_child_alone():
    result = run(["sh", "-c", "sleep 20"], timeout=0.3, start_new_session=False)
    assert result.timed_out


def test_run_echo_receives_stderr_live_on_top_of_capture():
    echo = io.StringIO()
    result = run(["sh", "-c", "echo one >&2; echo out"], timeout=5, echo=echo)
    assert result.stderr == "one\n" and echo.getvalue() == "one\n" and result.stdout == "out\n"


def test_run_env_is_passed():
    result = run(["sh", "-c", "echo $MARK"], timeout=5, env={"MARK": "set"})
    assert result.stdout == "set\n"


def test_run_exception_kills_the_child(monkeypatch):
    class Boom(io.StringIO):
        def write(self, text):
            raise RuntimeError("echo failed")

    spawned = []
    real = subprocess.Popen

    class Spy(real):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            spawned.append(self)

    monkeypatch.setattr(process.subprocess, "Popen", Spy)
    with pytest.raises(RuntimeError):
        run(["sh", "-c", "echo x >&2; sleep 20"], timeout=10, echo=Boom())
    child = spawned[0]
    assert child.returncode == -signal.SIGKILL
    assert child.stdout.closed and child.stderr.closed


def test_run_abandons_an_unkillable_child_after_the_grace(monkeypatch):
    # Python cannot make a child that ignores SIGKILL; the kill is a no-op stand-in.
    spawned = []
    real = subprocess.Popen

    class Spy(real):
        def __init__(self, *args, **kw):
            super().__init__(*args, **kw)
            spawned.append(self)

    monkeypatch.setattr(process.subprocess, "Popen", Spy)
    monkeypatch.setattr(process, "_kill", lambda child, own_session: None)
    monkeypatch.setattr(process, "REAP_GRACE_SEC", 0.3)
    started = time.monotonic()
    try:
        result = run(["sh", "-c", "sleep 20"], timeout=0.2)
        elapsed = time.monotonic() - started
        child = spawned[0]
        assert result.timed_out and result.abandoned and result.returncode == TIMED_OUT
        assert elapsed < 1.5
        assert child.returncode is None
        assert child.stdout.closed and child.stderr.closed
    finally:
        for child in spawned:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            child.wait(timeout=5)


def test_run_reaped_child_is_marked_not_abandoned():
    result = run(["sh", "-c", "sleep 20"], timeout=0.2)
    assert result.timed_out and not result.abandoned


def test_timeout_has_no_default_and_must_be_finite_and_positive():
    with pytest.raises(TypeError):
        run(["true"])  # type: ignore[call-arg]
    for bad in (float("inf"), float("nan"), 0, -1, "inf"):
        with pytest.raises(ValueError):
            run(["true"], timeout=bad)


def test_run_keeps_at_most_the_limit_of_each_stream():
    """A child writing far past the limit costs the caller no memory: the rest is read
    and dropped (review of the identity client, finding 8)."""
    code = "import sys; sys.stdout.write('x' * 1000000); sys.stderr.write('y' * 1000000)"
    result = run([sys.executable, "-c", code], timeout=30, limit=1000)
    assert result.ok
    assert (result.stdout, result.stderr) == ("x" * 1000, "y" * 1000)
    assert run([sys.executable, "-c", "print('short')"], timeout=30, limit=1000).stdout == \
        "short\n"
