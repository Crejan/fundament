"""intake: names.yml, the site's name pools and retired names (`doc/enroll.md#names`).

    pools: {<pool>: [<name>, ...]}   ordered; `fundament names next` takes the first free
    default: <pool>                  optional; the pool drawn from without --pool
    retired: [{name, went_to}]       never handed out again; where the machine went

A name in two pools, a retired name twice and a default that is no pool are refused. Names
in use and parked derive from the hosts, never from this file.
"""

from __future__ import annotations

from typing import Any

from ._check import NAME, Check
from .entities import NamePools


def names_of(c: Check, data: Any) -> NamePools:
    where = "names.yml"
    if data is None:
        return NamePools({}, {}, None)
    if not c.mapping(data, where, ("pools",), ("default", "retired")):
        return NamePools({}, {}, None)
    pools: dict[str, tuple[str, ...]] = {}
    seen: dict[str, str] = {}
    raw = data["pools"]
    if not isinstance(raw, dict):
        c.add(f"{where}: pools is a mapping of pool to a list of names")
        raw = {}
    for pool, names in raw.items():
        here = f"{where} pool {pool}"
        if not isinstance(pool, str) or not NAME.fullmatch(pool):
            c.add(f"{here}: not a valid pool name")
            continue
        if not isinstance(names, list) or not all(
                isinstance(n, str) and NAME.fullmatch(n) for n in names):
            c.add(f"{here}: a list of host names (lower case, digits, hyphens)")
            continue
        for name in names:
            if name in seen:
                c.add(f"{where}: {name} is in both {seen[name]} and {pool}")
            seen.setdefault(name, pool)
        pools[pool] = tuple(dict.fromkeys(names))
    retired: dict[str, str] = {}
    entries = data.get("retired") or []
    if not isinstance(entries, list):
        c.add(f"{where}: retired is a list of {{name, went_to}}")
        entries = []
    for entry in entries:
        if not c.mapping(entry, f"{where} retired", ("name", "went_to")):
            continue
        name = c.text(entry, "name", f"{where} retired", pattern=NAME)
        went = c.text(entry, "went_to", f"{where} retired {name}")
        if name is None or went is None:
            continue
        if name in retired:
            c.add(f"{where}: {name} is retired twice")
        retired[name] = went
    default = c.text(data, "default", where, default=None, pattern=NAME)
    if default is not None and default not in pools:
        c.add(f"{where}: default {default} is no pool ({', '.join(pools) or 'none'})")
        default = None
    return NamePools(pools, retired, default)
