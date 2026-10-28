"""The six base roles: argument specs, every template rendered from both fixtures'
inventory, and the traps that a static look at the collection can hold (design note
base-roles 6)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml

from fundament_model import inventory, load_site
from fundament_model.load_identity import SSH_KEY
from fundament_model.projected import PROJECTED
from fundament_model.rolespecs import collect

ROOT = Path(__file__).resolve().parents[2]
COLLECTION = ROOT / "collections" / "ansible_collections" / "fundament" / "core"
ROLES = ("base", "admin_keys", "fail2ban", "auditd", "unattended_updates", "disk_encryption")
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleAutomationKey fundament@controller"
FACTS = {
    "Debian": {"os_family": "Debian", "distribution": "Debian", "kernel": "6.1.0-10-amd64",
               "architecture": "x86_64"},
    "Ubuntu": {"os_family": "Debian", "distribution": "Ubuntu", "kernel": "6.8.0-45-generic",
               "architecture": "x86_64"},
    "RedHat": {"os_family": "RedHat", "distribution": "Rocky", "kernel": "5.14.0",
               "architecture": "x86_64"},
}


def _yaml(path: Path):
    return yaml.safe_load(path.read_text())


def _role(name: str) -> Path:
    return COLLECTION / "roles" / name


def _options(name: str) -> dict:
    return _yaml(_role(name) / "meta" / "argument_specs.yml")["argument_specs"]["main"]["options"]


@pytest.fixture(scope="module")
def sites():
    return {name: load_site(SITES / name) for name in ("example", "example-two")}


@pytest.fixture
def copy_example(tmp_path):
    import shutil

    shutil.copytree(SITES / "example", tmp_path / "example")
    return tmp_path / "example"


@pytest.fixture(scope="module")
def projected(sites):
    return {name: inventory(site) for name, site in sites.items()}


def _trusted(path: Path) -> dict:
    from ansible.parsing.dataloader import DataLoader

    return (DataLoader().load_from_file(str(path), trusted_as_template=True) or {}) \
        if path.is_file() else {}


def render(role: str, template: str, hostvars: dict, family: str = "Debian", **extra) -> str:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    # Role defaults and vars are trusted templates in a play; host vars are data.
    variables = {**(_trusted(_role(role) / "defaults" / "main.yml")), **hostvars,
                 **(_trusted(_role(role) / "vars" / "main.yml")),
                 "ansible_facts": FACTS[family], **extra}
    text = (_role(role) / "templates" / template).read_text()
    return Templar(loader=DataLoader(), variables=variables).template(trust_as_template(text))


def _tasks(role: str) -> list[tuple[Path, list]]:
    return [(p, _yaml(p) or []) for p in sorted((_role(role)).glob("*/*.yml"))
            if p.parent.name in ("tasks", "handlers")]


def _all_tasks(role: str):
    for path, tasks in _tasks(role):
        for task in tasks:
            yield path, task
            for inner in task.get("block", []) if isinstance(task, dict) else []:
                yield path, inner


# -- argument specs --------------------------------------------------------------------

@pytest.mark.parametrize("role", ROLES)
def test_every_option_is_declared_described_and_defaulted_as_the_defaults(role):
    options = _options(role)
    defaults = _yaml(_role(role) / "defaults" / "main.yml") or {}
    assert defaults == {k: v["default"] for k, v in options.items() if "default" in v}
    for name, spec in options.items():
        assert spec["description"], name
        assert ("default" in spec) != bool(spec.get("required")), name
        assert name not in PROJECTED and name.startswith(f"{role}_"), name


@pytest.mark.parametrize("role", ROLES)
def test_ansible_accepts_the_defaults_with_the_required_inputs(role):
    from ansible.module_utils.common.arg_spec import ArgumentSpecValidator

    options = _options(role)
    given = {**(_yaml(_role(role) / "defaults" / "main.yml") or {}),
             **{k: ("/opt/x" if v["type"] == "path" else "x") for k, v in options.items()
                if v.get("required")}}
    assert ArgumentSpecValidator(options).validate(given).error_messages == []


def test_the_passphrase_is_no_log_and_nothing_else_is_secret():
    for role in ROLES:
        for name, spec in _options(role).items():
            assert bool(spec.get("no_log")) == (name == "disk_encryption_passphrase"), name


def test_the_catalogue_builds_the_six_roles_and_the_kit_without_an_exception():
    from fundament_model.rolesurface import EXCEPTIONS

    roles = collect(ROOT / "collections")
    assert set(roles) == {f"fundament.core.{r}" for r in (*ROLES, "host_kit")}
    assert {key[0] for key in EXCEPTIONS} <= {
        "fundament.core.host_kit", "ansible_collections/fundament/core/playbooks/converge.yml"}
    assert roles["fundament.core.base"]["params"]["base_mirror_debian"]["type"] == "url"
    assert roles["fundament.core.disk_encryption"]["per_host"] == ["disk_encryption_force"]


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
                      "roles": [f"fundament.core.{r}" for r in ROLES]},
                     variable_manager=manager, loader=loader)
    assert [r.get_name() for r in play.get_roles()] == [f"fundament.core.{r}" for r in ROLES]
    loaded = {r.get_name(): r for r in play.get_roles()}
    for role in ROLES:
        for path, _ in _tasks(role):
            data = loader.load_from_file(str(path), trusted_as_template=True)
            assert load_list_of_blocks(data, play=play, role=loaded[f"fundament.core.{role}"],
                                       variable_manager=manager, loader=loader,
                                       use_handlers=path.parent.name == "handlers"), path


# -- rendering -------------------------------------------------------------------------

def test_the_sshd_drop_in_is_one_line(projected):
    for inv in projected.values():
        for host, hv in inv.hosts.items():
            if "admin_keys_home_fallback" not in hv:
                continue
            text = render("admin_keys", "admin-keys.conf.j2", hv)
            assert text.count("\n") == 1 and text.startswith(
                "AuthorizedKeysFile /etc/ssh/admin_keys/%u"), host
            assert text.endswith(" .ssh/authorized_keys\n") == hv["admin_keys_home_fallback"]
    desk = projected["example"].hosts["desk1"]
    assert render("admin_keys", "admin-keys.conf.j2", desk) == \
        "AuthorizedKeysFile /etc/ssh/admin_keys/%u\n"  # /home is a share there


def test_the_root_key_file_is_the_automation_key_then_the_root_persons(sites, tmp_path):
    import shutil

    shutil.copytree(SITES / "example", tmp_path / "example")
    (tmp_path / "example" / "public" / "site").mkdir(parents=True)
    (tmp_path / "example" / "public" / "site" / "automation-key.pub").write_text(KEY + "\n")
    hv = inventory(load_site(tmp_path / "example")).hosts["hv1"]
    text = render("admin_keys", "root.j2", hv)
    assert text.splitlines() == [
        KEY, "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyAlice alice@example.org"]
    assert "KeyBob" not in text  # disabled
    assert all(SSH_KEY.fullmatch(line) for line in text.splitlines())


def test_the_admin_keys_assert_uses_the_models_key_pattern():
    assert _yaml(_role("admin_keys") / "vars" / "main.yml")["admin_keys_line"] == \
        "^" + SSH_KEY.pattern + "\\Z"


def test_minus_e_2_only_with_the_class_switch():
    present = [{"path": "/etc/passwd", "perm": "wa", "key": "fundament-accounts"}]
    off = render("auditd", "fundament.rules.j2", {}, auditd_present=present)
    on = render("auditd", "fundament.rules.j2", {"auditd_immutable": True},
                auditd_present=present)
    assert "-e 2" not in off and on.splitlines()[-1] == "-e 2"
    assert off.splitlines()[1:4] == ["-D", "-b 8192",
                                     "-w /etc/passwd -p wa -k fundament-accounts"]


@pytest.mark.parametrize("family", ["Debian", "Ubuntu"])
def test_the_origins_are_security_only_and_clear_the_vendors_first(projected, family):
    hv = projected["example"].hosts["hv1"]
    text = render("unattended_updates", "52fundament-unattended-upgrades.j2", hv, family)
    lines = [ln for ln in text.splitlines() if not ln.startswith("//")]
    assert lines[0] == "#clear Unattended-Upgrade::Allowed-Origins;"
    assert lines[1] == "#clear Unattended-Upgrade::Origins-Pattern;"
    origins = re.findall(r'^\s+"(.+)";$', text, re.MULTILINE)
    assert origins and all("security" in o for o in origins)
    assert not any(v in text for v in ("pve", "proxmox", "-updates", "backports"))
    assert 'Automatic-Reboot "false"' in text


def test_the_empty_oncalendar_precedes_the_window(projected):
    for inv in projected.values():
        for hv in inv.hosts.values():
            if "unattended_updates_refresh" not in hv:
                continue
            for window in ("refresh", "install"):
                lines = render("unattended_updates", "timer.conf.j2", hv,
                               item={"name": "x.timer", "window": window}).splitlines()
                at = lines.index("OnCalendar=")
                assert lines[at + 1] == f"OnCalendar={hv[f'unattended_updates_{window}']}"
                assert lines[at + 2] == f"RandomizedDelaySec={hv['unattended_updates_jitter']}"


def test_the_restart_pass_unit_and_its_settings(projected):
    hv = projected["example"].hosts["hv1"]
    unit = render("unattended_updates", "fundament-restart-pass.service.j2", hv)
    assert "ExecStopPost" not in unit
    assert "After=apt-daily-upgrade.service" in unit
    assert "ExecStart=/opt/fundament/current/venv/bin/fundament-restart-pass --settings " \
           "/etc/fundament/restart-pass.json" in unit
    assert "TimeoutStartSec=360" in unit  # the stack bound plus 60
    settings = json.loads(render("unattended_updates", "restart-pass.json.j2", hv))
    assert settings["source"] == "needrestart" and "dbus*" in settings["exclude"]
    rhel = json.loads(render("unattended_updates", "restart-pass.json.j2", hv, "RedHat"))
    assert rhel["source"] == "needs-restarting"
    wants = render("unattended_updates", "updater-wants.conf.j2", hv)
    assert "Wants=fundament-restart-pass.service" in wants and "ExecStopPost" not in wants


def test_jail_local_carries_the_ignore_list_and_nftables(projected):
    hv = projected["example"].hosts["hv1"]
    text = render("fail2ban", "jail.local.j2", hv)
    assert "ignoreip = 127.0.0.1/8 ::1 192.0.2.0/26 198.51.100.128/26 2001:db8:0:10::/64 " \
           "2001:db8:0:40::/64" in text
    assert "banaction = nftables-multiport" in text
    assert "banaction_allports = nftables-allports" in text
    assert "[sshd]\nenabled = true\nbackend = systemd" in text


def test_chrony_servers_allow_on_a_provider_only_and_makestep(projected):
    hv = projected["example"].hosts["hv1"]
    text = render("base", "chrony.conf.j2", hv)
    assert [ln for ln in text.splitlines() if ln.startswith("server ")] == [
        f"server {a} iburst prefer" for a in hv["base_time_servers"]]
    assert "allow" not in text and text.splitlines()[-1] == "makestep 3 -1"
    provider = projected["example-two"].hosts["hv1"]
    text = render("base", "chrony.conf.j2", provider)
    assert "allow 198.51.100.0/26" in text and "allow 2001:db8:1:10::/64" in text


def test_identity_templates_carry_the_fqdn_zone_locale_and_cap(projected):
    desk = projected["example"].hosts["desk1"]
    assert render("base", "hostname.j2", desk) == "desk1.office.example.org\n"
    assert render("base", "locale.j2", desk).splitlines()[-1] == "LANG=en_US.UTF-8"
    assert render("base", "timezone.j2", desk) == "Etc/UTC\n"
    assert "SystemMaxUse=8G" in render("base", "journald.conf.j2",
                                       projected["example"].hosts["hv1"])


def test_the_hosts_line_has_the_fqdn_first(projected):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "identity.yml"),
                                        trusted_as_template=True)
    loopback = next(t for t in tasks if t["name"] == "Map the names to 127.0.1.1")
    node = next(t for t in tasks if t["name"] == "Map the names to the model's address of the host")
    desk = projected["example"].hosts["desk1"]
    line = Templar(loader=DataLoader(), variables=desk).template(
        loopback["ansible.builtin.lineinfile"]["line"])
    assert line == "127.0.1.1 desk1.office.example.org desk1"
    hv = projected["example"].hosts["hv1"]
    assert hv["base_hosts_loopback"] is False  # D2: the node maps its address
    line = Templar(loader=DataLoader(), variables=hv).template(
        node["ansible.builtin.lineinfile"]["line"])
    assert line == "192.0.2.10 hv1.admin.example.org hv1"
    nameless = Templar(loader=DataLoader(), variables={**desk, "base_fqdn": ""}).template(
        loopback["ansible.builtin.lineinfile"]["line"])
    assert nameless == "127.0.1.1 desk1"


def _consoles(consoles: list[str]) -> dict:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "machine.yml"),
                                        trusted_as_template=True)
    hv = {"base_consoles": consoles, **_yaml(_role("base") / "vars" / "main.yml")}
    for task in tasks[:2]:
        templar = Templar(loader=DataLoader(), variables=hv)
        for key, value in task["ansible.builtin.set_fact"].items():
            hv[key] = templar.template(value)
    grub = next(t for t in tasks if t["name"].startswith("Write the GRUB serial"))
    for item in grub["loop"]:
        hv[item["key"]] = Templar(loader=DataLoader(), variables=hv).template(item["value"])
    return hv


@pytest.mark.parametrize("consoles, serial, cmdline", [
    (["ttyS1", "tty0"], ["ttyS1"], "console=ttyS1,115200n8 console=tty0"),
    (["ttyS0,57600"], ["ttyS0"], "console=tty0 console=ttyS0,57600n8"),
    (["tty0", "ttyAMA0,115200n8"], ["ttyAMA0"], "console=tty0 console=ttyAMA0,115200n8"),
])
def test_the_kernel_consoles_keep_the_rows_order_after_tty0(consoles, serial, cmdline):
    hv = _consoles(consoles)
    assert hv["base_serial_names"] == serial
    assert hv["GRUB_CMDLINE_LINUX"] == cmdline  # the last is /dev/console
    assert "quiet" not in hv["GRUB_CMDLINE_LINUX"]


def test_the_serial_getty_pins_the_speed(projected):
    hv = _consoles(projected["example"].hosts["hv1"]["base_consoles"])
    assert hv["GRUB_SERIAL_COMMAND"] == \
        "serial --speed=115200 --unit=1 --word=8 --parity=no --stop=1"
    getty = render("base", "serial-getty.conf.j2", hv, item=["ttyS1", "115200"])
    assert "--keep-baud 115200 %I $TERM" in getty


def test_the_unseal_unit_runs_the_kit_program_with_the_one_pin(projected):
    desk = projected["example"].hosts["desk1"]
    unit = render("disk_encryption", "fundament-disk-unseal.service.j2", desk)
    assert ("ExecStart=/opt/fundament/current/venv/bin/fundament-disk-unseal --report "
            "/run/fundament/disk-unseal.json --metric /var/lib/node_exporter/textfile/"
            "fundament_disk_unseal.prom --pcr-bank sha256 --pcr-ids 0,2,7") in unit


# -- static traps ----------------------------------------------------------------------

def _code(path: Path) -> str:
    """A file without its comment lines: the traps are about what runs, not what is said."""
    return "\n".join(ln for ln in path.read_text(errors="replace").splitlines()
                     if not ln.lstrip().startswith(("#", "//")))


def _names(role: str, file: str) -> list[str]:
    return [t["name"] for t in _yaml(_role(role) / "tasks" / file)]


def test_the_needrestart_policy_precedes_the_first_package_task():
    tasks = _yaml(_role("base") / "tasks" / "packages.yml")
    first_package = next(i for i, t in enumerate(tasks)
                         if {"ansible.builtin.apt", "ansible.builtin.package"} & set(t))
    policy = next(i for i, t in enumerate(tasks) if "needrestart" in t["name"]
                  and "ansible.builtin.copy" in t)
    assert policy < first_package
    main = _names("base", "main.yml")
    assert main.index("Package prerequisites") < main.index("Time")


def test_the_drop_in_is_written_before_the_superseded_names_are_removed():
    names = _names("admin_keys", "main.yml")
    assert names.index("Write root's key file") < names.index(
        "Name the key source in the first sshd drop-in") < names.index(
        "Remove superseded key source drop-ins")
    handlers = _yaml(_role("admin_keys") / "handlers" / "main.yml")
    assert handlers[0]["ansible.builtin.command"]["argv"] == ["/usr/sbin/sshd", "-t"]
    assert handlers[1]["ansible.builtin.systemd_service"]["state"] == "reloaded"


def test_no_hostnamectl_no_reboot_and_no_execstoppost_in_the_collection():
    for path in sorted(COLLECTION.rglob("*")):
        if not path.is_file() or "wheels" in path.parts or path.suffix in (".pyc", ".lock"):
            continue
        code = _code(path)
        assert "hostnamectl" not in code, path
        assert "ansible.builtin.reboot" not in code and "reboot:" not in code, path
        assert "ExecStopPost" not in code, path
        assert "ufw" not in code, path


def test_every_task_naming_the_passphrase_has_no_log_and_stdin():
    seen = 0
    for role in ROLES:
        for path, task in _all_tasks(role):
            if "disk_encryption_passphrase" in json.dumps(task):
                seen += 1
                assert task.get("no_log") is True, (path, task.get("name"))
                command = task["ansible.builtin.command"]
                assert command["stdin"] == "{{ disk_encryption_passphrase }}"
                assert command["stdin_add_newline"] is False
                assert "disk_encryption_passphrase" not in json.dumps(command["argv"])
                assert "-k" in command["argv"] or "--key-file=-" in command["argv"]
    assert seen == 2  # the probe and the bind, nothing else


def test_clevis_luks_pass_only_in_the_program_and_never_unlock():
    for role in ROLES:
        for path in (_role(role)).rglob("*"):
            if path.is_file():
                text = _code(path)
                assert "unlock" not in text, path
                assert not re.search(r"luks,?\s*pass\b|'pass'", text), path
    program = (ROOT / "python" / "host" / "src" / "fundament_host" / "disks.py").read_text()
    assert '"clevis", "luks", "pass"' in program and "unlock" not in program


def test_the_force_path_binds_before_it_unbinds():
    main = _names("disk_encryption", "main.yml")
    assert main.index("Bind a tpm2 slot") < main.index(
        "Unbind what no longer unseals, or every old slot on a rebind")
    bind = _names("disk_encryption", "bind.yml")
    assert bind.index("Probe the passphrase opens a keyslot") < bind.index(
        "Bind a tpm2 slot with the product's PCR pin") < bind.index(
        "Refuse a new slot that does not unseal")
    unbind = _names("disk_encryption", "unbind.yml")
    assert unbind.index("Refuse to unbind without a slot that unseals") < unbind.index(
        "Unbind the old tpm2 slots")


def test_the_pcr_literal_sits_in_one_place():
    hits = [p for p in COLLECTION.rglob("*") if p.is_file() and "0,2,7" in p.read_text(
        errors="replace")]
    assert hits == [_role("disk_encryption") / "vars" / "main.yml"]
    assert "sha256" in (_role("disk_encryption") / "vars" / "main.yml").read_text()


def test_postfix_is_never_purged():
    assert "postfix" not in _yaml(_role("base") / "vars" / "main.yml")["base_remove_ubuntu"]
    pairs = _yaml(_role("base") / "vars" / "main.yml")["base_remove_ubuntu"]
    assert {"apport", "whoopsie", "whoopsie-preferences"} <= set(pairs)


def test_the_ban_action_is_an_enum_of_nftables():
    spec = _options("fail2ban")["fail2ban_banaction"]
    assert spec["choices"] == ["nftables"] and spec["default"] == "nftables"


def test_no_role_has_a_meta_dependency_or_a_reboot_handler():
    for role in ROLES:
        assert _yaml(_role(role) / "meta" / "main.yml")["dependencies"] == []
        handlers = _role(role) / "handlers" / "main.yml"
        if handlers.is_file():
            assert "reboot" not in _code(handlers)


GUARDS = {"base": "main.yml", "fail2ban": "main.yml", "unattended_updates": "main.yml",
          "disk_encryption": "main.yml"}
BAD = {"base": {"base_journal_cap": "8G\nSystemMaxFiles=1"},
       "fail2ban": {"fail2ban_ignore": ["192.0.2.0/24 0.0.0.0/0"]},
       "unattended_updates": {"unattended_updates_stack_command": ["ipactl", "restart"],
                              "unattended_updates_stack_patterns": ["ipa*"]},
       "disk_encryption": {"disk_encryption_kit_prefix": "/opt/../tmp"}}


def _guard_holds(role: str, variables: dict) -> bool:
    import warnings

    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role(role) / "tasks" / GUARDS[role]),
                                        trusted_as_template=True)
    guard = next(t for t in tasks if t["name"] == "Refuse inputs the role cannot honour")
    merged = {**(_yaml(_role(role) / "defaults" / "main.yml") or {}),
              **(_yaml(_role(role) / "vars" / "main.yml") or {}), **variables,
              "ansible_facts": FACTS["Debian"]}
    templar = Templar(loader=DataLoader(), variables=merged)
    merged.update({k: templar.template(v) for k, v in (guard.get("vars") or {}).items()})
    templar = Templar(loader=DataLoader(), variables=merged)
    with warnings.catch_warnings():
        warnings.simplefilter("error")  # an invalid escape in a literal is a defect
        return all(templar.evaluate_conditional(c) for c in guard["ansible.builtin.assert"]["that"])


@pytest.mark.parametrize("role", sorted(GUARDS))
def test_each_guard_passes_the_fixtures_and_refuses_a_bad_value(projected, role):
    hosts = [hv for inv in projected.values() for hv in inv.hosts.values()
             if any(k.startswith(f"{role}_") for k in hv)]
    assert hosts
    for hv in hosts:
        assert _guard_holds(role, hv), (role, hv.get("fundament_host"))
    assert not _guard_holds(role, {**hosts[0], **BAD[role]})


def test_the_converge_playbook_and_the_six_roles_pass_the_syntax_check(tmp_path, can_bind):
    """Live: ansible-playbook itself. Joins the runner's skipped tests."""
    import os
    import subprocess
    import sys

    if not can_bind:
        pytest.skip("ansible-playbook's RPC manager binds a local port, which this sandbox "
                    "refuses (can_bind); run unsandboxed: make test")
    play = tmp_path / "roles.yml"
    play.write_text(yaml.safe_dump([{"hosts": "all", "gather_facts": False,
                                     "roles": [f"fundament.core.{r}" for r in ROLES]}]))
    env = {**os.environ, "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections")}
    playbook = Path(sys.executable).parent / "ansible-playbook"
    for target in (COLLECTION / "playbooks" / "converge.yml", play):
        done = subprocess.run([str(playbook), "--syntax-check", "-i", "localhost,", str(target)],
                              capture_output=True, text=True, env=env, cwd=ROOT, check=False)
        assert done.returncode == 0, done.stdout + done.stderr


