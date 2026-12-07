"""Point a WireGuard peer dialled by name at the name's address again while its handshake is stale.

`wg-quick` resolves an `Endpoint` once, when the interface comes up: a peer made anew at another
address is never found. A timer runs this over the peers the role lists, which are those the model
dials by name. One whose handshake is older than `STALE_AFTER`, or that never had one, is given
its `name:port` again, which `wg` resolves at that moment. A fresh peer is not touched, and a peer
the interface does not hold is never added.
"""

from __future__ import annotations

import argparse
import os
import time
from collections.abc import Callable

from .log import journal
from .query import CommandFailed, Tool, tool
from .settings import SettingsError, load_settings

SCHEMA = {
    "peers": list,  # {interface, public_key, endpoint: name:port}
    "wg_command": (str, "/usr/bin/wg"),
}
# WireGuard's REJECT_AFTER_TIME: a session this old carries nothing, and a tunnel in use or with a
# keepalive has made a new handshake well before it.
STALE_AFTER = 180
TIMEOUT = 15.0

_log = journal("wg-reresolve")


def _fields(wg: Tool, interface: str, what: str) -> dict[str, str]:
    """`wg show <interface> <what>` as public key -> value."""
    rows = (line.split() for line in wg.lines("show", interface, what))
    return {row[0]: row[1] for row in rows if len(row) == 2}


def point(wg: Tool, peer: dict, now: float) -> None:
    """Resolve one peer's endpoint again where its handshake is stale."""
    interface, key, endpoint = peer["interface"], peer["public_key"], peer["endpoint"]
    stamp = _fields(wg, interface, "latest-handshakes").get(key)
    if stamp is None:
        raise CommandFailed([wg.binary, "show", interface],
                            f"the interface holds no peer for {endpoint}", answered=True)
    if int(stamp) and now - int(stamp) <= STALE_AFTER:
        return
    before = _fields(wg, interface, "endpoints").get(key)
    # A name that does not resolve fails now: the next tick is the retry.
    wg.lines("set", interface, "peer", key, "endpoint", endpoint,
             env={**os.environ, "WG_ENDPOINT_RESOLUTION_RETRIES": "0"})
    after = _fields(wg, interface, "endpoints").get(key)
    if after != before:
        _log.info("%s: %s is now %s, was %s", interface, endpoint, after, before)


def main(argv: list[str] | None = None, clock: Callable[[], float] = time.time) -> int:
    parser = argparse.ArgumentParser(prog="fundament-wg-reresolve", description=__doc__)
    parser.add_argument("--settings", required=True, help="the role's settings file")
    args = parser.parse_args(argv)
    try:
        settings = load_settings(args.settings, SCHEMA)
        wg = tool(settings["wg_command"], timeout=TIMEOUT)
    except (SettingsError, CommandFailed) as error:
        _log.error("%s", error)
        return 1
    failed = 0
    for peer in settings["peers"]:
        try:
            point(wg, peer, clock())
        except CommandFailed as error:
            _log.warning("%s", error)
            failed = 1
    return failed


if __name__ == "__main__":
    raise SystemExit(main())
