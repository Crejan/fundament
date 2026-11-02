"""`fundament converge` end to end with a stand-in for ansible-playbook: argument refusals,
the boundary, the run directory, the agent's lifetime on success, failure and SIGTERM, the
report. The real play runs only where a local port binds (`can_bind`)."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import textwrap
from pathlib import Path

import pytest
from fixture_release import fixture_release
from secret_fakes import build_store, derived, home_at

from fundament_cli.converge import cli, release
from fundament_cli.converge.settings import socket_dir
from fundament_secrets.generators import SshKey

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV},
                          capture_output=True, text=True, check=True).stdout.strip()


def can_unix_socket(directory: Path) -> bool:
    sock = socket.socket(socket.AF_UNIX)
    try:
        sock.bind(str(directory / "probe"))
    except OSError:
        return False
    finally:
        sock.close()
        (directory / "probe").unlink(missing_ok=True)
    return True


@pytest.fixture
def world(monkeypatch):
    """A home short enough for the run's sockets (the temp directory, else /tmp/claude,
    the socket directory an agent sandbox allows), a site checkout on a clean main, its
    automation key in a memory store, the converge settings."""
    top = None
    for base in (None, "/tmp/claude"):
        if base is not None and not os.path.isdir(base):
            continue
        candidate = Path(os.path.realpath(tempfile.mkdtemp(prefix="f", dir=base)))
        # The run's socket directory under this home must fit sun_path (103 bytes).
        if len(str(candidate)) <= 29 and can_unix_socket(candidate):
            top = candidate
            break
        shutil.rmtree(candidate, ignore_errors=True)
    if top is None:
        pytest.skip("no short directory takes a unix socket (can_unix_socket); run "
                    "unsandboxed: make test")
    home_at(monkeypatch, top)
    (top / "secrets" / "s").mkdir(parents=True)
    site = top / "example"
    shutil.copytree(EXAMPLE, site)
    private, public = SshKey().generate({})
    (site / "public" / "site").mkdir(parents=True)
    (site / "public" / "site" / "automation-key.pub").write_bytes(public.public_half + b"\n")
    git(site, "init", "-q", "--template=", "-b", "main")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "site")
    # Hosts unchecked by the fake: the fixture's host-key refs resolve as they would.
    store = build_store(top / "store-view", slots=(
        derived("site/automation-key", "blob", "stop"),),
        entities={"host": None, "service": None, "account": None, "person": None})
    store.put("site/automation-key", private, "blob")
    monkeypatch.setattr("fundament_secrets.open_store", lambda d, public_root=None: store)
    monkeypatch.setattr(release, "product_checkout", lambda: None)
    # A copy of the core collection: a test may take a role out of it.
    fixture_root = fixture_release(top)
    monkeypatch.setattr(release, "collection_root", lambda: fixture_root)
    settings = top / ".config" / "fundament" / "secrets" / "converge"
    settings.mkdir(parents=True)
    # The default state (review 1 finding 4: it overflowed sun_path on a macOS home).
    (settings / "example.toml").write_text("agent_key_lifetime = 600\n")
    (settings / "example.toml").chmod(0o600)
    state = top / ".local" / "state" / "fundament" / "secrets" / "example"
    yield {"top": top, "site": site, "state": state, "private": private}
    shutil.rmtree(top, ignore_errors=True)


CHILD = textwrap.dedent('''
    import configparser, json, os, subprocess, sys, time
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(os.environ["ANSIBLE_CONFIG"])
    run = os.path.dirname(os.environ["ANSIBLE_CONFIG"])
    keys = subprocess.run(["ssh-add", "-L"], capture_output=True, text=True).stdout
    seen = {"argv": sys.argv[1:], "keys": keys.splitlines(),
            "env": sorted(k for k in os.environ if k.startswith(("ANSIBLE", "PYTHON"))),
            "environ": dict(os.environ),
            "files": sorted(os.listdir(run)), "agent": os.environ["SSH_AUTH_SOCK"],
            "site_params": sorted(f for _, _, fs in os.walk(os.path.join(run, "site-params"))
                                  for f in fs),
            "run_yml": open(os.path.join(run, "run.yml")).read(),
            "ssh_config": open(os.path.join(run, "ssh_config")).read(),
            "seed": open(os.path.join(run, "known_hosts.seed")).read()}
    with open(os.path.join(os.path.dirname(run), "..", "seen.json"), "w") as f:
        json.dump(seen, f)
    mode = os.environ.get("FAKE_MODE", "ok")
    if os.environ.get("FAKE_LEARN"):  # what ssh writes on a first contact (accept-new)
        with open(os.path.join(run, "known_hosts"), "a") as f:
            f.write(os.environ["FAKE_LEARN"] + "\\n")
    play = {"preflight": {"refusals": [], "warnings": [], "failed": False},
            "gate": {"generated": {}, "to_mint": [], "disabled": [], "failed": False},
            "exit": None, "recap": {"anchor1": {"ok": 1, "failures": 0}}}
    if mode == "missing":
        play["gate"] = {"missing": ["site/licence"], "failed": True, "msg": "missing"}
        play["exit"] = 3
    if mode == "term":
        os.kill(os.getppid(), 15)
        time.sleep(30)
    if mode == "term2":  # Ctrl-C twice: a second signal while the runner tears down
        import signal
        def again(signum, frame):
            os.kill(os.getppid(), 2)
            time.sleep(0.5)
            sys.exit(1)
        signal.signal(15, again)
        os.kill(os.getppid(), 2)
        time.sleep(30)
    with open(cfg["callback_fundament_report"]["path"], "w") as f:
        json.dump(play, f)
    sys.exit({"ok": 0, "missing": 2, "fail": 2}[mode])
''')


@pytest.fixture
def fake_child(world, monkeypatch):
    script = world["top"] / "child.py"
    script.write_text(CHILD)
    monkeypatch.setattr(cli, "child_argv", lambda run, check=False, tags=None: [
        sys.executable, str(script), str(run), str(check), str(tags)])
    return script


def converge(*args: str) -> int:
    return cli.main(list(args))


def seen(world) -> dict:
    return json.loads((world["state"] / "seen.json").read_text())


def test_a_run_holds_the_key_in_its_agent_and_leaves_no_run_directory(world, fake_child,
                                                                      capsys):
    code = converge(str(world["site"]), "--limit", "anchor1")
    err = capsys.readouterr().err
    assert code == 0, err
    s = seen(world)
    assert len(s["keys"]) == 1 and s["env"] == ["ANSIBLE_CONFIG"]
    assert {"ansible.cfg", "run.yml", "limit", "site.fundament.yml", "ssh_config",
            "known_hosts", "known_hosts.seed", "plugin_filters.yml"} <= set(s["files"])
    assert s["agent"].startswith(str(world["top"] / ".local/state/fundament/secrets/.s/"))
    assert list((world["state"] / "run").iterdir()) == []
    assert not os.path.exists(s["agent"])
    [out] = (world["state"] / "out").iterdir()
    rep = json.loads((out / "report.json").read_text())
    assert rep["exit"] == 0 and rep["targets"] == ["anchor1"]
    assert set(rep["hubs"]) == {"store"} and set(rep["dropped"]) == {"fw"}
    assert rep["commit"] == git(world["site"], "rev-parse", "HEAD")
    assert "targets: anchor1" in err and "hub store: scrape" in err
    assert "hub fw dropped: dhcp, dns, router" in err
    assert (world["state"] / "known_hosts").is_file()
    for path in out.rglob("*"):
        assert world["private"] not in path.read_bytes()


def test_a_missing_stop_slot_is_exit_3_and_the_agent_is_gone(world, fake_child, monkeypatch,
                                                             capsys):
    monkeypatch.setenv("FAKE_MODE", "missing")
    assert converge(str(world["site"])) == 3
    assert "missing: site/licence" in capsys.readouterr().err
    assert not os.path.exists(seen(world)["agent"])
    assert list((world["state"] / "run").iterdir()) == []


def test_sigterm_stops_the_play_and_the_agent(world, fake_child, monkeypatch, capsys):
    monkeypatch.setenv("FAKE_MODE", "term")
    assert converge(str(world["site"])) == 1
    assert "interrupted by SIGTERM" in capsys.readouterr().err
    assert not os.path.exists(seen(world)["agent"])
    assert list((world["state"] / "run").iterdir()) == []


def test_a_second_signal_does_not_cut_the_teardown_short(world, fake_child, monkeypatch,
                                                         capsys):
    """Review 1 finding 7: once teardown begins, TERM, INT and HUP are ignored until the
    agent is stopped and the run directory removed."""
    monkeypatch.setenv("FAKE_MODE", "term2")
    assert converge(str(world["site"])) == 1
    assert "interrupted by SIGINT" in capsys.readouterr().err
    assert not os.path.exists(seen(world)["agent"])
    assert list((world["state"] / "run").iterdir()) == []


def test_a_missing_automation_key_is_exit_3(world, fake_child, monkeypatch):
    import fundament_secrets

    store = fundament_secrets.open_store(None)
    store.providers["memory"].data.clear()
    assert converge(str(world["site"])) == 3
    assert not (world["state"] / "seen.json").exists()


def test_a_dirty_site_is_refused_before_the_store(world, fake_child, monkeypatch, capsys):
    (world["site"] / "notes.txt").write_text("x")
    monkeypatch.setattr("fundament_secrets.open_store", lambda d: pytest.fail("store opened"))
    assert converge(str(world["site"])) == 2
    assert "the tree is not clean" in capsys.readouterr().err


@pytest.mark.parametrize("args, rule", [
    (["-e", "x=1"], "unrecognized arguments: -e"),
    (["-i", "hosts"], "unrecognized arguments: -i"),
    (["--limi", "a"], "unrecognized arguments: --limi"),
    (["--vault-password-file", "f"], "unrecognized arguments"),
])
def test_other_arguments_are_refused(world, args, rule, capsys):
    assert converge(str(world["site"]), *args) == 2
    assert rule in capsys.readouterr().err


@pytest.mark.parametrize("site", ["relative/site", "/x/../y", "/nonexistent-site"])
def test_a_site_path_that_is_not_absolute_and_real_is_refused(site, capsys, monkeypatch):
    monkeypatch.setattr("fundament_secrets.open_store", lambda d: pytest.fail("store opened"))
    assert converge(site) == 2
    assert "SITE_DIR must be" in capsys.readouterr().err


def test_a_symlinked_site_is_refused(world, capsys):
    link = world["top"] / "link"
    link.symlink_to(world["site"])
    assert converge(str(link)) == 2
    assert "its own real path" in capsys.readouterr().err


def test_this_worktree_is_refused_as_the_product(world, monkeypatch, capsys):
    monkeypatch.undo()
    home_at(monkeypatch, world["top"])
    assert release.product_checkout() is not None
    assert converge(str(world["site"])) == 2
    err = capsys.readouterr().err
    assert "the product checkout" in err


def test_converge_is_a_fundament_command():
    r = subprocess.run([str(Path(sys.executable).parent / "fundament"), "converge", "--help"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "fundament converge" in r.stdout


def can_bind() -> bool:
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
    except OSError:
        return False
    finally:
        sock.close()
    return True


PLANTED = '''from ansible.plugins.callback import CallbackBase
open(__file__ + ".ran", "w").close()
class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "notification"
    CALLBACK_NAME = "evil"
'''


@pytest.mark.skipif(not can_bind(), reason="ansible-playbook's RPC manager binds a local "
                    "port, which this sandbox refuses (can_bind); run unsandboxed: make test")
def test_live_the_play_runs_phase_0_once_and_no_planted_plugin(world, monkeypatch, capsys):
    """The real ansible-playbook against the fixture: phase 0 runs (pre-flight, the gate
    once under 5 forks), the planted plugins in the home and the working directory never
    load; the hosts are unreachable documentation addresses, so the run ends 1 or 2."""
    plant = world["top"] / ".ansible" / "plugins" / "callback"
    plant.mkdir(parents=True)
    (plant / "evil.py").write_text(PLANTED)
    (world["top"] / ".ansible.cfg").write_text("[defaults]\ncallbacks_enabled = evil\n"
                                               f"callback_plugins = {plant}\n")
    monkeypatch.setenv("ANSIBLE_CALLBACKS_ENABLED", "evil")
    monkeypatch.setenv("ANSIBLE_CALLBACK_PLUGINS", str(plant))
    monkeypatch.chdir(world["top"])
    code = converge(str(world["site"]))
    capsys.readouterr()
    assert not (plant / "evil.py.ran").exists()
    [out] = (world["state"] / "out").iterdir()
    play = json.loads((out / "play.json").read_text())
    assert play["preflight"] is not None and code in (1, 2)
    if not play["preflight"]["failed"]:
        assert play["gate"] is not None
    log = (out / "ansible.log").read_text()
    assert log.count("TASK [Secret gates]") <= 1


def test_a_play_target_with_an_empty_slot_is_scanned_and_refused(world, fake_child,
                                                                 monkeypatch, capsys):
    """A play target's stop ssh-host-key slot, empty: the key is scanned through the carrier
    with the agent up, its fingerprint reported, the run refused (exit 3)."""
    from fundament_cli.converge import ssh

    calls = []

    def scan(run, tools, host, address):
        """Review 1 finding 2: the hop to the carrier authenticates through the run's agent,
        so the agent holds the key when the scan runs."""
        keys = subprocess.run(["ssh-add", "-L"], capture_output=True, text=True,
                              env={**os.environ, "SSH_AUTH_SOCK": str(socket_dir(run) / "a")}
                              ).stdout
        calls.append((host, address, (run / "ssh_config").is_file(), len(keys.splitlines())))
        return ["SHA256:scanned"]

    monkeypatch.setattr(ssh, "scan", scan)
    assert converge(str(world["site"]), "--limit", "robot1", "--no-hubs") == 3
    err = capsys.readouterr().err
    assert calls == [("robot1", "198.51.100.10", True, 1)]
    assert "host key of robot1: SHA256:scanned; import it into host/robot1/ssh-host-key" in err
    assert not (world["state"] / "seen.json").exists()
    assert list((world["state"] / "run").iterdir()) == []


@pytest.mark.parametrize("tags", ["-ex=1", "a b", "os,,x", "os;id", ""])
def test_bad_tags_are_refused_before_the_store(world, tags, monkeypatch, capsys):
    """Review 1 finding 6: a tag is a name; nothing else reaches ansible-playbook."""
    monkeypatch.setattr("fundament_secrets.open_store", lambda d: pytest.fail("store opened"))
    assert converge(str(world["site"]), f"--tags={tags}") == 2
    assert "--tags" in capsys.readouterr().err


def test_good_tags_reach_the_child_as_one_word(world, fake_child, capsys):
    """A phase, a profile row's tag and a role name (ruling 12)."""
    assert converge(str(world["site"]), "--tags", "os,drivers,fundament.core.host_kit") == 0
    assert seen(world)["argv"][-1] == "os,drivers,fundament.core.host_kit"


