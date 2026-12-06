"""A container guest shares its node's kernel clock and cannot set it: the binding marks an LXC and
an Incus guest, never a VM or a machine, and base's time tasks, their conditions as Ansible's own
loader inherits them from the blocks, leave chrony out of a plain container guest and run it with
-x, added once, on one that serves time."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "tests/model/fixtures/sites/example"
TIME = ROOT / "collections/ansible_collections/fundament/linux/roles/base/tasks/time.yml"
START = "Enable and start chrony"
SERVE = "Serve time without setting the clock on a container guest (Debian family)"
PURGE = "Purge chrony (Debian family)"


def _site(tmp_path: Path):
    """The example site with an Incus guest that provides ntp and a managed VM."""
    from fundament_model import load_site

    root = tmp_path / "example"
    shutil.copytree(EXAMPLE, root)
    anchor = root / "hosts/anchor1.yml"
    anchor.write_text(anchor.read_text().replace("classes: [managed]",
                                                 "classes: [managed, incus-host]"))
    with (root / "virt.yml").open("a") as handle:
        handle.write("  debian-incus: {kind: incus-image, os: debian-12, arch: amd64, "
                     "source: 'images:debian/12', cloud_init: none}\n")
    (root / "hosts/ict1.yml").write_text(
        "kind: container\nos: debian-12\nclasses: [managed]\n"
        'interfaces:\n  - {name: net0, type: ethernet, mac: "02:00:00:00:0a:09"}\n'
        "placement: {parent: anchor1, vmid: 901}\n")
    with (root / "attachments/admin.yml").open("a") as handle:
        handle.write("43: {owner: ict1, interface: net0}\n")
    with (root / "services.yml").open("a") as handle:
        handle.write("time-ct:\n  type: ntp\n  provided_by: {host: ict1}\n  segments: [admin]\n")
    vm = root / "hosts/vm1.yml"
    vm.write_text(vm.read_text().replace("kind: vm\n", "kind: vm\nos: debian-12\n"
                                                       "classes: [managed]\n"))
    return load_site(root)


def _tasks() -> list:
    from ansible.inventory.manager import InventoryManager
    from ansible.parsing.dataloader import DataLoader
    from ansible.playbook.helpers import load_list_of_blocks
    from ansible.playbook.play import Play
    from ansible.vars.manager import VariableManager
    from collection_loader import init_collections

    init_collections()
    loader = DataLoader()
    manager = VariableManager(loader=loader, inventory=InventoryManager(loader=loader,
                                                                        sources="localhost,"))
    play = Play.load({"hosts": "all", "gather_facts": False}, variable_manager=manager,
                     loader=loader)
    data = loader.load_from_file(str(TIME), trusted_as_template=True)
    return [t for b in load_list_of_blocks(data, play=play, variable_manager=manager,
                                           loader=loader) for t in b.get_tasks()]


def _running(tasks: list, bound: dict) -> set[str]:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    templar = Templar(loader=DataLoader(), variables={
        **bound, "ansible_check_mode": False, "ansible_facts": {"os_family": "Debian"},
        "base_chrony_install": {"changed": False}})
    return {str(t.name) for t in tasks
            if all(templar.evaluate_conditional(c) for c in t.when)}


def test_a_container_guest_does_not_discipline_the_clock(tmp_path):
    from fundament_model.bindings import bind_base

    site, tasks = _site(tmp_path), _tasks()
    bound = {h: bind_base(site, h) for h in ("jump", "ict1", "vm1", "hv1")}
    assert {h: b["base_container_guest"] for h, b in bound.items()} == {
        "jump": True, "ict1": True, "vm1": False, "hv1": False}  # LXC, Incus, VM, machine
    runs = {h: _running(tasks, b) for h, b in bound.items()}
    assert PURGE in runs["jump"] and START not in runs["jump"]
    assert {START, SERVE} <= runs["ict1"] and PURGE not in runs["ict1"]
    for host in ("vm1", "hv1"):
        assert START in runs[host] and not {SERVE, PURGE} & runs[host], host
    # lineinfile with backrefs: the distribution's options gain -x once.
    serve = next(t for t in tasks if str(t.name) == SERVE).args
    once = re.search(serve["regexp"], 'DAEMON_OPTS="-F 1"').expand(serve["line"])
    assert once == 'DAEMON_OPTS="-F 1 -x"'
    assert re.search(serve["regexp"], once) is None
