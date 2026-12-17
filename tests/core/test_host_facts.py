"""a_host_changing_branch_is_taken_on_its_named_fact_not_on_any_failure: the reads of the node's
and the network's roles, and the converge's read of an on-demand guest, their own task files under
the real ansible-playbook against stand-ins. Each state is set up on purpose; a failed read of a
role ends the run before anything changes.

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
from stand_in import stand_in
from test_check_mode_runs import ACTION

ROOT = Path(__file__).resolve().parents[2]
FUNDAMENT = ROOT / "collections/ansible_collections/fundament"

# One program under every name: it answers by the longest known beginning of its command line
# (answers.json beside the link: [rc, stdout, stderr]) and logs the line, a restore's input too.
PROGRAM = r"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

here = Path(sys.argv[0]).parent
line = " ".join([Path(sys.argv[0]).name, *sys.argv[1:]])
with (here / "log").open("a") as f:
    f.write(json.dumps([line, sys.stdin.read() if "restore" in line else ""]) + "\n")
answers = json.loads((here / "answers.json").read_text())
known = max((k for k in answers if line.startswith(k)), key=len, default=None)
rc, out, err = answers[known] if known else (0, "", "")
sys.stdout.write(out)
sys.stderr.write(err)
sys.exit(rc)
"""

FAILED = [1, "", "the read did not answer\n"]

# What the tier plays' fact gathering answers: the OS gate reads these two and no other fact, and
# the real module costs 0.5 s a tier play, as much as the rest of the play.
SETUP = r"""
from ansible.plugins.action import ActionBase


class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        facts = {"distribution": "any", "distribution_version": "1"}
        return super().run(tmp, task_vars) | {"changed": False, "ansible_facts": facts}
"""


def _no_waiting(tasks: list) -> None:
    """No sleeping between tries, and few tries: a stand-in answers the same at every one, and
    each costs a module run (0.15 s)."""
    for task in tasks:
        if "delay" in task:
            task["delay"] = 0
        if isinstance(task.get("retries"), int):
            task["retries"] = min(task["retries"], 2)
        for nested in ("block", "rescue", "always"):
            _no_waiting(task.get(nested, []))


def _run(tmp: Path, role: str, include: str, variables: dict, answers: dict,
         only: tuple[str, str] | None = None, replace: dict | None = None
         ) -> tuple[subprocess.CompletedProcess, list[str], str]:
    """`tasks/<include>` of the role as it stands, or its tasks from `only[0]` to `only[1]`, with
    `replace` put for paths of the host; the commands run, and what a restore was fed."""
    collection, name = role.split(".")
    copy = tmp / "roles" / name
    shutil.copytree(FUNDAMENT / collection / "roles" / name, copy)
    (copy / "meta" / "argument_specs.yml").unlink()
    bin_ = tmp / "bin"
    path = copy / "tasks" / include
    tasks = yaml.safe_load(path.read_text())
    if only:
        names = [task["name"] for task in tasks]
        tasks = tasks[names.index(only[0]):names.index(only[1]) + 1]
    _no_waiting(tasks)
    for task in tasks:
        # What the dataset task would hand the module, said instead.
        if "community.general.zfs" in task:
            args = task.pop("community.general.zfs")
            task["ansible.builtin.debug"] = {
                "msg": "{{ item.key }} gets " + args["extra_zfs_properties"].strip()}
    text = yaml.safe_dump(tasks, width=1000, sort_keys=False)
    for old, new in (replace or {}).items():
        text = text.replace(old, str(new))
    path.write_text(text)
    for program in ("iptables-save", "iptables-restore", "netfilter-persistent", "zfs", "pvesh",
                    "pvesm", "pvecm", "netbird", "systemctl", "qm", "pct"):
        if program != "iptables-save" or "iptables-save" in answers:
            stand_in(bin_ / program, PROGRAM)
    (bin_ / "answers.json").write_text(json.dumps(answers))
    play = tmp / "play.yml"
    environment = {"PATH": f"{bin_}:{os.environ['PATH']}"}
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "environment": environment, "vars": variables,
        "tasks": [{"ansible.builtin.include_role": {"name": name, "tasks_from": include}}]}]))
    (tmp / "home").mkdir()
    env = {**os.environ, **environment, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(tmp / "roles"),
           "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections")}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", "localhost,", str(play)],
        cwd=tmp, capture_output=True, text=True, env=env, check=False)
    log = bin_ / "log"
    asked = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    return done, [line for line, _ in asked], "".join(fed for _, fed in asked)


