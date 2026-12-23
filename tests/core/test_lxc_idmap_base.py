"""A refused id-map base writes no delegation: the role checks every guest's base before its first
write, as a run that is refused changes nothing."""

from __future__ import annotations

from pathlib import Path

import yaml

TASKS = (Path(__file__).resolve().parents[2]
         / "collections/ansible_collections/fundament/virt/roles/lxc_container/tasks")
READS = {"ansible.builtin.stat", "ansible.builtin.debug", "ansible.builtin.assert",
         "ansible.builtin.command", "ansible.builtin.set_fact", "ansible.builtin.meta"}


def test_a_refused_id_map_base_writes_no_delegation():
    tasks = yaml.safe_load((TASKS / "main.yml").read_text())
    check = next(i for i, t in enumerate(tasks)
                 if t.get("ansible.builtin.include_tasks") == "base.yml")
    for task in tasks[:check]:
        module = next(k for k in task if k.startswith("ansible.builtin.") or k.count(".") == 2)
        assert module in READS, f"{task['name']}: {module} writes before the base is checked"
        if module == "ansible.builtin.command":
            assert task[module]["argv"] == ["pct", "list"], task["name"]
    assert any("ansible.builtin.blockinfile" in t for t in tasks[check + 1:])
