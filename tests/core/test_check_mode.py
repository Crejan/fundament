"""Every role survives a dry run on a fresh host, and a dry run's diff shows no secret.

This reads every role's task files; `test_check_mode_runs.py` runs some in check mode.

On a fresh host a dry run only announces what the run installs and writes. A `systemd`/`service`
task that enables, starts, stops, restarts or reloads a unit the run brings (or a `systemctl` it
asks in check mode) fails with `Could not find the requested service`, a command run in check
mode (`check_mode: false`) finds no program, the iptables module no `iptables`, and a package of
a vendor source the dry run did not write is unknown to apt. Such a task, and such a handler,
carries the guard `not (ansible_check_mode and <register> is changed)` over the register of the
install, of the unit file or of a look at the host, and a `debug` task in check mode says what
the real run does. On a converged host nothing reports a change and the task runs in check mode
too, so a restart still shows. A task whose unit or program is there before the role runs is
listed in EXEMPT with the reason.

A role that installs nothing is held to the same for its services and for each program it asks in
check mode that is not among HOST_PROGRAMS: another role of the run may be what installs it.

What it does not see: a path a task reads or downloads into that only the run creates, an
account a command switches to, and a state another role of the same run establishes.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
PRODUCT = ROOT / "collections" / "ansible_collections" / "fundament"
ROLES = tuple(sorted(p for c in PRODUCT.iterdir()
                     if not c.name.startswith(".") and (c / "roles").is_dir()
                     for p in (c / "roles").iterdir()
                     if p.is_dir() and not p.name.startswith(".")))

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
IPTABLES = {"iptables"}
# The fact fundament.linux.apt_source sets where it changed a source.
SOURCE_CHANGED = "apt_source_changed"
# What a guard may say besides the names it asks about.
OPERATORS = {"is", "changed", "skipped", "or", "and", "default", "not"}

# What a host has before a run touches it: the base system's and a Proxmox VE node's.
HOST_PROGRAMS = {"date", "find", "findmnt", "ldd", "lsblk", "ssh-keygen", "resolvectl",
                 "/usr/sbin/sshd", "pct", "qm", "pvecm", "pvesh", "pveam", "pve-firewall", "zfs",
                 "zpool"}

_LISTED = "only for a guest `incus list` named; a dry run of a node without incus names none"
_NO_PROGRAM = "failed_when false: a missing program reads as not installed"
_ONBOARD = "the playbook onboard runs it on the directory server a converge built, never a converge"

# (<collection>.<role>, task name): why its unit or program exists before the role runs.
EXEMPT: dict[tuple[str, str], str] = {
    **{("virt.incus_container", name): _LISTED for name in (
        "Read the run state of {{ _ct.name }}", "Read the devices of {{ _ct.name }}",
        "Read the MAC of {{ _ct.name }}", "Read the disk devices of {{ _ct.name }}",
        "Wait for {{ _ct.name }} to have booted", "Check python3 in {{ _ct.name }}",
        "Read the root key in {{ _ct.name }}", "Check the SSH server in {{ _ct.name }}",
        "Check the sshd drop-in in {{ _ct.name }}",
        "Check that sshd is enabled and running in {{ _ct.name }}",
        "Read the firewall state of {{ _ct.name }}")},
    **{("identity.directory_person", name): _ONBOARD for name in (
        "Cache an admin ticket", "Read the entry", "Read the profile's groups")},
    **{("storage.pack", f"{name} {{{{ pack_archive_found.name }}}} {where}"):
       "a pipeline of find, sort, xargs and sha256sum, the base system's"
       for name, where in (("Digest", "on the source"), ("Look for", "on the target"))},
    ("linux.host_kit", "Probe the installed uv version"): _NO_PROGRAM,
    ("network.wg_fallback_ssh", "Take the tick that shuts the door where the way in stands"):
        "the play's last task, never in a check run: the unit is the one the role placed earlier",
    ("observability.node_exporter", "Read the installed node_exporter version"): _NO_PROGRAM,
    ("observability.prometheus", "Read the installed prometheus version"): _NO_PROGRAM,
    ("cloud.booking", "Check that the state directory's mount point is mounted"):
        "mountpoint ships with util-linux, part of the base system",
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
    ("linux.local_accounts", "Read the expiry of the host's accounts"):
        "cut ships with coreutils; failed_when false: a read that fails is named",
    ("linux.ca_trust", "Restart the units that read the store"):
        "it loops over the units service_facts found on the host",
    ("linux.host_kit", "Restart {{ host_kit_unit }} when it runs on another build"):
        "only a unit with a running process",
    ("linux.host_kit", "Read the main pid of {{ host_kit_unit }}"):
        "systemctl show answers 0 for a unit it does not know",
    ("linux.ticket_sync", "Stop and disable the timer"):
        "it runs only when the stat found the timer's unit on the host",
    ("network.split_dns", "Restart systemd-resolved on a changed drop-in"):
        "the role requires a host that resolves through resolved's stub, so the unit runs",
    ("storage.zfs_pool", "Enable zfs-load-key"):
        "the unit ships with ZFS, on a host whose pool the operator created",
    ("virt.proxmox", "Install the libraries the free repositories are read with"):
        "python3-debian and python3-apt are Debian's own, no vendor source needed",
    ("virt.proxmox", "Install the node's packages"):
        "python3 and python3-proxmoxer are Debian's own, no vendor source needed",
    ("linux.unattended_updates", "Ask whether update-notifier-common has a candidate"):
        "apt-cache ships with apt",
    ("storage.backup", "Read the installed restic version"):
        "failed_when false: a missing restic reads as another version",
    ("storage.backup", "Stop the timers no entry accounts for"):
        "only timers found on the host",
    ("storage.backup", "Stop the kit's timers"):
        "only units found on the host, and never in check mode",
    ("storage.backup", "Stop the kit's runs"):
        "only units found on the host, and never in check mode",
    ("storage.backup", "Stop the runs no entry accounts for"):
        "only services found on the host",
    ("storage.backup", "Run the backup unit once now"):
        "only after a reprovision ran, never in check mode",
    ("storage.nfs_client", "Resolve the server of {{ nfs_client_item.key }}"):
        "getent ships with the C library",
    ("virt.proxmox_cluster", "Run the HA services where the cluster declares HA"):
        "the HA services ship with Proxmox VE, which proxmox converged",
    ("virt.proxmox", "Ensure the masquerade rules"):
        "iptables ships with Proxmox VE",
    ("virt.proxmox", "Ensure the forwards take the traffic"):
        "iptables ships with Proxmox VE",
    ("virt.proxmox", "Ensure the forwards answer through this host"):
        "iptables ships with Proxmox VE",
    ("virt.proxmox", "Disable the HA services"):
        "the HA services ship with Proxmox VE, the node's base",
    ("virt.proxmox", "Read the NAT table as it stands"):
        "iptables ships with Proxmox VE",
    ("virt.proxmox", "Read the rules to persist"):
        "iptables ships with Proxmox VE",
    ("virt.proxmox", "Read the NAT table as it stands, for the rule file"):
        "iptables ships with Proxmox VE",
    ("virt.proxmox", "Read the vendor:device ID of each passed-through device"):
        "pciutils ships with Proxmox VE",
    ("virt.proxmox_listeners", "Read postfix's interfaces"): _NO_PROGRAM,
    ("virt.proxmox_listeners", "proxmox_listeners: restart postfix"):
        "it runs only for a change the read of postconf found postfix there to make",
    ("cloud.cloud_hub_listener_check", "Read the listening sockets"):
        "it runs only when the stat found the kit's program on the host",
    ("edge.docs_portal", "Read the installed oauth2-proxy version"):
        "failed_when false: a missing program reads as not installed",
    ("network.ptp", "Stop and disable the instances of ports that no longer run PTP"):
        "it loops over unit links found on the host, so each unit exists",
    ("network.ikev2_responder", "Stop the timer of a revocation list"):
        "it runs only when the stat found the timer's unit on the host",
    ("identity.approval_broker", "Read the host's clock"):
        "date ships with coreutils, part of the base system",
    ("observability.alertmanager", "Read the installed alertmanager version"):
        "failed_when false: a missing program reads as not installed",
    ("observability.diag", "Read the effective sshd configuration"):
        "sshd is the base system's, set up by the ssh_server role",
    ("observability.diag", "Read sshd's view of the account"):
        "sshd is the base system's, set up by the ssh_server role",
    ("workstation.dcv_server", "Read the effective sshd configuration"):
        "sshd is on every managed host before the seat roles",
    ("edge.cert_receive", "Read the effective sshd configuration"):
        "sshd is the base system's, set up by the ssh_server role",
    ("cloud.node_anchor", "Read the effective sshd configuration"):
        "sshd is the base system's, set up by the ssh_server role",
    ("edge.acme_issuer", "Read each consumer's SSH host key"):
        "failed_when false: ssh-keyscan is the base system's openssh client",
    ("observability.pull_source", "Read the effective sshd configuration"):
        "sshd is the base system's, set up by the ssh_server role",
    ("observability.psu_exporter", "Look for an SMBus bridge to the supplies"):
        "find and grep are the base system's",
    ("observability.smart_exporter", "Disable smartd"):
        "it runs only when the stat found smartd's unit on the host",
    ("observability.smart_exporter", "Keep smartd on"):
        "it runs only when the stat found smartd's unit on the host",
    ("cloud.cloud_node_image", "Mask avahi (a public node needs no mDNS)"):
        "failed_when false: a host without avahi has nothing to mask",
    ("workstation.dcv_server", "Ask whether DCV is installed"):
        "dpkg-query ships with the base system",
    ("workstation.dcv_server", "Resolve the license endpoint"):
        "getent ships with the base system",
    ("workstation.nvidia_desktop", "List the installed packages"):
        "dpkg-query ships with the base system",
    ("workstation.nvidia_desktop", "Ask which driver is installed"):
        "the vendor installer brings nvidia-smi, no package; failed_when: false reads its absence"
        " as no driver",
    ("workstation.nvidia_desktop", "Ask whether the {{ nvidia_desktop_patch }} patch is applied"):
        "grep ships with the base system",
    ("workstation.realtime_tuning", "Stop irqbalance"):
        "the base system's unit; failed_when: false takes its absence as the wanted state",
    ("edge.acme_issuer", "Read the installed acme.sh version"):
        "failed_when false: a missing program reads as not installed",
    ("edge.acme_issuer", "Read the SANs of the existing certificates"):
        "failed_when false: a missing openssl reads as no certificate",
    ("virt.proxmox", "Look for the nag"): "grep ships with the base system",
    ("virt.proxmox", "Read the node config"): "pvenode ships with Proxmox VE",
    **{("virt.proxmox", name): "pvesubscription ships with Proxmox VE, which proxmox converged"
       for name in ("Read the node's subscription", "Read the node's subscription again")},
    ("virt.proxmox_firewall", "Ask whether pve-firewall runs where a guest is fenced"):
        "pve-firewall.service ships with Proxmox VE; a dry run of a node without it skips the task",
    ("virt.proxmox_cluster", "Read the cluster state"): "pvecm ships with Proxmox VE",
    ("virt.proxmox_cluster", "Resolve every member's name"): "getent ships with the C library",
    ("virt.proxmox_cluster", "Read the members present"): "pvecm ships with Proxmox VE",
    ("virt.proxmox_cluster", "Read the guests of a node about to join"):
        "pvesh ships with Proxmox VE",
    ("virt.proxmox_cluster", "Read the members present after the joins"):
        "pvecm ships with Proxmox VE",
    ("virt.proxmox_cluster", "Read the HA resources"): "ha-manager ships with Proxmox VE",
    ("virt.proxmox", "Ask whether Proxmox VE is installed"):
       "dpkg-query ships with the base system; failed_when false reads a missing package as none",
    **{("virt.proxmox_install", name): why for name, why in (
        ("Ask what the node's name resolves to", "getent ships with the C library"),
        ("Read whether Secure Boot is on", "od ships with coreutils"),
        ("Ask the hostname", "hostname ships with the base system"),
        ("Look for an instance setting that manages /etc/hosts or the hostname",
         "grep is the base system's"),
        ("Read the installed packages", "dpkg-query ships with the base system"),
        ("Read the installed packages again", "dpkg-query ships with the base system"),
        ("Read the IPv4 input policy", _NO_PROGRAM),
        ("Read the IPv6 input policy", _NO_PROGRAM),
        ("List the global IPv6 addresses", "ip ships with iproute2, part of the base system"),
        ("Record the address and the default route", "ip ships with iproute2"),
        ("Record the address and the default route again", "ip ships with iproute2"),
        ("Ask networkd about that interface",
         "networkctl ships with systemd; failed_when false reads its absence as not configured"),
        ("Ask which kernel runs", "uname ships with coreutils"),
        ("Read the head of /etc/hosts", "head ships with coreutils"),
        ("Ask which Proxmox units are failed",
         "systemctl ships with systemd; a unit that does not exist yet reads as not failed"),
        ("Ask which Proxmox units are enabled",
         "systemctl ships with systemd; a unit that does not exist yet reads as not enabled"),
        ("Start those units",
         "only the units read as failed a moment before, which a dry run does not start"))},
}


def _short(module: str) -> str:
    return module.removeprefix("ansible.builtin.").removeprefix("ansible.legacy.")


def _walk(items, outer: tuple = ()):
    """Every task, with the conditions of the blocks around it among its own."""
    for task in items or []:
        if not isinstance(task, dict):
            continue
        blocks = [task[k] for k in ("block", "rescue", "always") if k in task]
        if blocks:
            for block in blocks:
                yield from _walk(block, (*outer, *_whens(task)))
        else:
            yield {**task, "when": [*outer, *_whens(task)]} if outer else task


def _module(task: dict) -> str | None:
    for key in task:
        if _short(key) in INSTALL | SERVICE | COMMAND | WRITERS | IPTABLES | {"debug"}:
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


def _needs_guard(task: dict, written: set[str], installing: bool) -> bool:
    module = _module(task)
    args = next((v for k, v in task.items() if _short(k) == module), None)
    if module in SERVICE:  # in every role: the unit may be this run's, written or another role's
        return isinstance(args, dict) and ("state" in args or "enabled" in args)
    asks = module in COMMAND and task.get("check_mode") is False
    if asks and _program(task) == "systemctl":
        return True
    if not installing:
        return asks and _program(task) not in HOST_PROGRAMS
    link = _args(task, {"file"})
    if isinstance(link, dict) and link.get("state") == "link" and not link.get("force"):
        return str(link.get("src")) in written  # a dry run did not write the link's target
    return asks or module in IPTABLES


def _guarded_by(task: dict) -> set[str]:
    out: set[str] = set()
    for when in _whens(task):
        if match := GUARD.match(when):
            out |= set(WORD.findall(match.group(1)))
    return out


def _program(task: dict) -> str:
    args = _args(task, COMMAND)
    line = args.get("argv") or args["cmd"] if isinstance(args, dict) else args
    return str((line.split() if isinstance(line, str) else line)[0])


def _name(role: Path) -> str:
    return f"{role.parents[1].name}.{role.name}"


def _said(tasks) -> str:
    """The conditions of the check-mode debug tasks."""
    return " ".join(w for _, t in tasks if _module(t) == "debug" for w in _whens(t)
                    if "ansible_check_mode" in " ".join(_whens(t)))


@pytest.mark.parametrize("role", ROLES, ids=_name)
def test_a_task_on_what_the_run_installs_is_guarded_in_check_mode(role):
    tasks = _tasks(role)
    installing = any(_installs(t) for _, t in tasks)
    registers = {t["register"] for _, t in tasks if isinstance(t.get("register"), str)}
    said = _said(tasks)
    unguarded, unknown, silent = [], [], []
    written = _written(tasks)
    for kind, task in tasks:
        if not _needs_guard(task, written, installing):
            continue
        name = task.get("name", "?")
        names = _guarded_by(task) & (registers | {SOURCE_CHANGED})
        if (_name(role), name) in EXEMPT:
            continue
        if not names:
            unguarded.append(f"{kind}: {name}")
            continue
        index = (task.get("loop_control") or {}).get("index_var")
        if _guarded_by(task) - registers - {SOURCE_CHANGED, index} - OPERATORS:
            unknown.append(f"{kind}: {name}")
        silent += [f"{kind}: {name} ({n})" for n in sorted(names)
                   if not re.search(rf"\b{n}\b", said)]
    assert not unguarded, ("no `not (ansible_check_mode and <register> is changed)` guard "
                           "and no EXEMPT entry", unguarded)
    assert not unknown, ("a guard names a variable the role does not register", unknown)
    assert not silent, ("no check-mode debug task says what the real run does", silent)


def _stale_reads(role: Path) -> list[str]:
    """A read of live state (`check_mode: false`) under a guard, which a task of the same file
    that writes under that guard too has not been asked about: the dry run does not write it, so
    the read, and the assertion on it, see the state before the run's own change."""
    out = []
    for path in sorted((role / "tasks").glob("*.yml")):
        items = list(_walk(yaml.safe_load(path.read_text())))
        for i, task in enumerate(items):
            guards = {w for w in _whens(task) if GUARD.match(w)}
            if _module(task) not in COMMAND or task.get("check_mode") is not False or not guards:
                continue
            for earlier in items[:i]:
                if _module(earlier) in WRITERS and guards & set(_whens(earlier)) \
                        and str(earlier.get("register")) not in _guarded_by(task):
                    if (_name(role), task.get("name")) not in STALE_OK:
                        out.append(f"{path.name}: {task.get('name')} (after {earlier.get('name')})")
    return out


