"""A host as one JSON file: what the modules of local_accounts read and change, kept off this
machine. An action plugin; test_local_accounts copies it under each module's name."""

import base64
import copy
import json
from pathlib import Path

from ansible.errors import AnsibleError
from ansible.plugins.action import ActionBase
from ansible.template import trust_as_template


class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        path = Path(task_vars["stand_in_state"]) / f"{task_vars['inventory_hostname']}.json"
        host = json.loads(path.read_text())
        before = copy.deepcopy(host)
        module = getattr(self, self._task.action.rpartition(".")[2])
        result.update(module(host, self._task.args) or {})
        result["changed"] = host != before
        if not self._task.check_mode:
            path.write_text(json.dumps(host))
        return result

    def getent(self, host, args):
        return {"ansible_facts": {f"getent_{args['database']}": host[args["database"]]}}

    def stat(self, host, args):
        return {"stat": {"exists": args["path"] in host["files"]}}

    def slurp(self, host, args):
        return {"content": base64.b64encode(host["files"][args["src"]].encode()).decode()}

    def group(self, host, args):
        host["group"].setdefault(args["name"], ["x", str(args["gid"]), ""])

    def user(self, host, args):
        name = args["name"]
        if name not in host["passwd"]:
            if "uid" not in args:
                raise AnsibleError(f"{name}: no such user")
            host["passwd"][name] = ["x", str(args["uid"]), str(args["uid"]), "", "", ""]
        if int(args.get("expires", 0)) < 0:
            host["expires"].pop(name, None)
        elif "expires" in args:
            host["expires"][name] = int(args["expires"])

    def file(self, host, args):
        if args["state"] == "absent":
            host["files"].pop(args["path"], None)

    def authorized_key(self, host, args):
        host["files"][args["path"]] = args["key"]

    def package(self, host, args):
        pass

    def template(self, host, args):
        text = Path(self._find_needle("templates", args["src"])).read_text()
        host["files"][args["dest"]] = self._templar.template(trust_as_template(text))