def _failed_at(done: subprocess.CompletedProcess, task: str) -> None:
    assert done.returncode != 0, done.stdout
    last = done.stdout[:done.stdout.rfind("fatal:")]
    assert task in last[last.rfind("TASK ["):], done.stdout


# --- the forward limit chain

JUMP = "-A PREROUTING -j fundament-forward\n"
RULE = "-A fundament-forward -d 192.0.2.20/32 -p tcp -m tcp --dport 16514 -j DROP"


def _limit(tmp: Path, rules: list[str], answers: dict):
    return _run(tmp, "virt.incus_host", "forward_limit.yml",
                {"_incus_host_limit_rules": rules, "incus_host_limit_packages": [],
                 "_incus_host_limit_install": {"changed": False}}, answers,
                only=(_first_limit_task(), "Persist the forward limit chain"),
                replace={"/usr/sbin/iptables-save": tmp / "bin" / "iptables-save"})


def _first_limit_task() -> str:
    """The first task after the install, which these runs leave out."""
    tasks = yaml.safe_load(
        (FUNDAMENT / "virt/roles/incus_host/tasks/forward_limit.yml").read_text())
    return tasks[2]["name"]


def _chain(jumps: int, rules: list[str]) -> list:
    return [0, "*mangle\n" + JUMP * jumps + "".join(r + "\n" for r in rules) + "COMMIT\n", ""]


@pytest.mark.parametrize("rules", [[RULE], []], ids=["limits", "none"])
def test_a_chain_read_that_fails_rebuilds_nothing(tmp_path, rules):
    done, asked, _ = _limit(tmp_path, rules,
                            {"iptables-save": [4, "", "Permission denied (you must be root)\n"]})
    _failed_at(done, "Read the forward limit chain as it stands")
    assert asked == ["iptables-save -t mangle"]


def test_a_host_without_iptables_and_without_limits_is_left_alone(tmp_path):
    done, asked, _ = _limit(tmp_path, [], {})
    assert done.returncode == 0, done.stdout + done.stderr
    assert asked == []


@pytest.mark.parametrize("jumps, rules, entry", [
    (0, [RULE], ["-I PREROUTING 1 -j fundament-forward"]),
    (3, [RULE], ["-D PREROUTING -j fundament-forward"] * 2),
    (2, [], ["-D PREROUTING -j fundament-forward"]),
], ids=["no-jump", "surplus", "surplus-and-no-limits"])
def test_the_rebuild_leaves_one_jump(tmp_path, jumps, rules, entry):
    done, asked, fed = _limit(tmp_path, rules, {"iptables-save": _chain(jumps, rules)})
    assert done.returncode == 0, done.stdout + done.stderr
    assert [line for line in fed.splitlines() if "PREROUTING" in line] == entry
    assert "netfilter-persistent save" in asked


# --- the node's datasets and storages

HOMES = {"properties": {"mountpoint": "/srv/homes", "compression": "lz4"}, "received": False}
STORE = {"local-guests": {"type": "zfspool", "nodes": ["n1"], "backing": "tank/guests"}}


def _datasets(tmp: Path, answers: dict, storages: dict | None = None):
    return _run(tmp, "virt.container_state_datasets", "main.yml",
                {"container_state_datasets_entries": {"tank/homes": HOMES},
                 "container_state_datasets_storages": STORE if storages is None else storages},
                answers)