STALE_OK: dict[tuple[str, str], str] = {
    **{("linux.site_role", name): "the task is the inner check run, which the writers before it "
                                  "prepare"
       for name in ("Run the role in check mode",
                    "Run the role against the play target in check mode")},
    **{("linux.ufw_base", name): "ufw's dry run and status do not read /etc/default/ufw"
       for name in ("Ask ufw which of the host's rules it would add",
                    "Read whether the firewall is active")},
    ("observability.diag", "Derive the entrance"):
        "the program derives it from the installed environment, not from the sudoers file",
}


def test_every_stale_read_exemption_names_a_read_that_exists():
    present = {(_name(r), t.get("name")) for r in ROLES for _, t in _tasks(r)}
    assert set(STALE_OK) <= present, sorted(set(STALE_OK) - present)


@pytest.mark.parametrize("role", ROLES, ids=_name)
def test_a_read_of_live_state_in_check_mode_asks_about_each_write_before_it(role):
    """What a dry run does not write, a read of the host does not show: the guard of the read
    names the register of every writer of its file that the same guard skips. Whether a writer
    changes the state the read asks about is not decidable here, so each one is named."""
    assert not _stale_reads(role), ("the guard does not name the register of a task it also "
                                    "skips", _stale_reads(role))


def _after_a_source(role: Path):
    """The installs that follow an include of apt_source in their file: a role installs what its
    source brings in the file that adds it, its prerequisites before it."""
    for path in sorted((role / "tasks").glob("*.yml")):
        added = False
        for task in _walk(yaml.safe_load(path.read_text())):
            include = _args(task, {"include_role", "import_role"})
            if isinstance(include, dict) and include.get("name") == "fundament.linux.apt_source":
                added = True
            elif added and _installs(task):
                yield task


