"""The store binding in site.yml and the model's site view for the secret store."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, all_flows, load_site_info, rendered_flows
from fundament_secrets import load_view
from fundament_secrets.routes import Route, StoreConfig

# Every ref the example site derives, by the entity that derives it.
EXAMPLE_REFS = {
    # command accounts, identity accounts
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
    "site/provider/certs/account", "site/provider/dns-host/token",
    "site/provider/vault-box/admin-key", "site/provider/webspace/deploy-key",
    *(f"site/provider/cloudy/{a}/token" for a in ("bake", "booking", "svc")),
    "site/estate/lab/node-key", "site/estate/lab/notifier",
    # revision 3 fixes: diag agent, appliance, radio, BMC, directory, alerting, install,
    # the controller's automation key, the offsite quota probe
    "account/diag-agent/ssh-key", "host/desk1/wifi-wl0",
    # The realm members' join passwords (decision 55).
    *(f"host/{h}/join-password" for h in ("desk1", "jump", "old1", "store")), "host/fw/api-key",
    "host/fw/api-secret", "host/fw/config-push-key", "host/fw/firmware-subscription",
    "host/fw/root-password-hash", "host/hv1/bmc-login", "service/directory/admin-password",
    "service/directory/directory-manager-password", "site/alerting/mail/smtp",
    "site/alerting/ops/bot", "site/automation-key", "site/bmc/admin-password",
    "site/bmc/factory", "site/install/passphrase", "site/install/root-hash",
    "site/provider/vault-box/probe-key",
    # the IdP: its own slots, its bind account, every confidential client's secret
    *(f"service/login/{k}" for k in ("db-password", "admin-password", "bootstrap-password")),
    "account/idp-bind/password", "service/proxy/oidc-client-secret",
    "service/wiki/oidc-client-secret", "site/portal/guest/oidc-client-secret",
    "site/relying-party/partner/client-secret",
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
                                        "idp-bind"}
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
    # One password per local person; its crypt and NT hashes derive at converge.
    assert {r for r in refs if r.startswith("person/")} == {"person/carol/password",
                                                             "person/dave/password"}
    assert not any(r.startswith("host/hv1/zfs-key") for r in refs)  # key: none
    assert shared == {} and problems == []


def test_without_shared_slots_each_host_has_its_own_passphrase(copy):
    copy.replace("site.yml", "shared_slots: {disk-passphrase: site/disk-passphrase}\n", "")
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(copy.root)
    assert "host/desk1/disk-passphrase" in {d.ref for d in view.slots}
    assert view.shared == {}


def test_an_entity_pointer_wins_over_shared_slots(copy):
    # The wiki's admin password has the laptop passphrase's shape: equal but for the key.
    copy.append("hosts/desk1.yml", "secrets: {disk-passphrase: service/wiki/admin-password}\n")
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(copy.root)
    assert view.shared["host/desk1/disk-passphrase"] == "service/wiki/admin-password"


def test_a_cross_generator_alias_is_refused(copy):
    """Decision 31 covers pointer owners: a password-generated passphrase never points at
    a hex token."""
    copy.append("hosts/desk1.yml", "secrets: {disk-passphrase: host/hv1/zfs-key-tank}\n")
    with pytest.raises(ModelError, match=re.escape(
            "host/desk1: secrets disk-passphrase: host/desk1/disk-passphrase (class laptop) "
            "and its owner host/hv1/zfs-key-tank (pool tank) derive differently: generator "
            "'password' and 'token'; params {} and {'encoding': 'hex'}")):
        copy.load()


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


def test_a_pointer_never_points_at_a_pointer(copy):
    # desk1's passphrase is itself a pointer at site/disk-passphrase (shared_slots).
    copy.replace("services.yml", "  type: wiki\n", "  type: wiki\n  secrets: {admin-password: "
                 "host/desk1/disk-passphrase}\n")
    with pytest.raises(ModelError, match=re.escape(
            "service/wiki: secrets admin-password: host/desk1/disk-passphrase is a pointer "
            "itself (at site/disk-passphrase); point at its owner")):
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


@pytest.mark.parametrize("site_dir, shared, problem", [
    ("example-two", "{password: site/everyone}", "password is a slot of the person row"),
    ("example", "{ssh-key: site/one-key}", "ssh-key is a slot of the command-account row"),
    ("example", "{keytab: site/one-keytab}", "keytab is a slot of the account row"),
    ("example", "{zfs-key-tank: site/one-pool-key}", "zfs-key-tank is a slot of the pool row"),
])
def test_shared_slots_never_share_an_entity_row(sites_dir, tmp_path, site_dir, shared,
                                                problem):
    """One line must not give every person one password or every account one key."""
    import shutil

    from fundament_model import load_site

    root = tmp_path / site_dir
    shutil.copytree(sites_dir / site_dir, root)
    text = (root / "site.yml").read_text()
    text = re.sub(r"(?m)^shared_slots: .*\n", "", text) + f"shared_slots: {shared}\n"
    (root / "site.yml").write_text(text)
    with pytest.raises(ModelError, match=re.escape(
            f"site.yml shared_slots {problem.split()[0]}: {problem} of slots.yml; "
            "shared_slots shares catalogue type and class slots only")):
        load_site(root)


def test_a_shared_owner_never_lies_above_another_ref(copy):
    copy.replace("site.yml", "shared_slots: {disk-passphrase: site/disk-passphrase}",
                 "shared_slots: {disk-passphrase: site/backup/offsite}")
    with pytest.raises(ModelError, match=re.escape(
            "slot site/backup/offsite (shared_slots) lies above site/backup/offsite/key "
            "(repository offsite); the store cannot hold both")):
        copy.load()


def test_a_site_slot_never_lies_above_a_derived_ref(copy):
    types = copy.data("catalogue/service-types.yml")
    types["wiki"]["secrets"].append({"ns": "site", "key": "provider/certs", "kind": "text",
                                     "gate": "stop"})
    copy.write("catalogue/service-types.yml", types)
    with pytest.raises(ModelError, match=re.escape(
            "slot site/provider/certs (service type wiki) lies above "
            "site/provider/certs/account (provider certs)")):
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


def test_an_encrypted_class_declares_the_disk_passphrase(copy):
    copy.replace("catalogue/classes.yml",
                 "  secrets:\n    - {ns: host, key: disk-passphrase, kind: text, gate: generate, "
                 "generator: password}\n", "")
    with pytest.raises(ModelError, match="class laptop: encrypted, so it declares the host "
                                         "slot disk-passphrase with generator password"):
        copy.load()


def test_two_entries_deriving_one_ref_differently_are_refused(copy):
    types = copy.data("catalogue/service-types.yml")
    types["wiki"]["secrets"].append({"ns": "site", "key": "licence", "kind": "blob",
                                     "gate": "stop"})
    copy.write("catalogue/service-types.yml", types)
    classes = copy.data("catalogue/classes.yml")
    classes["laptop"]["secrets"].append({"ns": "site", "key": "licence", "kind": "text",
                                         "gate": "stop"})
    copy.write("catalogue/classes.yml", classes)
    with pytest.raises(ModelError, match="slot site/licence: service type wiki and class "
                                         "laptop derive it differently"):
        copy.load()


def test_a_shared_ref_keeps_one_kind(copy):
    types = copy.data("catalogue/service-types.yml")
    types["wiki"]["secrets"].append({"ns": "site", "key": "disk-passphrase", "kind": "blob",
                                     "gate": "stop"})
    copy.write("catalogue/service-types.yml", types)
    with pytest.raises(ModelError, match=re.escape(
            "shared_slots disk-passphrase: host/desk1/disk-passphrase (class laptop) and its "
            "owner site/disk-passphrase (service type wiki) derive differently: kind 'text' "
            "and 'blob'")):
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
def test_the_view_refuses_a_bad_site_yml(copy):
    copy.append("site.yml", "secrets: {type: Git}\n")
    with pytest.raises(ModelError, match=re.escape("secrets.type 'Git' is not a provider "
                                                   "type name")):
        load_view(copy.root)


def test_site_info_alone(copy):
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    assert load_site_info(copy.root).secrets == StoreConfig("git-crypt")
    copy.append("site.yml", "colour: red\n")
    with pytest.raises(ModelError, match="unknown key"):
        load_site_info(copy.root)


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


def test_a_keytab_account_needs_a_directory(copy_two):
    copy_two.replace("identity.yml", "accounts:\n", "accounts:\n  svc-x: {kind: service, "
                     "uid: 2200, auth: [keytab], shell: /bin/bash}\n")
    with pytest.raises(ModelError, match=re.escape(
            "account svc-x: auth keytab needs a directory to mint it; this site has none")):
        copy_two.load()


def test_the_store_inits_a_local_persons_password(copy_two):
    """Through the installed entry point, on an in-memory provider: the person's slot
    names its generator, so `init` fills it and the gate passes for it."""
    from importlib.metadata import entry_points

    from secret_fakes import MemoryProvider

    from fundament_secrets import SecretExists, Store

    (point,) = entry_points(group="fundament.secrets.site")
    assert point.value == "fundament_model.secret_site:load"
    copy_two.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(copy_two.root)
    provider = MemoryProvider(type_="git-crypt")
    store = Store(view, {"git-crypt": provider})
    store.init("person/carol/password")
    value = provider.data["person/carol/password"]
    assert len(value) >= 16 and value.isascii()
    with pytest.raises(SecretExists, match="init is create-only"):
        store.init("person/carol/password")
    persons = [d for d in view.slots if d.ref.namespace == "person"]
    result = store.gate(persons)  # carol's is present; the gate generates dave's
    assert result.missing == [] and set(result.generated) == {"person/dave/password"}
    assert provider.data["person/carol/password"] == value


def test_the_product_slots_the_area_specs_name(copy):
    """Ruling 6: the credentials of the product's types, classes and entity rows."""
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    refs = {d.ref: d.slot for d in load_view(copy.root).slots}
    shape = {ref: (s.kind, s.gate, s.generator, s.required) for ref, s in refs.items()}
    assert shape["site/provider/vault-box/probe-key"] == ("blob", "generate", "ssh-key", True)
    assert shape["site/alerting/ops/bot"] == ("blob", "stop", None, True)  # a chat receiver
    # Ruling 2 (second round): the mail receiver's SMTP AUTH login, kept where the relay
    # asks for one.
    assert shape["site/alerting/mail/smtp"] == ("record", "stop", None, False)
    assert shape["host/desk1/wifi-wl0"] == ("record", "stop", None, True)
    assert shape["host/hv1/bmc-login"] == ("record", "stop", None, True)
    assert shape["site/bmc/admin-password"] == ("text", "generate", "password", True)
    assert shape["site/bmc/factory"] == ("record", "stop", None, False)
    assert shape["service/directory/admin-password"] == ("text", "generate", "password", True)
    assert shape["site/install/root-hash"] == ("hash", "stop", None, True)
    assert shape["site/automation-key"] == ("blob", "generate", "ssh-key", True)
    assert shape["host/fw/api-key"] == ("text", "generate", "token", True)
    assert shape["host/fw/firmware-subscription"] == ("blob", "stop", None, False)