def test_a_dataset_list_that_fails_sets_no_property(tmp_path):
    done, asked, _ = _datasets(tmp_path, {"zfs": FAILED})
    assert done.returncode != 0
    assert "the read did not answer" in done.stdout
    assert "tank/homes gets" not in done.stdout
    assert not [line for line in asked if line.startswith("pvesm")]


@pytest.mark.parametrize("live, mounted", [
    ("tank\t/tank\ntank/homes\t/srv/homes\n", False),
    ("tank\t/tank\ntank/homes\t/tank/homes\n", True),
    ("tank\t/tank\n", True),
], ids=["in-place", "elsewhere", "absent"])
def test_the_mountpoint_is_set_only_where_the_list_has_it_elsewhere(tmp_path, live, mounted):
    done, _, _ = _datasets(tmp_path, {"zfs list": [0, live, ""]}, storages={})
    assert done.returncode == 0, done.stdout + done.stderr
    said = done.stdout[done.stdout.index("tank/homes gets"):].split("\n")[0]
    assert ("/srv/homes" in said) is mounted, said


@pytest.mark.parametrize("answer, rc, added", [
    (FAILED, 2, False),
    ([0, '[{"storage": "local-guests"}]', ""], 0, False),
    ([0, '[{"storage": "local"}]', ""], 0, True),
], ids=["read-failed", "defined", "missing"])
def test_a_storage_is_added_only_where_the_list_lacks_it(tmp_path, answer, rc, added):
    done, asked, _ = _datasets(tmp_path, {"pvesh get /storage": answer})
    assert done.returncode == rc, done.stdout + done.stderr
    assert any(line.startswith("pvesm add") for line in asked) is added, asked


# --- the node's firewall files

@pytest.mark.parametrize("there, rc", [("directory", 2), ("nothing", 0)],
                         ids=["unreadable", "absent"])
def test_a_firewall_file_that_cannot_be_read_is_not_taken_as_absent(tmp_path, there, rc):
    cluster = tmp_path / "cluster.fw"
    if there == "directory":  # there, and no read of it succeeds, whoever runs the test
        cluster.mkdir()
    tasks = yaml.safe_load((FUNDAMENT / "virt/roles/proxmox_firewall/tasks/main.yml").read_text())
    names = [task["name"] for task in tasks]
    last = names.index("Read the datacenter's and the node's firewall files as they stand")
    first = last - 1 if "stat" in str(tasks[last - 1].keys()) else last
    done, _, _ = _run(tmp_path, "virt.proxmox_firewall", "main.yml", {}, {},
                      only=(names[first], names[last]),
                      replace={"/etc/pve/firewall/cluster.fw": cluster,
                               "/etc/pve/local/host.fw": tmp_path / "host.fw"})
    assert done.returncode == rc, done.stdout + done.stderr


# --- the node's cluster membership

def _cluster(tmp: Path, answers: dict, only: tuple[str, str], configured: bool, **variables):
    conf = tmp / "corosync.conf"
    if configured:
        conf.write_text("totem {\n  cluster_name: lab\n}\n")
    return _run(tmp, "virt.proxmox_cluster", "main.yml",
                {"proxmox_cluster_name": "lab", "proxmox_cluster_create": True,
                 "proxmox_cluster_link_address": "192.0.2.1",
                 "proxmox_cluster_members": {"n1": "192.0.2.1", "n2": "192.0.2.2"},
                 "proxmox_cluster_quorum_device": "", **variables},
                answers, only=only,
                replace={"/etc/corosync/corosync.conf": conf, "/etc/pve/corosync.conf": conf})


def _state_tasks() -> tuple[str, str]:
    tasks = yaml.safe_load((FUNDAMENT / "virt/roles/proxmox_cluster/tasks/main.yml").read_text())
    return tasks[0]["name"], "Refuse a node that is in another cluster"


