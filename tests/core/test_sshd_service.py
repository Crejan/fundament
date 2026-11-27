"""sshd runs as its service, never on systemd's socket: where Debian's ssh.socket holds sshd's
listening socket, a reload's re-exec loses it and sshd exits 255 for good (openssh 10.0), so
`fundament.linux.sshd_service` moves sshd to ssh.service and reloads elsewhere, always after
`sshd -t`; and every product task that reloads or restarts sshd goes through it.

The host is a stand-in for systemctl and sshd as the module calls them: the units' enablement
and activity, which the commands change, and a configuration test that passes or not."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT / "collections" / "ansible_collections" / "fundament"
MODULE = PRODUCT / "linux" / "plugins" / "modules" / "sshd_service.py"
SHOW = ["systemctl", "show", "--property=ActiveState", "--property=UnitFileState"]


@pytest.fixture(scope="module")
def sshd():
    spec = importlib.util.spec_from_file_location("sshd_service_under_test", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Host:
    def __init__(self, socket: tuple[bool, bool], config_ok: bool = True,
                 restart_ok: bool = True) -> None:
        self.units = {"ssh.socket": {"enabled": socket[0], "active": socket[1]},
                      "ssh.service": {"enabled": True, "active": True},
                      "sshd.service": {"enabled": True, "active": True}}
        self.config_ok, self.restart_ok = config_ok, restart_ok
        self.calls: list[list[str]] = []

    def changes(self) -> list[list[str]]:
        return [c for c in self.calls if c[0] == "systemctl" and c[1] != "show"]

    def __call__(self, argv: list[str]) -> tuple[int, str, str]:
        self.calls.append(argv)
        if argv == ["/usr/sbin/sshd", "-t"]:
            return (0, "", "") if self.config_ok else (255, "", "line 3: Bad configuration option")
        *verb, unit = argv
        state = self.units[unit]
        if verb == SHOW:
            return 0, (f"ActiveState={'active' if state['active'] else 'inactive'}\n"
                       f"UnitFileState={'enabled' if state['enabled'] else 'disabled'}\n"), ""
        if verb[1:] == ["restart"] and not self.restart_ok:
            state["active"] = False
            return 1, "", f"Job for {unit} failed"
        effect = {("disable", "--now"): {"enabled": False, "active": False},
                  ("enable",): {"enabled": True},
                  ("enable", "--now"): {"enabled": True, "active": True},
                  ("restart",): {"active": True}, ("reload-or-restart",): {"active": True}}
        state.update(effect[tuple(verb[1:])])
        return 0, "", ""


MOVE = [["systemctl", "disable", "--now", "ssh.socket"], ["systemctl", "enable", "ssh.service"],
        ["systemctl", "restart", "ssh.service"]]


@pytest.mark.parametrize(("os_id", "like", "socket", "reload", "changes"), [
    ("debian", (), (True, True), True, MOVE),
    ("debian", (), (True, False), False, MOVE),
    ("debian", (), (False, False), True, [["systemctl", "reload-or-restart", "ssh.service"]]),
    ("debian", (), (False, False), False, []),
    # Ubuntu's package runs sshd on its socket; the RHEL family's socket is off in its presets.
    ("ubuntu", ("debian",), (True, True), True,
     [["systemctl", "reload-or-restart", "ssh.service"]]),
    ("rhel", ("fedora",), (True, True), True, [["systemctl", "reload-or-restart", "sshd.service"]]),
])
def test_sshd_runs_as_the_service_never_on_the_socket(sshd, os_id, like, socket, reload, changes):
    host = Host(socket)
    result = sshd.converge(host, os_id, like, reload, check=False)
    assert host.changes() == changes
    assert result["changed"] is bool(changes) and result["moved"] is (changes == MOVE)
    if changes:
        assert host.calls.index(["/usr/sbin/sshd", "-t"]) < host.calls.index(changes[0])
    if changes == MOVE:
        assert host.units["ssh.socket"] == {"enabled": False, "active": False}
        assert host.units["ssh.service"] == {"enabled": True, "active": True}
        assert any("moved from socket activation" in w for w in result["warnings"])


def test_a_configuration_sshd_refuses_stops_nothing(sshd):
    host = Host((True, True), config_ok=False)
    with pytest.raises(sshd.Refused, match="neither moved nor reloaded.*Bad configuration"):
        sshd.converge(host, "debian", (), True, check=False)
    assert host.changes() == []


def test_a_dry_run_announces_the_move_and_changes_nothing(sshd):
    host = Host((True, True))
    result = sshd.converge(host, "debian", (), True, check=True)
    assert result["changed"] and result["moved"] and host.changes() == []
    assert ["/usr/sbin/sshd", "-t"] not in host.calls


def test_a_move_that_fails_puts_the_socket_back(sshd):
    host = Host((True, True), restart_ok=False)
    with pytest.raises(sshd.Refused, match="did not move.*ssh.socket put back"):
        sshd.converge(host, "debian", (), True, check=False)
    assert host.changes()[-1] == ["systemctl", "enable", "--now", "ssh.socket"]
    assert host.units["ssh.socket"]["active"]


# -- every reload goes through the module ------------------------------------------------------

# sshd's unit by name (ssh, sshd, their .service) or by a variable or key that names it.
UNIT = re.compile(r"(?<![\w.-])sshd?(\.service)?(?![\w.-])|\.sshd\b|\w*ssh\w*_unit\b")
VERB = re.compile(r"\bsystemctl\b.*\b(reload|restart|try-restart|reload-or-restart"
                  r"|try-reload-or-restart|force-reload|condrestart)\b")
SERVICE = {"systemd", "systemd_service", "service"}
TASK_LISTS = ("block", "rescue", "always", "tasks", "pre_tasks", "post_tasks", "handlers")
# (file under the product, task name): why it restarts sshd itself.
EXEMPT = {
    (f"virt/roles/{role}/tasks/bootstrap.yml", name):
        "the guest's birth, run on its node through the guest's exec: a restart, which works on "
        "ssh.socket too; the guest's own first converge moves it (the sshd row)"
    for role in ("lxc_container", "incus_container")
    for name in ("Write the committed half into {{ _ct.name }} and restart sshd on the key",
                 "Bootstrap sshd for root's key in {{ _ct.name }}")}


def _tasks(items):
    for task in items if isinstance(items, list) else []:
        if not isinstance(task, dict):
            continue
        yield task
        for key in TASK_LISTS:
            yield from _tasks(task.get(key))


def _lines(value):
    """Every command line of a task's arguments: a string, or a list of strings joined."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        if all(isinstance(v, str) for v in value):
            yield " ".join(value)
        for v in value:
            yield from _lines(v)
    elif isinstance(value, dict):
        for v in value.values():
            yield from _lines(v)


def _restarts_sshd(task: dict) -> bool:
    for key, args in task.items():
        short = str(key).rsplit(".", 1)[-1]
        if short in SERVICE and isinstance(args, dict):
            if args.get("state") in ("reloaded", "restarted") \
                    and UNIT.search(str(args.get("name"))):
                return True
        elif key not in ("name", "when", "notify", "listen", "register", "vars", *TASK_LISTS):
            if any(VERB.search(line) and UNIT.search(line) for line in _lines(args)):
                return True
    return False


def test_every_sshd_reload_goes_through_sshd_service():
    from ansible.parsing.dataloader import DataLoader

    loader = DataLoader()
    files = sorted(PRODUCT.glob("*/roles/*/tasks/**/*.yml")) + sorted(
        PRODUCT.glob("*/roles/*/handlers/**/*.yml")) + sorted(PRODUCT.glob("*/playbooks/**/*.yml"))
    found = {(str(path.relative_to(PRODUCT)), str(task.get("name")))
             for path in files for task in _tasks(loader.load_from_file(str(path)))
             if _restarts_sshd(task)}
    assert found == set(EXEMPT), sorted(found ^ set(EXEMPT))