def test_an_issues_receiver_and_a_dashboard_server_have_their_slots(copy):
    copy.replace("observability.yml", "receivers:\n", "receivers:\n    tracker: {kind: issues}\n")
    copy.append("services.yml", "boards:\n  type: dashboards\n  provided_by: {host: store}\n"
                                "  segments: [office]\n")
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    refs = {d.ref: d.slot for d in load_view(copy.root).slots}
    assert refs["site/alerting/tracker/token"].kind == "text"
    assert refs["service/boards/admin-password"].generator == "password"


def test_a_log_source_has_the_pull_account(copy):
    """The sink's providers pull a log-source's directory over the forced command."""
    from fundament_model import command_accounts

    copy.append("services.yml", "store-logs:\n  type: log-source\n  provided_by: {host: store}"
                                "\n  params: {directory: /var/log/archive}\n")
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    site = copy.load()
    (acct,) = [a for a in command_accounts(site, "store") if a.name == "log-pull"]
    assert acct.command == "/usr/bin/rrsync -ro"
    assert "account/log-pull/ssh-key" in {d.ref for d in load_view(copy.root).slots}


def test_the_diag_agent_lands_on_every_managed_host_with_sshd(site):
    """The diag agent's key is the command account's slot; its callers are the segment
    policy.yml command_callers names; the kit program is named, never a path."""
    from fundament_model import command_accounts
    from fundament_model.secret_slots import derive

    for host in ("anchor1", "desk1", "hv1", "jump", "spoke1", "store"):
        (acct,) = [a for a in command_accounts(site, host) if a.name == "diag-agent"]
        assert acct.command == "fundament-diag-dispatch agent" and acct.expiry_days == 365
    slot = next(d.slot for d in derive(site)[0] if d.ref == "account/diag-agent/ssh-key")
    assert (slot.kind, slot.gate, slot.generator) == ("blob", "generate", "ssh-key")
    # jump's is covered by the declared admin-bastion and dropped.
    assert {f.name for f in rendered_flows(site)
            if f.name.startswith("command-diag-agent-")} == {
        "command-diag-agent-anchor1", "command-diag-agent-desk1", "command-diag-agent-hv1",
        "command-diag-agent-spoke1",
        "command-diag-agent-store"}


