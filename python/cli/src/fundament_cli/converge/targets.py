"""What a run converges (runner design note 6; decision 37) and the files that tell
`converge.yml` so: the limit, `fundament_run` and the inventory source."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fundament_model.entities import MANAGED, PHASES, TIERS
from fundament_model.inventory import group_name, hubs_of
from fundament_model.profile_table import RoleEntry, role_list

from .ansible_cfg import INVENTORY, LIMIT, RUN_VARS
from .errors import Refused

RUN_VAR = "fundament_run"
PLUGIN = "fundament.core.site"


@dataclass(frozen=True)
class Targets:
    hosts: tuple[str, ...]  # converged in full
    hub_only: tuple[str, ...]  # hubs of a limited run, refreshed only (decision 37)
    hubs: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # hub -> reasons, for
    # Hubs the product does not manage (an appliance): reported, not refreshed by this run.
    dropped: dict[str, dict[str, list[str]]] = field(default_factory=dict, compare=False)


def targets(site, inv, limits: list[str], no_hubs: bool = False) -> Targets:
    """Without a limit every managed host; a limit names model hosts or classes, never a
    pattern, and adds the managed hubs of what it names unless `no_hubs`; a hub that is not
    managed is dropped and named, never reached by a play."""
    managed = set(inv.groups.get(MANAGED, ()))
    if not limits:
        return Targets(tuple(sorted(managed)), ())
    chosen: set[str] = set()
    for name in limits:
        is_host, is_class = name in site.hosts, name in site.catalogue.classes
        if is_host and is_class:
            raise Refused(f"--limit {name}: both a host and a class; rename one in the model")
        if is_class:
            members = set(inv.groups.get(group_name("class", name), ()))
            if not members:
                raise Refused(f"--limit {name}: no host of the run has class {name}")
            chosen |= members
        elif is_host:
            if name not in inv.hosts or site.hosts[name].parked:
                raise Refused(f"--limit {name}: a parked host or a device is never converged")
            chosen.add(name)
        else:
            raise Refused(f"--limit {name}: neither a model host nor a class (a limit is never "
                          "a pattern)")
    hubs: dict[str, dict[str, set[str]]] = {}
    if not no_hubs:
        for host in sorted(chosen):
            for hub in hubs_of(site, host):
                if hub.host not in chosen:
                    entry = hubs.setdefault(hub.host, {"reasons": set(), "for": set()})
                    entry["reasons"] |= set(hub.reasons)
                    entry["for"].add(host)
    rows = {h: {k: sorted(v) for k, v in e.items()} for h, e in sorted(hubs.items())}
    kept = {h: e for h, e in rows.items() if h in managed}
    return Targets(tuple(sorted(chosen)), tuple(kept), kept,
                   {h: e for h, e in rows.items() if h not in managed})


def _merge(lists: list[tuple[RoleEntry, ...]], tier: str) -> tuple[RoleEntry, ...]:
    """One order every list is a subsequence of: Kahn's algorithm over the lists'
    consecutive pairs, ties by phase then name."""
    entries: dict[str, RoleEntry] = {}
    after: dict[str, set[str]] = {}
    before: dict[str, int] = {}
    for roles in lists:
        for entry in roles:
            entries.setdefault(entry.role, entry)
            after.setdefault(entry.role, set())
            before.setdefault(entry.role, 0)
        for a, b in zip(roles, roles[1:], strict=False):
            if b.role not in after[a.role]:
                after[a.role].add(b.role)
                before[b.role] += 1
    key = {r: (PHASES.index(e.phase) if e.phase in PHASES else len(PHASES), r)
           for r, e in entries.items()}
    ready = sorted((r for r, n in before.items() if n == 0), key=key.__getitem__)
    out: list[RoleEntry] = []
    while ready:
        role = ready.pop(0)
        out.append(entries[role])
        for nxt in after[role]:
            before[nxt] -= 1
            if before[nxt] == 0:
                ready.append(nxt)
        ready.sort(key=key.__getitem__)
    if len(out) != len(entries):
        left = sorted(set(entries) - {e.role for e in out})
        raise Refused(f"tier {tier}: the hosts' role orders contradict each other "
                      f"({', '.join(left)}); no one order fits them all")
    return tuple(out)


def tier_roles(site, inv) -> dict[str, tuple[RoleEntry, ...]]:
    """Each tier's ordered role list over every managed host of the site, so a limited run
    computes the same order as a whole-site one (profile-table 3.7)."""
    lists: dict[str, list[tuple[RoleEntry, ...]]] = {t: [] for t in TIERS}
    for host in inv.groups.get(MANAGED, ()):
        tier = inv.hosts[host].get("fundament_tier")
        if tier in lists:
            lists[tier].append(role_list(site, host))
    return {t: _merge(lists[t], t) for t in TIERS}


def tiers(inv, chosen: Targets) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {t: [] for t in TIERS}
    for host in sorted(set(chosen.hosts) | set(chosen.hub_only)):
        tier = inv.hosts[host].get("fundament_tier")
        if tier not in out:
            raise Refused(f"{host}: no converge tier")
        out[tier].append(host)
    return out


def run_vars(site_dir: Path, commit: str, run_id: str, chosen: Targets, roles, plan
             ) -> dict[str, Any]:
    return {RUN_VAR: {
        "site_dir": str(site_dir), "commit": commit, "run_id": run_id,
        "targets": list(chosen.hosts), "hub_only": list(chosen.hub_only),
        "hubs": chosen.hubs, "tiers": plan,
        "tier_roles": {t: [{"role": e.role, "phase": e.phase, "tags": list(e.tags)}
                           for e in entries] for t, entries in roles.items()}}}


def write_run_files(run: Path, site_dir: Path, variables: dict[str, Any],
                    chosen: Targets) -> None:
    """The runner-owned inputs of the play (B4); JSON, which Ansible reads as YAML."""
    (run / RUN_VARS).write_text(json.dumps(variables, indent=1, sort_keys=True) + "\n")
    (run / LIMIT).write_text("".join(f"{h}\n" for h in sorted(
        set(chosen.hosts) | set(chosen.hub_only))))
    (run / INVENTORY).write_text(json.dumps({"plugin": PLUGIN, "site": str(site_dir)}) + "\n")
