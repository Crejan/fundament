"""Converge settings, the run directory, the run lock."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import sys
import textwrap
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from secret_fakes import sandboxed

from fundament_cli.converge.errors import Refused, Unavailable
from fundament_cli.converge.settings import (
    AGENT_KEY_LIFETIME,
    RunLock,
    holder,
    load_run_settings,
    remove_run_dir,
    run_dir,
    run_id,
    settings_file,
    socket_dir,
    stale_runs,
)


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    sandboxed(tmp_path, monkeypatch, "probe")
    return tmp_path


def write_settings(home: Path, text: str) -> Path:
    file = settings_file("example")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    file.chmod(0o600)
    return file


def test_defaults_under_the_passwd_home(home):
    s = load_run_settings("example")
    assert s.state == home / ".local/state/fundament/example"  # fix-8: no secrets segment
    assert s.output == s.state / "out" and s.agent_key_lifetime == AGENT_KEY_LIFETIME
    assert s.file is None and (s.state.stat().st_mode & 0o777) == 0o700


def test_the_settings_file_sets_every_key(home):
    state = home / "secrets" / "converge-state"
    write_settings(home, f'state = "{state}"\noutput = "{state}/reports"\n'
                         "agent_key_lifetime = 600\nstore_refresh = false\n")
    s = load_run_settings("example")
    assert (s.state, s.output, s.agent_key_lifetime) == (state, state / "reports", 600)
    assert s.store_refresh is False
    assert s.file == settings_file("example")


@pytest.mark.parametrize("text, rule", [
    ('state = "relative/dir"\n', "an absolute path without '..'"),
    ('state = "/x/../y"\n', "an absolute path without '..'"),
    ('nope = 1\n', "unknown setting 'nope'"),
    ('agent_key_lifetime = "6h"\n', "agent_key_lifetime must be a int"),
    ('agent_key_lifetime = 0\n', "must be positive"),
])
def test_bad_settings_are_refused(home, text, rule):
    write_settings(home, text)
    with pytest.raises(Refused, match=re.escape(rule)):
        load_run_settings("example")


def test_a_directory_outside_the_path_rule_is_refused(home):
    """fix-8: logs and snapshots are no secrets; the rule is the caller's home, real path."""
    write_settings(home, f'output = "{home}/plain/out"\n')
    assert load_run_settings("example").output == home / "plain" / "out"
    write_settings(home, 'output = "/nonexistent-fundament/out"\n')
    with pytest.raises(Refused, match="is not under .*, the caller's home"):
        load_run_settings("example")


def test_a_site_named_like_the_store_needs_its_own_state(home):
    with pytest.raises(Refused, match="the secret store's own directory"):
        load_run_settings("secrets")


def test_a_directory_inside_a_checkout_is_refused(home):
    checkout = home / "secrets" / "site-checkout"
    checkout.mkdir()
    write_settings(home, f'state = "{checkout}/state"\n')
    with pytest.raises(Refused, match="lies inside the checkout"):
        load_run_settings("example", outside=(checkout,))
    assert not (checkout / "state").exists()


def test_a_group_writable_settings_file_is_refused(home):
    file = write_settings(home, "agent_key_lifetime = 60\n")
    file.chmod(0o664)
    with pytest.raises(Refused, match="not group or other writable"):
        load_run_settings("example")


def test_run_id_is_utc_with_a_random_suffix():
    rid = run_id(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC))
    assert re.fullmatch(r"20260102T030405Z-[0-9a-f]{4}", rid)


@pytest.fixture
def long_sockets(monkeypatch):
    """The test's temporary home is longer than a socket path allows."""
    monkeypatch.setattr("fundament_cli.converge.settings.SUN_PATH", 4096)


def test_the_run_directory_is_private_and_removed(home, long_sockets):
    state = load_run_settings("example").state
    run = run_dir(state, "r1")
    assert run == state / "run" / "r1" and (run.stat().st_mode & 0o777) == 0o700
    assert (socket_dir(run).stat().st_mode & 0o777) == 0o700
    (run / "x").write_text("x")
    remove_run_dir(run)
    assert not run.exists() and not socket_dir(run).exists()


def test_the_default_fits_a_macos_home(monkeypatch, tmp_path):
    """Sockets live in a short per-run directory under the home, so a
    home as long as /Users/<name> fits whatever the state path (a site name of 30 bytes)."""
    monkeypatch.setattr("fundament_secrets.provider.caller_home",
                        lambda: Path("/Users/someone-long"))
    run = Path("/Users/someone-long/.local/state/fundament/secrets") / ("s" * 30) / "run" / \
        "20260102T030405Z-abcd"
    sockets = socket_dir(run)
    assert sockets.parent == Path("/Users/someone-long/.local/state/fundament/secrets/.s")
    assert len(str(sockets / "c")) + 28 <= 103 and len(sockets.name) == 8
    assert socket_dir(run) == sockets and socket_dir(run.with_name("other")) != sockets


def test_stale_runs_are_every_other_run_directory(home, long_sockets):
    state = load_run_settings("example").state
    for rid in ("a", "b", "c"):
        run_dir(state, rid)
    assert stale_runs(state, "b") == [state / "run" / "a", state / "run" / "c"]


def test_one_run_per_site_and_controller(home):
    state = load_run_settings("example").state
    with RunLock(state, holder("converge", "r1")):
        with pytest.raises(Unavailable, match=r"another run of this site holds the run lock "
                                              r"on this controller \(pid \d+ on .*, user .*: "
                                              r"converge run r1 since .*Z\)"):
            RunLock(state).__enter__()
    with RunLock(state):
        pass


# A killed runner's ansible-playbook: it holds the descriptor the runner passed and plays on.
RUNNER = textwrap.dedent("""
    import os, signal, subprocess, sys
    from pathlib import Path
    from fundament_cli.converge.settings import RunLock, holder
    with RunLock(Path(sys.argv[1]), holder("converge", "r1")) as lock:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                 pass_fds=lock.fds, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL)
        print(child.pid, flush=True)
        os.kill(os.getpid(), signal.SIGKILL)
""")


def _freed(state: Path) -> bool:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        try:
            with RunLock(state):
                return True
        except Unavailable:
            time.sleep(0.1)
    return False


def test_run_lock_outlives_a_killed_runner_while_its_child_runs(home):
    """The child keeps the lock after a SIGKILL of its runner, so the next run is refused
    before it clears that run's directory; and the runner's own exit never unlocks it."""
    state = load_run_settings("example").state
    runner = subprocess.run([sys.executable, "-c", RUNNER, str(state)], capture_output=True,
                            text=True, timeout=60)
    assert runner.returncode == -signal.SIGKILL, runner.stderr
    orphan = int(runner.stdout)
    try:
        with pytest.raises(Unavailable, match=r"converge run r1 since"):
            RunLock(state).__enter__()
    finally:
        os.kill(orphan, signal.SIGKILL)
    assert _freed(state)
    with RunLock(state) as lock:
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                                 pass_fds=lock.fds)
    try:
        with pytest.raises(Unavailable):
            RunLock(state).__enter__()
    finally:
        child.kill()
        child.wait()
    assert _freed(state)


