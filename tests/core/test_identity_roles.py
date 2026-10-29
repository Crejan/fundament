"""The identity client's four roles and four modules (design note identity-client 3, 4,
7; build brief "Traps as tests or assertions"): argument specs, task order, static traps,
every template rendered from both fixtures' inventory, the effective-config checks against
staged `sshd -T` output, and the modules on fixture bytes and trees. The join itself, sshd
and SSSD are the operator's live run."""

from __future__ import annotations

import configparser
import json
import os
import re
import warnings
from pathlib import Path

import pytest
import yaml
from test_base_roles import FACTS, _trusted, render

from fundament_model import inventory, load_site
from fundament_model.projected import PROJECTED
from fundament_model.rolesurface import surface_problems

ROOT = Path(__file__).resolve().parents[2]
COLLECTION = ROOT / "collections" / "ansible_collections" / "fundament" / "core"
ROLES = ("identity_client", "login_gate", "ticket_sync", "ca_trust")
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
MODULES = ("krb5_keytab", "ipa_join", "krb5_ccache_guard", "ca_anchors")


def _yaml(path: Path):
    return yaml.safe_load(path.read_text())


def _role(name: str) -> Path:
    return COLLECTION / "roles" / name


def _options(name: str) -> dict:
    return _yaml(_role(name) / "meta" / "argument_specs.yml")["argument_specs"]["main"]["options"]


def _tasks(role: str, file: str = "main.yml") -> list:
    return _yaml(_role(role) / "tasks" / file) or []


def _flat(tasks: list) -> list:
    out = []
    for task in tasks:
        out.append(task)
        for key in ("block", "rescue", "always"):
            out += _flat(task.get(key, []))
    return out


def _names(role: str, file: str = "main.yml") -> list[str]:
    return [t["name"] for t in _flat(_tasks(role, file))]


def _module(name: str):
    from collection_loader import init_collections

    init_collections()
    import importlib

    return importlib.import_module(f"ansible_collections.fundament.core.plugins.modules.{name}")


@pytest.fixture(scope="module")
def projected():
    return {name: inventory(load_site(SITES / name)) for name in ("example", "example-two")}


def _hosts_with(projected, prefix):
    return [(name, host, hv) for name, inv in projected.items()
            for host, hv in inv.hosts.items() if any(k.startswith(prefix) for k in hv)]


# -- argument specs ---------------------------------------------------------------------

@pytest.mark.parametrize("role", ROLES)
def test_every_option_is_declared_described_and_defaulted_as_the_defaults(role):
    options = _options(role)
    defaults = _yaml(_role(role) / "defaults" / "main.yml") or {}
    assert defaults == {k: v["default"] for k, v in options.items() if "default" in v}
    for name, spec in options.items():
        assert spec["description"], name
        assert ("default" in spec) != bool(spec.get("required")), name
        assert name not in PROJECTED and name.startswith(f"{role}_"), name
    bound = _yaml(_role(role) / "meta" / "fundament.yml")["bound"]
    assert set(bound) <= set(options)
    assert all(options[b].get("required") for b in bound)


@pytest.mark.parametrize("role", ROLES)
def test_ansible_accepts_the_defaults_with_the_required_inputs(role):
    from ansible.module_utils.common.arg_spec import ArgumentSpecValidator

    sample = {"str": "x", "path": "/opt/x", "int": 1, "bool": True, "list": ["x"]}
    options = _options(role)
    given = {**(_yaml(_role(role) / "defaults" / "main.yml") or {}),
             **{k: sample[v["type"]] for k, v in options.items() if v.get("required")}}
    assert ArgumentSpecValidator(options).validate(given).error_messages == []


def test_no_option_carries_a_secret_the_join_slot_is_a_ref():
    """Decision 58 ruling 9: the join password is no option, so argument validation never
    templates it; the option is the slot's ref."""
    for role in ROLES:
        for name, spec in _options(role).items():
            assert not spec.get("no_log"), name
    assert "identity_client_join_password" not in _options("identity_client")
    assert _options("identity_client")["identity_client_join_slot"]["type"] == "str"


@pytest.mark.parametrize("role", ROLES)
def test_the_role_surface_passes_without_an_exception(role):
    from fundament_model.rolesurface import EXCEPTIONS

    assert surface_problems(ROOT / "collections", _role(role), f"fundament.core.{role}") == []
    assert not any(key[0] == f"fundament.core.{role}" for key in EXCEPTIONS)


def test_the_roles_load_as_ansible_tasks():
    from ansible.inventory.manager import InventoryManager
    from ansible.parsing.dataloader import DataLoader
    from ansible.playbook.helpers import load_list_of_blocks
    from ansible.playbook.play import Play
    from ansible.vars.manager import VariableManager
    from collection_loader import init_collections

    init_collections()
    loader = DataLoader()
    manager = VariableManager(loader=loader, inventory=InventoryManager(loader=loader,
                                                                        sources="localhost,"))
    play = Play.load({"hosts": "all", "gather_facts": False,
                      "roles": [f"fundament.core.{r}" for r in ROLES]},
                     variable_manager=manager, loader=loader)
    loaded = {r.get_name(): r for r in play.get_roles()}
    for role in ROLES:
        for path in sorted(_role(role).glob("*/*.yml")):
            if path.parent.name not in ("tasks", "handlers"):
                continue
            data = loader.load_from_file(str(path), trusted_as_template=True)
            assert load_list_of_blocks(data, play=play, role=loaded[f"fundament.core.{role}"],
                                       variable_manager=manager, loader=loader,
                                       use_handlers=path.parent.name == "handlers"), path


# -- static traps ----------------------------------------------------------------------

def _code(role: str) -> str:
    """The role's files without their comment lines: a comment may name what it avoids."""
    return "\n".join(line for p in sorted(_role(role).rglob("*")) if p.is_file()
                     for line in p.read_text().splitlines() if not line.lstrip().startswith("#"))


@pytest.mark.parametrize("role", ROLES)
def test_no_role_writes_the_name_shells_delegates_or_ends_the_play(role):
    code = _code(role)
    for word in ("/etc/hosts", "hostnamectl", "ansible.builtin.shell", "ansible.builtin.script",
                 "delegate_to", "include_vars", "end_play", "community.general",
                 "ForwardAgent", "--hostname", "--principal", "--force-join"):
        assert word not in code, (role, word)


