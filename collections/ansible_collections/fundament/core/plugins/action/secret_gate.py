from __future__ import annotations

import os

from ansible_collections.fundament.core.plugins.modules.secret_gate import DOCUMENTATION
from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION

    def public_root(self, args):
        """`public_dir`, absolute, its own real path, its parent a directory: the halves
        land in the checkout the operator commits, never through a link."""
        path = args.get("public_dir")
        if path is None:
            return None
        if not os.path.isabs(path) or os.path.realpath(path) != path.rstrip("/"):
            raise ValueError(f"public_dir {path} must be absolute and its own real path")
        if not os.path.isdir(os.path.dirname(path.rstrip("/"))):
            raise ValueError(f"public_dir {path}: its parent is not a directory")
        return path

    def act(self, store, args, task_vars):
        derived = {d.ref: d for d in store.view.slots}
        # Absent is every slot (a caller outside the converge); a list, empty included, is
        # exactly that list (the converge passes the run's slots).
        wanted = list(derived) if args["slots"] is None else list(args["slots"])
        unknown = [ref for ref in wanted if ref not in derived]
        if unknown:
            return {"failed": True, "msg": "secret_gate: no slot derives "
                    + ", ".join(sorted(unknown))}
        # Check mode too (fix-8): a generate slot is the product's own and the same whenever
        # it is created, and a dry run without it fails at the first lookup; a missing stop
        # slot fails it as it fails the real run, named, never prompted.
        result = store.gate([derived[ref] for ref in wanted])
        out = {"changed": bool(result.generated),
               "generated": {ref: dict(p.fields) for ref, p in result.generated.items()},
               "to_mint": result.to_mint, "disabled": result.disabled}
        if result.missing:
            out.update(failed=True, missing=result.missing, fundament_exit=3,
                       msg="secret_gate: missing, import them with `fundament secret put`: "
                           + ", ".join(result.missing))
        return out
