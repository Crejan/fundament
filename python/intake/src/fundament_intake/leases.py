"""The lease source: what a DHCP provider has leased and reserved, and a probe of addresses
from the provider, which sits on every segment it serves.

`LeaseSource` is the interface; `OpnsenseKea` reads Kea on an OPNsense appliance over one
multiplexed SSH session. A second provider (another appliance, a DHCP server in a container)
is a second class with `snapshot(now)`, `probe(ips)` and `close()`.
"""

from __future__ import annotations

import ipaddress
import json
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from .errors import LEASE_SOURCE, IntakeError

# Unverified against the appliance when the reference shipped: the configctl action that
# prints the active leases as JSON. Anything else it prints falls back to the CSV.
KEA_LEASES_ACTION = "kea list leases4"
KEA_LEASE_FILE = "/var/db/kea/kea-leases4.csv"
CONFIG_XML = "/conf/config.xml"
MARK = "=== intake:"
# A BMC answers SSH about this long before Redfish after power-on.
BMC_BOOT_S = 180


@dataclass(frozen=True)
class Lease:
    ip: str
    mac: str
    hostname: str
    expire: int
    valid_lifetime: int


@dataclass(frozen=True)
class Reservation:
    mac: str
    ip: str
    hostname: str


@dataclass(frozen=True)
class Snapshot:
    leases: tuple[Lease, ...]
    reservations: tuple[Reservation, ...]
    source: str  # which reading the leases came from


@dataclass(frozen=True)
class Probe:
    ssh: bool
    https: bool
    redfish: bool


class LeaseSource(Protocol):
    name: str

    def snapshot(self, now: int) -> Snapshot: ...

    def probe(self, ips: list[str]) -> dict[str, Probe]: ...

    def close(self) -> None: ...


def norm_mac(mac: str) -> str:
    return str(mac).strip().lower().replace("-", ":")


def live_leases(rows: list, now: int) -> list[Lease]:
    """Active leases from lease records, one filter for every reading: the last record per
    address; state 0, a lifetime, not expired, a MAC (a declined lease has no MAC, a released
    one no lifetime)."""
    latest = {}
    for row in rows:
        if isinstance(row, dict):
            latest[row.get("address")] = row
    out = []
    for row in latest.values():
        try:
            lease = Lease(str(ipaddress.IPv4Address(str(row["address"]).strip())),
                          norm_mac(row["hwaddr"]),
                          str(row.get("hostname") or "").replace("&#x2c", ",").strip().rstrip("."),
                          int(row["expire"]), int(row.get("valid_lifetime", 1)))
        except (KeyError, TypeError, ValueError):
            continue
        if (str(row.get("state", "0")) == "0" and lease.valid_lifetime > 0
                and lease.expire > now and lease.mac):
            out.append(lease)
    return out


def parse_lease_csv(text: str, now: int) -> list[Lease]:
    rows, cols = [], None
    for line in text.splitlines():
        if not line.strip():
            continue
        if line.startswith("address,"):
            cols = line.strip().split(",")
        elif cols is not None:
            rows.append(dict(zip(cols, line.split(","), strict=False)))
    return live_leases(rows, now)


def parse_kea_action(text: str, now: int) -> list[Lease]:
    """Leases from the configctl action's JSON; [] when it printed anything else."""
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = next((data[k] for k in ("records", "rows", "leases")
                     if isinstance(data.get(k), list)), [])
    return live_leases(data, now) if isinstance(data, list) else []


def parse_reservations(text: str) -> list[Reservation]:
    """The reservations of OPNsense's Kea `<dhcp4>` block."""
    if not text.strip():
        return []
    root = ET.fromstring(f"<root>{text}</root>")
    return [Reservation(norm_mac(r.findtext("hw_address", "")),
                        r.findtext("ip_address", "").strip(), r.findtext("hostname", "").strip())
            for r in root.iter("reservation") if r.findtext("hw_address")]


def split_sections(text: str) -> dict[str, str]:
    parts, name, buf = {}, None, []
    for line in text.splitlines():
        if line.startswith(MARK):
            if name:
                parts[name] = "\n".join(buf)
            name, buf = line[len(MARK):].strip(), []
        elif name:
            buf.append(line)
    return parts


