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
from fundament_model import ModelError, load_site_info
from fundament_secrets import SiteView
from fundament_secrets.errors import OperatorStep
from fundament_secrets.gitcrypt import default_checkout
from fundament_secrets.settings import settings_path
from fundament_secrets.site import site_key

EXAMPLE = Path(__file__).resolve().parents[2] / "tests" / "model" / "fixtures" / "sites" / "example"
SITE = SiteView("example", Path("/site/example"), None, "example.org")


def settings_of(site: SiteView = SITE, **kwargs):
    return load_run_settings(site, site.site_dir, **kwargs)


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    sandboxed(tmp_path, monkeypatch, "probe")
    return tmp_path


def write_settings(home: Path, text: str) -> Path:
    file = settings_file(SITE.key)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text)
    file.chmod(0o600)
    return file


def test_defaults_under_the_passwd_home(home):
    s = settings_of()
    # fix-8: no secrets segment
    assert s.state == home / ".local/state/fundament/example.example.org"
    assert s.output == s.state / "out" and s.agent_key_lifetime == AGENT_KEY_LIFETIME
    assert s.file is None and (s.state.stat().st_mode & 0o777) == 0o700


def test_the_settings_file_sets_every_key(home):
    state = home / "secrets" / "converge-state"
    write_settings(home, f'state = "{state}"\noutput = "{state}/reports"\n'
                         "agent_key_lifetime = 600\nstore_refresh = false\n")
    s = settings_of()
    assert (s.state, s.output, s.agent_key_lifetime) == (state, state / "reports", 600)
    assert s.store_refresh is False
    assert s.file == settings_file(SITE.key)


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
        settings_of()


def test_a_directory_outside_the_path_rule_is_refused(home):
    """fix-8: logs and snapshots are no secrets; the rule is the caller's home, real path."""
    write_settings(home, f'output = "{home}/plain/out"\n')
    assert settings_of().output == home / "plain" / "out"
    write_settings(home, 'output = "/nonexistent-fundament/out"\n')
    with pytest.raises(Refused, match="is not under .*, the caller's home"):
        settings_of()


def test_one_key_names_the_store_the_settings_and_the_state(home):
    info = load_site_info(EXAMPLE)
    key = site_key(info.name, info.base_domain)
    assert key == "example.example.org" == info.key == SITE.key
    assert {settings_path(key).name, settings_file(key).name} == {f"{key}.toml"}
    assert default_checkout(key).name == key
    assert load_run_settings(info, EXAMPLE).state == home / ".local/state/fundament" / key


def tree(home: Path) -> list[Path]:
    return sorted(home.rglob("*"))


def commands(site: SiteView = SITE) -> list[str]:
    """The operator's commands of the refusal, which changed nothing."""
    with pytest.raises(OperatorStep) as caught:
        settings_of(site)
    return [line.strip() for line in caught.value.lines if line.startswith("  ")]


@pytest.mark.parametrize("kept", ["state", "state before fix-8", "settings", "both",
                                  "settings naming a state"])
def test_what_lies_under_the_bare_name_is_refused_with_the_commands_and_nothing_moves(home, kept):
    """Run as printed, in order, the commands end the refusal and no earlier step does; the
    carried host keys are the run's again, a state the settings name stays where it is."""
    root = home / ".local" / "state" / "fundament"
    state = {"state before fix-8": root / "secrets" / "example",
             "settings naming a state": home / "elsewhere"}.get(kept, root / "example")
    new = state if kept == "settings naming a state" else root / SITE.key
    (root / "secrets" / ".s").mkdir(parents=True)  # every controller's sockets
    if state == new:
        (root / "example").mkdir()  # not this site's, whose settings name its state
    moves = []
    if kept != "settings":
        state.mkdir()
        (state / "known_hosts").write_text("h1 ssh-ed25519 AAAA\n")
        if state != new:
            moves.append(f"mv {state} {new}")
    if "settings" in kept or kept == "both":
        text = f'state = "{state}"\n' if state == new else "agent_key_lifetime = 600\n"
        bare = write_settings(home, text).rename(settings_file("example"))
        moves.append(f"mv {bare} {settings_file(SITE.key)}")
    before = tree(home)
    assert commands() == moves and tree(home) == before
    for n, command in enumerate(moves):
        assert commands() == moves[n:]
        subprocess.run(["sh", "-c", command], check=True)
    s = settings_of()
    assert s.state == new
    assert (new / "known_hosts").is_file() == (kept != "settings")


def test_the_sockets_directory_is_no_sites_state(home):
    (home / ".local" / "state" / "fundament" / "secrets" / ".s").mkdir(parents=True)
    site = SiteView("secrets", Path("/site/secrets"), None, "example.org")
    assert settings_of(site).state.name == "secrets.example.org"


def test_no_site_is_named_like_a_directory_beside_the_stores(home, tmp_path):
    """The store's refusal takes SECRETS/<site> for the site's old checkout: the converge settings
    of every site, for a site of that directory's name. STATE/secrets is no site's state (above),
    so a site may be named so."""
    beside = settings_file(SITE.key).relative_to(settings_path(SITE.key).parent).parts[:-1]
    for name in (*beside, "secrets", *(f"{n}-1" for n in beside)):
        site = tmp_path / "sites" / name
        site.mkdir(parents=True)
        (site / "site.yml").write_text(f"name: {name}\nbase_domain: example.org\n"
                                       'realm: EXAMPLE.ORG\nrelease: "0.6"\n')
        if name in beside:
            with pytest.raises(ModelError, match=f"no site is named {name}: .*converge settings"):
                load_site_info(site)
        else:
            assert load_site_info(site).name == name


def test_a_directory_inside_a_checkout_is_refused(home):
    checkout = home / "secrets" / "site-checkout"
    checkout.mkdir()
    write_settings(home, f'state = "{checkout}/state"\n')
    with pytest.raises(Refused, match="lies inside the checkout"):
        settings_of(outside=(checkout,))
    assert not (checkout / "state").exists()


def test_a_group_writable_settings_file_is_refused(home):
    file = write_settings(home, "agent_key_lifetime = 60\n")
    file.chmod(0o664)
    with pytest.raises(Refused, match="not group or other writable"):
        settings_of()


def test_run_id_is_utc_with_a_random_suffix():
    rid = run_id(datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC))
    assert re.fullmatch(r"20260102T030405Z-[0-9a-f]{4}", rid)


@pytest.fixture
def long_sockets(monkeypatch):
    """The test's temporary home is longer than a socket path allows."""
    monkeypatch.setattr("fundament_cli.converge.settings.SUN_PATH", 4096)


def test_the_run_directory_is_private_and_removed(home, long_sockets):
    state = settings_of().state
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
    state = settings_of().state
    for rid in ("a", "b", "c"):
        run_dir(state, rid)
    assert stale_runs(state, "b") == [state / "run" / "a", state / "run" / "c"]


def test_one_run_per_site_and_controller(home):
    state = settings_of().state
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
    state = settings_of().state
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