# -- decision 51 -----------------------------------------------------------------------

INSECURE = ["[trusted=yes]", "Trusted: yes", "[allow-insecure=yes]", "Allow-Insecure: yes",
            "[allow-weak=yes]", "Allow-Weak: yes", "[allow-downgrade-to-insecure=yes]",
            "Allow-Downgrade-To-Insecure: yes", 'Acquire::AllowInsecureRepositories "true";',
            "allow_unauthenticated: true"]


def _sources(hv: dict, distribution: str, arch: str = "x86_64", **extra) -> str:
    facts = {**FACTS[distribution], "distribution_release": "noble" if distribution ==
             "Ubuntu" else "bookworm", "architecture": arch}
    hv = {**hv, "base_mirror_debian": "http://mirror.example.org/archive", **extra}
    base = {**(_yaml(_role("base") / "defaults" / "main.yml")), **hv}
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "packages.yml"),
                                        trusted_as_template=True)
    pick = next(t for t in tasks if t["name"] == "Name the mirror's components and pockets")
    variables = {**base, **(_yaml(_role("base") / "vars" / "main.yml")),
                 "ansible_facts": facts}
    for key, value in pick["ansible.builtin.set_fact"].items():
        variables[key] = Templar(loader=DataLoader(), variables=variables).template(value)
    keep = next(t for t in tasks if t["name"] == "Keep the pockets the host used")
    variables["base_vendor"] = {"pockets": extra.get("seen", []),
                                "deb_src": extra.get("deb_src", False)}
    for key, value in keep["ansible.builtin.set_fact"].items():
        variables[key] = Templar(loader=DataLoader(), variables=variables).template(value)
    return render("base", "fundament.sources.j2", variables, distribution if distribution !=
                  "Ubuntu" else "Ubuntu", ansible_facts=facts)


