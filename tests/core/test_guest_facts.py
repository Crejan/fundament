"""a_host_changing_branch_is_taken_on_its_named_fact_not_on_any_failure: the guest roles' own
task files under the real ansible-playbook, against an `incus` and a `pct` that are stand-ins.
Each state is set up on purpose, and slow is a count of asks, so no verdict here depends on how
fast the machine is.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from stand_in import stand_in

ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "collections/ansible_collections/fundament/virt/roles"
CONTAINERS = ["incus_container", "lxc_container"]
TRIES = 5  # the guard of the boot wait here; a slow guest below boots within it

# One program as `incus` and as `pct`, over state.json beside the link: the guest's files, and how
# many asks it still takes to boot. It logs the command of every exec and every pool call.
HOST = r"""#!/usr/bin/env python3
import json, subprocess, sys, tempfile
from pathlib import Path

READ = ("if ", "command -v ")
here = Path(sys.argv[0]).parent
state = json.loads((here / "state.json").read_text())
args = sys.argv[1:]


def done(rc=0, out="", err=""):
    (here / "state.json").write_text(json.dumps(state))
    sys.stdout.write(out)
    sys.stderr.write(err)
    sys.exit(rc)


def log(line):
    with (here / "log").open("a") as f:
        f.write(line + "\n")


if args[:2] == ["storage", "show"] or args[:2] == ["storage", "list"]:
    if state.get("daemon_error"):
        done(1, err="Error: " + state["daemon_error"] + "\n")
    if args[1] == "list":
        done(out=json.dumps([{"name": n, "driver": "dir"} for n in state["pools"]]))
    if args[2] in state["pools"]:
        done(out="name: " + args[2] + "\n")
    done(1, err="Error: Storage pool not found\n")
if args[:2] == ["admin", "init"]:
    log("init")
    done()
if args[0] == "list":
    # `incus list` names the instances; `pct list` prints a header and a row per vmid.
    if state.get("list_error"):
        done(1, err="Error: " + state["list_error"] + "\n")
    if sys.argv[0].endswith("pct"):
        rows = ["VMID       Status     Lock         Name"] + [
            "%-10s %-10s %-12s %-20s" % (101, "running", "", "box")] * state["exists"]
        done(out="".join(row + "\n" for row in rows) if state["exists"] else "")
    done(out="box\n" * state["exists"])
if args[0] in ("info", "status"):
    if state.get("status_error") or not state["exists"]:
        done(1, err="Error: " + (state.get("status_error") or "not found") + "\n")
    up = state["running"]
    done(out=("Status: " + ("RUNNING" if up else "STOPPED") if args[0] == "info"
              else "status: " + ("running" if up else "stopped")) + "\n")
if args[:3] == ["config", "device", "list"]:
    done(out="eth0\n")
if args[:3] == ["config", "device", "set"]:
    log("nic set")
    done()
if args[0] in ("init", "create"):
    log("create")
    done()
if args[:3] == ["config", "device", "get"]:
    if state.get("mac_error"):
        done(1, err="Error: " + state["mac_error"] + "\n")
    done(out="02:00:00:00:00:01\n")
if args[:3] == ["config", "device", "show"]:
    done(out="{}\n")
if args[0] == "config" and args[1].isdigit():
    done(out="hostname: box\nunprivileged: 1\nonboot: 1\n")
if args[0] == "start":
    state["running"] = True
if args[0] != "exec":
    done()

guest = args[args.index("--") + 1:]
line = " ".join(guest)
if state.get("exec_error") or not state["running"]:
    log("REFUSED " + line)
    done(1, err="Error: " + (state.get("exec_error") or "Instance is not running") + "\n")
if state.get("unanswered") and state["unanswered"] in line:
    state.pop("unanswered")
    log("REFUSED " + line)
    done(255, err="Error: Connection reset\n")
booted = state["boot_asks"] <= 0
if guest[:2] == ["systemctl", "is-system-running"]:
    state["boot_asks"] -= 1
    done(0 if booted else 1, out=(state["boot_end"] if booted else "starting") + "\n")
log(line)
if not booted:
    log("EARLY " + line)
files = state["files"]
if guest[0] == "cat" and len(guest) == 2:
    if guest[1] in files:
        done(out=files[guest[1]])
    done(1, err="cat: " + guest[1] + ": No such file or directory\n")
