"""What a machine boots: the effective kernel block of a host and its boot line.

Levels, low to high: hardware row, the row's CPU, product class, site class, host. Which level
may write which field is the parser's (`catalogue`, `load_net`). The line is the owned tokens
(consoles, isolation) followed by the merge of every level's cmdline; the product's table of
flavours, `catalogue/kernels.yml`, has no site layer.
"""

from __future__ import annotations

from functools import cache
from importlib import resources
from typing import Any

import yaml

from ._parse import KERNEL_NONE, boot_key, cpu_ids
from .entities import KernelBlock, Site
from .errors import ModelError
from .query import classes_of, os_like, os_of, require_host

# Any flag list drops the implicit `domain`, so it is written out beside `managed_irq`, which
# keeps the IRQs the kernel manages off the isolated CPUs.
ISOLCPUS_FLAGS = "domain,managed_irq"


@cache
def kernels() -> dict[str, Any]:
    """catalogue/kernels.yml: family -> flavour -> row, and the family's `metas`."""
    source = resources.files(__package__).joinpath("catalogue", "kernels.yml")
    return yaml.safe_load(source.read_text(encoding="utf-8"))


def _class_levels(site: Site, host: str) -> list[tuple[str, list[tuple[str, KernelBlock]]]]:
    """The product's classes, then the site's: each one level, whose classes have no order."""
    specs = [site.catalogue.classes[c] for c in sorted(classes_of(site, host))
             if c in site.catalogue.classes]
    return [(label, [(f"class {s.name}", s.kernel) for s in specs
                     if s.kernel is not None and s.site is is_site])
            for label, is_site in (("product class", False), ("site class", True))]


def _levels(site: Site, host: str) -> list[tuple[str, list[tuple[str, KernelBlock]]]]:
    h = require_host(site, host)
    cat = site.catalogue
    hw = cat.hardware.get(h.hardware or "")
    cpu = cat.cpus.get(hw.cpu or "") if hw is not None else None
    levels: list[tuple[str, list[tuple[str, KernelBlock]]]] = []
    if hw is not None and hw.kernel is not None:
        levels.append(("hardware", [(f"hardware {hw.name}", hw.kernel)]))
    if cpu is not None and cpu.kernel is not None:
        levels.append(("cpu", [(f"cpu {cpu.name}", cpu.kernel)]))
    levels += _class_levels(site, host)
    if h.kernel is not None:
        levels.append(("host", [("host", h.kernel)]))
    return levels


def flavour(site: Site, host: str) -> str | None:
    """The word the highest level states; None: the kernel is left alone."""
    word: str | None = None
    for _label, sources in _levels(site, host):
        here = {b.flavour: who for who, b in sources if b.flavour is not None}
        if len(here) > 1:
            raise ModelError([f"host {host} kernel: {', '.join(sorted(here.values()))} state "
                              f"different flavours; they have no order"])
        for value in here:
            word = value
    return None if word == KERNEL_NONE else word


def kernel_row(site: Site, host: str) -> dict[str, Any] | None:
    """The flavour's row of kernels.yml with its name and the family's `metas`."""
    word = flavour(site, host)
    if word is None:
        return None
    family = os_like(site, host)
    table = kernels().get(family or "", {})
    row = table.get("flavours", {}).get(word)
    if row is None:
        raise ModelError([f"host {host} kernel: flavour {word} is not in kernels.yml for family "
                          f"{family}"])
    # Keyed by release, the family's own host needs its release named; a family that is only
    # `like` this one states releases of its own, which the converge matches by the host's fact.
    releases = [key for key in row.get("packages", {}) if key[0].isdigit()]
    system = os_of(site, host)
    if releases and system is not None and system.family == family \
            and system.release not in releases:
        raise ModelError([f"host {host} kernel: flavour {word} has no packages for {family} "
                          f"{system.release}, only for {', '.join(releases)}"])
    return {"flavour": word, "isolation": False, "metas": table.get("metas", ""), **row}


def isolated_flavour(site: Site, host: str) -> bool:
    return bool((kernel_row(site, host) or {}).get("isolation"))


