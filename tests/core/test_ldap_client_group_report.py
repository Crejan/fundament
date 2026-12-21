"""a_converge_names_an_admitted_group_the_host_does_not_know: the group report of ldap_client,
its own task file and templates under the real ansible-playbook, against stand-ins of the
programs it asks (getent, ldapsearch).

What the stand-ins model: getent's exit 2 for an unknown group; ldapsearch's LDIF with and
without gidNumber, an empty answer, a search by number that is answered or not, a refused
connection, and the provider's rule that a bind with -x or without the client certificate lists
nothing; the command module's failure for a program that is not there. What they cannot: the
real Secure LDAP (its bind, which attributes it returns, whether it answers a search by number),
a hung directory (what the network timeout makes of it) and SSSD itself.

In the sandbox ansible-playbook starts only with TMPDIR under /tmp/claude."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from stand_in import stand_in

ROOT = Path(__file__).resolve().parents[2]
ROLES = ROOT / "collections/ansible_collections/fundament/linux/roles"
PREFIX = "ldap_client group: "
RANGE = (2000, 59999)

GETENT = f"""#!{sys.executable}
import json, sys
from pathlib import Path

known = json.loads((Path(sys.argv[0]).parent / "groups.json").read_text())
name = sys.argv[2]
if name not in known:
    sys.exit(2)
print(f"{{name}}:x:{{known[name]}}:")
"""

LDAPSEARCH = f"""#!{sys.executable}
import json, os, re, sys
from pathlib import Path

here = Path(sys.argv[0]).parent
args = sys.argv[1:]
with (here / "log").open("a") as log:
    log.write(" ".join(args) + "\\n")
directory = json.loads((here / "directory.json").read_text())
# A call that may prompt hangs a real run on a mechanism that wants a password: -Q is required.
if "-Q" not in args:
    sys.stderr.write("SASL password: asked, nobody can answer\\n")
    sys.exit(1)
# The provider lists nothing to a bind with -x and takes no other credential than the certificate.
if "-x" in args or not (os.environ.get("LDAPTLS_CERT") and os.environ.get("LDAPTLS_KEY")):
    sys.stderr.write("ldap_bind: Insufficient access (50)\\n")
    sys.exit(50)
if directory["offline"]:
    sys.stderr.write("ldap_sasl_interactive_bind: Can't contact LDAP server (-1)\\n")
    sys.exit(255)


def entry(name, number):
    lines = [f"dn: cn={{name}},ou=Groups,dc=example,dc=org", "objectClass: top",
             "objectClass: groupOfNames", "objectClass: posixGroup", f"cn: {{name}}"]
    if number is not None:
        lines.append(f"gidNumber: {{number}}")
    print("\\n".join(lines) + "\\n")


search = next(a for a in args if a.startswith("("))
if match := re.fullmatch(r"\\(cn=(.*)\\)", search):
    name = match[1]
    if name in directory["groups"]:
        entry(name, directory["groups"][name])
elif match := re.fullmatch(r"\\(&\\(objectClass=posixGroup\\)\\(gidNumber=(\\d+)\\)\\)", search):
    if directory["by_number"]:
        for name, number in directory["groups"].items():
            if str(number) == match[1]:
                entry(name, number)
else:
    sys.stderr.write(f"Bad search filter: {{search}}\\n")
    sys.exit(87)