# A read the role words as a shell program that says what it finds, run here over these files.
if guest[:2] == ["sh", "-c"] and guest[2].startswith(READ):
    with tempfile.TemporaryDirectory() as tmp:
        for name, text in files.items():
            path = Path(tmp + name)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        tools = Path(tmp) / "tools"
        tools.mkdir()
        (tools / "cat").symlink_to("/bin/cat")
        for name, there, ok in (("dpkg", True, state["sshd"]), ("systemctl", True, state["sshd"]),
                                ("python3", state["python"], True)):
            if there:
                (tools / name).write_text("#!/bin/sh\nexit %d\n" % (not ok))
                (tools / name).chmod(0o755)
        program = guest[2].replace("/etc/", tmp + "/etc/").replace("/var/lib/", tmp + "/var/lib/")
        out = subprocess.run(["/bin/sh", "-c", program], capture_output=True, text=True,
                             env={"PATH": str(tools)}, check=False)
    done(out.returncode, out=out.stdout, err=out.stderr)
if guest[0] == "which":
    done(0 if state["python"] else 1)
if guest[0] in ("dpkg", "test"):
    done(0 if state["sshd"] else 1)
done()
"""


def _no_sleep(tasks: list) -> None:
    for task in tasks:
        if "delay" in task:
            task["delay"] = 0
        if "ansible.builtin.pause" in task:
            task["ansible.builtin.pause"] = {"seconds": 0}
        for nested in ("block", "rescue", "always"):
            _no_sleep(task.get(nested, []))


def _converge(tmp: Path, role: str, include: str, variables: dict, state: dict,
              *args: str, only: tuple[str, str] | None = None, tasks: list | None = None
              ) -> tuple[subprocess.CompletedProcess, list[str]]:
    """`tasks/<include>` of the role as it stands, or only the tasks of it from `only[0]` to
    `only[1]`, and what the stand-in was asked to do."""
    copy = tmp / "roles" / role
    shutil.copytree(ROLES / role, copy)
    (copy / "meta" / "argument_specs.yml").unlink()
    if tasks is not None:
        (copy / "tasks" / include).write_text(yaml.safe_dump(tasks, width=1000, sort_keys=False))
    if only:
        tasks = yaml.safe_load((copy / "tasks" / include).read_text())
        names = [task["name"] for task in tasks]
        (copy / "tasks" / include).write_text(yaml.safe_dump(
            tasks[names.index(only[0]):names.index(only[1]) + 1], width=1000, sort_keys=False))
    # A short guard: the stand-in boots within it or never.
    if (copy / "vars" / "main.yml").exists():
        known = yaml.safe_load((copy / "vars" / "main.yml").read_text())
        known[f"{role}_boot_tries"] = TRIES
        (copy / "vars" / "main.yml").write_text(yaml.safe_dump(known, width=1000))
    # No sleeping between tries: the stand-in counts them. The wait of the boot sits in a block.
    for path in sorted((copy / "tasks").glob("*.yml")):
        tasks = yaml.safe_load(path.read_text())
        _no_sleep(tasks)
        path.write_text(yaml.safe_dump(tasks, width=1000, sort_keys=False))
    bin_ = tmp / "bin"
    for name in ("incus", "pct"):
        stand_in(bin_ / name, HOST)
    (bin_ / "state.json").write_text(json.dumps(state))
    play = tmp / "play.yml"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "environment": {"PATH": f"{bin_}:{os.environ['PATH']}"}, "vars": variables,
        "tasks": [{"ansible.builtin.include_role": {"name": role, "tasks_from": include}}]}]))
    (tmp / "home").mkdir()
    env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(tmp / "roles"),
           "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections"),
           "PATH": f"{bin_}:{os.environ['PATH']}"}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", "localhost,", str(play),
         *args], cwd=tmp, capture_output=True, text=True, env=env, check=False)
    log = bin_ / "log"
    return done, log.read_text().splitlines() if log.exists() else []


KEY = "ssh-ed25519 AAAAexample automation"
CONVERGED = {
    "/etc/ssh/admin_keys/root": "ssh-ed25519 AAAAother admin\n" + KEY + "\n",
    "/etc/ssh/sshd_config.d/03-admin-keys.conf": "PermitRootLogin prohibit-password\n",
}


def _guest(**state) -> dict:
    return {"exists": True, "running": True, "boot_asks": 0, "boot_end": "running", "python": True,
            "sshd": True, "files": {**CONVERGED, **_ruled()}, **state}


def _ruled() -> dict:
    """The state file of a guest whose firewall is the model's, which here has no rule."""
    return {"/var/lib/fundament-ufw-state.sha1": hashlib.sha1(b"[]").hexdigest() + "\n",
            "/etc/resolv.conf": "# --- BEGIN PVE ---\nnameserver 192.0.2.53\n# --- END PVE ---\n"}


