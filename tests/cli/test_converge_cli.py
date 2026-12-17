"""`fundament converge` end to end with a stand-in for ansible-playbook: argument refusals,
the boundary, the run directory, the agent's lifetime on success, failure and SIGTERM, the
report. The real play skips only where ansible-playbook says it cannot start."""

from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import textwrap
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import home_guard
import pytest
from fixture_release import fixture_release
from secret_fakes import build_store, derived, home_at

import fundament_cli
from fundament_cli.converge import cli, release
from fundament_cli.converge import play as play_module
from fundament_cli.converge.ansible_cfg import PLAY_VARS
from fundament_cli.converge.settings import RunLock, SessionLock, socket_dir
from fundament_cli.converge.targets import params_yaml
from fundament_model.inventory import PCT_CONNECTION
from fundament_secrets.generators import SshKey

# Before the suite puts its stand-in over it (conftest): the tests of the pin use the real one.
REAL_WHY_NOT_RELEASE = release.why_not_release
ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example"
GIT_ENV = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.org",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.org"}


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, env={**os.environ, **GIT_ENV},
                          capture_output=True, text=True, check=True).stdout.strip()


def test_a_run_ends_with_the_unpushed_commits_and_keeps_its_code(monkeypatch, capsys):
    """Pushed only on a yes at a terminal; the code is the run's whatever happens."""
    import io

    from fundament_secrets.provider import Unpushed

    pushed = []

    class Held:
        broken = False

        def unpushed(self):
            return {"git-crypt": Unpushed("/s", "origin", ("abc secret: put site/x",))}

        def push(self, type_):
            if self.broken:
                raise OSError("remote gone")
            pushed.append(type_)
            return 1

    class Terminal(io.StringIO):
        def isatty(self):
            return True

    def run(typed, terminal=True, ask=True, broken=False):
        store = Held()
        store.broken = broken

        def body(facts):
            facts[cli.STORE] = store
            return 3

        monkeypatch.setattr(sys, "stdin", Terminal(typed))
        monkeypatch.setattr(sys.stderr, "isatty", lambda: terminal)
        assert cli.run_verb(body, ask=ask) == 3
        err = capsys.readouterr().err
        assert "store unpushed: git-crypt:   abc secret: put site/x" in err
        return err

    for options in ({"terminal": False}, {"ask": False}):
        assert "not pushed (no terminal to ask)" in run("y\n", **options)
    for typed in ("\n", "n\n", ""):
        assert "not pushed; the next store write" in run(typed)
    assert pushed == []
    assert "not pushed: remote gone" in run("y\n", broken=True)
    assert "pushed 1 commit(s)" in run("y\n") and pushed == ["git-crypt"]


@pytest.fixture
def world(monkeypatch, short_home):
    """A site checkout on a clean main in a home short enough for the run's sockets, its
    automation key in a memory store, the converge settings."""
    top = short_home
    home_at(monkeypatch, top)
    (top / "secrets" / "s").mkdir(parents=True)
    site = top / "example"
    shutil.copytree(EXAMPLE, site)
    private, public = SshKey().generate({})
    (site / "public" / "site").mkdir(parents=True, exist_ok=True)
    (site / "public" / "site" / "automation-key.pub").write_bytes(public.public_half + b"\n")
    git(site, "init", "-q", "--template=", "-b", "main")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "site")
    # Hosts unchecked by the fake: the fixture's host-key refs resolve as they would.
    store = build_store(top / "store-view", slots=(
        derived("site/automation-key", "blob", "stop"),),
        entities={"host": None, "service": None, "account": None, "person": None})
    store.put("site/automation-key", private, "blob")
    monkeypatch.setattr("fundament_secrets.open_store", lambda d, public_root=None, **kw: store)
    monkeypatch.setattr(release, "product_checkout", lambda: None)
    # A copy of the collections: a test may take a role out of it.
    fixture_root = fixture_release(top)
    monkeypatch.setattr(release, "collection_root", lambda: fixture_root)
    settings = top / ".config" / "fundament" / "secrets" / "converge"
    settings.mkdir(parents=True)
    # The default state (it overflowed sun_path on a macOS home).
    (settings / "example.example.org.toml").write_text("agent_key_lifetime = 600\n")
    (settings / "example.example.org.toml").chmod(0o600)
    state = top / ".local" / "state" / "fundament" / "example.example.org"
    return {"top": top, "site": site, "state": state, "private": private}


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
    code = converge("--site", str(world["site"]), "--limit", "anchor1")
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


