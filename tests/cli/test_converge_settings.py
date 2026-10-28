"""Converge settings, the run directory, the run lock (runner design note 2)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from secret_fakes import sandboxed

from fundament_cli.converge.errors import Refused, Unavailable
from fundament_cli.converge.settings import (
    AGENT_KEY_LIFETIME,
    RunLock,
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
    assert s.state == home / ".local/state/fundament/secrets/example"
    assert s.output == s.state / "out" and s.agent_key_lifetime == AGENT_KEY_LIFETIME
    assert s.file is None and (s.state.stat().st_mode & 0o777) == 0o700


def test_the_settings_file_sets_every_key(home):
    state = home / "secrets" / "converge-state"
    write_settings(home, f'state = "{state}"\noutput = "{state}/reports"\n'
                         "agent_key_lifetime = 600\n")
    s = load_run_settings("example")
    assert (s.state, s.output, s.agent_key_lifetime) == (state, state / "reports", 600)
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
    write_settings(home, f'output = "{home}/plain/out"\n')
    with pytest.raises(Refused, match="has no 'secrets' path segment"):
        load_run_settings("example")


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
    """Review 1 finding 4: sockets live in a short per-run directory under the home, so a
    home as long as /Users/<name> fits whatever the state path (a site name of 30 bytes)."""
    monkeypatch.setattr("fundament_secrets.provider.caller_home",
                        lambda: Path("/Users/someone-long"))
    run = Path("/Users/someone-long/.local/state/fundament/secrets") / ("s" * 30) / "run" / \
        "20260102T030405Z-abcd"
    sockets = socket_dir(run)
    assert sockets.parent == Path("/Users/someone-long/.local/state/fundament/secrets/.s")
    assert len(str(sockets / "c")) + 28 <= 103 and len(sockets.name) == 8
    assert socket_dir(run) == sockets and socket_dir(run.with_name("other")) != sockets


def test_a_home_too_long_for_a_socket_is_refused(home, monkeypatch):
    deep = home / ("d" * 90)
    deep.mkdir()
    monkeypatch.setattr("fundament_secrets.provider._passwd_home", lambda: str(deep))
    monkeypatch.setenv("HOME", str(deep))
    with pytest.raises(Refused, match=r"socket directory .* is too long for the control path "
                                      r"\(\d+ bytes"):
        run_dir(home / "secrets" / "state", "20260102T030405Z-abcd")
    assert not (home / "secrets" / "state" / "run").exists()


def test_stale_runs_are_every_other_run_directory(home, long_sockets):
    state = load_run_settings("example").state
    for rid in ("a", "b", "c"):
        run_dir(state, rid)
    assert stale_runs(state, "b") == [state / "run" / "a", state / "run" / "c"]


def test_one_run_per_site_and_controller(home):
    state = load_run_settings("example").state
    with RunLock(state):
        with pytest.raises(Unavailable, match="another converge of this site"):
            RunLock(state).__enter__()
    with RunLock(state):
        pass


@pytest.mark.parametrize("bad", ["100%", 'quo"te'])
def test_a_directory_ssh_cannot_carry_is_refused(home, bad):
    write_settings(home, f"state = '{home}/secrets/{bad}'\n")
    with pytest.raises(Refused, match="cannot be written into ssh's configuration"):
        load_run_settings("example")


def test_a_socket_directory_that_exists_is_refused_not_shared(home, long_sockets):
    """Round 2: two concurrent runs whose run paths hash alike must not share a socket
    directory; the second is refused, naming it, and creates nothing."""
    state = load_run_settings("example").state
    taken = socket_dir(state / "run" / "r1")
    taken.mkdir(parents=True)
    with pytest.raises(Refused, match=f"the socket directory {taken} exists already"):
        run_dir(state, "r1")
    assert not (state / "run" / "r1").exists()


def test_the_default_key_lifetime_is_a_runs_bound():
    assert AGENT_KEY_LIFETIME == 2 * 3600


def test_a_setting_through_a_link_into_a_checkout_makes_nothing(home):
    """Review finding 10 (the pl case): the link is refused before any mkdir, so the
    checkout gains no `state` directory."""
    checkout = home / "secrets" / "site"
    checkout.mkdir()
    (home / "secrets" / "link").symlink_to(checkout)
    write_settings(home, f'state = "{home}/secrets/link/state"\n')
    with pytest.raises(Refused, match="is not its real path"):
        load_run_settings("example", outside=(checkout,))
    assert not (checkout / "state").exists()


def test_a_run_directory_through_a_link_makes_nothing(home, long_sockets):
    state = load_run_settings("example").state
    elsewhere = home / "secrets" / "elsewhere"
    elsewhere.mkdir()
    (state / "run").symlink_to(elsewhere)
    with pytest.raises(Refused, match="the run directory .* is not its real path"):
        run_dir(state, "r1")
    assert list(elsewhere.iterdir()) == []
    assert not socket_dir(state / "run" / "r1").exists()