def test_the_join_module_can_ask_for_no_hostname_principal_or_force_join():
    source = (COLLECTION / "plugins" / "modules" / "ipa_join.py").read_text()
    code = source.split('RETURN = r"""', 1)[1].split('"""', 1)[1]
    for word in ("--hostname", "--principal", "--force-join", "--mkhomedir"):
        assert word not in code


def test_the_join_is_no_log_behind_the_pipelining_assert_and_never_retried():
    tasks = _flat(_tasks("identity_client"))
    names = [t["name"] for t in tasks]
    join = next(t for t in tasks if "fundament.core.ipa_join" in t)
    assert join["no_log"] is True
    assert not {"retries", "until", "loop", "delay"} & set(join)
    guard = names.index("Refuse to pass the join password without pipelining")
    assert guard < names.index(join["name"]) < names.index("Stop at a failed join")
    stop = next(t for t in tasks if t["name"] == "Stop at a failed join")
    assert "no_log" not in stop
    block = next(t for t in _tasks("identity_client") if t["name"] == "Join the realm")
    assert block["when"] == "not identity_client_enrolled"
    assert join in block["block"]


def test_the_client_runs_name_drift_join_and_keytab_before_any_sssd_pam_or_sshd_change():
    names = _names("identity_client")
    first_change = min(names.index(n) for n in (
        "Leave home creation to the share's provisioning", "Write the account stack, local "
        "accounts past pam_sss", "Take the users' keys from SSSD", "Write the SSSD tuning drop-in"))
    order = ["Refuse a host whose name is not its FQDN", "Read the keytab",
             "Unenrol a half-failed enrolment or one without the model's principal",
             "Join with the host's one-time password",
             "Refuse a keytab without the model's host principal",
             "Prove the keytab by a ticket for the host principal"]
    assert [names.index(n) for n in order] == sorted(names.index(n) for n in order)
    assert names.index(order[-1]) < first_change
    assert names.index("Take the users' keys from SSSD") > names.index(
        "Refuse a second setter of the ccache path")


def test_the_gate_is_reloaded_before_its_pam_line_and_leaves_pam_first():
    enable = _names("login_gate", "enable.yml")
    assert enable.index("Refuse an sshd that does not apply the drop-in as written") \
        < enable.index("Reload sshd with the checked drop-in") \
        < enable.index("Put the gate before the password in sshd's PAM stack")
    rescue = next(t for t in _tasks("login_gate", "enable.yml") if "rescue" in t)["rescue"]
    assert [list(t)[1] for t in rescue] == ["ansible.builtin.lineinfile", "ansible.builtin.file",
                                            "ansible.builtin.file", "ansible.builtin.fail"]
    assert not any("notify" in t for t in _flat(_tasks("login_gate", "enable.yml")))
    disable = _names("login_gate", "disable.yml")
    assert disable[0] == "Take the gate out of sshd's PAM stack"


def test_the_sync_reloads_units_before_the_hook_and_drops_the_hook_first():
    enable = _names("ticket_sync", "enable.yml")
    assert enable.index("Reload systemd after a unit changed") < enable.index("Run the timer") \
        < enable.index("Start the sync at every session open")
    assert _names("ticket_sync", "disable.yml")[0] == "Take the session hook out"


def _line(role: str, file: str, name: str) -> dict:
    return next(t for t in _flat(_tasks(role, file)) if t["name"] == name)[
        "ansible.builtin.lineinfile"]


def test_every_pam_hook_is_an_entered_kit_program_with_the_right_control():
    gate = _line("login_gate", "enable.yml", "Put the gate before the password in sshd's PAM stack")
    control = _yaml(_role("login_gate") / "vars" / "main.yml")["login_gate_pam_control"]
    assert control == "[success=done default=ignore]"
    assert gate["line"] == ("auth {{ login_gate_pam_control }} pam_exec.so quiet "
                            "{{ login_gate_kit_prefix }}/current/venv/bin/python -I -m "
                            "fundament_host.identity.gate")
    assert gate["path"] == "/etc/pam.d/sshd" and gate["insertbefore"].startswith("^@include")
    hook = _line("ticket_sync", "enable.yml", "Start the sync at every session open")
    assert hook["line"].startswith("session optional pam_exec.so quiet type=open_session ")
    assert hook["line"].endswith("/current/venv/bin/python -I -m fundament_host.identity.kick")
    assert hook["insertafter"] == "EOF"
    for role, regexp_key, line in (("login_gate", "login_gate_pam_regexp", gate["line"]),
                                   ("ticket_sync", "ticket_sync_pam_regexp", hook["line"])):
        regexp = _yaml(_role(role) / "vars" / "main.yml")[regexp_key]
        assert re.search(regexp, line.replace("{{ login_gate_pam_control }}", control)
                         .replace("{{ login_gate_kit_prefix }}", "/opt/fundament")
                         .replace("{{ ticket_sync_kit_prefix }}", "/opt/fundament"))


# -- rendering from both fixtures ------------------------------------------------------

def test_no_identity_file_renders_on_the_local_site(projected):
    for host, hv in projected["example-two"].hosts.items():
        assert not any(k.startswith(tuple(f"{r}_" for r in ROLES)) for k in hv), host


def _mfa(hv: dict) -> str:
    return render("login_gate", "05-fundament-mfa.conf.j2", hv)


def test_the_mfa_drop_in_exempts_root_first_and_every_derived_account(projected):
    hosts = _hosts_with(projected, "login_gate_")
    assert {host for _, host, _ in hosts} == {"desk1", "jump", "store"}
    for _, host, hv in hosts:
        text = _mfa(hv)
        match = re.search(r"(?m)^Match User (\S+)\n    AuthenticationMethods publickey\n\Z", text)
        assert match, (host, text)
        names = match.group(1).split(",")
        assert names[0] == "root" and len(names) == len(set(names))
        assert "svc-desktops" in names and "diag-agent" in names
        assert text.splitlines()[2] == ("AuthenticationMethods gssapi-with-mic "
                                        "publickey,keyboard-interactive:pam")
    jump = next(hv for _, host, hv in hosts if host == "jump")
    assert "wiki-mirror" in _mfa(jump)


