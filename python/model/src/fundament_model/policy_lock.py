"""`policy.lock`: the site's applied firewall policy as sorted text lines, tracked in the site.

One installed product cannot render the previous product's rules, so a committed file is
what shows, in `git diff`, what a product upgrade or a model edit changes in the applied
rules before any converge. It is a pin like `release`: it changes only when the applied
policy does. The loader never reads it; `fundament flows` writes it, `fundament check`
reports while it differs.

One line per fact, every line `<kind> <host> ... from <sources> ...`:

- `host`: an inbound rule of a host firewall, its sources as they arrive there
  (`masquerade.host_rules`); `to` only where a destination is not the host's own address.
  Only a host on which a role writes the firewall has these; `host <name> firewall off`
  where that role leaves it off, so switching it on is a difference of the lock.
- `out`: a fenced host's outbound rule (`policy.flows_from`), `out <host> policy drop` its
  default, `out <host> firewall off` where the node's switch leaves its guest file not live.
  Only a host whose fence a role writes (`firewalls.egress_role`) has these.
- `router`: a rule of an appliance's own rule set (`flows_between_segments(own=...)`), `in`
  its ingress segment, `out` for the box's own traffic, `any` for every interface.
- `snat`: an appliance's outbound NAT row (`opnsense.outbound`), where the outbound area
  is the model's.
- `dnat`: a forward, on an appliance where the forward area is the model's, or on a host.
- `masquerade`: a host's source NAT of a backend segment.

`host` and `router` lines end in `flow <name>` and `explicit` or `implicit <kind>`, the kind
being the flow's origin. Lines that differ only in their sources are one line with the union,
so a line's sources are the one thing a comparison pairs on.
"""

from __future__ import annotations

import difflib
import ipaddress
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fundament_secrets.refs import PARTS
from fundament_secrets.site import split_part

from . import opnsense
from .derived import proposed
from .entities import Site, site_option
from .firewalls import egress_off, egress_role, firewall_off, firewall_role
from .masquerade import host_rules
from .policy import Rule, fenced_hosts, flows_between_segments, flows_from, nat
from .profile_table import converge_areas, role_list
from .relations import PROPOSED_FILE
from .resolve import host_addresses, site_addresses

LOCK_FILE = "policy.lock"
HEADER = "# policy.lock: the applied firewall policy; `fundament flows --apply` rewrites it\n"
APPLIANCE_ROLE = "fundament.network.opnsense_converge"


def _key(net: Any) -> tuple[int, int, int]:
    return net.version, int(net.network_address), net.prefixlen


def _nets(values: Any) -> str:
    """Prefixes normalised and in address order, joined without spaces."""
    nets = {ipaddress.ip_network(v, strict=False) for v in values}
    return ",".join(str(n) for n in sorted(nets, key=_key))


def _what(rule: Rule) -> str:
    if rule.icmp_types:
        return f"{rule.proto}/{','.join(rule.icmp_types)}"
    if rule.ports is None:
        return rule.proto
    first, last = rule.ports.first, rule.ports.last
    return f"{rule.proto}/{first}" if first == last else f"{rule.proto}/{first}-{last}"


def _truth(rule: Rule) -> str:
    return f"flow {rule.flow} " + ("explicit" if rule.origin is None else f"implicit {rule.origin}")


def _sources(rule: Rule) -> str:
    return f"portal:{rule.portal}" if rule.portal else _nets(rule.sources) or "any"


def _own(site: Site, host: str) -> set[Any]:
    return {ipaddress.ip_network(ipaddress.ip_interface(v).ip)
            for a in host_addresses(site_addresses(site), host)
            for v in (a.address, a.address6) if v}


def _host_lines(site: Site, host: str) -> list[tuple[str, str, str]]:
    own = _own(site, host)
    out = []
    for r in host_rules(site, host):
        dests = {ipaddress.ip_network(d) for d in r.destinations}
        others = _nets(dests - own)
        to = "" if not others else f" to {'self,' if dests & own else ''}{others}"
        on = f" on {r.interface}" if r.interface else ""
        out.append((f"host {host} {r.action} {_what(r)}{on}", _sources(r),
                    f"{to} {_truth(r)}"))
    return out


def _out_lines(site: Site, host: str) -> list[tuple[str, str, str]]:
    """A fenced host's outbound set: the default and one line per rule, as the node's firewall
    writes them for the guest."""
    out = [(f"out {host} policy drop", "", "")]
    for r in flows_from(site, host):
        to = "internet" if r.exclude else _nets(r.destinations) or "any"
        out.append((f"out {host} {r.action} {_what(r)}", _sources(r), f" to {to} {_truth(r)}"))
    if egress_off(site, host) is not None:
        out.append((f"out {host} firewall off", "", ""))
    return out


