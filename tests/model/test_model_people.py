"""Persons and accounts (R3.9): realm, groups, access, grants, accounts, persons on both
backends, forced-command accounts."""

from __future__ import annotations

import ipaddress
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
    rendered_flows,
    root_keys,
    watched_groups,
)
from fundament_model.people import CommandAccountOn, HbacRule, LocalUser, known_by


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_the_backend_derives_from_an_active_directory_type(site, second):
    assert backend(site) == "directory"
    assert backend(second) == "local"


def test_realm(site, second):
    r = realm(site)
    assert (r.name, r.domain, r.servers) == ("EXAMPLE.ORG", "realm.example.org", ("dir1",))
    assert (r.max_life, r.max_renew, r.reauth_after) == ("18h", "7d", "18h")
    assert (r.auth_types, r.default_shell) == (("password", "passkey"), "/bin/bash")
    assert r.cert_profiles["remote"]["requires_group"] == "ent-remote"
    assert r.id_range == (1000, 199999)
    assert realm(second).servers == () and realm(second).max_life is None
    assert realm(second).id_range is None


def test_groups_access_and_hbac(site):
    assert site.identity.groups["directory-admins"].gid == 1500
    assert watched_groups(site) == ["admins", "ent-recovery", "ent-remote", "team"]
    assert hbac(site) == [
        HbacRule("all", ("admins",), None), HbacRule("hypervisor", ("admins",), ("hv1",)),
        HbacRule("workstation", ("team", "admins"), ("desk1",)),
        HbacRule("bastion", ("team", "admins"), ("jump",))]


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
    assert accounts["demo"].pubkeys_from_group == "team" and accounts["demo"].home


def test_persons_and_root_keys(site, second):
    assert [p.login for p in persons(site)] == ["alice"]
    assert [p.login for p in persons(site, enabled=False)] == ["alice", "bob"]
    assert root_keys(site, "desk1") == (
        "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyAlice alice@example.org",)
    assert site.persons["alice"].mail == "alice@example.org"
    assert len(root_keys(second, "desk1")) == 1


def test_local_users_follow_access_on_a_site_without_a_directory(site, second):
    assert local_users(site, "desk1") == []
    assert [u.name for u in local_users(second, "desk1")] == ["carol", "dave", "runner",
                                                               "media"]
    assert local_users(second, "hv1") == [
        LocalUser("carol", "person", 1001, (("team", 2001), ("family", 2000)),
                  ("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAISampleKeyCarol carol@example.net",),
                  "/bin/bash", None, ("person/carol/password",
                                      "person/carol/smb-password/smbfiles")),
        LocalUser("runner", "service", 2100, (("team", 2001),),
                  ("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAISampleKeyRunner runner",),
                  "/bin/bash", "/srv/runner", ())]


def test_a_command_key_admits_what_its_callers_arrive_as(site):
    """The from= of a bound command key holds every source the host's own firewall admits for
    the account's caller flow: a caller behind a gateway host's masquerade arrives as that
    host's address, through the appliance's tunnel NAT as the tunnel address, and sshd refuses
    a key whose from= names only the caller's own."""
    from fundament_model.bindings import anchor_estate, bind_node_anchor, bind_pull_source
    from fundament_model.masquerade import host_rules

    keys = {}
    for host in sorted(site.hosts):
        if site.hosts[host].kind in ("device", "appliance") or site.hosts[host].parked:
            continue
        for name, acct in bind_pull_source(site, host)["pull_source_accounts"].items():
            keys[(host, name)] = acct["from"]
        if anchor_estate(site, host) is not None:
            keys[(host, "anchor-sync")] = bind_node_anchor(site, host)["node_anchor_from"]
    assert {name for _, name in keys} == {"inventory-pull", "anchor-sync"}
    for (host, name), given in keys.items():
        allowed = [ipaddress.ip_network(n) for n in given.split(",")]
        for rule in host_rules(site, host):
            if rule.flow.startswith(f"command-{name}-{host}"):
                for source in map(ipaddress.ip_network, rule.sources):
                    assert any(source.version == a.version and source.subnet_of(a)
                               for a in allowed), (host, name, str(source))


