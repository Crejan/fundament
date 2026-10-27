"""The inventory projection and the hub index: what the inventory plugin renders, as data.

`inventory(site)` is `inventory/projection.md` 3.2-3.5: every model host but devices as
an inventory host named like the model host, its variables plain values (a secret is a
lazy lookup expression, never a value), and computed groups `<axis>_<name>`. The plugin
is a thin wrapper that adds the site directory (`fundament_site_dir`) and the run's SSH
identity. `hubs_of(site, host)` names the hosts whose derived data includes a host, the
targets a one-host converge refreshes (decision 37).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .datasets import pools_on
from .entities import HOST_KINDS, MANAGED, Site
from .errors import ModelError
from .guests import connection
from .operations import tier_of
from .people import directory_services
from .policy import routed_segments
from .profile_table import params_for, profiles, realm_member, role_list
from .query import expand_classes, providers, require_host, scrape_targets, serving
from .resolve import host_addresses, router, site_addresses

# The remote connection that runs a guest's tasks through `pct` on its node, and the
# variable naming the guest; the plugin's documented names, not exercised by a run here.
PCT_CONNECTION = "community.proxmox.proxmox_pct_remote"
PCT_VMID = "proxmox_vmid"
SECRET_LOOKUP = "fundament.core.secret"
_GROUP = re.compile(r"[^A-Za-z0-9_]")


@dataclass(frozen=True)
class Hub:
    host: str
    reasons: tuple[str, ...]  # scrape, dns, dhcp, router, identity, backup


@dataclass(frozen=True)
class Inventory:
    hosts: dict[str, dict[str, Any]]  # host -> its variables, keys sorted
    groups: dict[str, tuple[str, ...]]  # group -> members, sorted; empty groups kept
    all_vars: dict[str, Any]
    # A managed host or a play target -> why no connection derives (it has no ansible_host).
    unreachable: dict[str, str]


def hubs_of(site: Site, host: str) -> tuple[Hub, ...]:
    """The hosts whose derived data includes `host`: its scraper, the resolvers and DHCP
    servers serving its segments, the routers of its routed segments, the directory if
    it is a realm member, the hosts running backup entries whose source is on it."""
    h = require_host(site, host)
    if h.parked:
        return ()
    addrs = site_addresses(site)
    segments = {a.segment for a in host_addresses(addrs, host)}
    found: dict[str, set[str]] = {}

    def add(hub: str, reason: str) -> None:
        if hub != host and not site.hosts[hub].parked:
            found.setdefault(hub, set()).add(reason)

    if any(t.host == host for t in scrape_targets(site)):
        for svc in site.services.values():
            if svc.type == "prometheus":
                for scraper in providers(site, svc.name):
                    add(scraper, "scrape")
    for reason, kind in (("dns", lambda t: t.name == "dns"), ("dhcp", lambda t: t.leases)):
        for seg in sorted(segments):
            for _, rec in serving(site, addrs, seg, kind):
                add(rec.owner, reason)
    for seg in routed_segments(site):
        rec = router(site, addrs, seg)
        if seg in segments and rec is not None:
            add(rec.owner, "router")
    if realm_member(site, host):
        for svc in directory_services(site):
            for server in providers(site, svc):
                add(server, "identity")
    pools = {p.name for p in pools_on(site, host)}
    provided = {s for s in site.services if host in providers(site, s)}
    for entry in site.backups.entries.values():
        kind, value = entry.source
        if (kind == "zfs" and any(r.split("/")[0] in pools for r in value)) or (
                kind == "service" and value in provided):
            add(entry.host, "backup")
    return tuple(Hub(hub, tuple(sorted(reasons))) for hub, reasons in sorted(found.items()))


def group_name(axis: str, name: str) -> str:
    return f"{axis}_{_GROUP.sub('_', name)}"


def _groups(site: Site) -> tuple[dict[str, list[str]], list[str]]:
    """Every computed group, empty ones included, and the names two model names share."""
    cat = site.catalogue
    names: dict[str, str] = {}
    problems: list[str] = []
    out: dict[str, list[str]] = {}

    def declare(axis: str, name: str) -> str:
        group = group_name(axis, name) if axis else name
        other = names.setdefault(group, f"{axis or 'group'} {name}")
        if other != f"{axis or 'group'} {name}":
            problems.append(f"inventory group {group}: {other} and {axis} {name} map to it")
        out.setdefault(group, [])
        return group

    for kind in sorted(HOST_KINDS - {"device"}):
        declare("kind", kind)
    for cls in sorted(cat.classes):
        declare("class", cls)
    for profile in cat.profiles:
        declare("profile", profile)
    for row in sorted(cat.hardware):
        declare("hw", row)
    for host in sorted(site.hosts):
        parent = site.hosts[host]
        if any(cat.classes[c].guests for c in expand_classes(cat, parent.classes)
               if c in cat.classes) or any(
                h.placement and h.placement.parent == host for h in site.hosts.values()):
            declare("parent", host)
    declare("", MANAGED)
    declare("", "parked")
    for host in sorted(site.hosts):
        h = site.hosts[host]
        if h.kind == "device":
            continue
        if h.parked:
            out["parked"].append(host)
            continue
        classes = expand_classes(cat, h.classes)
        member = [group_name("kind", h.kind)]
        member += [group_name("class", c) for c in classes]
        member += [group_name("profile", p) for p in profiles(site, host)]
        if h.hardware:
            member.append(group_name("hw", h.hardware))
        if h.placement is not None:
            member.append(group_name("parent", h.placement.parent))
        if MANAGED in classes:
            member.append(MANAGED)
        for group in member:
            out.setdefault(group, []).append(host)
    return out, problems


def _transport(site: Site, host: str) -> tuple[dict[str, Any], str | None]:
    """The host's connection variables, or why none derives."""
    try:
        conn = connection(site, host)
    except ModelError as exc:
        return {}, exc.problems[0]
    out: dict[str, Any] = {"ansible_host": conn.address, "ansible_user": conn.user}
    if conn.method == "pct":
        out["ansible_connection"] = PCT_CONNECTION
        out[PCT_VMID] = site.hosts[host].placement.vmid
    elif conn.via is not None:
        try:
            jump = connection(site, conn.via)
        except ModelError as exc:
            return {}, f"{host}: carrier {conn.via}: {exc.problems[0]}"
        # The plugin writes the ProxyCommand naming the run's automation identity.
        out["fundament_jump"] = {"host": conn.via, "address": jump.address, "user": jump.user}
    if conn.bootstrap is not None:
        out["fundament_bootstrap"] = conn.bootstrap
    login = site.hosts[host].login
    if login is not None:
        out["ansible_become"] = login["become"] != "none"
        if login["become"] != "none":
            out["ansible_become_method"] = "sudo"
        if login["become"] == "sudo-password":
            out["ansible_become_password"] = (
                f"{{{{ lookup('{SECRET_LOOKUP}', 'host/{host}/become-password') }}}}")
    return out, None


