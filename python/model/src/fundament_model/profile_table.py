"""The profile table per host: its profiles, its ordered role list, each role option's value
and the level it came from (`profile-table.md` 3.1-3.3).

The table is catalogue data (`profiles.yml`, product and site layers, validated at load).
A host's roles follow from its classes and hardware row alone: profiles of its classes,
rows whose predicate holds, sorted by phase then table position, each role once. Its
values resolve top-down: host (per-host options only), hardware row, the row's CPU, site
class, product class, role default.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# ROLE and ANSIBLE_TAGS are the runner's too: a role it resolves, a --tags it passes.
from ._check import ANSIBLE_TAGS, ROLE, Check  # noqa: F401
from .catalogue import row_key
from .datasets import backups_on
from .entities import Cpu, HardwareProfile, ProfileRow, Site
from .operations import diag_nouns
from .params import check_value, lookup_problem
from .people import backend
from .query import classes_of, expand_classes, require_host

LEVELS = ("host", "hardware", "cpu", "site-class", "product-class", "default")


@dataclass(frozen=True)
class RoleEntry:
    role: str
    phase: str
    tags: tuple[str, ...]


@dataclass(frozen=True)
class Param:
    value: Any
    level: str  # one of LEVELS


def _hardware(site: Site, host: str) -> HardwareProfile | None:
    return site.catalogue.hardware.get(site.hosts[host].hardware or "")


def _cpu(site: Site, host: str) -> Cpu | None:
    hw = _hardware(site, host)
    return site.catalogue.cpus.get(hw.cpu or "") if hw else None


def realm_member(site: Site, host: str) -> bool:
    """A directory site's host with a class that carries the directory client; derived
    from the classes, never probed from a client's configuration."""
    require_host(site, host)
    cat = site.catalogue
    return backend(site) == "directory" and any(
        cat.classes[c].realm for c in classes_of(site, host) if c in cat.classes)


# The facts a profile row's `when` may name: the one vocabulary, the load check reads it.
PREDICATES: dict[str, Callable[[Site, str], bool]] = {
    "hardware_gpu": lambda site, host: bool((hw := _hardware(site, host)) and hw.gpu),
    "hardware_module": lambda site, host: bool((hw := _hardware(site, host)) and hw.modules),
    "hardware_psu_sensors": lambda site, host: bool(
        (hw := _hardware(site, host)) and hw.bmc and hw.bmc.get("sensors")),
    "backups": lambda site, host: bool(backups_on(site, host)),
    "diag": lambda site, host: bool(diag_nouns(site, host)),
    "realm_member": realm_member,
}


def profiles(site: Site, host: str) -> tuple[str, ...]:
    """The profiles of every class the host has, implied ones included, in table order."""
    cat = site.catalogue
    names = {p for cls in classes_of(site, host) if cls in cat.classes
             for p in cat.classes[cls].profiles}
    return tuple(p for p in cat.profiles if p in names)


def _rows(site: Site, host: str) -> list[ProfileRow]:
    cat = site.catalogue
    rows = [r for p in profiles(site, host) for r in cat.profiles[p]
            if r.when is None or PREDICATES[r.when](site, host)]
    return sorted(rows, key=lambda r: row_key(cat, r))


def role_list(site: Site, host: str) -> tuple[RoleEntry, ...]:
    """The host's roles in converge order: phase, then table position; a role two
    profiles list runs once, at its earliest row (`after` holds by the load check)."""
    require_host(site, host)
    if site.hosts[host].parked:
        return ()
    seen: dict[str, RoleEntry] = {}
    for row in _rows(site, host):
        seen.setdefault(row.role, RoleEntry(row.role, row.phase, row.tags))
    return tuple(seen.values())


def _same(values: list[Any]) -> bool:
    return all(v == values[0] for v in values[1:])


def resolve(site: Site, host: str) -> tuple[dict[str, Param], list[str]]:
    """Every option of every role the host runs with its value and level, and the
    problems: classes disagreeing with nothing above them, a required option no level
    sets."""
    cat = site.catalogue
    h = site.hosts[host]
    hw, cpu = _hardware(site, host), _cpu(site, host)
    classes = sorted(expand_classes(cat, h.classes))
    out: dict[str, Param] = {}
    problems: list[str] = []
    c = Check()
    for entry in role_list(site, host):
        role = cat.roles[entry.role]
        for option, spec in role.params.items():
            key = f"{role.name}.{option}"
            found: Param | None = None
            if option in role.per_host and key in h.params:
                found = Param(h.params[key], "host")
            elif hw is not None and key in hw.params:
                found = Param(hw.params[key], "hardware")
            elif cpu is not None and key in cpu.params:
                found = Param(cpu.params[key], "cpu")
            else:
                for level, table in (("site-class", cat.site_class_params),
                                     ("product-class", cat.class_params)):
                    given = [(cls, table[cls][key]) for cls in classes
                             if key in table.get(cls, {})]
                    if not given:
                        continue
                    if not _same([v for _, v in given]):
                        problems.append(
                            f"host {host}: {key}: {level} values disagree ("
                            + ", ".join(f"{cls} {v!r}" for cls, v in given)
                            + "); set it on the host's hardware row or a class above")
                    found = Param(given[0][1], level)
                    break
            if found is None:
                if spec.required:
                    problems.append(f"host {host}: {key} is required and no level sets it")
                    continue
                found = Param(spec.default, "default")
            value = check_value(c, spec, found.value, f"host {host} {key}")
            # The value a host gets, defaults and a record's field defaults filled in: the
            # one point every level passes (decision 46 ruling 3, review L3a).
            if not lookup_problem(c, value, f"host {host} {key} ({found.level})"):
                out[key] = Param(value, found.level)
    return out, problems + c.problems


def params_for(site: Site, host: str) -> dict[str, Param]:
    """`<role>.<option>` -> Param(value, level) for every role the host runs."""
    require_host(site, host)
    return resolve(site, host)[0]


def check_table(site: Site) -> list[str]:
    """Every host's role list and values resolve; run once by the loader."""
    return [p for host in sorted(site.hosts) for p in resolve(site, host)[1]]


def params_redundant(site: Site) -> list[str]:
    """Values that equal the role default: a copy of a default reads as a site decision
    (`profile-table.md` trap 12). Reported, not refused."""
    cat = site.catalogue

    def default(key: str) -> tuple[bool, Any]:
        role, _, option = key.rpartition(".")
        spec = cat.roles[role].params[option]
        return (not spec.required), spec.default

    tables = [(f"profiles.yml product class {cls}", v) for cls, v in cat.class_params.items()]
    tables += [(f"profiles.yml site class {cls}", v) for cls, v in cat.site_class_params.items()]
    tables += [(f"hardware {hw.name}", hw.params) for hw in cat.hardware.values()]
    tables += [(f"cpu {cpu.name}", cpu.params) for cpu in cat.cpus.values()]
    tables += [(f"host {h.name}", h.params) for h in site.hosts.values()]
    out = []
    for where, values in tables:
        for key, value in values.items():
            has, value_default = default(key)
            if has and value == value_default:
                out.append(f"{where}: {key} is the role default {value!r}")
    return out