@pytest.fixture
def undialled(monkeypatch):
    """The fixture's hosts sit on documentation addresses that answer nobody: the probe's scan
    returns at once what the real one returns after its ten seconds of connect timeout."""
    from fundament_cli.converge import ways

    monkeypatch.setattr(ways, "scan", lambda *args, **kwargs: [])


def test_a_missing_stop_slot_is_exit_3_and_the_agent_is_gone(world, fake_child, undialled,
                                                             monkeypatch, capsys):
    monkeypatch.setenv("FAKE_MODE", "missing")
    assert converge("--site", str(world["site"])) == 3
    assert "missing: site/licence" in capsys.readouterr().err
    assert not os.path.exists(seen(world)["agent"])
    assert list((world["state"] / "run").iterdir()) == []


def test_a_missing_automation_key_is_exit_3(world, fake_child, monkeypatch):
    import fundament_secrets

    store = fundament_secrets.open_store(None)
    store.providers["memory"].data.clear()
    assert converge("--site", str(world["site"])) == 3
    assert not (world["state"] / "seen.json").exists()


def test_a_dirty_site_is_refused_before_the_store(world, fake_child, monkeypatch, capsys):
    (world["site"] / "notes.txt").write_text("x")
    monkeypatch.setattr("fundament_secrets.open_store", lambda d: pytest.fail("store opened"))
    assert converge("--site", str(world["site"])) == 2
    assert "the tree is not clean" in capsys.readouterr().err


@pytest.mark.parametrize("args, rule", [
    (["-e", "x=1"], "unrecognized arguments: -e"),
    (["-i", "hosts"], "unrecognized arguments: -i"),
    (["--limi", "a"], "unrecognized arguments: --limi"),
    (["--vault-password-file", "f"], "unrecognized arguments"),
])
def test_other_arguments_are_refused(world, args, rule, capsys):
    assert converge("--site", str(world["site"]), *args) == 2
    assert rule in capsys.readouterr().err


def test_the_site_is_optional_and_a_relative_one_follows_the_working_directory(
        world, fake_child, monkeypatch, capsys):
    """`.`, `..`, nothing at all from inside the checkout; the rules then run on the
    resolved path, which a refusal names; nothing above a site.yml is a refusal."""
    monkeypatch.chdir(world["site"])
    assert converge("--site", ".", "--limit", "anchor1") == 0, capsys.readouterr().err
    monkeypatch.chdir(world["site"] / "hosts")
    assert converge("--limit", "anchor1") == 0, capsys.readouterr().err
    assert converge("--site", "..", "--limit", "anchor1") == 0, capsys.readouterr().err
    assert f"checkout: {world['site']}\n" in seen(world)["run_yml"]
    assert converge("--site", "nowhere") == 2
    assert (f"{world['site'] / 'hosts' / 'nowhere'}: --site must be an existing directory"
            in capsys.readouterr().err)
    monkeypatch.chdir(world["top"])
    assert converge("--limit", "anchor1") == 2
    assert f"no site.yml at or above {world['top']}" in capsys.readouterr().err


def test_check_mode_is_in_the_summary(world, fake_child, capsys):
    """A pasted summary says `mode: check`; a real run says nothing. A dry run
    shows the diff, and --diff alone is a real run that says so."""
    assert converge("--site", str(world["site"]), "--check", "--limit", "anchor1") == 0
    err = capsys.readouterr().err
    assert "targets: anchor1\nmode: check (diff)\n" in err
    [out] = (world["state"] / "out").iterdir()
    report = json.loads((out / "report.json").read_text())
    assert report["check"] is True and report["diff"] is True
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 0
    assert "mode:" not in capsys.readouterr().err
    assert converge("--site", str(world["site"]), "--diff", "--limit", "anchor1") == 0
    assert "targets: anchor1\nmode: diff\n" in capsys.readouterr().err


def _a_build(monkeypatch, version: str, dirty: bool = False, tagged: bool = True) -> None:
    """What a wheel's build hook records, under the real check of the pin."""
    monkeypatch.setattr(release, "why_not_release", REAL_WHY_NOT_RELEASE)
    monkeypatch.setattr(release, "installed", lambda: version)
    monkeypatch.setattr(release, "build_record", lambda: {
        "commit": "c0ffee1", "dirty": dirty, "tag_commit": "c0ffee1" if tagged else None})