def test_the_mirror_source_is_signed_by_the_distributions_keyring(projected):
    from fundament_model.rolesurface import apt_hits

    hv = projected["example"].hosts["hv1"]
    stanzas = _sources(hv, "Debian").split("\n\n")
    assert "URIs: http://mirror.example.org/archive" in stanzas[0]
    assert "Suites: bookworm bookworm-updates\n" in stanzas[0]
    assert "Components: main contrib non-free non-free-firmware" in stanzas[0]
    assert all("Signed-By: /usr/share/keyrings/debian-archive-keyring.gpg" in st
               for st in stanzas)
    assert "Suites: bookworm-security" in stanzas[1]
    assert not any(apt_hits(st) for st in stanzas)


def test_l2_ubuntu_keeps_its_components_pockets_and_ports_security(projected):
    hv = projected["example"].hosts["hv1"]
    text = _sources(hv, "Ubuntu")
    assert "Suites: noble noble-updates noble-backports\n" in text
    assert "Components: main restricted universe multiverse" in text
    assert "URIs: http://security.ubuntu.com/ubuntu" in text
    arm = _sources(hv, "Ubuntu", "aarch64")
    assert "URIs: http://ports.ubuntu.com/ubuntu-ports\nSuites: noble-security" in arm


def test_o2_n3_seen_pockets_and_deb_src_reach_the_rendered_file(projected):
    hv = projected["example"].hosts["hv1"]
    text = _sources(hv, "Debian", seen=["release", "backports", "security"], deb_src=True)
    assert text.count("Types: deb deb-src\n") == 2
    assert "Suites: bookworm bookworm-updates bookworm-backports\n" in text
    assert _sources(hv, "Debian").count("Types: deb\n") == 2


