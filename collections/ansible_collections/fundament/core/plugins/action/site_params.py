from __future__ import annotations

import base64
import json
from pathlib import Path

from ansible_collections.fundament.core.plugins.modules.site_params import DOCUMENTATION
from ansible_collections.fundament.core.plugins.plugin_utils import secret_store
from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction

from fundament_cli.converge.targets import params_yaml, secret_refs_path
from fundament_secrets import parse_ref

# The writer of a secret's bytes on a host: atomic, private, no temporary file on the controller.
WRITER = "fundament.core.secret_file"


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION
    _requires_connection = True
    NO_LOG = True

    def act(self, store, args, task_vars):
        if not self._is_pipelining_enabled("new"):
            return {"failed": True, "msg": "site_params needs pipelining: without it ansible "
                                           "writes the module and the secrets to a temporary file"}
        src = Path(args["src"])
        values = {}
        for option, refs in json.loads(secret_refs_path(src).read_text(encoding="utf-8")).items():
            # One ref, or login -> ref for a `persons:` option (home-fix-a).
            nested = isinstance(refs, dict)
            for name, ref in (refs.items() if nested else ((option, refs),)):
                if problem := secret_store.scope_refusal(task_vars, str(parse_ref(ref))):
                    return {"failed": True, "msg": f"site_params: {option}: {problem}"}
                value = store.get(ref, store.derived(parse_ref(ref)).kind)
                value = value.decode() if isinstance(value, bytes) else value
                if nested:
                    values.setdefault(option, {})[name] = value
                else:
                    values[option] = value
        plain = src.read_text(encoding="utf-8")
        text = (("" if plain.strip() == "{}" else plain)
                + (params_yaml(values) if values else "")) or plain
        result = self._execute_module(WRITER, module_args={
            "dest": args["dest"], "mode": "0600", "step": "write", "on_differ": "replace",
            "content": base64.b64encode(text.encode()).decode()}, task_vars=task_vars)
        return {k: result[k] for k in ("changed", "failed", "msg", "dest") if k in result}