def isolated_cpus(site: Site, host: str) -> list[int]:
    """The effective set, ids once each. Inert on a CPU row under a flavour without isolation,
    since a plain host shares the CPU; a mistake on the host itself (`check_kernels`)."""
    if not isolated_flavour(site, host):
        return []
    h = require_host(site, host)
    hw = site.catalogue.hardware.get(h.hardware or "")
    cpu = site.catalogue.cpus.get(hw.cpu or "") if hw is not None else None
    value = (h.kernel.isolated_cpus if h.kernel is not None else None) \
        or (cpu.kernel.isolated_cpus if cpu is not None and cpu.kernel is not None else None)
    return [] if value in (None, KERNEL_NONE) else cpu_ids(value)


def _canonical(ids: list[int]) -> str:
    """2,3,4,7 as 2-4,7: one spelling, so the line is stable."""
    runs: list[list[int]] = []
    for i in ids:
        if runs and runs[-1][1] == i - 1:
            runs[-1][1] = i
        else:
            runs.append([i, i])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def _merged(site: Site, host: str) -> dict[str, str]:
    merged: dict[str, tuple[str, str]] = {}  # key -> (token, who said it)
    problems: list[str] = []
    for _label, sources in _levels(site, host):
        adds: dict[str, tuple[str, str]] = {}
        removes: dict[str, str] = {}
        for who, block in sources:
            for key in block.remove:
                removes.setdefault(key, who)
            for token in block.add:
                key = boot_key(token)
                if key in adds and adds[key][0] != token:
                    problems.append(f"host {host} boot line: key {key}: {adds[key][1]} says "
                                    f"{adds[key][0]}, {who} says {token}; they have no order")
                adds.setdefault(key, (token, who))
        for key in sorted(set(adds) & set(removes)):
            problems.append(f"host {host} boot line: key {key}: {adds[key][1]} adds it, "
                            f"{removes[key]} removes it; they have no order")
        for key in removes:
            merged.pop(key, None)
        for key, (token, who) in adds.items():
            if key in merged and merged[key][0] != token:
                problems.append(
                    f"host {host} boot line: key {key}: {merged[key][1]} says {merged[key][0]}, "
                    f"{who} says {token}; to replace a lower level, remove {key} at the higher one")
            merged.setdefault(key, (token, who))
    if problems:
        raise ModelError(problems)
    return {key: token for key, (token, _who) in merged.items()}


def _console_tokens(site: Site, host: str, speed: Any) -> list[str]:
    """tty0 first, the row's order after it: the last becomes /dev/console and shows the disk
    passphrase prompt."""
    h = require_host(site, host)
    hw = site.catalogue.hardware.get(h.hardware or "")
    if h.kind != "machine" or hw is None or not hw.consoles:
        return []
    tokens = [] if any(c.split(",")[0] == "tty0" for c in hw.consoles) else ["console=tty0"]
    for console in hw.consoles:
        name, _, rate = console.partition(",")
        virtual = name[3:].isdigit()
        tokens.append(f"console={name}" if virtual else f"console={name},{rate or speed}n8")
    return tokens


def boot_line(site: Site, host: str, console_speed: Any = "115200") -> list[str]:
    """Owned tokens, then the merge, each once."""
    ids = _canonical(isolated_cpus(site, host))
    isolation = [f"isolcpus={ISOLCPUS_FLAGS},{ids}", f"nohz_full={ids}", f"rcu_nocbs={ids}"] \
        if ids else []
    merged = list(_merged(site, host).values())
    return _console_tokens(site, host, console_speed) + isolation + merged


def carries_guests(site: Site, host: str) -> bool:
    return any(spec.guests for cls in classes_of(site, host)
               if (spec := site.catalogue.classes.get(cls)) is not None)


def check_kernels(site: Site) -> list[str]:
    """The load's refusals: a flavour the family lacks, classes without an order, a conflict in
    the merge, an isolated set a host states under a flavour without isolation."""
    problems: list[str] = []
    for name, h in site.hosts.items():
        try:
            row = kernel_row(site, name)
            boot_line(site, name)
        except ModelError as refused:
            problems += refused.problems
            continue
        stated = h.kernel.isolated_cpus if h.kernel is not None else None
        if stated not in (None, KERNEL_NONE) and not (row or {}).get("isolation"):
            problems.append(f"host {name} kernel: isolated_cpus {stated} under "
                            f"{(row or {}).get('flavour', 'no flavour')}, which isolates nothing")
    return problems