def test_a_cluster_state_that_cannot_be_read_creates_no_cluster(tmp_path):
    done, asked, _ = _cluster(tmp_path, {"pvecm status": FAILED}, _state_tasks(), configured=True)
    _failed_at(done, "Read the cluster state")
    assert asked == ["pvecm status"]


def test_a_node_with_no_cluster_configuration_is_in_no_cluster(tmp_path):
    done, asked, _ = _cluster(tmp_path, {"pvecm status": [2, "", "no such file\n"]},
                              _state_tasks(), configured=False)
    assert done.returncode == 0, done.stdout + done.stderr
    assert asked == []


def test_a_member_list_that_fails_removes_no_quorum_device(tmp_path):
    done, asked, _ = _cluster(
        tmp_path, {"pvecm nodes": FAILED},
        ("Read the members present",
         "Remove the quorum device before members join, or where the model names none"),
        configured=True, _proxmox_cluster_current="lab")
    _failed_at(done, "Read the members present")
    assert set(asked) == {"pvecm nodes"}, asked


# --- the mesh client and the responder

@pytest.mark.parametrize("answer, rc, enrolled", [
    ([1, "", "failed to connect to daemon\n"], 2, False),
    ([0, "Daemon status: NeedsLogin\n", ""], 0, True),
    ([0, "Management: Connected\n", ""], 0, False),
], ids=["read-failed", "not-logged-in", "enrolled"])
def test_the_setup_key_is_spent_only_on_a_client_that_says_it_is_not_connected(
        tmp_path, answer, rc, enrolled):
    done, asked, _ = _run(
        tmp_path, "network.mesh_peer", "main.yml",
        {"mesh_peer_install": {"changed": False}, "_mesh_peer_service": {"changed": False},
         "mesh_peer_setup_key": "not-a-key", "mesh_peer_hostname": "n1", "mesh_peer_dns": False,
         "mesh_peer_management_url": ""},
        {"netbird status": answer}, only=("Read the client's state", "Enrol with the setup key"))
    assert done.returncode == rc, done.stdout + done.stderr
    assert any(line.startswith("netbird up") for line in asked) is enrolled, asked


@pytest.mark.parametrize("answer, rc", [
    ([1, "", "Failed to connect to bus\n"], 2),
    ([3, "inactive\n", ""], 0),
], ids=["read-failed", "inactive"])
def test_a_responder_state_that_cannot_be_read_is_not_a_stopped_responder(tmp_path, answer, rc):
    done, _, _ = _run(tmp_path, "network.ikev2_responder", "main.yml",
                      {"ikev2_responder_install": {"changed": False}},
                      {"systemctl is-active": answer},
                      only=("Ask whether strongSwan runs", "Ask whether strongSwan runs"))
    assert done.returncode == rc, done.stdout + done.stderr


# --- the node's virtual machines

@pytest.mark.parametrize("answers", [
    {"qm list": FAILED},
    {"qm list": [0, "      VMID NAME\n       101 box\n", ""], "qm status": FAILED},
], ids=["list-failed", "status-failed"])
def test_a_vm_read_that_fails_is_not_a_missing_vm(tmp_path, answers):
    done, asked, _ = _run(
        tmp_path, "virt.proxmox_vm", "guest.yml", {"_vm": {"name": "box"}, "_vmid": "101"},
        answers, only=_vm_tasks())
    assert done.returncode != 0, done.stdout
    assert "the read did not answer" in done.stdout
    assert not [line for line in asked if line.startswith(("qm create", "qm start"))]


def _vm_tasks() -> tuple[str, str]:
    """The reads that say whether the VM exists and whether it runs."""
    tasks = yaml.safe_load((FUNDAMENT / "virt/roles/proxmox_vm/tasks/guest.yml").read_text())
    names = [task["name"] for task in tasks]
    return names[0], names[names.index("Fetch the image of {{ _vm.name }}") - 1]


