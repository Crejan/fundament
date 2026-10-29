"""Decision 58 in the roles and modules: the account stack (ruling 1), the staged 05-
(ruling 4), the key-only logins off SSSD (ruling 5), the responder sockets and a lookup
(ruling 6), the keytab proven every run (ruling 7), the enrolment judge (ruling 8) and the
join password resolved in the join block only (ruling 9)."""

from __future__ import annotations

import fnmatch
import os
from pathlib import Path

import pytest
import yaml
from test_base_roles import render

from fundament_model import inventory, load_site

ROOT = Path(__file__).resolve().parents[2]
COLLECTION = ROOT / "collections" / "ansible_collections" / "fundament" / "core"
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
CLIENT = COLLECTION / "roles" / "identity_client"
GATE = COLLECTION / "roles" / "login_gate"


def _yaml(path: Path):
    return yaml.safe_load(path.read_text())


def _flat(tasks: list) -> list:
    out = []
    for task in tasks:
        out.append(task)
        for key in ("block", "rescue", "always"):
            out += _flat(task.get(key, []))
    return out


def _tasks(role: Path, file: str = "main.yml") -> list:
    return _flat(_yaml(role / "tasks" / file))


def _names(role: Path, file: str = "main.yml") -> list[str]:
    return [t["name"] for t in _tasks(role, file)]


def _task(role: Path, name: str, file: str = "main.yml") -> dict:
    return next(t for t in _tasks(role, file) if t["name"] == name)


def _templar(role: Path, variables: dict):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    return Templar(loader=DataLoader(), variables={
        **(_yaml(role / "defaults" / "main.yml") or {}),
        **(_yaml(role / "vars" / "main.yml") or {}), **variables})


def _loaded(role: Path, name: str, file: str = "main.yml") -> dict:
    from ansible.parsing.dataloader import DataLoader

    tasks = DataLoader().load_from_file(str(role / "tasks" / file), trusted_as_template=True)
    return next(t for t in _flat(tasks) if t["name"] == name)


@pytest.fixture(scope="module")
def projected():
    return inventory(load_site(SITES / "example")).hosts


def _module(name: str):
    import importlib

    from collection_loader import init_collections

    init_collections()
    return importlib.import_module(f"ansible_collections.fundament.core.plugins.modules.{name}")


# -- ruling 1 ---------------------------------------------------------------------------

SUCCESS, UNAVAIL, UNKNOWN, FAIL = "success", "authinfo_unavail", "user_unknown", "default"


def _account(results: dict) -> bool:
    """Linux-PAM's jump semantics over common-account for the given module results."""
    lines = [line.split() for line in (CLIENT / "files" / "common-account").read_text()
             .splitlines() if line.startswith("account ")]
    i, ok, bad = 0, False, False
    while i < len(lines):
        words = lines[i]
        control, module = words[1], next(w for w in words[2:] if w.endswith(".so"))
        got = results.get(module, SUCCESS)
        if control.startswith("["):
            actions = dict(a.split("=") for a in " ".join(words[1:words.index(module)])
                           .strip("[]").split())
            action = actions.get(got if got != FAIL else "default", actions.get("default"))
            if action == "bad":
                bad = True
            elif action == "ok":
                ok = True
            elif action == "done":
                return not bad
            elif action.isdigit():
                ok = ok or got == SUCCESS
                i += int(action) + 1
                continue
        elif control == "requisite" and got != SUCCESS:
            return False
        elif control == "required":
            ok = ok or got == SUCCESS
            bad = bad or got != SUCCESS
        i += 1
    return ok and not bad


