"""a_task_on_what_the_run_installs_is_guarded_in_check_mode, run: the roles' own task files in
check mode under the real ansible-playbook, on a stand-in of a fresh host and of one that has the
program already. `test_check_mode.py` holds the property by reading every role.

The modules that reach a host are a stand-in that answers as they do in a dry run: apt fails on a
package no source offers yet, systemd on a unit no package brought. The programs are stand-ins
that log what they are asked; a host without one answers nothing and logs the ask.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import hashlib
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

ROOT = Path(__file__).resolve().parents[2]
FUNDAMENT = ROOT / "collections/ansible_collections/fundament"
# Written in a role's task files as these names; each is exchanged for the stand-in's.
MODULES = {"apt", "systemd", "file", "copy", "uri", "deb822_repository", "apt_sources", "get_url",
           "debconf"}

ACTION = r'''
from ansible.plugins.action import ActionBase


class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        module = self._task.action.rpartition(".")[2]
        host = self._templar.template(task_vars["stand_in_host"])
        args = self._task.args
        if module == "apt":
            names = args.get("name") or []
            names = [names] if isinstance(names, str) else names
            for name in names:
                if name not in host["installed"] and name not in host["offered"]:
                    return result | {"failed": True,
                                     "msg": f"No package matching '{name}' is available"}
            return result | {"changed": any(n not in host["installed"] for n in names)}
        if module == "systemd":
            unit = args["name"].removesuffix(".service")
            if unit not in host["installed"]:
                return result | {"failed": True,
                                 "msg": f"Could not find the requested service {unit}: host"}
            return result | {"changed": False}
        # A dry run's answer of a writer on a host that has nothing of the role's yet.
        return result | {"changed": True, "content": "key", "kept": []}
'''

# `incus` and `netbird`: answers.json beside the link holds what each command line prints; a host
# without the program has no answer, and the ask fails as a missing program does.
PROGRAM = r"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

here = Path(sys.argv[0]).parent
line = " ".join([Path(sys.argv[0]).name, *sys.argv[1:]])
with (here / "log").open("a") as f:
    f.write(line + "\n")
answers = json.loads((here / "answers.json").read_text())
if line not in answers:
    sys.stderr.write("No such file or directory: " + line + "\n")
    sys.exit(2)
sys.stdout.write(answers[line])
"""


def _copy(tmp: Path, role: str, replace: dict[str, str]) -> None:
    collection, name = role.split(".")
    copy = tmp / "roles" / name
    shutil.copytree(FUNDAMENT / collection / "roles" / name, copy)
    (copy / "meta" / "argument_specs.yml").unlink()
    for path in (copy / "tasks").glob("*.yml"):
        text = re.sub(r"(?m)^(\s+)(?:ansible\.builtin|fundament\.linux)\.(\w+):",
                      lambda m: (f"{m[1]}stand_in.host.{m[2]}:" if m[2] in MODULES else m[0]),
                      path.read_text())
        for old, new in replace.items():
            text = text.replace(old, new)
        path.write_text(text)


def _dry_run(tmp: Path, roles: list[str], variables: dict, answers: dict,
             replace: dict[str, str], included: tuple[str, ...] = (),
             programs: tuple[str, ...] = ("incus", "netbird")
             ) -> tuple[subprocess.CompletedProcess, list[str]]:
    """The roles in order on one host, in check mode, and what the programs were asked;
    `included` are the roles they include themselves."""
    for role in (*roles, *included):
        _copy(tmp, role, replace)
    collections = tmp / "collections"
    plugins = collections / "ansible_collections/stand_in/host/plugins/action"
    plugins.mkdir(parents=True)
    for module in MODULES:
        (plugins / f"{module}.py").write_text(ACTION)
    bin_ = tmp / "bin"
    for name in programs:
        stand_in(bin_ / name, PROGRAM)
    (bin_ / "answers.json").write_text(json.dumps(answers))
    play = tmp / "play.yml"
    path = f"{bin_}:{os.environ['PATH']}"
    play.write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "environment": {"PATH": path}, "vars": variables,
        "tasks": [{"ansible.builtin.include_role": {"name": r.split(".")[1]}} for r in roles]}]))
    (tmp / "home").mkdir()
    env = {**os.environ, "PATH": path, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(tmp / "roles"),
           "ANSIBLE_COLLECTIONS_PATH": f"{collections}:{ROOT / 'collections'}"}
    done = subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", "localhost,", str(play),
         "--check"], cwd=tmp, capture_output=True, text=True, env=env, check=False)
    log = bin_ / "log"
    return done, log.read_text().splitlines() if log.exists() else []


