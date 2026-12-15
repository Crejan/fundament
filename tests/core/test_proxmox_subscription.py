"""a_node_with_a_subscription_reads_the_enterprise_repository_and_no_other: a host that states a
subscription gets its key from its slot, and the role's task file for it leaves the node with
the enterprise sources of pve and Ceph and no copy of the free ones, the nag patch gone, the key
set once.

The task file runs under the real ansible-playbook on a stand-in of a node whose sources
directory holds the free repositories in every form (the product's file, a one-line copy) and the
vendor's own enterprise file. The programs and the modules that reach the system are stand-ins:
`pvesubscription` keeps its state in a file; the apt modules do nothing; `apt_source` writes its
own named file only (what it does to a repository of another URI is nothing, and the retiring of
copies is `apt_sources`, which here removes every other file naming the URI)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import yaml
from stand_in import stand_in

from fundament_model import load_site
from fundament_model.bindings import Lookup, bind_proxmox

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/virt/roles/proxmox"
SITE = ROOT / "tests/model/fixtures/sites/example"
KEY = "pve2c-0123456789"

ACTION = r"""
from pathlib import Path

from ansible.plugins.action import ActionBase


class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        module = self._task.action.rpartition(".")[2]
        if module != "apt_sources":
            return result | {"changed": False}
        args = self._task.args
        own = Path(args["own_file"])
        uris = [u.rstrip("/") for u in args["uris"]]
        gone = [p for p in sorted(own.parent.iterdir())
                if p != own and p.suffix in (".list", ".sources")
                and any(u in p.read_text() for u in uris)]
        for path in gone:
            path.unlink()
        return result | {"changed": bool(gone)}
"""

# `get` prints what /etc/subscription holds; `set KEY` makes it an active key.
PVESUBSCRIPTION = """#!/usr/bin/env python3
import sys
from pathlib import Path

here = Path(sys.argv[0]).parent
with (here / "log").open("a") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
state = here / "state"
if sys.argv[1] == "set":
    state.write_text("checktime: 1\\nkey: " + sys.argv[2] + "\\nstatus: active\\n")
elif sys.argv[1] == "get":
    sys.stdout.write(state.read_text() if state.exists() else "status: notfound\\n")
"""

STUB_APT_SOURCE = """---
- name: Write the source
  ansible.builtin.copy:
    dest: "{{ stand_in_sources }}/{{ apt_source_name }}.sources"
    content: |
      URIs: {{ apt_source_uris | join(' ') }}
      Suites: {{ apt_source_suites | join(' ') }}
      Components: {{ apt_source_components | join(' ') }}
"""

FREE = "URIs: http://download.proxmox.com/debian/{}\nSuites: trixie\nComponents: {}\n"


def _statement(tmp_path: Path, subscription: bool):
    """The example site's hypervisor, with or without the statement."""
    copy = tmp_path / "example"
    shutil.copytree(SITE, copy, dirs_exist_ok=True)
    path = copy / "hosts" / "hv1.yml"
    data = yaml.safe_load(path.read_text())
    path.write_text(yaml.safe_dump({**data, "subscription": subscription}, sort_keys=False))
    return bind_proxmox(load_site(copy), "hv1")["proxmox_subscription_key"]


