"""Tune the camera ports for GigE Vision: minimal coalescing, maximal rings, RPS over every CPU.

`ethtool -C/-G` and `rps_cpus` do not survive a reboot, so a oneshot re-applies them after the
ports come up. A port absent at boot is skipped; a setting the driver refuses is logged and the
rest still applied, since a camera port half-tuned beats one left at the driver's defaults.
"""

from __future__ import annotations

import argparse
import os
import re
from pathlib import Path

from .log import journal
from .process import run
from .settings import SettingsError, load_settings

SCHEMA = {
    "nics": list,
    "coalesce_usecs": (int, 0),
    "ring_max": (bool, False),
    "rps": (bool, False),
}
NET = Path("/sys/class/net")
TIMEOUT = 30.0

_log = journal("fundament-nic-tune")


def rps_mask(ncpu: int) -> str:
    """The rps_cpus mask of every CPU: comma-separated 32-bit words, most significant first."""
    words = []
    full, rem = divmod(ncpu, 32)
    if rem:
        words.append(format((1 << rem) - 1, "x"))
    words.extend(["ffffffff"] * full)
    return ",".join(words)


def ring_max(text: str) -> tuple[str | None, str | None]:
    """The hardware maxima from `ethtool -g`, the part before the current settings."""
    section = text.split("Current hardware settings:")[0]
    rx = re.search(r"^RX:\s+(\d+)", section, re.M)
    tx = re.search(r"^TX:\s+(\d+)", section, re.M)
    return (rx.group(1) if rx else None, tx.group(1) if tx else None)


def _ethtool(*args: str) -> str:
    result = run(["ethtool", *args], timeout=TIMEOUT)
    if not result.ok:
        _log.warning("ethtool %s: %s", " ".join(args), result.stderr.strip() or result.returncode)
    return result.stdout


def tune(nic: str, settings: dict, net: Path = NET) -> None:
    usecs = settings["coalesce_usecs"]
    if usecs:
        _ethtool("-C", nic, "rx-usecs", str(usecs), "tx-usecs", str(usecs))
    if settings["ring_max"]:
        rx, tx = ring_max(_ethtool("-g", nic))
        if rx:
            _ethtool("-G", nic, "rx", rx)
        if tx:
            _ethtool("-G", nic, "tx", tx)
    if settings["rps"]:
        mask = rps_mask(os.cpu_count() or 1)
        queues = net / nic / "queues"
        for queue in sorted(queues.iterdir()) if queues.is_dir() else []:
            path = queue / "rps_cpus"
            if queue.name.startswith("rx-") and os.access(path, os.W_OK):
                path.write_text(mask, encoding="ascii")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-nic-tune", description=__doc__)
    parser.add_argument("--settings", required=True, help="the role's settings file")
    args = parser.parse_args(argv)
    try:
        settings = load_settings(args.settings, SCHEMA)
    except SettingsError as exc:
        _log.error("%s", exc)
        return 1
    for nic in settings["nics"]:
        if not (NET / nic).exists():
            _log.info("%s absent, skipping", nic)
            continue
        tune(nic, settings)
        _log.info("tuned %s", nic)
    return 0
