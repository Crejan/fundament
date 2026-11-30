"""The name pools: which names are in use, parked, retired, free; the next free name; a
host parked or a name retired, each as a plan.

In use is a host file, parked a host file with `parked: true`, retired an entry of
names.yml with where the machine went. A parked or retired name is never free.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from fundament_cli import yamledit
from fundament_model.entities import Site

from .errors import NAME_TAKEN, NO_POOL, POOL_EMPTY, USAGE, IntakeError
from .plan import FileChange, Plan, checked, read_text

NAMES_FILE = "names.yml"


@dataclass(frozen=True)
class PoolReport:
    pool: str
    in_use: tuple[str, ...]
    parked: tuple[str, ...]
    retired: tuple[str, ...]
    free: tuple[str, ...]  # in pool order


@dataclass(frozen=True)
class NamesReport:
    pools: tuple[PoolReport, ...]
    default: str | None
    outside_in_use: tuple[str, ...]  # functional names: no pool holds them
    outside_parked: tuple[str, ...]
    outside_retired: tuple[str, ...]
    retired: dict[str, str]  # name -> where it went
    warnings: tuple[str, ...]  # a retired name in use

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def in_use(site: Site) -> set[str]:
    return {n for n, h in site.hosts.items() if not h.parked}


def parked(site: Site) -> set[str]:
    return {n for n, h in site.hosts.items() if h.parked}


def report(site: Site) -> NamesReport:
    pools, retired = site.names.pools, site.names.retired
    active, held = in_use(site), parked(site)
    out = []
    for pool, names in pools.items():
        members = set(names)
        out.append(PoolReport(
            pool, tuple(sorted(members & active)), tuple(sorted(members & held)),
            tuple(sorted((members & set(retired)) - active - held)),
            tuple(n for n in names if n not in active | held | set(retired))))
    pooled = {n for names in pools.values() for n in names}
    return NamesReport(
        tuple(out), default_pool(site),
        tuple(sorted(active - pooled)), tuple(sorted(held - pooled)),
        tuple(sorted(set(retired) - pooled - active - held)), dict(retired),
        tuple(f"{n} is retired ({retired[n]}) and in use"
              for n in sorted(set(retired) & (active | held))))


def default_pool(site: Site) -> str | None:
    return site.names.default or next(iter(site.names.pools), None)


def check(site: Site, name: str) -> str | None:
    """None when `name` is free, else why not."""
    if name in in_use(site):
        return f"{name} is in use"
    if name in parked(site):
        return f"{name} is parked (hosts/{name}.yml has parked: true)"
    if name in site.names.retired:
        return f"{name} is retired: {site.names.retired[name]}"
    if not any(name in names for names in site.names.pools.values()):
        return f"{name} is in no pool ({', '.join(site.names.pools) or 'names.yml has none'})"
    return None


def require_free(site: Site, name: str) -> str:
    reason = check(site, name)
    if reason:
        raise IntakeError(NAME_TAKEN, reason)
    return name


def next_name(site: Site, pool: str | None = None) -> str:
    """The first free name of `pool`, else of the site's default pool."""
    pool = pool or default_pool(site)
    if pool is None or pool not in site.names.pools:
        raise IntakeError(NO_POOL, f"no pool {pool!r}; pools: "
                          f"{', '.join(site.names.pools) or 'none (names.yml)'}")
    free = next(p.free for p in report(site).pools if p.pool == pool)
    if not free:
        raise IntakeError(POOL_EMPTY, f"pool {pool} has no free name")
    return free[0]


def plan_park(site_dir: Path, site: Site, host: str) -> Plan:
    """`parked: true` on the host: kept in the model, reached by no converge, its name not
    free."""
    if host not in site.hosts:
        raise IntakeError(USAGE, f"no host {host}")
    if site.hosts[host].parked:
        raise IntakeError(USAGE, f"{host} is parked already")
    rel = f"hosts/{host}.yml"
    old = read_text(site_dir, rel)
    data = yamledit.load(old)
    data["parked"] = True
    files = (FileChange(rel, old, yamledit.dump(data)),)
    checked(site_dir, files)
    return Plan(site_dir, f"park {host}", files, data={"host": host})


def plan_retire(site_dir: Path, site: Site, name: str, went_to: str) -> Plan:
    """`name` into names.yml's retired list with where the machine went. A name with a
    host file is refused: the host goes from the model first."""
    if name in site.hosts:
        raise IntakeError(USAGE, f"{name} has hosts/{name}.yml; remove the host first")
    if name in site.names.retired:
        raise IntakeError(USAGE, f"{name} is retired already: {site.names.retired[name]}")
    if not went_to.strip():
        raise IntakeError(USAGE, "where the machine went is required")
    old = read_text(site_dir, NAMES_FILE)
    data = yamledit.load(old) if old else None
    if data is None:
        data = yamledit.load("pools: {}\n")
    entries = data.get("retired")
    if entries is None:
        data["retired"] = entries = yamledit.block_seq([])
    entries.append(yamledit.flow({"name": name, "went_to": went_to}))
    files = (FileChange(NAMES_FILE, old, yamledit.dump(data)),)
    checked(site_dir, files)
    return Plan(site_dir, f"retire {name}", files, data={"name": name, "went_to": went_to})
