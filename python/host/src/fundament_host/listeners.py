"""Fail where a host listens on an address the model does not mean to be public.

Reads the listening TCP and UDP sockets (`ss`) and names every one that is neither on a loopback
address, nor on one of the host's private addresses, nor on a port of the public set the model
states: a wildcard bind, the public address or any address the model does not know. A listener
the check cannot read is no listener it passes: a missing `ss` fails the run.
"""

from __future__ import annotations

import argparse
import ipaddress
import re
import sys
from dataclasses import dataclass

from .process import run
from .settings import SettingsError, load_settings

SETTINGS = "/etc/fundament/listener-check.json"
# The model states both lists; a file without them is no check that passes.
SCHEMA = {"private": list, "public": list}

WILDCARDS = frozenset({"*", "0.0.0.0", "::"})
_PORTS = re.compile(r"(tcp|udp)/(\d+)(?:-(\d+))?")
_PROCESS = re.compile(r'users:\(\("([^"]+)"')


@dataclass(frozen=True)
class Listener:
    proto: str
    address: str
    port: int
    process: str

    def __str__(self) -> str:
        bound = "the wildcard" if self.address in WILDCARDS else self.address
        who = f" ({self.process})" if self.process else ""
        return f"{self.proto}/{self.port} on {bound}{who}"


def parse(text: str) -> list[Listener]:
    """The listeners of `ss -H -tulnp`: `Netid State Recv-Q Send-Q Local:Port Peer:Port [Process]`.
    An address carries its interface after a `%`, an IPv6 one its brackets."""
    found = []
    for line in text.splitlines():
        cols = line.split()
        if len(cols) < 5 or cols[0] not in ("tcp", "udp"):
            continue
        local, _, port = cols[4].rpartition(":")
        address = local.strip("[]").partition("%")[0]
        process = _PROCESS.search(line)
        found.append(Listener(cols[0], address, int(port), process.group(1) if process else ""))
    return found


def public_ports(spec: list[str]) -> list[tuple[str, int, int]]:
    """`tcp/22` and `udp/60000-60050` as protocol, first and last port."""
    out = []
    for item in spec:
        match = _PORTS.fullmatch(item)
        if match is None:
            raise ValueError(f"{item!r} is not proto/port or proto/first-last")
        first = int(match[2])
        out.append((match[1], first, int(match[3] or first)))
    return out


def _loopback(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_loopback
    except ValueError:
        return False


def offenders(listeners: list[Listener], private: set[str], public: list[tuple[str, int, int]]
              ) -> list[Listener]:
    """The listeners no rule covers: not loopback, not on a private address, not on a public
    port of its protocol. An address of the private set is compared as an address, so `::1`
    and `0:0:0:0:0:0:0:1` are one."""
    own = {str(ipaddress.ip_address(a)) for a in private}
    out = []
    for item in listeners:
        if item.address not in WILDCARDS and (_loopback(item.address) or str(
                ipaddress.ip_address(item.address)) in own):
            continue
        if any(item.proto == proto and first <= item.port <= last for proto, first, last in public):
            continue
        out.append(item)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-listener-check", description=__doc__)
    parser.add_argument("--settings", default=SETTINGS, help="the settings file")
    args = parser.parse_args(argv)
    try:
        settings = load_settings(args.settings, SCHEMA)
        public = public_ports(settings["public"])
    except (SettingsError, ValueError) as exc:
        print(f"listener check: {exc}", file=sys.stderr)
        return 2
    result = run(["ss", "-H", "-tulnp"], timeout=30)
    if not result.ok:
        print(f"listener check: ss did not answer ({result.stderr.strip() or 'not run'}); "
              "iproute2 is the package", file=sys.stderr)
        return 2
    bad = offenders(parse(result.stdout), set(settings["private"]), public)
    for item in bad:
        print(f"listener on the public side: {item}", file=sys.stderr)
    return 1 if bad else 0
