"""Adoption: a new BMC machine into the model, as a plan.

Find the new BMC among the unreserved leases, identify the carton by the factory login that
works, read the machine over Redfish, pick its hardware row from the catalogue (board by
model text, then the CPU), lay out its interfaces (onboard by MAC offset from the BMC's,
every other reported port numbered after them), name it, and plan the host file, its
attachment rows (the uplink on the OS segment at the lowest free index, the BMC where its
lease sits) and the secret moves. The DHCP reservations and names are not written here: they
derive from the rows, and the network converge narrowed to the host writes them.
"""

from __future__ import annotations

import ipaddress
import json
import os
import re
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fundament_cli import yamledit
from fundament_model.entities import BMC_INTERFACE, HardwareProfile, Site
from fundament_model.query import serving
from fundament_model.resolve import site_addresses

from . import discover as disc
from . import names as pools
from . import redfish
from .errors import (
    BMC_MAC,
    CPU_VARIANT,
    FACTORY,
    INDEX_TAKEN,
    NO_ADDRESS,
    NO_BMC,
    ONBOARD,
    RECORD_EXISTS,
    SEVERAL_BMCS,
    UNKNOWN_BOARD,
    USAGE,
    IntakeError,
)
from .events import Emit, Event, silent
from .leases import BMC_BOOT_S, LeaseSource, Snapshot
from .plan import FileChange, Plan, SecretChange, checked, read_text

RETRY_S = 15
ROOT_WAIT_S = BMC_BOOT_S + 30
FACTORY_REF = "site/bmc/factory"
ADDIN_PREFIX = "port"


@dataclass
class Deps:
    """What adoption reaches outside the model; tests and a front end pass stand-ins."""
    source: LeaseSource
    factory: Callable[[], str | None]  # the factory list's text, None when there is none
    record_exists: Callable[[str], bool]  # whether host/<name>/bmc-login holds a value
    connect: redfish.Connect = redfish.connect
    sleep: Callable[[float], None] = time.sleep
    clock: Callable[[], float] = time.monotonic
    now: int = field(default_factory=lambda: int(time.time()))
    fru: Callable[[str, dict], Any] | None = None  # None: ipmitool, where it is installed
    facts_dir: Path | None = None


@dataclass(frozen=True)
class Bmc:
    ip: str
    mac: str
    root: dict[str, Any]


@dataclass(frozen=True)
class NicRow:
    name: str
    mac: str | None  # None: an onboard port the BMC did not report
    expected: str | None  # an onboard port's MAC by offset
    description: str
    uplink: bool = False


@dataclass(frozen=True)
class AdoptResult:
    adopted_as: str | None  # the new BMC is this host's already; nothing planned
    plan: Plan | None
    facts_record: str | None

    def to_dict(self) -> dict[str, Any]:
        return {"adopted_as": self.adopted_as, "facts_record": self.facts_record,
                "plan": self.plan.to_dict() if self.plan else None}


def mac_int(mac: str) -> int:
    return int(mac.lower().replace(":", "").replace("-", ""), 16)


def int_mac(value: int) -> str:
    raw = f"{value:012x}"
    return ":".join(raw[i:i + 2] for i in range(0, 12, 2))


# --- the BMC ----------------------------------------------------------------------------