def test_no_sshd_and_no_admin_sources_no_diag_agent(copy_two):
    """A site that runs no sshd and has no admin-sources group: no host carries the
    diag agent, no caller flow derives, no key slot; the site loads, nothing refused."""
    from fundament_model import command_accounts
    from fundament_model.secret_slots import derive

    second = _without_admin(copy_two).load()

    assert "admin-sources" not in second.groups and second.command_callers == {}
    assert not any(f.name.startswith("command-diag-agent-") for f in all_flows(second))
    assert not any(a.name == "diag-agent" for h in second.hosts
                   for a in command_accounts(second, h))
    assert "account/diag-agent/ssh-key" not in {d.ref for d in derive(second)[0]}


def test_an_account_the_site_names_no_callers_for_is_inactive(copy):
    """Ruling 1 (second round): `from: site` without a command_callers entry lands nowhere,
    derives no flow and no slot; the other accounts keep theirs."""
    from fundament_model import command_accounts
    from fundament_model.secret_slots import derive

    copy.replace("policy.yml", "  diag-agent: {segment: admin}\n", "")
    site = copy.load()
    assert not any(a.name == "diag-agent" for h in site.hosts
                   for a in command_accounts(site, h))
    assert not any(f.name.startswith("command-diag-agent-") for f in all_flows(site))
    refs = {d.ref for d in derive(site)[0]}
    assert "account/diag-agent/ssh-key" not in refs and "account/wiki-mirror/ssh-key" in refs


