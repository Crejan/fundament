"""A BMC over Redfish, through the enroll collection's client (the one the bmc_setup modules
use, imported through ansible's collection loader): the service root, which factory login
works, and the machine's facts.

AMI BMCs lock the account after a few refused logins: logins are paced, three refusals in a
row stop the run, and the carton the operator names is tried first and alone.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import warnings
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .errors import LOCKOUT, NO_LOGIN, REDFISH, IntakeError
from .events import Emit, Event

LOCKOUT_401 = 3
AUTH_PAUSE_S = 2
LOCKOUT_FIELDS = ("AccountLockoutThreshold", "AccountLockoutDuration",
                  "AccountLockoutCounterResetAfter")
ONBOARD = "Onboard_"
OFFBOARD = re.compile(r"Offboard_(\d+)_(\d+)")

_lock = threading.Lock()
_loaded: dict[str, Any] = {}


def client_module() -> Any:
    """The enroll collection's `bmc_redfish` module of this release."""
    with _lock:
        if "module" not in _loaded:
            from ansible.plugins.loader import init_plugin_loader

            from fundament_cli.converge.release import collection_root

            with warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)  # a second init only warns
                init_plugin_loader([str(collection_root())])
            from ansible_collections.fundament.enroll.plugins.module_utils import bmc_redfish

            _loaded["module"] = bmc_redfish
        return _loaded["module"]


def connect(address: str, user: str | None = None, password: str | None = None) -> Any:
    return client_module().Redfish(address, user, password)


def http_error() -> type[Exception]:
    return client_module().HTTPError


Connect = Callable[..., Any]


class Recorder:
    """A client that keeps every response for the facts record."""

    def __init__(self, client: Any, responses: dict[str, Any]) -> None:
        self.client, self.responses = client, responses

    def get(self, path: str) -> dict[str, Any]:
        try:
            body = self.client.get(path)
        except Exception as exc:
            self.responses[path] = {"error": getattr(exc, "code", type(exc).__name__)}
            raise
        self.responses[path] = body
        return body

    def members(self, path: str) -> list[str]:
        return [m["@odata.id"] for m in self.get(path).get("Members", [])]


def probe_root(connect: Connect, ip: str) -> dict[str, Any] | None:
    try:
        body = connect(ip).get("/redfish/v1")
    except Exception:  # noqa: BLE001 - any failure means "not (yet) a Redfish service"
        return None
    return body if isinstance(body, dict) and "RedfishVersion" in body else None