def test_command_accounts_and_their_flow(site):
    # policy.yml command_callers: the diag agent from admin, the wiki export from operators.
    admin = ("192.0.2.0/26", "2001:db8:0:10::/64")
    operators = ("192.0.2.0/26", "198.51.100.128/26", "2001:db8:0:10::/64",
                 "2001:db8:0:40::/64")
    # inventory-pull's callers are the prometheus provider's addresses.
    scanner = ("192.0.2.66/32", "198.51.100.2/32", "2001:db8:0:20::66/128")
    assert command_accounts(site, "jump") == [
        CommandAccountOn("diag-agent", "/usr/local/sbin/diag-dispatch agent", admin,
                         365, "class managed"),
        CommandAccountOn("inventory-pull", "/usr/bin/rrsync -ro", scanner, 365,
                         "class managed"),
        CommandAccountOn("wiki-mirror", "/usr/local/bin/wiki-export", operators, 90,
                         "service type wiki")]
    # Every managed host carries the diag agent and the inventory pull; nothing else lands on
    # hv1.
    assert [a.name for a in command_accounts(site, "hv1")] == ["diag-agent", "inventory-pull"]
    # The declared admin-bastion (same sources, every bastion endpoint) covers the derived
    # caller flows to jump, which are dropped; hv1's stays.
    assert not any(f.name in ("command-wiki-mirror-jump", "command-diag-agent-jump")
                   for f in rendered_flows(site))
    (flow,) = [f for f in all_flows(site) if f.name == "command-diag-agent-hv1"]
    assert (flow.name, flow.target.name, flow.hosts, flow.endpoints) == (
        "command-diag-agent-hv1", "sshd", ("hv1",), ("ssh",))
    rules = [r for r in flows_to(site, "hv1") if r.flow == flow.name]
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
    ("identity.yml", "pubkeys_from_group: team", "pubkeys_from_group: crew",
     "account demo: no identity group crew"),
    ("identity.yml", "  journal:\n", "  wiki-admin:\n",
     "grant wiki-admin: service type wiki contributes it"),
    ("persons.yml", "  root: true\n", "  root: true\n  groups: [team]\n",
     "person alice: groups are the directory's on a site with one; drop them"),
    ("persons.yml", '"ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyBob', '"AAAAexample',
     "person bob: 'AAAAexample bob@example.'... is not an SSH public key line"),
    # The group form is gone: the site names a command account's callers.
    ("catalogue/service-types.yml", "      from: site", "      from: operators",
     "service type wiki command account wiki-mirror: from is site (policy.yml "
     "command_callers names them) or {type: <service type>}"),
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
    with pytest.raises(ModelError, match="person dave: uid 1001 is person carol's already"):
        load_site(root)


def test_a_directory_site_states_its_realm(copy):
    copy.replace("identity.yml", copy.data("identity.yml") and "realm:\n  ticket: {max_life: "
                 "18h, max_renew: 7d}\n  id_range: {first: 1000, last: 199999}\n"
                 "  hbac: enforced\n", "")
    copy.replace("identity.yml", "  # A member's name in the realm, not its segment zone.\n"
                 "  domain: realm.example.org\n", "")
    copy.replace("identity.yml", "  cert_profiles:\n    remote: {id: remoteCert, description: "
                 "Remote access certificate, eku: 1.3.6.1.5.5.7.3.2,\n             "
                 "requires_group: ent-remote}\n", "")
    fails(copy, "identity.yml: a site with a directory states realm")


def test_grants_and_local_users_only_on_converged_hosts(site, second):
    for host in ("sw1", "ups1", "fw", "vm1"):  # a device, an appliance, a classless guest
        assert grants_on(site, host) == []
    for host in ("ups1", "core"):
        assert local_users(second, host) == []
    assert [u.name for u in local_users(second, "hv1")] == ["carol", "runner"]


SYSTEM = "is a system login or group of the distributions the product targets"


