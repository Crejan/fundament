"""local_accounts on stand-in hosts: the role's own tasks under the real ansible-playbook, its
inputs from the real binding. Every module that reads or changes a host is the stand-in's, so
no account of this machine is read or locked. A dry run, the real run, and one after a return.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from once_per_run import once_per_run

from fundament_model import load_site
from fundament_model.bindings import bind_local_accounts
from fundament_model.entities import FIRST_ID

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/linux/roles/local_accounts"
EXAMPLE = ROOT / "tests" / "model" / "fixtures" / "sites" / "example-two"
RECORD = "/var/lib/fundament/local-accounts.json"
HARMLESS = {"ansible.builtin.set_fact", "ansible.builtin.assert", "ansible.builtin.debug"}
STAND_INS = {"getent", "stat", "slurp", "group", "user", "file", "authorized_key", "package",
             "template", "command"}
KEYWORDS = {"name", "register", "when", "loop", "loop_control", "vars", "no_log", "changed_when",
            "failed_when", "check_mode"}
NOBODY = ["x", "65534", "65534", "", "/", ""]
HASH = "$6$standin$"  # the stand-in's too
GRANT = {"grants": {"player": {"description": "The player's restart.", "group": "ent-media",
                               "commands": ["/usr/bin/true"]}}}


def _row(uid: int) -> list[str]:
    return ["x", str(uid), str(uid), "", "", ""]


def _host(record: dict | None = None, groups: dict | None = None, shadowless: str = "",
          stuck: str = "", broken: str = "", **uids: int) -> dict:
    return {"passwd": {"root": _row(0), "nobody": NOBODY,
                       **{name: _row(uid) for name, uid in uids.items()}},
            "group": {"root": ["x", "0", ""],
                      **{name: ["x", str(gid), members]
                         for name, (gid, members) in (groups or {}).items()}},
            "shadow": {name: [HASH, "20000", "0", "99999", "7", "", "", ""]
                       for name in uids if name != shadowless},
            "stuck": [stuck],  # the lock reports nothing and the expiry does not come
            "broken": broken,  # no cut, or no /etc/shadow to read
            "files": {**{f"/etc/ssh/admin_keys/{name}": "a key" for name in uids},
                      **({RECORD: json.dumps(record)} if record else {})}}


# On every host dave (1002) has left by a disabled row and erin (1003) is retired; carol
# (1001) and the account runner (2100) are users of the model. No record: all were adopted.
# scanner is another role's group; nobody but dave is in ent-media, which a grant names.
HOSTS = {
    "adopted": _host(None, {"team": (2001, "carol,erin"), "family": (2000, "carol,dave"),
                            "ent-media": (2002, "dave"), "scanner": (300, "dave,zoe")},
                     carol=1001, dave=1002, erin=1003, zoe=1500),
    "recorded": _host({"users": ["dave", "olga"], "groups": [], "locked": []},
                      {"team": (2001, "olga"), "scanner": (300, "olga")}, dave=1002, olga=1004),
    "shadowless": _host(shadowless="dave", dave=1002, erin=1003),
    "stuck": _host(stuck="dave", dave=1002, erin=1003),
    "cutless": _host(broken="cut", dave=1002), "unreadable": _host(broken="file", dave=1002),
    "quiet": _host(carol=1001),
    "uid": _host(dave=1502),
    "login": _host(david=1002),
    "again": _host(erin=1010),
    "root": _host(), "low": _host(old=FIRST_ID - 1),
    "account": _host(runner=2100), "enabled": _host(carol=1001),
    # carol had ent-media before the role, which the model does not give her, and nobody else.
    "narrowed": _host(None, {"team": (2001, "carol"), "family": (2000, "carol"),
                             "ent-media": (2002, "carol"), "scanner": (300, "carol")},
                      carol=1001),
}
# A leaver the model cannot name (the load refuses it), handed to the role all the same.
FORGED = {"root": ("root", 0), "low": ("old", FIRST_ID - 1),
          "account": ("runner", 2100), "enabled": ("carol", 1001)}


def _site(path: Path, dave_left: bool):
    shutil.copytree(EXAMPLE, path)
    with (path / "identity.yml").open("a") as handle:
        handle.write(yaml.safe_dump(GRANT))
    if dave_left:
        rows = yaml.safe_load((path / "persons.yml").read_text())
        rows["dave"] |= {"enabled": False, "left": "2026-02-01"}
        (path / "persons.yml").write_text(yaml.safe_dump(rows))
    return load_site(path)


def _role(tmp: Path) -> None:
    """The role with every module that reaches a host exchanged for the stand-in's."""
    role = tmp / "roles" / "local_accounts"
    shutil.copytree(ROLE, role)
    tasks = role / "tasks" / "main.yml"
    text = re.sub(r"(?m)^  (ansible\.(?:builtin|posix)\.(\w+)):",
                  lambda m: m[0] if m[1] in HARMLESS else f"  stand_in.host.{m[2]}:",
                  tasks.read_text())
    plugins = tmp / "collections" / "ansible_collections" / "stand_in" / "host" / "plugins/action"
    plugins.mkdir(parents=True)
    for task in yaml.safe_load(text):
        for key in set(task) - KEYWORDS - HARMLESS:
            namespace, _, module = key.rpartition(".")
            assert namespace == "stand_in.host" and module in STAND_INS, f"{key}: no stand-in"
    for module in (*STAND_INS, "dump"):
        shutil.copy(Path(__file__).with_name("stand_in_host.py"), plugins / f"{module}.py")
    tasks.write_text(text)


