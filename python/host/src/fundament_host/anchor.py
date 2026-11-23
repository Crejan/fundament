"""The booking-managed WireGuard peer set on the node tunnel's anchor.

Two programs. `fundament-anchor-sync` is the forced command of the `anchor-sync` account: the
booking service sends the wanted set as JSON `[{"pubkey": ..., "ip": ...}]` on stdin, the program
refuses anything that is not a well-formed set inside the tunnel's pool, and hands the set it
parsed, re-serialised, to `sudo -n fundament-anchor-apply apply` (the grant `anchor-apply`).
`fundament-anchor-apply` reconciles the live interface as root and persists what applied: managed
peers not in the set are removed, everything in the set is (re)applied. Only peers its own file
has listed are touched, so the interface's own peers are never at risk. `replay` re-applies the
persisted set with no stdin; `fundament-anchor-replay.service` runs it after wg-quick, so a reboot
does not depend on the booking host.

Exit 0: the set was taken; stdout is the reply the booking service logs, and a peer that did not
apply is said there (`FAILED n`), not in the status. Exit 1: nothing was applied; stderr says why,
which is what the booking service reads on a failure. A replay that loses a peer exits 1, so its
unit fails.

Entered over SSH, so nothing is read from the environment: the settings path is here, `wg`, `ip`
and `sudo` are found over the library's fixed PATH, never the caller's.
"""

from __future__ import annotations

import ipaddress
import json
import logging
import re
import sys
import syslog
from typing import IO, Any

from .files import atomic_write
from .process import run
from .query import CommandFailed, tool
from .settings import SettingsError, load_settings
from .syslogger import syslog_journal

SETTINGS = "/etc/fundament/anchor-sync.json"
SCHEMA: dict[str, Any] = {"interface": str, "pool": str, "reserved": (list, [])}
STATE_DIR = "/etc/wireguard"
APPLY = "/usr/local/sbin/fundament-anchor-apply"
# Exactly what `wg` accepts: 43 base64 chars and one `=`.
KEY_RE = re.compile(r"[A-Za-z0-9+/]{43}=")
# An interface name as the kernel takes one; it lands in a path and on argv.
IFACE_RE = re.compile(r"[A-Za-z0-9_.-]{1,15}")
# Neither call is slow, and a child that never returns would hold the tunnel down until
# somebody noticed.
COMMAND_TIMEOUT = 10
MAX_PEERS = 1024
# A set of MAX_PEERS entries is under 100 KiB; more is no peer set.
LIMIT = 128 << 10
# Every peer at its deadline, twice over (set and route), and the removals: the worst case.
APPLY_TIMEOUT = 2 * COMMAND_TIMEOUT * MAX_PEERS

log = logging.getLogger("fundament-anchor")


class Refused(Exception):
    """Nothing is applied; the live set stays as it is."""


def say(line: str) -> None:
    print(line, flush=True)  # flushed: a oneshot killed at its deadline loses a buffered reply


def tunnel(settings: dict[str, Any]) -> tuple[str, ipaddress.IPv4Network, frozenset[str]]:
    """The interface, the pool and the addresses no node may take, from the settings."""
    interface = settings["interface"]
    if not IFACE_RE.fullmatch(interface):
        raise Refused(f"{SETTINGS}: interface {interface!r} is no interface name")
    try:
        pool = ipaddress.IPv4Network(settings["pool"])
        reserved = frozenset(str(ipaddress.IPv4Address(a)) for a in settings["reserved"])
    except (ValueError, TypeError) as exc:
        raise Refused(f"{SETTINGS}: {exc}") from None
    return interface, pool, reserved


def parse(raw: str, pool: ipaddress.IPv4Network, reserved: frozenset[str]) -> list[dict]:
    """The peer set, or Refused: one entry out of shape refuses the whole set, since a set
    with an entry left out would remove that node's peer."""
    try:
        peers = json.loads(raw)
    except ValueError as exc:
        raise Refused(f"the peer set is no JSON: {exc}") from None
    if not isinstance(peers, list) or len(peers) > MAX_PEERS:
        raise Refused(f"the peer set is a list of at most {MAX_PEERS} entries")
    hosts = (pool.network_address, pool.broadcast_address)
    out, keys, addresses = [], set(), set()
    for n, peer in enumerate(peers):
        if not (isinstance(peer, dict) and set(peer) == {"pubkey", "ip"}
                and isinstance(peer["pubkey"], str) and isinstance(peer["ip"], str)
                and KEY_RE.fullmatch(peer["pubkey"])):
            raise Refused(f"entry {n} is no {{pubkey, ip}} with a WireGuard key")
        try:
            address = ipaddress.IPv4Address(peer["ip"])
        except ValueError:
            raise Refused(f"entry {n}: {peer['ip']!r} is no IPv4 address") from None
        if str(address) != peer["ip"] or address not in pool or address in hosts:
            raise Refused(f"entry {n}: {peer['ip']} is no host address of the pool {pool}")
        if peer["ip"] in reserved:
            raise Refused(f"entry {n}: {peer['ip']} is the tunnel's own, never a node's")
        if peer["pubkey"] in keys or peer["ip"] in addresses:
            raise Refused(f"entry {n}: a key or an address the set already holds")
        keys.add(peer["pubkey"])
        addresses.add(peer["ip"])
        out.append({"pubkey": peer["pubkey"], "ip": peer["ip"]})
    return out