def test_a_local_account_never_reaches_pam_sss():
    lines = [line for line in (CLIENT / "files" / "common-account").read_text().splitlines()
             if line.startswith("account ")]
    assert lines[0] == "account [success=1 default=ignore] pam_localuser.so"
    assert lines[1].endswith(" pam_sss.so")
    # root, the automation login, cron: local, with SSSD's socket dead (an error, never
    # user_unknown)
    assert _account({"pam_localuser.so": SUCCESS, "pam_sss.so": UNAVAIL})
    # a directory user still needs SSSD's yes
    assert _account({"pam_localuser.so": FAIL, "pam_sss.so": SUCCESS})
    assert not _account({"pam_localuser.so": FAIL, "pam_sss.so": FAIL})
    assert not _account({"pam_localuser.so": FAIL, "pam_sss.so": UNAVAIL})


# Debian's common-session as pam-auth-update writes it with the sss profile on.
SESSION = """# here are the per-package modules (the "Primary" block)
session\t[default=1]\t\t\tpam_permit.so
session\trequisite\t\t\tpam_deny.so
session\trequired\t\t\tpam_permit.so
session\trequired\tpam_unix.so
session\toptional\t\t\tpam_sss.so
session\toptional\tpam_systemd.so
"""


def _lineinfile(tmp_path, text: str) -> str:
    """The role's lineinfile task as Ansible runs the module, on a copy of the file."""
    import base64
    import json
    import subprocess
    import sys

    path = tmp_path / "common-session"
    path.write_text(text)
    task = _task(CLIENT, "Let local accounts' sessions skip pam_sss")["ansible.builtin.lineinfile"]
    line = _yaml(CLIENT / "vars" / "main.yml")["identity_client_localuser_session"]
    args = {**task, "path": str(path), "line": line,
            "_ansible_tmpdir": str(tmp_path), "_ansible_remote_tmp": str(tmp_path)}
    spec = tmp_path / "args.json"
    spec.write_text(json.dumps({"ANSIBLE_MODULE_ARGS": args}))
    done = subprocess.run([sys.executable, "-m", "ansible.modules.lineinfile", str(spec)],
                          capture_output=True, text=True, check=False)
    assert json.loads(done.stdout).get("failed") is not True, done.stdout
    return base64.b64encode(path.read_bytes()).decode()


def _session_checked(content: str) -> bool:
    task = _loaded(CLIENT, "Refuse a session stack where a local account reaches pam_sss")
    templar = _templar(CLIENT, {"identity_client_session": {"content": content}})
    lines = templar.template(task["vars"]["identity_client_session_lines"])
    templar.available_variables = {**templar.available_variables,
                                   "identity_client_session_lines": lines}
    return templar.evaluate_conditional(task["ansible.builtin.assert"]["that"])


def _reached(text: str, local: bool) -> list[str]:
    """The modules Linux-PAM calls through the session lines, pam_localuser answering
    `local`, every other module success."""
    import base64

    lines = [w.split() for w in base64.b64decode(text).decode().splitlines()
             if w.startswith("session")]
    reached, i = [], 0
    while i < len(lines):
        words = lines[i]
        module = next(w for w in words[2:] if w.endswith(".so"))
        reached.append(module)
        got = SUCCESS if module != "pam_localuser.so" or local else FAIL
        if words[1].startswith("["):
            actions = dict(a.split("=") for a in " ".join(words[1:words.index(module)])
                           .strip("[]").split())
            action = actions.get("success" if got == SUCCESS else "default",
                                 actions.get("default"))
            if action.isdigit():
                i += int(action) + 1
                continue
        i += 1
    return reached


def test_a_local_accounts_session_never_reaches_pam_sss(tmp_path):
    content = _lineinfile(tmp_path, SESSION)
    assert _session_checked(content)
    assert "pam_sss.so" not in _reached(content, local=True)
    assert "pam_sss.so" in _reached(content, local=False)
    assert "pam_systemd.so" in _reached(content, local=True)
    again = _lineinfile(tmp_path, __import__("base64").b64decode(content).decode())
    assert again == content  # idempotent