def _one(tmp: Path, role: str, state: dict, *args: str, include: str | tuple = "guest.yml"):
    """The role's guest.yml for one guest that exists, or the task files it includes (one, or
    several in order) for a guest that is up: what a case about a read or a write in those files
    needs is the files, and the reconcile before them is a dozen forks that say nothing about
    them."""
    guest = {
        "name": "box", "hostname": "box", "vmid": 101, "os_family": "debian", "firewall": [],
        "host_key": {}, "mounts": [], "operator_run": False, "onboot": True,
        "unprivileged": True, "vcpus": 0, "memory": 0, "storage": "", "disk": 0,
        # incus
        "mac": "02:00:00:00:00:01", "proxies": [], "bridge": "br0", "address": "",
        "image": {"name": "box", "source": "images:debian/13"},
        # Proxmox
        "received": [], "features": [], "nics": [], "nameservers": ["192.0.2.53"], "search": [],
        "swap": None, "devices": [], "idmap": [], "startup": {},
    }
    variables = {
        "_ct": guest, "_vmid": "101",
        "_family": yaml.safe_load((ROLES / role / "vars/main.yml").read_text())
        [f"{role}_family"]["debian"],
        f"{role}_automation_key": KEY,
        "incus_container_client": {"stat": {"exists": True}},  # main.yml's, for a node with Incus
    }
    if include == "guest.yml":
        return _converge(tmp, role, include, variables, state, *args)
    variables |= {"_ct_exists": True, "_ct_start_said": {"changed": False}}  # guest.yml's
    if isinstance(include, str):
        return _converge(tmp, role, include, variables, state, *args)
    return _converge(tmp, role, "up.yml", variables, state, *args, tasks=[
        {"ansible.builtin.include_tasks": name} for name in include])


def _writes(log: list[str]) -> list[str]:
    return [line for line in log
            if line.startswith(("tee ", "install ", "apt-get", "ufw", "systemctl enable", "sed "))
            or (line.startswith("sh -c ") and not line.startswith(("sh -c if ", "sh -c command ")))]


@pytest.mark.parametrize("role", CONTAINERS)
def test_the_bootstrap_waits_for_a_slow_guest(tmp_path, role):
    # A stopped guest: the role starts it, and the wait that follows is the one a running guest
    # takes too, so one start state covers both.
    done, log = _one(tmp_path, role, _guest(running=False, boot_asks=2, boot_end="degraded"))
    assert done.returncode == 0, done.stdout + done.stderr
    assert not [line for line in log if line.startswith(("EARLY", "REFUSED"))], log
    assert _writes(log) == [], "a converged guest that was slow is only read"


@pytest.mark.parametrize("role", CONTAINERS)
def test_a_guest_that_never_boots_fails_by_name_and_is_not_touched(tmp_path, role):
    done, log = _one(tmp_path, role, _guest(boot_asks=10**6))
    assert done.returncode != 0
    assert "box has not booted" in done.stdout, done.stdout
    assert log == [], log


# The task file each read sits in.
READS = {"python3": "bootstrap.yml", "openssh-server": "bootstrap.yml",
         "is-active": "bootstrap.yml", "ufw-state": "firewall.yml", "resolv.conf": "guest.yml"}


@pytest.mark.parametrize("role", CONTAINERS)
# The bootstrap's reads that say present or absent over one exec share one wording and one
# mechanism: the first of them (python3) and the one of another family command (the SSH server)
# stand for the file reads beside them.
@pytest.mark.parametrize("read", list(READS))
def test_a_read_the_guest_did_not_answer_changes_nothing(tmp_path, role, read):
    if read == "resolv.conf" and role == "incus_container":
        pytest.skip("incus has no resolver step")
    done, log = _one(tmp_path, role, _guest(unanswered=read), include=READS[read])
    assert done.returncode != 0, done.stdout
    assert "Connection reset" in done.stdout, done.stdout
    assert _writes(log) == [], log


@pytest.mark.parametrize("role", CONTAINERS)
def test_a_guest_that_lacks_everything_gets_it(tmp_path, role):
    # The guest is up: that guest.yml goes on to these two files is what the slow-guest test (the
    # reads it makes) and the dry run (the steps it announces) already show.
    done, log = _one(tmp_path, role, _guest(files={}, python=False, sshd=False),
                     include=("bootstrap.yml", "firewall.yml"))
    assert done.returncode == 0, done.stdout + done.stderr
    written = "\n".join(_writes(log))
    for step in ("apt-get install -y python3", "install -d -m 0755 /etc/ssh/admin_keys",
                 "tee /etc/ssh/admin_keys/root", "apt-get install -y openssh-server",
                 "03-admin-keys.conf", "systemctl enable --now ssh", "ufw --force reset"):
        assert step in written, step