def test_l2_a_site_class_narrows_components_and_adds_backports(projected):
    hv = projected["example"].hosts["hv1"]
    text = _sources(hv, "Debian", base_apt_components_debian=["main"],
                    base_apt_pockets_debian=["release", "updates", "backports"])
    assert "Suites: bookworm bookworm-updates bookworm-backports\n" in text
    assert "Components: main\n" in text


@pytest.mark.parametrize("option", INSECURE)
def test_each_insecure_apt_option_is_a_surface_hit(tmp_path, option):
    from fundament_model.rolesurface import surface_problems

    role = tmp_path / "ansible_collections" / "x" / "y" / "roles" / "demo"
    (role / "templates").mkdir(parents=True)
    (role / "files").mkdir()
    (role / "tasks").mkdir()
    (role / "templates" / "src.j2").write_text(f"deb {option} http://example.org/x stable main\n")
    (role / "files" / "apt.conf").write_text(option + "\n")
    (role / "tasks" / "main.yml").write_text(yaml.safe_dump([{
        "name": "t", "ansible.builtin.copy": {"src": "apt.conf", "dest": option}}]))
    problems = surface_problems(tmp_path, role, "x.y.demo")
    assert sum(": apt-insecure:" in p for p in problems) >= 3, problems


@pytest.mark.parametrize("option", ["[trusted=yes]", "[allow-insecure=yes]", "[allow-weak=yes]",
                                    "[allow-downgrade-to-insecure=yes]"])
