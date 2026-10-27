"""The store binding in site.yml and the model's site view for the secret store."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, load_site_info
from fundament_secrets import load_view
from fundament_secrets.routes import Route, StoreConfig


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
                                        "cert-push"}
    assert view.entities["person"] == {"alice", "bob"}
    refs = {d.ref: d.slot for d in view.slots}
    assert set(refs) == {
        "account/cert-push/ssh-key", "account/svc-bind/password",
        "account/svc-desktops/keytab", "account/wiki-mirror/ssh-key",
        "host/fw/wireguard-wg0", "host/hv1/zfs-key-tank", "host/spoke1/luks-data",
        "host/spoke1/wireguard-wg0", "service/wiki/admin-password",
        "site/backup/offsite/key", "site/backup/offsite/password",
        "site/disk-passphrase", "site/provider/certs/account",
        "site/provider/dns-host/token", "site/provider/vault-box/admin-key",
        "site/provider/webspace/deploy-key"}  # a directory site's persons: the people unit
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
    copy.append("hosts/desk1.yml", "secrets: {disk-passphrase: host/hv1/zfs-key-tank}\n")
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    view = load_view(copy.root)
    assert view.shared["host/desk1/disk-passphrase"] == "host/hv1/zfs-key-tank"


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
    with pytest.raises(ModelError, match="shared_slots disk-passphrase: site/disk-passphrase "
                                         "is a blob slot already"):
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
    with pytest.raises(ModelError):
        load_view(copy.root)


def test_site_info_alone(copy):
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    assert load_site_info(copy.root).secrets == StoreConfig("git-crypt")
    copy.append("site.yml", "colour: red\n")
    with pytest.raises(ModelError, match="unknown key"):
        load_site_info(copy.root)
