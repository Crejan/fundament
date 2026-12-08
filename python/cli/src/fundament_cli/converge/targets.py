"""What a run converges (runner design note 6; decision 37) and the files that tell
`converge.yml` so: the limit, `fundament_run` and the inventory source.

`run.yml` reaches the child as `-e @run.yml`, which Ansible loads trusted as a template:
every string in it would render. So its one mapping carries the `!unsafe` tag, which makes
the whole subtree data (site rows name tags and roles); only the top key is trusted, and
the play's own expressions read the values without rendering them.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from fundament_model._check import NAME
from fundament_model.bindings import Refusal
from fundament_model.entities import MANAGED, PHASES, SITE_ROLE, TIERS
from fundament_model.inventory import group_name, hubs_of, secret_refs, unreachable_targets
from fundament_model.loader import site_roles_root
from fundament_model.profile_table import RoleEntry, params_for, role_list

from .ansible_cfg import INVENTORY, LIMIT, RUN_VARS
from .errors import Refused

RUN_VAR = "fundament_run"
PLUGIN = "fundament.core.site"
SITE_PARAMS = "site-params"


@dataclass(frozen=True)
class Targets:
    hosts: tuple[str, ...]  # converged in full
    hub_only: tuple[str, ...]  # hubs of a limited run, refreshed only (decision 37)
    hubs: dict[str, dict[str, list[str]]] = field(default_factory=dict)  # hub -> reasons, for
    # Hubs the product does not manage (an appliance): reported, not refreshed by this run.
    dropped: dict[str, dict[str, list[str]]] = field(default_factory=dict, compare=False)
    # Managed hubs no connection derives for, with why: reported before any play and
    # left out, so they never surface as an unreachable host mid-run.
    unreached: dict[str, dict[str, Any]] = field(default_factory=dict, compare=False)
    # Hubs of the model that are planned, not installed yet: reported, never reached.
    planned: dict[str, dict[str, list[str]]] = field(default_factory=dict, compare=False)


def targets(site, inv, limits: list[str], no_hubs: bool = False,
            site_dir: Path | None = None) -> Targets:
    """Without a limit every managed host; a limit names model hosts or classes, never a
    pattern, and adds the managed hubs of what it names unless `no_hubs`; a hub that is not
    managed is dropped and named, never reached by a play, and so is a managed hub no
    connection derives for, with the finding that says why, and a hub that is planned, not
    installed yet. Without a limit the targets are the managed hosts, which a planned host is
    not."""
    managed = set(inv.groups.get(MANAGED, ()))
    if not limits:
        return Targets(tuple(sorted(managed)), ())
    chosen: set[str] = set()
    for name in limits:
        from .cli import part_host_refusal

        if refusal := part_host_refusal(site, name, site_dir):
            raise Refused(f"--limit {refusal}")
        is_host, is_class = name in site.hosts, name in site.catalogue.classes
        if is_host and is_class:
            raise Refused(f"--limit {name}: both a host and a class; rename one in the model")
        if is_class:
            members = set(inv.groups.get(group_name("class", name), ()))
            if not members:
                raise Refused(f"--limit {name}: no host of the run has class {name}")
            chosen |= members
        elif is_host:
            if site.hosts[name].travelling:
                raise Refused(f"--limit {name}: a travelling machine of site {site.part.site}, "
                              "a device here; its site converges it, the part never does")
            if site.hosts[name].planned:
                raise Refused(f"--limit {name}: planned, not installed yet; remove `planned` "
                              "from its host file to install it")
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
    findings = unreachable_targets(site) if rows else {}
    kept = {h: e for h, e in rows.items() if h in managed and h not in findings}
    waiting = {h: e for h, e in rows.items() if site.hosts[h].planned}
    return Targets(tuple(sorted(chosen)), tuple(kept), kept,
                   {h: e for h, e in rows.items() if h not in managed and h not in waiting},
                   {h: {**e, "why": findings[h].line} for h, e in rows.items()
                    if h in managed and h in findings}, waiting)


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


def waves(of: Mapping[str, int], hosts: Iterable[str]) -> list[list[str]]:
    """The run's hosts in the order a tier applies their roles, a slot's writer before its
    readers (`converge_waves`: host -> wave, others in wave 0)."""
    hosts = sorted(set(hosts))
    numbers = sorted({of.get(h, 0) for h in hosts}) or [0]
    return [[h for h in hosts if of.get(h, 0) == n] for n in numbers]


def site_role_sources(site, site_dir: Path) -> dict[str, str]:
    """Each site role -> its directory under the snapshot `site_dir`'s roles directory
    (`site_roles_root`: its own `collections/` or the shared one). A row of one runs
    through SITE_ROLE: staged on the host and started there, so its name never reaches
    include_role and its code never loads in the child (decision 69)."""
    root = site_roles_root(site_dir)
    return {name: str(Path(root, "ansible_collections", *name.split(".")[:2], "roles",
                           name.split(".")[2]))
            for name, role in site.catalogue.roles.items() if role.site}


def run_vars(site_dir: Path, checkout: Path, commit: str, run_id: str, chosen: Targets,
             roles, plan, slots: tuple[str, ...], awaited: Mapping[str, str],
             order: list[list[str]], sources: Mapping[str, str],
             site_params: Path) -> dict[str, Any]:
    """`site_dir` is the run's snapshot of the checked commit, every loader's site;
    `checkout` the operator's site directory, where the gate writes public halves; `slots`
    is `run_slots(site, targets, hub_only)`, the set the gate takes, `awaited` the ones of
    them another host's converge writes (`awaited_slots`), `order` the waves a tier applies
    its roles in (`waves`); `sources` the site
    roles (`site_role_sources`). A row's `run` is what converge.yml includes."""
    return {RUN_VAR: {
        "site_dir": str(site_dir), "checkout": str(checkout), "commit": commit,
        "run_id": run_id,
        "targets": list(chosen.hosts), "hub_only": list(chosen.hub_only),
        "hubs": chosen.hubs, "tiers": plan, "slots": list(slots),
        "awaited": dict(awaited), "waves": order,
        "site_params": str(site_params),
        "tier_roles": {t: [{"role": e.role, "run": SITE_ROLE if e.role in sources else e.role,
                            "source": sources.get(e.role, ""), "phase": e.phase,
                            "tags": list(e.tags)}
                           for e in entries] for t, entries in roles.items()}}}