"""


def _grant(name: str, *groups: str) -> dict:
    return {"name": name, "groups": list(groups), "account": "", "commands": ["/usr/bin/true"],
            "runas": "root", "options": []}


def _host(access, host_knows, directory, grants=(), offline=False, by_number=True, tool=True):
    return {"access": access, "grants": [_grant(*g) for g in grants], "host": host_knows,
            "directory": {"groups": directory, "offline": offline, "by_number": by_number},
            "tool": tool}


HOSTS = {
    "known": _host(["team"], {"team": 2001, "ops": 2002}, {"team": 2001, "ops": 2002},
                   grants=[("restart", "ops")]),
    "unknown": _host(["team", "family"], {"team": 2001}, {"team": 2001, "family": 706618022},
                     by_number=False),
    "below": _host(["low"], {}, {"low": 500}),
    "nonumber": _host(["plain"], {}, {"plain": None}),
    "noentry": _host(["ghost"], {}, {}),
    "offline": _host(["team"], {"team": 2001}, {}, offline=True),
    "missing": _host(["team"], {"team": 2001}, {"team": 2001}, tool=False),
    "none": _host([], {}, {}),
    "odd": _host(["odd*(x)\\"], {}, {}),
}


def _hosts(tmp: Path) -> dict:
    out = {}
    for name, spec in HOSTS.items():
        bin_ = tmp / "bin" / name
        stand_in(bin_ / "getent", GETENT)
        if spec["tool"]:
            stand_in(bin_ / "ldapsearch", LDAPSEARCH)
        (bin_ / "groups.json").write_text(json.dumps(spec["host"]))
        (bin_ / "directory.json").write_text(json.dumps(spec["directory"]))
        (bin_ / "log").write_text("")
        out[name] = {"ldap_client_access_groups": spec["access"],
                     "ldap_client_grants": spec["grants"], "stand_in_path": str(bin_)}
    return out


class Run:
    def __init__(self, tmp: Path, name: str, install_changed: bool, *args: str) -> None:
        inventory = tmp / f"{name}.yml"
        inventory.write_text(yaml.safe_dump({"all": {"hosts": _hosts(tmp), "vars": {
            "ansible_python_interpreter": sys.executable,
            "ldap_client_uri": "ldaps://ldap.example.org:636",
            "ldap_client_group_base": "ou=Groups,dc=example,dc=org",
            "ldap_client_min_id": RANGE[0], "ldap_client_uid_last": RANGE[1],
            "ldap_client_install": {"changed": install_changed}}}}))
        play = tmp / f"{name}-play.yml"
        play.write_text(yaml.safe_dump([{
            "hosts": "all", "connection": "local", "gather_facts": False,
            "environment": {"PATH": "{{ stand_in_path }}"},
            "tasks": [{"ansible.builtin.import_role": {"name": "ldap_client",
                                                       "tasks_from": "group_report"}}]}]))
        (tmp / "home").mkdir(exist_ok=True)
        env = {**os.environ, "HOME": str(tmp / "home"), "ANSIBLE_NOCOLOR": "1",
               "ANSIBLE_ROLES_PATH": str(ROLES),
               "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections")}
        done = subprocess.run(
            [str(Path(sys.executable).parent / "ansible-playbook"), "-v", "-i", str(inventory),
             str(play), *args], cwd=tmp, capture_output=True, text=True, env=env, check=False)
        self.said = done.stdout + done.stderr
        if "Local RPC server did not start" in self.said:
            pytest.skip("ansible-playbook cannot start in the sandbox; TMPDIR under "
                        "/tmp/claude lets it")
        recaps = (re.match(r"(\w+)\s+: ok=.*", line) for line in self.said.splitlines())
        self.recap = {m[1]: dict(re.findall(r"(\w+)=(\d+)", m[0])) for m in recaps if m}
        self.log = {h: (tmp / "bin" / h / "log").read_text() for h in HOSTS}

    def lines(self, host: str) -> list[str]:
        """The report's lines of a host: the messages of its debug results, in the run's order."""
        said = rf'(?m)^ok: \[{host}\] => [^\n]*\{{\n\s+"msg": "({PREFIX}[^"]*)"'
        return re.findall(said, self.said)

    def line(self, host: str, what: str) -> str:
        found = [x for x in self.lines(host) if x.startswith(PREFIX + what)]
        assert len(found) == 1, (host, what, self.said)
        return found[0]


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> dict[str, Run]:
    tmp = tmp_path_factory.mktemp("group-report")
    return {"real": Run(tmp, "real", False), "dry": Run(tmp, "dry", False, "--check"),
            "fresh": Run(tmp, "fresh", True, "--check")}


def test_a_group_the_host_does_not_know_is_named_with_the_number_and_its_place(runs):
    line = runs["real"].line("unknown", "family")
    assert "unknown to the host: no account is admitted by it on this host" in line
    assert "gidNumber 706618022, which lies above min_id (2000) and above the uid range" in line
    assert "(login)" in line


def test_a_number_below_the_range_is_said_to_lie_below(runs):
    assert "gidNumber 500, which lies below min_id (2000): SSSD ignores the group" in runs[
        "real"].line("below", "low")


def test_a_group_the_host_knows_and_whose_number_is_inside_is_reported_as_known(runs):
    team = runs["real"].line("known", "team")
    assert "known to the host, gid 2001" in team
    assert "gidNumber 2001, which lies inside the uid range (2000 to 59999)" in team
    ops = runs["real"].line("known", "ops")
    assert "(sudo grant)" in ops and "known to the host, gid 2002" in ops


def test_a_group_without_a_number_or_without_an_entry_says_which(runs):
    assert "the directory gives the group no gidNumber" in runs["real"].line("nonumber", "plain")
    assert "the directory gave no entry" in runs["real"].line("noentry", "ghost")
    assert PREFIX + "lookup by number: not tried" in "\n".join(runs["real"].lines("nonumber"))


def test_the_lookup_by_number_says_whether_it_is_answered(runs):
    assert PREFIX + "lookup by number 2002: answered with one entry" in runs["real"].lines("known")
    assert ("lookup by number 706618022: answered with no entry"
            in runs["real"].line("unknown", "lookup by number"))


def test_a_directory_that_does_not_answer_and_a_missing_tool_are_one_line_each(runs):
    assert "not read: ldapsearch failed (rc 255): ldap_sasl_interactive_bind: Can't contact" \
        in runs["real"].line("offline", "team")
    assert "not read: ldapsearch could not be run, it is not installed" \
        in runs["real"].line("missing", "team")
    assert "known to the host, gid 2001" in runs["real"].line("missing", "team")


def test_a_host_that_admits_no_group_has_nothing_to_read(runs):
    assert runs["real"].lines("none") == [PREFIX + "the host admits no group and no grant names "
                                          "one: nothing to read"]


def test_no_run_of_any_case_fails_and_none_changes_the_host(runs):
    for run in runs.values():
        for host in HOSTS:
            assert run.recap[host]["failed"] == run.recap[host]["unreachable"] == "0", run.said
            assert run.recap[host]["changed"] == "0", run.said


def test_a_check_run_of_an_installed_host_reports_as_the_real_run_does(runs):
    for host in HOSTS:
        assert runs["dry"].lines(host) == runs["real"].lines(host), runs["dry"].said


def test_a_check_run_before_the_install_asks_nothing_and_says_so(runs):
    fresh = runs["fresh"]
    for host in HOSTS:
        assert fresh.lines(host) == [PREFIX + "not read, SSSD and ldapsearch are installed by the "
                                     "real run"], fresh.said
        assert fresh.log[host] == ""


def test_the_search_carries_the_certificate_and_no_simple_bind_and_escapes_the_name(runs):
    asked = runs["real"].log["odd"].splitlines()
    assert len(asked) == 1 and " -x" not in asked[0] and "-D" not in asked[0].split()
    assert r"(cn=odd\2a\28x\29\5c)" in asked[0]
    assert "-H ldaps://ldap.example.org:636 -b ou=Groups,dc=example,dc=org" in asked[0]
