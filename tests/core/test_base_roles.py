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
COLLECTION = ROOT / "collections" / "ansible_collections" / "fundament" / "linux"
CORE = ROOT / "collections" / "ansible_collections" / "fundament" / "core"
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
    assert set(roles) == {f"fundament.linux.{r}" for r in (
        *ROLES, "host_kit", "identity_client", "login_gate", "ticket_sync", "ca_trust",
        "site_role")}
    assert {key[0] for key in EXCEPTIONS} <= {
        "fundament.linux.host_kit", "ansible_collections/fundament/core/playbooks/converge.yml"}
    assert roles["fundament.linux.base"]["params"]["base_mirror_debian"]["type"] == "url"
    assert roles["fundament.linux.disk_encryption"]["per_host"] == ["disk_encryption_force"]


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
                      "roles": [f"fundament.linux.{r}" for r in ROLES]},
                     variable_manager=manager, loader=loader)
    assert [r.get_name() for r in play.get_roles()] == [f"fundament.linux.{r}" for r in ROLES]
    loaded = {r.get_name(): r for r in play.get_roles()}
    for role in ROLES:
        for path, _ in _tasks(role):
            data = loader.load_from_file(str(path), trusted_as_template=True)
            assert load_list_of_blocks(data, play=play, role=loaded[f"fundament.linux.{role}"],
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


def test_a_distribution_without_origins_is_refused_unless_named(projected):
    """Decision 68: another distribution's origins match nothing, a host that looks patched
    and is not."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    [guard] = [t for t in _trusted(_role("unattended_updates") / "tasks" / "main.yml")
               if t["name"] == "Refuse a distribution without security origins"]
    table = _trusted(_role("unattended_updates") / "vars" / "main.yml")

    def holds(distribution: str, origins: list) -> bool:
        templar = Templar(loader=DataLoader(), variables={
            **table, "unattended_updates_origins": origins,
            "ansible_facts": {"distribution": distribution}})
        return all(templar.evaluate_conditional(c)
                   for c in guard["ansible.builtin.assert"]["that"])

    assert holds("Ubuntu", []) and holds("Debian", [])
    assert not holds("Sundial Linux", [])
    assert holds("Sundial Linux", ["origin=Sundial,archive=security"])
    hv = {**projected["example"].hosts["hv1"], "unattended_updates_origins": ["origin=X"]}
    assert '"origin=X";' in render("unattended_updates", "52fundament-unattended-upgrades.j2", hv)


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
          "disk_encryption": "main.yml", "auditd": "main.yml", "host_kit": "main.yml"}
BAD = {"base": {"base_journal_cap": "8G\nSystemMaxFiles=1"},
       "fail2ban": {"fail2ban_ignore": ["192.0.2.0/24 0.0.0.0/0"]},
       "unattended_updates": {"unattended_updates_stack_command": ["ipactl", "restart"],
                              "unattended_updates_stack_patterns": ["ipa*"]},
       "disk_encryption": {"disk_encryption_kit_prefix": "/opt/../tmp"},
       "auditd": {"auditd_num_logs": "6_0"},
       "host_kit": {"host_kit_keep_builds": "2\n"}}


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
    if role == "host_kit":  # the guard reads the root the task before it normalised
        merged["host_kit_root"] = merged["host_kit_prefix"]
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


def test_the_converge_playbook_passes_the_syntax_check(can_bind):
    """Live: ansible-playbook itself; the roles load in test_the_roles_load_as_ansible_tasks."""
    import os
    import subprocess
    import sys

    if not can_bind:
        pytest.skip("ansible-playbook's RPC manager binds a local port, which this sandbox "
                    "refuses (can_bind); run unsandboxed: make test")
    env = {**os.environ, "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections")}
    playbook = Path(sys.executable).parent / "ansible-playbook"
    done = subprocess.run([str(playbook), "--syntax-check", "-i", "localhost,",
                           str(CORE / "playbooks" / "converge.yml")],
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
     "  workstation: {params: {example.site.journal.journal_cap: 2G, fundament.linux.base.KEY: "
     "false}}"),
    ("hosts/desk1.yml", "params:\n", "params:\n  fundament.linux.base.KEY: false\n"),
    ("catalogue/hardware/generic-desktop.yml", "modules: [example-nic-oot]\n",
     "modules: [example-nic-oot]\nparams: {fundament.linux.base.KEY: false}\n"),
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
    args = convert["fundament.linux.apt_sources"]
    assert args["state"] == "convert"
    assert args["list_files"] == [
        "{{ base_apt_sources[ansible_facts['distribution']].vendor_list }}"]
    assert args["deb822_files"] == [
        "{{ base_apt_sources[ansible_facts['distribution']].vendor_sources }}"]
    written = [t[m].get("dest") or t[m].get("path") for t in tasks
               for m in ("ansible.builtin.copy", "ansible.builtin.file",
                         "ansible.builtin.template", "ansible.builtin.lineinfile") if m in t]
    assert [w for w in written if "apt" in w or "sources" in w] == ["{{ base_apt_sources_file }}"]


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


# -- decision 53: the guiding review's rulings -------------------------------------------

def _surface(tmp_path: Path, tasks: str, files: dict | None = None) -> list[str]:
    from fundament_model.rolesurface import surface_problems

    role = _demo_role(tmp_path)
    (role / "tasks" / "main.yml").write_text(tasks)
    for rel, text in (files or {}).items():
        (role / rel).parent.mkdir(parents=True, exist_ok=True)
        (role / rel).write_text(text)
    return surface_problems(tmp_path, role, "x.y.demo")


@pytest.mark.parametrize("tasks", [
    "- name: t\n  ansible.builtin.include_vars:\n    file: ../files/p.yml\n",
    "- name: t\n  ansible.builtin.include_vars: ../files/p.yml\n",
    "- name: t\n  include_vars: p.yml\n",
    "- name: t\n  ansible.legacy.include_vars: {dir: ../files}\n",
    "- name: t\n  action: {module: ansible.builtin.include_vars, file: ../files/p.yml}\n",
    "- name: t\n  action: include_vars file=../files/p.yml\n",
    "- name: t\n  ansible.builtin.include_role: {name: x.y.other}\n  vars_files: [p.yml]\n",
])
def test_r1_a_role_takes_no_variables_file(tmp_path, tasks):
    """Review finding 1: include_vars of a file setting ansible_ssh_pipelining passed the
    surface; every spelling is now a vars-file hit."""
    problems = _surface(tmp_path, tasks, {"files/p.yml": "ansible_ssh_pipelining: false\n"})
    assert any(": vars-file:" in p for p in problems), problems


def test_r1_the_review_role_is_refused(tmp_path):
    problems = _surface(tmp_path, "- name: Pull in more vars\n  ansible.builtin.include_vars:\n"
                        "    file: ../files/p.yml\n- name: Same, free form\n"
                        "  ansible.builtin.include_vars: ../files/p.yml\n",
                        {"files/p.yml": "ansible_ssh_pipelining: false\n"})
    assert sorted(p.split("(task '")[1].split("', digest")[0] for p in problems
                  if ": vars-file:" in p) == ["Pull in more vars", "Same, free form"]


# The review's 17 probe spellings (surf/probe.py) and four of probe2.py.
R2_REFUSED = {
    "deb822 trusted bool": "- ansible.builtin.deb822_repository: {name: x, uris: "
    "http://m.example.org/d, suites: s, components: main, trusted: true}\n",
    "deb822 trusted str": "- ansible.builtin.deb822_repository: {name: x, uris: "
    "http://m.example.org/d, suites: s, components: main, trusted: 'yes'}\n",
    "deb822 signed_by url": "- ansible.builtin.deb822_repository: {name: x, uris: "
    "http://m.example.org/d, suites: s, components: main, signed_by: "
    "'http://m.example.org/key.asc'}\n",
    "deb822 check_valid_until": "- ansible.builtin.deb822_repository: {name: x, uris: u, "
    "suites: s, check_valid_until: false}\n",
    "deb822 allow_insecure": "- ansible.builtin.deb822_repository: {name: x, uris: u, "
    "suites: s, allow_insecure: true}\n",
    "apt free form force=yes": "- ansible.builtin.apt: name=foo force=yes\n",
    "apt free form, any": "- ansible.builtin.apt: name=foo force=no\n",
    "apt free form spaced": "- ansible.builtin.apt: name=foo force= yes\n",
    "apt free form quoted": "- ansible.builtin.apt: name=foo \"force=yes\"\n",
    "Min-ValidTime": "- ansible.builtin.copy: {dest: /x, content: "
    "'Acquire::Min-ValidTime \"99999999\";'}\n",
    "a set statement's literals": "- ansible.builtin.copy: {dest: /x, content: "
    "\"{% set o = 'deb [trus' ~ 'ted=yes] http://m.example.org/d s main' %}{{ o }}\"}\n",
    "apt free form force=true": "- apt: name=foo force=true\n",
    "package force": "- ansible.builtin.package: {name: foo, force: true}\n",
    "apt deb url": "- ansible.builtin.apt: {deb: 'http://m.example.org/x.deb'}\n",
    "apt nested args": "- ansible.builtin.apt:\n  args: {name: foo, force: true}\n",
    "task-level args": "- ansible.builtin.apt:\n    name: foo\n  args: {force: true}\n",
    "action mapping": "- action: {module: ansible.builtin.apt, name: foo, force: true}\n",
    "action string": "- action: apt name=foo force=yes\n",
    "dpkg force-all": "- ansible.builtin.apt: {name: foo, dpkg_options: 'force-all'}\n",
    "package dpkg bad-verify": "- ansible.builtin.package: {name: foo, dpkg_options: "
    "'force-confdef,force-bad-verify'}\n",
    "apt force templated": "- ansible.builtin.apt: {name: foo, force: \"{{ false }}\"}\n",
    "Check-Date": "- ansible.builtin.copy: {dest: /etc/apt/apt.conf.d/9x, content: "
    "'Acquire::Check-Date \"false\";'}\n",
    "TrustedParts": "- ansible.builtin.copy: {dest: /etc/apt/apt.conf.d/9x, content: "
    "'Dir::Etc::TrustedParts \"/srv/keys\";'}\n",
    "jinja split": "- ansible.builtin.copy: {dest: /etc/apt/apt.conf.d/9x, content: "
    "'Acquire::Allow{{ \"\" }}InsecureRepositories \"true\";'}\n",
    "jinja split literal halves": "- ansible.builtin.copy: {dest: /x, content: "
    "'Acquire::Allow{{ \"Insec\" }}ureRepositories \"true\";'}\n",
    "templated apt.conf key": "- ansible.builtin.copy: {dest: /x, content: "
    "'Acquire::Allow{{ rest }} \"true\";'}\n",
    "templated switch value": "- ansible.builtin.copy: {dest: /x, content: "
    "'Acquire::Check-Valid-Until \"{{ v }}\";'}\n",
    "templated deb822 field": "- ansible.builtin.copy: {dest: /x, content: "
    "\"Types: deb\\nURIs: http://m.example.org/d\\n{{ f }}: yes\\n\"}\n",
    "templated one-line option": "- ansible.builtin.copy: {dest: /x, content: "
    "'deb [{{ o }}] http://m.example.org/d s main'}\n",
    "apt -o": "- ansible.builtin.command: {argv: [apt-get, -o, "
    "'Acquire::AllowInsecureRepositories=1', update]}\n",
    "deb822 Trusted text": "- ansible.builtin.copy: {dest: /x, content: "
    "\"Types: deb\\nTrusted: yes\\n\"}\n",
    "apt_repository trusted": "- ansible.builtin.apt_repository: {repo: "
    "'deb [trusted=yes] http://m.example.org/d s main'}\n",
}
R2_ADMITTED = {
    "apt force false": "- ansible.builtin.apt: {name: foo, force: false}\n",
    "dpkg conf flags": "- ansible.builtin.apt: {name: foo, dpkg_options: "
    "'force-confdef,force-confold'}\n",
    "deb822 checked": "- ansible.builtin.deb822_repository: {name: x, uris: u, suites: s, "
    "signed_by: /usr/share/keyrings/k.gpg, check_valid_until: true, trusted: false}\n",
    "apt deb local": "- ansible.builtin.apt: {deb: /var/cache/x.deb}\n",
    "templated apt.conf value": "- ansible.builtin.copy: {dest: /x, content: "
    "'APT::Periodic::Unattended-Upgrade \"{{ v }}\";'}\n",
    "templated deb822 value": "- ansible.builtin.copy: {dest: /x, content: "
    "\"Types: deb\\nURIs: {{ u }}\\nSuites: {{ r }}{{ s }}\\n\"}\n",
    "file force": "- ansible.builtin.file: {path: /x, src: /y, state: link, force: true}\n",
}


@pytest.mark.parametrize("name", sorted(R2_REFUSED))
def test_r2_every_insecure_apt_spelling_is_a_hit(tmp_path, name):
    from fundament_model.rolesurface import file_hits

    (tmp_path / "tasks").mkdir()
    path = tmp_path / "tasks" / "main.yml"
    path.write_text(R2_REFUSED[name])
    hits, _ = file_hits(path, "tasks", tmp_path)
    assert any(h[0] == "apt-insecure" for h in hits), hits


@pytest.mark.parametrize("name", sorted(R2_ADMITTED))
def test_r2_checked_apt_calls_and_plain_templating_are_no_hit(tmp_path, name):
    from fundament_model.rolesurface import file_hits

    (tmp_path / "tasks").mkdir()
    path = tmp_path / "tasks" / "main.yml"
    path.write_text(R2_ADMITTED[name])
    hits, _ = file_hits(path, "tasks", tmp_path)
    assert not [h for h in hits if h[0] == "apt-insecure"], hits


def test_r2_a_switch_split_by_a_template_is_still_an_apt_insecure_hit(tmp_path):
    problems = _surface(tmp_path, "- name: t\n  ansible.builtin.debug: {msg: hi}\n",
                        {"templates/x.j2": "Acquire::Allow{{ '' }}InsecureRepositories "
                         "\"true\";\n"})
    assert any(": apt-insecure:" in p for p in problems), problems


HOSTS_CLOUD_INIT = ("127.0.0.1 localhost\n"
                    "127.0.0.1 node1.example.org node1 localhost\n"
                    "::1 node1.example.org node1 ip6-localhost\n"
                    "# a comment naming node1 stays\n"
                    "192.0.2.99 node1.example.org node1\n"
                    "127.0.1.1 node1.example.org node1\n"
                    "192.0.2.10 node1.example.org node1 extra\n"
                    "198.51.100.7 other.example.org other node1\n")


@pytest.fixture(scope="module")
def hosts_mod():
    from collection_loader import init_collections

    init_collections()
    from ansible_collections.fundament.linux.plugins.modules import hosts_line

    return hosts_line


def _resolve(text: str, name: str) -> str:
    """The address a hosts-file lookup of `name` answers: the first line naming it."""
    for line in text.splitlines():
        words = line.split("#", 1)[0].split()
        if name in words[1:]:
            return words[0]
    return ""


def test_r3_the_names_leave_every_other_line(hosts_mod):
    """Review finding 3 (hosts/h1): a cloud-init 127.0.0.1 line, ::1, a stale and an
    installer address line and 127.0.1.1 all named the host ahead of its model line."""
    names = ["node1.example.org", "node1"]
    new, removed = hosts_mod.rewrite(HOSTS_CLOUD_INIT, "192.0.2.10", names)
    assert new == ("127.0.0.1 localhost\n"
                   "127.0.0.1 localhost\n"
                   "::1 ip6-localhost\n"
                   "# a comment naming node1 stays\n"
                   "192.0.2.10 node1.example.org node1 extra\n"
                   "198.51.100.7 other.example.org other\n")
    assert [r["names"] for r in removed] == [["node1.example.org", "node1"]] * 4 + [["node1"]]
    assert _resolve(new, "node1.example.org") == _resolve(new, "node1") == "192.0.2.10"
    assert hosts_mod.rewrite(new, "192.0.2.10", names) == (new, [])  # idempotent


def test_r3_the_model_line_is_appended_when_missing_and_loopback_works_alike(hosts_mod):
    text = "127.0.0.1 localhost node1\n::1 localhost\n"
    new, _ = hosts_mod.rewrite(text, "192.0.2.10", ["node1"])
    assert new == "127.0.0.1 localhost\n::1 localhost\n192.0.2.10 node1\n"
    new, _ = hosts_mod.rewrite(HOSTS_CLOUD_INIT, "127.0.1.1",
                               ["node1.example.org", "node1"], loopback=True)
    assert _resolve(new, "node1.example.org") == "127.0.1.1"
    assert "192.0.2.10 extra" in new


@pytest.mark.parametrize("address", ["127.0.1.1", "127.0.0.1", "::1", "::", "0.0.0.0",
                                     "::ffff:127.0.0.1", "...", "node1"])
def test_r10_the_module_refuses_loopback_unspecified_and_non_addresses(hosts_mod, address):
    with pytest.raises(ValueError):
        hosts_mod.rewrite("", address, ["node1"])


def _hosts_task_args(hv: dict) -> dict:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "identity.yml"),
                                        trusted_as_template=True)
    task = next(t for t in tasks if "fundament.linux.hosts_line" in t)
    templar = Templar(loader=DataLoader(), variables={
        **_trusted(_role("base") / "defaults" / "main.yml"), **hv,
        **_trusted(_role("base") / "vars" / "main.yml")})
    return {k: templar.template(v) for k, v in task["fundament.linux.hosts_line"].items()
            if k not in ("owner", "group")}


def test_r3_the_role_task_rewrites_a_cloud_init_hosts_file(projected, tmp_path):
    """The base task's arguments from the fixture's cluster node, the module run as Ansible
    runs it (a child process reading its argument file)."""
    import os
    import subprocess
    import sys

    hv = projected["example-two"].hosts["hv1"]
    assert hv["base_hosts_loopback"] is False
    hosts = tmp_path / "hosts"
    hosts.write_text(HOSTS_CLOUD_INIT.replace("node1.example.org", hv["base_fqdn"])
                     .replace("node1", "hv1").replace("192.0.2.10", "203.0.113.250"))
    args = {**_hosts_task_args(hv), "path": str(hosts)}
    assert args["names"] == [hv["base_fqdn"], "hv1"]
    argfile = tmp_path / "args.json"
    argfile.write_text(json.dumps({"ANSIBLE_MODULE_ARGS": args}))
    env = {**os.environ, "PYTHONPATH": str(ROOT / "collections")}
    for expect in (True, False):
        done = subprocess.run(
            [sys.executable, "-m", "ansible_collections.fundament.linux.plugins.modules."
             "hosts_line", str(argfile)], text=True, capture_output=True, env=env, check=False)
        result = json.loads(done.stdout)
        assert not result.get("failed") and result["changed"] is expect, result
    text = hosts.read_text()
    assert [ln for ln in text.splitlines() if "hv1" in ln.split("#")[0]] == [
        f"{hv['base_hosts_address']} {hv['base_fqdn']} hv1"]
    desk = projected["example"].hosts["desk1"]
    args = _hosts_task_args(desk)
    assert (args["address"], args["names"], args["loopback"]) == (
        "127.0.1.1", ["desk1.office.example.org", "desk1"], True)
    assert _hosts_task_args({**desk, "base_fqdn": ""})["names"] == ["desk1"]


@pytest.mark.parametrize("address, holds", [
    ("192.0.2.10", True), ("2001:db8::10", True), ("127.0.1.1", False), ("127.0.0.1", False),
    ("0.0.0.0", False), ("::1", False), ("::", False), ("0:0:0:0:0:0:0:1", False),
    ("...", False), ("::ffff:127.0.0.1", False), ("192.0.2.300", False), ("", False),
    ("192.0.2.10\n", False)])
def test_r10_the_base_guard_refuses_loopback_and_unspecified_addresses(projected, address,
                                                                      holds):
    hv = projected["example-two"].hosts["hv1"]
    assert _guard_holds("base", {**hv, "base_hosts_address": address}) is holds


def _kernel_metas(installed: list[str], distribution: str = "Debian") -> list[str]:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(
        str(_role("unattended_updates") / "tasks" / "kernel_hold.yml"), trusted_as_template=True)
    task = next(t for t in tasks if t["name"] == "Name the installed kernel meta packages")
    variables = {**_trusted(_role("unattended_updates") / "vars" / "main.yml"),
                 "ansible_facts": {**FACTS[distribution],
                                   "packages": {n: [] for n in installed}}}
    templar = Templar(loader=DataLoader(), variables=variables)
    for key, value in task["vars"].items():  # in order: the second reads the first
        variables[key] = templar.template(value)
        templar = Templar(loader=DataLoader(), variables=variables)
    return templar.template(task["ansible.builtin.set_fact"]["unattended_updates_kernel_metas"])


@pytest.mark.parametrize("distribution, installed, held", [
    ("Debian", ["linux-image-amd64", "linux-image-6.1.0-10-amd64"], ["linux-image-amd64"]),
    ("Debian", ["linux-image-rt-amd64", "linux-image-6.1.0-10-rt-amd64",
                "linux-headers-rt-amd64"], ["linux-headers-rt-amd64", "linux-image-rt-amd64"]),
    ("Debian", ["linux-image-cloud-arm64"], ["linux-image-cloud-arm64"]),
    ("Debian", ["proxmox-default-kernel", "proxmox-kernel-6.8.12-4-pve-signed"],
     ["proxmox-default-kernel"]),
    ("Ubuntu", ["linux-virtual", "linux-image-virtual", "linux-image-6.8.0-45-generic"],
     ["linux-image-virtual", "linux-virtual"]),
    ("Ubuntu", ["linux-lowlatency", "linux-image-lowlatency"],
     ["linux-image-lowlatency", "linux-lowlatency"]),
    ("Ubuntu", ["linux-image-kvm", "linux-kvm"], ["linux-image-kvm", "linux-kvm"]),
    ("Ubuntu", ["linux-aws", "linux-image-aws", "linux-image-5.15.0-1000-aws"],
     ["linux-aws", "linux-image-aws"]),
    ("Ubuntu", ["linux-gcp", "linux-image-gcp"], ["linux-gcp", "linux-image-gcp"]),
    ("Ubuntu", ["linux-generic-hwe-22.04", "linux-image-generic-hwe-22.04",
                "linux-headers-generic-hwe-22.04"],
     ["linux-generic-hwe-22.04", "linux-headers-generic-hwe-22.04",
      "linux-image-generic-hwe-22.04"]),
    ("Ubuntu", ["linux-image-generic-hwe-22.04-edge"], ["linux-image-generic-hwe-22.04-edge"]),
    ("Ubuntu", ["linux-image-unsigned-6.8.0-45-generic", "linux-firmware", "linux-base",
                "linux-libc-dev"], []),
])
def test_r4_every_kernel_flavour_meta_is_held(distribution, installed, held):
    """Review finding 4: rt, cloud, virtual, lowlatency, kvm, aws, gcp and hwe-edge metas
    were not held; ABI-versioned images and the other linux-* packages never are."""
    assert _kernel_metas(installed, distribution) == held
    assert "24.04" not in (_role("unattended_updates") / "vars" / "main.yml").read_text()


@pytest.mark.parametrize("series, metas, holds", [
    ("6.1", [], False), ("6.1", ["linux-image-amd64"], True), ("", [], True)])
def test_r4_a_hold_that_finds_nothing_fails_the_role(series, metas, holds):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(
        str(_role("unattended_updates") / "tasks" / "kernel_hold.yml"), trusted_as_template=True)
    names = [t["name"] for t in tasks]
    guard = tasks[names.index("Refuse a kernel hold that finds no meta package")]
    assert names.index("Name the installed kernel meta packages") < names.index(
        guard["name"]) < names.index("Hold or release the installed kernel meta packages")
    variables = {**_trusted(_role("unattended_updates") / "vars" / "main.yml"),
                 "ansible_facts": FACTS["Debian"], "unattended_updates_kernel_metas": metas,
                 "unattended_updates_kernel_hold": {"series": series, "reason": "r"}}
    templar = Templar(loader=DataLoader(), variables=variables)
    applies = all(templar.evaluate_conditional(w) for w in guard["when"])
    assert (not applies or templar.evaluate_conditional(
        guard["ansible.builtin.assert"]["that"])) is holds


FLOOR = ["dbus*", "systemd-*", "auditd*", "unattended-upgrades*", "apt-daily*",
         "dnf-automatic*", "fundament-restart-pass*"]


@pytest.mark.parametrize("exclude, expect", [
    ([], FLOOR), (["dbus*", "pve-*"], [*FLOOR, "pve-*"])])
def test_r5_the_site_option_only_adds_to_the_floor(projected, exclude, expect):
    """Review finding 5: an empty class list removed dbus, systemd and auditd."""
    from fundament_host.updates.restart import EXCLUDE_FLOOR

    hv = next(h for inv in projected.values() for h in inv.hosts.values()
              if "unattended_updates_kit_prefix" in h)
    settings = json.loads(render("unattended_updates", "restart-pass.json.j2",
                                 {**hv, "unattended_updates_exclude": exclude}))
    assert settings["exclude"] == expect
    assert list(EXCLUDE_FLOOR) == FLOOR == _yaml(
        _role("unattended_updates") / "vars" / "main.yml")["unattended_updates_exclude_floor"]
    assert _options("unattended_updates")["unattended_updates_exclude"]["default"] == []


def _apt_render(hv: dict, own: bool) -> bool:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "packages.yml"),
                                        trusted_as_template=True)
    task = next(t for t in tasks if t["name"] == "Decide whether base renders the sources")
    variables = {**_trusted(_role("base") / "defaults" / "main.yml"), **hv,
                 "ansible_facts": FACTS["Debian"],
                 "base_own_sources": {"stat": {"exists": own}}}
    return Templar(loader=DataLoader(), variables=variables).template(
        task["ansible.builtin.set_fact"]["base_apt_render"])


def test_a_dry_run_that_would_install_the_libraries_reads_no_sources():
    """Review 7: check mode installs nothing, so the module would miss its library."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "packages.yml"),
                                        trusted_as_template=True)
    task = next(t for t in tasks
                if t["name"] == "Decide whether the sources can be read in this run")
    for check, changed, render, read in ((True, True, True, False), (True, False, True, True),
                                         (False, True, True, True), (False, False, False,
                                                                     False)):
        variables = {"ansible_check_mode": check, "base_apt_render": render,
                     "base_apt_libraries": {"changed": changed}}
        assert Templar(loader=DataLoader(), variables=variables).template(
            task["ansible.builtin.set_fact"]["base_apt_read"]) is read
    gated = {t["name"]: t.get("when") for t in tasks}
    assert gated["Read the distribution's sources"] == "base_apt_read"