@pytest.mark.parametrize("role", ROLES, ids=_name)
def test_an_install_from_a_vendor_source_is_guarded_in_check_mode(role):
    """A dry run does not write the source, so apt knows no such package."""
    said = _said(_tasks(role))
    unguarded, silent = [], []
    for task in _after_a_source(role):
        name = task.get("name", "?")
        if (_name(role), name) in EXEMPT:
            continue
        if SOURCE_CHANGED not in _guarded_by(task):
            unguarded.append(name)
        elif not any(re.search(rf"\b{n}\b", said)
                     for n in (SOURCE_CHANGED, str(task.get("register")))):
            silent.append(name)
    assert not unguarded, (f"no guard over {SOURCE_CHANGED} and no EXEMPT entry", unguarded)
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


# A registered result named like one of the role's own options replaces the option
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


# ansible-core leaves a `\n` inside a Jinja string literal as two characters, so a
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


# ansible-core skips a command or shell task in check mode, so a dry run of a node
# reported nothing for its containers while the real run re-synced, rebooted and re-firewalled
# them. A command that changes state (its changed_when is not constantly false, and it does not
# run in check mode) is announced by the task right before it in the same list: a `debug` whose
# `when` is `ansible_check_mode` plus the command's own conditions (a `not ansible_check_mode`
# aside), over the same loop and the same vars those conditions read, with `changed_when: true`
# so the recap counts what the real run changes. A handler is held to nothing: it runs on a
# change the dry run already shows, and check mode prints it as notified. A command with
# `creates` or `removes` needs none either: check mode reports it as changed where it would run.
# Where the debug can ask the program what it would do (ufw's own dry run), its changed_when is
# that answer instead of `true`. Anything else is listed in SILENT with the reason.
_BIRTH_KEY = ("its block runs outside check mode only, for a guest the run created, with an always "
              "that removes the node's copy; a dry run skips a guest it did not create, and the "
              "create's announcement names the key")