def find_bmc(site: Site, snap: Snapshot, deps: Deps, bmc_ip: str | None, emit: Emit
             ) -> tuple[Bmc | None, str | None]:
    """(the one new BMC, None) or (None, the host whose BMC it is already)."""
    adopted = disc.bmc_macs(site)
    leases = {lease.ip: lease for lease in snap.leases}
    if bmc_ip:
        root = redfish.probe_root(deps.connect, bmc_ip)
        if root is None:
            raise IntakeError(NO_BMC, f"{bmc_ip}: no Redfish service root answers")
        lease = leases.get(bmc_ip)
        mac = lease.mac if lease else redfish.root_mac(root)
        if not mac:
            raise IntakeError(NO_BMC, f"{bmc_ip} holds no lease and its Redfish root names no "
                              "MAC")
        if mac in adopted:
            return None, adopted[mac]
        return Bmc(bmc_ip, mac, root), None
    segments = disc.searched_segments(site)
    candidates, _, every = disc.analyse(site, snap, segments, deps.now)
    pending = list(candidates)
    found: list[tuple[Any, dict]] = []
    start = deps.clock()
    while pending:
        waiting = []
        for c in pending:
            root = redfish.probe_root(deps.connect, c.ip)
            if root is not None:
                found.append((c, root))
            elif c.age_s + (deps.clock() - start) < ROOT_WAIT_S:
                waiting.append(c)
        pending = waiting
        if pending:
            emit(Event("waiting", "waiting for Redfish on " + " ".join(c.ip for c in pending)
                       + " (a BMC answers SSH before Redfish)",
                       {"ips": [c.ip for c in pending]}))
            deps.sleep(RETRY_S)
    if len(found) > 1:
        raise IntakeError(SEVERAL_BMCS, "several new BMCs answer Redfish; pass --bmc",
                          tuple(f"{c.ip} {c.mac}" for c, _ in found))
    if not found:
        hit = [adopted[r.mac] for r in every if r.mac in adopted and r.segment in segments]
        if hit:
            return None, hit[0]
        raise IntakeError(NO_BMC, f"no unreserved lease on {', '.join(segments)} answers "
                          "Redfish; `fundament discover` shows the leases")
    c, root = found[0]
    return Bmc(c.ip, c.mac, root), None


# --- the catalogue ----------------------------------------------------------------------

def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def match_hardware(site: Site, facts: redfish.Facts) -> HardwareProfile:
    """The one hardware row for the machine: its manufacturer the system's (where the BMC
    reports one; spacing and case aside, either within the other), its `model` text in the
    system's or a chassis's model, then the row whose CPU the BMC reports; a CPU-less row only
    where no row's CPU matches. Anything else stops: a host converged on the wrong row runs
    green on defaults."""
    texts = [facts.model.lower()] + [str(c.get("model") or "").lower() for c in facts.chassis]
    maker = _plain(facts.manufacturer)
    rows = [p for p in site.catalogue.hardware.values()
            if p.bmc and p.model and any(p.model.lower() in t for t in texts if t)
            and (not maker or not _plain(p.manufacturer) or _plain(p.manufacturer) in maker
                 or maker in _plain(p.manufacturer))]
    if not rows:
        boards = [p.name for p in site.catalogue.hardware.values() if p.bmc]
        raise IntakeError(UNKNOWN_BOARD, f"{facts.manufacturer or 'unknown maker'} model "
                          f"{facts.model!r} is no hardware row with a BMC "
                          f"(candidates: {', '.join(boards) or 'none'})")
    cpus = [c.lower() for c in facts.cpus]

    def cpu_matches(p: HardwareProfile) -> bool:
        cpu = site.catalogue.cpus.get(p.cpu or "")
        return bool(cpu and cpu.model and any(cpu.model.lower() in c for c in cpus))

    matched = [p for p in rows if cpu_matches(p)]
    if len(matched) == 1:
        return matched[0]
    agnostic = [p for p in rows if p.cpu is None]
    if not matched and len(agnostic) == 1:
        return agnostic[0]
    raise IntakeError(CPU_VARIANT, f"CPU {', '.join(facts.cpus) or 'unknown'} maps to no single "
                      f"hardware row of {facts.model!r} "
                      f"(candidates: {', '.join(p.name for p in rows)})")


def _addin_key(nic_id: str) -> tuple:
    m = redfish.OFFBOARD.fullmatch(nic_id)
    return (0, int(m.group(1)), int(m.group(2)), nic_id) if m else (1, 0, 0, nic_id)


