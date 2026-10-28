from __future__ import annotations

from ansible_collections.fundament.core.plugins.modules.secret_gate import DOCUMENTATION
from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION

    def act(self, store, args, task_vars):
        derived = {d.ref: d for d in store.view.slots}
        # Absent is every slot (a caller outside the converge); a list, empty included, is
        # exactly that list (the converge passes the run's slots).
        wanted = list(derived) if args["slots"] is None else list(args["slots"])
        unknown = [ref for ref in wanted if ref not in derived]
        if unknown:
            return {"failed": True, "msg": "secret_gate: no slot derives "
                    + ", ".join(sorted(unknown))}
        if self._task.check_mode:
            absent = [ref for ref in wanted if not store.exists(ref)]
            return {"changed": bool(absent), "absent": absent}
        result = store.gate([derived[ref] for ref in wanted])
        out = {"changed": bool(result.generated),
               "generated": {ref: dict(p.fields) for ref, p in result.generated.items()},
               "to_mint": result.to_mint, "disabled": result.disabled}
        if result.missing:
            out.update(failed=True, missing=result.missing, fundament_exit=3,
                       msg="secret_gate: missing, import them with `fundament secret put`: "
                           + ", ".join(result.missing))
        return out