def test_r6_a_removed_mirror_points_base_s_file_back_at_the_distribution(projected):
    """Review finding 6: with the mirror gone every source task was skipped and the file
    kept naming the decommissioned mirror."""
    desk = {**projected["example"].hosts["desk1"], "base_mirror_debian": ""}
    assert _apt_render(desk, own=True) is True
    assert _apt_render(desk, own=False) is False
    assert _apt_render({**desk, "base_mirror_debian": "http://m.example.org/d"}, own=False)
    tasks = _yaml(_role("base") / "tasks" / "packages.yml")
    gated = [t["name"] for t in tasks if t.get("when") in ("base_apt_render", "base_apt_read")
             or "base_apt_render" in (t.get("when") or [])]
    assert "Render the distribution's sources, the main archive on the site's mirror if any" \
        in gated and "Convert the distribution's own entries" in gated
    assert not any("base_mirror_debian != ''" in str(t.get("when")) for t in tasks)
    for distribution, arch, uri in (
            ("Debian", "x86_64", "http://deb.debian.org/debian"),
            ("Ubuntu", "x86_64", "http://archive.ubuntu.com/ubuntu"),
            ("Ubuntu", "aarch64", "http://ports.ubuntu.com/ubuntu-ports")):
        text = _sources(desk, distribution, arch, base_mirror_debian="")
        assert text.split("\n\n")[0].splitlines()[2] == f"URIs: {uri}", text