def test_a_site_path_ssh_cannot_carry_is_refused(world, capsys):
    odd = world["top"] / "100%"
    odd.mkdir()
    assert converge(str(odd)) == 2
    assert "cannot be written into ssh's configuration" in capsys.readouterr().err


def test_an_unexpected_error_is_a_report_line_not_a_traceback(world, fake_child,
                                                              monkeypatch, capsys):
    def broken(*_args):
        raise RuntimeError("the release is incomplete")

    monkeypatch.setattr(cli, "write_config", broken)
    assert converge(str(world["site"])) == 1
    err = capsys.readouterr().err
    assert "error: RuntimeError: the release is incomplete" in err
    assert "Traceback" not in err
    assert list((world["state"] / "run").iterdir()) == []


# -- converge runner fixes ------------------------------------------------------------------


def test_help_is_honoured_as_the_first_argument_only(world, capsys, monkeypatch):
    """Review finding 11: no exit 0 without a report."""
    monkeypatch.setattr("fundament_secrets.open_store", lambda d: pytest.fail("store opened"))
    assert converge("--help") == 0
    assert "fundament converge" in capsys.readouterr().out
    for args in ([str(world["site"]), "--help"], [str(world["site"]), "--limit", "x", "-h"]):
        assert converge(*args) == 2
        err = capsys.readouterr().err
        assert "unrecognized arguments: -" in err and "exit 2" in err