def test_the_renew_window_is_equal_in_sssd_krb5_and_the_gate(projected):
    for _, _host, hv in _hosts_with(projected, "identity_client_"):
        sssd = configparser.ConfigParser(interpolation=None)
        sssd.read_string(render("identity_client", "50-fundament.conf.j2", hv))
        krb5 = render("identity_client", "20-renew-lifetime.j2", hv)
        gate = json.loads(render("login_gate", "login-gate.json.j2", hv))
        lifetime = hv["identity_client_renew_lifetime"]
        assert int(sssd[f"domain/{hv['identity_client_domain']}"]["krb5_renewable_lifetime"]) \
            == lifetime
        assert f"    renew_lifetime = {lifetime}\n" in krb5
        assert gate == {"realm": hv["login_gate_realm"], "renewable_lifetime": lifetime,
                        "max_authtime_age": hv["login_gate_max_authtime_age"]}
        assert gate["max_authtime_age"] == 18 * 3600  # the fixture's max_life, no reauth_after


def test_the_sssd_drop_in_parses_with_its_two_sections(projected):
    for _, _host, hv in _hosts_with(projected, "identity_client_"):
        text = render("identity_client", "50-fundament.conf.j2", hv)
        parsed = configparser.ConfigParser(interpolation=None)
        parsed.read_string(text)
        assert parsed.sections() == [f"domain/{hv['identity_client_domain']}", "ifp"]
        domain = parsed[f"domain/{hv['identity_client_domain']}"]
        assert domain["krb5_ccname_template"] == "FILE:/tmp/krb5cc_%U"
        assert domain["entry_cache_timeout"] == "600"
        assert parsed["ifp"]["allowed_uids"].split(", ")[0] == "root"


def test_the_ssh_client_drop_in_canonicalises_into_the_base_domain_last(projected):
    for _, _host, hv in _hosts_with(projected, "identity_client_"):
        text = render("identity_client", "50-fundament-identity.conf.j2", hv)
        domains = re.search(r"(?m)^CanonicalDomains (.*)$", text).group(1).split()
        assert domains[-1] == hv["identity_client_domain"]
        assert f"Host *.{hv['identity_client_domain']}\n" in text
        assert f"    HostName {hv['identity_client_fqdn']}\n" in text
        assert "ForwardAgent" not in text and "StrictHostKeyChecking" not in text


def test_the_ca_file_rebuilds_the_fixtures_pem(projected):
    from fundament_host.x509 import pem_certificates

    original = (SITES / "example" / "public" / "realm-ca.pem").read_text()
    for _, _host, hv in _hosts_with(projected, "identity_client_"):
        text = render("identity_client", "realm-ca.pem.j2", hv)
        assert text == original
        assert len(pem_certificates(text)) == 1


def test_the_sync_settings_are_the_programs_schema(projected):
    from fundament_host.identity.tickets import SCHEMA

    for _, host, hv in _hosts_with(projected, "ticket_sync_"):
        variables = {**_trusted(_role("ticket_sync") / "defaults" / "main.yml"), **hv}
        settings = json.loads(render("ticket_sync", "krb-sync.json.j2", variables))
        assert set(settings) == set(SCHEMA)
        assert settings["share"] is (host == "desk1")
        unit = render("ticket_sync", "fundament-krb-sync.service.j2", variables)
        assert "PrivateTmp=" not in unit
        assert "ExecStart=/opt/fundament/current/venv/bin/fundament-krb-sync\n" in unit
        timer = render("ticket_sync", "fundament-krb-sync.timer.j2", variables)
        assert "OnUnitActiveSec=900s\n" in timer


def test_the_gate_settings_are_the_programs_schema(projected):
    from fundament_host.identity.gate import SCHEMA

    for _, _host, hv in _hosts_with(projected, "login_gate_"):
        assert set(json.loads(render("login_gate", "login-gate.json.j2", hv))) == set(SCHEMA)


# -- guards and the effective checks ---------------------------------------------------

def _evaluate(role: str, file: str, name: str, variables: dict) -> bool:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role(role) / "tasks" / file),
                                        trusted_as_template=True)
    task = next(t for t in _flat(tasks) if t["name"] == name)
    merged = {**(_yaml(_role(role) / "defaults" / "main.yml") or {}),
              **(_yaml(_role(role) / "vars" / "main.yml") or {}), **variables,
              "ansible_facts": FACTS["Debian"]}
    templar = Templar(loader=DataLoader(), variables=merged)
    that = task["ansible.builtin.assert"]["that"]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return all(templar.evaluate_conditional(c) for c in (that if isinstance(that, list)
                                                             else [that]))


GUARD = "Refuse inputs the role cannot honour"
BAD = {"identity_client": [{"identity_client_canonical_domains": ["example.org", "x.org"]},
                           {"identity_client_ifp_uids": ["wiki", "root"]},
                           {"identity_client_fqdn": "Desk1.example.org"},
                           {"identity_client_ca": ["not base64!"]},
                           {"identity_client_addresses": ["192.0.2.1,addr=x"]},
                           {"identity_client_servers": []}],
       "login_gate": [{"login_gate_pubkey_only": ["svc", "root"]},
                      {"login_gate_pubkey_only": ["root", "a,b"]},
                      {"login_gate_pubkey_only": ["root", "*"]},
                      {"login_gate_pubkey_only": ["root", "root"]},
                      {"login_gate_pubkey_only": ["root", "fundament-probe"]},
                      {"login_gate_kit_prefix": "/opt/../tmp"},
                      {"login_gate_addresses": ["192.0.2.1 x"]}],
       "ticket_sync": [{"ticket_sync_min_uid": 0}, {"ticket_sync_realm": "example.org"}],
       "ca_trust": [{"ca_trust_restart_units": ["idp; reboot"]}]}


@pytest.mark.parametrize("role", ROLES)
def test_each_guard_passes_the_fixtures_and_refuses_a_bad_value(projected, role):
    hosts = _hosts_with(projected, f"{role}_")
    if role == "ca_trust":
        site = load_site(SITES / "example")
        hv = {"ca_trust_certificates": list(site.realm_ca),
              "ca_trust_restart_units": ["fundament-idp.service"]}
        hosts = [("example", "x", hv)]
    assert hosts
    for _, host, hv in hosts:
        assert _evaluate(role, "main.yml", GUARD, hv), (role, host)
    for bad in BAD[role]:
        assert not _evaluate(role, "main.yml", GUARD, {**hosts[0][2], **bad}), bad


SSS = "/usr/bin/sss_ssh_authorizedkeys"


def _sshd_t(methods: str, keys: str | None = SSS, extra: str = "") -> str:
    return (f"usepam yes\nkbdinteractiveauthentication yes\ngssapiauthentication yes\n"
            f"authenticationmethods {methods}\n"
            + (f"authorizedkeyscommand {keys}\n" if keys else "")
            + extra)


