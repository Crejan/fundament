from __future__ import annotations

from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction
from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import site_dir
from ansible_collections.fundament.identity.plugins.module_utils import workspace
from ansible_collections.fundament.identity.plugins.modules.workspace_person import (
    DOCUMENTATION,
)


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION

    def act(self, store, args, task_vars):
        from fundament_model import load_site
        from fundament_model.hosted import offboard_inputs, onboard_inputs

        site = load_site(site_dir(task_vars))
        login = args["person"]
        if args["action"] == "onboard":
            inputs = onboard_inputs(site, login)
            svc = workspace.directory(store.get(inputs["key_ref"], "text"),
                                      inputs["admin_email"], workspace.WRITE_SCOPES)
            steps, plan = workspace.onboard_plan(svc, inputs)
            out = {"steps": steps, "changed": bool(steps)}
            if plan["create"]:
                directory = site_dir(task_vars)
                out["password_route"] = (
                    f"fundament secret {directory} get {inputs['password_ref']} FILE, handed "
                    "to the person out of band; the provider asks for a new one at first "
                    "sign-in")
            if self._task.check_mode or not steps:
                return out
            password = None
            if plan["create"]:
                ref = inputs["password_ref"]
                if not store.exists(ref):
                    store.init(ref)
                password = store.get(ref, "text")
            workspace.onboard_apply(svc, inputs, plan, password)
            return out
        inputs = offboard_inputs(site, login)
        svc = workspace.directory(store.get(inputs["key_ref"], "text"), inputs["admin_email"],
                                  workspace.WRITE_SCOPES)
        steps, plan = workspace.offboard_plan(svc, inputs)
        if not self._task.check_mode:
            workspace.offboard_apply(svc, inputs, plan)
        return {"steps": steps, "changed": True, "revokes": inputs["revokes"]}
