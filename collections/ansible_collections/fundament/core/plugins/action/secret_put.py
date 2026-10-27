from __future__ import annotations

import base64

from ansible_collections.fundament.core.plugins.modules.secret_put import DOCUMENTATION
from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction

from fundament_secrets import NotPushed, SecretExists


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION
    _requires_connection = True
    NO_LOG = True

    def act(self, store, args, task_vars):
        ref, src = args["ref"], args["src"]
        store.mintable(ref, replace=args["replace"])  # the rule, before the target is read
        if self._task.check_mode:
            return {"changed": True, "ref": ref}
        slurped = self._execute_module("ansible.builtin.slurp", module_args={"src": src},
                                       task_vars=task_vars)
        if slurped.get("failed"):
            return {"failed": True, "ref": ref, "msg": f"secret_put: cannot read {src} on "
                    "the target"}
        data = base64.b64decode(slurped["content"])
        result = {"ref": ref, "push_pending": False}
        try:
            result["changed"] = store.put_minted(ref, data, replace=args["replace"])
        except SecretExists:
            return {"failed": True, "ref": ref,
                    "msg": f"secret_put: {ref} appeared meanwhile; the target's old "
                           f"credential is already void; {src} kept on the target"}
        except NotPushed as exc:
            if not exc.committed:
                return {"failed": True, "ref": ref,
                        "msg": f"secret_put: {ref}: {exc}; {src} kept on the target"}
            # Stored in this controller's checkout: src may go, the push is still owed.
            result.update(changed=True, push_pending=True, warnings=[
                f"{ref} is stored locally and the push is pending; the next write pushes "
                f"it ({exc})"])
        except Exception as exc:
            return {"failed": True, "ref": ref,
                    "msg": f"secret_put: {ref}: {exc}; {src} kept on the target"}
        if args["remove_src"]:
            removed = self._execute_module("ansible.builtin.file",
                                           module_args={"path": src, "state": "absent"},
                                           task_vars=task_vars)
            if removed.get("failed"):
                return {**result, "failed": True,
                        "msg": f"secret_put: {ref} is stored, but removing {src} on the "
                               f"target failed ({removed.get('msg', 'no message')}); "
                               "remove it by hand"}
        return result