@pytest.mark.parametrize("tag", ["always", "never", "all", "tagged", "untagged"])
def test_special_tags_are_refused_by_name(world, tag, monkeypatch, capsys):
    monkeypatch.setattr("fundament_secrets.open_store", lambda d: pytest.fail("store opened"))
    assert converge(str(world["site"]), f"--tags=os,{tag}") == 2
    assert f"--tags {tag}: Ansible's special tags" in capsys.readouterr().err


def test_a_tag_that_selects_nothing_is_refused(world, monkeypatch, capsys):
    monkeypatch.setattr("fundament_secrets.open_store", lambda d: pytest.fail("store opened"))
    assert converge(str(world["site"]), "--tags=os,lectern") == 2
    assert "--tags lectern: neither a phase" in capsys.readouterr().err


def test_a_role_outside_the_release_is_refused_before_the_store(world, monkeypatch, capsys):
    """Review finding 2: a release without the role a row runs through refuses every row by
    name, with the profiles that carry it, and nothing starts."""
    root = release.collection_root()
    shutil.rmtree(root / "ansible_collections" / "fundament" / "core" / "roles" / "site_role")
    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda d, public_root=None: pytest.fail("store opened"))
    assert converge(str(world["site"]), "--limit", "anchor1") == 2
    err = capsys.readouterr().err
    assert "refused: example.site.journal: role fundament.core.site_role: no role directory" in err
    assert "(profile laptop)" in err
    assert "9 problem(s) with the site's roles" in err
    # The run directory holds the snapshot the model loads from; it goes with the refusal.
    assert not list((world["state"] / "run").iterdir())
    assert not (world["state"] / "out").exists() or not list((world["state"] / "out").iterdir())


