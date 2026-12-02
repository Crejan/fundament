from __future__ import annotations

from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction
from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import (
    describe,
    exit_code,
    site_dir,
)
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
        inputs = (onboard_inputs if args["action"] == "onboard" else offboard_inputs)(site, login)
        if problem := self.scope_refusal(task_vars, inputs["key_ref"]):
            return {"failed": True, "msg": f"workspace_person: {problem}",
                    **({"revokes": inputs["revokes"]} if "revokes" in inputs else {})}
        if args["action"] == "status":
            svc = workspace.directory(store.get(inputs["key_ref"], "text"),
                                      inputs["admin_email"], workspace.WRITE_SCOPES)
            return {**workspace.status_answer(svc, inputs), "changed": False}
        if args["action"] == "onboard":
            svc = workspace.directory(store.get(inputs["key_ref"], "text"),
                                      inputs["admin_email"], workspace.WRITE_SCOPES)
            steps, plan = workspace.onboard_plan(svc, inputs)
            out = {"steps": steps, "changed": bool(steps)}
            if plan["create"]:
                directory = site_dir(task_vars)
                out["password_route"] = (
                    f"fundament secret {directory} get {inputs['password_ref']} --print, "
                    "handed to the person out of band; the provider asks for a new one at first "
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
        # The services' holders go back on a failure too: the playbook attempts each of them
        # whatever the provider answered.
        try:
            svc = workspace.directory(store.get(inputs["key_ref"], "text"),
                                      inputs["admin_email"], workspace.WRITE_SCOPES)
            steps, plan = workspace.offboard_plan(svc, inputs)
            if not self._task.check_mode:
                workspace.offboard_apply(svc, inputs, plan)
        except Exception as exc:
            return {"failed": True, "revokes": inputs["revokes"],
                    "msg": f"workspace_person: {describe(store, inputs['key_ref'], exc)}",
                    **exit_code(exc)}
        return {"steps": steps, "changed": True, "revokes": inputs["revokes"]}