def test_a_stray_localuser_line_elsewhere_is_refused(tmp_path):
    stray = SESSION.replace("session\trequired\tpam_unix.so",
                            "session [success=1 default=ignore] pam_localuser.so\n"
                            "session\trequired\tpam_unix.so")
    content = _lineinfile(tmp_path, stray)
    assert not _session_checked(content)


def test_a_session_stack_without_the_sss_profile_is_refused():
    import base64

    task = _loaded(CLIENT, "Refuse a session stack without the sss profile")
    for text, ok in ((SESSION, True), (SESSION.replace("pam_sss.so", "pam_foo.so"), False)):
        templar = _templar(CLIENT, {"identity_client_session_before": {
            "content": base64.b64encode(text.encode()).decode()}})
        assert templar.evaluate_conditional(task["ansible.builtin.assert"]["that"]) is ok


def test_the_comment_no_longer_claims_user_unknown_with_sssd_down():
    text = (CLIENT / "files" / "common-account").read_text()
    assert "even when SSSD is down" not in text and "skips pam_sss" in text


# -- ruling 4 ---------------------------------------------------------------------------

LIVE = "/etc/ssh/sshd_config.d/05-fundament-mfa.conf"
STAGED = LIVE + ".pending"
PROBE = "/run/fundament/login-gate-sshd_config"


def test_05_is_staged_outside_the_glob_and_only_a_copy_writes_the_live_one():
    vars_ = _yaml(GATE / "vars" / "main.yml")
    assert vars_["login_gate_staged"] == STAGED
    assert not fnmatch.fnmatch(os.path.basename(STAGED), "*.conf")
    writers = [t for t in _tasks(GATE, "enable.yml")
               if any(m in t for m in ("ansible.builtin.template", "ansible.builtin.copy"))
               and not t.get("check_mode")]
    dests = {(next(iter(k for k in t if k.startswith("ansible.builtin."))),
              t[next(iter(k for k in t if k.startswith("ansible.builtin.")))]["dest"])
             for t in writers}
    assert ("ansible.builtin.template", STAGED) in dests
    assert ("ansible.builtin.template", LIVE) not in dests
    put = _task(GATE, "Put the checked drop-in in place", "enable.yml")["ansible.builtin.copy"]
    assert put["src"] == STAGED and put["dest"] == LIVE and put["remote_src"] is True


def test_every_probe_reads_the_whole_configuration_with_the_staged_file_before_the_rename():
    names = _names(GATE, "enable.yml")
    sshd = [t for t in _tasks(GATE, "enable.yml")
            if t.get("ansible.builtin.command", {}).get("argv", [""])[0] == "/usr/sbin/sshd"
            and t["name"] != "Test the sshd configuration before the reload"]
    assert len(sshd) == 2
    for task in sshd:
        argv = task["ansible.builtin.command"]["argv"]
        assert argv[argv.index("-f") + 1] == PROBE
        assert names.index(task["name"]) < names.index("Put the checked drop-in in place")
    assert names.index("Refuse an sshd that does not apply the drop-in as written") \
        < names.index("Mark a reload pending before the drop-in changes") \
        < names.index("Put the checked drop-in in place") < names.index(
            "Reload sshd with the checked drop-in")


def test_the_probe_configuration_puts_the_staged_file_in_05s_place():
    task = _loaded(GATE, "Write the configuration the probes read", "enable.yml")
    files = [{"path": f"/etc/ssh/sshd_config.d/{n}"}
             for n in ("50-fundament-keys.conf", "04-ipa.conf", "00-bastion.conf",
                       "05-fundament-mfa.conf", "03-fundament-key-only.conf")]
    templar = _templar(GATE, {"login_gate_dropins": {"files": files}})
    includes = templar.template(task["vars"]["login_gate_probe_includes"])
    text = render("login_gate", "probe-sshd_config.j2", {},
                  login_gate_probe_includes=includes)
    lines = [line for line in text.splitlines() if line.startswith("Include ")]
    assert lines == [f"Include /etc/ssh/sshd_config.d/{n}" for n in (
        "00-bastion.conf", "03-fundament-key-only.conf", "04-ipa.conf")] + [
        f"Include {STAGED}", "Include /etc/ssh/sshd_config.d/50-fundament-keys.conf",
        "Include /etc/ssh/sshd_config"]


