"""Every product role: its argument spec agrees with its defaults, and its tasks load."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from fundament_model.projected import PROJECTED

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT / "collections" / "ansible_collections" / "fundament"
CORE = ROOT / "collections" / "ansible_collections" / "fundament" / "core"
# Every role of every product collection, as <collection>.<role>: a new collection is held too.
ROLES = tuple(sorted(f"{c.name}.{p.name}" for c in PRODUCT.iterdir()
                     if not c.name.startswith(".") and (c / "roles").is_dir()
                     for p in (c / "roles").iterdir()
                     if p.is_dir() and not p.name.startswith(".")))


def _yaml(path: Path):
    return yaml.safe_load(path.read_text())


def _role(name: str) -> Path:
    collection, _, role = name.partition(".")
    return PRODUCT / collection / "roles" / role


def _options(name: str) -> dict:
    return _yaml(_role(name) / "meta" / "argument_specs.yml")["argument_specs"]["main"]["options"]


def _tasks(role: str) -> list[tuple[Path, list]]:
    return [(p, _yaml(p) or []) for p in sorted((_role(role)).glob("*/*.yml"))
            if p.parent.name in ("tasks", "handlers")]


@pytest.mark.parametrize("role", ROLES)
def test_every_option_is_declared_described_and_defaulted_as_the_defaults(role):
    options = _options(role)
    defaults = _yaml(_role(role) / "defaults" / "main.yml") or {}
    assert defaults == {k: v["default"] for k, v in options.items() if "default" in v}
    for name, spec in options.items():
        assert spec["description"], name
        assert ("default" in spec) != bool(spec.get("required")), name
        assert name not in PROJECTED and name.startswith(f"{role.partition('.')[2]}_"), name


def test_the_roles_load_as_ansible_tasks(tmp_path, monkeypatch):
    """The syntax of every task and handler file, through Ansible's own loader."""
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
    play = Play.load({"hosts": "all", "gather_facts": False,
                      "roles": [f"fundament.{r}" for r in ROLES]},
                     variable_manager=manager, loader=loader)
    assert [r.get_name() for r in play.get_roles()] == [f"fundament.{r}" for r in ROLES]
    loaded = {r.get_name(): r for r in play.get_roles()}
    for role in ROLES:
        for path, _ in _tasks(role):
            data = loader.load_from_file(str(path), trusted_as_template=True)
            assert load_list_of_blocks(data, play=play, role=loaded[f"fundament.{role}"],
                                       variable_manager=manager, loader=loader,
                                       use_handlers=path.parent.name == "handlers"), path


# -- rendering -------------------------------------------------------------------------


# -- static traps ----------------------------------------------------------------------


def test_the_converge_playbook_passes_the_syntax_check(can_bind):
    """Live: ansible-playbook itself; the roles load in test_the_roles_load_as_ansible_tasks."""
    import json
    import os
    import subprocess
    import sys

    from fundament_model.entities import TIERS

    if not can_bind:
        pytest.skip("ansible-playbook's RPC manager binds a local port, which this sandbox "
                    "refuses (can_bind); run unsandboxed: make test")
    env = {**os.environ, "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections")}
    playbook = Path(sys.executable).parent / "ansible-playbook"
    # The tier plays' hosts read fundament_run, which the runner always writes.
    run = json.dumps({"fundament_run": {"tiers": dict.fromkeys(TIERS, "localhost")}})
    done = subprocess.run([str(playbook), "--syntax-check", "-i", "localhost,", "-e", run,
                           str(CORE / "playbooks" / "converge.yml")],
                          capture_output=True, text=True, env=env, cwd=ROOT, check=False)
    assert done.returncode == 0, done.stdout + done.stderr


# -- folded conditionals -------------------------------------------------------------------

CONDITION_KEYS = ("when", "that", "failed_when", "changed_when", "until")


def _conditions(node, where=()):
    if isinstance(node, dict):
        for key, value in node.items():
            if key in CONDITION_KEYS:
                for item in value if isinstance(value, list) else [value]:
                    yield (*where, key), item
            yield from _conditions(value, (*where, key))
    elif isinstance(node, list):
        for n, value in enumerate(node):
            yield from _conditions(value, (*where, n))


