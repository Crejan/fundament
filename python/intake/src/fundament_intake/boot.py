"""One boot of a host to a chosen place through its BMC: the network, the BIOS setup or the
UEFI shell.

Redfish first, through the enroll collection's client. For the network, BootNext on the IPv4
PXE entry whose device path carries the host's first boot MAC (the boot service knows the
host by it), so a board with many ports does not try them in firmware order; without such an
entry the generic one-time UEFI PXE override. Then a reset: On when off (a ForceRestart on
an off host fails on some BMCs), ForceRestart when on. When Redfish fails, ipmitool where it
has a word for the target: `chassis bootdev pxe|bios options=efiboot`, then power on or
reset; IPMI has no UEFI shell. The password reaches ipmitool through IPMI_PASSWORD, never
the command line.
"""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from fundament_model.entities import Site
from fundament_model.netboot import bmc_address, boot_set

from . import redfish
from .errors import BOOT, NO_BMC_INTERFACE, USAGE, IntakeError
from .events import Emit, Event, silent

# Where a boot can go: Redfish's BootSourceOverrideTarget, ipmitool's bootdev (None: IPMI has
# no word for it).
TARGETS = {"pxe": ("Pxe", "pxe"), "bios": ("BiosSetup", "bios"), "shell": ("UefiShell", None)}


@dataclass(frozen=True)
class BootOption:
    id: str
    name: str
    path: str
    enabled: bool
    order: int | None = None  # its place in BootOrder


@dataclass(frozen=True)
class BootResult:
    host: str
    to: str
    via: str  # redfish, ipmitool, or none for a listing
    boot_next: str | None  # the chosen PXE entry's reference
    calls: tuple[str, ...]
    options: tuple[BootOption, ...] = field(default=())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def override(to: str) -> dict[str, Any]:
    return {"Boot": {"BootSourceOverrideEnabled": "Once",
                     "BootSourceOverrideTarget": TARGETS[to][0],
                     "BootSourceOverrideMode": "UEFI"}}


def boot_options(rf: Any, system: dict[str, Any]) -> list[BootOption]:
    link = ((system.get("Boot") or {}).get("BootOptions") or {}).get("@odata.id")
    if not link:
        return []
    order = (system.get("Boot") or {}).get("BootOrder") or []
    out = []
    for member in rf.members(link):
        o = rf.get(member)
        ref = o.get("BootOptionReference") or o.get("Id")
        out.append(BootOption(str(ref), o.get("DisplayName") or "", o.get("UefiDevicePath") or "",
                              o.get("BootOptionEnabled", True),
                              order.index(ref) + 1 if ref in order else None))
    return out


def pxe_option(options: list[BootOption], mac: str | None) -> BootOption | None:
    """The IPv4 PXE entry whose UEFI device path names `mac`; device paths spell the MAC as
    MAC(30560F6B9B80,0x1)."""
    if not mac:
        return None
    want = mac.replace(":", "").replace("-", "").upper()
    for o in options:
        text = f"{o.name} {o.path}".upper()
        if want in o.path.upper() and "IPV6" not in text and ("PXE" in text or "IPV4" in text):
            return o
    return None


def reset_type(power_state: Any) -> str:
    return "On" if str(power_state).lower() == "off" else "ForceRestart"


def plan_redfish(path: str, system: dict[str, Any], etag: str | None, boot_next: str | None,
                 to: str) -> list[tuple[str, str, dict, dict]]:
    body = ({"Boot": {"BootSourceOverrideEnabled": "Once",
                      "BootSourceOverrideTarget": "UefiBootNext", "BootNext": boot_next}}
            if boot_next else override(to))
    reset = (system.get("Actions") or {}).get("#ComputerSystem.Reset", {}).get(
        "target", path.rstrip("/") + "/Actions/ComputerSystem.Reset")
    return [("PATCH", path, body, {"If-Match": etag} if etag else {}),
            ("POST", reset, {"ResetType": reset_type(system.get("PowerState"))}, {})]