def nic_rows(profile: HardwareProfile, facts: redfish.Facts, bmc_mac: str,
             prefix: str = ADDIN_PREFIX) -> list[NicRow]:
    """The board's onboard ports, each placed only where an `Onboard_*` interface reports its
    MAC; then every other reported port as <prefix><n> in (card, port) order. An onboard port
    the row does not name stops: the catalogue row is wrong for the board."""
    if not profile.onboard_nics:
        raise IntakeError(UNKNOWN_BOARD, f"hardware {profile.name} has no onboard_nics; the "
                          "catalogue row needs the board's ports by MAC offset")
    onboard = {n["mac"] for n in facts.nics if n["id"].startswith(redfish.ONBOARD)}
    rows = []
    for nic in profile.onboard_nics:
        expected = int_mac(mac_int(bmc_mac) + nic.offset)
        rows.append(NicRow(nic.name, expected if expected in onboard else None, expected,
                           nic.description or f"onboard port at offset {nic.offset}",
                           nic.uplink))
    named = {r.expected for r in rows}
    unknown = sorted(f"{n['id']} {n['mac']}" for n in facts.nics
                     if n["id"].startswith(redfish.ONBOARD) and n["mac"] not in named)
    if unknown:
        raise IntakeError(ONBOARD, f"the BMC reports onboard ports hardware {profile.name} does "
                          f"not name: {', '.join(unknown)}")
    pattern = re.compile(rf"{re.escape(prefix)}(\d+)")
    n = 1 + max((int(m.group(1)) for r in rows if (m := pattern.fullmatch(r.name))), default=-1)
    taken = {r.name for r in rows}
    for nic in sorted((x for x in facts.nics if not x["id"].startswith(redfish.ONBOARD)
                       and x["mac"] != bmc_mac and x["mac"] not in facts.bmc_macs),
                      key=lambda x: _addin_key(x["id"])):
        while f"{prefix}{n}" in taken:
            n += 1
        m = redfish.OFFBOARD.fullmatch(nic["id"])
        card = facts.addin.get(nic["id"])
        if card:
            port = int(m.group(2)) + 1 if m else card["index"] + 1
            description = f"{card['card']} port {port}, PCI {card['pci']}"
        else:
            description = f"{nic['id']}: no PCIe function links it, card unknown"
        rows.append(NicRow(f"{prefix}{n}", nic["mac"], None, description))
        taken.add(f"{prefix}{n}")
    return rows


# --- addresses --------------------------------------------------------------------------

def os_segment(site: Site, segment: str | None) -> str:
    """The segment the OS address is taken on: the one named, else the one searched segment
    a boot service serves, else the one searched segment of role internal."""
    searched = disc.searched_segments(site)
    if segment:
        if segment not in site.segments or not site.segments[segment].dhcp:
            raise IntakeError(USAGE, f"--segment {segment}: no segment with a pool")
        return segment
    addrs = site_addresses(site)
    booting = [s for s in searched if serving(site, addrs, s, lambda t: bool(t.boot_files))]
    if len(booting) == 1:
        return booting[0]
    internal = [s for s in searched if site.segments[s].role == "internal"]
    if len(internal) == 1:
        return internal[0]
    raise IntakeError(USAGE, f"no single OS segment among {', '.join(searched) or 'none'}; "
                      "pass --segment")


def free_index(site: Site, segment: str, snap: Snapshot) -> int:
    """The lowest index on `segment` that no row of any host (machine, container, device,
    retired or not), no reservation and no lease holds, outside a device's pool. Inside the
    DHCP pool is right: the model's pool keeps a leasing row's reservation inside."""
    seg = site.segments[segment]
    net = seg.prefix
    held = {r.index for r in site.rows if r.segment == segment}
    held |= {seg.gateway} if seg.gateway is not None else set()
    for ip in [r.ip for r in snap.reservations] + [lease.ip for lease in snap.leases]:
        try:
            addr = ipaddress.IPv4Address(ip)
        except ValueError:
            continue
        if addr in net:
            held.add(int(addr) - int(net.network_address))
    low, high = (seg.pool[1], seg.pool[2]) if seg.pool else (None, None)
    for index in range(1, net.num_addresses - 1):
        if index in held or (low is not None and low <= index <= high):
            continue
        return index
    raise IntakeError(NO_ADDRESS, f"segment {segment} has no free index")


