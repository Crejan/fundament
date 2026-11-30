"""A host as one JSON file: what the modules of local_accounts read and change, kept off this
machine. An action plugin; test_local_accounts copies it under each module's name."""

import base64
import copy
import json
import subprocess
import tempfile
from pathlib import Path

from ansible.errors import AnsibleError
from ansible.plugins.action import ActionBase
from ansible.template import trust_as_template

HASH = "$6$standin$"


class ActionModule(ActionBase):
    def run(self, tmp=None, task_vars=None):
        result = super().run(tmp, task_vars)
        path = Path(task_vars["stand_in_state"]) / f"{task_vars['inventory_hostname']}.json"
        self._path, self._vars = path, task_vars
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

    def command(self, host, args):
        """The role's own cut, the real one, over this host's shadow file alone, which holds
        one line that is none."""
        *argv, file = args["argv"]
        if argv[0] != "cut" or file != "/etc/shadow":
            raise AnsibleError(f"{args['argv']} would run on this machine")
        if self._task.check_mode:  # as the module
            return {"skipped": True, "rc": 0, "stdout": ""}
        if host["broken"] == "cut":
            argv[0] = "/nonexistent/cut"
        with tempfile.TemporaryDirectory() as tmp:
            shadow = Path(tmp) / "shadow"
            if host["broken"] != "file":
                lines = [":".join([name, *row]) for name, row in host["shadow"].items()]
                shadow.write_text("".join(f"{line}\n" for line in [*lines, HASH]))
            try:
                done = subprocess.run([*argv, str(shadow)], capture_output=True, text=True)
            except OSError as exc:  # as the module: a program that is not there
                return {"failed": True, "rc": exc.errno, "stdout": "", "msg": str(exc)}
        return {"failed": done.returncode != 0, "rc": done.returncode,
                "stdout": done.stdout.rstrip("\n"), "stderr": done.stderr}

    def dump(self, host, args):
        """What the controller holds of this host after the role."""
        held = {name: self._vars.get(name) for name in ("_local_accounts_shadow",
                                                        "ansible_facts")}
        self._path.with_suffix(".held").write_text(json.dumps(held, default=str))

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
            host["shadow"][name] = [HASH, "20000", "0", "99999", "7", "", "", ""]
        # As the module: without a shadow line it takes the expiry for day 0 and changes nothing.
        if "expires" in args and name in host["shadow"] and name not in host["stuck"]:
            days = int(args["expires"]) // 86400
            host["shadow"][name][6] = "" if days < 0 else str(days)
        if "groups" in args:
            unknown = set(args["groups"]) - set(host["group"])
            if unknown:
                raise AnsibleError(f"no such group: {unknown}")
            for group, row in host["group"].items():
                members = set(filter(None, row[2].split(",")))
                if group in args["groups"]:
                    members.add(name)
                elif not args.get("append"):
                    members.discard(name)
                row[2] = ",".join(sorted(members))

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