def _redfish(host: str, address: str, logins: list[dict[str, str]], mac: str | None, to: str,
             list_only: bool, connect: redfish.Connect, emit: Emit) -> BootResult:
    rf = None
    for login in logins:
        candidate = connect(address, login["user"], login["password"])
        if candidate.logs_in():
            rf = candidate
            break
    if rf is None:
        raise IntakeError(BOOT, f"{address}: no login of {host} is accepted")
    path, system, etag = rf.system()
    options = boot_options(rf, system)
    chosen = pxe_option(options, mac) if to == "pxe" else None
    if list_only:
        return BootResult(host, to, "none", chosen.id if chosen else None, (), tuple(options))
    if to == "pxe" and not chosen and options:
        emit(Event("note", f"no IPv4 PXE entry for {mac or 'an unknown MAC'} among "
                   f"{len(options)} boot options; the generic PXE override"))
    calls = []
    for method, target, body, headers in plan_redfish(path, system, etag,
                                                     chosen.id if chosen else None, to):
        rf.request(method, target, body, headers)
        calls.append(f"{method} {target}")
        emit(Event("redfish", f"{method} {target}", {"body": body}))
    return BootResult(host, to, "redfish", chosen.id if chosen else None, tuple(calls),
                      tuple(options))


def _ipmitool(host: str, address: str, logins: list[dict[str, str]], to: str,
              run: Callable, emit: Emit) -> BootResult:
    bootdev = TARGETS[to][1]
    if not bootdev:
        raise IntakeError(BOOT, f"IPMI has no boot device for {TARGETS[to][0]}")
    last = None
    for login in logins:
        base = ["ipmitool", "-I", "lanplus", "-H", address, "-U", login["user"], "-E"]
        env = dict(os.environ, IPMI_PASSWORD=login["password"])
        calls: list[str] = []

        def call(*args: str, base=base, env=env, calls=calls) -> str:
            out = run(base + list(args), env=env, capture_output=True, text=True, check=True)
            calls.append(" ".join(args))
            emit(Event("ipmitool", " ".join(args)))
            return out.stdout

        try:
            call("chassis", "bootdev", bootdev, "options=efiboot")
            state = call("chassis", "power", "status")
            call("chassis", "power", "on" if "is off" in state.lower() else "reset")
            return BootResult(host, to, "ipmitool", None, tuple(calls))
        except (subprocess.CalledProcessError, FileNotFoundError) as exc:
            last = exc
    raise IntakeError(BOOT, f"ipmitool on {address} failed: {last}")


def boot(site: Site, host: str, to: str, logins: list[dict[str, str]], *, list_only: bool = False,
         connect: redfish.Connect = redfish.connect, run: Callable = subprocess.run,
         emit: Emit = silent) -> BootResult:
    """`logins` in the order to try them: the administrator password first, then the record."""
    if to not in TARGETS:
        raise IntakeError(USAGE, f"--to {to}: one of {', '.join(TARGETS)}")
    if host not in site.hosts:
        raise IntakeError(USAGE, f"no host {host}")
    address = bmc_address(site, host)
    if not address:
        raise IntakeError(NO_BMC_INTERFACE, f"{host} has no attachment on its bmc interface")
    if not logins:
        raise IntakeError(BOOT, f"{host}: no BMC login in the store")
    macs = boot_set(site, host)
    try:
        return _redfish(host, address, logins, macs[0] if macs else None, to, list_only,
                        connect, emit)
    except IntakeError:
        raise
    except Exception as exc:  # noqa: BLE001 - any Redfish failure falls back to IPMI
        if list_only or not TARGETS[to][1]:
            raise IntakeError(BOOT, f"redfish on {address} failed ({type(exc).__name__})"
                              ) from None
        emit(Event("fallback", f"redfish on {address} failed ({type(exc).__name__}); ipmitool"))
    return _ipmitool(host, address, logins, to, run, emit)