R9_BAD = ["6_00", "600\n", "٦٠٠", "5_0", " 5", "+5", "5.0", True]
R9_INT = {"fail2ban": ["fail2ban_bantime", "fail2ban_findtime", "fail2ban_maxretry"],
          "auditd": ["auditd_max_log_file", "auditd_num_logs"],
          "unattended_updates": ["unattended_updates_stack_timeout",
                                 "unattended_updates_unit_timeout"],
          "base": ["base_grub_timeout"], "host_kit": ["host_kit_keep_builds"]}


@pytest.mark.parametrize("role, option", [(r, o) for r, opts in R9_INT.items() for o in opts])
def test_r9_integer_options_admit_only_ascii_digits(projected, role, option):
    """Review finding 9: '6_00', '600\\n' and Arabic-Indic digits passed the guard and were
    rendered raw."""
    hv = next(h for inv in projected.values() for h in inv.hosts.values()
              if any(k.startswith(f"{role}_") for k in h))
    assert _guard_holds(role, hv)
    assert _guard_holds(role, {**hv, option: 7})
    for bad in R9_BAD:
        assert not _guard_holds(role, {**hv, option: bad}), (option, bad)


def test_r9_integer_options_render_through_int(projected):
    hv = projected["example"].hosts["hv1"]
    text = render("fail2ban", "jail.local.j2", {**hv, "fail2ban_bantime": "0600"})
    assert "bantime = 600\n" in text
    for role, path, needle in (
            ("auditd", "tasks/main.yml", "{{ auditd_max_log_file | int }}"),
            ("auditd", "tasks/main.yml", "{{ auditd_num_logs | int }}"),
            ("base", "tasks/machine.yml", "{{ base_grub_timeout | int }}")):
        assert needle in (_role(role) / path).read_text()