def test_the_probe_orders_drop_ins_by_byte_as_sshds_glob_does():
    task = _loaded(GATE, "Write the configuration the probes read", "enable.yml")
    files = [{"path": f"/etc/ssh/sshd_config.d/{n}"} for n in ("b.conf", "A.conf", "a.conf",
                                                                 "B.conf")]
    templar = _templar(GATE, {"login_gate_dropins": {"files": files}})
    found = [os.path.basename(p) for p in templar.template(
        task["vars"]["login_gate_probe_includes"])]
    assert found == ["05-fundament-mfa.conf", "A.conf", "B.conf", "a.conf", "b.conf"]


@pytest.mark.parametrize("name, ok", [("00-bastion.conf", True), ("x y.conf", False),
                                      ('a"b.conf', False), ("01-a+b_c.conf", True)])
def test_a_drop_in_name_an_include_line_cannot_carry_is_refused(name, ok):
    task = _loaded(GATE, "Refuse a drop-in name an Include line cannot carry", "enable.yml")
    templar = _templar(GATE, {"login_gate_dropins": {"files": [
        {"path": f"/etc/ssh/sshd_config.d/{name}"}]}})
    assert templar.evaluate_conditional(task["ansible.builtin.assert"]["that"]) is ok


def test_the_rescue_and_the_way_out_remove_the_staged_file():
    rescue = next(t for t in _yaml(GATE / "tasks" / "enable.yml") if "rescue" in t)["rescue"]
    assert {"path": STAGED, "state": "absent"} in [t.get("ansible.builtin.file") for t in rescue]
    assert _task(GATE, "Remove a drop-in an interrupted run left staged", "disable.yml")[
        "ansible.builtin.file"] == {"path": STAGED, "state": "absent"}


# -- ruling 5 ---------------------------------------------------------------------------

def test_root_alone_takes_its_keys_off_sssd_before_the_installers_drop_in():
    task = _task(CLIENT, "Take root's keys from its own file alone")
    dest = task["ansible.builtin.copy"]["dest"]
    assert sorted([os.path.basename(dest), "04-ipa.conf"])[0] == os.path.basename(dest)
    assert task["ansible.builtin.copy"]["validate"] == "/usr/sbin/sshd -t -f %s"
    text = (CLIENT / "files" / "03-fundament-root-keys.conf").read_text()
    body = [line.strip() for line in text.splitlines() if line and not line.startswith("#")]
    assert body == ["Match User root", "AuthorizedKeysCommand none"]


def test_roots_key_file_is_the_one_admin_keys_writes():
    """A login in 03- has a key file sshd reads: root's, which admin_keys writes exactly."""
    keys = COLLECTION / "roles" / "admin_keys"
    assert _yaml(keys / "vars" / "main.yml")["admin_keys_source"].startswith(
        "/etc/ssh/admin_keys/%u")
    writes = [t for t in _tasks(keys) if "ansible.builtin.template" in t]
    assert any(t["ansible.builtin.template"]["dest"] == "/etc/ssh/admin_keys/root"
               for t in writes)