# --- a node that carries containers on Incus: both roles, as its profile runs them

INCUS = ["virt.incus_host", "virt.incus_container"]
GUEST = {"name": "box", "hostname": "box", "os_family": "debian", "firewall": [], "host_key": {},
         "mounts": [], "operator_run": False, "onboot": True, "unprivileged": True, "vcpus": 0,
         "memory": 0, "storage": "", "disk": 0, "mac": "02:00:00:00:00:01", "proxies": [],
         "bridge": "br0", "address": "", "image": {"name": "box", "source": "images:debian/13"}}


@pytest.mark.parametrize("installed", [False, True], ids=["fresh", "installed"])
def test_a_dry_run_of_an_incus_node(tmp_path, installed):
    libraries = ["python3-debian", "python3-apt"]  # apt_source's, in the host's own sources
    packages = ["incus", "incus-client", "iptables", "netfilter-persistent", "iptables-persistent"]
    variables = {
        "incus_host_bridge": {"name": "br0", "ipv4": "192.0.2.1/24"},
        "incus_host_forward_limits": [{"address": "192.0.2.20", "port": 16514, "proto": "tcp",
                                       "sources": ["192.0.2.64/26"]}],
        "incus_container_guests": {"box": GUEST, "second": {**GUEST, "name": "second"}},
        "incus_container_automation_key": "ssh-ed25519 AAAAexample automation",
        # A fresh host's apt knows no incus: a dry run writes no source.
        "stand_in_host": {"installed": libraries + packages if installed else libraries,
                          "offered": libraries + (packages if installed else packages[2:])},
    }
    answers = {"incus storage list --format json": '[{"name": "default"}]',
               "incus list --format csv --columns n": ""} if installed else {}
    done, asked = _dry_run(
        tmp_path, INCUS, variables, answers,
        {"/usr/sbin/iptables-save": str(tmp_path / "no-iptables-save"),
         "/usr/bin/incus": str(tmp_path / "bin" / "incus" if installed else tmp_path / "no-incus"),
         "{{ ansible_facts['distribution_release'] }}": "trixie",  # no facts are gathered
         # The stand-in's uri returns the text "key", whatever the vendor serves.
         '"{{ incus_host_key_sha256 }}"': f'"{hashlib.sha256(b"key").hexdigest()}"',
         "fundament.linux.apt_source\n": "apt_source\n"},
        included=("linux.apt_source",))
    assert done.returncode == 0, done.stdout + done.stderr
    assert asked == (["incus storage list --format json",
                      *["incus list --format csv --columns n"] * 2] if installed else []), asked
    for said in ("box: incus init images:debian/13", "second: incus init images:debian/13"):
        assert said in done.stdout, done.stdout
    assert ("incus admin init --preseed" in done.stdout) is not installed, done.stdout


# --- a mesh peer, whose package comes from a source the run itself adds

@pytest.mark.parametrize("installed", [False, True], ids=["fresh", "source-changed"])
def test_a_dry_run_of_a_mesh_peer(tmp_path, installed):
    libraries = ["python3-debian", "python3-apt"]  # apt_source's, in the host's own sources
    variables = {
        "mesh_peer_hostname": "node", "mesh_peer_setup_key": "not-a-key",
        "mesh_peer_management_url": "", "mesh_peer_routes": [], "mesh_peer_exit_node": False,
        "mesh_peer_dns": False, "mesh_peer_resolver_servers": [], "mesh_peer_resolver_search": [],
        "mesh_peer_config_path": str(tmp_path / "netbird.json"),
        # The stand-in's uri returns the text "key", whatever the vendor serves.
        "mesh_peer_key_sha256": hashlib.sha256(b"key").hexdigest(),
        # A fresh host's apt knows no netbird: a dry run writes no source.
        "stand_in_host": {"installed": [*libraries, "netbird"] if installed else libraries,
                          "offered": libraries},
    }
    (tmp_path / "netbird.json").write_text('{"DisableDNS": true}')
    program = tmp_path / "bin" / "netbird" if installed else tmp_path / "no-netbird"
    answers = {"netbird status": "Management: Connected\n"} if installed else {}
    done, asked = _dry_run(
        tmp_path, ["network.mesh_peer"], variables, answers,
        {"/usr/bin/netbird": str(program), "fundament.linux.apt_source\n": "apt_source\n"},
        included=("linux.apt_source",))
    assert done.returncode == 0, done.stdout + done.stderr
    assert asked == (["netbird status"] if installed else []), asked
    assert ("netbird up --setup-key" in done.stdout) is not installed, done.stdout