# -- folded conditionals -------------------------------------------------------------------

CONDITION_KEYS = ("when", "that", "failed_when", "changed_when", "until")
# Two identifiers (or a closing bracket and an identifier) around a spaced minus: what a
# list item folded into the scalar above it leaves behind (`a - b | default(false)`).
_FOLDED = re.compile(r"[A-Za-z_\])][\w\])]*\s+-\s+[A-Za-z_]")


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


def _product_task_files() -> list[Path]:
    collections = ROOT / "collections" / "ansible_collections"
    roles = [p for p in collections.glob("*/*/roles/*/*/*.yml")
             if p.parent.name in ("tasks", "handlers")]
    return sorted(roles + list(collections.glob("*/*/playbooks/**/*.yml")))


def folded(value) -> bool:
    """A conditional scalar holding a line break before `- ` (a literal block that swallowed
    a list) or `ident - ident` (a plain scalar YAML folded a list item into)."""
    return isinstance(value, str) and ("\n- " in value or "\n  - " in value
                                       or bool(_FOLDED.search(value)))


def test_no_conditional_folds_a_list_item_into_a_scalar():
    """A `when: x` followed by an indented `- y` line is one plain scalar `x - y`: Ansible
    evaluates a subtraction (review of decision 53: the keyring link was never checked)."""
    files = _product_task_files()
    assert len(files) > 20
    bad = [f"{p.relative_to(ROOT)}: {'.'.join(map(str, where))}: {value!r}"
           for p in files for where, value in _conditions(_yaml(p)) if folded(value)]
    assert bad == []


