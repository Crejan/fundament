"""Which way a run or a session dials a cloud VM and a spoke of the gateway: one rule.

The model gives each its tunnel address, and with it what else leads there: the public name
(`fundament_public`) and the gateway it is a spoke of (`fundament_behind`). The way taken is
the first that presents a key the controller knows for the host: the tunnel address, then
through the gateway, then the public name. A host no key is known for yet is a first
contact, which only the public side can answer, so the public name comes first there.
`--at HOST=ADDRESS` states the way and nothing else is tried. A probe is a key exchange and
trusts nothing: the connections that follow check the host's key as on any way, since the
alias they check it under is the host and not the address.
"""

from __future__ import annotations

import socket
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fundament_model.inventory import Inventory, address_refusal, rerouted

from .ansible_cfg import SSH_CONFIG
from .errors import Refused
from .ssh import address_word, alias_word, config_word, jump_command, scan, ssh_config

# How long a probe waits for an address that drops it, as a tunnel without a VPN does.
CONNECT_SECONDS = 10

# probe(inventory as chosen so far, host, address, gateway hop or None) -> fingerprints
Probe = Callable[[Inventory, str, str, Mapping[str, str] | None], list[str]]


def parse_at(values: Iterable[str] | None) -> dict[str, str]:
    """`--at HOST=ADDRESS`, once per host."""
    out: dict[str, str] = {}
    for value in values or ():
        host, sep, address = value.partition("=")
        if not sep:
            raise Refused(f"--at {value!r}: HOST=ADDRESS")
        alias_word(host, "--at")
        address_word(address, f"--at {host}")
        if why := address_refusal(address):
            raise Refused(f"--at {host}: {why}")
        if out.setdefault(host, address) != address:
            raise Refused(f"--at {host}: given twice")
    return out


def resolve(name: str) -> list[str]:
    """The addresses the controller's resolver gives for a public name, IPv4 first."""
    try:
        found = socket.getaddrinfo(name, None, type=socket.SOCK_STREAM)
    except OSError:
        return []
    addresses = dict.fromkeys(
        i[4][0] for i in sorted(found, key=lambda i: i[0] != socket.AF_INET))
    return [a for a in addresses if address_refusal(a) is None]


def prober(run: Path, tools: Mapping[str, str], site_dir: Path, modes: Mapping[str, str],
           ends: Sequence[Any] = ()) -> Probe:
    """The probe of a run or session directory: its configuration written on the ways chosen
    so far, so that a hop through the gateway takes the gateway's way and checks its key,
    then one key exchange with the address."""
    def probe(inv: Inventory, host: str, address: str,
              hop: Mapping[str, str] | None) -> list[str]:
        config = run / SSH_CONFIG
        config.write_text(ssh_config(run, inv, site_dir, tools["ssh"], modes, ends))
        proxy = "none" if hop is None else jump_command(
            tools["ssh"], config, address_word(hop["address"], f"{host}'s gateway"),
            config_word(hop["user"], f"{host}'s gateway user"))
        return scan(run, tools, host, address, options=[
            "-o", f"ConnectTimeout={CONNECT_SECONDS}", "-o", f"ProxyCommand={proxy}"])

    return probe


def dialled(variables: Mapping[str, Any]) -> bool:
    """A host with more than one way."""
    return not variables.get("ansible_connection") and (
        "fundament_public" in variables or "fundament_behind" in variables)


@dataclass(frozen=True)
class Way:
    host: str
    line: str  # the way taken and why, for the report
    tunnel: bool  # the model's own address, directly: what a run did without this choice


def choose(inv: Inventory, hosts: Iterable[str], *, known: Mapping[str, set[str]],
           at: Mapping[str, str], probe: Probe,
           resolver: Callable[[str], list[str]] = resolve
           ) -> tuple[Inventory, dict[str, dict[str, Any]], list[Way]]:
    """The inventory on the chosen ways, the ways for the plugin (`inventory.rerouted`) and
    a line per host decided. `hosts` are those the run connects to; a gateway a spoke goes
    through is decided with it. `known`: each host's fingerprints, from its public half and
    the carried file."""
    hosts = list(dict.fromkeys(hosts))
    # A gateway the run's spokes may hop through: known before the probes say whether they
    # do, and taken either way, so one command works with the VPN up and down.
    behind = {(inv.hosts.get(h, {}).get("fundament_behind") or {}).get("host")
              for h in hosts if h not in at}
    if stray := sorted(h for h in at if h not in {*hosts, *behind}
                       or "fundament_public" not in inv.hosts.get(h, {})):
        raise Refused(f"--at {', '.join(stray)}: no cloud VM this run connects to; its tunnel "
                      "is what --at goes around")
    if unknown := sorted(h for h in at if h not in hosts and not known.get(h)):
        raise Refused(f"--at {', '.join(unknown)}: no key of it is known here, and a run that "
                      "only hops through a gateway is not its first contact; run on the "
                      "gateway itself first")
    ways: dict[str, dict[str, Any]] = {}
    taken: list[Way] = []
    seen: set[str] = set()

    def take(host: str, way: dict[str, Any], line: str) -> None:
        if way:
            ways[host] = way
        taken.append(Way(host, f"to {host}: {line}", not way))

    def decide(host: str) -> None:
        if host in seen or not dialled(inv.hosts.get(host, {})):
            return
        seen.add(host)
        variables = inv.hosts[host]
        tunnel = variables["ansible_host"]
        if host in at:
            take(host, {"address": at[host]}, f"{at[host]}, given by --at")
            return
        keys = known.get(host) or set()
        public = variables.get("fundament_public")
        gateway = (variables.get("fundament_behind") or {}).get("host")
        tried: list[str] = []
        other: tuple[dict[str, Any], str] | None = None

        def candidates(kind: str):
            if kind == "tunnel":
                yield {}, tunnel, None, f"its tunnel address {tunnel}"
            elif kind == "through" and gateway is not None:
                decide(gateway)
                hop = rerouted(inv, ways).hosts[host]["fundament_behind"]
                yield {"through": True}, tunnel, hop, f"{tunnel} through {gateway}"
            elif kind == "public" and public == "":
                tried.append(f"it has no public name (--at {host}=ADDRESS)")
            elif kind == "public" and public is not None:
                addresses = [a for a in resolver(public) if a != tunnel]
                if not addresses:
                    tried.append(f"its public name {public} does not resolve")
                for address in addresses:
                    yield ({"address": address}, address, None,
                           f"its public name {public} ({address})")

        order = ("tunnel", "through", "public") if keys else ("public", "tunnel", "through")
        for kind in order:
            for way, address, hop, label in candidates(kind):
                prints = probe(rerouted(inv, ways), host, address, hop)
                if prints and (not keys or keys & set(prints)):
                    why = "presents a key known for it" if keys else \
                        "answers; no key of it is known here yet"
                    take(host, way, "; ".join([f"{label}, which {why}", *tried]))
                    return
                if prints and other is None:
                    other = way, label
                tried.append(f"{label} {'presents another key' if prints else 'does not answer'}")
        if other is not None:  # the run's own host-key check names the fingerprints
            take(host, other[0], "; ".join([f"{other[1]}, where a key answers", *tried]))
        else:
            taken.append(Way(host, f"to {host}: none answers, the tunnel address {tunnel} is "
                                   f"dialled; {'; '.join(tried)}", False))

    for host in (*hosts, *at):
        decide(host)
    return rerouted(inv, ways), ways, taken