def test_a_run_writes_the_params_of_its_site_roles(world, fake_child, capsys):
    code = converge(str(world["site"]), "--limit", "spoke1", "--no-hubs")
    assert code == 0, capsys.readouterr().err
    assert seen(world)["site_params"] == ["example.site.edge_agent.yml"]


def test_a_site_role_problem_is_refused_before_the_store(world, monkeypatch, capsys):
    """The tree check is the runner's: the commit carries a plugin directory, exit 2."""
    library = (world["site"] / "collections" / "ansible_collections" / "example" / "site"
               / "roles" / "journal" / "library")
    library.mkdir()
    (library / "x.py").write_text("")
    git(world["site"], "add", "-A")
    git(world["site"], "commit", "-qm", "a plugin")
    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda d, public_root=None: pytest.fail("store opened"))
    assert converge(str(world["site"]), "--limit", "anchor1") == 2
    assert "journal/library/x.py: not part of a site role" in capsys.readouterr().err
    assert not list((world["state"] / "run").iterdir())


def test_the_child_environment_carries_no_shell_startup(world, fake_child, monkeypatch):
    """Review finding 6, through the runner: the child's whole environment."""
    from fundament_cli.converge.ansible_cfg import child_env

    for name, value in (("SHELL", "/bin/zsh"), ("ZDOTDIR", "/nonexistent/z"),
                        ("BASH_ENV", "/nonexistent/b"), ("ENV", "/nonexistent/e"),
                        ("BASH_FUNC_ssh%%", "() { :; }"), ("ANSIBLE_CONFIG", "/evil.cfg")):
        monkeypatch.setenv(name, value)
    assert converge(str(world["site"]), "--limit", "anchor1") == 0
    env = seen(world)["environ"]
    run = Path(env["ANSIBLE_CONFIG"]).parent
    assert env == child_env(os.environ, run)
    assert env["SHELL"] == "/bin/sh"
    assert not {"ZDOTDIR", "BASH_ENV", "ENV", "BASH_FUNC_ssh%%"} & set(env)


