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
        from fundament_model.vpn import hosted_ask

        site = load_site(site_dir(task_vars))
        login = args["person"]
        asks = {"onboard": onboard_inputs, "vpn_groups": hosted_ask}
        inputs = asks.get(args["action"], offboard_inputs)(site, login)
        if problem := self.scope_refusal(task_vars, inputs["key_ref"]):
            return {"failed": True, "msg": f"workspace_person: {problem}"}
        if args["action"] == "vpn_groups":
            try:
                svc = workspace.directory(store.get(inputs["key_ref"], "text"),
                                          inputs["admin_email"], args["action"])
                return {"member_of": workspace.member_of(svc, inputs), "changed": False}
            except Exception as exc:
                return {"failed": True,
                        "msg": "workspace_person: the hosted directory did not answer for "
                               f"{inputs['primary_email']}: "
                               f"{describe(store, inputs['key_ref'], exc)}",
                        **exit_code(exc)}
        if args["action"] == "status":
            svc = workspace.directory(store.get(inputs["key_ref"], "text"),
                                      inputs["admin_email"], args["action"])
            return {**workspace.status_answer(svc, inputs), "changed": False}
        if args["action"] == "onboard":
            try:
                svc = workspace.directory(store.get(inputs["key_ref"], "text"),
                                          inputs["admin_email"], args["action"])
                steps, plan = workspace.onboard_plan(svc, inputs)
            except Exception as exc:
                return {"failed": True,
                        "msg": f"workspace_person: {describe(store, inputs['key_ref'], exc)}",
                        **exit_code(exc)}
            out = {"steps": steps, "changed": bool(steps)}
            if plan["create"]:
                directory = site_dir(task_vars)
                out["password_route"] = (
                    f"fundament secret get --site {directory} {inputs['password_ref']} --print, "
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
        try:
            svc = workspace.directory(store.get(inputs["key_ref"], "text"),
                                      inputs["admin_email"], args["action"])
            steps, plan = workspace.offboard_plan(svc, inputs)
            if not self._task.check_mode:
                workspace.offboard_apply(svc, inputs, plan)
        except Exception as exc:
            return {"failed": True,
                    "msg": f"workspace_person: {describe(store, inputs['key_ref'], exc)}",
                    **exit_code(exc)}
        return {"steps": steps, "changed": plan["changed"],
                "notes": [] if plan["known"] else [f"no user {inputs['primary_email']} at the "
                                                   "provider: nothing to end"]}
