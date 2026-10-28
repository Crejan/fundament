"""The unseal check of LUKS tpm2 slots (`fundament-disk-unseal`).

For every crypto_LUKS device, every clevis tpm2 slot: `clevis luks pass` decrypts the
slot's key into this process, and `cryptsetup open --test-passphrase` proves that key
opens the slot, without a mapping (disk-encryption trap 9). The key never leaves the
process: it is neither printed, logged, written nor returned, which an Ansible task
could not promise (design note D7). Writes a report for the converge and the unseal
gauge for observability; a zero exit of `pass` alone proves nothing.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .files import atomic_write
from .log import journal
from .metrics import Metric, metric, render_metrics
from .process import Result, run

STATES = ("unsealing", "stale", "unbound", "no_tpm")
STATE = "fundament_disk_unseal_state"
CHECKED = "fundament_disk_unseal_checked_timestamp_seconds"
TIMEOUT_SEC = 60.0
TPM_NODE = "/dev/tpmrm0"
PCR_ROOT = "/sys/class/tpm/tpm0"
_SLOT = re.compile(r"(?P<slot>[0-9]+): (?P<pin>[a-z0-9]+) .*")
_PCR_BANK = re.compile(r"sha(1|256|384|512)")
_PCR_IDS = re.compile(r"[0-9]{1,2}(,[0-9]{1,2})*")

_log = logging.getLogger("fundament-disk-unseal")


class Disks:
    """The binaries the check runs and the paths it reads; main uses the host's own."""

    def __init__(self, binaries: Mapping[str, str] | None = None, *, tpm_node: str = TPM_NODE,
                 pcr_root: str = PCR_ROOT) -> None:
        self.binaries = {"blkid": "blkid", "lsblk": "lsblk", "clevis": "clevis",
                         "cryptsetup": "cryptsetup", **(binaries or {})}
        self.tpm_node, self.pcr_root = tpm_node, pcr_root

    def run(self, argv: list[str], input: str | None = None) -> Result:
        return run([self.binaries[argv[0]], *argv[1:]], timeout=TIMEOUT_SEC, input=input)


def _lines(result: Result) -> list[str]:
    return [ln.strip() for ln in result.stdout.splitlines() if ln.strip()]


def luks_devices(disks: Disks) -> list[str]:
    """Every crypto_LUKS device; blkid exits 2 when it finds none."""
    result = disks.run(["blkid", "-t", "TYPE=crypto_LUKS", "-o", "device"])
    if result.ok:
        return _lines(result)
    if result.started and not result.timed_out and result.returncode == 2:
        return []
    raise RuntimeError(f"blkid failed (exit {result.returncode}): {result.stderr.strip()}")


def _clevis_tokens(disks: Disks, device: str) -> int | None:
    """How many clevis tokens the LUKS2 header holds; None where cryptsetup cannot say
    (a LUKS1 header, a failure)."""
    dump = disks.run(["cryptsetup", "luksDump", "--dump-json-metadata", device])
    if not dump.ok:
        return None
    try:
        tokens = json.loads(dump.stdout).get("tokens", {})
    except (ValueError, AttributeError):
        return None
    return sum(1 for t in tokens.values() if isinstance(t, dict) and t.get("type") == "clevis")


def tpm2_slots(disks: Disks, device: str) -> list[int]:
    """The device's clevis tpm2 slots. clevis exits non-zero both without a binding and on
    a failure; only a header with no clevis token reads as "no slot". Anything else is a
    failure: read as "no slot" it would bind one more keyslot every converge."""
    result = disks.run(["clevis", "luks", "list", "-d", device])
    if not result.ok:
        if _clevis_tokens(disks, device) == 0:
            return []
        raise RuntimeError(f"{device}: clevis luks list failed (exit {result.returncode}"
                           f"{', timed out' if result.timed_out else ''}) and the header "
                           "does not show the device unbound; nothing is decided")
    out = []
    for line in _lines(result):
        found = _SLOT.fullmatch(line)
        if found and found["pin"] == "tpm2":
            out.append(int(found["slot"]))
    return out