# Root as decision 58 wants it: by key, its keys never from SSSD.
KEY_ONLY = _sshd_t("publickey", keys="none")
# An unattended directory account: by key alone, its keys from SSSD.
UNATTENDED = _sshd_t("publickey")


ADDRESSES = ["127.0.0.1", "192.0.2.10", "2001:db8::10"]


def _effective(pubkey_only, outputs: dict, by_address: dict | None = None) -> bool:
    """`outputs` per user from every address, `by_address` overriding one (user, address)."""
    results = [{"item": [user, addr],
                "stdout": (by_address or {}).get((user, addr), outputs[user])}
               for user in [*pubkey_only, "fundament-probe"] for addr in ADDRESSES]
    return _evaluate("login_gate", "enable.yml",
                     "Refuse an sshd that does not apply the drop-in as written",
                     {"login_gate_pubkey_only": pubkey_only,
                      "login_gate_effective": {"results": results}})


MFA = "gssapi-with-mic publickey,keyboard-interactive:pam"


def test_the_effective_check_holds_on_an_sshd_that_scopes_the_match():
    assert _effective(["root", "svc"], {"root": KEY_ONLY, "svc": UNATTENDED,
                                        "fundament-probe": _sshd_t(MFA)})


@pytest.mark.parametrize("outputs", [
    # an sshd before 8.9: the Match block leaks, root needs the second factor
    {"root": _sshd_t(MFA, keys="none"), "svc": UNATTENDED, "fundament-probe": _sshd_t(MFA)},
    # the Match block reaches everybody
    {"root": KEY_ONLY, "svc": UNATTENDED, "fundament-probe": _sshd_t("publickey")},
    # the exemption misses an account
    {"root": KEY_ONLY, "svc": _sshd_t(MFA), "fundament-probe": _sshd_t(MFA)},
    # root's keys come from SSSD (decision 58 ruling 5)
    {"root": _sshd_t("publickey"), "svc": UNATTENDED, "fundament-probe": _sshd_t(MFA)},
    # a key-only login with no keys command line at all
    {"root": _sshd_t("publickey", keys=None), "svc": UNATTENDED, "fundament-probe": _sshd_t(MFA)},
    # a Match swallowed the keys command of 50- for a directory login
    {"root": KEY_ONLY, "svc": UNATTENDED, "fundament-probe": _sshd_t(MFA, keys="none")},
    # the installer's GSSAPI is not in effect
    {"root": KEY_ONLY, "svc": UNATTENDED,
     "fundament-probe": _sshd_t(MFA).replace("gssapiauthentication yes",
                                             "gssapiauthentication no")},
])
def test_the_effective_check_refuses_a_leaky_or_missing_exemption(outputs):
    assert not _effective(["root", "svc"], outputs)


def test_a_match_address_leak_from_the_hosts_own_address_is_seen():
    """Review finding 7: an earlier drop-in's Match Address asks root for the second factor
    from a real client address only; loopback alone would not show it."""
    good = {"root": KEY_ONLY, "svc": UNATTENDED, "fundament-probe": _sshd_t(MFA)}
    assert _effective(["root", "svc"], good)
    assert not _effective(["root", "svc"], good,
                          {("root", "192.0.2.10"): _sshd_t(MFA, keys="none")})
    assert not _effective(["root", "svc"], good,
                          {("fundament-probe", "2001:db8::10"): _sshd_t("publickey")})


def test_the_probes_run_from_loopback_and_every_own_address(projected):
    for role, users in (("login_gate", "(login_gate_pubkey_only + [login_gate_probe_login])"),
                        ("identity_client", "['root', identity_client_probe_login]")):
        file = "enable.yml" if role == "login_gate" else "main.yml"
        task = next(t for t in _flat(_tasks(role, file))
                    if t.get("ansible.builtin.command", {}).get("argv", [""])[0]
                    == "/usr/sbin/sshd" and "-T" in t["ansible.builtin.command"]["argv"])
        assert task["loop"] == (f"{{{{ {users} | product(['127.0.0.1'] + {role}_addresses) "
                                "| list }}")
        assert task["ansible.builtin.command"]["argv"][-1] == \
            "user={{ item.0 }},host=localhost,addr={{ item.1 }}"
    for _, _host, hv in _hosts_with(projected, "login_gate_"):
        assert hv["login_gate_addresses"] == hv["identity_client_addresses"]
        assert hv["login_gate_addresses"] and "127.0.0.1" not in hv["login_gate_addresses"]


def test_c_q2_the_failure_names_the_likely_cause_and_removes_the_drop_in():
    rescue = next(t for t in _tasks("login_gate", "enable.yml") if "rescue" in t)["rescue"]
    assert rescue[0]["ansible.builtin.lineinfile"]["state"] == "absent"
    assert rescue[1]["ansible.builtin.file"] == {
        "path": "/etc/ssh/sshd_config.d/05-fundament-mfa.conf", "state": "absent"}
    assert rescue[2]["ansible.builtin.file"] == {
        "path": "/etc/ssh/sshd_config.d/05-fundament-mfa.conf.pending", "state": "absent"}
    message = rescue[3]["ansible.builtin.fail"]["msg"]
    assert "before OpenSSH 8.9" in message and "Match" in message and "Include" in message
    assert "removed 05-fundament-mfa.conf" in message
    drop_in = next(t for t in _flat(_tasks("login_gate", "enable.yml"))
                   if "ansible.builtin.template" in t
                   and t["ansible.builtin.template"]["src"] == "05-fundament-mfa.conf.j2")
    assert drop_in["ansible.builtin.template"]["dest"] == _yaml(
        _role("login_gate") / "vars" / "main.yml")["login_gate_staged"]
    assert "notify" not in drop_in


def test_the_client_effective_check_wants_no_keys_command_for_root_alone():
    """Decision 58 ruling 5 as reviewed: root never waits on SSSD; a directory login takes
    its keys from SSSD."""
    def check(outputs):
        return _evaluate("identity_client", "main.yml",
                         "Refuse an sshd that asks SSSD for root's keys, or not for a login's",
                         {"identity_client_effective": {"results": [
                             {"item": [u, a], "stdout": o} for u, o in outputs.items()
                             for a in ADDRESSES]}})

    keys = f"authorizedkeyscommand {SSS}\n"
    none = "authorizedkeyscommand none\n"
    assert check({"root": none, "fundament-probe": keys})
    assert not check({"root": keys, "fundament-probe": keys})
    assert not check({"root": none, "fundament-probe": none})