@pytest.mark.parametrize("role", CONTAINERS)
def test_a_dry_run_asks_a_stopped_guest_nothing_and_announces_every_step(tmp_path, role):
    done, log = _one(tmp_path, role, _guest(running=False), "--check")
    assert done.returncode == 0, done.stdout + done.stderr
    assert log == [], log
    for said in ("box: no python3", "box: no SSH server", "03-admin-keys.conf",
                 "systemctl enable --now ssh"):
        assert said in done.stdout, said


@pytest.mark.parametrize("pools, error, rc, inits", [
    (["default"], "", 0, False),
    ([], "", 0, True),
    ([], "not authorized", 2, False),
])
def test_incus_is_initialised_only_where_the_pool_is_not_there(tmp_path, pools, error, rc, inits):
    variables = {"incus_host_storage_pool": "default", "incus_host_storage_driver": "dir",
                 "incus_host_bridge": {"name": "br0", "ipv4": "192.0.2.1/24"},
                 "incus_host_bridge_ipv6": "none", "incus_host_install": {"changed": False}}
    done, log = _converge(tmp_path, "incus_host", "main.yml", variables,
                          {"pools": pools, "daemon_error": error},
                          only=("Check whether the storage pool exists",
                                "Initialise Incus (storage pool, NAT bridge, default profile)"))
    assert done.returncode == rc, done.stdout + done.stderr
    assert ("init" in log) is inits, log
    if error:
        assert "Check whether the storage pool exists" in done.stdout
        assert error in done.stdout


def _exists_read(tmp: Path, role: str, state: dict, include: str = "guest.yml"):
    """The tasks of the role that decide whether the guest exists, up to its create."""
    copy_of = yaml.safe_load((ROLES / role / "tasks" / include).read_text())
    names = [task["name"] for task in copy_of]
    last = ("Create {{ _ct.name }}" if include == "guest.yml"
            else "Say that {{ _ct.name }} is not built yet")
    upto = [t for t in copy_of[:names.index(last) + 1]
            if "ansible.builtin.include_tasks" not in t]
    guest = {"name": "box", "hostname": "box", "mac": "02:00:00:00:00:01", "proxies": [],
             "mounts": [], "received": [], "features": [], "nics": [], "nameservers": [],
             "search": [], "swap": None, "disk": 0, "storage": "", "vcpus": 0, "memory": 0,
             "onboot": True, "unprivileged": True, "host_key": {}, "idmap": [],
             "image": {"name": "box", "source": "images:debian/13"}}
    variables = {"_ct": guest, "_vmid": "101", "_ct_template": "debian.tar.zst",
                 f"{role}_storage": "local", f"{role}_template_storage": "local",
                 f"{role}_cores": 1, f"{role}_memory": 512, f"{role}_disk": 8}
    return _converge(tmp, role, include, variables, state, tasks=upto)


@pytest.mark.parametrize("role", CONTAINERS)
@pytest.mark.parametrize("failure", ["list_error", "status_error"])
def test_a_guest_read_that_fails_is_not_a_missing_guest(tmp_path, role, failure):
    done, log = _exists_read(tmp_path, role, _guest(**{failure: "the daemon is restarting"}))
    assert done.returncode != 0, done.stdout
    assert "the daemon is restarting" in done.stdout, done.stdout
    assert "create" not in log, log


@pytest.mark.parametrize("role", CONTAINERS)
@pytest.mark.parametrize("exists", [True, False], ids=["listed", "not-listed"])
def test_a_guest_is_created_only_where_the_list_does_not_name_it(tmp_path, role, exists):
    done, log = _exists_read(tmp_path, role, _guest(exists=exists))
    assert done.returncode == 0, done.stdout + done.stderr
    assert ("create" in log) is not exists, log


def test_the_home_mounts_do_not_take_a_failed_list_for_a_guest_not_built(tmp_path):
    done, _ = _exists_read(tmp_path, "lxc_container",
                           _guest(list_error="the daemon is restarting"), "home_mounts.yml")
    assert done.returncode != 0, done.stdout
    assert "the daemon is restarting" in done.stdout, done.stdout


def test_a_mac_read_that_fails_re_syncs_no_nic(tmp_path):
    done, log = _one(tmp_path, "incus_container", _guest(mac_error="the daemon is restarting"))
    assert done.returncode != 0, done.stdout
    assert "the daemon is restarting" in done.stdout, done.stdout
    assert "nic set" not in log, log
