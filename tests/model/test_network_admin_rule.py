"""Who NetworkManager's polkit YES rule admits where a site maps the entitlement network-admin
to a group of its own (doc/model/groups.md)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from fundament_model.profile_table import bound_values

ROOT = Path(__file__).resolve().parents[2]
ROLE = (ROOT / "collections" / "ansible_collections" / "fundament" / "network" / "roles"
        / "workstation_network")
PREFIX = "fundament.network.workstation_network."


def _rule(bound: dict) -> str:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    template = (ROLE / "templates" / "50-network.rules.j2").read_text()
    return Templar(loader=DataLoader(), variables=bound).template(trust_as_template(template))


def test_network_admin_mapped_to_a_sites_group_reaches_the_polkit_rule(copy_two):
    identity = copy_two.data("identity.yml")
    identity["groups"]["net-operators"] = {"tier": "entitlement"}
    identity["entitlements"] = {"network-admin": {"group": "net-operators"}}
    copy_two.write("identity.yml", identity)

    values, problems = bound_values(copy_two.load(), "desk1")
    assert problems == []
    rule = _rule({k.removeprefix(PREFIX): p.value for k, p in values.items()
                  if k.startswith(PREFIX)})

    assert re.findall(r"isInGroup\(([^)]*)\)", rule) == ['"net-operators"']
    assert "ent-network-admin" not in rule


# The rule of Debian 13's network-manager 1.52.1-1, file
# /usr/share/polkit-1/rules.d/org.freedesktop.NetworkManager.rules, from the signed archive;
# Ubuntu 24.04's 1.46.0-1ubuntu2.9 ships the same.
_DISTRIBUTION = ("org.freedesktop.NetworkManager.rules", """
polkit.addRule(function(action, subject) {
    if (action.id == "org.freedesktop.NetworkManager.settings.modify.system" &&
        subject.local && subject.active &&
        (subject.isInGroup ("sudo") || subject.isInGroup ("netdev"))) {
        return polkit.Result.YES;
    }
});
""")

# polkit takes the rule files by name, from both directories, and the first answer that is not
# NOT_HANDLED stands.
_POLKIT = """
const rules = [];
global.polkit = {addRule: (f) => rules.push(f), Result: {
    YES: "yes", NO: "no", AUTH_ADMIN_KEEP: "auth_admin_keep", NOT_HANDLED: "not_handled"}};
for (const file of JSON.parse(process.argv[1])) require("vm").runInThisContext(
    require("fs").readFileSync(file, "utf8"), {filename: file});
const asked = JSON.parse(process.argv[2]);
const answers = {};
for (const [who, groups] of Object.entries(asked.subjects)) {
    const subject = {local: true, active: true, isInGroup: (g) => groups.includes(g)};
    answers[who] = {};
    for (const id of asked.actions) {
        let answer = "not_handled";
        for (const rule of rules) {
            const result = rule({id: id}, subject);
            if (result !== undefined && result !== "not_handled") { answer = result; break; }
        }
        answers[who][id] = answer;
    }
}
console.log(JSON.stringify(answers));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the rule's JavaScript")
def test_a_user_without_network_admin_is_asked_for_an_administrator_by_networkmanagers_polkit_actions(  # noqa: E501
        tmp_path):
    nm = "org.freedesktop.NetworkManager."
    dest = next(t["ansible.builtin.template"]["dest"] for t in yaml.safe_load(
        (ROLE / "tasks" / "main.yml").read_text()) if "ansible.builtin.template" in t)
    files = {Path(dest).name: _rule({"workstation_network_groups": ["ent-network-admin"]}),
             _DISTRIBUTION[0]: _DISTRIBUTION[1]}
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    asked = {"settings.modify.own", "settings.modify.system", "network-control",
             "enable-disable-network"}
    machine = {"settings.modify.hostname", "settings.modify.global-dns"}
    left = {"enable-disable-wifi", "wifi.scan", "enable-disable-statistics"}
    subjects = {"holder": ["ent-network-admin"], "nobody": [], "sudo": ["sudo"],
                "netdev": ["netdev"], "sudo and holder": ["sudo", "ent-network-admin"]}
    actions = [nm + a for a in sorted(asked | machine | left)] + ["org.freedesktop.login1.reboot"]
    ran = subprocess.run(
        ["node", "-e", _POLKIT, json.dumps([str(tmp_path / n) for n in sorted(files)]),
         json.dumps({"subjects": subjects, "actions": actions})],
        capture_output=True, text=True)
    assert ran.returncode == 0, ran.stderr
    answers = json.loads(ran.stdout)

    for who in ("nobody", "sudo", "netdev"):
        assert {a: answers[who][nm + a] for a in asked} == dict.fromkeys(asked, "auth_admin_keep")
        # What touches no port of the lab stays as the distribution has it.
        assert {answers[who][nm + a] for a in machine | left} == {"not_handled"}
    for who in ("holder", "sudo and holder"):
        assert {answers[who][nm + a] for a in asked | left} == {"yes"}
        assert {answers[who][nm + a] for a in machine} == {"not_handled"}
    other = {who: answers[who]["org.freedesktop.login1.reboot"] for who in subjects}
    assert other == dict.fromkeys(subjects, "not_handled")
