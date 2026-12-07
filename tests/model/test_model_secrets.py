"""The store binding in site.yml and the model's site view for the secret store."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from site_role_secrets import samba_role

from fundament_model import ModelError, rendered_flows
from fundament_secrets import load_view
from fundament_secrets.routes import Route, StoreConfig

# Every ref the example site derives, by the entity that derives it.
EXAMPLE_REFS = {
    # command accounts, identity accounts
    "account/access-exporter/password", "account/svc-reports/password",
    "host/dir1/ssh-host-key", "site/certificate/signer",
    "account/anchor-sync/ssh-key", "account/cert-push/ssh-key", "account/svc-bind/password",
    "account/svc-desktops/keytab", "account/wiki-mirror/ssh-key", "account/wiki-bind/password",
    # host keys of managed hosts and the play target, wireguard interfaces, pools, volumes
    *(f"host/{h}/ssh-host-key" for h in ("anchor1", "desk1", "hv1", "jump", "old1", "robot1",
                                         "spoke1", "store")),
    "host/anchor1/wireguard-wgn", "host/fw/wireguard-wg0", "host/spoke1/wireguard-wg0",
    "host/spoke1/wireguard-wgb", "host/hv1/zfs-key-tank", "host/spoke1/luks-data",
    "service/wiki/admin-password",
    "site/backup/offsite/key", "site/backup/offsite/password", "site/disk-passphrase",
    # providers, cloud accounts, the estate
    "site/provider/dns-host/token", "site/provider/webspace/deploy-key",
    *(f"site/provider/cloudy/{a}/token" for a in ("bake", "booking", "svc")),
    "site/estate/lab/node-key", "site/estate/lab/notifier",
    # revision 3 fixes: diag agent, appliance, BMC, directory, alerting, install,
    # the controller's automation key, the offsite quota probe
    "account/diag-agent/ssh-key",
    # the scanner's inventory pull
    "account/inventory-pull/ssh-key",
    # the class workstation's MOK pair and enrolment password
    "host/desk1/dkms-mok-key", "host/desk1/dkms-mok-cert", "host/desk1/mok-enroll-password",
    # The realm members' join passwords.
    *(f"host/{h}/join-password" for h in ("desk1", "jump", "store")), "host/fw/api-key",
    "host/fw/api-secret", "host/fw/config-snapshot", "host/fw/firmware-subscription",
    "host/fw/root-password", "host/hv1/bmc-login", "service/directory/admin-password",
    "service/directory/directory-manager-password",
    "site/alerting/ops/bot", "site/automation-key",
    "site/bmc/factory", "host/hv1/bmc-admin-password",
    "service/netboot/install-passphrase", "service/netboot/install-root-hash",
    # the site's own CA, which every site has
    "site/ca/x509", "site/ca/ssh",
    # the IdP: its own slots, its bind account, every confidential client's secret
    *(f"service/login/{k}" for k in ("db-password", "admin-password", "bootstrap-password")),
    "account/idp-bind/password", "service/handbook/oidc-client-secret",
    "service/handbook/cookie-secret", "service/issuer/dns-env",
    "service/wiki/oidc-client-secret", "site/portal/guest/oidc-client-secret",
    "site/relying-party/partner/client-secret",
    "service/seats/secret-key", "service/seats/oidc-client-secret",
    # a directory site's persons; alice's profile switches the automation key on; bob
    # has left: no generate slot, his certificate stays
    *(f"person/alice/{k}" for k in ("initial-password", "bundle-salt", "certificate")),
    "person/bob/certificate",
    "person/alice/automation-key", "person/alice/automation-key-previous",
}


def test_a_site_without_a_store(site):
    assert site.info.secrets is None


def test_the_binding_with_routes(copy):
    copy.append("site.yml", "secrets: {type: git-crypt, routes: {site/licences: keychain}}\n")
    assert copy.load().info.secrets == StoreConfig("git-crypt",
                                                   (Route("site/licences", "keychain"),))


@pytest.mark.parametrize("text, problem", [
    ("secrets: git-crypt\n", "secrets is a mapping {type, routes?}"),
    ("secrets: {type: Git}\n", "secrets.type 'Git' is not a provider type name"),
    ("secrets: {type: git-crypt, routes: {hostz: keychain}}\n", "namespace 'hostz'"),
    ("secrets: {type: git-crypt, vault: x}\n", "secrets: unknown key(s) vault"),
])
def test_bad_bindings_are_model_problems(copy, text, problem):
    copy.append("site.yml", text)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_the_registered_site_view(copy):
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(copy.root)
    assert view.name == "example" and view.site_dir == copy.root
    assert view.config == StoreConfig("git-crypt")
    assert set(view.entities) == {"host", "service", "account", "person"}
    assert all(names is not None for names in view.entities.values())
    assert view.entities["account"] == {"svc-bind", "svc-desktops", "demo", "wiki-mirror",
                                        "cert-push", "diag-agent", "anchor-sync", "wiki-bind",
                                        "idp-bind", "access-exporter", "svc-reports",
                                        "inventory-pull"}
    assert view.entities["person"] == {"alice", "bob"}
    refs = {d.ref: d.slot for d in view.slots}
    assert set(refs) == EXAMPLE_REFS
    # The laptop's per-host slot points at the fleet-wide one (shared_slots).
    assert view.shared == {"host/desk1/disk-passphrase": "site/disk-passphrase"}
    assert (refs["host/hv1/zfs-key-tank"].generator,
            dict(refs["host/hv1/zfs-key-tank"].params)) == ("token", {"encoding": "hex"})
    assert refs["site/disk-passphrase"].generator == "password"


def test_slots_follow_the_backend_and_the_active_entries(second):
    from fundament_model.secret_slots import derive

    slots, shared, problems = derive(second)
    refs = {d.ref for d in slots}
    # One login password per local person whose login takes one; its crypt hash derives at
    # converge. The SMB passdb's password is the service's own slot per person.
    assert {r for r in refs if r.startswith("person/")} == {
        "person/carol/password", "person/dave/password",
        "person/carol/smb-password/smbfiles", "person/dave/smb-password/smbfiles"}
    assert not any(r.startswith("host/hv1/zfs-key") for r in refs)  # key: none
    assert shared == {} and problems == []


def test_an_entity_pointer_wins_over_shared_slots(copy):
    # The wiki's admin password has the laptop passphrase's shape: equal but for the key.
    copy.append("hosts/desk1.yml", "secrets: {disk-passphrase: service/wiki/admin-password}\n")
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(copy.root)
    assert view.shared["host/desk1/disk-passphrase"] == "service/wiki/admin-password"


DESK1 = "host/desk1/disk-passphrase (class laptop) and its owner"


@pytest.mark.parametrize("owner, problem", [
    ("site/backup/offsite/key", f"{DESK1} site/backup/offsite/key (repository offsite) derive "
                                "differently: kind 'text' and 'blob'"),
    ("site/nothing/here", "site/nothing/here is no slot the site derives"),
    ("host/ghost/x", "host/ghost/x: host 'ghost' is not in the model"),
    ("host/desk1/disk-passphrase", "host/desk1/disk-passphrase is the pointer itself"),
])
def test_an_entity_pointer_is_checked(copy, owner, problem):
    copy.append("hosts/desk1.yml", f"secrets: {{disk-passphrase: {owner}}}\n")
    with pytest.raises(ModelError, match=re.escape(f"host/desk1: secrets disk-passphrase: "
                                                   f"{problem}")):
        copy.load()


@pytest.mark.parametrize("owner, problem", [
    ("host/desk1/disk-passphrase", "host/desk1/disk-passphrase is the pointer itself"),
    ("host/nosuch/disk-passphrase", "host/nosuch/disk-passphrase: host 'nosuch' is not in "
                                    "the model"),
    ("site/backup/offsite/key", f"{DESK1} site/backup/offsite/key (repository offsite) derive "
                                "differently: kind 'text' and 'blob'"),
    # Same kind, other purpose: the restic repository password is no disk passphrase.
    ("site/backup/offsite/password", f"{DESK1} site/backup/offsite/password (repository "
                                     "offsite) derive differently: params {} and "
                                     "{'length': 48}"),
])
def test_a_shared_slots_owner_is_checked(copy, owner, problem):
    copy.replace("site.yml", "shared_slots: {disk-passphrase: site/disk-passphrase}",
                 f"shared_slots: {{disk-passphrase: {owner}}}")
    with pytest.raises(ModelError, match=re.escape(f"site.yml shared_slots disk-passphrase: "
                                                   f"{problem}")):
        copy.load()


@pytest.mark.parametrize("rel, text, problem", [
    ("site.yml", "", "site.yml shared_slots"),
    ("hosts/hv1.yml", "secrets: {root-password: site/root}\n",
     "host/hv1: secrets root-password: no slot of the entity has that key"),
    ("hosts/hv1.yml", "secrets: {zfs-key-tank: Site/X}\n", "secrets zfs-key-tank: ref"),
])
def test_bad_pointers(copy, rel, text, problem):
    if rel == "site.yml":
        copy.replace("site.yml", "shared_slots: {disk-passphrase:", "shared_slots: {root-key:")
        problem = "site.yml shared_slots root-key: no catalogue entry declares a slot"
    else:
        copy.append(rel, text)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_the_store_checks_the_fixture_site(copy):
    """The view through the store's own check, over an in-memory provider."""
    from secret_fakes import MemoryProvider

    from fundament_secrets import Store

    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(copy.root)
    provider = MemoryProvider(type_="git-crypt")
    store = Store(view, {"git-crypt": provider})
    store.init("site/disk-passphrase")  # the slot names its generator
    provider.data["host/ghost/zfs-key-tank"] = b"00"
    provider.data["host/hv1/old-key"] = b"00"
    findings = {(f.ref, f.problem) for f in store.check()}
    assert ("site/provider/dns-host/token", "required (stop) and missing") in findings
    assert ("host/ghost/zfs-key-tank",
            "host/ghost/zfs-key-tank: host 'ghost' is not in the model") in findings
    assert ("host/hv1/old-key", "orphan: no slot derives it") in findings
    assert not any(ref == "site/disk-passphrase" for ref, _ in findings)
    assert not any("not modelled yet" in problem for _, problem in findings)
    gate = store.gate()
    assert "site/provider/dns-host/token" in gate.missing