def place(site: Site, ip: str, what: str) -> tuple[str, int]:
    addr = ipaddress.IPv4Address(ip)
    for name, seg in site.segments.items():
        if addr in seg.prefix:
            return name, int(addr) - int(seg.prefix.network_address)
    raise IntakeError(USAGE, f"{what}: {ip} is on no segment of the model")


# --- the files --------------------------------------------------------------------------

def _q(value: str) -> str:
    return json.dumps(value, ensure_ascii=True)


def host_text(name: str, cls: str, os_key: str | None, profile: HardwareProfile,
              facts: redfish.Facts, serial: str, board_serial: str | None, rows: list[NicRow],
              bmc_mac: str) -> str:
    lines = [f"# {facts.manufacturer} {facts.model}, carton {serial}; adopted by fundament adopt "
             "from its BMC's Redfish.".replace("\n", " "),
             "kind: machine"]
    if os_key:
        lines.append(f"os: {os_key}")
    lines += [f"classes: [{cls}]", f"hardware: {profile.name}", f"serial: {_q(serial)}"]
    if board_serial:
        lines.append(f"board_serial: {_q(board_serial)}")
    lines.append("interfaces:")
    for r in rows:
        entry = f"{{name: {r.name}, type: ethernet, mac: {_q(r.mac or '')}, " \
                f"description: {_q(r.description)}}}"
        if r.mac:
            lines.append(f"  - {entry}")
        else:
            lines += [f"  # TODO: the BMC did not report this port; expected {r.expected} by its "
                      "offset from the BMC's; `ip -br link` in rescue fills it.",
                      f"  # - {entry}"]
    lines.append(f"  - {{name: {BMC_INTERFACE}, type: ethernet, mac: {_q(bmc_mac)}, "
                 "description: \"the BMC's own port; no OS sees it\"}")
    return "\n".join(lines) + "\n"


def add_row(text: str | None, index: int, row: dict[str, Any], todo: str | None = None) -> str:
    """The attachment table with one row at its index, comments and order kept; a row that
    cannot lease yet is written as a comment with why."""
    data = yamledit.load(text) if text and text.strip() else None
    if data is None:
        data = yamledit.load("{}\n")
        data.fa.set_block_style()
    if index in data:
        raise IntakeError(INDEX_TAKEN, f"index {index} is taken already ({data[index]})")
    keys = list(data.keys())
    pos = next((i for i, k in enumerate(keys) if int(k) > index), len(keys))
    if todo is None:
        data.insert(pos, index, yamledit.flow(row))
        return yamledit.dump(data)
    out = yamledit.dump(data) if keys else ""
    body = ", ".join(f"{k}: {v}" for k, v in row.items())
    line = f"# {index}: {{{body}}}  # TODO: {todo}\n"
    if pos == len(keys):
        return out + line
    at = re.search(rf"(?m)^{keys[pos]}:", out)
    return out[:at.start()] + line + out[at.start():] if at else out + line


def drop_factory(text: str, serial: str) -> str | None:
    """The factory list without one carton, comments kept; None when it is empty after."""
    data = yamledit.load(text)
    for key in list(data.keys()):
        if str(key) == serial:
            del data[key]
    return yamledit.dump(data) if len(data) else None


def parse_factory(text: str | None) -> dict[str, dict[str, str]]:
    if text is None:
        raise IntakeError(FACTORY, f"no factory logins ({FACTORY_REF}): one entry per carton, "
                          "`<serial>: {user: ..., password: ...}`")
    data = yamledit.load(text)
    if not isinstance(data, dict):
        raise IntakeError(FACTORY, f"{FACTORY_REF}: a mapping of carton serial to "
                          "{user, password}")
    return {str(k): {"user": str((v or {}).get("user") or ""),
                     "password": str((v or {}).get("password") or "")}
            for k, v in data.items()}


def dump_record(facts_dir: Path | None, key: str, record: dict[str, Any]) -> str:
    folder = Path(facts_dir or tempfile.gettempdir())
    path = folder / f"intake-adopt-{re.sub(r'[^A-Za-z0-9.-]', '_', key)}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as out:
        out.write(json.dumps(record, indent=2, default=str) + "\n")
    return str(path)


