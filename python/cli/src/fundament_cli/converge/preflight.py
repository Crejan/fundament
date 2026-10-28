"""The converge pre-flight (runner design note 6): what refuses a run before any host task,
checked against the hosts Ansible resolved, not only the runner's own list.

Every refusal names the host and the rule. Warnings never fail the run. The collection's
action `fundament.core.preflight` is a thin wrapper over `check`; this module is its public
interface into the runner package (with `head_commit` and the exit codes).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fundament_model.entities import MANAGED
from fundament_model.inventory import PCT_CONNECTION, unreachable_targets
from fundament_model.secret_slots import host_keys

from .boundary import head_commit
from .errors import MISSING, UNAVAILABLE, USAGE
from .ssh import play_targets

# Exit codes the runner reads from the report (the store CLI's).
REFUSED = USAGE
__all__ = ["MISSING", "REFUSED", "UNAVAILABLE", "Preflight", "check", "head_commit"]


@dataclass
class Preflight:
    refusals: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check(site, inv, play_hosts: list[str], run: dict[str, Any], *,
          site_dirs: set[str], host_tiers: dict[str, str | None], head: str | None,
          store=None) -> Preflight:
    """`run` is `fundament_run`; `site_dirs` the distinct `fundament_site_dir` values of
    the play's hosts; `host_tiers` each play host's `fundament_tier`; `head` the site
    checkout's HEAD now; `store` the site's store (host-key slots, walk warnings)."""
    out = Preflight()
    for host in sorted(set(play_hosts) - set(site.hosts)):
        out.refusals.append(f"{host}: not a model host; the run converges model hosts only")
    if len(site_dirs) != 1:
        out.refusals.append(f"the play's hosts name {len(site_dirs)} site directories "
                            f"({', '.join(sorted(site_dirs)) or 'none'}); one run is one site")
    if head != run["commit"]:
        out.refusals.append(f"{run['site_dir']}: HEAD is {head or 'unreadable'}, the run "
                            f"checked {run['commit']}; the checkout moved since the boundary "
                            "check")
    targets = sorted(set(run["targets"]) | set(run["hub_only"]))
    for host in sorted(set(play_hosts) & set(site.hosts) - set(targets)):
        out.refusals.append(f"{host}: in the play but not a target of this run")
    planned = {h: t for t, hosts in run["tiers"].items() for h in hosts}
    for host in sorted(set(play_hosts) & set(site.hosts)):
        if planned.get(host) != host_tiers.get(host):
            out.refusals.append(f"{host}: tier {host_tiers.get(host)} in the inventory, "
                                f"{planned.get(host)} in the run's plan")
    findings = unreachable_targets(site)
    for host in targets:
        if host in findings:
            out.refusals.append(f"{host}: no connection derives ({findings[host].line}); a "
                                "target needs one (decision 43)")
        variables = inv.hosts.get(host, {})
        if variables.get("ansible_connection") == PCT_CONNECTION:
            out.refusals.append(f"{host}: the pct transport is not shipped yet; a pct guest "
                                "cannot be a target")
        elif not variables.get("ansible_host") and host not in findings:
            out.refusals.append(f"{host}: no ansible_host, so no ssh_config block; a host is "
                                "reached by its model address only")
    strict = play_targets(site, inv.groups.get(MANAGED, ()))
    keys = host_keys(site)
    for host in sorted(strict & set(targets)):
        key = keys[host]  # every play target has its stop ssh-host-key slot
        if store is None or not store.exists(key.ref):
            out.refusals.append(f"{host}: its host-key slot {key.ref} is empty; import the "
                                "host's public key with `fundament secret put`")
    if store is not None:
        out.warnings += store.walk_warnings()
    return out