def test_external_issuer_missing_client_id_stops_the_converge(copy_hosted):
    """Under an external issuer a gate's client id is a stop slot of the store: the gate names
    a missing id as it names a missing secret, and nothing is changed."""
    from secret_fakes import MemoryProvider

    from fundament_secrets import Store

    copy_hosted.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(copy_hosted.root)
    provider = MemoryProvider(type_="git-crypt")
    store = Store(view, {"git-crypt": provider})
    for d in view.slots:
        if d.slot.required:
            provider.data[d.ref] = b"x"
    assert "service/chat/oidc-client-id" in provider.data and store.gate().missing == []
    del provider.data["service/chat/oidc-client-id"]
    before = dict(provider.data)
    assert store.gate().missing == ["service/chat/oidc-client-id"]
    assert provider.data == before


@pytest.mark.parametrize("spec, problem", [
    ("{kind: service, auth: [password], shell: /bin/bash}",
     "account x-acct: a service account has no slot for auth password (slots.yml account "
     "service: keytab)"),
    ("{kind: bind, auth: [password, keytab], rbac_role: read-only}",
     "account x-acct: a bind account has no slot for auth keytab (slots.yml account bind: "
     "password)"),
])
def test_an_account_auth_without_a_slot_row_is_refused(copy, spec, problem):
    """The store refuses every put for a credential no slot derives: refuse it at load."""
    copy.replace("identity.yml", "accounts:\n", f"accounts:\n  x-acct: {spec}\n")
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_the_diag_agent_lands_on_every_managed_host_with_sshd(site):
    """The diag agent's key is the command account's slot; its callers are the segment
    policy.yml command_callers names; the kit program is named, never a path."""
    from fundament_model import command_accounts
    from fundament_model.secret_slots import derive

    for host in ("anchor1", "desk1", "dir1", "hv1", "jump", "spoke1", "store"):
        (acct,) = [a for a in command_accounts(site, host) if a.name == "diag-agent"]
        assert acct.command == "/usr/local/sbin/diag-dispatch agent" and acct.expiry_days == 365
    slot = next(d.slot for d in derive(site)[0] if d.ref == "account/diag-agent/ssh-key")
    assert (slot.kind, slot.gate, slot.generator) == ("blob", "generate", "ssh-key")
    # jump's is covered by the declared admin-bastion and dropped.
    assert {f.name for f in rendered_flows(site)
            if f.name.startswith("command-diag-agent-")} == {
        "command-diag-agent-anchor1", "command-diag-agent-desk1", "command-diag-agent-dir1",
        "command-diag-agent-hv1",
        "command-diag-agent-spoke1",
        "command-diag-agent-store"}