class Run:
    def __init__(self, tmp: Path, site, name: str, *args: str) -> None:
        bound = bind_local_accounts(site, "desk1")
        bound["local_accounts_passwords"] = {}  # no store is opened here
        hosts = {}
        for host in HOSTS:
            leavers = bound["local_accounts_leavers"]
            if host in FORGED:
                leavers = [*leavers, dict(zip(("name", "uid"), FORGED[host], strict=True))]
            hosts[host] = {"local_accounts_leavers": leavers}
        inventory = tmp / f"{name}.yml"
        inventory.write_text(yaml.safe_dump({"all": {
            "hosts": hosts, "vars": {**bound, "stand_in_state": str(tmp / "state")}}}))
        play = tmp / "play.yml"
        play.write_text(yaml.safe_dump([{
            "hosts": "all", "connection": "local", "gather_facts": False, "tasks": [{
                "block": [{"ansible.builtin.import_role": {"name": "local_accounts"}}],
                "always": [{"stand_in.host.dump": {}}]}]}]))
        (tmp / "home").mkdir(exist_ok=True)
        env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
               "ANSIBLE_ROLES_PATH": str(tmp / "roles"),
               "ANSIBLE_COLLECTIONS_PATH": str(tmp / "collections")}
        done = subprocess.run(  # -v prints every result, so what must not be printed shows
            [str(Path(sys.executable).parent / "ansible-playbook"), "-v", "-i", str(inventory),
             str(play), *args], cwd=tmp, capture_output=True, text=True, env=env, check=False)
        self.said = done.stdout + done.stderr
        if "Local RPC server did not start" in self.said:
            pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under "
                        "/tmp/claude lets it")
        self.hosts = {h: json.loads((tmp / "state" / f"{h}.json").read_text()) for h in HOSTS}
        self.held = {h: (tmp / "state" / f"{h}.held").read_text() for h in HOSTS}

    def failed(self, host: str) -> str:
        """The host's failure; a host that did not fail has none."""
        found = [line for line in self.said.splitlines()
                 if line.startswith(f"fatal: [{host}]: FAILED!")]
        return found[0] if found else ""

    def expired(self, host: str) -> list[str]:
        return sorted(n for n, row in self.hosts[host]["shadow"].items() if row[6] == "0")

    def groups(self, host: str, name: str) -> list[str]:
        return sorted(g for g, row in self.hosts[host]["group"].items()
                      if name in row[2].split(","))

    def record(self, host: str) -> dict:
        return json.loads(self.hosts[host]["files"][RECORD])