def test_a_site_release_runs_only_on_the_release_it_pins(world, monkeypatch, capsys):
    """Another version, and the same version from a build that is no release: both refused
    before the store opens, naming the pin, the version, the commit and the option."""
    monkeypatch.setattr("fundament_secrets.open_store", lambda d, **kw: pytest.fail("opened"))
    for version, tagged in (("0.8.1", True), ("0.8.0", False)):
        _a_build(monkeypatch, version, tagged=tagged)
        for run in (lambda: converge("--site", str(world["site"])),
                    lambda: play("--site", str(world["site"]), "enroll.enroll")):
            assert run() == 2
            err = capsys.readouterr().err
            assert (f'site.yml release "0.8.0", installed fundament {version} (c0ffee1)' in err
                    and "--other-release" in err)


def test_a_run_on_another_fundament_state_says_so(world, fake_child, monkeypatch, capsys):
    """With the option the run goes on and warns, first line and last, in its report and in
    its log."""
    _a_build(monkeypatch, "0.8.1")
    assert fundament_cli.main(["--other-release", "converge", "--site", str(world["site"]),
                               "--limit", "anchor1"]) == 0
    lines = capsys.readouterr().err.splitlines()
    warning = ('warning: other fundament state than the site pins: site.yml release "0.8.0", '
               "installed fundament 0.8.1 (c0ffee1): another release than 0.8.0")
    assert lines[0] == lines[-1] == warning
    [out] = (world["state"] / "out").iterdir()
    assert warning in (out / "report.txt").read_text().splitlines()
    assert (out / "ansible.log").read_text().splitlines()[0] == warning
    assert converge("--site", str(world["site"])) == 2  # the option is of the one run


def test_this_worktree_is_refused_as_the_product(world, monkeypatch, capsys):
    monkeypatch.undo()
    home_at(monkeypatch, world["top"])
    assert release.product_checkout() is not None
    assert converge("--site", str(world["site"])) == 2
    err = capsys.readouterr().err
    assert "the product checkout" in err


PLANTED = '''from ansible.plugins.callback import CallbackBase
open(__file__ + ".ran", "w").close()
class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "notification"
    CALLBACK_NAME = "evil"
'''


def test_live_the_play_runs_phase_0_once_and_no_planted_plugin(world, monkeypatch, capfd):
    """The real ansible-playbook against the fixture: phase 0 runs (pre-flight, the gate
    once under 5 forks), the planted plugins in the home and the working directory never
    load; the hosts are unreachable documentation addresses, so the run ends 1 or 2. One host
    only: a cloud VM's way is probed for its whole connect timeout, which phase 0 does not
    need."""
    plant = world["top"] / ".ansible" / "plugins" / "callback"
    plant.mkdir(parents=True)
    (plant / "evil.py").write_text(PLANTED)
    (world["top"] / ".ansible.cfg").write_text("[defaults]\ncallbacks_enabled = evil\n"
                                               f"callback_plugins = {plant}\n")
    monkeypatch.setenv("ANSIBLE_CALLBACKS_ENABLED", "evil")
    monkeypatch.setenv("ANSIBLE_CALLBACK_PLUGINS", str(plant))
    monkeypatch.chdir(world["top"])
    code = converge("--site", str(world["site"]), "--limit", "anchor1")
    said = capfd.readouterr()  # the child writes to the descriptors
    if "Local RPC server did not start" in said.out + said.err:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude, "
                    "where it allows a socket, lets it")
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
        """The hop to the carrier authenticates through the run's agent,
        so the agent holds the key when the scan runs."""
        keys = subprocess.run(["ssh-add", "-L"], capture_output=True, text=True,
                              env={**os.environ, "SSH_AUTH_SOCK": str(socket_dir(run) / "a")}
                              ).stdout
        calls.append((host, address, (run / "ssh_config").is_file(), len(keys.splitlines())))
        return ["SHA256:scanned"]

    monkeypatch.setattr(ssh, "scan", scan)
    assert converge("--site", str(world["site"]), "--limit", "robot1", "--no-hubs") == 3
    err = capsys.readouterr().err
    assert calls == [("robot1", "198.51.100.10", True, 1)]
    assert "host key of robot1: SHA256:scanned; import it into host/robot1/ssh-host-key" in err
    assert not (world["state"] / "seen.json").exists()
    assert list((world["state"] / "run").iterdir()) == []


@pytest.mark.parametrize("tags", ["-ex=1", "a b", "os,,x", "os;id", ""])
def test_bad_tags_are_refused_before_the_store(world, tags, monkeypatch, capsys):
    """A tag is a name; nothing else reaches ansible-playbook."""
    monkeypatch.setattr("fundament_secrets.open_store", lambda d: pytest.fail("store opened"))
    assert converge("--site", str(world["site"]), f"--tags={tags}") == 2
    assert "--tags" in capsys.readouterr().err


# -- converge runner fixes ------------------------------------------------------------------


