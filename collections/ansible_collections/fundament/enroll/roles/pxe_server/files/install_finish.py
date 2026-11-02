#!/usr/bin/env python3
"""The last steps of an autoinstall, run in the target by a late-command.

  tpm-bind    bind the LUKS device to the TPM with the install passphrase,
              the PCR set the disk_encryption role binds at enrolment. Without a TPM, or
              when the bind fails, it says so and exits 0: the first boot then
              asks for the passphrase at the console and enroll binds.
  boot-order  disk first, network second, the rest after. With --required
              (the PXE profile) it exits non-zero when no disk entry exists: the
              PXE flag stays until enroll, so a host that boots the network
              first would install again. Without it, it says so and exits 0.

Stdlib only: it runs on the target's python3 before anything else is there.
"""

import argparse
import json
import os
import re
import subprocess
import sys

ENTRY = re.compile(r"^Boot([0-9A-Fa-f]{4})(\*?)\s+(.*)$")
NETWORK = re.compile(r"MAC\(|IPv4\(|IPv6\(|Uri\(|(?i:\bpxe\b|network|http)")
DISK = re.compile(r"(?i)File\(\\EFI\\ubuntu\\")


def tpm_pin(bank, ids):
    """The clevis tpm2 pin, the JSON disk_encryption passes."""
    return json.dumps({"pcr_bank": bank, "pcr_ids": ids}, separators=(",", ":"))


def luks_device():
    out = subprocess.run(["blkid", "-t", "TYPE=crypto_LUKS", "-o", "device"],
                         capture_output=True, text=True).stdout.split()
    return out[0] if out else None


def tpm_bind(key, bank, ids):
    if not any(os.path.exists(p) for p in ("/dev/tpmrm0", "/dev/tpm0")):
        print("install-finish: no TPM device, LUKS stays passphrase-only until enroll")
        return 0
    device = luks_device()
    if device is None:
        print("install-finish: no LUKS device, nothing to bind")
        return 0
    result = subprocess.run(
        ["clevis", "luks", "bind", "-y", "-k", "-", "-d", device, "tpm2", tpm_pin(bank, ids)],
        input=key, capture_output=True, text=True)
    if result.returncode != 0:
        print("install-finish: tpm2 bind of %s failed (rc %d), enroll binds: %s"
              % (device, result.returncode, result.stderr.strip()))
        return 0
    print(f"install-finish: {device} bound to tpm2 {tpm_pin(bank, ids)}")
    return 0


def parse(text):
    """(boot_order, {num: path-and-label}) from `efibootmgr -v`."""
    order, entries = [], {}
    for line in text.splitlines():
        if line.startswith("BootOrder:"):
            order = [n.strip().upper() for n in line.split(":", 1)[1].split(",") if n.strip()]
            continue
        match = ENTRY.match(line)
        if match:
            entries[match.group(1).upper()] = match.group(3)
    return order, entries


def disk_first(text):
    """The new BootOrder, or None when no disk entry exists."""
    order, entries = parse(text)
    known = order + [n for n in sorted(entries) if n not in order]
    disk = [n for n in known if n in entries and DISK.search(entries[n])]
    if not disk:
        return None
    net = [n for n in order if n not in disk and NETWORK.search(entries.get(n, ""))]
    rest = [n for n in order if n not in disk and n not in net]
    return disk + net + rest


def boot_order(required):
    text = subprocess.run(["efibootmgr", "-v"], capture_output=True, text=True,
                          check=required).stdout
    new = disk_first(text)
    if new is None:
        print("install-finish: no \\EFI\\ubuntu boot entry, BootOrder unchanged",
              file=sys.stderr)
        return 1 if required else 0
    result = subprocess.run(["efibootmgr", "-o", ",".join(new)], capture_output=True, text=True)
    if result.returncode != 0:
        print("install-finish: efibootmgr -o {} failed: {}".format(",".join(new), result.stderr.strip()),
              file=sys.stderr)
        return 1 if required else 0
    print("install-finish: BootOrder {}".format(",".join(new)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="step", required=True)
    bind = sub.add_parser("tpm-bind")
    bind.add_argument("--key", required=True)
    bind.add_argument("--pcr-bank", required=True)
    bind.add_argument("--pcr-ids", required=True)
    order = sub.add_parser("boot-order")
    order.add_argument("--required", action="store_true")
    args = parser.parse_args(argv)
    if args.step == "tpm-bind":
        return tpm_bind(args.key, args.pcr_bank, args.pcr_ids)
    return boot_order(args.required)


if __name__ == "__main__":
    sys.exit(main())
