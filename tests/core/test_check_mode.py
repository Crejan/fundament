"""fix-8: every role survives a dry run on a fresh host, and a dry run's diff shows no secret.

ansible-playbook cannot start in the sandbox, so this reads the roles' task files instead of
running the converge in check mode. On a fresh host a dry run only announces an install: a
`systemd`/`service` task that enables, starts, stops or restarts the unit the install brings
(or a unit file the run writes) fails with `Could not find the requested service`, and a
command run in check mode (`check_mode: false`) finds no program. Such a task, and such a
handler, carries the guard `not (ansible_check_mode and <register> is changed)` over the
install's (or the unit file's) register, and a `debug` task in check mode says what the real
run does. On a converged host the install reports no change and the task runs in check mode
too, so a restart still shows. A task whose unit or program the base system or another role
brings is listed in EXEMPT with the reason.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT / "collections" / "ansible_collections" / "fundament"
ROLES = tuple(sorted(p for c in PRODUCT.iterdir() if (c / "roles").is_dir()
                     for p in (c / "roles").iterdir() if p.is_dir()))

INSTALL = {"apt", "package", "dnf", "pip", "community.general.npm"}
SERVICE = {"systemd", "service", "systemd_service"}
COMMAND = {"command", "shell"}
WRITERS = {"template", "copy", "lineinfile", "blockinfile", "replace",
           "community.general.ini_file"}
# `not (ansible_check_mode and <expression naming registers> )`
GUARD = re.compile(r"^not \(ansible_check_mode and (.+)\)$", re.S)
# A variable of the expression; an attribute after a dot is none.
WORD = re.compile(r"(?<![.\w])[a-z_][a-z0-9_]*")
WRITTEN = WRITERS | {"get_url", "unarchive"}

# (<collection>.<role>, task name): why its unit or program exists before the role runs.
EXEMPT: dict[tuple[str, str], str] = {
    ("linux.base", "Read the volume group of the root device"):
        "lvm2 is on a host whose root is a logical volume",
    ("linux.base", "Read the free bytes of the root volume group"):
        "lvm2 is on a host whose root is a logical volume",
    ("linux.base", "Mask e2scrub where the root volume group has no free extents"):
        "e2scrub ships with e2fsprogs, part of the base system",
    ("linux.base", "base: restart journald"):
        "journald ships with systemd",
    ("linux.boot", "List the installed kernels (Debian family)"):
        "linux-version ships with the base system",
    ("linux.boot", "Ask which kernel the next boot takes (Debian family)"):
        "linux-version ships with the base system",
    ("linux.boot", "Ask which kernel the next boot takes (RedHat family)"):
        "grubby ships with the base system",
    ("linux.boot", "List the installed packages"):
        "dpkg-query ships with the base system",
    ("linux.boot", "Read the default entry's line"):
        "grubby ships with the base system",
    ("linux.boot", "Enable and start each serial getty"):
        "serial-getty@ is a template unit of systemd",
    ("linux.boot", "Disable the wake-on-LAN unit the port no longer needs"):
        "runs only where the unit file exists",
    ("linux.disk_encryption", "Run the unseal check"):
        "the role ends in check mode before it",
    ("linux.disk_encryption", "disk_encryption: refresh the unseal gauge"):
        "notified only after the role's check-mode end",
    ("linux.dkms_signing", "Read the MOK prompt timeout"):
        "od ships with coreutils",
    ("linux.identity_client", "Read the host's canonical name"):
        "hostname ships with the base system",
    ("linux.identity_client", "identity_client: reload sshd"):
        "sshd is ssh_server's, converged before",
    ("linux.site_role", "Run the role in check mode"):
        "its block carries the guard over site_role_package",
    ("linux.unattended_updates", "Ask whether update-notifier-common has a candidate"):
        "apt-cache ships with apt",
    ("storage.backup", "Read the installed restic version"):
        "failed_when false: a missing restic reads as another version",
    ("storage.backup", "Stop the timers no entry accounts for"):
        "only timers found on the host",
    ("storage.backup", "Run the backup unit once now"):
        "only after a reprovision ran, never in check mode",
    ("storage.nfs_client", "Resolve the server of {{ nfs_client_item.key }}"):
        "getent ships with the C library",
    ("storage.nfs_server", "Read the host keytab"):
        "klist comes with identity_client's Kerberos client on a joined host",
    ("virt.proxmox_cluster", "Run the HA services where the cluster declares HA"):
        "the HA services ship with Proxmox VE, which proxmox converged",
    ("virt.incus_host", "Identify the non-root data block device"):
        "its block carries the guard over the probe's copy",
    ("virt.incus_host", "Probe whether the data device is already a LUKS container"):
        "its block carries the guard over the probe's copy",
    ("virt.incus_host", "Probe any existing on-device filesystem signature"):
        "its block carries the guard over the probe's copy",
    ("virt.incus_host", "Get the LUKS container UUID"):
        "its block carries the guard over the probe's copy",
    ("virt.proxmox", "Disable the HA services"):
        "the HA services ship with Proxmox VE, the node's base",
    ("virt.proxmox", "Read the NAT table as it stands"):
        "iptables ships with Proxmox VE",
    ("virt.proxmox", "Read the rules to persist"):
        "iptables ships with Proxmox VE",
    ("virt.proxmox", "Read the vendor:device ID of each passed-through device"):
        "pciutils ships with Proxmox VE",
    ("virt.proxmox", "proxmox: restart pveproxy"):
        "pveproxy ships with Proxmox VE",
    ("edge.docs_portal", "Read the installed oauth2-proxy version"):
        "failed_when false: a missing program reads as not installed",
    ("network.ptp", "Stop and disable the instances of ports that no longer run PTP"):
        "it loops over unit links found on the host, so each unit exists",
    ("network.ptp", "Restart chrony"):
        "chrony is the base role's, installed before this role",
    ("observability.alertmanager", "Read the installed alertmanager version"):
        "failed_when false: a missing program reads as not installed",
    ("observability.diag", "Read the effective sshd configuration"):
        "sshd is the base system's, set up by the ssh_server role",
    ("observability.diag", "Read sshd's view of the account"):
        "sshd is the base system's, set up by the ssh_server role",
    ("observability.log_pull_source", "Read the effective sshd configuration"):
        "sshd is the base system's, set up by the ssh_server role",
    ("observability.psu_exporter", "Look for an SMBus bridge to the supplies"):
        "find and grep are the base system's",
    ("observability.smart_exporter", "Disable smartd"):
        "it runs only when the stat found smartd's unit on the host",
    ("cloud.cloud_node_image", "Mask avahi (a public node needs no mDNS)"):
        "failed_when false: a host without avahi has nothing to mask",
    ("cloud.cloud_node_image", "List the DCV sessions"):
        "failed_when false, and only on a personalised node, which carries the DCV server",
    ("cloud.cloud_node_image", "Read the session owner's account"):
        "getent is the base system's",
    ("workstation.dcv_server", "Ask whether DCV is installed"):
        "dpkg-query ships with the base system",
    ("workstation.dcv_server", "Resolve the license endpoint"):
        "getent ships with the base system",
    ("workstation.dcv_server", "dcv_server: restart gdm"):
        "gdm3 is the desktop role's, installed before this one",
    ("workstation.nvidia_desktop", "List the installed packages"):
        "dpkg-query ships with the base system",
    ("workstation.nvidia_desktop", "Ask which driver is installed"):
        "the vendor installer brings nvidia-smi, no package; failed_when: false reads its absence"
        " as no driver",
    ("workstation.nvidia_desktop", "Ask whether the {{ nvidia_desktop_patch }} patch is applied"):
        "grep ships with the base system",
    ("workstation.nvidia_desktop", "nvidia_desktop: restart the display manager"):
        "gdm3 is the desktop role's, installed before this one",
    ("workstation.realtime_tuning", "Stop irqbalance"):
        "the base system's unit; failed_when: false takes its absence as the wanted state",
}


def _short(module: str) -> str:
    return module.removeprefix("ansible.builtin.").removeprefix("ansible.legacy.")


def _walk(items):
    for task in items or []:
        if not isinstance(task, dict):
            continue
        blocks = [task[k] for k in ("block", "rescue", "always") if k in task]
        if blocks:
            for block in blocks:
                yield from _walk(block)
        else:
            yield task


def _module(task: dict) -> str | None:
    for key in task:
        if _short(key) in INSTALL | SERVICE | COMMAND | WRITERS | {"debug"}:
            return _short(key)
    return None


def _whens(task: dict) -> list[str]:
    when = task.get("when", [])
    return [str(w).strip() for w in (when if isinstance(when, list) else [when])]


def _tasks(role: Path) -> list[tuple[str, dict]]:
    out = []
    for kind in ("tasks", "handlers"):
        for path in sorted((role / kind).glob("*.yml")):
            out += [(kind, t) for t in _walk(yaml.safe_load(path.read_text()))]
    return out


def _installs(task: dict) -> bool:
    module = _module(task)
    if module not in INSTALL:
        return False
    args = next(v for k, v in task.items() if _short(k) == module)
    return not (isinstance(args, dict) and args.get("state") in ("absent", "removed"))


def _args(task: dict, modules: set[str]):
    return next((v for k, v in task.items() if _short(k) in modules), None)


def _written(tasks) -> set[str]:
    """The paths the role writes with a literal dest."""
    return {str(a["dest"]) for _, t in tasks if isinstance(a := _args(t, WRITTEN), dict)
            and "dest" in a}


def _needs_guard(task: dict, written: set[str] = frozenset()) -> bool:
    module = _module(task)
    args = next((v for k, v in task.items() if _short(k) == module), None)
    link = _args(task, {"file"})
    if isinstance(link, dict) and link.get("state") == "link" and not link.get("force"):
        return str(link.get("src")) in written  # a dry run did not write the link's target
    if module in SERVICE:
        return isinstance(args, dict) and ("state" in args or "enabled" in args)
    return module in COMMAND and task.get("check_mode") is False


def _guarded_by(task: dict) -> set[str]:
    out: set[str] = set()
    for when in _whens(task):
        if match := GUARD.match(when):
            out |= set(WORD.findall(match.group(1)))
    return out


def _name(role: Path) -> str:
    return f"{role.parents[1].name}.{role.name}"


@pytest.mark.parametrize("role", ROLES, ids=_name)
def test_a_task_on_what_the_run_installs_is_guarded_in_check_mode(role):
    tasks = _tasks(role)
    if not any(_installs(t) for _, t in tasks):
        return
    registers = {t["register"] for _, t in tasks if isinstance(t.get("register"), str)}
    said = " ".join(w for _, t in tasks if _module(t) == "debug" for w in _whens(t)
                    if "ansible_check_mode" in w)
    unguarded, unknown, silent = [], [], []
    written = _written(tasks)
    for kind, task in tasks:
        if not _needs_guard(task, written):
            continue
        name = task.get("name", "?")
        names = _guarded_by(task) & registers
        if (_name(role), name) in EXEMPT:
            continue
        if not names:
            unguarded.append(f"{kind}: {name}")
            continue
        if _guarded_by(task) - registers - {"is", "changed", "or", "and", "default", "not"}:
            unknown.append(f"{kind}: {name}")
        silent += [f"{kind}: {name} ({n})" for n in sorted(names)
                   if not re.search(rf"\b{n}\b", said)]
    assert not unguarded, ("no `not (ansible_check_mode and <register> is changed)` guard "
                           "and no EXEMPT entry", unguarded)
    assert not unknown, ("a guard names a variable the role does not register", unknown)
    assert not silent, ("no check-mode debug task says what the real run does", silent)


def test_every_exemption_names_a_task_that_exists():
    present = {(_name(r), t.get("name")) for r in ROLES for _, t in _tasks(r)}
    assert set(EXEMPT) <= present, sorted(set(EXEMPT) - present)


def _secret_inputs(role: Path) -> set[str]:
    spec = role / "meta" / "argument_specs.yml"
    found: set[str] = set()

    def walk(options):
        for key, value in (options or {}).items():
            if isinstance(value, dict):
                if value.get("no_log"):
                    found.add(key)
                walk(value.get("options"))

    if spec.is_file():
        for entry in (yaml.safe_load(spec.read_text()).get("argument_specs") or {}).values():
            walk(entry.get("options"))
    for path in [*role.glob("vars/*.yml"), *role.glob("defaults/*.yml")]:
        for key, value in (yaml.safe_load(path.read_text()) or {}).items():
            if isinstance(value, str) and ("fundament.core.secret" in value
                                           or any(re.search(rf"\b{s}\b", value) for s in found)):
                found.add(key)
    return found


@pytest.mark.parametrize("role", ROLES, ids=_name)
def test_a_task_writing_a_secret_shows_no_diff(role):
    """A dry run passes --diff: a template, copy or line edit that writes a no_log input or a
    secret lookup carries no_log or diff: false (secret_file never returns a diff)."""
    secrets = _secret_inputs(role)
    words = re.compile(r"fundament\.core\.secret" + "".join(
        rf"|\b{re.escape(s)}\b" for s in sorted(secrets)))
    shown = []
    for _kind, task in _tasks(role):
        module = _module(task)
        if module not in WRITERS or task.get("no_log") or task.get("diff") is False:
            continue
        args = next(v for k, v in task.items() if _short(k) == module)
        text = yaml.safe_dump(args) + yaml.safe_dump(task.get("vars") or {})
        if module == "template" and isinstance(args, dict):
            source = role / "templates" / str(args.get("src", ""))
            text += source.read_text() if source.is_file() else ""
        if words.search(text):
            shown.append(task.get("name", "?"))
    assert not shown, shown


# fix-10: a registered result named like one of the role's own options replaces the option
# for the rest of the play (registered variables outrank role defaults and inventory), so a
# template then renders the result's dict where the option's value belongs. The first real
# run wrote such a dict into a timer's OnCalendar= and systemd refused the unit.
@pytest.mark.parametrize("role", ROLES, ids=_name)
def test_no_registered_result_shadows_an_option_of_its_role(role):
    spec = yaml.safe_load((role / "meta" / "argument_specs.yml").read_text()) or {}
    options = {name for entry in (spec.get("argument_specs") or {}).values()
               for name in (entry.get("options") or {})}
    registered = set()
    for folder in ("tasks", "handlers"):
        for path in (role / folder).glob("*.yml"):
            registered |= set(re.findall(r"^\s*register:\s*(\S+)", path.read_text(), re.M))
    assert not options & registered, sorted(options & registered)


# fix-14: ansible-core leaves a `\n` inside a Jinja string literal as two characters, so a
# `join('\n')` in a folded or single-quoted scalar wrote one line: a container's resolv.conf
# without a nameserver, an appliance's key file with every key on one line. Checked after
# YAML parsing, so a double-quoted scalar, whose `\n` YAML already turned into a newline, passes.
def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for value in node.values():
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


@pytest.mark.parametrize("role", ROLES, ids=_name)
def test_no_jinja_expression_relies_on_an_escaped_newline(role):
    hits = []
    for path in sorted(role.rglob("*.yml")):
        for text in _strings(yaml.safe_load(path.read_text()) or {}):
            for expr in re.findall(r"\{\{.*?\}\}|\{%.*?%\}", text, re.S):
                if "\\n" in expr:
                    hits.append(f"{path.relative_to(role)}: {expr[:60]}")
    assert not hits, hits