@pytest.mark.parametrize("callers, problem", [
    ("  diag-agent: visitors\n",
     "policy.yml command_callers diag-agent: 192.0.2.128/26 lies outside admin-sources"),
    ("  diag-agent: {segment: nowhere}\n",
     "policy.yml command_callers diag-agent: no such segment nowhere"),
    ("  nosuch: operators\n", "policy.yml command_callers nosuch: no active catalogue entry "
                             "declares a command account nosuch with from: site"),
    # log-pull's callers are its type's providers: the site names none.
    ("  log-pull: operators\n", "policy.yml command_callers log-pull: no active catalogue "
                               "entry declares a command account log-pull with from: site"),
])
def test_command_callers_are_checked(copy, callers, problem):
    copy.replace("policy.yml", "  diag-agent: {segment: admin}\n", callers)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_the_local_site_view(second_copy):
    """The second, local site through the installed entry point: person passwords, a play
    target's become password, the shared login's password, host keys."""
    second_copy.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(second_copy.root)
    refs = {d.ref: d.slot for d in view.slots}
    assert {"person/carol/password", "person/dave/password", "host/lab1/become-password",
            "account/media/password", "host/hv1/ssh-host-key"} <= set(refs)
    assert refs["host/lab1/become-password"].gate == "stop"
    # No command_callers name the diag agent here: it is inactive and no account.
    assert view.entities["account"] == {"runner", "media"}
    assert not any(r.endswith("/initial-password") for r in refs)