def _runs(tmp: Path) -> dict[str, Run]:
    tmp.mkdir()
    _role(tmp)
    (tmp / "state").mkdir()
    for host, state in HOSTS.items():
        (tmp / "state" / f"{host}.json").write_text(json.dumps(state))
    left = _site(tmp / "left" / "example-two", dave_left=True)
    back = _site(tmp / "back" / "example-two", dave_left=False)
    return {"dry": Run(tmp, left, "dry", "--check"), "real": Run(tmp, left, "real"),
            "back": Run(tmp, back, "back")}


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> dict[str, Run]:
    return once_per_run(tmp_path_factory, "local-accounts", _runs)


def _untouched(runs: dict[str, Run], host: str, said: str) -> None:
    for run in (runs["dry"], runs["real"]):
        assert said in run.failed(host), run.said
        assert run.hosts[host] == HOSTS[host]


def test_a_leavers_account_is_locked_whoever_made_it(runs):
    real = runs["real"]
    assert not real.failed("adopted") and not real.failed("recorded"), real.said
    assert real.expired("adopted") == ["dave", "erin"]
    assert real.expired("recorded") == ["dave", "olga"]  # olga: by the record alone, as before
    for host in ("adopted", "recorded"):
        assert "/etc/ssh/admin_keys/dave" not in real.hosts[host]["files"]
        assert {"dave", "erin"} & set(HOSTS[host]["passwd"]) <= set(real.hosts[host]["passwd"])
    assert real.record("adopted")["locked"] == ["dave", "erin"]
    assert not {"dave", "erin"} & set(real.record("adopted")["users"])


def test_a_leavers_login_under_another_uid_is_named_and_not_touched(runs):
    _untouched(runs, "uid", "account dave has uid 1502, the leaver dave uid 1002")


def test_a_leavers_uid_under_another_login_is_named_and_not_touched(runs):
    _untouched(runs, "login", "account david has uid 1002, the leaver dave uid 1002")


def test_a_login_handed_out_again_is_not_the_leavers(runs):
    _untouched(runs, "again", "account erin has uid 1010, the leaver erin uid 1003")


def test_root_and_a_uid_below_the_persons_range_are_never_locked(runs):
    _untouched(runs, "root", "leaver root has uid 0, below 1000: no person")
    _untouched(runs, "low", "leaver old has uid 999, below 1000: no person")


def test_an_account_of_the_model_is_never_locked(runs):
    _untouched(runs, "account", "leaver runner is a user of the model on this host")


def test_an_enabled_person_is_never_locked(runs):
    _untouched(runs, "enabled", "leaver carol is a user of the model on this host")
    for host in ("adopted", "quiet"):  # the binding names her to no host
        assert not runs["real"].failed(host), runs["real"].said
        assert "carol" not in runs["real"].expired(host)


def test_an_account_the_model_never_named_is_not_touched(runs):
    real = runs["real"].hosts["adopted"]
    assert real["passwd"]["zoe"] == HOSTS["adopted"]["passwd"]["zoe"]
    assert real["shadow"]["zoe"] == HOSTS["adopted"]["shadow"]["zoe"]
    assert "/etc/ssh/admin_keys/zoe" in real["files"]


def test_the_dry_run_names_each_account_it_would_lock_and_changes_nothing(runs):
    dry = runs["dry"]
    for host, name, uid in (("adopted", "dave", 1002), ("adopted", "erin", 1003),
                            ("recorded", "dave", 1002), ("recorded", "olga", 1004)):
        assert (f"{host}: account {name}, uid {uid}, is no longer in the model and the real run "
                "locks it") in dry.said, dry.said
    assert dry.hosts == HOSTS


