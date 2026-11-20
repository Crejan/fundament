"""fundament-dns-zone-sync <service>: refresh one zone from its source and reload NSD.

Runs as a monitored job, so its exit status is the job's verdict and the stale-job alert is the
stale-zone alert. The zone is written whole and only when its records changed, checked by
`nsd-checkzone` before it replaces the served one, and reloaded through `nsd-control`, whose
literal `ok` is the proof the server took it. An adapter that fails, answers no list, or
answers nothing after a run that had records keeps the last good zone and fails the job: a
provider outage must not empty the site's names.
"""

from __future__ import annotations

import json
import os
import sys
import time
from typing import Any

from ..files import atomic_write
from ..log import journal
from ..metrics import metric, write_metrics
from ..process import run
from ..settings import SettingsError
from . import record, settings

CONFIG_DIR = "/etc/fundament/dns-zone"
ADAPTER_TIMEOUT = 120
CONTROL_TIMEOUT = 20
# SOA timers: no secondary transfers this zone, so only the negative TTL matters; it is the
# records' TTL, so a node that just came up is not denied for longer than one is cached.
SOA_REFRESH, SOA_RETRY, SOA_EXPIRE = 3600, 600, 86400

log = journal("fundament-dns-zone-sync")


class Refused(Exception):
    """The run keeps the zone as it is and fails."""


def adapter(driver: str) -> str:
    """The driver's adapter: a program of this kit, beside this one's interpreter."""
    return os.path.join(os.path.dirname(sys.executable), f"fundament-dns-source-{driver}")


def fetch(config_path: str, driver: str) -> list[tuple[str, str, str]]:
    result = run([adapter(driver), config_path], timeout=ADAPTER_TIMEOUT, limit=8 << 20)
    if not result.ok:
        why = "timed out" if result.timed_out else f"exit {result.returncode}"
        raise Refused(f"source {driver}: {why}: {result.stderr.strip() or 'no output'}")
    try:
        answer = json.loads(result.stdout)
    except ValueError as exc:
        raise Refused(f"source {driver}: no JSON on stdout: {exc}") from None
    if not isinstance(answer, list):
        raise Refused(f"source {driver}: answered {type(answer).__name__}, not a list")
    out = set()
    for raw in answer:
        row = record(raw)
        if isinstance(row, str):
            log.warning("skip %s", row)
        else:
            out.add(row)
    if answer and not out:
        raise Refused(f"source {driver}: none of {len(answer)} rows is a record")
    return sorted(out)


def render(cfg: dict[str, Any], rows: list[tuple[str, str, str]], serial: int) -> str:
    zone, ttl, ns = cfg["zone"], cfg["ttl"], cfg["nameserver"].rstrip(".")
    lines = [
        "; Managed by fundament (fundament-dns-zone-sync); every run replaces it.",
        f"$ORIGIN {zone}.",
        f"$TTL {ttl}",
        f"@ IN SOA {ns}. hostmaster.{zone}. ({serial} {SOA_REFRESH} {SOA_RETRY} "
        f"{SOA_EXPIRE} {ttl})",
        f"@ IN NS {ns}.",
    ]
    lines += [f"{name} IN {kind} {value}" for name, kind, value in rows]
    return "\n".join(lines) + "\n"


def _state(path: str) -> dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _control(cfg: dict[str, Any], *args: str) -> None:
    result = run(["nsd-control", "-c", cfg["nsd_conf"], *args], timeout=CONTROL_TIMEOUT)
    if not result.ok or result.stdout.strip() != "ok":
        raise Refused(f"nsd-control {' '.join(args)}: "
                      f"{(result.stdout + result.stderr).strip() or 'no answer'}")


def sync(service: str, config_dir: str = CONFIG_DIR) -> int:
    """The number of records the zone serves after the run; Refused keeps the last good one."""
    config_path = os.path.join(config_dir, f"{service}.json")
    cfg = settings(config_path)
    rows = fetch(config_path, cfg["driver"])
    state = _state(cfg["state_file"])
    before = [tuple(r) for r in state.get("records") or []]
    if not rows and before:
        raise Refused(f"source {cfg['driver']}: no records after {len(before)}; the last good "
                      "zone stays")
    if rows == before and os.path.exists(cfg["zone_file"]):
        return len(rows)
    serial = max(int(state.get("serial") or 0) + 1, int(time.time()))
    candidate = f"{cfg['zone_file']}.new"
    atomic_write(candidate, render(cfg, rows, serial))
    checked = run(["nsd-checkzone", cfg["zone"], candidate], timeout=CONTROL_TIMEOUT)
    if not checked.ok:
        os.unlink(candidate)
        raise Refused(f"nsd-checkzone refused the zone: "
                      f"{(checked.stdout + checked.stderr).strip() or 'no output'}")
    os.replace(candidate, cfg["zone_file"])
    _control(cfg, "reload", cfg["zone"])
    atomic_write(cfg["state_file"], json.dumps({"serial": serial, "records": rows}),
                 mode=0o600)
    log.info("%s: %d records, serial %d", cfg["zone"], len(rows), serial)
    return len(rows)


def _metrics(service: str, count: int) -> None:
    directory = os.environ.get("FUNDAMENT_METRICS_DIR")
    if not directory:
        log.warning("FUNDAMENT_METRICS_DIR is not set; no zone metric written")
        return
    write_metrics(os.path.join(directory, f"fundament_dns_zone_{service}.prom"), [
        metric("fundament_dns_zone_records", "Records the zone serves after its last good sync",
               count, {"service": service}),
        metric("fundament_dns_zone_last_success",
               "Unix time of the zone's last good sync", int(time.time()),
               {"service": service}),
    ])


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: fundament-dns-zone-sync <service>", file=sys.stderr)
        return 2
    try:
        count = sync(args[0])
    except (Refused, SettingsError, OSError) as exc:
        log.error("%s: %s", args[0], exc)
        return 1
    try:
        _metrics(args[0], count)
    except (OSError, ValueError) as exc:
        log.error("%s: metric not written: %s", args[0], exc)
    return 0
