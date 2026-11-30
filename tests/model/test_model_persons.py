"""The people section: persons, person profiles, delivery contracts, person slots,
VPN identities, the realm's HBAC fact, the estate projection."""

from __future__ import annotations

import re

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa

from fundament_model import (
    ModelError,
    active_deliveries,
    approval_principals,
    approval_signers,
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


# A local site locks the account of a retired row on every converged host.
@pytest.mark.parametrize("uid, login, problem", [
    (1003, "runner", "account runner: the login is retired"),
    (2100, "erin", "account runner: uid 2100 is retired (erin)"),
    (1003, "idp-bind", "account idp-bind: the login is retired"),  # its type is not active here
    (1003, "cert-push", "people.yml retired_uids: cert-push is a system login or a product's"),
    (1003, "keycloak", "people.yml retired_uids: keycloak is a system login or a product's"),
    (65534, "nobody", "people.yml retired_uids: nobody is a system login or a product's"),
    (1003, "root", "people.yml retired_uids: root is a system login or a product's"),
    (999, "erin", "people.yml retired uid 0: uid 999 is outside 1000"),
])
def test_a_retired_row_is_a_persons(second_copy, uid, login, problem):
    second_copy.replace("people.yml", "{uid: 1003, login: erin,", f"{{uid: {uid}, login: {login},")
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


def _public(kind: str = "ed25519", comment: str = "") -> str:
    """A throwaway key's public line; the private half never leaves memory."""
    private = {"ed25519": lambda: ed25519.Ed25519PrivateKey.generate(),
               "p256": lambda: ec.generate_private_key(ec.SECP256R1()),
               "rsa": lambda: rsa.generate_private_key(65537, 2048)}[kind]()
    line = private.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                             serialization.PublicFormat.OpenSSH).decode()
    return f"{line} {comment}".rstrip()


def _approval_keys(*lines: str) -> dict:
    return {p: {"key": k, "verified_on": "2026-11-10"} for p, k in zip(
        ("confirmed", "automatic", "delegation", "connection"), lines, strict=False)}


def test_a_persons_approval_keys_are_four_different_keys_and_no_login_key(copy):
    persons = copy.data("persons.yml")
    login = _public()
    persons["alice"]["keys"] = [{"key": login}]
    four = [_public(), _public("p256"), _public(), _public("p256")]
    cases = [
        (_approval_keys(*four[:3]), "person alice approval_keys: missing connection"),
        ({**_approval_keys(*four), "signing": {"key": _public()}},
         "person alice approval_keys: unknown key(s) signing"),
        (_approval_keys(*four[:3], _public("rsa")),
         "person alice approval_keys connection: type ssh-rsa is not one the approval system "
         "certifies"),
        (_approval_keys(*four[:3], "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKey"),
         "person alice approval_keys connection: 'ssh-ed25519 AAAAC3NzaC1l'... "
         "is not an OpenSSH public key line"),
        # One key under two purposes, told apart by type and blob, not by the comment.
        (_approval_keys(*four[:3], four[0] + " laptop"),
         "person alice approval_keys connection: the same key as confirmed"),
        (_approval_keys(*four[:3], login + " other"),
         "person alice approval_keys connection: the same key as person alice's login key"),
    ]
    for keys, problem in cases:
        persons["alice"]["approval_keys"] = keys
        copy.write("persons.yml", persons)
        fails(copy, problem)
    # A disabled person's keys count; and so does a public half the site holds.
    persons["alice"]["approval_keys"] = _approval_keys(*four)
    persons["bob"]["approval_keys"] = _approval_keys(_public(), _public(), _public(), four[2])
    copy.write("persons.yml", persons)
    fails(copy, "person bob approval_keys connection: the same key as person alice's approval "
                "key delegation")
    persons["bob"]["approval_keys"] = _approval_keys(*[_public() for _ in range(4)])
    copy.write("persons.yml", persons)
    held = copy.root / "public" / "site" / "automation-key.pub"
    held.parent.mkdir(parents=True, exist_ok=True)
    held.write_text(four[3] + "\n")
    fails(copy, "person alice approval_keys connection: the same key as the automation key")


def test_approval_signers_give_each_enabled_persons_certified_keys_by_login(copy):
    persons = copy.data("persons.yml")
    alice = [_public(), _public("p256"), _public(), _public()]
    persons["alice"]["approval_keys"] = _approval_keys(*alice)
    persons["bob"]["approval_keys"] = _approval_keys(*[_public() for _ in range(4)])
    copy.write("persons.yml", persons)
    site = copy.load()
    assert site.persons["alice"].approval_keys["connection"].verified_on == "2026-11-10"
    # bob has left: his keys load and are certified no more.
    assert approval_signers(site) == [
        {"login": "alice", "keys": {"confirmed": alice[0], "automatic": alice[1]}}]
    assert approval_principals("alice") == ("alice:confirmed", "alice:automatic")


def test_hbac_is_refused_without_a_directory(second_copy):
    data = second_copy.data("identity.yml")
    data["realm"] = {"ticket": {"max_life": "1h", "max_renew": "1d"}, "hbac": "enforced"}
    second_copy.write("identity.yml", data)
    fails(second_copy, "identity.yml realm: hbac is a directory's access control; a site "
                       "without one drops it")