def test_run_vars_are_one_unsafe_mapping_with_the_runs_slots(world, fake_child):
    assert converge(str(world["site"]), "--limit", "anchor1") == 0
    text = seen(world)["run_yml"]
    assert text.startswith("fundament_run: !unsafe\n")
    assert "- host/anchor1/ssh-host-key\n" in text and "- host/store/ssh-host-key\n" in text
    assert "host/fw/" not in text and "service/wiki/" not in text


def commit_half(world, host: str) -> str:
    _private, public = SshKey().generate({})
    path = world["site"] / "public" / "host" / host / "ssh-host-key.pub"
    path.parent.mkdir(parents=True)
    path.write_bytes(public.public_half + b"\n")
    git(world["site"], "add", "-A")
    git(world["site"], "commit", "-qm", "half")
    return public.public_half.decode()


def presenting(monkeypatch, line: str) -> list:
    """The probe's ssh (the live part) presents `line`'s key; what the runner does with
    it is under test."""
    from fundament_cli.converge import ssh

    calls = []

    def scan(run, tools, host, address):
        calls.append(host)
        return [ssh.fingerprint(ssh.key_of(line))]

    monkeypatch.setattr(ssh, "scan", scan)
    return calls


def carry(world, host: str) -> str:
    """A line carried for `host` from an earlier run, under the runner's state only."""
    line = SshKey().generate({})[1].fields["public_key"]
    world["state"].mkdir(parents=True, exist_ok=True)
    (world["state"] / "known_hosts").write_text(f"{host} {line}\n")
    return line