def test_admin_sources_without_sshd_still_no_diag_agent(copy_two):
    """The class's account lands only where its hosts run sshd: no refusal for a site whose
    managed hosts have none."""
    from fundament_model import command_accounts

    copy_two.replace("services.yml", "sshd:\n  type: ssh\n  provided_by: {class: managed}\n", "")
    site = copy_two.load()
    assert not any(a.name == "diag-agent" for h in site.hosts
                   for a in command_accounts(site, h))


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


def test_site_is_a_reserved_source_group(copy):
    copy.replace("policy.yml", "  visitors: {segments: [guest]}\n",
                 "  visitors: {segments: [guest]}\n  site: {segments: [guest]}\n")
    with pytest.raises(ModelError, match="source group site: site is reserved"):
        copy.load()


@pytest.mark.parametrize("spec", [
    "{kind: service, auth: [pubkey], pubkey: keys/runner.pub}",
    "{kind: service}",
    "{kind: shared, shell: /bin/bash}",
])
def test_an_account_without_a_secret_auth_loads_on_both_backends(copy, copy_two, spec):
    """pubkey is model data and no auth needs nothing: neither needs a slots.yml row."""
    from fundament_model.secret_slots import derive

    copy.replace("identity.yml", "accounts:\n", f"accounts:\n  runner: {spec}\n")
    copy_two.replace("identity.yml", "  runner: {kind: service,", "  runner-old: {kind: service,")
    # A local service or shared account is a local user: it carries a uid.
    copy_two.replace("identity.yml", "accounts:\n",
                     f"accounts:\n  runner: {spec[:-1]}, uid: 2300}}\n")
    for c in (copy, copy_two):
        assert not any(d.ref.startswith("account/runner/") for d in derive(c.load())[0])