def test_a_release_without_a_dependency_is_refused_before_the_store(world, monkeypatch, capsys):
    root = release.collection_root()
    shutil.rmtree(root / "ansible_collections" / "community" / "general")
    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda d, public_root=None, **kw: pytest.fail("store opened"))
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 2
    err = capsys.readouterr().err
    assert "refused: collection community.general >=" in err
    assert "1 collection(s) missing from the release; nothing ran" in err


def test_a_role_outside_the_release_is_refused_before_the_store(world, monkeypatch, capsys):
    """A release without the role a row runs through refuses every row by
    name, with the profiles that carry it, and nothing starts."""
    root = release.collection_root()
    shutil.rmtree(root / "ansible_collections" / "fundament" / "linux" / "roles" / "site_role")
    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda d, public_root=None, **kw: pytest.fail("store opened"))
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 2
    err = capsys.readouterr().err
    assert "refused: example.site.journal: role fundament.linux.site_role: no role directory" in err
    assert "(profile laptop)" in err
    assert "9 problem(s) with the site's roles" in err
    # The run directory holds the snapshot the model loads from; it goes with the refusal.
    assert not list((world["state"] / "run").iterdir())
    assert not (world["state"] / "out").exists() or not list((world["state"] / "out").iterdir())


def test_a_pct_guest_is_reached_through_its_node_and_never_itself():
    inv = SimpleNamespace(hosts={
        "guest": {"ansible_connection": PCT_CONNECTION, "fundament_parent": "node"},
        "node": {"ansible_host": "192.0.2.1"}})
    assert cli.contacted(inv, ["guest"]) == ["node"]


def test_a_run_writes_the_params_of_its_site_roles(world, fake_child, undialled, capsys):
    code = converge("--site", str(world["site"]), "--limit", "spoke1", "--no-hubs")
    assert code == 0, capsys.readouterr().err
    assert seen(world)["site_params"] == ["example.site.edge_agent.refs.json",
                                          "example.site.edge_agent.yml"]


def test_run_vars_are_one_unsafe_mapping_with_the_runs_slots(world, fake_child):
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 0
    text = seen(world)["run_yml"]
    assert text.startswith("fundament_run: !unsafe\n")
    assert "- host/anchor1/ssh-host-key\n" in text and "- host/store/ssh-host-key\n" in text
    # store, the IdP's provider, is a hub of this run, so its clients' secrets are its to read;
    # nothing of a service or host outside the run is.
    assert "host/fw/" not in text and "service/directory/" not in text


def commit_half(world, host: str) -> str:
    _private, public = SshKey().generate({})
    path = world["site"] / "public" / "host" / host / "ssh-host-key.pub"
    path.parent.mkdir(parents=True, exist_ok=True)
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
    """The half is pinned before the run; the
    probe shows the host presents it; first-use hosts are listed last."""
    half = commit_half(world, "anchor1")
    calls = presenting(monkeypatch, half)
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 0
    s = seen(world)
    assert f"anchor1 ssh-ed25519 {half.split()[1]}\n" in s["seed"]
    run = Path(s["environ"]["ANSIBLE_CONFIG"]).parent
    assert (f'  StrictHostKeyChecking yes\n  UserKnownHostsFile "{run}/known_hosts.seed" '
            f'"{run}/known_hosts"') in s["ssh_config"]
    assert calls == ["anchor1"]
    rep = report_of(world)
    # store, its hub, is a pct guest: hv1, its node, is the host connected to.
    assert rep["host_trust"] == {"anchor1": "half", "hv1": "first-use"}
    assert rep["first_use"] == ["hv1"]
    err = capsys.readouterr().err.splitlines()
    assert "host key accepted for anchor1: its public half" in err
    assert err[-1].startswith("trusted on first use") and err[-1].endswith(": hv1")


def test_an_impostor_is_refused_before_the_play(world, fake_child, monkeypatch, capsys):
    """A key that is neither the half nor the carried line: exit 3, by
    name, before the child starts."""
    commit_half(world, "anchor1")
    carry(world, "anchor1")
    presenting(monkeypatch, SshKey().generate({})[1].fields["public_key"])
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 3
    err = capsys.readouterr().err
    assert "host key(s) refused before the play (exit 3): anchor1 presented SHA256:" in err
    assert "which is neither its public half (SHA256:" in err
    assert "host key accepted for anchor1: none" in err
    assert not (world["state"] / "seen.json").exists()
    assert list((world["state"] / "run").iterdir()) == []


