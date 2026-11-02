"""nfsd's per-client state for the textfile collector, which node_exporter does not expose.

Reads /proc/fs/nfsd/clients/*/{info,states} and pool_stats. `states` is walked under nfsd locks,
hence the slow tier. The file goes when nfsd is not loaded, so alerts see absence, not old data.
The source port in `address` churns on every remount, so clients are labelled by the bare address;
the name is a free-text field, so it falls back to the address.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .metrics import Metric, metric, write_metrics

ROOT = Path("/proc/fs/nfsd")
_HOST = re.compile(r"[A-Za-z0-9_-]+")
_INFO_FIELDS = {"clientid": "id", "address": "address", "status": "status", "name": "name",
                "seconds from last renew": "renew", "callback state": "callback",
                "admin-revoked states": "revoked"}
_POOL_FAMILIES = (("packets_arrived", 1), ("sockets_enqueued", 2), ("threads_woken", 3),
                  ("threads_timedout", 4))
_PER_CLIENT = (("client_states", "total", "NFSv4 states held by the client (open + deleg + lock)."),
               ("client_opens", "opens", "NFSv4 open states held by the client."),
               ("client_delegations", "delegations", "NFSv4 delegations held by the client."),
               ("client_locks", "locks", "NFSv4 lock states held by the client."),
               ("client_last_renew_seconds", "renew",
                "Seconds since the client last renewed its lease."),
               ("client_admin_revoked_states", "revoked",
                "NFSv4 states administratively revoked for the client."))


@dataclass(frozen=True)
class Client:
    labels: dict[str, str]
    status: str
    callback: str
    renew: int
    revoked: int
    total: int
    opens: int
    delegations: int
    locks: int


def _number(text: str | None) -> int:
    return int(text) if text and text.isdigit() else 0


def _read(path: Path) -> str | None:
    """A client may leave between the listing and the read."""
    try:
        return path.read_text(errors="replace")
    except OSError:
        return None


def parse_info(text: str) -> dict[str, str]:
    out = {}
    for line in text.splitlines():
        key, sep, value = line.partition(": ")
        if sep and key in _INFO_FIELDS:
            out[_INFO_FIELDS[key]] = value.strip().strip('"')
    return out


def client_of(info: dict[str, str], states: str) -> Client:
    address = info.get("address", "").rpartition(":")[0] or info.get("address", "")
    short = info.get("name", "").rpartition(" ")[2].partition(".")[0]
    lines = states.splitlines()
    return Client(
        {"client": short if _HOST.fullmatch(short) else address, "addr": address,
         "clientid": info.get("id") or "unknown"},
        info.get("status") or "unknown", info.get("callback", ""), _number(info.get("renew")),
        _number(info.get("revoked")), sum(line.startswith("- 0x") for line in lines),
        sum("{ type: open" in line for line in lines),
        sum("{ type: deleg" in line for line in lines),
        sum("{ type: lock" in line for line in lines))


def clients(root: Path) -> list[Client]:
    out = []
    for path in sorted((root / "clients").glob("*/info")):
        text = _read(path)
        info = parse_info(text) if text else {}
        if info:
            out.append(client_of(info, _read(path.parent / "states") or ""))
    return out


def _pool_metrics(text: str | None) -> Iterable[Metric]:
    if text is None:
        return
    rows = [line.split() for line in text.splitlines() if not line.startswith("#")]
    rows = [row for row in rows if len(row) >= 5]
    for name, column in _POOL_FAMILIES:
        family = f"nfsd_pool_{name}_total"
        spelled = name.replace("_", "-")
        yield metric(family, f"nfsd pool stat {spelled}.", None, kind="counter")
        for row in rows:
            yield metric(family, f"nfsd pool stat {spelled}.", _number(row[column]),
                         {"pool": row[0]}, kind="counter")


def metrics(found: list[Client], pool_stats: str | None, now: float) -> list[Metric]:
    out = [metric("nfsd_exporter_run_timestamp_seconds",
                  "Unix timestamp of the last nfsd exporter run.", int(now)),
           metric("nfsd_clients_total", "Number of NFSv4 clients known to nfsd.", len(found))]
    text = "NFSv4 client metadata (always 1)."
    out.append(metric("nfsd_client_info", text, None))
    out += [metric("nfsd_client_info", text, 1, {**c.labels, "status": c.status}) for c in found]
    for family, attribute, text in _PER_CLIENT:
        out.append(metric(f"nfsd_{family}", text, None))
        out += [metric(f"nfsd_{family}", text, getattr(c, attribute), c.labels) for c in found]
    # The courteous server keeps an expired client's state up to 24 h: a dead one squats unseen.
    text = "Client lease has expired and is retained in courtesy state (1) or not (0)."
    out.append(metric("nfsd_client_courtesy", text, None))
    out += [metric("nfsd_client_courtesy", text, int(c.status == "courtesy"), c.labels)
            for c in found]
    # Callback down on a live client: the server revokes delegations it cannot recall.
    text = "NFSv4 backchannel to the client is UP (1) or not (0)."
    out.append(metric("nfsd_client_callback_up", text, None))
    out += [metric("nfsd_client_callback_up", text, int(c.callback == "UP"), c.labels)
            for c in found]
    out += _pool_metrics(pool_stats)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-nfsd-exporter", description=__doc__)
    parser.add_argument("--out", required=True, help="the textfile to write")
    args = parser.parse_args(argv)
    if not (ROOT / "clients").is_dir():
        with contextlib.suppress(FileNotFoundError):
            os.unlink(args.out)
        return 0
    write_metrics(args.out, metrics(clients(ROOT), _read(ROOT / "pool_stats"), time.time()))
    return 0