# --- the DHCP step ----------------------------------------------------------------------

def dhcp_items(site: Site, provider: str, host: str) -> dict[str, list[dict[str, Any]]]:
    """The host's reservations and DNS overrides as the network converge derives them, by
    the same functions and uuids: what its narrowed run writes."""
    from fundament_model.bindings import bind_opnsense_converge

    bound = bind_opnsense_converge(site, provider)
    items, owned = bound["opnsense_converge_items"], bound["opnsense_converge_owned"]
    uuids = set(owned.get(host, ()))
    if not isinstance(items, dict):
        return {}
    return {area: [i for i in items.get(area, []) if i["uuid"] in uuids]
            for area in ("reservation", "host")}


def next_steps(site_dir: Path, site: Site, provider: str, name: str) -> tuple[str, ...]:
    s = str(site_dir)
    confirm = "" if site.hosts[provider].disposable else \
        f" -e opnsense_converge_target_confirmed={provider}"
    dhcp = (f"fundament play --site {s} network.opnsense_converge -e fundament_firewall={provider} "
            f"-e opnsense_converge_owner={name} --check, then without --check{confirm}"
            if "firewall" in site.hosts[provider].classes
            else f"the network converge of {provider}, the DHCP provider")
    return (
        f"commit the site ({s}) and the secret store",
        dhcp,
        f"fundament play --site {s} enroll.bmc_setup -e host={name}",
        f"fundament play --site {s} enroll.pxe_install -e host={name}",
        f"fundament boot --site {s} {name} --to pxe",
        f"fundament play --site {s} enroll.enroll -e host={name}",
        f"fundament converge --site {s} --limit {name}",
    )


# --- the run ----------------------------------------------------------------------------