def test_the_guard_refuses_an_apt_option_riding_the_mirror(projected, option):
    hv = projected["example"].hosts["hv1"]
    assert _guard_holds("base", {**hv, "base_mirror_debian": "http://mirror.example.org/debian"})
    for value in (f"{option} http://mirror.example.org/debian",
                  f"http://mirror.example.org/debian {option}",
                  f"http://mirror.example.org/debian/{option}"):
        assert not _guard_holds("base", {**hv, "base_mirror_debian": value}), value


def test_the_guard_refuses_a_hosts_line_without_the_models_address(projected):
    hv = projected["example-two"].hosts["hv1"]
    assert hv["base_hosts_loopback"] is False and hv["base_hosts_address"]
    assert _guard_holds("base", hv)
    stripped = {k: v for k, v in hv.items() if k != "base_hosts_address"}
    assert not _guard_holds("base", stripped)  # the default "" never falls back to 127.0.1.1


def test_d5_the_preflight_refuses_a_target_without_the_automation_key():
    from fundament_cli.converge import preflight
    from fundament_model.secret_slots import run_slots

    site = load_site(SITES / "example")
    inv = inventory(site)
    run = {"site_dir": str(SITES / "example"), "checkout": str(SITES / "example"),
           "targets": ["hv1"], "hub_only": [], "tiers": {"hypervisor": ["hv1"]},
           "slots": list(run_slots(site, ["hv1"]))}
    found = preflight.check(site, inv, ["hv1"], run, site_dirs={str(SITES / "example")},
                            host_tiers={"hv1": "hypervisor"}, snapshot=None, checkouts=[])
    assert any("public/site/automation-key.pub is missing" in r and "decision 51" in r
               for r in found.refusals)


