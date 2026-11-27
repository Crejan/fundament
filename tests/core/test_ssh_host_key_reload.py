"""ssh_host_key's handlers never send SIGHUP to an sshd that holds systemd's socket: where
Debian's ssh.socket (Accept=no) is active, a reload's re-exec loses the socket and sshd exits 255
for good, so the listener is restarted; elsewhere it reloads. The configuration test runs first.
Each handler's conditions as Ansible's own loader reads them; the socket probe's answer is a
stand-in."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections/ansible_collections/fundament/linux/roles/ssh_host_key"
TEST = "ssh_host_key: test the sshd configuration"
PROBE = "ssh_host_key: read whether systemd holds sshd's listening socket"
RELOAD = "ssh_host_key: reload sshd"
RESTART = "ssh_host_key: restart sshd on systemd's socket"


def _handlers() -> list:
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
    data = loader.load_from_file(str(ROLE / "handlers/main.yml"), trusted_as_template=True)
    return [t for b in load_list_of_blocks(data, play=play, use_handlers=True,
                                           variable_manager=manager, loader=loader)
            for t in b.get_tasks()]


def _ran(handlers: list, family: str, socket: str | None) -> list[str]:
    """The handlers that run, in order; `socket` is what the probe prints, None when skipped."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    variables = {**yaml.safe_load((ROLE / "vars/main.yml").read_text()),
                 "ansible_facts": {"os_family": family}}
    out = []
    for handler in handlers:
        templar = Templar(loader=DataLoader(), variables=variables)
        runs = all(templar.evaluate_conditional(c) for c in handler.when)
        if runs:
            out.append(str(handler.name))
        if str(handler.name) == PROBE:  # a skipped task registers its skip
            variables["ssh_host_key_socket"] = ({"stdout": socket, "changed": False} if runs
                                                else {"skipped": True, "changed": False})
    return out


@pytest.mark.parametrize(("family", "socket", "ran"), [
    ("Debian", "active", [TEST, PROBE, RESTART]),
    ("Debian", "inactive", [TEST, PROBE, RELOAD]),
    ("RedHat", None, [TEST, RELOAD]),
])
def test_an_sshd_on_systemds_socket_is_restarted_never_reloaded(family, socket, ran):
    handlers = _handlers()
    assert {str(h.listen[0]) for h in handlers} == {"ssh_host_key: check and reload sshd"}
    assert _ran(handlers, family, socket) == ran