# The converge's tier plays and what follows them, without phase 0: an on-demand guest alone in
# the first tier, so that a failure there would end the run before the other host's tier.
LIST = {"incus": "incus list", "pct": "pct list"}
STATUS = {"incus": "incus info", "pct": "pct status"}
IDS = {"incus": "box", "pct": "101"}
LISTED = {"incus": "box\n", "pct": "VMID       Status\n101        running\n"}
RUNNING = {"incus": "Status: RUNNING\n", "pct": "status: running\n"}
STOPPED = {"incus": "Status: STOPPED\n", "pct": "status: stopped\n"}


def _tiers(tmp: Path, manager: str, answers: dict, targets: tuple = ("box", "other"),
           node: dict | None = None, installed: list | None = None
           ) -> tuple[subprocess.CompletedProcess, dict]:
    """The run's end and its play report; with `installed`, of a dry run on a node whose apt
    has those packages."""
    playbooks = tmp / "playbooks"
    shutil.copytree(FUNDAMENT / "core/playbooks", playbooks)
    collections = tmp / "collections"
    plugins = collections / "ansible_collections/stand_in/host/plugins/action"
    plugins.mkdir(parents=True)
    (plugins / "apt.py").write_text(ACTION)
    (plugins / "setup.py").write_text(SETUP)
    operator_run = playbooks / "tasks/operator_run.yml"
    operator_run.write_text(operator_run.read_text().replace("ansible.builtin.apt:",
                                                             "stand_in.host.apt:"))
    plays = yaml.safe_load((playbooks / "converge.yml").read_text())
    for play in plays[1:]:
        for task in play["tasks"]:
            if "ansible.builtin.setup" in task:
                task["stand_in.host.setup"] = task.pop("ansible.builtin.setup")
    # Stand-ins: phase 0 and the lists' refresh, which would ask this machine's apt
    # (test_package_lists runs it against an apt root of its own).
    for play in plays[1:]:
        play["tasks"] = [t for t in play["tasks"] if t.get("ansible.builtin.include_role", {})
                         .get("name") != "fundament.linux.package_lists"]
    (playbooks / "converge.yml").write_text(yaml.safe_dump(plays[1:], width=1000, sort_keys=False))
    bin_ = tmp / "bin"
    for program in ("incus", "pct"):
        stand_in(bin_ / program, PROGRAM)
    (bin_ / "answers.json").write_text(json.dumps(answers))
    here = {"ansible_connection": "local", "ansible_python_interpreter": sys.executable}
    # The OS gate holds against the facts the stand-in answers.
    os_ = {"distributions": ["{{ ansible_facts['distribution'] }}"], "name": "any",
           "release": "{{ ansible_facts['distribution_version'] }}"}
    # The tiers the plays name, in their order: the first holds the on-demand guest, the last the
    # other host.
    named = list(dict.fromkeys(re.findall(r"fundament_run\.tiers\.(\w+)",
                                          (playbooks / "converge.yml").read_text())))
    tiers = {tier: [] for tier in named}
    tiers[named[0]], tiers[named[-1]] = ["box"], ["other"]
    apt = {"installed": installed or [], "offered": ["incus", "incus-client"]}
    inventory = {"all": {
        "vars": {"fundament_os": os_, "fundament_host": "x", "stand_in_host": apt},
        "hosts": {
            "box": {**here, "fundament_operator_run":
                    {"manager": manager, "id": IDS[manager], "node": "node1"}},
            "other": here,
            "node1": node or here}}}
    (tmp / "hosts.yml").write_text(yaml.safe_dump(inventory))
    # Extra vars, as the runner passes them: a play's `hosts` reads nothing else.
    run = {"tiers": tiers, "tier_roles": {}, "waves": [], "targets": list(targets), "hub_only": []}
    (tmp / "run.json").write_text(json.dumps({"fundament_run": run}))
    report = tmp / "report.json"
    (tmp / "ansible.cfg").write_text(
        "[defaults]\ncallbacks_enabled = fundament.core.report\n"
        f"[callback_fundament_report]\npath = {report}\n")
    (tmp / "home").mkdir()
    env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_CONFIG": str(tmp / "ansible.cfg"),
           "ANSIBLE_COLLECTIONS_PATH": f"{collections}:{ROOT / 'collections'}",
           "PATH": f"{bin_}:{os.environ['PATH']}"}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", str(tmp / "hosts.yml"),
         "-e", f"@{tmp / 'run.json'}", "--limit", "box:other", str(playbooks / "converge.yml"),
         *([] if installed is None else ["--check"])],
        cwd=tmp, capture_output=True, text=True, env=env, check=False)
    return done, json.loads(report.read_text())


