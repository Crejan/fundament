from __future__ import annotations

from ansible_collections.fundament.core.plugins.modules.secret_init import DOCUMENTATION
from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION

    def act(self, store, args, task_vars):
        ref = args["ref"]
        store.derived(ref)  # a ref no slot derives is refused before any read
        if store.exists(ref):
            return {"changed": False, "ref": ref}
        if self._task.check_mode:
            return {"changed": True, "ref": ref}
        public = store.init(ref)
        return {"changed": True, "ref": ref, "public": dict(public.fields)}