# -- the slots of a run ----------------------------------


def test_the_slots_of_a_limited_run(site):
    from fundament_model import run_slots

    refs = set(run_slots(site, ["anchor1"]))
    assert {"host/anchor1/ssh-host-key", "host/anchor1/wireguard-wgn"} <= refs
    # command accounts it carries, and the key the runner connects with
    assert {"account/anchor-sync/ssh-key", "account/diag-agent/ssh-key"} <= refs
    assert "site/automation-key" in refs
    # no identity account, person or site slot that no host of the run reads
    assert not {r for r in refs if r.startswith("person/") or r == "account/svc-bind/password"}
    # nothing of another host, its services or its command accounts
    assert not {r for r in refs if r.startswith("host/") and not r.startswith("host/anchor1/")}
    # but for the boot service's install passphrase, which a machine replaces at enrolment
    assert {r for r in refs if r.startswith("service/")} == {
        "service/netboot/install-passphrase"}
    assert "account/wiki-mirror/ssh-key" not in refs and "account/cert-push/ssh-key" not in refs


def test_a_run_gates_the_services_its_hosts_provide(site):
    from fundament_model import run_slots

    refs = set(run_slots(site, ["jump"]))
    assert {"service/wiki/admin-password", "service/wiki/oidc-client-secret",
            "account/wiki-mirror/ssh-key", "host/jump/ssh-host-key"} <= refs
    assert "service/login/admin-password" not in refs
    # a hub adds its own refs and services
    both = set(run_slots(site, ["jump", "store"]))
    assert {"host/store/ssh-host-key", "service/login/admin-password"} <= both - refs


def test_a_pointer_of_a_run_resolves_to_its_owner(copy):
    from fundament_model import run_slots

    copy.append("hosts/desk1.yml", "secrets: {disk-passphrase: service/wiki/admin-password}\n")
    refs = run_slots(copy.load(), ["desk1"])
    assert "service/wiki/admin-password" in refs
    assert "host/desk1/disk-passphrase" not in refs
    assert list(refs) == sorted(refs)


@pytest.mark.parametrize("name", ["example", "example-two", "example-hosted", "example-home"])
def test_a_run_asks_no_secret_that_none_of_its_hosts_reads(name):
    from fundament_model import host_slots, load_site, run_slots
    from fundament_model.secret_slots import derive, installed_hosts, runner_slots

    site = load_site(Path(__file__).parent / "fixtures" / "sites" / name)
    slots, _, _ = derive(site)
    # What the gate asks the operator for: a required value it neither makes nor mints.
    asks = {d.ref for d in slots if d.slot.gate == "stop" and d.slot.required}
    whole = installed_hosts(site)
    for targets in (whole, *({host} for host in sorted(whole))):
        read = runner_slots(site).union(*(host_slots(site, host) for host in targets))
        assert set(run_slots(site, targets)) & asks <= read, sorted(targets)


# -- who reads a slot --------------------------------


def _unread(site) -> set[str]:
    return {line.split()[1] for line in site.findings if line.startswith("slot ")}


def test_a_slot_no_role_reads_is_a_finding(second, second_copy):
    smb = {f"person/{p}/smb-password/smbfiles" for p in ("carol", "dave")}
    assert smb <= _unread(second)
    # What a binding, the runner, a program or a play reads is no finding.
    assert not {"person/carol/password", "host/hv1/ssh-host-key", "site/automation-key",
                "site/ca/x509", "host/lab1/become-password"} & _unread(second)
    # A site role reads what its `secrets` names.
    samba_role(second_copy.root, "persons:smb-password/smbfiles")
    unread = _unread(second_copy.load())
    assert not smb & unread
    assert unread  # the rest of the fixture's unread slots still are
