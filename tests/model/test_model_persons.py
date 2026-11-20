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
     "    deliveries: {cloud: false, wiki-account: false, pager: true}",
     "person profile visitor: no type declares delivery pager"),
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


@pytest.mark.parametrize("old, new, problem", [
    ("  uid: 1002\n", "  uid: 1003\n", "person dave: uid 1003 is retired (erin)"),
    ("dave:\n", "erin:\n", "person erin: the login is retired"),
])
def test_retired_ids_are_never_handed_out(second_copy, old, new, problem):
    second_copy.replace("persons.yml", old, new)
    fails(second_copy, problem)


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
    # bob has left: nothing is generated for him, his certificate stays.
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


def test_estate_persons(site, second_copy):
    assert estate_persons(site, "lab") is None  # a directory site: the directory answers
    with pytest.raises(ModelError, match="no estate desk"):
        estate_persons(site, "desk")


def test_hbac_is_refused_without_a_directory(second_copy):
    data = second_copy.data("identity.yml")
    data["realm"] = {"ticket": {"max_life": "1h", "max_renew": "1d"}, "hbac": "enforced"}
    second_copy.write("identity.yml", data)
    fails(second_copy, "identity.yml realm: hbac is a directory's access control; a site "
                       "without one drops it")