def _strings(value: Any, prefix: str = ""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from _strings(v, f"{prefix}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _strings(v, f"{prefix}[{i}]")
    elif isinstance(value, str):
        yield prefix.lstrip("."), value


def root_mac(root: dict[str, Any]) -> str | None:
    """The BMC's MAC where a vendor's Oem block in the service root reports one."""
    for path, value in _strings(root.get("Oem") or {}):
        if path.rsplit(".", 1)[-1].lower() == "macaddress" and value.strip():
            return value.strip().lower().replace("-", ":")
    return None


@dataclass
class Identified:
    serial: str
    login: dict[str, str]
    client: Recorder
    systems: list[str]


def identify(connect: Connect, ip: str, factory: dict[str, dict[str, str]], adopted: set[str],
             first: str | None, sleep: Callable[[float], None], emit: Emit,
             responses: dict[str, Any]) -> Identified:
    """The carton behind the BMC: the one factory entry whose login works. `first` (the
    carton at hand) is tried first and, when it works, alone; otherwise every entry not
    adopted yet, sorted. A non-401 error stops; three 401s in a row stop before the BMC
    locks the account; two working logins stop (the factory list is wrong)."""
    from .errors import FACTORY

    if first is not None:
        if first not in factory:
            raise IntakeError(FACTORY, f"serial {first} has no factory login")
        if first in adopted:
            raise IntakeError(FACTORY, f"serial {first} is adopted already")
    HTTPError = http_error()
    tried: list[str] = []
    failures = 0
    hits: list[tuple[str, dict, Recorder, list[str], dict]] = []
    order = ([first] if first else []) + [k for k in sorted(factory) if k != first]
    for serial in order:
        if serial in adopted:
            continue
        login = factory[serial] or {}
        if not login.get("user") or not login.get("password"):
            raise IntakeError(FACTORY, f"factory entry {serial} needs user and password")
        if tried:
            sleep(AUTH_PAUSE_S)
        own: dict[str, Any] = {}
        rec = Recorder(connect(ip, login["user"], login["password"]), own)
        tried.append(serial)
        try:
            systems = rec.members("/redfish/v1/Systems")
        except HTTPError as exc:
            if exc.code != 401:
                raise IntakeError(REDFISH, f"{ip}: HTTP {exc.code} on /redfish/v1/Systems "
                                  f"with the login of {serial}") from None
            failures += 1
            emit(Event("login-refused", f"{ip}: the login of {serial} is refused",
                       {"serial": serial}))
            if failures >= LOCKOUT_401:
                raise IntakeError(LOCKOUT, f"{ip}: {failures} logins refused in a row "
                                  f"({', '.join(tried[-failures:])}); stopping before the BMC "
                                  "locks the account; name the carton at hand with --serial"
                                  ) from None
            continue
        failures = 0
        hits.append((serial, login, rec, systems, own))
        if serial == first:
            break
    if len(hits) > 1:
        raise IntakeError(FACTORY, f"{ip}: the logins of {', '.join(h[0] for h in hits)} all "
                          "work; carton passwords are unique, so the factory list is wrong")
    if not hits:
        raise IntakeError(NO_LOGIN, f"{ip}: no factory login works (tried: "
                          f"{', '.join(tried) or 'none'})")
    serial, login, rec, systems, own = hits[0]
    responses.update(own)
    rec.responses = responses
    emit(Event("identified", f"{ip} is carton {serial}", {"serial": serial}))
    return Identified(serial, login, rec, systems)


def read_lockout(rec: Recorder) -> dict[str, Any] | None:
    try:
        service = rec.get("/redfish/v1/AccountService")
    except Exception:  # noqa: BLE001 - informational only
        return None
    return {k: service.get(k) for k in LOCKOUT_FIELDS}


def read_fru(ip: str, login: dict[str, str], run: Callable = subprocess.run) -> Any:
    """[[field, value], ...] of `ipmitool fru print`, None without ipmitool, or {error}.
    The password goes through the environment, never the command line."""
    if not shutil.which("ipmitool"):
        return None
    try:
        proc = run(["ipmitool", "-I", "lanplus", "-H", ip, "-U", login["user"], "-E",
                    "fru", "print"], env=dict(os.environ, IPMI_PASSWORD=login["password"]),
                   capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"error": type(exc).__name__}
    if proc.returncode != 0:
        return {"error": (proc.stderr.strip().splitlines() or [f"rc {proc.returncode}"])[0]}
    return [[k.strip(), v.strip()] for k, sep, v in
            (line.partition(" : ") for line in proc.stdout.splitlines()) if sep and k.strip()]


def serial_location(rec: Recorder, systems: list[str], fru: Any, serial: str) -> str | None:
    """Where, if anywhere, the BMC carries the carton serial: informational only, since the
    carton serial need not be programmed into the BMC."""
    want = serial.strip().lower()
    bodies = []
    for path in systems:
        try:
            bodies.append((path, rec.get(path)))
        except Exception:  # noqa: BLE001
            pass
    try:
        bodies += [(p, rec.get(p)) for p in rec.members("/redfish/v1/Chassis")]
    except Exception:  # noqa: BLE001
        pass
    for path, body in bodies:
        for name, value in _strings(body):
            if value.strip().lower() == want:
                return f"{path}#{name}"
    if isinstance(fru, list):
        return next((f"FRU#{k}" for k, v in fru if v.strip().lower() == want), None)
    return None


@dataclass
class Facts:
    manufacturer: str
    model: str
    system_serial: str | None
    bios: str | None
    chassis: list[dict[str, Any]]  # {model, serial, oem}
    cpus: list[str]
    bmc_macs: list[str]
    nics: list[dict[str, str]]  # {id, mac}
    addin: dict[str, dict[str, Any]]  # interface id -> {pci, card, index}
    missing: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items()}


def _nics(rec: Recorder, collection: str) -> list[dict[str, str]]:
    out = []
    for path in rec.members(collection):
        body = rec.get(path)
        mac = body.get("PermanentMACAddress") or body.get("MACAddress")
        if mac:
            out.append({"id": str(body.get("Id") or path.rsplit("/", 1)[-1]),
                        "mac": str(mac).strip().lower().replace("-", ":")})
    return out


def pci_address(device_id: str) -> str:
    """`00_0B_00` -> `00:0b.0`, bus/device/function; any other Id as it is."""
    try:
        bus, dev, fn = (int(x, 16) for x in device_id.split("_"))
    except ValueError:
        return device_id
    return f"{bus:02x}:{dev:02x}.{fn:x}"


def _addin_cards(rec: Recorder, collection: str, cards: dict[str, dict[str, Any]]) -> None:
    """PCIeDevice -> PCIeFunctions -> Links.EthernetInterfaces: an interface does not link
    back to its device, and `$expand` is ignored."""
    for path in rec.members(collection):
        device = rec.get(path)
        links = (device.get("Links") or {}).get("PCIeFunctions")
        functions = ([f["@odata.id"] for f in links] if links is not None
                     else rec.members(device["PCIeFunctions"]["@odata.id"])
                     if device.get("PCIeFunctions") else [])
        maker, model = (str(device.get(k) or "").strip() for k in ("Manufacturer", "Model"))
        card = model if maker.lower() in model.lower() else f"{maker} {model}".strip()
        index = 0
        for fpath in functions:
            for iface in (rec.get(fpath).get("Links") or {}).get("EthernetInterfaces") or []:
                cards[iface["@odata.id"].rstrip("/").rsplit("/", 1)[-1]] = {
                    "pci": pci_address(str(device.get("Id") or path.rsplit("/", 1)[-1])),
                    "card": card or "unnamed card", "index": index}
                index += 1


def read_facts(rec: Recorder, system_path: str) -> Facts:
    """The machine as its BMC reports it; each collection it lacks is a note, not a stop."""
    missing: list[str] = []
    system = rec.get(system_path)
    chassis_paths: list[str] = []
    chassis: list[dict[str, Any]] = []
    try:
        chassis_paths = rec.members("/redfish/v1/Chassis")
        chassis = [rec.get(p) for p in chassis_paths]
    except Exception:  # noqa: BLE001
        missing.append("Chassis")
    cpus = {str((system.get("ProcessorSummary") or {}).get("Model") or "").strip()}
    try:
        cpus |= {str(rec.get(p).get("Model") or "").strip()
                 for p in rec.members(system["Processors"]["@odata.id"])}
    except Exception:  # noqa: BLE001
        missing.append("Processors")
    try:
        manager = rec.members("/redfish/v1/Managers")[0]
        bmc_macs = [n["mac"] for n in _nics(rec, rec.get(manager)["EthernetInterfaces"]
                                            ["@odata.id"])]
    except Exception:  # noqa: BLE001
        bmc_macs = []
        missing.append("Managers EthernetInterfaces")
    try:
        nics = _nics(rec, system["EthernetInterfaces"]["@odata.id"])
    except Exception:  # noqa: BLE001
        nics = []
        missing.append("Systems EthernetInterfaces")
    addin: dict[str, dict[str, Any]] = {}
    try:
        for path, body in zip(chassis_paths, chassis, strict=True):
            _addin_cards(rec, (body.get("PCIeDevices") or {}).get("@odata.id")
                         or path + "/PCIeDevices", addin)
    except Exception:  # noqa: BLE001
        missing.append("Chassis PCIeDevices")
    return Facts(
        manufacturer=str(system.get("Manufacturer") or ""), model=str(system.get("Model") or ""),
        system_serial=system.get("SerialNumber"), bios=system.get("BiosVersion"),
        chassis=[{"model": c.get("Model"), "serial": c.get("SerialNumber"),
                  "oem": c.get("Oem") or {}} for c in chassis],
        cpus=sorted(cpus - {""}), bmc_macs=bmc_macs, nics=nics, addin=addin, missing=missing)


def board_serial(facts: Facts, serial_field: str | None) -> str | None:
    """The board's serial from the vendor's Oem block of a Chassis (`<key>/<field>`)."""
    if not serial_field:
        return None
    key, _, name = serial_field.partition("/")
    for c in facts.chassis:
        value = ((c.get("oem") or {}).get(key) or {}).get(name)
        if value and str(value).strip():
            return str(value).strip()
    return None
