"""A dry run of a node that would create a container: the create is announced, and no task after
it reads or changes the guest, which does not exist (`pct config` of a missing vmid fails the
run). Each task's conditions as Ansible's own loader inherits them from the block; the status
probe's answer is a stand-in."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "collections/ansible_collections/fundament/virt/roles"
# role: the register of its status probe, and its first read of the guest after the create
PROBE = {"lxc_container": ("_ct_status", "Read the config of {{ _ct.name }}"),
         "incus_container": ("_ct_info", "Read the devices of {{ _ct.name }}")}


def _after_create(role: str) -> list:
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
    data = loader.load_from_file(str(ROLES / role / "tasks/guest.yml"), trusted_as_template=True)
    tasks = [t for b in load_list_of_blocks(data, play=play, variable_manager=manager,
                                            loader=loader) for t in b.get_tasks()]
    create = [str(t.name) for t in tasks].index("Create {{ _ct.name }}")
    return tasks[create + 1:]


def _runs(task, probe: str, check: bool, rc: int) -> bool:
    """Conjunct by conjunct, as the task executor does: the first false one skips the task. One
    that reads more than the probe comes after none that skipped it on the probe alone."""
    from ansible.errors import AnsibleUndefinedVariable
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    templar = Templar(loader=DataLoader(), variables={"ansible_check_mode": check,
                                                      probe: {"rc": rc, "stdout": ""}})
    for condition in task.when:
        try:
            if not templar.evaluate_conditional(condition):
                return False
        except AnsibleUndefinedVariable:
            return True
    return True


@pytest.mark.parametrize("role", sorted(PROBE))
def test_a_dry_run_skips_a_guest_it_did_not_create(role):
    tasks, (probe, read) = _after_create(role), PROBE[role]
    assert [str(t.name) for t in tasks if _runs(t, probe, check=True, rc=2)] == []
    first = next(t for t in tasks if str(t.name) == read)
    assert _runs(first, probe, check=True, rc=0), "a guest that exists is dry-run"
    assert _runs(first, probe, check=False, rc=2), "the real run reads the guest it created"