# -- decision 52: the passphrase tasks depend on pipelining -----------------------------

PIPELINING = ("ansible_pipelining", "ansible_ssh_pipelining")


@pytest.mark.parametrize("key", PIPELINING)
@pytest.mark.parametrize("value", [False, True, "false", 0])
def test_no_host_variable_switches_pipelining(key, value):
    """The plugin's backstop: neither name reaches Ansible as a host variable, whatever its
    value, recorded lookups or not."""
    from ansible.errors import AnsibleParserError
    from collection_loader import init_collections

    from fundament_model.inventory import Inventory

    init_collections()
    from ansible_collections.fundament.core.plugins.inventory.site import host_variables

    inv = Inventory(hosts={"h1": {key: value}}, groups={}, all_vars={}, unreachable={})
    with pytest.raises(AnsibleParserError, match="writes no such connection variable"):
        list(host_variables(inv))


def test_the_projection_writes_pipelining_exactly_true_and_nowhere_per_host(projected):
    for inv in projected.values():
        assert inv.all_vars["ansible_ssh_pipelining"] is True
        assert "ansible_pipelining" not in inv.all_vars
        for hv in inv.hosts.values():
            assert not set(PIPELINING) & set(hv)
    from fundament_model.projected import PROJECTED

    assert "ansible_ssh_pipelining" in PROJECTED


@pytest.mark.parametrize("key", PIPELINING)
@pytest.mark.parametrize("rel, old, new", [
    ("catalogue/profiles.yml", "  workstation: {params: {example.site.journal.journal_cap: 2G}}",
     "  workstation: {params: {example.site.journal.journal_cap: 2G, fundament.core.base.KEY: "
     "false}}"),
    ("hosts/desk1.yml", "params:\n", "params:\n  fundament.core.base.KEY: false\n"),
    ("catalogue/hardware/generic-desktop.yml", "modules: [example-nic-oot]\n",
     "modules: [example-nic-oot]\nparams: {fundament.core.base.KEY: false}\n"),
])
def test_no_role_option_or_site_value_is_named_like_pipelining(key, copy_example, rel, old,
                                                                new):
    from fundament_model import ModelError
    from fundament_model.rolespecs import option_problem

    assert option_problem("x.y.demo", key) is not None  # no role can declare it
    path = copy_example / rel
    assert old in path.read_text()
    path.write_text(path.read_text().replace(old, new.replace("KEY", key)))
    with pytest.raises(ModelError, match=f"declares no option {key}"):
        load_site(copy_example)


@pytest.mark.parametrize("key", PIPELINING)
@pytest.mark.parametrize("form", ["set_fact", "vars", "defaults"])
def test_no_role_code_switches_pipelining(tmp_path, key, form):
    from fundament_model.rolesurface import surface_problems

    role = tmp_path / "ansible_collections" / "x" / "y" / "roles" / "demo"
    (role / "tasks").mkdir(parents=True)
    task = {"name": "t", "ansible.builtin.debug": {"msg": "hi"}}
    if form == "set_fact":
        task = {"name": "t", "ansible.builtin.set_fact": {key: False}}
    elif form == "vars":
        task["vars"] = {key: False}
    else:
        (role / "defaults").mkdir()
        (role / "defaults" / "main.yml").write_text(f"{key}: false\n")
    (role / "tasks" / "main.yml").write_text(yaml.safe_dump([task]))
    assert any(": connection: " in p for p in surface_problems(tmp_path, role, "x.y.demo"))


