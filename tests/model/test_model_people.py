"""Persons and accounts (R3.9): realm, groups, access, grants, accounts, persons on both
backends, forced-command accounts."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    all_flows,
    backend,
    command_accounts,
    flows_to,
    grants_on,
    hbac,
    local_users,
    persons,
    realm,
    root_keys,
    watched_groups,
)
from fundament_model.people import CommandAccountOn, HbacRule, LocalUser


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_the_backend_derives_from_an_active_directory_type(site, second):
    assert backend(site) == "directory"
    assert backend(second) == "local"


def test_realm(site, second):
    r = realm(site)
    assert (r.name, r.domain, r.servers) == ("EXAMPLE.ORG", "example.org", ("dir1",))
    assert (r.max_life, r.max_renew, r.reauth_after) == ("18h", "7d", "18h")
    assert (r.auth_types, r.default_shell) == (("password", "passkey"), "/bin/bash")
    assert r.cert_profiles["remote"]["requires_group"] == "ent-remote"
    assert realm(second).servers == () and realm(second).max_life is None


def test_groups_access_and_hbac(site):
    assert site.identity.groups["directory-admins"].gid == 1500
    assert watched_groups(site) == ["admins", "ent-remote", "staff"]
    assert hbac(site) == [
        HbacRule("all", ("admins",), None), HbacRule("hypervisor", ("admins",), ("hv1",)),
        HbacRule("workstation", ("staff", "admins"), ("desk1",)),
        HbacRule("bastion", ("staff", "admins"), ("jump",))]


def test_grants_merge_site_and_active_catalogue_rows(site):
    assert [g.name for g in grants_on(site, "jump")] == ["journal", "restart-wiki",
                                                         "wiki-admin"]
    # A type's grant lands on the type's providers only.
    assert [g.name for g in grants_on(site, "hv1")] == ["journal"]
    wiki = next(g for g in grants_on(site, "jump") if g.name == "wiki-admin")
    assert (wiki.origin, wiki.runas, wiki.hosts) == ("service type wiki", "root", None)


def test_accounts(site):
    accounts = site.identity.accounts
    assert (accounts["svc-bind"].kind, accounts["svc-bind"].auth) == ("bind", ("password",))
    assert accounts["svc-bind"].shell == "/sbin/nologin"
    assert accounts["demo"].pubkeys_from_group == "staff" and accounts["demo"].home


def test_persons_and_root_keys(site, second):
    assert [p.login for p in persons(site)] == ["alice"]
    assert [p.login for p in persons(site, enabled=False)] == ["alice", "bob"]
    assert root_keys(site) == (
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyAlice alice@example.org",)
    assert site.persons["alice"].mail == "alice@example.org"
    assert len(root_keys(second)) == 1


def test_local_users_follow_access_on_a_site_without_a_directory(site, second):
    assert local_users(site, "desk1") == []
    assert [u.login for u in local_users(second, "desk1")] == ["carol", "dave"]
    assert local_users(second, "hv1") == [LocalUser(
        "carol", "Carol Sample", 1001, (("staff", 2001), ("family", 2000)),
        ("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAISampleKeyCarol carol@example.net",))]


def test_command_accounts_and_their_flow(site):
    assert command_accounts(site, "jump") == [CommandAccountOn(
        "wiki-mirror", "/usr/local/bin/wiki-export",
        ("192.0.2.0/26", "198.51.100.128/26", "2001:db8:0:10::/64", "2001:db8:0:40::/64"), 90,
        "service type wiki")]
    assert command_accounts(site, "hv1") == []
    (flow,) = [f for f in all_flows(site) if f.name == "command-wiki-mirror-jump"]
    assert (flow.name, flow.target.name, flow.hosts, flow.endpoints) == (
        "command-wiki-mirror-jump", "bastion", ("jump",), ("ssh",))
    rules = [r for r in flows_to(site, "jump") if r.flow == flow.name]
    assert {(r.proto, str(r.ports)) for r in rules} == {("tcp", "22")}


@pytest.mark.parametrize("rel, old, new, problem", [
    ("identity.yml", "  all: [admins]", "  all: [files-users]",
     "identity access all: files-users is a entitlement group; only role groups"),
    ("identity.yml", "  ticket: {max_life: 18h, max_renew: 7d}\n", "",
     "identity.yml realm: missing ticket"),
    ("identity.yml", "max_life: 18h", "max_life: long", "max_life 'long' is a duration"),
    ("identity.yml", "requires_group: ent-remote", "requires_group: ent-vpn",
     "cert profile remoteCert: no group ent-vpn"),
    ("identity.yml", "    group: admins\n    commands: [/usr/bin/journalctl]",
     "    group: auditors\n    commands: [/usr/bin/journalctl]",
     "grant journal: no identity group auditors"),
    ("identity.yml", "    group: admins\n    commands: [/usr/bin/journalctl]",
     "    group: admins\n    account: demo\n    commands: [/usr/bin/journalctl]",
     "names a group or an account, one of them"),
    ("identity.yml", "commands: [/usr/bin/journalctl]", "commands: [journalctl]",
     "command journalctl is not an absolute path"),
    ("identity.yml", "  svc-bind: {kind: bind,", "  svc-bind: {kind: local,",
     "kind 'local' is not one of bind, service, shared"),
    ("identity.yml", "pubkeys_from_group: staff", "pubkeys_from_group: crew",
     "account demo: no identity group crew"),
    ("identity.yml", "  journal:\n", "  wiki-admin:\n",
     "grant wiki-admin: service type wiki contributes it"),
    ("persons.yml", "  root: true\n", "  root: true\n  groups: [staff]\n",
     "person alice: groups are the directory's on a site with one; drop them"),
    ("persons.yml", '"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyBob', '"AAAAexample',
     "person bob: 'AAAAexample bob@example.'... is not an SSH public key line"),
    ("catalogue/service-types.yml", "      from: operators", "      from: crew",
     "service type wiki command account wiki-mirror: from crew is no source group"),
    ("catalogue/service-types.yml", "      at: providers", "      at: everyone", "at 'everyone'"),
])
def test_identity_refusals(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_a_command_account_needs_an_ssh_endpoint_on_its_host(copy):
    copy.replace("services.yml", "sshd:\n  type: ssh\n  provided_by: {class: managed}\n", "")
    copy.replace("services.yml", "  type: wiki\n  provided_by: {host: jump}",
                 "  type: wiki\n  provided_by: {host: store}")
    fails(copy, "service type wiki command account wiki-mirror: store provides no service with "
                "an ssh endpoint")


def test_a_site_without_a_directory_states_memberships(sites_dir, tmp_path):
    import shutil

    root = tmp_path / "example-two"
    shutil.copytree(sites_dir / "example-two", root)
    text = (root / "persons.yml").read_text()
    (root / "persons.yml").write_text(text.replace("  groups: [family, ent-media]\n", ""))
    from fundament_model import load_site
    with pytest.raises(ModelError, match="person dave: a site without a directory states"):
        load_site(root)
    (root / "persons.yml").write_text(text.replace("  uid: 1002\n", ""))
    with pytest.raises(ModelError, match="person dave: a local user needs a uid"):
        load_site(root)
    (root / "persons.yml").write_text(text)
    ident = (root / "identity.yml").read_text()
    (root / "identity.yml").write_text(ident.replace(", gid: 2002", ""))
    with pytest.raises(ModelError, match="person dave: group ent-media needs a gid"):
        load_site(root)
    (root / "identity.yml").write_text(ident)
    (root / "persons.yml").write_text(text.replace("uid: 1002", "uid: 1001"))
    with pytest.raises(ModelError, match="person dave: uid 1001 is carol's already"):
        load_site(root)


def test_a_directory_site_states_its_realm(copy):
    copy.replace("identity.yml", copy.data("identity.yml") and "realm:\n  ticket: {max_life: "
                 "18h, max_renew: 7d}\n", "")
    copy.replace("identity.yml", "  cert_profiles:\n    remote: {id: remoteCert, description: "
                 "Remote access certificate, eku: 1.3.6.1.5.5.7.3.2,\n             "
                 "requires_group: ent-remote}\n", "")
    fails(copy, "identity.yml: a site with a directory states realm")


def test_an_account_and_a_command_account_never_share_a_name(copy):
    copy.replace("identity.yml", "  svc-bind: {kind: bind,", "  wiki-mirror: {kind: bind,")
    fails(copy, "account wiki-mirror: named like the command account of service type wiki")


def test_a_person_and_a_command_account_never_share_a_name(copy):
    copy.replace("persons.yml", "bob:\n", "wiki-mirror:\n")
    fails(copy, "person wiki-mirror: named like the command account of service type wiki")


def test_two_entries_never_declare_one_command_account(copy):
    classes = copy.data("catalogue/classes.yml")
    classes["laptop"]["command_accounts"] = {"wiki-mirror": {
        "command": "/usr/bin/true", "from": "operators", "expiry_days": 1, "at": "providers"}}
    copy.write("catalogue/classes.yml", classes)
    fails(copy, "command account wiki-mirror: declared by class laptop and service type wiki")


def test_two_entries_never_contribute_one_grant(copy):
    classes = copy.data("catalogue/classes.yml")
    classes["laptop"]["grants"] = {"wiki-admin": {
        "description": "x", "group": "admins", "commands": ["/usr/bin/true"]}}
    copy.write("catalogue/classes.yml", classes)
    fails(copy, "grant wiki-admin: contributed by class laptop and service type wiki")


def test_gids_are_unique_on_a_local_site(sites_dir, tmp_path):
    import shutil

    from fundament_model import load_site

    root = tmp_path / "example-two"
    shutil.copytree(sites_dir / "example-two", root)
    text = (root / "identity.yml").read_text()
    (root / "identity.yml").write_text(text.replace("gid: 2001", "gid: 2000"))
    with pytest.raises(ModelError, match="identity group family: gid 2000 is staff's already"):
        load_site(root)


def test_grants_and_local_users_only_on_converged_hosts(site, second):
    for host in ("sw1", "ups1", "fw", "vm1"):  # a device, an appliance, a classless guest
        assert grants_on(site, host) == []
    for host in ("ups1", "core"):
        assert local_users(second, host) == []
    assert [u.login for u in local_users(second, "hv1")] == ["carol"]


@pytest.mark.parametrize("rel, old, new, problem", [
    ("persons.yml", "bob:\n", "root:\n",
     "person root: root is a system account the product relies on"),
    ("persons.yml", "bob:\n", "nobody:\n",
     "person nobody: nobody is a system account the product relies on"),
    ("identity.yml", "  svc-bind: {kind: bind,", "  root: {kind: bind,",
     "account root: root is a system account the product relies on"),
    ("catalogue/service-types.yml", "    wiki-mirror:\n", "    nobody:\n",
     "service type wiki command account nobody: nobody is a system account"),
])
def test_a_reserved_login_is_refused(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_the_edge_node_is_converged(site):
    from fundament_model.people import converged

    assert converged(site, "spoke1")
    assert "journal" in [g.name for g in grants_on(site, "spoke1")]


@pytest.mark.parametrize("name", ["root", "nobody", "nogroup"])
def test_a_reserved_group_name_is_refused(copy, name):
    copy.replace("identity.yml", "  files-users: {tier: entitlement,",
                 f"  {name}: {{tier: entitlement,")
    fails(copy, f"identity group {name}: {name} is a system group the product relies on")


def test_a_local_group_gid_starts_at_1000(sites_dir, tmp_path):
    import shutil

    from fundament_model import load_site

    root = tmp_path / "example-two"
    shutil.copytree(sites_dir / "example-two", root)
    text = (root / "identity.yml").read_text()
    (root / "identity.yml").write_text(text.replace("gid: 2002", "gid: 27"))
    with pytest.raises(ModelError, match="identity group ent-media: gid 27 is below 1000"):
        load_site(root)