_NODE_SWITCH = ("its block runs outside check mode only, on a switch the run makes; the debug "
                "before the block says what the real run switches on, under the timer")
SILENT: dict[tuple[str, str], str] = {
    **{("enroll.meshcentral", name):
       "its block runs outside check mode only; the debug before the block announces it on "
       "the block's condition"
       for name in ("Install the locked tree", "Apply the product's patch, or refuse the release",
                    "Put the new tree in its place")},
    ("edge.zulip", "Make the organisation where there is none, and the missing bots"):
        "its block runs outside check mode only; the debug before the block says what the "
        "real run makes",
    ("cloud.verda_provision", "Make the throwaway host key"):
        "its block runs outside check mode only, with an always that removes the controller's "
        "copy of the private half; the debug after the order says that the instance is born "
        "with such a key",
    ("virt.lxc_container", "Save the firewall state of {{ _ct.name }}"):
        "the reset's announcement names the state hash it records",
    ("network.mesh_peer", "Bring it up with the host's DNS choice"):
        "announced with the down before it, on the same condition",
    ("network.network_interfaces", "Apply netplan (async, survives SSH drop)"):
        "its block runs outside check mode only; the debug before the block announces it on the "
        "block's condition",
    ("edge.cert_receive", "Install the pair and reload where it differs"):
        "its block runs outside check mode only; the debug before the block announces it on the "
        "block's condition",
    ("observability.diag", "Install the wheel"):
        "announced with the venv before it, under the include's condition",
    ("observability.node_exporter", "Admit the scrape source at boot (firewalld)"):
        "announced per source with the runtime rule before it, on the same loop and condition",
    ("workstation.nvidia_desktop", "Restore the library the NVENC patch changed"):
        "announced with the NVENC patch after it, whose debug names the -r",
    ("workstation.nvidia_desktop", "Restore the library the FBC patch changed"):
        "announced with the FBC patch after it, whose debug names the -r",
    ("workstation.nvidia_desktop", "Run the installer"):
        "announced with the block's first step, the debug before it",
    ("workstation.nvidia_desktop", "Return to the graphical target"):
        "the always half of the announced install sequence",
    ("virt.incus_container", "Save the firewall state of {{ _ct.name }}"):
        "the reset's announcement names the state hash it records",
    ("virt.lxc_container", "Push the slot key into {{ _ct.name }}"): _BIRTH_KEY,
    ("virt.lxc_container",
     "Write the committed half into {{ _ct.name }} and restart sshd on the key"): _BIRTH_KEY,
    ("virt.incus_container", "Push the slot key into {{ _ct.name }}"): _BIRTH_KEY,
    ("virt.incus_container",
     "Write the committed half into {{ _ct.name }} and restart sshd on the key"): _BIRTH_KEY,
    ("virt.proxmox_firewall", "Start the revert timer of the datacenter"): _NODE_SWITCH,
    ("virt.proxmox_firewall", "Start the revert timer of the node's input"): _NODE_SWITCH,
    ("virt.proxmox_firewall", "Stop the revert timer, the node answers"): _NODE_SWITCH,
    ("storage.nfs_server", "Retrieve the existing key"):
        "announced with the principal's add, under the block's condition",
    ("storage.nfs_server", "Generate the first key"):
        "announced with the principal's add; it runs only when the retrieve failed",
    ("identity.freeipa_server", "Ensure the ACL covers every user"):
        "announced with the CA ACL's creation before it",
    ("identity.freeipa_server", "Bind the profile to its ACL"):
        "announced with the CA ACL's creation before it",
    ("identity.freeipa_server", "Offline - bind the interfaces"):
        "announced in order by the offline pre-stage debug before the default zone",
    ("identity.freeipa_server", "Offline - open the base services, 636 not among them"):
        "announced in order by the offline pre-stage debug before the default zone",
    ("identity.freeipa_server", "Offline - accept 636 from the sources (priority -20)"):
        "announced in order by the offline pre-stage debug before the default zone",
    ("identity.freeipa_server", "Offline - drop all other 636 (priority -10)"):
        "announced in order by the offline pre-stage debug before the default zone",
    ("identity.freeipa_server", "Restart IPA against the restored files"):
        "announced with ipa-restore before it",
    ("linux.disk_encryption", "Bind a tpm2 slot with the product's PCR pin"):
        "the role ends in check mode before it, after saying so",
    ("linux.disk_encryption", "Change the install passphrase to the host's"):
        "the role ends in check mode before it, after saying so",
    ("linux.disk_encryption", "Unbind the old tpm2 slots"):
        "the role ends in check mode before it, after saying so",
    ("linux.host_kit",
     "Install the wheels of the {{ host_kit_env_name }} environment without resolving"):
        "announced with the environment sync before it, same condition",
    ("linux.host_kit", "Publish the build-info metric"):
        "writes only when the text differs; it follows the environment build the dry run announces",
    ("linux.site_role", "Run the role"):
        "its counterpart is the task before it, the inner play run with --check",
    ("linux.site_role", "Run the role against the play target"):
        "its counterpart is the task before it, the inner play run with --check",
    ("workstation.place", "Import the seats"):
        "a dry run writes no import file to ask about; the debug after the file says the real "
        "run imports where place reports a change",
    ("workstation.seat_manager", "Unpack the build, sync it and switch to it"):
        "a dry run builds nothing to compare; the debug before the build says the real run "
        "deploys when the content differs",
}


