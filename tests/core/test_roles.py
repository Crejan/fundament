"""Every product role: its argument spec agrees with its defaults, and its tasks load."""

from __future__ import annotations

import re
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


def asks_for_lists(node) -> bool:
    if isinstance(node, dict):
        return (any(key in node for key in ("update_cache", "cache_valid_time"))
                or any(asks_for_lists(value) for value in node.values()))
    if isinstance(node, list):
        return any(asks_for_lists(value) for value in node)
    return isinstance(node, str) and "apt-get update" in node


def test_no_role_before_proxmox_asks_apt_for_the_lists_itself():
    """The play refreshed them, tolerating the enterprise source; a role's own refresh does
    not, and fails the first converge of a fresh node. The one that must refresh (its sources
    changed) goes through fundament.linux.apt_lists."""
    rows = yaml.safe_load((ROOT / "python/model/src/fundament_model/catalogue/profiles.yml")
                          .read_text())["profiles"]
    roles = [r["role"] for r in rows["base"]["rows"] if r["phase"] == "os"]
    for row in rows["hypervisor"]["rows"]:
        if row["role"] == "fundament.virt.proxmox":
            break
        roles.append(row["role"])
    asking = []
    for role in roles:
        _, collection, name = role.split(".")
        for tasks in (PRODUCT / collection / "roles" / name / "tasks").rglob("*.yml"):
            if asks_for_lists(yaml.safe_load(tasks.read_text())):
                asking.append(str(tasks.relative_to(PRODUCT)))
    assert asking == [], asking


def test_the_enterprise_source_is_off_before_anything_refreshes_the_lists():
    """The hub firewall refreshes the lists at the start of every pass, so a pass that stopped
    after the install fails there unless the install itself turned the source off: right after
    the packages that bring it, with no refresh between them, and only for a node without a
    subscription."""
    tasks = yaml.safe_load((PRODUCT / "virt/roles/proxmox_install/tasks/main.yml").read_text())
    names = [t.get("name") for t in tasks]
    install = names.index("Install Proxmox VE")
    off = names.index("Turn off the enterprise source of a node without a subscription")
    assert off > install
    assert not any(asks_for_lists(t) for t in tasks[install + 1:off])
    assert "not proxmox_install_subscription" in tasks[off]["when"]


def test_a_boot_never_takes_the_nodes_hosts_line_back():
    """The hub's first converge: cloud-init rewrites /etc/hosts at the Proxmox kernel's reboot
    when anything of the host still tells it to, and pve-cluster then never starts. So the
    effective setting is read and refused before the reboot (the file that keeps cloud-init off,
    which takes the last name of the directory, is base's), and the node's name is judged again
    after the reboot and before the first Proxmox package."""
    role = PRODUCT / "virt/roles/proxmox_install"
    tasks = yaml.safe_load((role / "tasks/main.yml").read_text())
    names = [t.get("name") for t in tasks]
    effective = names.index(
        "Read what cloud-init's merged configuration makes of the name and the hosts file")
    refuse = names.index(
        "Refuse a cloud-init configuration that still manages the name after this role's file")
    reboot = names.index("Reboot into the Proxmox kernel")
    again = names.index("Refuse a node name the reboot left resolving to no address but loopback")
    install = names.index("Install Proxmox VE")
    assert effective < refuse < reboot < again < install
    assert tasks[again]["ansible.builtin.include_tasks"] == "node_name.yml"
    assert "ansible_check_mode" not in str(tasks[again].get("when", ""))
    # The file's name sorts after what an image ships (digits and letters before z), and the
    # refusal compares the directory's other names with it.
    file = yaml.safe_load((role / "vars/main.yml").read_text())["proxmox_install_cloud_names_file"]
    assert file > "99-" and file > "datacenter.cfg" and file.endswith(".cfg")
    assert "proxmox_install_cloud_names_file" in tasks[refuse]["vars"]["later"]
    base = yaml.safe_load((PRODUCT / "linux/roles/base/vars/main.yml").read_text())
    assert base["base_cloud_names_file"] == file


def test_the_skeleton_of_etc_pve_is_made_wherever_it_is_missing():
    """A rerun that stopped after it started pve-cluster finds the unit active and /etc/pve
    empty. So the skeleton is made by the state of the node's certificate alone, not by what this
    run found failed, right after the units start, and a run that still has none fails."""
    tasks = yaml.safe_load((PRODUCT / "virt/roles/proxmox_install/tasks/main.yml").read_text())
    names = [t.get("name") for t in tasks]
    start = names.index("Start those units")
    make = names.index("Make the skeleton of /etc/pve and the node's certificates")
    refuse = names.index("Refuse a node whose /etc/pve has no skeleton after pvecm updatecerts")
    assert start < make < refuse
    assert "failed" not in str(tasks[make]["when"])
    assert "_proxmox_install_node_cert.stat.exists" in str(tasks[make]["when"])
    assert "--silent" in tasks[make]["ansible.builtin.command"]["argv"]
    assert "_proxmox_install_node_cert_after" in str(tasks[refuse]["ansible.builtin.assert"])


def _walk(node):
    """Every mapping and sequence below a node, the node itself first."""
    yield node
    for child in (node.values() if isinstance(node, dict) else node if isinstance(node, list)
                  else ()):
        yield from _walk(child)


def _notified(node) -> set[str]:
    """What the tasks below a node notify. A templated value is judged by the quoted names in
    its expression; one without a quoted name (a variable) cannot be judged and is left out."""
    names: set[str] = set()
    for item in _walk(node):
        if not isinstance(item, dict):
            continue
        value = item.get("notify")
        for entry in value if isinstance(value, list) else [value]:
            if not isinstance(entry, str):
                continue
            if "{{" in entry:
                names.update(a or b for a, b in re.findall(r"'([^']+)'|\"([^\"]+)\"", entry))
            else:
                names.add(entry)
    return names


def _handled(node) -> set[str]:
    """The names and the listen topics of the handlers below a node."""
    names: set[str] = set()
    for item in _walk(node):
        if isinstance(item, dict):
            listen = item.get("listen", [])
            names.update(listen if isinstance(listen, list) else [listen])
            if isinstance(item.get("name"), str):
                names.add(item["name"])
    return names


def _unhandled() -> list[str]:
    found = []
    for role in ROLES:
        files = sorted(_role(role).glob("tasks/**/*.yml")) + sorted(
            _role(role).glob("handlers/**/*.yml"))
        handlers = {n for f in _role(role).glob("handlers/**/*.yml") for n in _handled(_yaml(f))}
        for path in files:
            found += [f"{path.relative_to(PRODUCT)}: {name}"
                      for name in sorted(_notified(_yaml(path)) - handlers)]
    for path in sorted(PRODUCT.glob("*/playbooks/*.yml")):
        for play in _yaml(path) or []:
            handlers = _handled(play.get("handlers", []))
            found += [f"{path.relative_to(PRODUCT)}: {name}"
                      for name in sorted(_notified(play) - handlers)]
    return found


def test_every_notified_handler_exists():
    """A notify names a handler of its role (or of its play) that exists, by name or listen topic.
    Ansible resolves it only when its task reports a change, so a stale one stays unseen until a
    real run changes that task, and stops the run there."""
    assert _unhandled() == []