def test_the_runner_configures_pipelining():
    source = (ROOT / "python" / "cli" / "src" / "fundament_cli" / "converge"
              / "ansible_cfg.py").read_text()
    assert '("connection", "pipelining", "True",' in source


def test_the_passphrase_tasks_refuse_to_run_without_pipelining():
    import warnings

    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("disk_encryption") / "tasks" / "bind.yml"),
                                        trusted_as_template=True)
    names = [t["name"] for t in tasks]
    guard = names.index("Refuse to pass the passphrase without pipelining")
    assert guard < names.index("Probe the passphrase opens a keyslot")
    that = tasks[guard]["ansible.builtin.assert"]["that"]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        for value, holds in ((True, True), (False, False), ("true", False), (None, False)):
            variables = {} if value is None else {"ansible_ssh_pipelining": value}
            got = Templar(loader=DataLoader(), variables=variables).evaluate_conditional(that)
            assert got is holds, value


def test_base_empties_only_the_distributions_own_source_files():
    """Decision 52 and review L2/N2: the apt_sources module touches the distribution's
    two files only, entry by entry (its own tests: test_apt_sources.py); no other task
    writes an apt source file."""
    sources = _yaml(_role("base") / "vars" / "main.yml")["base_apt_sources"]
    assert {(d["vendor_list"], d["vendor_sources"]) for d in sources.values()} == {
        ("/etc/apt/sources.list", "/etc/apt/sources.list.d/debian.sources"),
        ("/etc/apt/sources.list", "/etc/apt/sources.list.d/ubuntu.sources")}
    tasks = _yaml(_role("base") / "tasks" / "packages.yml")
    convert = next(t for t in tasks if t["name"] == "Convert the distribution's own entries")
    args = convert["fundament.core.apt_sources"]
    assert args["state"] == "convert"
    assert args["list_files"] == [
        "{{ base_apt_sources[ansible_facts['distribution']].vendor_list }}"]
    assert args["deb822_files"] == [
        "{{ base_apt_sources[ansible_facts['distribution']].vendor_sources }}"]
    written = [t[m].get("dest") or t[m].get("path") for t in tasks
               for m in ("ansible.builtin.copy", "ansible.builtin.file",
                         "ansible.builtin.template", "ansible.builtin.lineinfile") if m in t]
    assert [w for w in written if "apt" in w or "sources" in w] == ["{{ base_apt_sources_file }}"]


def _run_module(module: str, args: dict) -> dict:
    import json
    import subprocess
    import sys
    import tempfile

    with tempfile.NamedTemporaryFile("w", suffix=".json", dir=ROOT / ".cache",
                                     delete=False) as handle:
        json.dump({"ANSIBLE_MODULE_ARGS": args}, handle)
    try:
        done = subprocess.run([sys.executable, "-m", f"ansible.modules.{module}", handle.name],
                              text=True, capture_output=True, check=False)
    finally:
        Path(handle.name).unlink()
    assert done.stdout, done.stderr
    return json.loads(done.stdout)