def _router_lines(site: Site, box: str) -> list[tuple[str, str, str]]:
    out = []
    for r in flows_between_segments(site, own=box):
        where = "out" if r.outbound else r.interface or "any"
        to = ("internet" if r.exclude else f"name:{r.fqdn}" if r.fqdn
              else _nets(r.destinations) or "any")
        out.append((f"router {box} {r.action} {_what(r)} in {where}", _sources(r),
                    f" to {to} {_truth(r)}"))
    return out


def _snat_lines(site: Site, box: str) -> list[tuple[str, str, str]]:
    aliases: dict[str, dict[str, Any]] = {}
    out = []
    for item in opnsense.outbound(site, box, "", "", aliases):
        f = item["fields"]

        def net(value: str) -> str:
            if value in ("", "any"):
                return "any"
            alias = aliases.get(value)
            return _nets(alias["fields"]["content"] if alias else (value,))

        what = f["protocol"].lower() + (f"/{f['destination_port']}"
                                        if f.get("destination_port") else "")
        target = f" as {f['target']}" if f["target"] else ""
        out.append((f"snat {box} on {f['interface']} {what}", net(f["source_net"]),
                    f" to {net(f['destination_net'])}{target}"))
    return out


def _nat_lines(site: Site, host: str, kinds: tuple[str, ...]) -> list[tuple[str, str, str]]:
    out = []
    for n in nat(site, host):
        if n.kind not in kinds:
            continue
        if n.kind == "masquerade":
            out.append((f"masquerade {host} {n.segment}", _nets([n.source]),
                        f" out {n.out_interface or 'default'}"))
        else:
            out.append((f"dnat {host} on {n.segment} {n.proto}/{n.port}",
                        _nets(n.sources) or "any",
                        f" to {n.address} forward {n.to_address}:{n.to_port} "
                        f"service {n.service}"
                        + (f" as {n.translated}" if n.translated else "")))
    return out


def lock_lines(site: Site) -> list[str]:
    """The site's applied rule set as lock lines, sorted: the hosts on which a role writes the
    firewall (`firewalls.firewall_role`), one line more where
    it leaves that firewall off, and the appliances the converge configures."""
    parts: list[tuple[str, str, str]] = []
    for name in sorted(site.hosts):
        roles = {r.role for r in role_list(site, name)}
        if APPLIANCE_ROLE in roles:
            areas = converge_areas(site, name) or []
            parts += _router_lines(site, name) if "rule" in areas else []
            parts += _snat_lines(site, name) if "outbound" in areas else []
            parts += _nat_lines(site, name, ("dnat",)) if "forward" in areas else []
        elif roles and site.hosts[name].kind not in ("appliance", "device"):
            if firewall_role(site, name) is not None:
                parts += _host_lines(site, name)
                if firewall_off(site, name) is not None:
                    parts.append((f"host {name} firewall off", "", ""))
            parts += _nat_lines(site, name, ("masquerade", "dnat"))
    for name in fenced_hosts(site):
        if egress_role(site, name) is not None:
            parts += _out_lines(site, name)
    merged: dict[tuple[str, str], set[str]] = {}
    for head, sources, tail in parts:
        merged.setdefault((head, tail), set()).update(sources.split(",") if sources else ())
    return sorted(f"{head} from {_merge(sources)}{tail}" if sources else head
                  for (head, tail), sources in merged.items())


def enforced_at(site: Site) -> dict[str, dict[str, list[str]]]:
    """Flow name -> where a rule of it is enforced: `router`, the appliances whose converge
    writes the rule area; `host`, the hosts whose firewall a role writes and leaves on; `out`
    (only where a site fences something), the fenced hosts whose fence is written and live. The
    places `lock_lines` reads, without a firewall that is off; a flow absent here is
    enforced nowhere, whatever its `at` says."""
    out: dict[str, dict[str, set[str]]] = {}
    for name in sorted(site.hosts):
        roles = {r.role for r in role_list(site, name)}
        if APPLIANCE_ROLE in roles:
            rules = flows_between_segments(site, own=name) \
                if "rule" in (converge_areas(site, name) or []) else []
            place = "router"
        elif roles and site.hosts[name].kind not in ("appliance", "device") \
                and firewall_role(site, name) is not None and firewall_off(site, name) is None:
            rules, place = host_rules(site, name), "host"
        else:
            continue
        for r in rules:
            out.setdefault(r.flow, {"router": set(), "host": set()})[place].add(name)
    for name in fenced_hosts(site):  # `out` only where a fence is written and live
        if egress_role(site, name) is not None and egress_off(site, name) is None:
            for r in flows_from(site, name):
                out.setdefault(r.flow, {"router": set(), "host": set()}).setdefault(
                    "out", set()).add(name)
    return {flow: {place: sorted(names) for place, names in at.items()}
            for flow, at in out.items()}


