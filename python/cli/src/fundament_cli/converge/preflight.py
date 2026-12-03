"""The converge pre-flight (runner design note 6): what refuses a run before any host task,
checked against the hosts Ansible resolved, not only the runner's own list.

Every refusal names the host and the rule. Warnings never fail the run. The collection's
action `fundament.core.preflight` is a thin wrapper over `check`; this module is its public
interface into the runner package (with `checkout_refusals`, `snapshot_refusal` and the
exit codes).

The site is the run's snapshot of the checked commit (decision 46, ruling 4): an edit to
the site checkout after the runner's check cannot reach this run, so the site checkout is
not checked again here; the product checkout is (decision 40, its stated limit).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fundament_model.entities import MANAGED
from fundament_model.inventory import refused_inputs, unreachable_targets
from fundament_model.secret_slots import awaited_slots, host_keys, run_slots
from fundament_secrets.site import split_part

from . import release
from .boundary import checkout_refusal
from .errors import MISSING, UNAVAILABLE, USAGE
from .snapshot import SNAPSHOT_DIR
from .ssh import play_targets

# Exit codes the runner reads from the report (the store CLI's).
REFUSED = USAGE
__all__ = ["MISSING", "REFUSED", "UNAVAILABLE", "Preflight", "check", "checkout_refusals",
           "snapshot_refusal"]


def checkout_refusals() -> list[str]:
    """The boundary's own check of the product checkout, again from the child: an edit
    made after the runner's check, committed or not, stops the run. The product loads from
    its checkout during the run; past this recheck its window is open (decision 40)."""
    product = release.product_checkout()
    if product is not None and (refusal := checkout_refusal(product, "product")):
        return [f"changed after the boundary check: {refusal}"]
    return []


def snapshot_refusal(site_dir: str, config: str | None) -> str | None:
    """Why the run's site directory is not the runner's snapshot, or None: it lies under
    `site/` of the child's run directory (that of `ANSIBLE_CONFIG`), at its path in its
    checkout (`snapshot.export_site`), and its owner cannot write it."""
    if not config:
        return "ANSIBLE_CONFIG is not set: run `fundament converge`"
    run = Path(os.path.realpath(os.path.dirname(config)))
    path = Path(site_dir)
    if os.path.realpath(path) != str(path) or path == run / SNAPSHOT_DIR or not \
            path.is_relative_to(run / SNAPSHOT_DIR):
        return (f"{site_dir} is not the run's snapshot under {run / SNAPSHOT_DIR}; the run "
                "reads the checked commit only")
    try:
        # A part's path names no directory: its site's is the snapshot's.
        mode = os.stat(split_part(path)[0]).st_mode
    except OSError as exc:
        return f"{site_dir}: {exc.strerror}"
    if mode & 0o200:
        return f"{site_dir} is writable by its owner; the run's snapshot is read-only"
    return None


@dataclass
class Preflight:
    refusals: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def check(site, inv, play_hosts: list[str], run: dict[str, Any], *,
          site_dirs: set[str], host_tiers: dict[str, str | None], snapshot: str | None,
          checkouts: list[str], store=None) -> Preflight:
    """`run` is `fundament_run`; `site_dirs` the distinct `fundament_site_dir` values of
    the play's hosts; `host_tiers` each play host's `fundament_tier`; `snapshot` what
    `snapshot_refusal` says of `run["site_dir"]`; `checkouts` what `checkout_refusals`
    says now; `store` the site's store (host-key slots, walk warnings)."""
    out = Preflight(refusals=list(checkouts))
    if snapshot is not None:
        out.refusals.append(snapshot)
    for host in sorted(set(play_hosts) - set(site.hosts)):
        out.refusals.append(f"{host}: not a model host; the run converges model hosts only")
    if len(site_dirs) != 1:
        out.refusals.append(f"the play's hosts name {len(site_dirs)} site directories "
                            f"({', '.join(sorted(site_dirs)) or 'none'}); one run is one site")
    elif site_dirs != {str(run["site_dir"])}:
        out.refusals.append(f"the play's site directory {next(iter(site_dirs))} is not the "
                            f"run's snapshot {run['site_dir']}")
    targets = sorted(set(run["targets"]) | set(run["hub_only"]))
    for host in sorted(set(play_hosts) & set(site.hosts) - set(targets)):
        out.refusals.append(f"{host}: in the play but not a target of this run")
    planned = {h: t for t, hosts in run["tiers"].items() for h in hosts}
    for host in sorted(set(play_hosts) & set(site.hosts)):
        if planned.get(host) != host_tiers.get(host):
            out.refusals.append(f"{host}: tier {host_tiers.get(host)} in the inventory, "
                                f"{planned.get(host)} in the run's plan")
    findings = unreachable_targets(site)
    refused = refused_inputs(site)
    for host in targets:
        for why in refused.get(host, {}).values():
            out.refusals.append(f"{why} (decision 51: the host has a refused input)")
        if host in findings:
            out.refusals.append(f"{host}: no connection derives ({findings[host].line}); a "
                                "target needs one (decision 43)")
        variables = inv.hosts.get(host, {})
        if not variables.get("ansible_host") and host not in findings:
            out.refusals.append(f"{host}: no ansible_host, so no ssh_config block; a host is "
                                "reached by its model address only")
    slots = run_slots(site, run["targets"], run["hub_only"])
    if awaited_slots(site, run["targets"]) != dict(run.get("awaited") or {}):
        out.refusals.append("the run's awaited slots differ from the model's for its targets; "
                            "the gate takes the run's set")
    if list(slots) != list(run.get("slots") or []):
        missing = sorted(set(slots) - set(run.get("slots") or []))
        extra = sorted(set(run.get("slots") or []) - set(slots))
        out.refusals.append(f"the run's slots differ from the model's for its hosts (not in "
                            f"the run: {', '.join(missing) or '-'}; not the model's: "
                            f"{', '.join(extra) or '-'}); the gate takes the run's set")
    strict = play_targets(site, inv.groups.get(MANAGED, ()))
    keys = host_keys(site)
    for host in sorted(strict & set(targets)):
        key = keys[host]  # every play target has its stop ssh-host-key slot
        if key.ref not in slots:
            continue  # the gate does not see it either; the comparison above refuses
        if store is None or not store.exists(key.ref):
            out.refusals.append(f"{host}: its host-key slot {key.ref} is empty; import the "
                                "host's public key with `fundament secret put`")
    if store is not None:
        out.warnings += store.walk_warnings()
    return out