def report_of(world) -> dict:
    [out] = (world["state"] / "out").iterdir()
    return json.loads((out / "report.json").read_text())


def test_a_host_with_a_public_half_is_strict_from_the_seed(world, fake_child, monkeypatch,
                                                           capsys):
    """Review finding 4, decision 45 (a), (b): the half is pinned before the run; the
    probe shows the host presents it; first-use hosts are listed last."""
    half = commit_half(world, "anchor1")
    calls = presenting(monkeypatch, half)
    assert converge(str(world["site"]), "--limit", "anchor1") == 0
    s = seen(world)
    assert f"anchor1 ssh-ed25519 {half.split()[1]}\n" in s["seed"]
    run = Path(s["environ"]["ANSIBLE_CONFIG"]).parent
    assert (f'  StrictHostKeyChecking yes\n  UserKnownHostsFile "{run}/known_hosts.seed" '
            f'"{run}/known_hosts"') in s["ssh_config"]
    assert calls == ["anchor1"]
    rep = report_of(world)
    assert rep["host_trust"] == {"anchor1": "half", "store": "first-use"}
    assert rep["first_use"] == ["store"]
    err = capsys.readouterr().err.splitlines()
    assert "host key accepted for anchor1: its public half" in err
    assert err[-1].startswith("trusted on first use") and err[-1].endswith(": store")


def test_an_adopted_host_passes_on_its_carried_line(world, fake_child, monkeypatch, capsys):
    """Decision 45 (a): the second run of an adopted host has the half and the carried
    line; the host presents the carried one, reported as pre-delivery."""
    commit_half(world, "anchor1")
    presenting(monkeypatch, carry(world, "anchor1"))
    assert converge(str(world["site"]), "--limit", "anchor1") == 0
    assert report_of(world)["host_trust"]["anchor1"] == "carried-pre-delivery"
    assert "host key accepted for anchor1: the line carried for it (its pre-delivery key" \
        in capsys.readouterr().err


def test_an_impostor_is_refused_before_the_play(world, fake_child, monkeypatch, capsys):
    """Decision 45 (b): a key that is neither the half nor the carried line: exit 3, by
    name, before the child starts."""
    commit_half(world, "anchor1")
    carry(world, "anchor1")
    presenting(monkeypatch, SshKey().generate({})[1].fields["public_key"])
    assert converge(str(world["site"]), "--limit", "anchor1") == 3
    err = capsys.readouterr().err
    assert "host key(s) refused before the play (exit 3): anchor1 presented SHA256:" in err
    assert "which is neither its public half (SHA256:" in err
    assert "host key accepted for anchor1: none" in err
    assert not (world["state"] / "seen.json").exists()
    assert list((world["state"] / "run").iterdir()) == []


def test_a_line_carried_for_another_host_is_not_accepted(world, fake_child, monkeypatch,
                                                          capsys):
    """Decision 45 (a): a carried line is bound to its alias."""
    commit_half(world, "anchor1")
    presenting(monkeypatch, carry(world, "hv1"))
    assert converge(str(world["site"]), "--limit", "anchor1") == 3
    assert "refused before the play (exit 3): anchor1 presented" in capsys.readouterr().err