def _settings() -> tuple[str, ipaddress.IPv4Network, frozenset[str]]:
    try:
        return tunnel(load_settings(SETTINGS, SCHEMA))
    except SettingsError as exc:
        raise Refused(str(exc)) from None


def _stdin(stdin: IO[str]) -> str:
    raw = stdin.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise Refused(f"the peer set is larger than {LIMIT} bytes")
    return raw


def _journal() -> None:
    # A forced command's stderr is the booking host's and the reply is stdout: diagnostics go
    # to syslog, which is this host's journal under every caller.
    syslog_journal("fundament-anchor", facility=syslog.LOG_DAEMON)


def sync_main() -> int:
    """The forced command: check the set, then hand it to the root half."""
    _journal()
    try:
        _, pool, reserved = _settings()
        peers = parse(_stdin(sys.stdin), pool, reserved)
    except Refused as exc:
        log.error("refused: %s", exc)
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    done = run(["sudo", "-n", APPLY, "apply"], timeout=APPLY_TIMEOUT, input=json.dumps(peers))
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    if not done.started or done.timed_out:
        why = "timed out" if done.timed_out else "could not be started"
        log.error("%s apply %s", APPLY, why)
        print(f"{APPLY} apply {why}", file=sys.stderr)
        return 1
    return done.returncode


def _load(path: str, pool: ipaddress.IPv4Network, reserved: frozenset[str]) -> list:
    """The persisted set, [] when there is none. One that cannot be read is said: an empty
    `previous` means no stale peer is ever removed."""
    try:
        with open(path, encoding="utf-8") as handle:
            return parse(handle.read(), pool, reserved)
    except FileNotFoundError:
        return []
    except (OSError, Refused) as unreadable:
        log.warning("%s ignored: %s", path, unreadable)
        return []


def route(ip, interface: str, action: str, address: str) -> None:
    """Keep a kernel /32 in step with the peer. `wg set ... allowed-ips` fills WireGuard's own
    table and the kernel's learns nothing from it; wg-quick installs routes only at `up`.
    Without this a peer handshakes and every reply to its tunnel address leaves by the public
    NIC. A failed delete is normal, the route may be gone, so only an install is said."""
    done = ip.run("route", action, f"{address}/32", "dev", interface)
    if done.timed_out:
        say(f"route for {address} timed out after {COMMAND_TIMEOUT}s")
    elif not done.ok and action != "del":
        say(f"route for {address} failed to apply: {done.stderr.strip()}")


def set_peer(wg, ip, interface: str, peer: dict) -> bool:
    """`succeeded` logs every way of not working with wg's own complaint."""
    if not wg.succeeded("set", interface, "peer", peer["pubkey"],
                        "allowed-ips", f"{peer['ip']}/32"):
        return False
    route(ip, interface, "replace", peer["ip"])
    return True


def reconcile(wg, ip, interface: str, previous: list, desired: list) -> tuple[list, int]:
    """Remove the peers no longer wanted, (re)apply the rest. One peer's failure costs that
    peer: it is counted, and the next one is still tried. Returns what applied, which alone is
    persisted, so a peer that failed is not remembered as live, and how many did not."""
    applied, removed, failed = [], 0, 0
    was = {p["pubkey"]: p["ip"] for p in previous}
    for pubkey in sorted(set(was) - {p["pubkey"] for p in desired}):
        if wg.succeeded("set", interface, "peer", pubkey, "remove"):
            removed += 1
            route(ip, interface, "del", was[pubkey])
        else:
            failed += 1
    for peer in desired:
        if set_peer(wg, ip, interface, peer):
            applied.append(peer)
        else:
            failed += 1
    say(f"applied {len(applied)} peers, removed {removed}"
        + (f", FAILED {failed}" if failed else ""))
    return applied, failed


def apply(verb: str, stdin: IO[str]) -> int:
    if verb not in ("apply", "replay"):
        raise Refused(f"unknown verb {verb!r}; use apply or replay")
    interface, pool, reserved = _settings()
    try:
        # By bare name: the library looks it up over its own fixed PATH.
        wg = tool("wg", timeout=COMMAND_TIMEOUT)
        ip = tool("ip", timeout=COMMAND_TIMEOUT)
    except CommandFailed as missing:
        raise Refused(f"{missing}; no peer was applied") from None
    state = f"{STATE_DIR}/{interface}-booking-peers.json"
    previous = _load(state, pool, reserved)
    if verb == "replay":
        _, failed = reconcile(wg, ip, interface, [], previous)
        return 1 if failed else 0
    desired = parse(_stdin(stdin), pool, reserved)
    applied, _ = reconcile(wg, ip, interface, previous, desired)
    # Only what applied: the boot replay must not re-fail the same bad peer, and the service
    # resends the desired set every cycle anyway.
    try:
        atomic_write(state, json.dumps(applied), mode=0o600)
    except OSError as unwritten:
        raise Refused(f"peers applied but {state} not written, so a reboot loses them: "
                      f"{unwritten}") from None
    return 0


def apply_main() -> int:
    """The root half: `apply` with the set on stdin, `replay` from the persisted set."""
    _journal()
    try:
        return apply(sys.argv[1] if len(sys.argv) > 1 else "apply", sys.stdin)
    except Refused as exc:
        log.error("refused: %s", exc)
        print(f"refused: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(apply_main())