def _lists(items):
    """Every task list of a file, blocks' lists included."""
    items = [t for t in items or [] if isinstance(t, dict)]
    yield items
    for task in items:
        for key in ("block", "rescue", "always"):
            if key in task:
                yield from _lists(task[key])


def _changes_state(task: dict) -> bool:
    if _module(task) not in COMMAND or task.get("check_mode") is False:
        return False
    args = _args(task, COMMAND)
    if isinstance(args, dict) and ("creates" in args or "removes" in args):
        return False
    changed = task.get("changed_when")
    return not (changed is False or str(changed).strip().lower() == "false")


def _announces(debug: dict, task: dict) -> bool:
    said = debug.get("changed_when")
    if _module(debug) != "debug" or said is None or str(said).strip().lower() == "false":
        return False
    whens = sorted(w for w in _whens(task)
                   if w != "not ansible_check_mode" and not GUARD.match(w))
    if sorted(_whens(debug)) != sorted([*whens, "ansible_check_mode"]):
        return False
    if debug.get("loop") != task.get("loop") or debug.get("with_items") != task.get("with_items"):
        return False
    read = set(WORD.findall(" ".join(whens)))
    own, said = task.get("vars") or {}, debug.get("vars") or {}
    return all(said.get(k) == v for k, v in own.items() if k in read)


def _unannounced(role: Path) -> list[str]:
    out = []
    for path in sorted((role / "tasks").glob("*.yml")):
        for items in _lists(yaml.safe_load(path.read_text())):
            for i, task in enumerate(items):
                if not _changes_state(task) or (_name(role), task.get("name")) in SILENT:
                    continue
                if i == 0 or not _announces(items[i - 1], task):
                    out.append(f"{path.name}: {task.get('name')}")
    return out


@pytest.mark.parametrize("role", ROLES, ids=_name)
def test_a_dry_run_announces_every_command_that_changes_state(role):
    assert not _unannounced(role), ("no check-mode debug right before it with the same "
                                    "conditions and no SILENT entry", _unannounced(role))


def test_every_silent_entry_names_a_command_that_changes_state():
    present = {(_name(r), t.get("name")) for r in ROLES
               for kind, t in _tasks(r) if kind == "tasks" and _changes_state(t)}
    assert set(SILENT) <= present, sorted(set(SILENT) - present)