@pytest.mark.parametrize("rel, old, new, problem", [
    ("persons.yml", "bob:\n", "root:\n", f"person root: root {SYSTEM}"),
    ("persons.yml", "bob:\n", "nobody:\n", f"person nobody: nobody {SYSTEM}"),
    ("persons.yml", "bob:\n", "daemon:\n", f"person daemon: daemon {SYSTEM}"),
    ("persons.yml", "bob:\n", "audio:\n", f"person audio: audio {SYSTEM}"),  # private group
    ("persons.yml", "bob:\n", "systemd-x:\n", f"person systemd-x: systemd-x {SYSTEM}"),
    ("identity.yml", "  svc-bind: {kind: bind,", "  root: {kind: bind,",
     f"account root: root {SYSTEM}"),
    ("identity.yml", "  svc-bind: {kind: bind,", "  www-data: {kind: bind,",
     f"account www-data: www-data {SYSTEM}"),
    ("catalogue/service-types.yml", "    wiki-mirror:\n", "    nobody:\n",
     "service type wiki command account nobody: nobody is a system login or group"),
    # The player role's change socket group: a site group of that name would be the socket's.
    ("persons.yml", "bob:\n", "player-change:\n",
     "person player-change: player-change is a group of a product role"),
    ("identity.yml", "directory-admins: {tier: builtin,", "player-change: {tier: builtin,",
     "identity group player-change: player-change is a group of a product role"),
])
def test_a_reserved_login_is_refused(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_a_directory_site_states_its_id_range(copy):
    copy.replace("identity.yml", "  id_range: {first: 1000, last: 199999}\n", "")
    fails(copy, "identity.yml realm: a site with a directory states id_range: {first, last}")


@pytest.mark.parametrize("rel, old, new, problem", [
    # gid 5 is the distribution's tty group on every host.
    ("identity.yml", "directory-admins: {tier: builtin, gid: 1500}",
     "directory-admins: {tier: builtin, gid: 5}",
     "identity group directory-admins: gid 5 is outside the directory's id range 1000-199999"),
    ("persons.yml", "uid: 10001", "uid: 200000",
     "person alice: uid 200000 is outside the directory's id range 1000-199999"),
    ("identity.yml", "id_range: {first: 1000, last: 199999}", "id_range: {first: 9000, last: 1000}",
     "identity.yml realm id_range: first 9000 is above last 1000"),
    # A range from 1 would admit the distribution's tty group (gid 5) again.
    ("identity.yml", "id_range: {first: 1000, last: 199999}", "id_range: {first: 1, last: 199999}",
     "identity.yml realm id_range: first 1 is below 1000, where the distribution's system "
     "accounts and groups live"),
])
def test_a_pinned_id_lies_in_the_directory_range(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_local_service_and_shared_accounts(second):
    runner, media = second.identity.accounts["runner"], second.identity.accounts["media"]
    assert (runner.uid, runner.home, runner.kind) == (2100, "/srv/runner", "service")
    assert (media.uid, media.known_by) == (2101, "family")
    assert known_by(second, "family") == ["media"]
    assert known_by(second, "team") == []
    with pytest.raises(ModelError, match="no identity group nobody-knows"):
        known_by(second, "nobody-knows")


def test_a_type_contributes_an_account(site):
    acct = site.catalogue.service_types["wiki"].accounts["wiki-bind"]
    assert (acct.kind, acct.rbac_role, acct.origin) == ("bind", "read-only", "service type wiki")


@pytest.mark.parametrize("old, new, problem", [
    ("home: /srv/runner,", "home: srv/runner,", "account runner: home srv/runner is not a "
     "normalized absolute path below /"),
    ("{kind: service, uid: 2100,", "{kind: service,",
     "account runner: a local service account needs a uid"),
    ("auth: password, known_by: family}", "auth: pubkey, known_by: family}",
     "account media: known_by names who knows a shared account's password"),
    ("known_by: family}", "known_by: neighbours}", "account media: no identity group neighbours"),
    ("uid: 2101,", "uid: 1001,", "account media: uid 1001 is person carol's already"),
    ("groups: [family], auth", "groups: [guests], auth", "account media: no identity group guests"),
])
def test_bad_local_accounts_are_refused(second_copy, old, new, problem):
    copy = second_copy
    copy.replace("identity.yml", old, new)
    fails(copy, problem)


@pytest.mark.parametrize("old, new, problem", [
    ("  svc-desktops: {kind: service,", "  svc-desktops: {kind: service, rbac_role: read-only,",
     "account svc-desktops: rbac_role is a bind account's directory role"),
    ("rbac_role: read-only}\n  svc-desktops", "rbac_role: Domain Admins}\n  svc-desktops",
     "account svc-bind: rbac_role Domain Admins is no role of the directory (read-only)"),
    ("  svc-bind: {kind: bind,", "  svc-bind: {kind: bind, home: /home/x,",
     "account svc-bind: home on a bind account, which never logs in"),
    ("home: /home/demo,", "home: /,", "account demo: home / is not a normalized absolute path"),
    ("home: /home/demo,", "home: /home/../etc,",
     "account demo: home /home/../etc is not a normalized absolute path"),
])
def test_account_fields_follow_the_kind(copy, old, new, problem):
    copy.replace("identity.yml", old, new)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()