def test_a_return_unlocks_an_adopted_account(runs):
    back = runs["back"]
    assert not back.failed("adopted"), back.said
    assert back.expired("adopted") == ["erin"]
    assert back.record("adopted")["locked"] == ["erin"]
    assert back.groups("adopted", "dave") == ["ent-media", "family", "scanner"]


def test_a_locked_account_is_out_of_the_roles_groups_and_of_no_other(runs):
    real = runs["real"]
    assert real.groups("adopted", "dave") == real.groups("recorded", "olga") == ["scanner"]
    assert real.groups("adopted", "erin") == []
    assert real.groups("adopted", "zoe") == ["scanner"]
    for name, groups in (("dave", "ent-media, family"), ("erin", "team")):
        assert re.search(rf"account {name}, .* the real run locks it, out of the groups {groups}\"",
                         runs["dry"].said), runs["dry"].said


def test_a_person_is_in_no_identity_group_the_model_does_not_give(runs):
    dry, real, back = runs["dry"], runs["real"], runs["back"]
    assert ("narrowed: user carol is not in group ent-media by the model, the real run takes "
            "it out") in dry.said, dry.said
    assert not real.failed("narrowed"), real.said
    assert real.groups("narrowed", "carol") == back.groups("narrowed", "carol") \
        == ["family", "scanner", "team"]
    assert "narrowed: user carol is not in group" not in back.said


def test_a_group_that_is_no_identity_group_is_not_touched(runs):
    for run in runs.values():
        assert run.hosts["narrowed"]["group"]["scanner"] == HOSTS["narrowed"]["group"]["scanner"]


def test_no_account_is_called_locked_that_is_not(runs):
    dry, real = runs["dry"], runs["real"]
    for host, why in (("shadowless", "no shadow line"), ("stuck", "the expiry is not set"),
                      ("cutless", "cannot be read"), ("unreadable", "cannot be read")):
        assert f"{host}: not known to be locked: dave ({why})" in real.failed(host), real.said
        assert f"{host}: account dave, uid 1002, is no longer in the model and is not known " \
            f"to be locked: {why}" in real.said
        assert "dave" not in real.record(host)["locked"] and not dry.failed(host)
        if host != "stuck":
            assert f"{host}: account dave, uid 1002, is no longer in the model and the real run " \
                f"fails on it: {why}" in dry.said, dry.said
    for host in ("shadowless", "stuck"):
        assert real.record(host)["locked"] == real.expired(host) == ["erin"]


def test_no_hash_reaches_the_controller(runs):
    # What is registered: one line per account, its login and its expiry, and nothing more. A
    # host without an account to lock is not read.
    read = {"dry": {"adopted": ["carol:", "dave:", "erin:", "zoe:"], "shadowless": ["erin:"],
                    "unreadable": [], "quiet": None},
            "real": {"adopted": ["carol:", "dave:0", "erin:0", "zoe:"],
                     "recorded": ["dave:0", "olga:0"], "shadowless": ["erin:0"],
                     "stuck": ["dave:", "erin:0"], "cutless": [], "unreadable": [],
                     "quiet": None}}
    for name, hosts in read.items():
        for host, lines in hosts.items():
            shadow = json.loads(runs[name].held[host])["_local_accounts_shadow"]
            found = shadow["stdout"].splitlines() if "stdout" in shadow else None
            assert found is None if lines is None else \
                [line for line in found if line.split(":")[0] in HOSTS[host]["passwd"]] == lines \
                and all(line.count(":") == 1 for line in found), (name, host, found)
    for run in runs.values():  # -v prints every result; held is the registered one and the facts
        assert HASH not in run.said and "zoe:" not in run.said
        assert not [host for host, held in run.held.items() if HASH in held]
