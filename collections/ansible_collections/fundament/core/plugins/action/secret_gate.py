from __future__ import annotations

import os
from dataclasses import replace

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
        # A slot another host's converge writes, in a run that does not converge it, is asked
        # for as a stop slot: no task of this run makes the value.
        awaited = args["awaited"] or {}
        asked = [replace(derived[ref], slot=replace(derived[ref].slot, gate="stop"))
                 if ref in awaited else derived[ref] for ref in wanted]
        # Check mode too: a generate slot is the product's own and the same whenever
        # it is created, and a dry run without it fails at the first lookup; a missing stop
        # slot fails it as it fails the real run, named, never prompted.
        result = store.gate(asked)
        # str(): a ref is a str subclass, which Ansible converts with a warning.
        out = {"changed": bool(result.generated),
               "generated": {str(ref): dict(p.fields) for ref, p in result.generated.items()},
               "to_mint": list(map(str, result.to_mint)),
               "disabled": list(map(str, result.disabled))}
        if result.missing:
            imports = [ref for ref in result.missing if ref not in awaited]
            written = [f"{ref} (by the converge of {awaited[ref]})"
                       for ref in result.missing if ref in awaited]
            ways = [f"{way}: {', '.join(refs)}" for way, refs in (
                ("import them with `fundament secret put`", imports),
                ("converge the host that writes them", written)) if refs]
            out.update(failed=True, missing=list(map(str, result.missing)), fundament_exit=3,
                       msg="secret_gate: missing; " + "; ".join(ways))
        return out