def slot_unseals(disks: Disks, device: str, slot: int) -> bool:
    """Whether the slot's tpm2 pin unseals a key that opens that very slot."""
    unsealed = disks.run(["clevis", "luks", "pass", "-d", device, "-s", str(slot)])
    if not unsealed.ok or not unsealed.stdout:
        return False
    key = unsealed.stdout
    try:
        opened = disks.run(["cryptsetup", "open", "--test-passphrase", "--key-file=-",
                            "-S", str(slot), device], input=key)
    finally:
        del key, unsealed
    return opened.ok


def device_state(slots: list[dict[str, Any]], tpm: bool) -> str:
    if not tpm:
        return "no_tpm"
    if any(s["state"] == "unsealing" for s in slots):
        return "unsealing"
    return "stale" if slots else "unbound"


def pcr_values(disks: Disks, bank: str, ids: str) -> dict[str, str]:
    out = {}
    for pcr in ids.split(","):
        try:
            out[pcr] = Path(disks.pcr_root, f"pcr-{bank}", pcr).read_text().strip()
        except OSError:
            continue
    return out


def check(disks: Disks, bank: str, ids: str) -> dict[str, Any]:
    """The report: every LUKS device with its UUID, whether it backs /, its tpm2 slots
    and their state; whether the host has a TPM; the bound bank's PCR values."""
    tpm = os.path.exists(disks.tpm_node)
    devices = []
    for device in luks_devices(disks):
        uuid = disks.run(["blkid", "-s", "UUID", "-o", "value", device])
        mounts = disks.run(["lsblk", "-n", "-r", "-o", "MOUNTPOINT", device])
        slots = []
        for slot in tpm2_slots(disks, device) if tpm else []:
            state = "unsealing" if slot_unseals(disks, device, slot) else "stale"
            _log.info("%s slot %s: %s", device, slot, state)
            slots.append({"slot": slot, "state": state})
        devices.append({"device": device, "uuid": uuid.stdout.strip() if uuid.ok else "",
                        "root": "/" in _lines(mounts), "slots": slots,
                        "state": device_state(slots, tpm)})
    return {"devices": devices, "tpm": tpm, "pcrs": pcr_values(disks, bank, ids) if tpm else {}}


def metrics(report: Mapping[str, Any], now: float) -> list[Metric]:
    out = []
    for dev in report["devices"]:
        label = dev["uuid"] or dev["device"]
        out += [metric(STATE, "One-hot unseal state of a LUKS device's tpm2 binding.",
                       1 if dev["state"] == s else 0, {"device": label, "state": s})
                for s in STATES]
    if not report["devices"]:
        out.append(metric(STATE, "One-hot unseal state of a LUKS device's tpm2 binding.", None))
    out.append(metric(CHECKED, "Unix time of the last unseal check (at converge).", now))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-disk-unseal", description=__doc__)
    parser.add_argument("--report", required=True, help="the JSON report to write")
    parser.add_argument("--metric", help="the textfile to write the gauge to")
    parser.add_argument("--pcr-bank", required=True, help="the bank of the product's pin")
    parser.add_argument("--pcr-ids", required=True, help="the PCRs of the product's pin")
    args = parser.parse_args(argv)
    journal("fundament-disk-unseal")
    if not _PCR_BANK.fullmatch(args.pcr_bank) or not _PCR_IDS.fullmatch(args.pcr_ids):
        _log.error("--pcr-bank %r / --pcr-ids %r out of grammar", args.pcr_bank, args.pcr_ids)
        return 2
    try:
        report = check(Disks(), args.pcr_bank, args.pcr_ids)
    except RuntimeError as exc:
        # The converge reads the report: an error there stops the role naming the device.
        _log.error("%s", exc)
        os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
        atomic_write(args.report, json.dumps({"error": str(exc)}) + "\n", mode=0o644)
        return 1
    os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
    atomic_write(args.report, json.dumps(report, sort_keys=True) + "\n", mode=0o644)
    if args.metric:
        atomic_write(args.metric, render_metrics(metrics(report, time.time())), mode=0o644)
    print(" ".join(f"{d['device']}={d['state']}" for d in report["devices"]) or "no-luks",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