def test_an_unattended_directory_account_keeps_sssds_keys_on_a_shared_home(projected):
    """Review finding 3: desk1 mounts /home from a share, so admin_keys names
    /etc/ssh/admin_keys/%u alone; an unattended account has no file there, and its keys
    come from SSSD's command, which 03- leaves it."""
    hv = projected["desk1"]
    assert hv["admin_keys_home_fallback"] is False
    unattended = [n for n in hv["login_gate_pubkey_only"] if n.startswith("svc-")]
    assert unattended
    text = (CLIENT / "files" / "03-fundament-root-keys.conf").read_text()
    assert not any(n in text for n in unattended)
    assert "identity_client_pubkey_only" not in hv
    gate = _loaded(GATE, "Refuse an sshd that does not apply the drop-in as written",
                   "enable.yml")
    sss = "authorizedkeyscommand /usr/bin/sss_ssh_authorizedkeys\n"
    out = {"root": "authenticationmethods publickey\nauthorizedkeyscommand none\n",
           unattended[0]: "authenticationmethods publickey\n" + sss,
           "fundament-probe": ("usepam yes\nkbdinteractiveauthentication yes\n"
                               "gssapiauthentication yes\nauthenticationmethods "
                               "gssapi-with-mic publickey,keyboard-interactive:pam\n" + sss)}
    templar = _templar(GATE, {"login_gate_pubkey_only": ["root", unattended[0]],
                              "login_gate_effective": {"results": [
                                  {"item": [u, "127.0.0.1"], "stdout": o}
                                  for u, o in out.items()]}})
    assert all(templar.evaluate_conditional(c) for c in gate["ansible.builtin.assert"]["that"])


# -- ruling 6 ---------------------------------------------------------------------------

def test_every_responder_socket_is_enabled_and_started_then_a_lookup_answers():
    sockets = _yaml(CLIENT / "vars" / "main.yml")["identity_client_sockets"]
    assert sockets == ["sssd-nss.socket", "sssd-pam.socket", "sssd-pam-priv.socket",
                       "sssd-ssh.socket", "sssd-sudo.socket"]
    block = next(t for t in _yaml(CLIENT / "tasks" / "main.yml")
                 if t["name"] == "Run the responder sockets")
    for task in (block["block"][0], block["rescue"][1]):
        assert task["ansible.builtin.systemd_service"] == {
            "name": "{{ item }}", "enabled": True, "state": "started"}
        assert task["loop"] == "{{ identity_client_present_sockets }}"
    assert block["rescue"][0]["ansible.builtin.systemd_service"] == {
        "name": "sssd.service", "state": "restarted"}
    names = _names(CLIENT)
    lookup = _task(CLIENT, "Look up a group every realm has through SSSD")
    assert lookup["ansible.builtin.command"]["argv"][:3] == ["/usr/bin/getent", "-s", "sss"]
    assert lookup["until"] == "identity_client_lookup.rc == 0"
    assert names.index("Remove the services line from sssd.conf") \
        < names.index("Restart SSSD on the checked configuration") \
        < names.index("Enable and start every responder socket") < names.index(lookup["name"])
    assert "Run the SSSD sudo responder" not in names


@pytest.mark.parametrize("exists, started", [
    (True, ["sssd-nss.socket", "sssd-pam.socket", "sssd-pam-priv.socket", "sssd-ssh.socket",
            "sssd-sudo.socket"]),
    (False, ["sssd-nss.socket", "sssd-pam.socket", "sssd-ssh.socket", "sssd-sudo.socket"])])
def test_an_sssd_without_the_privileged_pam_socket_skips_it_with_a_note(exists, started):
    from ansible.parsing.dataloader import DataLoader

    tasks = DataLoader().load_from_file(str(CLIENT / "tasks" / "main.yml"),
                                        trusted_as_template=True)
    block = next(t for t in tasks if t["name"] == "Run the responder sockets")
    look = {"identity_client_pam_priv_unit": {"stat": {"exists": exists}}}
    templar = _templar(CLIENT, look)
    assert templar.template(block["vars"]["identity_client_present_sockets"]) == started
    note = _loaded(CLIENT, "Note an SSSD without a privileged PAM socket")
    assert templar.evaluate_conditional(note["when"]) is (not exists)
    assert _task(CLIENT, "Look for SSSD's privileged PAM socket unit")[
        "ansible.builtin.stat"]["path"] == "/usr/lib/systemd/system/sssd-pam-priv.socket"


# -- rulings 7 and 8 --------------------------------------------------------------------