def _host_vars(site: Site, host: str) -> tuple[dict[str, Any], str | None]:
    h = site.hosts[host]
    out, unreachable = _transport(site, host)
    out.update({
        "fundament_host": host, "fundament_kind": h.kind,
        "fundament_classes": sorted(expand_classes(site.catalogue, h.classes)),
        "fundament_profiles": list(profiles(site, host)),
        "fundament_tier": tier_of(site, host),
        "fundament_roles": [{"role": e.role, "phase": e.phase, "tags": list(e.tags)}
                            for e in role_list(site, host)]})
    if h.hardware:
        out["fundament_hardware"] = h.hardware
    if h.placement is not None:
        out["fundament_parent"] = h.placement.parent
    params = params_for(site, host)
    out["fundament_params"] = {k: {"value": p.value, "level": p.level}
                               for k, p in params.items()}
    for key, param in params.items():
        out[key.rpartition(".")[2]] = param.value  # the role's input, under its own name
    return dict(sorted(out.items())), unreachable


def inventory(site: Site) -> Inventory:
    """The projection: sorted hosts, sorted groups, sorted keys, the same for the same
    files. A managed host or a play target no connection derives for (its carrier's
    included) is listed in `unreachable` and projected without `ansible_host`."""
    groups, problems = _groups(site)
    if problems:
        raise ModelError(problems)
    hosts: dict[str, dict[str, Any]] = {}
    unreachable: dict[str, str] = {}
    for host in sorted(site.hosts):
        h = site.hosts[host]
        if h.kind == "device":
            continue
        if h.parked:
            hosts[host] = {"fundament_host": host, "fundament_kind": h.kind}
            continue
        hosts[host], why = _host_vars(site, host)
        if why is not None and (h.login is not None
                                or MANAGED in expand_classes(site.catalogue, h.classes)):
            unreachable[host] = why
    all_vars = {"ansible_python_interpreter": "auto_silent", "ansible_ssh_pipelining": True,
                "ansible_ssh_common_args": "-o IdentitiesOnly=yes"}
    return Inventory(hosts, {g: tuple(sorted(m)) for g, m in sorted(groups.items())},
                     all_vars, unreachable)


def check_inventory(site: Site) -> list[str]:
    """Group names two model names share; run once by the loader."""
    return _groups(site)[1]