# --- a fresh rented VM, as the provider's Debian image has it: the node's name on 127.0.1.1

NODE = "hub"
# The roles that follow it on the node, each of which asks Proxmox's own tools of a node whose
# packages the dry run only announced.
AFTER = ["virt.proxmox_cluster", "virt.container_state_datasets", "virt.lxc_container",
         "virt.proxmox_vm", "virt.proxmox_backup_job", "virt.proxmox_firewall"]
FACTS = {"distribution": "Debian", "distribution_major_version": "13",
         "distribution_version": "13.1", "distribution_release": "trixie",
         "architecture": "x86_64", "kernel": "6.12.48+deb13-amd64", "hostname": NODE,
         "default_ipv4": {"interface": "eth0"}}
IMAGE = {  # what the image answers; the real run's hosts line from base is not there yet
    "hostname --short": NODE + "\n",
    f"getent ahosts {NODE}": f"127.0.1.1       STREAM {NODE}\n127.0.1.1       DGRAM\n",
    "dpkg-query -W -f=${binary:Package} ${db:Status-Abbrev}\\n": "bash ii \ndebconf ii \n",
    "networkctl status --no-pager --no-legend eth0": (
        "Network File: /run/systemd/network/10-netplan-eth0.network\n"
        "State: routable (configured)\n"),
    "ip -o -4 addr show dev eth0":
        "2: eth0    inet 192.0.2.10/24 brd 192.0.2.255 scope global eth0\n",
    "ip -o -4 route show default":
        "default via 192.0.2.1 dev eth0 proto dhcp src 192.0.2.10\n",
    "ip -o -6 addr show scope global": "",
    "uname -r": "6.12.48+deb13-amd64\n",
}


@pytest.mark.parametrize("address, passes", [("192.0.2.10", True), ("", False)],
                         ids=["the-model-gives-an-address", "the-class-keeps-a-loopback-line"])
def test_a_check_run_of_a_fresh_proxmox_node_is_not_stopped_by_what_its_own_run_writes(
        tmp_path, address, passes):
    libraries = ["python3-debian", "python3-apt"]  # apt_source's, in the host's own sources
    variables = {
        "ansible_facts": FACTS, "proxmox_install_node_name": NODE,
        "proxmox_install_subscription": False, "proxmox_install_hosts_address": address,
        "lxc_container_guests": {}, "proxmox_firewall_enable": "none",
        "proxmox_firewall_datacenter": False, "proxmox_firewall_hand_check": "",
        "proxmox_firewall_rules": [], "proxmox_firewall_local_network": "",
        "proxmox_firewall_take_over": "",
        # A fresh host's apt knows no Proxmox package: a dry run writes no source.
        "stand_in_host": {"installed": libraries, "offered": libraries},
    }
    done, _ = _dry_run(
        tmp_path, ["virt.proxmox_install", *AFTER], variables, IMAGE,
        {"fundament.linux.apt_source\n": "apt_source\n"},
        included=("linux.apt_source",),
        programs=("hostname", "getent", "dpkg-query", "networkctl", "ip", "uname"))
    out = done.stdout + done.stderr
    assert (done.returncode == 0) is passes, out
    # Past the hosts-line refusal: the run reached the repository the real run adds.
    assert ("check mode: the repository is added by the real run" in done.stdout) is passes, out
    ended = done.stdout.count("check mode: /etc/pve is not a mount")
    assert ended == len(AFTER) * passes, out


def test_a_check_run_on_a_node_without_pmxcfs_ends_green_and_names_what_the_real_run_starts(
        tmp_path):
    """The stopped node has Proxmox installed and /etc/pve empty: every Proxmox role of the host
    ends its check run with one line, and the run exits 0 where pvesh would answer an error."""
    variables = {
        "ansible_facts": FACTS, "lxc_container_guests": {}, "proxmox_firewall_enable": "none",
        "proxmox_firewall_datacenter": False, "proxmox_firewall_hand_check": "",
        "proxmox_firewall_rules": [], "proxmox_firewall_local_network": "",
        "proxmox_firewall_take_over": "",
    }
    done, asked = _dry_run(tmp_path, AFTER, variables, {}, {}, programs=("pvesh", "pvecm"))
    out = done.stdout + done.stderr
    assert done.returncode == 0, out
    assert asked == [], asked
    assert done.stdout.count("the real run installs it and starts pve-cluster first") == len(AFTER)