def fetch_script() -> str:
    # Only Kea's dhcp4 block leaves the appliance: the full export carries private keys.
    return "\n".join([
        f"echo '{MARK}action'",
        f"configctl {KEA_LEASES_ACTION} 2>/dev/null",
        f"echo '{MARK}csv'",
        f"for f in {KEA_LEASE_FILE}.2 {KEA_LEASE_FILE}.1 {KEA_LEASE_FILE}; do",
        "  [ -f \"$f\" ] && cat \"$f\"",
        "done",
        f"echo '{MARK}config'",
        "awk '/<Kea>/{k=1} k && /<dhcp4[ >]/{f=1} f{print} f && /<\\/dhcp4>/{exit}' "
        f"{CONFIG_XML}",
        f"echo '{MARK}end'",
        "",
    ])


def probe_script(ips: list[str]) -> str:
    lines = []
    for ip in ips:
        ip = str(ipaddress.IPv4Address(ip))  # lease data never reaches the shell unchecked
        lines += [
            "ssh=0; https=0; rf=0",
            f"nc -z -w 1 {ip} 22 >/dev/null 2>&1 && ssh=1",
            f"nc -z -w 1 {ip} 443 >/dev/null 2>&1 && https=1",
            f"[ $https = 1 ] && curl -ks -m 4 https://{ip}/redfish/v1 2>/dev/null"
            " | grep -q RedfishVersion && rf=1",
            f"echo \"PROBE {ip} $ssh $https $rf\"",
        ]
    return "\n".join(lines) + "\n"


def parse_probe(text: str) -> dict[str, Probe]:
    out = {}
    for line in text.splitlines():
        f = line.split()
        if len(f) == 5 and f[0] == "PROBE":
            out[f[1]] = Probe(f[2] == "1", f[3] == "1", f[4] == "1")
    return out


class SshRunner:
    """Runs a sh script on the provider; one master connection serves every call. The
    target is an SSH destination the operator's own configuration resolves."""

    def __init__(self, target: str) -> None:
        self.target = target
        # Short path: a ControlPath over about 104 bytes fails, and macOS's TMPDIR is long.
        self.dir = tempfile.mkdtemp(prefix="intake-", dir="/tmp")
        self.opts = ["-o", "BatchMode=yes", "-o", "ControlMaster=auto",
                     "-o", f"ControlPath={self.dir}/%C", "-o", "ControlPersist=60"]

    def __call__(self, script: str) -> str:
        try:
            proc = subprocess.run(["ssh", *self.opts, self.target, "sh -s"], input=script,
                                  capture_output=True, text=True, timeout=300)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise IntakeError(LEASE_SOURCE, f"ssh {self.target}: {exc}") from None
        if proc.returncode != 0:
            raise IntakeError(LEASE_SOURCE, f"ssh {self.target} failed ({proc.returncode}): "
                              f"{proc.stderr.strip()}")
        return proc.stdout

    def close(self) -> None:
        subprocess.run(["ssh", *self.opts, "-O", "exit", self.target], capture_output=True)
        shutil.rmtree(self.dir, ignore_errors=True)


class OpnsenseKea:
    """Kea on the OPNsense appliance, read over one multiplexed SSH connection."""

    def __init__(self, target: str, runner: Callable[[str], str] | None = None) -> None:
        self.name = target
        self.runner = runner or SshRunner(target)

    def snapshot(self, now: int) -> Snapshot:
        parts = split_sections(self.runner(fetch_script()))
        leases, source = parse_kea_action(parts.get("action", ""), now), "configctl"
        if not leases:
            leases, source = parse_lease_csv(parts.get("csv", ""), now), "csv"
        return Snapshot(tuple(leases), tuple(parse_reservations(parts.get("config", ""))),
                        source)

    def probe(self, ips: list[str]) -> dict[str, Probe]:
        return parse_probe(self.runner(probe_script(ips))) if ips else {}

    def close(self) -> None:
        close = getattr(self.runner, "close", None)
        if close:
            close()


# The provider's class -> its lease source. A site's DHCP provider of another kind needs a
# driver here first.
DRIVERS: dict[str, Callable[[str], LeaseSource]] = {"firewall": OpnsenseKea}