def _run(tmp: Path, sources: Path, bin_: Path) -> subprocess.CompletedProcess:
    """The role's task file for a node with a subscription, once."""
    text = (ROLE / "tasks/subscription.yml").read_text()
    for old, new in (
            ("ansible.builtin.apt:", "stand_in.host.apt:"),
            ("fundament.linux.apt_sources:", "stand_in.host.apt_sources:"),
            ("fundament.linux.apt_source\n", "apt_source\n"),
            ("/etc/apt/sources.list.d", str(sources)),
            ("/etc/apt/apt.conf.d/no-nag-script", str(tmp / "no-nag-script")),
            ("/usr/local/bin/fundament-pve-remove-nag", str(tmp / "remove-nag")),
            ("ansible_facts['distribution_release']", "'trixie'")):
        assert old in text, old
        text = text.replace(old, new)
    (tmp / "subscription.yml").write_text(text)
    roles = tmp / "roles/apt_source/tasks"
    roles.mkdir(parents=True, exist_ok=True)
    (roles / "main.yml").write_text(STUB_APT_SOURCE)
    plugins = tmp / "collections/ansible_collections/stand_in/host/plugins/action"
    plugins.mkdir(parents=True, exist_ok=True)
    for module in ("apt", "apt_sources"):
        (plugins / f"{module}.py").write_text(ACTION)
    path = f"{bin_}:{os.environ['PATH']}"
    (tmp / "play.yml").write_text(yaml.safe_dump([{
        "hosts": "localhost", "connection": "local", "gather_facts": False,
        "environment": {"PATH": path},
        "vars": {"proxmox_subscription_key": KEY + "\n", "proxmox_ceph_release": "ceph-squid",
                 "stand_in_sources": str(sources)},
        "tasks": [{"ansible.builtin.include_tasks": str(tmp / "subscription.yml")}]}]))
    (tmp / "home").mkdir(exist_ok=True)
    env = {**os.environ, "PATH": path, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
           "ANSIBLE_ROLES_PATH": str(tmp / "roles"),
           "ANSIBLE_COLLECTIONS_PATH": f"{tmp / 'collections'}:{ROOT / 'collections'}"}
    return subprocess.run(
        [str(Path(sys.executable).parent / "ansible-playbook"), "-i", "localhost,",
         str(tmp / "play.yml")], cwd=tmp, capture_output=True, text=True, env=env, check=False)


def test_a_node_with_a_subscription_reads_the_enterprise_repository_and_no_other(tmp_path):
    assert _statement(tmp_path / "off", False) == ""
    assert _statement(tmp_path / "on", True) == Lookup("host/hv1/proxmox-subscription")

    sources, bin_ = tmp_path / "sources.list.d", tmp_path / "bin"
    sources.mkdir()
    stand_in(bin_ / "pvesubscription", PVESUBSCRIPTION)
    (sources / "proxmox.sources").write_text(FREE.format("pve", "pve-no-subscription"))
    (sources / "ceph.sources").write_text(FREE.format("ceph-squid", "no-subscription"))
    (sources / "pve-install-repo.list").write_text(
        "deb http://download.proxmox.com/debian/pve trixie pve-no-subscription\n")
    (sources / "pve-enterprise.sources").write_text(
        "URIs: https://enterprise.proxmox.com/debian/pve\nSuites: trixie\n"
        "Components: pve-enterprise\n")
    (sources / "debian.sources").write_text("URIs: http://deb.debian.org/debian\n")
    (tmp_path / "no-nag-script").write_text("hook")
    (tmp_path / "remove-nag").write_text("patch")

    for _ in range(2):  # the second run finds the node as the first left it
        done = _run(tmp_path, sources, bin_)
        assert done.returncode == 0, done.stdout + done.stderr

    reads = {p.name: p.read_text() for p in sources.iterdir()}
    assert sorted(reads) == ["ceph.sources", "debian.sources", "pve-enterprise.sources"], reads
    assert "https://enterprise.proxmox.com/debian/pve\n" in reads["pve-enterprise.sources"]
    assert "pve-enterprise" in reads["pve-enterprise.sources"]
    assert "https://enterprise.proxmox.com/debian/ceph-squid\n" in reads["ceph.sources"]
    assert "Components: enterprise" in reads["ceph.sources"]
    assert not [n for n, text in reads.items() if "no-subscription" in text], reads
    assert not (tmp_path / "no-nag-script").exists() and not (tmp_path / "remove-nag").exists()
    # The key is set once, and read before and after it; the converged run only reads.
    asked = (bin_ / "log").read_text().splitlines()
    assert asked == ["get", f"set {KEY}", "get", "get"], asked
