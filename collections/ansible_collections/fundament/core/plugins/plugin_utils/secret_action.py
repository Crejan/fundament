"""The base of the secret actions: validated args, the site's store, results without bytes."""

from __future__ import annotations

from typing import Any

from ansible.plugins.action import ActionBase
from ansible_collections.fundament.core.plugins.plugin_utils import secret_store
from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import (
    argument_spec,
    debug_refusal,
    describe,
    exit_code,
    store_for,
)


class SecretAction(ActionBase):
    """Runs on the controller; a subclass sets DOCUMENTATION and implements `act`."""

    TRANSFERS_FILES = False
    _requires_connection = False
    DOCUMENTATION = ""
    # True for the actions that hold a value in memory: their results carry none, but a
    # failure could quote a module's message, so nothing of theirs is shown.
    NO_LOG = False

    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        task_vars = task_vars or {}
        if self.NO_LOG:
            result["_ansible_no_log"] = True
            # Core sets a module invocation's _ansible_no_log from the task: without this a
            # task lacking no_log lets the target log the invocation (the checksum at least).
            self._task.no_log = True
        _validation, args = self.validate_argument_spec(argument_spec(self.DOCUMENTATION))
        refusal = debug_refusal()
        if refusal:
            return {**result, "failed": True, "msg": f"{self._task.action}: {refusal}"}
        try:
            store = store_for(task_vars, self.public_root(args))
        except Exception as exc:
            return {**result, "failed": True, "msg": f"{self._task.action}: {exc}",
                    **exit_code(exc)}
        try:
            result.update(self.act(store, args, task_vars))
        except Exception as exc:
            ref = args.get("ref", "-")
            result.update(failed=True, msg=f"{self._task.action}: {describe(store, ref, exc)}",
                          **exit_code(exc))
        return result

    def scope_refusal(self, task_vars: dict[str, Any], ref: str) -> str | None:
        """Why `ref` may not reach the host the task writes on, or None: the lookup's check
        (`secret_store.scope_refusal`), for the delegate where the task has one, since the
        bytes land there. Called before the value is read."""
        from fundament_secrets import parse_ref

        target = self._task.delegate_to
        variables = {**task_vars, "inventory_hostname": target} if target else task_vars
        return secret_store.scope_refusal(variables, str(parse_ref(ref)))

    def public_root(self, args: dict[str, Any]) -> str | None:
        """Where the store writes public halves; None is `store_for`'s: the run's checkout,
        outside a run the site directory's `public/`."""
        return None

    def act(self, store, args: dict[str, Any], task_vars: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError
