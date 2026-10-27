from __future__ import annotations

import base64
import hmac
import secrets

from ansible_collections.fundament.core.plugins.modules.secret_file import (
    DOCUMENTATION,
    keyed_digest,
)
from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction

from fundament_secrets import encode, parse_ref

MODULE = "fundament.core.secret_file"


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION
    _requires_connection = True
    NO_LOG = True

    def act(self, store, args, task_vars):
        if not self._is_pipelining_enabled("new"):
            return {"failed": True, "msg": (
                "secret_file needs pipelining (ansible_pipelining: true, and a become method "
                "that supports it): without it ansible writes the module and the secret to a "
                "temporary file, and core's copy and template write one on the controller")}
        ref = parse_ref(args["ref"])
        kind = store.kind_of(ref, None if store.slot(ref) else "blob")
        data = encode(kind, store.get(ref, kind), ref=ref)
        dest = args["dest"]
        attributes = {"dest": dest, "owner": args["owner"], "group": args["group"],
                      "mode": args["mode"]}
        # Only a nonce goes out; the comparison happens here, so the target never sees a
        # digest of a value it does not hold.
        nonce = secrets.token_hex(32)
        first = self._execute_module(MODULE, module_args={"dest": dest, "step": "digest",
                                                          "nonce": nonce},
                                     task_vars=task_vars)
        if first.get("failed"):
            return _plain(first, ref)
        if first.get("present"):
            if hmac.compare_digest(str(first.get("digest") or ""), keyed_digest(nonce, data)):
                keep = self._execute_module(MODULE, module_args={**attributes, "step": "keep"},
                                            task_vars=task_vars)
                return _plain(keep, ref)
            if args["on_differ"] == "fail":
                return {"failed": True, "ref": ref, "dest": dest,
                        "msg": f"secret_file: {dest} is present with other content; "
                               "on_differ=fail keeps it (set replace once the target may "
                               "change)"}
        if self._task.check_mode:
            return {"changed": True, "ref": ref, "dest": dest}
        second = self._execute_module(
            MODULE, module_args={**attributes, "step": "write", "on_differ": args["on_differ"],
                                 "content": base64.b64encode(data).decode()},
            task_vars=task_vars)
        return _plain(second, ref)


def _plain(module_result: dict, ref: str) -> dict:
    """What a caller may see of a module result: no invocation, no content."""
    keep = ("changed", "failed", "msg", "dest")
    return {"ref": ref, **{k: module_result[k] for k in keep if k in module_result}}