class _Unsafe(dict):
    """A mapping the dumper writes under `!unsafe`."""


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(_Unsafe, lambda d, data: d.represent_mapping("!unsafe", data))
# A slot's ref is a str subclass, which the safe dumper refuses to write.
_Dumper.add_multi_representer(str, lambda d, data: d.represent_str(str.__str__(data)))


def unsafe_yaml(name: str, value: Mapping) -> str:
    """`{name: !unsafe value}` as YAML: Ansible loads the whole subtree as data, never as a
    template. A YAML dumper, not JSON under the tag: JSON writes a non-BMP character as a
    surrogate pair, which the YAML loader refuses."""
    return yaml.dump({name: _Unsafe(value)}, Dumper=_Dumper, sort_keys=True,
                     allow_unicode=False, default_flow_style=False)


class _UnsafeText(str):
    """A string the dumper writes under `!unsafe`, a mapping key too."""


_Dumper.add_representer(_UnsafeText, lambda d, data: d.represent_scalar("!unsafe", str(data)))


def _unsafe_strings(value: Any) -> Any:
    """`value` with every string tagged and every other scalar plain: ansible-core before
    2.19 turns an int under `!unsafe` into a string, which argument specs then refuse."""
    if isinstance(value, str):
        return _UnsafeText(value)
    if isinstance(value, Mapping):
        return {_unsafe_strings(k): _unsafe_strings(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_unsafe_strings(v) for v in value]
    return value


def params_yaml(values: Mapping[str, Any]) -> str:
    """One top-level variable per option, for the host's `-e @params.yml`. The whole-mapping
    form of `unsafe_yaml` cannot serve: extra vars must be top-level names. A value is never
    rendered on the host, as on the controller."""
    return yaml.dump({k: _unsafe_strings(v) for k, v in values.items()}, Dumper=_Dumper,
                     sort_keys=True, allow_unicode=False, default_flow_style=False)


def secret_refs_path(params: Path) -> Path:
    """Beside a site role's params file: its secret options' refs (`option -> ref`)."""
    return params.with_name(f"{params.name.removesuffix('.yml')}.refs.json")


def write_site_params(run: Path, site, hosts: Iterable[str]) -> None:
    """`<run>/site-params/<host>/<role>.yml` per target host and site role, and beside it the
    refs of its secret options: the store gates in the child, so `fundament.core.site_params`
    resolves them there and appends them to what the host gets. A refused input has no value;
    the pre-flight refuses the host."""
    catalogue = site.catalogue
    for host in hosts:
        values = params_for(site, host)
        for entry in role_list(site, host):
            if not catalogue.roles[entry.role].site:
                continue
            prefix = f"{entry.role}."
            mine = {k[len(prefix):]: p.value for k, p in values.items() if k.startswith(prefix)}
            folder = run / SITE_PARAMS / host
            folder.mkdir(parents=True, exist_ok=True)
            params = folder / f"{entry.role}.yml"
            # A `persons:` secret is login -> Lookup: its refs nest the same way.
            refs = {k: r for k, v in mine.items() if (r := secret_refs(v)) is not None}
            params.write_text(params_yaml({k: v for k, v in mine.items()
                                           if k not in refs and not isinstance(v, Refusal)}))
            secret_refs_path(params).write_text(json.dumps(refs))


CONNECTION = "connection.yml"


def write_connection(run: Path, site, target: str) -> Path:
    """`<run>/site-params/<target>/connection.yml` and its refs: the inner run's become
    password where the target's sudo asks for one, resolved by `fundament.core.site_params`
    on the carrier's stage like a site role's secret, never on a command line."""
    folder = run / SITE_PARAMS / target
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / CONNECTION
    path.write_text("{}\n")
    refs = ({"ansible_become_password": f"host/{target}/become-password"}
            if site.hosts[target].login["become"] == "sudo-password" else {})
    secret_refs_path(path).write_text(json.dumps(refs))
    return path


def write_run_files(run: Path, site_dir: Path, variables: dict[str, Any],
                    chosen: Targets, as_of: str | None = None) -> None:
    """The runner-owned inputs of the play (B4): `run.yml` (untrusted, see the module),
    the limit, and the inventory source (`write_source`), which the plugin reads as its own
    trust boundary (it sets the site path as plain data). `as_of`, the pinned commit's time,
    goes into the source: the plugin loads the site with it (`Site.as_of`)."""
    hosts = sorted(set(chosen.hosts) | set(chosen.hub_only))
    if bad := [h for h in hosts if not isinstance(h, str) or not NAME.fullmatch(h)]:
        raise Refused(f"limit: {bad[0]!r} is not a model host name; the limit file holds "
                      "names only")
    (run / RUN_VARS).write_text(unsafe_yaml(RUN_VAR, variables[RUN_VAR]))
    (run / LIMIT).write_text("".join(f"{h}\n" for h in hosts))
    write_source(run, site_dir, as_of)


def write_source(run: Path, site_dir: Path, as_of: str | None = None) -> None:
    """The run's inventory source, every verb's: `site_dir` is what the plugin loads, the
    snapshot of a site or of one part of it."""
    source = {"plugin": PLUGIN, "site": str(site_dir)} | ({"as_of": as_of} if as_of else {})
    (run / INVENTORY).write_text(json.dumps(source) + "\n")


def add_ways(run: Path, ways: Mapping[str, Mapping[str, Any]]) -> None:
    """The ways the run chose (`ways.choose`), into its inventory source."""
    source = json.loads((run / INVENTORY).read_text())
    (run / INVENTORY).write_text(json.dumps(source | {"ways": ways}) + "\n")