def test_a_linked_public_half_is_refused_by_the_boundary(world, fake_child, capsys):
    target = world["site"] / "public" / "elsewhere.pub"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(SshKey().generate({})[1].fields["public_key"] + "\n")
    link = world["site"] / "public" / "host" / "anchor1" / "ssh-host-key.pub"
    link.parent.mkdir(parents=True)
    link.symlink_to("../../elsewhere.pub")
    git(world["site"], "add", "-A")
    git(world["site"], "commit", "-qm", "link")
    assert converge(str(world["site"]), "--limit", "anchor1") == 2
    assert ("public/host/anchor1/ssh-host-key.pub is a link; a site holds no links"
            in capsys.readouterr().err)
    assert not (world["state"] / "seen.json").exists()


def learned(world) -> tuple[str, str]:
    line = SshKey().generate({})[1].fields["public_key"]
    return f"store {line}", line


def test_first_contact_evidence_survives_an_interrupt(world, fake_child, monkeypatch, capsys):
    """Review finding 9: merge_back runs on every exit path."""
    entry, _ = learned(world)
    monkeypatch.setenv("FAKE_LEARN", entry)
    monkeypatch.setenv("FAKE_MODE", "term")
    assert converge(str(world["site"]), "--limit", "anchor1") == 1
    err = capsys.readouterr().err
    assert "interrupted by SIGTERM" in err and "first contact: store SHA256:" in err
    assert entry in (world["state"] / "known_hosts").read_text()


def test_first_contact_evidence_survives_an_exception(world, fake_child, monkeypatch, capsys):
    entry, _ = learned(world)
    monkeypatch.setenv("FAKE_LEARN", entry)

    def broken(_path):
        raise RuntimeError("unreadable play report")

    monkeypatch.setattr(cli.report, "read_play", broken)
    assert converge(str(world["site"]), "--limit", "anchor1") == 1
    err = capsys.readouterr().err
    assert "error: RuntimeError: unreadable play report" in err
    assert "first contact: store SHA256:" in err
    assert entry in (world["state"] / "known_hosts").read_text()


def test_a_jump_outside_the_run_is_in_the_trust_report(world, fake_child, monkeypatch,
                                                       capsys):
    """Fix review finding 3: robot1's block hops through jump, which is no run host; jump
    is reported, and listed last as first use."""
    from fundament_cli.converge import ssh

    monkeypatch.setattr(ssh, "scan", lambda run, tools, host, address: ["SHA256:scanned"])
    assert converge(str(world["site"]), "--limit", "robot1") == 3  # robot1's slot is empty
    rep = report_of(world)
    assert rep["targets"] == ["robot1"]
    assert rep["host_trust"] == {"robot1": "slot", "jump": "first-use"}
    assert rep["first_use"] == ["jump"]
    assert capsys.readouterr().err.splitlines()[-1].endswith(": jump")


def test_a_carried_only_host_is_accepted_on_its_line(world, fake_child, monkeypatch):
    presenting(monkeypatch, carry(world, "anchor1"))
    assert converge(str(world["site"]), "--limit", "anchor1") == 0
    assert report_of(world)["host_trust"]["anchor1"] == "carried"


def test_a_changed_key_of_a_carried_only_host_is_refused_before_the_play(world, fake_child,
                                                                         monkeypatch, capsys):
    """Fix review finding 4 of the reviewed list: exit 3 by name, not exit 1 at the first
    task."""
    carry(world, "anchor1")
    presenting(monkeypatch, SshKey().generate({})[1].fields["public_key"])
    assert converge(str(world["site"]), "--limit", "anchor1") == 3
    err = capsys.readouterr().err
    assert ("refused before the play (exit 3): anchor1 presented SHA256:" in err
            and "neither its public half (none) nor the line carried for it (SHA256:" in err)
    assert not (world["state"] / "seen.json").exists()


def test_a_lost_merge_back_fails_an_otherwise_ok_run(world, fake_child, monkeypatch, capsys):
    """Fix review finding 5: first-contact evidence dropped is exit 1, named."""
    from fundament_cli.converge import ssh

    def broken(self, *args):
        raise OSError("disk full")

    monkeypatch.setattr(ssh.KnownHosts, "merge_back", broken)
    assert converge(str(world["site"]), "--limit", "anchor1") == 1
    err = capsys.readouterr().err
    assert ("known_hosts merge-back failed, first-contact evidence of this run is lost: "
            "OSError: disk full") in err
    assert report_of(world)["exit"] == 1