def test_the_join_failure_stops_the_role_with_the_modules_message():
    msg = "ipa_join: ipa-client-install exited 1: re-arm"
    assert not _evaluate("identity_client", "main.yml", "Stop at a failed join",
                         {"identity_client_join": {"msg": msg, "failed": False}})
    assert _evaluate("identity_client", "main.yml", "Stop at a failed join",
                     {"identity_client_join": {"changed": True, "argv": []}})


# -- the modules -----------------------------------------------------------------------

P = {"realm": "EXAMPLE.ORG", "domain": "example.org", "fqdn": "desk1.office.example.org",
     "servers": ["dir1.office.example.org", "dir2.office.example.org"], "host": "desk1",
     "password": "Correct-Horse-1", "ca_cert_file": "/etc/fundament/realm-ca.pem"}


def test_the_join_argv_is_exact_and_the_password_appears_once_after_its_flag():
    ipa = _module("ipa_join")
    argv = ipa.join_argv(P)
    assert argv == ["/usr/sbin/ipa-client-install", "--unattended", "--no-ntp", "--realm",
                    "EXAMPLE.ORG", "--domain", "example.org", "--server",
                    "dir1.office.example.org", "--server", "dir2.office.example.org",
                    "--ca-cert-file", "/etc/fundament/realm-ca.pem", "--password",
                    "Correct-Horse-1"]
    assert argv.count("Correct-Horse-1") == 1 and argv[-2] == "--password"


def _join(rcs, exists=False, check_mode=False):
    ipa = _module("ipa_join")
    calls = []

    def run(argv):
        calls.append(argv)
        rc = rcs[len(calls) - 1]
        return rc, "", "line 1\nERROR Password incorrect: Correct-Horse-1\n" if rc else ""

    return ipa.join(P, run, exists=lambda p: exists, check_mode=check_mode), calls


def test_a_join_succeeds_only_with_a_ticket_from_the_new_keytab():
    got, calls = _join([0, 0])
    assert got == {"changed": True, "argv": got["argv"]}
    assert calls[1] == ["/usr/bin/kinit", "-k", "-t", "/etc/krb5.keytab", "-c",
                        "MEMORY:fundament-join", "host/desk1.office.example.org@EXAMPLE.ORG"]
    got, calls = _join([0, 1])
    assert got["failed"] and "no ticket for host/desk1.office.example.org@EXAMPLE.ORG" in got["msg"]
    assert len(calls) == 2


@pytest.mark.parametrize("rc", [1, 2, 3])
def test_a_failed_join_runs_once_and_names_the_re_arm(rc):
    """A raced or consumed password is just another installer failure: never retried."""
    got, calls = _join([rc])
    assert len(calls) == 1 and got["failed"]
    for words in ("armed with this host's join password", "consumed", "does not retry",
                  "Re-arm the entry on the directory", "ipa host-mod desk1.office.example.org",
                  "fundament secret get host/desk1/join-password --to-file",
                  "ipa host-disable desk1.office.example.org", "/var/log/ipaclient-install.log"):
        assert words in got["msg"], words
    assert "Correct-Horse-1" not in got["argv"]


def test_the_join_refuses_a_configured_host_and_runs_nothing_in_check_mode():
    got, calls = _join([0, 0], exists=True)
    assert got["failed"] and "/etc/ipa/default.conf exists" in got["msg"] and calls == []
    got, calls = _join([0, 0], check_mode=True)
    assert got["changed"] and calls == []


@pytest.mark.parametrize("key, value", [("realm", "example.org"), ("domain", "-x.org"),
                                        ("servers", []), ("servers", ["--force-join"]),
                                        ("host", "../x"), ("password", "a\nb"),
                                        ("ca_cert_file", "/etc/../x")])
def test_the_join_refuses_bad_parameters_before_running(key, value):
    ipa = _module("ipa_join")
    got = ipa.join({**P, key: value}, lambda argv: (_ for _ in ()).throw(AssertionError))
    assert got["failed"] and got["argv"] == []


def test_the_module_masks_the_password_as_ansible_runs_it(tmp_path):
    """No_log at the module: the password never reaches what the module returns, the
    installer's own output repeating it included."""
    import subprocess
    import sys

    stub = tmp_path / "installer"
    stub.write_text("#!/bin/sh\necho \"ERROR $*\" >&2\nexit 1\n")
    stub.chmod(0o755)
    args = tmp_path / "args.json"
    args.write_text(json.dumps({"ANSIBLE_MODULE_ARGS": P}))
    code = ("import sys; from ansible_collections.fundament.core.plugins.modules import ipa_join "
            f"as m; m.INSTALLER = {str(stub)!r}; m.CONFIG = {str(tmp_path / 'none')!r}; "
            "m.main()")
    done = subprocess.run([sys.executable, "-c", code, str(args)], capture_output=True,
                          text=True, env={**os.environ,
                                          "PYTHONPATH": str(ROOT / "collections")},
                          check=False)
    out = json.loads(done.stdout)
    assert out["failed"] and "Correct-Horse-1" not in done.stdout
    assert "armed with this host's join password" in out["msg"]


def test_the_join_module_and_the_role_guard_share_the_patterns():
    ipa = _module("ipa_join")
    role = _yaml(_role("identity_client") / "vars" / "main.yml")
    assert ipa.REALM.pattern == role["identity_client_realm_pattern"][1:-2].replace("[.]", r"\.")
    assert ipa.DOTTED.pattern == role["identity_client_dotted"][1:-2].replace("[.]", r"\.")


# krb5_keytab ----------------------------------------------------------------------------

def _entry(principal: str, realm: str = "EXAMPLE.ORG", kvno: int = 2) -> bytes:
    import struct

    def counted(s: str) -> bytes:
        return struct.pack(">H", len(s)) + s.encode()

    parts = principal.split("/")
    body = struct.pack(">H", len(parts)) + counted(realm) + b"".join(counted(p) for p in parts)
    body += struct.pack(">IIB", 1, 1_800_000_000, kvno)
    body += struct.pack(">H", 18) + struct.pack(">H", 32) + b"\x11" * 32
    body += struct.pack(">I", kvno)
    return struct.pack(">i", len(body)) + body


def _keytab(*entries: bytes) -> bytes:
    return b"\x05\x02" + b"".join(entries)