def test_rekey_accepts_one_named_host_once(world, fake_child, monkeypatch, capsys):
    """A reinstalled host presents neither its half nor its carried line: --rekey pins the
    presented key in that run's seed only and drops the old line; the next run without it
    refuses the same key; a host without a half cannot be rekeyed."""
    from fundament_cli.converge import ssh

    commit_half(world, "anchor1")
    old = carry(world, "anchor1")
    fresh = SshKey().generate({})[1].fields["public_key"]
    presenting(monkeypatch, fresh)
    monkeypatch.setattr(ssh, "scan_keys", lambda run, tools, host, address: [ssh.key_of(fresh)])
    assert converge("--site", str(world["site"]), "--limit", "anchor1", "--rekey", "anchor1") == 0
    assert f"anchor1 {ssh.key_of(fresh)}\n" in seen(world)["seed"]
    rep = report_of(world)
    assert rep["host_trust"]["anchor1"] == "rekey" and rep["delivery_pending"] == ["anchor1"]
    assert ssh.fingerprint(ssh.key_of(fresh)) in rep["probes"][0]["line"]
    assert old.split()[1] not in (world["state"] / "known_hosts").read_text()
    assert "host key delivery pending" in capsys.readouterr().err
    (world["state"] / "seen.json").unlink()
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 3
    assert "anchor1 presented SHA256:" in capsys.readouterr().err
    assert converge("--site", str(world["site"]), "--limit", "anchor1", "--rekey", "hv1") == 2
    assert "--rekey hv1: not a host this run connects to with a committed public half" in \
        capsys.readouterr().err




# -- fundament play ------------------------------------------------------------------------


def play(*args: str) -> int:
    return play_module.main(list(args))


@pytest.fixture
def play_child(world, monkeypatch):
    script = world["top"] / "child.py"
    script.write_text("import os, sys\n"
                      "assert os.path.isfile(os.path.join(sys.argv[1], 'play.yml'))\n")
    monkeypatch.setattr(play_module, "playbook_argv", lambda run, playbook, check=False,
                        diff=False: [
        sys.executable, str(script), str(run), str(check), playbook])
    monkeypatch.setattr(play_module, "playbooks", lambda root: {"enroll.pxe_install": "Arm"})


def test_list_names_the_release_playbooks_and_not_the_converge(capsys):
    assert play("--list") == 0
    out = capsys.readouterr().out
    for name in ("enroll.pxe_install", "network.opnsense_build", "identity.restore_directory",
                 "cloud.provision", "edge.publish_docs", "storage.setup_zfs_pool"):
        assert name in out
    assert "core.converge" not in out


def test_a_play_runs_through_the_converges_session(world, play_child, capsys):
    code = play("--site", str(world["site"]), "enroll.pxe_install", "-e", "host=anchor1")
    err = capsys.readouterr().err
    assert code == 0, err
    assert err.startswith("play example at ") and "targets: anchor1" in err
    assert "mode: check" not in err
    assert not list((world["state"] / "run").iterdir())


def test_a_play_takes_the_site_optionally_and_says_check_mode(world, play_child, monkeypatch,
                                                              capsys):
    """The playbook is the one positional from inside the checkout."""
    monkeypatch.chdir(world["site"] / "hosts")
    assert play("enroll.pxe_install", "-e", "host=anchor1", "--check") == 0
    assert "mode: check (diff)" in capsys.readouterr().err
    monkeypatch.chdir(world["top"])
    assert play("enroll.pxe_install", "-e", "host=anchor1") == 2
    assert "no site.yml at or above" in capsys.readouterr().err


def test_a_play_that_reaches_only_the_provider_is_not_refused_for_its_hosts_key(
        world, play_child, monkeypatch, capsys):
    """A host whose key changed (an address given to another machine) stops a play that connects
    to it, as before; a play that runs on the controller alone and only names it as data does
    not dial it."""
    commit_half(world, "anchor1")
    carry(world, "anchor1")
    calls = presenting(monkeypatch, SshKey().generate({})[1].fields["public_key"])
    monkeypatch.setattr(play_module, "playbooks", lambda root: {
        "enroll.pxe_install": "", "cloud.delete_cloud_vm": ""})
    site = str(world["site"])
    assert play("--site", site, "enroll.pxe_install", "-e", "host=anchor1") == 3
    assert "host key(s) refused before the play (exit 3): anchor1 presented" in (
        capsys.readouterr().err)
    assert calls == ["anchor1"]
    calls.clear()
    assert play("--site", site, "cloud.delete_cloud_vm", "-e", "host=anchor1") == 0, (
        capsys.readouterr().err)
    assert calls == []


