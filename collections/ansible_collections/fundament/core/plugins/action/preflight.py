from __future__ import annotations

import os
from pathlib import Path

from ansible.plugins.action import ActionBase
from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import (
    SITE_VAR,
    debug_refusal,
)

from fundament_cli.converge import preflight

RUN_VAR = "fundament_run"


class ActionModule(ActionBase):
    TRANSFERS_FILES = False
    _requires_connection = False

    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        task_vars = task_vars or {}
        refusal = debug_refusal()
        run = task_vars.get(RUN_VAR)
        if not refusal and isinstance(run, dict):
            # Before anything loads: the site the run reads is the runner's snapshot.
            refusal = preflight.snapshot_refusal(str(run.get("site_dir")),
                                                 os.environ.get("ANSIBLE_CONFIG"))
        if refusal or not isinstance(run, dict):
            return {**result, "failed": True, "fundament_exit": preflight.REFUSED,
                    "refusals": [refusal or f"{RUN_VAR} is not set: run `fundament converge`"],
                    "warnings": [], "msg": f"preflight: {refusal or RUN_VAR + ' is not set'}"}
        hosts = list(task_vars.get("ansible_play_hosts_all") or [])
        hostvars = task_vars.get("hostvars", {})
        site_dirs = {str(hostvars[h].get(SITE_VAR)) for h in hosts if h in hostvars}
        host_tiers = {h: hostvars[h].get("fundament_tier") for h in hosts if h in hostvars}
        from fundament_model import ModelError, load_site
        from fundament_model.inventory import inventory
        from fundament_secrets import (
            SecretError,
            StoreDenied,
            StoreLocked,
            StoreUnreachable,
            open_store,
        )

        try:
            site = load_site(run["site_dir"])
            inv = inventory(site)
        except ModelError as exc:
            lines = [f"model: {p}" for p in exc.problems]
            return {**result, "failed": True, "fundament_exit": preflight.REFUSED,
                    "refusals": lines, "warnings": [], "msg": "preflight: " + "; ".join(lines)}
        try:
            # The view from the run's snapshot, the public halves' walk in the checkout.
            store = open_store(run["site_dir"], public_root=Path(run["checkout"]) / "public",
                               checkout=run["checkout"])
            found = preflight.check(site, inv, hosts, run, site_dirs=site_dirs,
                                    host_tiers=host_tiers, snapshot=None,
                                    checkouts=preflight.checkout_refusals(), store=store)
        except (StoreLocked, StoreDenied, StoreUnreachable) as exc:
            return {**result, "failed": True, "fundament_exit": preflight.UNAVAILABLE,
                    "refusals": [f"store: {exc}"], "warnings": [], "msg": f"preflight: {exc}"}
        except SecretError as exc:
            return {**result, "failed": True, "fundament_exit": preflight.REFUSED,
                    "refusals": [f"store: {exc}"], "warnings": [], "msg": f"preflight: {exc}"}
        for warning in found.warnings:
            self._display.warning(f"preflight: {warning}")
        result.update(changed=False, refusals=found.refusals, warnings=found.warnings)
        if found.refusals:
            result.update(failed=True, fundament_exit=preflight.REFUSED,
                          msg="preflight: " + "; ".join(found.refusals))
        return result