def test_the_keytab_reader_names_the_host_principal(tmp_path):
    kt = _module("krb5_keytab")
    path = tmp_path / "krb5.keytab"
    path.write_bytes(_keytab(_entry("host/desk1.office.example.org"),
                             _entry("host/desk1.office.example.org", kvno=3),
                             _entry("nfs/desk1.office.example.org")))
    got = kt.inspect(str(path))
    assert got == {"exists": True,
                   "principals": ["host/desk1.office.example.org@EXAMPLE.ORG",
                                  "nfs/desk1.office.example.org@EXAMPLE.ORG"],
                   "host_principals": ["host/desk1.office.example.org@EXAMPLE.ORG"]}
    assert kt.inspect(str(tmp_path / "missing")) == {"exists": False, "principals": [],
                                                      "host_principals": []}


def test_the_keytab_reader_skips_holes_and_names_another_host(tmp_path):
    import struct

    kt = _module("krb5_keytab")
    hole = struct.pack(">i", -40) + b"\x00" * 40
    path = tmp_path / "krb5.keytab"
    path.write_bytes(_keytab(hole, _entry("host/old.example.org"),
                             _entry("host/desk1.office.example.org")))
    assert kt.inspect(str(path))["host_principals"] == [
        "host/old.example.org@EXAMPLE.ORG", "host/desk1.office.example.org@EXAMPLE.ORG"]


@pytest.mark.parametrize("data, problem", [
    (b"\x05\x01", "not a version 0x0502"),
    (_keytab(_entry("host/a.example.org"))[:-10], "truncated"),
    (b"\x05\x02" + b"\x00\x00\x00\x30" + b"\x00" * 4, "truncated"),
])
def test_a_malformed_keytab_fails_with_the_offset(tmp_path, data, problem):
    kt = _module("krb5_keytab")
    path = tmp_path / "krb5.keytab"
    path.write_bytes(data)
    with pytest.raises(kt.KeytabError, match=problem):
        kt.inspect(str(path))


def test_the_keytab_reader_follows_no_link_and_reads_no_giant(tmp_path):
    kt = _module("krb5_keytab")
    target = tmp_path / "real"
    target.write_bytes(_keytab(_entry("host/a.example.org")))
    (tmp_path / "link").symlink_to(target)
    with pytest.raises(kt.KeytabError, match="link"):
        kt.inspect(str(tmp_path / "link"))
    with open(tmp_path / "big", "wb") as handle:
        handle.truncate(kt.MAX_SIZE + 1)
    with pytest.raises(kt.KeytabError, match="larger"):
        kt.inspect(str(tmp_path / "big"))
    with pytest.raises(kt.KeytabError, match="regular"):
        kt.inspect(str(tmp_path))


# krb5_ccache_guard ----------------------------------------------------------------------

OURS = "[libdefaults]\n    default_ccache_name = FILE:/tmp/krb5cc_%{uid}\n"


def _tree(tmp_path, main: str = "includedir {d}/\n[libdefaults]\n    default_realm = X\n",
          files: dict | None = None):
    d = tmp_path / "krb5.conf.d"
    d.mkdir()
    (tmp_path / "krb5.conf").write_text(main.format(d=d))
    for name, text in {"10-ccache-path": OURS, **(files or {})}.items():
        (d / name).write_text(text)
    return str(tmp_path / "krb5.conf"), str(d / "10-ccache-path")


def test_the_guard_is_clean_with_our_drop_in_alone_and_a_dpkg_dist_beside_it(tmp_path):
    guard = _module("krb5_ccache_guard")
    config, ours = _tree(tmp_path, files={
        "kcm_default_ccache": "# neutralised\n",
        "10-ccache-path.dpkg-dist": "[libdefaults]\n default_ccache_name = KCM:\n",
        ".hidden.conf": "[libdefaults]\n default_ccache_name = KCM:\n",
        "20-renew-lifetime": "[libdefaults]\n    renew_lifetime = 604800\n"})
    assert guard.guard(config, ours)["state"] == "clean"


@pytest.mark.parametrize("files, main", [
    ({"kcm_default_ccache": "[libdefaults]\n default_ccache_name = KCM:\n"}, None),
    ({"99-site.conf": "[libdefaults]\n  default_ccache_name *= KEYRING:x\n"}, None),
    ({}, "includedir {d}/\n[libdefaults]\n default_ccache_name = KEYRING:persistent:%{{uid}}\n"),
])
def test_a_second_setter_is_a_rival(tmp_path, files, main):
    guard = _module("krb5_ccache_guard")
    config, ours = _tree(tmp_path, *([main] if main else []), files=files)
    got = guard.guard(config, ours)
    assert got["state"] == "rival" and ours in got["setters"] and len(got["setters"]) == 2


def test_an_included_file_counts_and_ours_missing_fails(tmp_path):
    guard = _module("krb5_ccache_guard")
    extra = tmp_path / "extra.conf"
    extra.write_text("[libdefaults]\n default_ccache_name = DIR:/x\n")
    config, ours = _tree(tmp_path, main=f"include {extra}\nincludedir {{d}}/\n")
    assert guard.guard(config, ours)["state"] == "rival"
    (tmp_path / "b").mkdir()
    config2, ours2 = _tree(tmp_path / "b", files={"10-ccache-path": "[libdefaults]\n"})
    assert guard.guard(config2, ours2)["state"] == "missing"


def test_a_link_or_an_unreadable_tree_is_unchecked_not_clean(tmp_path):
    guard = _module("krb5_ccache_guard")
    config, ours = _tree(tmp_path)
    (Path(ours).parent / "50-link").symlink_to(tmp_path / "krb5.conf")
    got = guard.guard(config, ours)
    assert got["state"] == "unchecked" and "link" in got["msg"]
    assert guard.guard(str(tmp_path / "nope.conf"), ours)["state"] == "unchecked"


# ca_anchors -----------------------------------------------------------------------------

def test_the_anchors_are_one_certificate_per_file_and_shrink(tmp_path):
    anchors = _module("ca_anchors")
    site = load_site(SITES / "example")
    cert = site.realm_ca[0]
    (tmp_path / "fundament-realm-ca-3.crt").write_text("old\n")
    (tmp_path / "other-1.crt").write_text("keep\n")
    writes, removals, kept = anchors.plan(str(tmp_path), "fundament-realm-ca", [cert, cert[::-1]])
    assert sorted(writes) == [str(tmp_path / "fundament-realm-ca-1.crt"),
                              str(tmp_path / "fundament-realm-ca-2.crt")]
    assert removals == [str(tmp_path / "fundament-realm-ca-3.crt")]
    text = writes[str(tmp_path / "fundament-realm-ca-1.crt")]
    assert text == (SITES / "example" / "public" / "realm-ca.pem").read_text()
    assert anchors.check("fundament-realm-ca", [cert]) == []
    assert anchors.check("Bad Name", ["x y"]) != []