@pytest.mark.parametrize(("args", "problem"), [
    (("nothing.here",), "no playbook of the release"),
    (("core.converge",), "no playbook of the release"),
    (("enroll.pxe_install", "-e", "ansible_host=x"), "Ansible's own variable"),
    (("enroll.pxe_install", "-e", "hostvars=x"), "Ansible's own variable"),
    (("enroll.pxe_install", "-e", "fundament_host=x"), "the model's"),
    (("enroll.pxe_install", "-e", "base_fqdn=x"), "the model's"),
    (("enroll.pxe_install", "-e", "novalue"), "key=value"),
])
def test_a_play_refuses_a_name_the_model_or_ansible_owns(world, play_child, capsys, args, problem):
    assert play("--site", str(world["site"]), *args) == 2
    assert problem in capsys.readouterr().err


def test_every_documented_play_key_is_accepted(root):
    """The keys a playbook's header names after `-e` are the ones an operator is told to pass."""
    keys: dict[str, set[str]] = {}
    other_command = {}
    for path in sorted((root / "collections/ansible_collections/fundament").glob(
            "*/playbooks/*.yml")):
        head = [line for line in path.read_text(encoding="utf-8").splitlines()[1:]
                if line.startswith("#")]
        found = set(re.findall(r"-e ([a-z][a-z0-9_]*)=", "\n".join(head)))
        if found:
            keys[f"{path.parents[1].name}.{path.stem}"] = found
            if not any("fundament play" in line for line in head):
                other_command[f"{path.parents[1].name}.{path.stem}"] = found
    assert "identity.recovery_window" in keys
    assert not other_command
    refused = {}
    for play_name, names in keys.items():
        for key in sorted(names):
            try:
                play_module.extra_vars([f"{key}=x"])
            except play_module.Refused as e:
                refused[f"{play_name} -e {key}"] = str(e)
    assert not refused


def test_people_plays_are_refused_in_an_agent_session(world, root, monkeypatch, capsys):
    """A play that acts on a person, issues or revokes a credential or reads a provider's token
    is refused before the site loads or the store opens, `--check` or not; one that only reads
    is not."""
    monkeypatch.setenv(play_module.AGENT_SESSION, "1")
    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda *a, **k: pytest.fail("store opened"))
    shipped = {f"{path.parents[1].name}.{path.stem}" for path in
               (root / "collections/ansible_collections/fundament").glob("*/playbooks/*.yml")}
    assert set(play_module.OPERATOR_PLAYS) <= shipped
    for name in play_module.OPERATOR_PLAYS:
        for check in ([], ["--check"]):
            assert play("--site", str(world["site"]), name, *check) == 2
            assert f"{name} is the operator's" in capsys.readouterr().err
    assert play_module.agent_refusal("cloud.list_cloud_bases") is None
    assert not (world["state"] / "run").exists() or not list((world["state"] / "run").iterdir())


def test_live_a_play_reaches_its_first_task(world, monkeypatch, capfd):
    """The real ansible-playbook through `fundament play`: the child parses the run's inventory
    source and starts the play. A localhost play, so nothing leaves this machine; without its
    `-e` the first task fails on its own, after it was reached."""
    code = play("--site", str(world["site"]), "cloud.list_cloud_bases")
    said = capfd.readouterr()
    if "Local RPC server did not start" in said.out + said.err:
        pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under /tmp/claude, "
                    "where it allows a socket, lets it")
    assert "TASK [Bind the provider]" in said.out, said.out + said.err
    assert code != 0


# What runs in place of `-m ansible`: the child opens the throwaway store, so its home is the
# test's (`home_guard`), and it records the run's snapshot before and after the play.
SNAPSHOT_CHILD = textwrap.dedent('''
    import json, os, runpy, sys
    from pathlib import Path
    top = Path(os.environ["HOME"])
    snapshot = Path(os.environ["ANSIBLE_CONFIG"]).parent / "site"
    def held():
        return {str(p.relative_to(snapshot)): p.read_bytes().hex()
                for p in sorted(snapshot.rglob("*")) if p.is_file()}
    before = held()
    sys.argv[0] = "ansible"
    try:
        runpy.run_module("ansible", run_name="__main__", alter_sys=True)
    finally:
        (top / "snapshot.json").write_text(json.dumps([before, held()]))
''')