@pytest.mark.parametrize("value, hit", [
    ("base_apt_render - base_keyring.stat.islnk | default(false)", True),
    ("a\n- b", True), ("x.y - z", True), ("(a) - b", True),
    ("host_kit_keep_builds | int - 1 > 0", False), ("a - 1", False), ("a and b", False),
    ("'a - b' in x", True)])
def test_the_folded_check_catches_the_shape(value, hit):
    assert folded(value) is hit


@pytest.mark.parametrize("source, holds", [
    ("/usr/share/keyrings/debian-archive-bookworm.pgp", True), ("/tmp/evil.gpg", False)])
def test_a_keyring_link_is_followed_and_checked(projected, source, holds):
    """The link's target is stat'ed exactly when the keyring is a link and base renders,
    and the guard holds only for a target inside the keyring directory."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("base") / "tasks" / "packages.yml"),
                                        trusted_as_template=True)
    follow = next(t for t in tasks if t["name"] == "Check the keyring a link names")
    guard = next(t for t in tasks if t["name"] == "Refuse a mirror whose keyring is missing")
    assert isinstance(follow["when"], list)
    for islnk, render, runs in ((True, True, True), (False, True, False),
                                (True, False, False)):
        variables = {"base_apt_render": render,
                     "base_keyring": {"stat": {"exists": True, "islnk": islnk,
                                               "isreg": not islnk, "lnk_source": source}}}
        templar = Templar(loader=DataLoader(), variables=variables)
        assert all(templar.evaluate_conditional(w) for w in follow["when"]) is runs
    variables = {**_yaml(_role("base") / "vars" / "main.yml"),
                 "base_keyring": {"stat": {"exists": True, "isreg": False, "islnk": True,
                                           "lnk_source": source}},
                 "base_keyring_target": {"stat": {"isreg": True}}}
    got = Templar(loader=DataLoader(), variables=variables).evaluate_conditional(
        guard["ansible.builtin.assert"]["that"])
    assert got is holds


# -- decision 53, review of the fix round ---------------------------------------------------

R1_ARGS = {
    "set_fact from a file": "- name: t\n  ansible.builtin.set_fact: \"{{ lookup('file', "
    "'p.yml') | from_yaml }}\"\n",
    "templated args": "- name: t\n  ansible.builtin.set_fact: {cacheable: false}\n  args: "
    "\"{{ lookup('file', 'x.yml') | from_yaml }}\"\n",
    "templated key": "- name: t\n  ansible.builtin.set_fact: {\"{{ 'ansible_' ~ 'host' }}\": "
    "x}\n",
    "dict from defaults": "- name: t\n  ansible.builtin.set_fact: \"{{ base_extra }}\"\n",
    "vars from defaults": "- name: t\n  ansible.builtin.debug: {msg: hi}\n  vars: "
    "\"{{ base_extra }}\"\n",
    "templated vars key": "- name: t\n  ansible.builtin.debug: {msg: hi}\n  vars: "
    "{\"{{ k }}\": x}\n",
    "templated args key": "- name: t\n  ansible.builtin.debug: {msg: hi}\n  args: "
    "{\"{{ k }}\": x}\n",
    "nested in a block": "- name: b\n  block:\n    - name: t\n      ansible.builtin.set_fact:"
    " \"{{ base_extra }}\"\n",
    "templated whole apt args": "- name: t\n  ansible.builtin.apt: \"{{ {'name': 'foo', "
    "'force': true} }}\"\n",
    "templated apt args:": "- name: t\n  ansible.builtin.apt: {name: foo}\n  args: "
    "\"{{ {'force': true} }}\"\n",
}


@pytest.mark.parametrize("name", sorted(R1_ARGS))
def test_r1_templated_arguments_and_keys_are_refused(tmp_path, name):
    """Review of the fix round, finding 1: Ansible resolves these into set_fact names (a
    file's ansible_host included) or module arguments no rule saw."""
    problems = _surface(tmp_path, R1_ARGS[name],
                        {"defaults/main.yml": "base_extra: {ansible_host: 192.0.2.77}\n"})
    assert any(": args:" in p for p in problems), problems


def test_r1_a_templated_key_in_defaults_is_refused(tmp_path):
    problems = _surface(tmp_path, "- name: t\n  ansible.builtin.debug: {msg: hi}\n",
                        {"defaults/main.yml": "\"{{ 'ansible_' ~ 'host' }}\": x\n"})
    assert any(": args:" in p for p in problems), problems


def test_r1_literal_arguments_with_templated_values_stay(tmp_path):
    problems = _surface(tmp_path, "- name: t\n  ansible.builtin.set_fact:\n    x: "
                        "\"{{ y | default(1) }}\"\n  vars: {y: \"{{ 2 }}\"}\n"
                        "  args: {cacheable: false}\n"
                        "  loop: [{key: a, value: \"{{ z }}\"}]\n")
    assert problems == []


@pytest.mark.parametrize("text, hit", [
    ("deb [trusted=on] http://m.example.org/d s main", True),
    ("deb [trusted=enable] http://m.example.org/d s main", True),
    ("deb [trusted=01] http://m.example.org/d s main", True),
    ("deb [trusted=0x1] http://m.example.org/d s main", True),
    ("deb [trusted=with] http://m.example.org/d s main", True),
    ("Types: deb\nTrusted: On\n", True), ("Trusted: \"YES\"\n", True),
    ("deb [check-valid-until=disable] http://m.example.org/d s main", True),
    ('Acquire::Check-Valid-Until "without";', True), ('Acquire::Check-Date "disable";', True),
    ('Acquire::Check-Date "0x0";', True), ("[check-valid-until=00]", True),
    ("deb [trusted=no] http://m.example.org/d s main", False),
    ("deb [trusted=off] http://m.example.org/d s main", False),
    ("deb [trusted=0] http://m.example.org/d s main", False),
    ('Acquire::Check-Valid-Until "true";', False), ("[check-valid-until=on]", False),
    ('Acquire::Check-Date "1";', False)])
def test_r2_apts_boolean_vocabulary(text, hit):
    """apt's StringToBool: yes/true/with/on/enable, no/false/without/off/disable, else a
    strtol base 0 number."""
    from fundament_model.rolesurface import apt_hits

    assert bool(apt_hits(text)) is hit, apt_hits(text)


R2_APT_TEXT = {
    "set builds the key": "{% set k = 'Trus' ~ 'ted' %}\nTypes: deb\n{{ k }}: yes\n",
    "a line that is one set variable": "{% set line = 'Trusted' + ': yes' %}\nTypes: deb\n"
    "{{ line }}\n",
    "filter on a literal": "Types: deb\n{{ 'detsurT' | reverse }}: yes\n",
    "join of literals in a value": "Types: deb\nURIs: {{ ['a', 'b'] | join('') }}\n",
    "key from a for": "{% for k in keys %}{{ k }}: yes\n{% endfor %}",
}


def _apt_template_role(tmp_path: Path, text: str, dest: str = "/etc/apt/sources.list.d/x.sources",
                       defaults: str = "") -> list[str]:
    task = (f"- name: t\n  ansible.builtin.template: {{src: x.j2, dest: {dest!r}}}\n")
    files = {"templates/x.j2": text}
    if defaults:
        files["defaults/main.yml"] = defaults
    return _surface(tmp_path, task, files)


@pytest.mark.parametrize("name", sorted(R2_APT_TEXT))
def test_r2_apt_text_built_by_templating_is_refused(tmp_path, name):
    problems = _apt_template_role(tmp_path, R2_APT_TEXT[name])
    assert any(": apt-insecure:" in p for p in problems), problems


def test_r2_the_destination_makes_text_apt_text(tmp_path):
    text = "{{ k }} \"1\";\n"  # no apt word: only its destination says it is apt.conf
    assert _apt_template_role(tmp_path / "a", text, "/etc/hosts.d/x") == []
    for dest, defaults in (("/etc/apt/apt.conf.d/99x", ""),
                           ("{{ x_file }}", "x_file: /etc/apt/apt.conf.d/99x\n"),
                           ("/etc/dpkg/dpkg.cfg.d/x", "")):
        problems = _apt_template_role(tmp_path / dest.strip("{} /").replace("/", "_"), text,
                                      dest, defaults)
        assert any(": apt-insecure:" in p for p in problems), (dest, problems)


def test_r2_plain_values_in_apt_text_stay(tmp_path):
    text = ("Types: {{ types | join(' ') }}\nURIs: {{ mirror or main[arch] }}\n"
            "Suites: {% for p in pockets %}{{ release }}{{ suffix[p] }}"
            "{% if not loop.last %} {% endif %}{% endfor %}\n"
            "Signed-By: {{ keyring }}\n")
    assert _apt_template_role(tmp_path, text) == []


@pytest.mark.parametrize("where, text", [
    ("templates/x.j2", 'Dpkg::Options {"--force-all";};\n'),
    ("files/dpkg.cfg", "force-all\n"),
    ("files/dpkg2.cfg", "# a comment\nforce-bad-verify\n")])
def test_r3_dpkg_force_options_in_apt_and_dpkg_config(tmp_path, where, text):
    problems = _surface(tmp_path, "- name: t\n  ansible.builtin.debug: {msg: hi}\n",
                        {where: text})
    assert any(": apt-insecure:" in p for p in problems), problems


@pytest.mark.parametrize("task, hit", [
    ("- ansible.builtin.command: {argv: [apt-get, -o, 'Dpkg::Options::=--force-bad-verify', "
     "install, x]}\n", True),
    ("- ansible.builtin.command: {argv: [apt-get, -o, 'Dpkg::Options::=--force-confold', "
     "install, x]}\n", False),
    ("- ansible.builtin.apt_key: {url: 'http://m.example.org/k.asc'}\n", True),
    ("- ansible.builtin.apt_key: {url: 'https://m.example.org/k.asc'}\n", True),
    ("- ansible.builtin.apt_key: {file: /usr/share/keyrings/k.asc}\n", False)])
def test_r3_dpkg_force_in_an_argv_and_apt_key_from_a_url(tmp_path, task, hit):
    from fundament_model.rolesurface import file_hits

    (tmp_path / "tasks").mkdir()
    path = tmp_path / "tasks" / "main.yml"
    path.write_text(task)
    hits, _ = file_hits(path, "tasks", tmp_path)
    assert any(h[0] == "apt-insecure" for h in hits) is hit, hits


def test_r3_the_address_line_keeps_other_names_and_reports_what_it_takes(hosts_mod):
    names = ["node1.example.org", "node1"]
    new, removed = hosts_mod.rewrite("192.0.2.10 node1.example.org node1 pvelocalhost\n",
                                     "192.0.2.10", names)
    assert (new, removed) == ("192.0.2.10 node1.example.org node1 pvelocalhost\n", [])
    new, removed = hosts_mod.rewrite("192.0.2.10 mgmt-alias\n2001:db8::10 old node1\n",
                                     "192.0.2.10", names)
    assert new == "192.0.2.10 node1.example.org node1 mgmt-alias\n2001:db8::10 old\n"
    assert removed == [{"line": "2001:db8::10 old node1", "names": ["node1"]}]
    new, removed = hosts_mod.rewrite("192.0.2.10 pvelocalhost node1\n", "192.0.2.10", names)
    assert new == "192.0.2.10 node1.example.org node1 pvelocalhost\n"
    assert removed == [{"line": "192.0.2.10 pvelocalhost node1", "names": ["node1"]}]


@pytest.mark.parametrize("tasks", [
    "- name: t\n  ansible.builtin.import_role: {name: x.y.other, vars_from: main}\n",
    "- name: t\n  ansible.builtin.include_role: {name: x.y.other, vars_from: main}\n",
    "- name: t\n  ansible.builtin.include_role: {name: x.y.other, public: true}\n",
    "- name: t\n  ansible.builtin.import_role: {name: x.y.other, public: 'yes'}\n",
    "- name: t\n  ansible.builtin.include_role: {name: x.y.other, public: \"{{ p }}\"}\n",
])
def test_r1_no_vars_from_and_no_public_role_include(tmp_path, tasks):
    """Ruling 1: another role's vars file or scope is no source of this role's variables."""
    assert any(": vars-file:" in p for p in _surface(tmp_path, tasks)), tasks


def test_r1_a_private_role_include_stays(tmp_path):
    assert _surface(tmp_path, "- name: t\n  ansible.builtin.include_role: "
                    "{name: x.y.other, public: false}\n") == []


@pytest.mark.parametrize("play", [
    "- hosts: all\n  vars_prompt: [{name: ansible_host, prompt: h}]\n  tasks: []\n",
    "- hosts: all\n  roles: [{role: x.y.other, vars_from: main}]\n",
])
def test_r1_a_playbook_takes_no_prompt_and_no_vars_from(tmp_path, play):
    from fundament_model.rolesurface import surface_problems

    path = tmp_path / "playbooks" / "p.yml"
    path.parent.mkdir()
    path.write_text(play)
    assert any(": vars-file:" in p for p in surface_problems(tmp_path, path, None)), play


# -- decision 53, review pass 3 --------------------------------------------------------------

@pytest.mark.parametrize("tasks", [
    "- name: b\n  module_defaults:\n    ansible.builtin.set_fact: \"{{ lookup('file', 'p.yml') "
    "| from_yaml }}\"\n  block:\n    - name: t\n      ansible.builtin.set_fact: "
    "{cacheable: false}\n",
    "- name: b\n  module_defaults:\n    ansible.builtin.apt: \"{{ {'force': true} }}\"\n"
    "  block:\n    - name: t\n      ansible.builtin.apt: {name: foo}\n",
    "- name: t\n  ansible.builtin.debug: {msg: hi}\n  module_defaults: {ansible.builtin.debug: "
    "{msg: x}}\n",
])
def test_p1_module_defaults_is_refused_in_a_role(tmp_path, tasks):
    assert any(": args: 'module_defaults:" in p for p in _surface(tmp_path, tasks)), tasks


def test_p1_module_defaults_is_refused_in_a_playbook(tmp_path):
    from fundament_model.rolesurface import surface_problems

    path = tmp_path / "playbooks" / "p.yml"
    path.parent.mkdir()
    path.write_text("- hosts: all\n  module_defaults:\n    group/ansible.builtin.apt: "
                    "\"{{ x }}\"\n  tasks: []\n")
    assert any(": args: 'module_defaults:" in p for p in surface_problems(tmp_path, path, None))


P2_TEXT = "{{ 'detsurT' | reverse }}: yes\n"  # no apt word: only the destination tells
P2_WRITES = {
    "dest from task vars": "- name: t\n  ansible.builtin.template: {src: x.j2, dest: "
    "\"{{ d }}\"}\n  vars: {d: /etc/apt/sources.list.d/x.sources}\n",
    "dest from set_fact": "- name: f\n  ansible.builtin.set_fact: {d: /etc/apt/x.sources}\n"
    "- name: t\n  ansible.builtin.template: {src: x.j2, dest: \"{{ d }}\"}\n",
    "built path": "- name: t\n  ansible.builtin.template: {src: x.j2, dest: "
    "\"{{ d }}/x.sources\"}\n",
    "templated default": "- name: t\n  ansible.builtin.template: {src: x.j2, dest: "
    "\"{{ x_dest }}\"}\n",
    "double slash": "- name: t\n  ansible.builtin.template: {src: x.j2, dest: "
    "//etc/apt/sources.list.d/x.sources}\n",
    "dot segment": "- name: t\n  ansible.builtin.template: {src: x.j2, dest: "
    "/etc/./apt/sources.list.d/x.sources}\n",
    "dot-dot": "- name: t\n  ansible.builtin.template: {src: x.j2, dest: "
    "/etc/ssh/../apt/apt.conf.d/9x}\n",
    "relative": "- name: t\n  ansible.builtin.template: {src: x.j2, dest: apt/x}\n",
    "free form": "- name: t\n  ansible.builtin.template: src=x.j2 dest=/etc/apt/x.sources\n",
    "action mapping": "- name: t\n  action: {module: ansible.builtin.template, src: x.j2, "
    "dest: /etc/apt/x.sources}\n",
    "args": "- name: t\n  ansible.builtin.template: {}\n  args: {src: x.j2, dest: "
    "/etc/apt/x.sources}\n",
    "a second write into apt": "- name: a\n  ansible.builtin.template: {src: x.j2, dest: "
    "/etc/motd}\n- name: b\n  ansible.builtin.template: {src: x.j2, dest: /etc/apt/x}\n",
    "a computed source": "- name: a\n  ansible.builtin.template: {src: x.j2, dest: /etc/motd}\n"
    "- name: b\n  ansible.builtin.template: {src: \"{{ s }}\", dest: \"{{ d }}\"}\n",
    "written by no task": "- name: t\n  ansible.builtin.debug: {msg: hi}\n",
}


@pytest.mark.parametrize("name", sorted(P2_WRITES))
def test_p2_a_template_not_proven_outside_apt_is_apt_text(tmp_path, name):
    problems = _surface(tmp_path, P2_WRITES[name], {
        "templates/x.j2": P2_TEXT, "defaults/main.yml": "x_dest: \"{{ '/etc/apt/x' }}\"\n"})
    assert any(": apt-insecure:" in p for p in problems), problems


@pytest.mark.parametrize("task", [
    "- name: t\n  ansible.builtin.lineinfile: {path: /etc/apt/apt.conf.d/9x, line: "
    "\"{{ 'detsurT' | reverse }} \\\"1\\\";\"}\n",
    "- name: t\n  ansible.builtin.blockinfile: {path: //etc/apt/sources.list.d/x.sources, "
    "block: \"{{ k }}: yes\"}\n",
    "- name: t\n  ansible.builtin.copy: {dest: \"{{ d }}\", content: \"{{ k }}: yes\"}\n",
    "- name: t\n  ansible.builtin.replace: {path: /etc/dpkg/dpkg.cfg.d/x, regexp: x, "
    "replace: \"{{ 'lla-ecrof' | reverse }}\"}\n",
])
def test_p2_writer_text_into_apt_is_apt_text(tmp_path, task):
    assert any(": apt-insecure:" in p for p in _surface(tmp_path, task)), task


def test_p2_a_template_written_elsewhere_stays_free(tmp_path):
    tasks = ("- name: a\n  ansible.builtin.template: {src: x.j2, dest: /etc/motd}\n"
             "- name: b\n  ansible.builtin.template: {src: x.j2, dest: /etc/./issue}\n"
             "- name: c\n  ansible.builtin.lineinfile: {path: /etc/default/grub, line: "
             "\"{{ k }}={{ v }}\"}\n")
    assert _surface(tmp_path, tasks, {"templates/x.j2": "{{ k }}: {{ v | join(',') }}\n"}) == []


def test_p2_root_key_file_destination_is_admin_keys_dir():
    tasks = _yaml(_role("admin_keys") / "tasks" / "main.yml")
    write = next(t for t in tasks if t["name"] == "Write root's key file")
    assert write["ansible.builtin.template"]["dest"] == \
        _yaml(_role("admin_keys") / "vars" / "main.yml")["admin_keys_dir"] + "/root"


@pytest.mark.parametrize("tasks", [
    "- name: t\n  ansible.builtin.include_role: {name: x.y.other}\n  args: {public: true}\n",
    "- name: t\n  action: {module: ansible.builtin.include_role, name: x.y.other, "
    "public: true}\n",
    "- name: t\n  ansible.builtin.import_role: {name: x.y.other}\n  args: {public: 'yes'}\n",
])
def test_p3_public_through_args_or_action_is_refused(tmp_path, tasks):
    assert any(": vars-file:" in p and "public" in p for p in _surface(tmp_path, tasks)), tasks