def _merge(sources: set[str]) -> str:
    if "any" in sources:
        return "any"
    portals = sorted(s for s in sources if s.startswith("portal:"))
    nets = sources - set(portals)
    return ",".join(portals + ([_nets(nets)] if nets else []))


def lock_text(site: Site) -> str:
    return HEADER + "".join(f"{line}\n" for line in lock_lines(site))


def lock_rel(site: Site) -> str:
    """The load's lock in the site's directory: a part's lies beside its file."""
    return LOCK_FILE if site.part is None else f"{PARTS}/{site.part.name}.lock"


def proposed_rel(site: Site) -> str:
    """The load's proposed rows in the site's directory. A part's has no YAML suffix: in
    `parts/` that is a part's file."""
    return PROPOSED_FILE if site.part is None else f"{PARTS}/{site.part.name}.proposed"


def read_lock(site_dir: Path, rel: str = LOCK_FILE) -> list[str] | None:
    """The committed lock's lines, None where the site has none."""
    path = Path(site_dir) / rel
    if not path.is_file():
        return None
    return [line for line in path.read_text(encoding="utf-8").splitlines()
            if line and not line.startswith("#")]


def _split(line: str) -> tuple[str, str, set[str]]:
    """(host, the line without its sources, its sources); a line without `from` is its own
    key."""
    tokens = line.split(" ")
    host = tokens[1] if len(tokens) > 1 else ""
    if "from" not in tokens[:-1]:
        return host, line, set()
    at = tokens.index("from")
    return host, " ".join([*tokens[:at + 1], "*", *tokens[at + 2:]]), set(tokens[at + 1].split(","))


@dataclass
class LockDiff:
    """The model's lines against the lock's: lines only one side has, and the pairs that
    differ in their sources alone (widened, narrowed or both)."""
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[tuple[str, str, str]] = field(default_factory=list)  # (how, old, new)
    diff: str = ""

    @property
    def equal(self) -> bool:
        return not (self.added or self.removed or self.changed)

    def per_host(self) -> dict[str, Counter[str]]:
        out: dict[str, Counter[str]] = {}
        for what, lines in (("added", self.added), ("removed", self.removed)):
            for line in lines:
                out.setdefault(_split(line)[0], Counter())[what] += 1
        for how, old, _ in self.changed:
            out.setdefault(_split(old)[0], Counter())[f"sources {how}"] += 1
        return dict(sorted(out.items()))

    def summary(self) -> str:
        return (f"{len(self.added)} rules added, {len(self.removed)} removed, "
                f"{len(self.changed)} sources changed")


def compare(lock: list[str], model: list[str]) -> LockDiff:
    old, new = sorted(set(lock)), sorted(set(model))
    out = LockDiff(diff="".join(difflib.unified_diff(
        [f"{x}\n" for x in old], [f"{x}\n" for x in new], LOCK_FILE, "the model", n=0)))
    gone = {_split(x)[1]: x for x in set(old) - set(new)}
    for line in sorted(set(new) - set(old)):
        _, key, sources = _split(line)
        if key in gone:
            before = _split(gone[key])[2]
            how = ("widened" if sources > before else "narrowed" if sources < before
                   else "replaced")
            out.changed.append((how, gone.pop(key), line))
        else:
            out.added.append(line)
    out.removed = sorted(gone.values())
    return out


def _flows(site: Site) -> str:
    """The command a finding names: a part's with its path."""
    return f"fundament flows{site_option(site)}"


def lock_finding(site: Site, site_dir: Path) -> str | None:
    """The check finding of a lock that differs from the model, or of a load without one;
    `site_dir` the site's directory, a part's path in it."""
    rel = lock_rel(site)
    lock = read_lock(split_part(site_dir)[0], rel)
    if lock is None:
        return (f"{rel} is missing; `{_flows(site)} --baseline` writes it, and every "
                "change of the applied rules shows in it from then on")
    found = compare(lock, lock_lines(site))
    if found.equal:
        return None
    return (f"{rel}: {found.summary()}; `{_flows(site)}` shows them, "
            f"`{_flows(site)} --apply` accepts them")


def proposed_finding(site: Site, site_dir: Path) -> str | None:
    """The check finding of a policy.proposed.yml that lacks a row the model proposes or
    holds one it no longer does (compared by row text, not by the file's comments)."""
    rel = proposed_rel(site)
    path = split_part(site_dir)[0] / rel
    held = {line.strip() for line in path.read_text(encoding="utf-8").splitlines()
            if line.startswith("  ") and not line.strip().startswith("#")} \
        if path.is_file() else set()
    wanted = {p.text for p in proposed(site)}
    if held == wanted:
        return None
    missing, stale = len(wanted - held), len(held - wanted)
    return (f"{rel}: {missing} rows the model proposes are missing, {stale} are no "
            f"longer proposed; `{_flows(site)} --apply` rewrites it"
            + (", `--prune` removes it" if not wanted else ""))