BASE = {"identity_client_fqdn": "desk1.example.org", "identity_client_realm": "EXAMPLE.ORG"}
OWN = "host/desk1.example.org@EXAMPLE.ORG"


def _judge(config: bool, principals: list[str]) -> dict:
    task = _loaded(CLIENT, "Judge the enrolment")
    templar = _templar(CLIENT, {**BASE, "identity_client_config": {"stat": {"exists": config}},
                                "identity_client_keytab": {"host_principals": principals}})
    facts = {k: templar.template(v) for k, v in task["ansible.builtin.set_fact"].items()}
    uninstall = _templar(CLIENT, facts).evaluate_conditional
    when = _loaded(CLIENT, "Unenrol a half-failed enrolment or one without the model's "
                   "principal")["when"]
    return {**facts, "uninstall": all(uninstall(c) for c in when)}


def test_an_extra_host_principal_is_reported_never_a_reason_to_unenrol():
    """The review's judge.py, case two."""
    found = _judge(True, [OWN, "host/desk1-alias.example.org@EXAMPLE.ORG"])
    assert found["identity_client_enrolled"] is True and found["uninstall"] is False
    assert found["identity_client_extra_principals"] == ["host/desk1-alias.example.org@EXAMPLE.ORG"]
    report = _loaded(CLIENT, "Report host principals the model does not name")
    assert _templar(CLIENT, found).evaluate_conditional(report["when"])


@pytest.mark.parametrize("config, principals, enrolled, uninstall", [
    (True, [OWN], True, False),
    (True, ["host/other.example.org@EXAMPLE.ORG"], False, True),  # another host's keytab
    (True, [], False, True),  # a half-failed install
    (False, [OWN], False, True),  # a keytab without the configuration
    (False, [], False, False),  # a clean host
])
def test_the_judge(config, principals, enrolled, uninstall):
    found = _judge(config, principals)
    assert (found["identity_client_enrolled"], found["uninstall"]) == (enrolled, uninstall)


def test_an_enrolled_host_proves_its_keytab_every_run():
    """The review's judge.py, case one: a join whose verification failed is judged
    enrolled on the next run, which now proves the keytab again."""
    names = _names(CLIENT)
    prove = _loaded(CLIENT, "Prove the keytab by a ticket for the host principal")
    assert prove["fundament.core.krb5_host_ticket"] == {
        "realm": "{{ identity_client_realm }}", "fqdn": "{{ identity_client_fqdn }}",
        "host": "{{ inventory_hostname }}"}
    assert _templar(CLIENT, {"identity_client_enrolled": True}).evaluate_conditional(
        prove["when"])
    assert names.index("Refuse a keytab without the model's host principal") \
        < names.index(prove["name"]) < names.index("Write the account stack, local accounts "
                                                   "past pam_sss")


def _prove(rc: int, err: str = "") -> dict:
    mod = _module("krb5_host_ticket")
    calls = []

    def run(argv):
        calls.append(argv)
        return rc, "", err

    out = mod.prove({"realm": "EXAMPLE.ORG", "fqdn": "desk1.example.org", "host": "desk1"}, run)
    assert calls == [["/usr/bin/kinit", "-k", "-t", "/etc/krb5.keytab", "-c",
                      "MEMORY:fundament-join", OWN]]
    return out


def test_a_ticket_from_the_keytab_is_success_and_changes_nothing():
    assert _prove(0) == {"changed": False, "unreachable": False}


@pytest.mark.parametrize("err", [
    "kinit: Cannot contact any KDC for realm 'EXAMPLE.ORG' while getting initial credentials",
    "kinit: Cannot find KDC for realm \"EXAMPLE.ORG\" while getting initial credentials"])
def test_an_unreachable_kdc_has_its_own_message_without_a_re_arm(err):
    out = _prove(1, err)
    assert out["failed"] and out["unreachable"]
    assert "no KDC of EXAMPLE.ORG answered" in out["msg"]
    assert "host-disable" not in out["msg"] and "no reason to re-arm" in out["msg"]