def test_the_anchors_refuse_a_link(tmp_path):
    anchors = _module("ca_anchors")
    (tmp_path / "fundament-realm-ca-1.crt").symlink_to(tmp_path / "x")
    with pytest.raises(ValueError, match="link"):
        anchors.plan(str(tmp_path), "fundament-realm-ca", ["QUJD"])
    with pytest.raises(ValueError, match="link"):
        (tmp_path / "d").symlink_to(tmp_path)
        anchors.plan(str(tmp_path / "d"), "fundament-realm-ca", ["QUJD"])


# -- live --------------------------------------------------------------------------------

def test_the_converge_playbook_and_the_four_roles_pass_the_syntax_check(tmp_path, can_bind):
    """Live: ansible-playbook itself. Joins the runner's skipped tests."""
    import subprocess
    import sys

    if not can_bind:
        pytest.skip("ansible-playbook's RPC manager binds a local port, which this sandbox "
                    "refuses (can_bind); run unsandboxed: make test")
    play = tmp_path / "roles.yml"
    play.write_text(yaml.safe_dump([{"hosts": "all", "gather_facts": False,
                                     "roles": [f"fundament.core.{r}" for r in ROLES]}]))
    env = {**os.environ, "ANSIBLE_COLLECTIONS_PATH": str(ROOT / "collections")}
    playbook = Path(sys.executable).parent / "ansible-playbook"
    for target in (COLLECTION / "playbooks" / "converge.yml", play):
        done = subprocess.run([str(playbook), "--syntax-check", "-i", "localhost,", str(target)],
                              capture_output=True, text=True, env=env, cwd=ROOT, check=False)
        assert done.returncode == 0, done.stdout + done.stderr


# -- review fixes (findings 2, 3, 4, 9, 10) -----------------------------------------------

def _when(role, file, name, variables) -> bool:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role(role) / "tasks" / file),
                                        trusted_as_template=True)
    task = next(t for t in _flat(tasks) if t["name"] == name)
    templar = Templar(loader=DataLoader(), variables={
        **(_yaml(_role(role) / "vars" / "main.yml") or {}), **variables,
        "ansible_facts": variables.get("ansible_facts", FACTS["Debian"])})
    when = task.get("when", [])
    return all(templar.evaluate_conditional(c) for c in (when if isinstance(when, list)
                                                         else [when]))


CHANGED, SAME = {"changed": True}, {"changed": False}


@pytest.mark.parametrize("dropin, pam, reload", [
    (CHANGED, CHANGED, True),  # a first run
    (SAME, CHANGED, True),  # a second run after one that wrote 05- and stopped
    (CHANGED, SAME, True),  # the drop-in changed under a gate already in place
    (SAME, SAME, False),  # a converged host: run two changes nothing
])
def test_sshd_reloads_before_the_pam_line_whenever_the_line_is_still_to_come(dropin, pam,
                                                                             reload):
    variables = {"login_gate_dropin_written": dropin, "login_gate_pam_probe": pam,
                 "login_gate_reload_pending": {"stat": {"exists": False}}}
    for name in ("Test the sshd configuration before the reload",
                 "Reload sshd with the checked drop-in"):
        assert _when("login_gate", "enable.yml", name, variables) is reload, name


def test_the_pam_probe_asks_with_the_lines_own_arguments_in_check_mode():
    tasks = _flat(_tasks("login_gate", "enable.yml"))
    names = [t["name"] for t in tasks]
    probe = tasks[names.index("Look whether the gate's PAM line is in place")]
    line = tasks[names.index("Put the gate before the password in sshd's PAM stack")]
    assert probe["check_mode"] is True and probe["register"] == "login_gate_pam_probe"
    assert probe["ansible.builtin.lineinfile"] == line["ansible.builtin.lineinfile"]
    assert names.index("Refuse an sshd that does not apply the drop-in as written") \
        < names.index(probe["name"]) < names.index("Reload sshd with the checked drop-in")


def test_sssd_restarts_only_on_a_checked_drop_in():
    tasks = _flat(_tasks("identity_client"))
    names = [t["name"] for t in tasks]
    write = tasks[names.index("Write the SSSD tuning drop-in")]
    assert "notify" not in write
    assert not any("restart sssd" in str(t.get("notify", "")) for t in tasks)
    restart = tasks[names.index("Restart SSSD on the checked configuration")]
    assert restart["ansible.builtin.systemd_service"] == {"name": "sssd.service",
                                                          "state": "restarted"}
    assert names.index("Check SSSD's configuration after the drop-in changed") \
        < names.index("Remove the services line from sssd.conf") < names.index(restart["name"])
    block = next(t for t in _tasks("identity_client")
                 if t["name"] == "Write and check the SSSD tuning drop-in")
    assert block["rescue"][0]["ansible.builtin.file"] == {
        "path": "/etc/sssd/conf.d/50-fundament.conf", "state": "absent"}
    assert "ansible.builtin.fail" in block["rescue"][-1]


def test_the_krb5_drop_in_directory_exists_before_the_drop_ins():
    tasks = _flat(_tasks("identity_client"))
    names = [t["name"] for t in tasks]
    create = tasks[names.index("Create the krb5 drop-in directory")]
    assert create["ansible.builtin.file"] == {"path": "/etc/krb5.conf.d", "state": "directory",
                                              "owner": "root", "group": "root", "mode": "0755"}
    first = min(i for i, t in enumerate(tasks)
                if str(t.get("ansible.builtin.copy", t.get("ansible.builtin.template", {}))
                       .get("dest", "")).startswith("/etc/krb5.conf.d/"))
    assert names.index(create["name"]) < first


def test_a_rebuild_an_interrupted_run_left_is_done_by_the_next():
    """Review finding 4: the anchors were written, the run stopped before the rebuild; the
    marker the module left makes the next run, which writes nothing, rebuild and restart."""
    later = {"ca_trust_written": SAME, "ca_trust_pending": {"stat": {"exists": True}}}
    converged = {"ca_trust_written": SAME, "ca_trust_pending": {"stat": {"exists": False}}}
    for name in ("Rebuild the system store from scratch", "Read the host's units",
                 "Restart the units that read the store", "Clear the pending rebuild"):
        assert _when("ca_trust", "main.yml", name, later), name
        assert not _when("ca_trust", "main.yml", name, converged), name
    names = _names("ca_trust")
    assert names[-1] == "Clear the pending rebuild"
    write = next(t for t in _tasks("ca_trust") if "fundament.core.ca_anchors" in t)
    assert write["fundament.core.ca_anchors"]["pending"] == "/var/lib/fundament/ca-trust.pending"