@pytest.mark.parametrize("manager", ["incus", "pct"])
@pytest.mark.parametrize("failing", ["list", "status"])
def test_a_guest_whose_state_was_not_read_ends_the_run_red_after_the_other_hosts(
        tmp_path, manager, failing):
    answers = {LIST[manager]: [0, LISTED[manager], ""], STATUS[manager]: [0, RUNNING[manager], ""]}
    answers[LIST[manager] if failing == "list" else STATUS[manager]] = FAILED
    done, report = _tiers(tmp_path, manager, answers)
    assert done.returncode != 0, done.stdout
    assert "on-demand guest of node1, not read" in done.stdout, done.stdout
    assert "the read did not answer" in done.stdout, done.stdout
    assert "absent" not in done.stdout, done.stdout
    assert report["completed"] == ["other"], done.stdout
    assert report["recap"]["box"]["failures"] == 1, done.stdout


def test_a_guest_whose_node_is_unreachable_is_not_read(tmp_path):
    node = {"ansible_connection": "ssh", "ansible_host": "127.0.0.1", "ansible_port": 1}
    done, report = _tiers(tmp_path, "incus", {}, node=node)
    assert done.returncode != 0, done.stdout
    assert "on-demand guest of node1, not read" in done.stdout, done.stdout
    assert report["completed"] == ["other"], done.stdout


@pytest.mark.parametrize("manager", ["incus", "pct"])
@pytest.mark.parametrize("state", ["absent", "stopped", "running"])
def test_a_guest_whose_state_was_read_leaves_the_run_green(tmp_path, manager, state):
    listed = "" if state == "absent" else LISTED[manager]
    # A guest the list does not name is not asked for its state: that read would fail.
    status = {"absent": FAILED, "stopped": [0, STOPPED[manager], ""],
              "running": [0, RUNNING[manager], ""]}[state]
    done, report = _tiers(tmp_path, manager,
                          {LIST[manager]: [0, listed, ""], STATUS[manager]: status})
    assert done.returncode == 0, done.stdout + done.stderr
    assert report["completed"] == (["box", "other"] if state == "running" else ["other"])
    if state != "running":
        assert f"on-demand guest of node1, {state}; left out" in done.stdout, done.stdout


def test_a_run_that_names_only_an_unread_guest_fails_with_that_line(tmp_path):
    done, _ = _tiers(tmp_path, "incus", {LIST["incus"]: FAILED}, targets=("box",))
    assert done.returncode != 0, done.stdout
    assert "on-demand guest of node1, not read" in done.stdout, done.stdout


# a_task_on_what_the_run_installs_is_guarded_in_check_mode: the node's incus comes with the run.
@pytest.mark.parametrize("installed", [[], ["incus", "incus-client"]], ids=["fresh", "installed"])
def test_a_dry_run_says_an_on_demand_guest_of_a_fresh_incus_node_is_to_be_created(
        tmp_path, installed):
    answers = {LIST["incus"]: [0, "", ""] if installed else FAILED}
    done, report = _tiers(tmp_path, "incus", answers, installed=installed)
    assert done.returncode == 0, done.stdout + done.stderr
    said = "absent" if installed else "to be created"
    assert f"on-demand guest of node1, {said}" in done.stdout, done.stdout
    assert "node1, not read" not in done.stdout, done.stdout
    assert report["completed"] == ["other"], done.stdout