def test_a_refused_key_names_the_re_arm():
    out = _prove(1, "kinit: Client 'host/desk1.example.org@EXAMPLE.ORG' not found in "
                    "Kerberos database while getting initial credentials")
    assert out["failed"] and not out["unreachable"]
    assert "ipa host-disable desk1.example.org" in out["msg"]
    assert "host/desk1/join-password" in out["msg"]


def test_a_clock_skew_has_its_own_message_without_a_re_arm():
    out = _prove(1, "kinit: Clock skew too great while getting initial credentials")
    assert out["failed"] and not out["unreachable"]
    assert "clock skew" in out["msg"] and "NTP" in out["msg"]
    assert "host-disable" not in out["msg"] and "no reason to re-arm" in out["msg"]
    mod = _module("ipa_join")
    rcs = iter([(0, "", ""), (1, "", "kinit: Clock skew too great while getting initial")])
    joined = mod.join({"realm": "EXAMPLE.ORG", "domain": "example.org",
                       "servers": ["dir1.example.org"], "fqdn": "desk1.example.org",
                       "host": "desk1", "password": "pw",
                       "ca_cert_file": "/etc/fundament/realm-ca.pem"},
                      lambda argv: next(rcs), exists=lambda p: False)
    assert "clock skew" in joined["msg"] and "host-add" not in joined["msg"]


def test_the_join_tells_an_unreachable_kdc_apart_after_the_install():
    mod = _module("ipa_join")
    rcs = iter([(0, "", ""), (1, "", "kinit: Cannot contact any KDC for realm 'EXAMPLE.ORG'")])
    out = mod.join({"realm": "EXAMPLE.ORG", "domain": "example.org",
                    "servers": ["dir1.example.org"], "fqdn": "desk1.example.org",
                    "host": "desk1", "password": "pw",
                    "ca_cert_file": "/etc/fundament/realm-ca.pem"},
                   lambda argv: next(rcs), exists=lambda p: False)
    assert out["failed"] and "no KDC of EXAMPLE.ORG answered" in out["msg"]
    assert "host-add" not in out["msg"]


# -- ruling 9 ---------------------------------------------------------------------------

def test_argument_validation_resolves_no_join_password(projected, monkeypatch):
    """The review's argspec_eval.py over the projected host: validation templates every
    spec'd option, and none of them is a lookup any more."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.plugins.action.validate_argument_spec import ActionModule
    from ansible.template import Templar, trust_as_template

    spec = _yaml(CLIENT / "meta" / "argument_specs.yml")["argument_specs"]["main"]["options"]
    hv = projected["desk1"]
    lookups = []
    task_vars = {k: trust_as_template(v) if isinstance(v, str) else v for k, v in hv.items()}
    am = ActionModule.__new__(ActionModule)
    am._templar = Templar(loader=DataLoader(), variables=task_vars)
    monkeypatch.setattr("ansible.plugins.loader.lookup_loader.get",
                        lambda *a, **k: lookups.append(a) or None)
    args = am.get_args_from_task_vars(spec, task_vars)
    assert lookups == []
    assert args["identity_client_join_slot"] == "host/desk1/join-password"
    assert "identity_client_join_password" not in args


def test_the_join_slot_is_looked_up_inside_the_join_block_and_nowhere_else():
    text = (CLIENT / "tasks" / "main.yml").read_text()
    assert text.count("lookup(") == 1
    block = next(t for t in _yaml(CLIENT / "tasks" / "main.yml") if t["name"] == "Join the realm")
    assert block["when"] == "not identity_client_enrolled"
    join = next(t for t in block["block"] if "fundament.core.ipa_join" in t)
    assert join["fundament.core.ipa_join"]["password"] == \
        "{{ lookup('fundament.core.secret', identity_client_join_slot) }}"
    assert join["no_log"] is True
