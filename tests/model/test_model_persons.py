"""The people section: persons, person profiles, delivery contracts, person slots,
VPN identities, the realm's HBAC fact, the estate projection."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    active_deliveries,
    estate_persons,
    person_profile,
    realm,
    vpn_identities,
)
from fundament_model.people import ProjectedPerson
from fundament_model.secret_slots import derive


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_person_fields(site):
    alice, bob = site.persons["alice"], site.persons["bob"]
    assert (alice.given, alice.family, alice.display, alice.gecos) == (
        "Alice", "Example", "Alice Example", "Alice Example")  # display derives
    assert bob.display == "Bobby Example"
    assert alice.key_rows[0].verified_on == "2026-03-02"  # a YAML date, as its string
    assert alice.keys == ("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyAlice "
                          "alice@example.org",)
    assert (alice.login_method, alice.profile, alice.quotas) == ("key", "staff", {"home": "50G"})
    assert (bob.enabled, bob.left) == (False, "2026-09-30")


@pytest.mark.parametrize("old, new, problem", [
    ("  given: Bob\n", "  name: Bob Example\n",
     "person bob: unknown key(s) name"),
    ("  left: 2026-09-30\n", "", "person bob: left is the departure date of a person who is "
     "not enabled"),
    ("  enabled: false\n  left: 2026-09-30\n", "  left: 2026-09-30\n",
     "person bob: left is the departure date"),
    ("  left: 2026-09-30\n", "  left: last autumn\n",
     "person bob: left 'last autumn' is a date like 2026-01-15"),
    ('  keys:\n    - {key: "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyBob bob@example.org"}',
     '  keys: ["ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyBob bob@example.org"]',
     "person bob key 0: expected a mapping"),
    ("  profile: staff\n", "  profile: boss\n", "person alice: profile boss is no person "
     "profile"),
    ("  mail: alice@example.org\n", "",
     "person alice: delivery wiki-account addresses a person by mail; state mail"),
    ("    wiki-account: {editor: true}", "    wiki-account: {editor: yes-please}",
     "person alice deliveries wiki-account: param editor 'yes-please' is not a bool"),
    ("    wiki-account: {editor: true}", "    mailing: {list: all}",
     "person alice deliveries: no active delivery mailing"),
    ("  root: true\n", "  root: true\n  login: sometimes\n",
     "person alice: login 'sometimes' is not one of"),
])
def test_bad_persons_are_refused(copy, old, new, problem):
    copy.replace("persons.yml", old, new)
    fails(copy, problem)


def test_profiles_and_their_resolution(site, second):
    assert set(site.people.profiles) == {"staff", "visitor"}
    assert (site.people.retention_days, site.people.recovery_max_hours) == (180, 4)
    alice = person_profile(site, "alice")
    assert alice.params == {"cloud": {"automation_key": True}, "wiki-account": {"editor": True}}
    assert alice.quotas == {"home": "50G", "offsite": "100G"}  # person, then profile
    bob = person_profile(site, "bob")
    assert bob.profile == "visitor"  # people.default_profile
    assert bob.quotas == {"home": "20G", "offsite": None}  # the homes parent's quota
    dave = person_profile(second, "dave")
    assert dave.params == {"chat": {"display_color": "blue"}}  # the person over the profile
    assert second.people.retired_uids[0].login == "erin"
    with pytest.raises(ModelError, match="no person zoe"):
        person_profile(site, "zoe")


@pytest.mark.parametrize("old, new, problem", [
    ("    groups: [team, files-users, ent-cloud]", "    groups: [files-users, ent-cloud]",
     "person profile staff: groups hold exactly one role group (0 given)"),
    ("    groups: [team, files-users, ent-cloud]", "    groups: [team, admins]",
     "person profile staff: groups hold exactly one role group (2 given)"),
    ("    groups: [team, files-users, ent-cloud]", "    groups: [team, directory-admins]",
     "person profile staff: directory-admins is a builtin group"),
    ("    groups: [team, files-users, ent-cloud]", "    groups: [team, nobody-knows]",
     "person profile staff: no identity group nobody-knows"),
    ("    deliveries: {cloud: false, wiki-account: false}", "    deliveries: {cloud: false}",
     "person profile visitor: delivery wiki-account is active; switch it on or off"),
    ("    deliveries: {cloud: false, wiki-account: false}",
     "    deliveries: {cloud: false, wiki-account: false, chat: true}",
     "person profile visitor: no type declares delivery chat"),
    ("      cloud: {automation_key: true}", "      cloud: {automation_key: 1}",
     "person profile staff params cloud automation_key: 1 is not a bool"),
    ("      cloud: {automation_key: true}", "      cloud: {key_kind: ed25519}",
     "person profile staff params cloud: unknown param key_kind"),
    ("default_profile: visitor\n", "default_profile: guest\n",
     "people.yml: default_profile guest is no profile"),
    ("retention_days: 180\n", "", "people.yml: retention_days is required once a person "
     "exists"),
    ("    deliveries: {cloud: true, wiki-account: true}",
     "    deliveries: {cloud: maybe, wiki-account: true}",
     "person profile staff: delivery cloud is true or false"),
])
def test_bad_profiles_are_refused(copy, old, new, problem):
    copy.replace("people.yml", old, new)
    fails(copy, problem)


def test_a_person_names_a_profile_without_a_default(copy):
    copy.replace("people.yml", "default_profile: visitor\n", "")
    fails(copy, "person bob: states its profile (people.yml has no default_profile)")


def test_a_switched_on_delivery_runs_on_the_site(copy):
    # Without the booking service the cloud delivery is inactive: a profile may name it
    # off, never on.
    copy.replace("services.yml", "booking:\n  type: cloud-booking\n  provided_by: {host: spoke1}\n",
                 "")
    copy.replace("cloud.yml", "estates:\n", "estates_off:\n")
    text = (copy.root / "cloud.yml").read_text()
    (copy.root / "cloud.yml").write_text(text[:text.index("estates_off:")])
    copy.replace("catalogue/service-types.yml", "needs: [cloud], ", "")
    fails(copy, "person profile staff: delivery cloud is on, but no provider of its type runs")


def test_on_a_local_site_a_profile_seeds_only_the_persons_groups(second_copy):
    second_copy.replace("people.yml", "    groups: [family, ent-media]",
                        "    groups: [family, ent-media, team]")
    second_copy.replace("people.yml", "    groups: [family, ent-media, team]",
                        "    groups: [family, ent-media]\n")
    second_copy.replace("persons.yml", "  groups: [family, ent-media]\n",
                        "  groups: [family]\n")
    fails(second_copy, "person dave: profile child seeds ent-media; without a directory the "
                       "person's groups list them")


@pytest.mark.parametrize("old, new, problem", [
    ("  uid: 1002\n", "  uid: 1003\n", "person dave: uid 1003 is retired (erin)"),
    ("dave:\n", "erin:\n", "person erin: the login is retired"),
])
def test_retired_ids_are_never_handed_out(second_copy, old, new, problem):
    second_copy.replace("persons.yml", old, new)
    fails(second_copy, problem)


def test_a_retired_uid_is_no_accounts_either(second_copy):
    second_copy.replace("identity.yml", "uid: 2101,", "uid: 1003,")
    fails(second_copy, "account media: uid 1003 is retired (erin)")


def test_a_required_delivery_param_comes_from_profile_or_person(second_copy):
    second_copy.replace("people.yml", "    params:\n      chat: {display_color: red}\n", "")
    fails(second_copy, "person carol deliveries chat: param display_color is required")


def test_delivery_contracts(site, second):
    assert list(active_deliveries(site)) == ["cloud", "wiki-account"]  # onboard order
    wiki = active_deliveries(site)["wiki-account"]
    assert (wiki.keyed_by, wiki.needs_mail, wiki.needs, wiki.revoke_verifies, wiki.on) == (
        "mail", True, ("cloud",), True, ("onboard", "offboard"))
    chat = active_deliveries(second)["chat"]
    assert (chat.order, chat.needs_mail, chat.on) == (110, False,
                                                      ("onboard", "offboard", "retire"))


@pytest.mark.parametrize("old, new, problem", [
    ("{order: 130, needs: [cloud],", "{order: 110, needs: [cloud],",
     "delivery wiki-account: needs cloud, which runs later (order 120)"),
    ("{order: 130, needs: [cloud],", "{order: 120, needs: [],",
     "delivery wiki-account: order 120 is delivery cloud's"),
    ("{order: 130, needs: [cloud],", "{order: 130, needs: [home],",
     "delivery wiki-account: needs home, which no active type declares"),
    ("on: [onboard, offboard],\n                   revoke",
     "on: [hire],\n                   revoke",
     "delivery wiki-account: on hire not one of offboard, onboard, retire"),
    ("keyed_by: mail,", "keyed_by: phone,", "delivery wiki-account: keyed_by 'phone' is not"),
])
def test_bad_delivery_contracts_are_refused(copy, old, new, problem):
    copy.replace("catalogue/service-types.yml", old, new)
    fails(copy, problem)


def test_person_slots_by_backend(site, second):
    refs = {d.ref: d.slot for d in derive(site)[0]}
    assert refs["person/alice/initial-password"].params == {"alphabet": "grouped"}
    assert refs["person/alice/bundle-salt"].generator == "token"
    # bob has left: nothing is generated for him (ruling 13), his certificate stays.
    assert {r for r in refs if r.startswith("person/bob/")} == {"person/bob/certificate"}
    assert (refs["person/alice/certificate"].kind, refs["person/alice/certificate"].gate) == (
        "record", "mint")
    # The automation key: an estate takes them and alice's profile switches it on.
    assert refs["person/alice/automation-key"].required is False
    assert "person/bob/automation-key" not in refs
    assert not any(r.startswith("person/") and r.endswith("/password") for r in refs)
    local = {d.ref for d in derive(second)[0]}
    assert {"person/carol/password", "person/dave/password"} <= local
    assert not any(r.endswith("/initial-password") for r in local)


def test_a_local_person_without_a_password_login_has_none(second_copy):
    # With no smb provider left, a key-only login needs no password slot.
    second_copy.replace("services.yml", "smbfiles:\n  type: smb\n  provided_by: {host: store}\n"
                        "  segments: [office]\n  params: {workgroup: SAMPLE}\n", "")
    second_copy.replace("storage.yml", text_between(second_copy, "storage.yml", "shares:"), "")
    second_copy.replace("persons.yml", "  login: key+password\n", "")
    refs = {d.ref for d in derive(second_copy.load())[0]}
    assert "person/carol/password" not in refs and "person/dave/password" in refs


def text_between(copy, rel: str, start: str) -> str:
    text = (copy.root / rel).read_text()
    return text[text.index(start):]


def test_vpn_identities(site, second):
    assert vpn_identities(site, "remote") == ("admins", None)  # the converge expands it
    assert vpn_identities(second, "remote") == ("family", ("carol", "dave"))
    with pytest.raises(ModelError, match="segment office: no vpn segment with members"):
        vpn_identities(site, "office")


@pytest.mark.parametrize("old, new, problem", [
    ("remote:           # the VPN pool, gatewayed by the firewall\n  members: admins",
     "remote:           # the VPN pool, gatewayed by the firewall\n  members: operators",
     "segment remote: members operators is no identity group"),
    ("office:\n  egress: allow", "office:\n  members: team\n  egress: allow",
     "segment office: members name a vpn segment's identity group"),
])
def test_bad_vpn_members_are_refused(copy, old, new, problem):
    copy.replace("segments.yml", old, new)
    fails(copy, problem)


def test_hbac_is_declared_on_a_directory_site(site, copy):
    assert realm(site).hbac == "enforced"
    copy.replace("identity.yml", "  hbac: enforced\n", "")
    fails(copy, "identity.yml realm: hbac is enforced or allow-all on a directory site")


def test_allow_all_beside_an_unnamed_role_group_is_refused(copy):
    copy.replace("identity.yml", "  hbac: enforced\n", "  hbac: allow-all\n")
    copy.load()  # every profile's role group (team) is in an access rule
    copy.replace("identity.yml", "  bastion: [team, admins]\n", "  bastion: [admins]\n")
    copy.replace("identity.yml", "  workstation: [team, admins]\n", "  workstation: [admins]\n")
    fails(copy, "person profile staff: role group team is in no access rule; with hbac "
                "allow-all its members log in everywhere")


def test_estate_persons(site, second_copy):
    assert estate_persons(site, "lab") is None  # a directory site: the directory answers
    with pytest.raises(ModelError, match="no estate desk"):
        estate_persons(site, "desk")


def test_estate_persons_on_a_local_site(copy, sites_dir):
    # The example as a local site: its directory service gone, persons list their groups.
    copy.replace("services.yml", "directory:\n  type: identity\n  provided_by: {host: dir1}\n"
                 "  segments: [office]\n", "")
    text = (copy.root / "services.yml").read_text()  # an idp needs a directory: drop it
    start = text.index("login:\n  type: idp")
    (copy.root / "services.yml").write_text(text[:start] + text[text.index("\nbooking:\n",
                                                                           start) + 1:])
    copy.replace("services.yml", "      auth: {oidc: {groups: [team]}}", "      auth: none\n"
                 "      listen: office")
    copy.replace("identity.yml", "  ent-cloud: {tier: entitlement,", "  ent-cloud: {tier: "
                 "entitlement,")
    for group, gid in (("admins", 1100), ("team", 1101), ("files-users", 1102),
                       ("ent-remote", 1103)):
        copy.replace("identity.yml", f"  {group}: {{tier:", f"  {group}: {{gid: {gid}, tier:")
    copy.replace("identity.yml", "  directory-admins: {tier: builtin, gid: 1500}\n", "")
    copy.replace("persons.yml", "  profile: staff\n",
                 "  profile: staff\n  groups: [team, files-users, ent-cloud]\n")
    copy.replace("persons.yml", "  enabled: false\n", "  groups: [team]\n  uid: 10002\n"
                 "  enabled: false\n")
    copy.replace("identity.yml", "{kind: service, auth: [keytab],", "{kind: service, uid: 10100, "
                 "auth: [pubkey], pubkey: keys/desktops.pub,")
    copy.replace("identity.yml", "{kind: shared, shell: /bin/bash,", "{kind: shared, uid: 10101, "
                 "shell: /bin/bash,")
    copy.replace("identity.yml", "  id_range: {first: 1000, last: 199999}\n", "")
    copy.replace("identity.yml", "  hbac: enforced\n", "")
    site = copy.load()
    assert estate_persons(site, "lab") == (ProjectedPerson(
        "alice", 10001, 1600, "Alice Example", "alice@example.org",
        ("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKeyAlice alice@example.org",)),)


def test_a_person_without_a_login_gets_no_shell(second_copy):
    from fundament_model import local_users

    second_copy.replace("persons.yml", "  login: password\n", "  login: none\n")
    users = {u.name: u for u in local_users(second_copy.load(), "desk1")}
    assert users["dave"].shell == "/sbin/nologin" and users["carol"].shell == "/bin/bash"


def test_new_entities_have_stable_keys(site):
    from fundament_model import entity_keys

    keys = entity_keys(site)
    assert keys["example/estate/lab"] is site.cloud.estates["lab"]
    assert "example/relying-party/broker" in keys and "example/person-profile/staff" in keys


def test_a_retired_login_is_no_accounts_either(second_copy):
    second_copy.replace("identity.yml", "  media: {kind: shared,", "  erin: {kind: shared,")
    fails(second_copy, "account erin: the login is retired; it is never handed out again")


def _second_estate(copy):
    """A second estate, lab2, for ent-remote on its own tunnel; lab takes no keys."""
    copy.replace("cloud.yml", "    automation_keys: true\n", "")
    text = (copy.root / "cloud.yml").read_text()
    block = text[text.index("  lab:\n"):]
    copy.append("cloud.yml", block.replace("  lab:\n", "  lab2:\n")
                .replace("    group: ent-cloud\n", "    group: ent-remote\n")
                .replace("    tunnel: nodes\n", "    tunnel: nodes2\n")
                .replace("    endpoint: nodes-gw\n", "    endpoint: nodes2-gw\n")
                + "    automation_keys: true\n")
    copy.append("segments.yml", "nodes2:\n  role: node-tunnel\n  prefix: 198.51.100.96/27\n")
    copy.replace("identity.yml", "  ent-remote: {tier: entitlement,",
                 "  ent-remote: {gid: 1601, tier: entitlement,")
    (copy.root / "attachments/nodes2.yml").write_text(
        "1: {owner: anchor1, interface: wgm, static: true}\n"
        "2: {owner: spoke1, interface: wgc, static: true}\n")
    copy.append("hosts/anchor1.yml", "  - {name: wgm, type: wireguard}\n")
    copy.replace("hosts/spoke1.yml", "  - {name: wgb, type: wireguard}\n",
                 "  - {name: wgb, type: wireguard}\n  - {name: wgc, type: wireguard}\n")


def test_the_automation_key_follows_the_persons_estate(copy):
    _second_estate(copy)
    refs = {d.ref for d in derive(copy.load())[0]}
    assert "person/alice/automation-key" not in refs  # lab2 takes keys; alice is not in it
    copy.replace("people.yml", "    groups: [team, files-users, ent-cloud]",
                 "    groups: [team, files-users, ent-cloud, ent-remote]")
    refs = {d.ref for d in derive(copy.load())[0]}
    assert "person/alice/automation-key" in refs


def test_enforced_hbac_names_every_realm_member(copy):
    copy.replace("identity.yml", "  all: [admins]\n", "")
    # desk1 and jump keep their class rules; the file server had only `all`.
    fails(copy, "identity.yml access: with hbac enforced no rule names store, realm members "
                "nobody could log in on")


def test_a_departure_date_is_a_calendar_date(copy):
    copy.replace("persons.yml", "  left: 2026-09-30\n", '  left: "2026-13-45"\n')
    fails(copy, "person bob: left '2026-13-45' is no calendar date")


@pytest.mark.parametrize("rel, old, new, problem", [
    ("people.yml", "  - {uid: 1003, ", "  - {uid: 1003, login: zed, retired_on: 2026-02-01}\n"
     "  - {uid: 1003, ", "people.yml retired_uids: uid 1003 is listed twice"),
    ("identity.yml", "uid: 2100,", "uid: 2000,", "account runner: uid 2000 is group "
     "family's gid; a local user's private group would take it"),
    ("persons.yml", "  uid: 1002\n", "  uid: 2002\n",
     "person dave: uid 2002 is group ent-media's gid"),
])
def test_local_ids_stay_apart(second_copy, rel, old, new, problem):
    second_copy.replace(rel, old, new)
    fails(second_copy, problem)


def test_hbac_is_refused_without_a_directory(second_copy):
    data = second_copy.data("identity.yml")
    data["realm"] = {"ticket": {"max_life": "1h", "max_renew": "1d"}, "hbac": "enforced"}
    second_copy.write("identity.yml", data)
    fails(second_copy, "identity.yml realm: hbac is a directory's access control; a site "
                       "without one drops it")


def test_an_off_delivery_derives_no_slot(copy):
    # A profile with the cloud delivery off but its param on: the param is inert.
    people = copy.data("people.yml")
    visitor = people["profiles"]["visitor"]
    visitor["groups"] = [*visitor["groups"], "ent-cloud"]
    assert visitor["deliveries"].get("cloud") is False
    visitor["params"] = {**(visitor.get("params") or {}), "cloud": {"automation_key": True}}
    copy.write("people.yml", people)
    copy.append("persons.yml", "carl: {given: Carl, family: Example, profile: visitor}\n")
    refs = {d.ref for d in derive(copy.load())[0]}
    assert not any(r.startswith("person/carl/automation-key") for r in refs)