def adopt(site_dir: Path, site: Site, deps: Deps, *, cls: str, name: str | None = None,
          pool: str | None = None, bmc_ip: str | None = None, serial: str | None = None,
          os_key: str | None = None, segment: str | None = None,
          addin_prefix: str = ADDIN_PREFIX, emit: Emit = silent) -> AdoptResult:
    if cls not in site.catalogue.classes:
        raise IntakeError(USAGE, f"--class {cls!r} is no class of the catalogue")
    if name is not None:
        pools.require_free(site, name)
    snap = deps.source.snapshot(deps.now)
    bmc, adopted_as = find_bmc(site, snap, deps, bmc_ip, emit)
    if adopted_as:
        emit(Event("adopted", f"the new BMC is {adopted_as}'s, adopted already; nothing to plan",
                   {"host": adopted_as}))
        return AdoptResult(adopted_as, None, None)
    emit(Event("bmc", f"BMC {bmc.ip} ({bmc.mac})", {"ip": bmc.ip, "mac": bmc.mac}))

    factory_text = deps.factory()
    factory = parse_factory(factory_text)
    adopted = {h.serial for h in site.hosts.values() if h.serial}
    record: dict[str, Any] = {"bmc_ip": bmc.ip, "lease_mac": bmc.mac, "root": bmc.root,
                              "responses": {}}
    key = bmc.ip
    try:
        who = redfish.identify(deps.connect, bmc.ip, factory, adopted, serial, deps.sleep,
                               emit, record["responses"])
        key = who.serial
        record["lockout"] = redfish.read_lockout(who.client)
        record["fru"] = (deps.fru or redfish.read_fru)(bmc.ip, who.login)
        record["serial_field"] = redfish.serial_location(who.client, who.systems,
                                                         record["fru"], who.serial)
        facts = redfish.read_facts(who.client, who.systems[0])
        record["facts"] = facts.to_dict()
        if facts.bmc_macs and bmc.mac not in facts.bmc_macs:
            raise IntakeError(BMC_MAC, f"the lease MAC {bmc.mac} is not among the BMC's own "
                              f"MACs {' '.join(facts.bmc_macs)}")
        profile = match_hardware(site, facts)
        rows = nic_rows(profile, facts, bmc.mac, addin_prefix)
    finally:
        record_path = dump_record(deps.facts_dir, key, record)
        emit(Event("facts-record", f"facts record: {record_path}", {"path": record_path}))
    for missing in facts.missing:
        emit(Event("note", f"the BMC reports no {missing}", {"missing": missing}))
    emit(Event("serial", f"the carton serial is in {record['serial_field']}"
               if record["serial_field"] else "no Redfish or FRU field carries the carton serial",
               {"field": record["serial_field"]}))

    name = name or pools.next_name(site, pool)
    if deps.record_exists(name):
        raise IntakeError(RECORD_EXISTS, f"host/{name}/bmc-login holds a value already")
    seg = os_segment(site, segment)
    index = free_index(site, seg, snap)
    bmc_seg, bmc_index = place(site, bmc.ip, f"{name}'s BMC")
    if any(r.segment == bmc_seg and r.index == bmc_index for r in site.rows):
        raise IntakeError(INDEX_TAKEN, f"{bmc_seg} index {bmc_index} (the BMC's lease) is a "
                          "row already")
    uplink = next((r for r in rows if r.uplink), None) or rows[0]
    bserial = redfish.board_serial(facts, (profile.bmc or {}).get("serial_field"))
    host_rel = f"hosts/{name}.yml"
    if read_text(site_dir, host_rel) is not None:
        raise IntakeError(USAGE, f"{host_rel} exists")
    files = [FileChange(host_rel, None, host_text(
        name, cls, os_key, profile, facts, who.serial, bserial, rows, bmc.mac))]
    tables: dict[str, str | None] = {}
    todo = None if uplink.mac else (f"{uplink.name} waits for its MAC in {host_rel}; a leased "
                                    "row needs one")
    for table_seg, at, row, why in ((seg, index, {"owner": name, "interface": uplink.name}, todo),
                                    (bmc_seg, bmc_index,
                                     {"owner": name, "interface": BMC_INTERFACE}, None)):
        rel = f"attachments/{table_seg}.yml"
        old = tables.get(rel, read_text(site_dir, rel))
        tables[rel] = add_row(old, at, row, why)
    files += [FileChange(rel, read_text(site_dir, rel), new) for rel, new in tables.items()]
    files_t = tuple(files)
    after = checked(site_dir, files_t)

    provider = disc.dhcp_provider(site, disc.searched_segments(site))
    try:
        items = dhcp_items(after, provider, name)
    except Exception as exc:  # noqa: BLE001 - the plan stands; the converge says it again
        items = {}
        emit(Event("note", f"the DHCP items do not derive: {exc}"))
    login = {"user": who.login["user"], "password": who.login["password"], "serial": who.serial}
    rest = drop_factory(factory_text or "", who.serial)
    secrets = (
        SecretChange(f"host/{name}/bmc-login", "record", False,
                     f"the factory login of carton {who.serial}",
                     json.dumps(login, sort_keys=True).encode()),
        SecretChange(FACTORY_REF, "text", True, f"the factory list without carton {who.serial}",
                     rest.encode() if rest is not None else None),
    )
    address = str(site.segments[seg].prefix.network_address + index)
    data = {"host": name, "class": cls, "hardware": profile.name, "serial": who.serial,
            "board_serial": bserial, "bmc": {"ip": bmc.ip, "mac": bmc.mac, "segment": bmc_seg,
                                              "index": bmc_index},
            "os": {"segment": seg, "index": index, "address": address,
                   "interface": uplink.name, "mac": uplink.mac},
            "interfaces": [r.__dict__ for r in rows], "dhcp_provider": provider,
            "dhcp_items": items}
    summary = (f"{name}: carton {who.serial}, {profile.name}, class {cls}, OS address {address} "
               f"on {seg}" + ("" if uplink.mac else f" (commented: no MAC for {uplink.name})"))
    return AdoptResult(None, Plan(site_dir, summary, files_t, secrets, data,
                                  next_steps(site_dir, after, provider, name)), record_path)
