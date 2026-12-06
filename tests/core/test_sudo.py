"""From 26.04 Ubuntu reads sudoers files with sudo-rs by default, which refuses or never applies
grants classic sudo takes. base selects classic sudo before any role writes a sudoers file, so one
grant means the same on every release of the catalogue."""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
COLLECTIONS = ROOT / "collections/ansible_collections/fundament"
CATALOGUE = ROOT / "python/model/src/fundament_model/catalogue"
BASE = COLLECTIONS / "linux/roles/base/tasks"


def _flat(tasks: list) -> list[dict]:
    return [t for task in tasks
            for t in [task, *_flat(task.get("block", []) + task.get("rescue", []))]]


def _tasks(path: Path) -> list[dict]:
    return _flat(yaml.safe_load(path.read_text()) or [])


def _writes_sudoers(role: Path) -> bool:
    return any("visudo" in str(args.get("validate", ""))
               or str(args.get("dest", "")).startswith("/etc/sudoers")
               for path in role.glob("tasks/*.yml") for task in _tasks(path)
               for args in task.values() if isinstance(args, dict))


def _selects(distribution: str, release: str) -> bool:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    loader = DataLoader()
    (block,) = loader.load_from_file(str(BASE / "sudo.yml"), trusted_as_template=True)
    templar = Templar(loader=loader, variables={
        "ansible_facts": {"distribution": distribution, "distribution_version": release}})
    return all(templar.evaluate_conditional(c) for c in block["when"])


def test_sudo_grants_mean_the_same_on_every_release():
    table = yaml.safe_load((CATALOGUE / "os.yml").read_text())
    # A release added to the catalogue is judged here: which sudo its files are read by.
    assert {key for key, row in table["definitions"].items() if row["family"] != "freebsd"
            and _selects(table["families"][row["family"]]["distributions"][0], row["release"])
            } == {"ubuntu-26.04-server"}
    select = [t["community.general.alternatives"] for t in _tasks(BASE / "sudo.yml")
              if "community.general.alternatives" in t]
    assert select == [{"name": "sudo", "path": "/usr/bin/sudo.ws"}]

    # Every role that writes a sudoers file is a row of the table, which base opens.
    profiles = yaml.safe_load((CATALOGUE / "profiles.yml").read_text())
    rows = [row for profile in profiles["profiles"].values() for row in profile["rows"]]
    first = min(rows, key=lambda row: profiles["phases"].index(row["phase"]))
    assert first["role"] == "fundament.linux.base"
    writers = {f"fundament.{role.parts[-3]}.{role.name}"
               for role in COLLECTIONS.glob("*/roles/*") if _writes_sudoers(role)}
    assert writers and writers <= {row["role"] for row in rows}
    main = [t.get("ansible.builtin.include_tasks") for t in _tasks(BASE / "main.yml")]
    assert next(include for include in main if include
                and include != "packages.yml")["file"] == "sudo.yml"

    # The one bake that runs a writer without base selects it itself, before the grant.
    image = _tasks(COLLECTIONS / "cloud/roles/cloud_node_image/tasks/main.yml")
    selected = next(i for i, t in enumerate(image) if t.get("ansible.builtin.include_role")
                    == {"name": "fundament.linux.base", "tasks_from": "sudo"})
    written = next(i for i, t in enumerate(image)
                   if t.get("ansible.builtin.include_tasks") == "substrate.yml")
    assert selected < written