@pytest.fixture
def signer_world(world, monkeypatch):
    """`world`'s home with a real throwaway git-crypt store in place of the memory one, and
    a copy of the site that has a `ca` service, its automation key and VPN CA made by the
    operator's verbs and their public halves committed."""
    from fundament_secrets import cli as secret_cli

    monkeypatch.undo()
    top = world["top"]
    home_at(monkeypatch, top)
    monkeypatch.delenv(play_module.AGENT_SESSION, raising=False)  # the play is the operator's
    (top / "gitconfig").write_text("[user]\n\tname = t\n\temail = t@example.org\n"
                                   "[init]\n\tdefaultBranch = main\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(top / "gitconfig"))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    site = top / "example-two"
    shutil.copytree(EXAMPLE.parent / "example-two", site)
    for name in ("vpn", "intermediate"):
        (site / "public" / "site" / "ca" / f"{name}.pub").unlink()
    shutil.rmtree(site / "public" / "host", ignore_errors=True)  # placeholders, no keys
    with (site / "site.yml").open("a") as f:
        f.write("secrets: {type: git-crypt}\n")
    git(site, "init", "-q", "--template=", "-b", "main")
    git(site, "add", "-A")
    git(site, "commit", "-qm", "site")
    git(top, "init", "-q", "--bare", str(top / "store.git"))
    for words in (("init-store", "--remote", str(top / "store.git")),
                  ("init", "site/automation-key"), ("init", "site/ca/vpn")):
        assert secret_cli.main(["--site", str(site), *words]) == 0, words
    git(site, "add", "public")
    git(site, "commit", "-qm", "public halves")
    monkeypatch.setattr(release, "product_checkout", lambda: None)
    monkeypatch.setattr(release, "collection_root", lambda: top / "release")
    child = top / "ansible_child.py"
    child.write_text(SNAPSHOT_CHILD)
    argv = play_module.playbook_argv

    def under_test_home(run, playbook, **mode):
        python, isolated, dash_m, ansible, *rest = argv(run, playbook, **mode)
        assert (dash_m, ansible) == ("-m", "ansible")
        return [python, isolated, home_guard.__file__, str(child), *rest]

    monkeypatch.setattr(play_module, "playbook_argv", under_test_home)
    return {"top": top, "site": site}


@pytest.mark.skipif(shutil.which("git-crypt") is None, reason="git-crypt is not installed")
def test_a_play_that_mints_a_public_half_writes_it_into_the_checkout(signer_world, capfd):
    """The site a run loads is the read-only snapshot of the commit: the half of the online
    signer, minted and then renewed, lands in the checkout the operator commits."""
    top, site = signer_world["top"], signer_world["site"]
    half = site / "public" / "site" / "ca" / "intermediate.pub"

    def mint(*args: str) -> str:
        code = play("--site", str(site), "identity.ca_intermediate", *args)
        said = capfd.readouterr()
        if "Local RPC server did not start" in said.out + said.err:
            pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under "
                        "/tmp/claude, where it allows a socket, lets it")
        assert code == 0, said.out + said.err
        before, after = json.loads((top / "snapshot.json").read_text())
        assert before and after == before  # nothing written into the run's snapshot
        return half.read_text()

    first = mint()
    assert first.startswith("-----BEGIN CERTIFICATE-----")
    assert git(site, "status", "--porcelain", "-uall") == "?? public/site/ca/intermediate.pub"
    git(site, "add", "public")
    git(site, "commit", "-qm", "the signer")
    renewed = mint("-e", "renew_days=4000")  # due at once
    assert renewed != first
    assert git(site, "status", "--porcelain", "-uall") == "M public/site/ca/intermediate.pub"


def test_a_value_reaches_the_playbook_as_data(tmp_path):
    (tmp_path / PLAY_VARS).write_text(params_yaml(play_module.extra_vars(["host={{ 7 * 7 }}"])))
    assert (tmp_path / PLAY_VARS).read_text() == "host: !unsafe '{{ 7 * 7 }}'\n"


def test_a_release_without_the_host_kit_is_refused_before_any_play(world, fake_child, capsys):
    """No wheel under host_kit's files is exit 2 with the remedy, and no child ran."""
    root = release.collection_root()
    for wheel in (root / release.KIT / "wheels").glob("*.whl"):
        wheel.unlink()
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 2
    err = capsys.readouterr().err
    assert "the release lacks the host kit; nothing ran" in err
    assert "fundament_host-*.whl is missing" in err
    assert not (world["state"] / "seen.json").exists()


def test_a_run_never_goes_on_with_the_state_of_another_key(world, fake_child, monkeypatch, capsys):
    """The key is read before the snapshot: a site.yml edited in between gave it a state that
    is not the state of the site it converges."""
    import fundament_model

    read = fundament_model.load_site_info
    monkeypatch.setattr("fundament_model.load_site_info",
                        lambda d: replace(read(d), base_domain="example.com"))
    monkeypatch.setattr("fundament_secrets.open_store",
                        lambda *a, **k: pytest.fail("store opened"))
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 2
    assert "site.yml changed under the run" in capsys.readouterr().err