def test_m1_a_node_ends_with_only_the_model_address_line(projected, tmp_path):
    """The hosts tasks in order on a Debian-installer hosts file of a cluster node."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    hosts = tmp_path / "hosts"
    hosts.write_text("127.0.0.1\tlocalhost\n127.0.1.1\thv1.admin.example.net\thv1\n"
                     "::1\tlocalhost ip6-localhost\n")
    hv = projected["example-two"].hosts["hv1"]
    assert hv["base_hosts_loopback"] is False
    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "identity.yml"),
                                        trusted_as_template=True)
    for task in tasks:
        args = task.get("ansible.builtin.lineinfile")
        if not args or "/etc/hosts" not in str(args.get("path")):
            continue
        templar = Templar(loader=DataLoader(), variables=hv)
        when = task.get("when")
        if when is not None and not templar.evaluate_conditional(when):
            continue
        rendered = {k: templar.template(v) for k, v in args.items()
                    if k not in ("owner", "group", "mode")}
        result = _run_module("lineinfile", {**rendered, "path": str(hosts)})
        assert not result.get("failed"), result
    text = hosts.read_text()
    assert "127.0.1.1" not in text
    assert [ln for ln in text.splitlines() if "hv1" in ln] == [
        f"{hv['base_hosts_address']} hv1.admin.example.net hv1"]


@pytest.mark.parametrize("stdout, fallback, holds", [
    ("port 22\nauthorizedkeysfile /etc/ssh/admin_keys/%u .ssh/authorized_keys\n", True, True),
    ("authorizedkeysfile /etc/ssh/admin_keys/%u\n", False, True),
    ("authorizedkeysfile .ssh/authorized_keys\n", False, False),
    ("authorizedkeysfile /etc/ssh/admin_keys/%u\n", True, False),
    ("port 22\n", False, False),
])
def test_l5_the_effective_key_source_parse(stdout, fallback, holds):
    import warnings

    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("admin_keys") / "tasks" / "main.yml"),
                                        trusted_as_template=True)
    guard = next(t for t in tasks if t["name"] == "Refuse a key source another drop-in wins")
    variables = {**_trusted(_role("admin_keys") / "vars" / "main.yml"),
                 "admin_keys_home_fallback": fallback,
                 "admin_keys_effective": {"results": [{"stdout": stdout}]}}
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        got = Templar(loader=DataLoader(), variables=variables).evaluate_conditional(
            guard["ansible.builtin.assert"]["that"])
    assert got is holds
    names = [t["name"] for t in tasks]
    assert names.index("Name the key source in the first sshd drop-in") < names.index(
        "Read the effective key source")


@pytest.mark.parametrize("stat, target, holds", [
    ({"exists": True, "isreg": True, "islnk": False}, None, True),
    ({"exists": True, "isreg": False, "islnk": True,
      "lnk_source": "/usr/share/zoneinfo/Etc/UTC"}, {"isreg": True}, True),
    ({"exists": True, "isreg": False, "islnk": True, "lnk_source": "/etc/passwd"},
     {"isreg": True}, False),
    ({"exists": False}, None, False),
])
def test_a_zone_link_resolves_only_inside_zoneinfo(stat, target, holds):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "identity.yml"),
                                        trusted_as_template=True)
    guard = next(t for t in tasks if t["name"] == "Refuse a time zone the host does not ship")
    variables = {"base_zone": {"stat": stat}}
    if target is not None:
        variables["base_zone_target"] = {"stat": target}
    got = Templar(loader=DataLoader(), variables=variables).evaluate_conditional(
        guard["ansible.builtin.assert"]["that"])
    assert got is holds


@pytest.mark.parametrize("source, holds", [
    ("/usr/share/keyrings/debian-archive-bookworm.pgp", True), ("/tmp/evil.gpg", False),
    ("/usr/share/keyringsx/k.gpg", False)])
def test_a_keyring_link_resolves_only_inside_the_keyring_dir(source, holds):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "packages.yml"),
                                        trusted_as_template=True)
    guard = next(t for t in tasks if t["name"] == "Refuse a mirror whose keyring is missing")
    variables = {**(_yaml(_role("base") / "vars" / "main.yml")),
                 "base_keyring": {"stat": {"exists": True, "isreg": False, "islnk": True,
                                           "lnk_source": source}},
                 "base_keyring_target": {"stat": {"isreg": True}}}
    got = Templar(loader=DataLoader(), variables=variables).evaluate_conditional(
        guard["ansible.builtin.assert"]["that"])
    assert got is holds


def test_the_kernel_hold_finds_every_installed_meta_without_a_release_literal():
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(
        str(_role("unattended_updates") / "tasks" / "kernel_hold.yml"), trusted_as_template=True)
    hold = next(t for t in tasks if t["name"].startswith("Hold or release"))
    installed = {n: [] for n in ("linux-generic-hwe-22.04", "linux-image-generic-hwe-22.04",
                                 "linux-generic", "linux-image-6.8.0-45-generic",
                                 "linux-generic-hwe-24.04-edge-x", "proxmox-default-kernel")}
    variables = {**(_yaml(_role("unattended_updates") / "vars" / "main.yml")),
                 "ansible_facts": {**FACTS["Ubuntu"], "packages": installed}}
    got = Templar(loader=DataLoader(), variables=variables).template(hold["loop"])
    assert got == ["linux-generic", "linux-generic-hwe-22.04", "linux-image-generic-hwe-22.04"]
    assert "24.04" not in (_role("unattended_updates") / "vars" / "main.yml").read_text()


# -- review M2: every spelling that turns a check off --------------------------------------

M2_SPELLINGS = ["--force-yes", 'APT::Get::force-yes "true";',
                'Acquire::Check-Valid-Until "false";', "[check-valid-until=no]",
                "Check-Valid-Until: no"]


def _demo_role(tmp_path: Path) -> Path:
    role = tmp_path / "ansible_collections" / "x" / "y" / "roles" / "demo"
    for sub in ("tasks", "templates", "files"):
        (role / sub).mkdir(parents=True, exist_ok=True)
    return role


@pytest.mark.parametrize("spelling", M2_SPELLINGS)
@pytest.mark.parametrize("where", ["yaml", "template", "file"])
def test_m2_each_spelling_is_an_apt_insecure_hit(tmp_path, spelling, where):
    from fundament_model.rolesurface import surface_problems

    role = _demo_role(tmp_path)
    task = {"name": "t", "ansible.builtin.debug": {"msg": "hi"}}
    if where == "yaml":
        task = {"name": "t", "ansible.builtin.command": {"argv": ["apt-get", spelling]}}
    elif where == "template":
        (role / "templates" / "x.j2").write_text(spelling + "\n")
    else:
        (role / "files" / "99x").write_text(spelling + "\n")
    (role / "tasks" / "main.yml").write_text(yaml.safe_dump([task]))
    problems = surface_problems(tmp_path, role, "x.y.demo")
    assert any(": apt-insecure:" in p for p in problems), problems


@pytest.mark.parametrize("module", ["apt", "ansible.builtin.apt", "ansible.legacy.apt"])
@pytest.mark.parametrize("value, hit", [(True, True), ("yes", True), (False, False)])
def test_m2_the_apt_modules_force_is_a_hit_and_other_modules_force_is_not(tmp_path, module,
                                                                          value, hit):
    from fundament_model.rolesurface import surface_problems

    role = _demo_role(tmp_path)
    (role / "tasks" / "main.yml").write_text(yaml.safe_dump([
        {"name": "t", module: {"name": "curl", "force": value}},
        {"name": "f", "ansible.builtin.file": {"path": "/x", "state": "link", "src": "/y",
                                                "force": True}}]))
    problems = [p for p in surface_problems(tmp_path, role, "x.y.demo") if "apt-insecure" in p]
    assert bool(problems) is hit and all("'t'" in p for p in problems)


def test_m2_the_product_carries_none():
    from fundament_model.rolespecs import collect

    collect(ROOT / "collections")  # raises on any hit