def test_a_created_shared_owner_lies_under_site(copy):
    """The fleet's passphrase never becomes a slot of a person's (review r4)."""
    copy.replace("site.yml", "shared_slots: {disk-passphrase: site/disk-passphrase}",
                 "shared_slots: {disk-passphrase: person/alice/disk}")
    with pytest.raises(ModelError, match=re.escape(
            "site.yml shared_slots disk-passphrase: person/alice/disk is no slot the site "
            "derives")):
        copy.load()


@pytest.mark.parametrize("spec", ["{kind: bind, rbac_role: read-only}",
                                  "{kind: bind, auth: [pubkey], pubkey: keys/x.pub}"])
def test_a_bind_account_binds_with_a_password(copy, spec):
    copy.replace("identity.yml", "accounts:\n", f"accounts:\n  x-bind: {spec}\n")
    with pytest.raises(ModelError, match=re.escape(
            "account x-bind: a bind account binds with a password; say auth: password")):
        copy.load()


def test_a_catalogue_slot_keyed_like_an_entity_row_is_shareable(copy):
    """Ruling 11 (second round): the catalogue lookup runs first, so a site class's host
    slot `keytab` is shared like any other, not refused as the account row's."""
    from fundament_model.secret_slots import derive

    copy.replace("catalogue/classes.yml",
                 "    - {ns: host, key: disk-passphrase, kind: text, gate: generate, "
                 "generator: password}\n",
                 "    - {ns: host, key: disk-passphrase, kind: text, gate: generate, "
                 "generator: password}\n"
                 "    - {ns: host, key: keytab, kind: text, gate: generate, "
                 "generator: password}\n")
    copy.replace("site.yml", "shared_slots: {disk-passphrase: site/disk-passphrase}",
                 "shared_slots: {disk-passphrase: site/disk-passphrase, keytab: site/one-keytab}")
    slots, shared, problems = derive(copy.load())
    assert problems == []
    assert shared["host/desk1/keytab"] == "site/one-keytab"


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


def _without_admin(copy_two):
    """The second site as revision 3 had it: no sshd, no admin sources, no controller."""
    copy_two.replace("policy.yml", "  admin-sources: {segments: [admin]}\n", "")
    copy_two.replace("policy.yml", "  admin-ssh: {from: admin-sources, to: {segment: admin}, "
                     "action: allow}\n", "")
    copy_two.replace("services.yml", "sshd:\n  type: ssh\n  provided_by: {class: managed}\n", "")
    copy_two.replace("site.yml", "controller: {segment: admin}", "")
    return copy_two


# -- the slots of a run (converge runner fixes, ruling 5) ----------------------------------


def test_the_slots_of_a_limited_run(site):
    from fundament_model import run_slots

    refs = set(run_slots(site, ["anchor1"]))
    assert {"host/anchor1/ssh-host-key", "host/anchor1/wireguard-wgn"} <= refs
    # command accounts it carries; identity accounts, people and the site always
    assert {"account/anchor-sync/ssh-key", "account/diag-agent/ssh-key"} <= refs
    assert {"account/svc-bind/password", "person/bob/certificate", "site/automation-key"} \
        <= refs
    # nothing of another host, its services or its command accounts
    assert not {r for r in refs if r.startswith("host/") and not r.startswith("host/anchor1/")}
    assert not {r for r in refs if r.startswith("service/")}
    assert "account/wiki-mirror/ssh-key" not in refs and "account/cert-push/ssh-key" not in refs


def test_a_run_gates_the_services_its_hosts_provide(site):
    from fundament_model import run_slots

    refs = set(run_slots(site, ["jump"]))
    assert {"service/wiki/admin-password", "service/proxy/oidc-client-secret",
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