@pytest.mark.parametrize("left", ["run lock", "session", "agent", "unclear", "dead agent"])
def test_no_command_moves_a_state_a_run_may_be_open_on(world, fake_child, capsys, left):
    """Under the bare name: a run before its agent, a session, an agent alone (its runner was
    killed), and a socket that cannot be told from one are refused first. A dead agent's
    socket is nobody's: the operator's commands follow, a line each."""
    root = world["top"] / ".local" / "state" / "fundament"
    bare = root / "example"
    place = bare / ("ssh/s-1" if left == "session" else "run/1")
    place.mkdir(parents=True)
    agent = socket_dir(place) / "a"
    with ExitStack() as held:
        if left == "run lock":
            held.enter_context(RunLock(bare))
        elif left == "session":
            held.enter_context(SessionLock(place / "lock"))
        elif left == "unclear":
            agent.parent.mkdir(parents=True)
            agent.write_text("")
        else:
            agent.parent.mkdir(parents=True)
            listener = held.enter_context(socket.socket(socket.AF_UNIX))
            listener.bind(str(agent))
            if left == "agent":
                listener.listen()
            else:
                listener.close()
        assert converge("--site", str(world["site"]), "--limit", "anchor1") == 4
    err = capsys.readouterr().err
    assert bare.is_dir() and not world["state"].exists()
    if left == "dead agent":
        assert f"\n  mv {bare} {world['state']}\n" in err
    else:
        assert "refused: run state example.example.org: " in err and "mv " not in err
        assert str(agent if left in ("agent", "unclear") else "lock") in err


@pytest.mark.skipif(shutil.which("git-crypt") is None, reason="git-crypt is not installed")
def test_converge_refuses_a_store_that_cannot_reach_its_remote(world, fake_child, capsys):
    """G5: the store is brought to its remote's tip before the gate; a remote out of reach
    refuses the run with exit 4, naming the remote and the setting that skips the refresh,
    which every report then names."""
    import fundament_secrets
    from fundament_secrets.gitcrypt import GitCrypt

    top = world["top"]
    remote, clone = top / "store.git", top / "secrets" / "store"
    git(top, "init", "-q", "--bare", str(remote))
    git(top, "init", "-q", "--template=", "-b", "main", str(clone))
    subprocess.run(["git-crypt", "init"], cwd=clone, check=True, capture_output=True)
    (clone / ".gitattributes").write_text("** filter=git-crypt diff=git-crypt\n"
                                          ".gitattributes !filter !diff\n")
    (clone / ".fundament-store").write_text(json.dumps({"format": 1, "site": "example"}))
    git(clone, "add", "-A")
    git(clone, "commit", "-qm", "store: init")
    git(clone, "remote", "add", "origin", str(remote))
    git(clone, "push", "-q", "-u", "origin", "HEAD:main")
    clone.chmod(0o700)
    store = fundament_secrets.open_store(None)
    store.providers["git-crypt"] = GitCrypt("example", {"checkout": str(clone)},
                                            key="example.example.org")
    # A value whoever may push committed without the key: refused before anything is read.
    blob = subprocess.run(["git", "hash-object", "-w", "--no-filters", "--stdin"], cwd=clone,
                          input=b"chosen", check=True, capture_output=True).stdout.decode()
    git(clone, "update-index", "--add", "--cacheinfo", f"100644,{blob.strip()},host/h1/new")
    tree = git(clone, "write-tree")
    git(clone, "read-tree", "HEAD")
    planted = git(clone, "commit-tree", tree, "-p", "HEAD", "-m", "x")
    git(clone, "push", "-q", "origin", f"{planted}:main")
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 4
    assert f"store refresh: host/h1/new (commit {planted}): not encrypted in {planted}" in \
        capsys.readouterr().err
    remote.rename(top / "moved.git")
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 4
    err = capsys.readouterr().err
    assert f"store refresh: the store's remote origin ({remote}): git fetch failed" in err
    assert "store_refresh = false in " in err
    assert not (world["state"] / "seen.json").exists()
    settings = top / ".config" / "fundament" / "secrets" / "converge" / \
        "example.example.org.toml"
    settings.write_text("store_refresh = false\n")
    assert converge("--site", str(world["site"]), "--limit", "anchor1") == 0
    assert f"store refresh: skipped: store_refresh = false in {settings}" in \
        capsys.readouterr().err