def test_the_anchors_module_marks_before_it_writes(tmp_path):
    anchors = _module("ca_anchors")
    anchors.mark(str(tmp_path / "pending"))
    assert (tmp_path / "pending").is_file()
    (tmp_path / "link").symlink_to(tmp_path / "target")
    with pytest.raises(OSError):
        anchors.mark(str(tmp_path / "link"))
    source = (COLLECTION / "plugins" / "modules" / "ca_anchors.py").read_text()
    body = source.split("def main():")[1]
    assert body.index("mark(p[\"pending\"])") < body.index("_write(")


def test_ca_trust_on_redhat_facts():
    """Review finding 10: the guard passes, the RedHat anchor directory is chosen, and the
    rebuild is update-ca-trust extract, never update-ca-certificates."""
    site = load_site(SITES / "example")
    hv = {"ca_trust_certificates": list(site.realm_ca),
          "ca_trust_restart_units": ["fundament-idp.service"]}
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar

    tasks = DataLoader().load_from_file(str(_role("ca_trust") / "tasks" / "main.yml"),
                                        trusted_as_template=True)
    guard = next(t for t in tasks if t["name"] == GUARD)
    variables = {**(_yaml(_role("ca_trust") / "vars" / "main.yml")), **hv,
                 "ansible_facts": FACTS["RedHat"]}
    templar = Templar(loader=DataLoader(), variables=variables)
    assert all(templar.evaluate_conditional(c) for c in guard["ansible.builtin.assert"]["that"])
    write = next(t for t in tasks if "fundament.core.ca_anchors" in t)
    assert templar.template(write["fundament.core.ca_anchors"]["directory"]) == \
        "/etc/pki/ca-trust/source/anchors"
    changed = {"ca_trust_written": CHANGED, "ca_trust_pending": {"stat": {"exists": False}},
               "ansible_facts": FACTS["RedHat"]}
    assert _when("ca_trust", "main.yml", "Rebuild the system store", changed)
    assert not _when("ca_trust", "main.yml", "Rebuild the system store from scratch", changed)
    rebuild = next(t for t in tasks if t["name"] == "Rebuild the system store")
    assert rebuild["ansible.builtin.command"]["argv"] == ["update-ca-trust", "extract"]
    variables["ansible_facts"] = {**FACTS["RedHat"], "os_family": "Suse"}
    templar = Templar(loader=DataLoader(), variables=variables)
    assert not all(templar.evaluate_conditional(c)
                   for c in guard["ansible.builtin.assert"]["that"])


# -- the pending reload (a 05- change interrupted before its reload) ---------------------

PENDING = "/var/lib/fundament/login-gate.reload-pending"


def test_a_05_change_interrupted_before_its_reload_is_reloaded_by_the_next_run():
    """Run one changes 05- (a newly exempt account) under a gate already in place and stops
    before the reload: the marker went down before the write. Run two writes nothing and
    finds the line in place, and still tests, reloads and then clears the marker."""
    tasks = _flat(_tasks("login_gate", "enable.yml"))
    names = [t["name"] for t in tasks]
    mark = names.index("Mark a reload pending before the drop-in changes")
    write = names.index("Put the checked drop-in in place")
    probe = names.index("Look whether the checked drop-in would change the live one")
    assert names.index("Refuse an sshd that does not apply the drop-in as written") \
        < probe < mark < write
    assert _when("login_gate", "enable.yml", names[mark],
                 {"login_gate_dropin_probe": CHANGED})
    assert not _when("login_gate", "enable.yml", names[mark], {"login_gate_dropin_probe": SAME})
    second = {"login_gate_dropin_written": SAME, "login_gate_pam_probe": SAME,
              "login_gate_reload_pending": {"stat": {"exists": True}}}
    converged = {**second, "login_gate_reload_pending": {"stat": {"exists": False}}}
    for name in ("Test the sshd configuration before the reload",
                 "Reload sshd with the checked drop-in", "Clear the pending reload"):
        assert _when("login_gate", "enable.yml", name, second), name
        assert not _when("login_gate", "enable.yml", name, converged), name
    assert names.index("Reload sshd with the checked drop-in") \
        < names.index("Clear the pending reload") \
        < names.index("Put the gate before the password in sshd's PAM stack")
    marker = tasks[mark]["ansible.builtin.file"]
    assert marker["path"] == PENDING and marker["state"] == "touch"
    assert marker["modification_time"] == marker["access_time"] == "preserve"
    assert tasks[probe]["ansible.builtin.copy"] == tasks[write]["ansible.builtin.copy"]
    assert tasks[probe]["check_mode"] is True


def test_the_way_out_marks_before_it_removes_and_reloads_on_the_marker():
    tasks = _flat(_tasks("login_gate", "disable.yml"))
    names = [t["name"] for t in tasks]
    assert names[0] == "Take the gate out of sshd's PAM stack"
    assert names.index("Mark a reload pending before the drop-in leaves") \
        < names.index("Remove the second-factor drop-in") \
        < names.index("Reload sshd without the drop-in") < names.index("Clear the pending reload")
    later = {"login_gate_dropin_removed": SAME,
             "login_gate_reload_pending": {"stat": {"exists": True}}}
    assert _when("login_gate", "disable.yml", "Reload sshd without the drop-in", later)
    assert not _when("login_gate", "disable.yml", "Reload sshd without the drop-in",
                     {**later, "login_gate_reload_pending": {"stat": {"exists": False}}})


def test_the_sssd_drop_in_directory_is_asserted_never_created():
    tasks = _flat(_tasks("identity_client"))
    names = [t["name"] for t in tasks]
    assert not any(t.get("ansible.builtin.file", {}).get("path") == "/etc/sssd/conf.d"
                   for t in tasks)
    assert names.index("Refuse a host without SSSD's drop-in directory") \
        < names.index("Write the SSSD tuning drop-in")
    message = tasks[names.index("Refuse a host without SSSD's drop-in directory")][
        "ansible.builtin.assert"]["fail_msg"]
    assert "/etc/sssd/conf.d" in message
