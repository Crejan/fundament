"""hosted-dir: a hosted directory read over LDAP and an external issuer, on the invented
site example-hosted."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, idp_clients, load_site
from fundament_model.bindings import Lookup, bind_docs_portal, bind_ldap_client, bind_nfs_client
from fundament_model.people import backend, grants_on, infrastructure, local_users
from fundament_model.secret_slots import derive, run_slots


@pytest.fixture(scope="module")
def hosted(sites_dir):
    return load_site(sites_dir / "example-hosted")


def test_the_site_loads_without_persons(copy_hosted):
    (copy_hosted.root / "persons.yml").unlink()
    (copy_hosted.root / "people.yml").unlink()
    site = copy_hosted.load()
    assert backend(site) == "hosted-ldap"
    assert not site.persons
    assert local_users(site, "desk1") == []


def test_the_client_binding(hosted, copy_hosted):
    bound = bind_ldap_client(hosted, "desk1")
    assert bound["ldap_client_search_base"] == "dc=example,dc=org"
    assert bound["ldap_client_tls"] == Lookup("host/desk1/ldap-client")
    assert bound["ldap_client_access_groups"] == ["admins-it", "engineers"]
    assert bind_ldap_client(hosted, "docs")["ldap_client_access_groups"] == ["admins-it"]
    assert bound["ldap_client_mkhomedir"] is True
    storage = copy_hosted.data("storage.yml")
    storage["shares"]["shared-nfs"]["mount"]["path"] = "/home"
    storage["datasets"]["data/shared"]["homes"] = {"quota": "10G"}
    copy_hosted.write("storage.yml", storage)
    assert bind_ldap_client(copy_hosted.load(), "desk1")["ldap_client_mkhomedir"] is False


def test_a_service_that_reads_the_directory_is_admitted_to_infopipe(hosted, copy_hosted):
    """Without it the booking service can read no member of its estate's group."""
    assert bind_ldap_client(hosted, "docs")["ldap_client_infopipe_readers"] == []
    copy_hosted.write("catalogue/service-types.yml", {"indexer": {
        "description": "Reads persons' mail addresses.", "user_text": "Indexes.",
        "endpoints": {}, "units": [], "infopipe_readers": ["indexer"]}})
    services = copy_hosted.data("services.yml")
    services["indexer"] = {"type": "indexer", "provided_by": {"host": "docs"}}
    copy_hosted.write("services.yml", services)
    bound = bind_ldap_client(copy_hosted.load(), "docs")
    assert bound["ldap_client_infopipe_readers"] == ["indexer"]


def test_the_external_issuer_imports_secrets_and_gates_by_the_group_api(hosted):
    slots = {d.ref: d.slot.gate for d in derive(hosted)[0]}
    assert slots["host/desk1/ldap-client"] == "stop"
    assert slots["service/handbook/oidc-client-secret"] == "stop"
    assert slots["site/provider/workspace-sso/service-account"] == "stop"
    assert [c.id for c in idp_clients(hosted)] == ["handbook", "chat", "dashboards",
                                                     "portal-guest"]
    bound = bind_docs_portal(hosted, "docs")
    assert bound["docs_portal_oauth2_provider"] == "google"
    assert bound["docs_portal_allowed_groups"] == ["engineers@example.org"]


@pytest.mark.parametrize("old,new,problem", [
    ("uri: ldaps://ldap.example.org", "uri: ldap://ldap.example.org", "uri is ldaps://"),
    ("first: 10000", "first: 500", "id_range starts at 1000"),
    ("engineers: {tier: role, gid: 20001}", "engineers: {tier: role, gid: 70001}",
     "outside the directory's id range"),
])
def test_bad_hosted_entries_are_refused(copy_hosted, old, new, problem):
    rel = "identity.yml" if "gid" in old else "site.yml"
    copy_hosted.replace(rel, old, new)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy_hosted.load()


def test_persons_hold_no_groups(copy_hosted):
    copy_hosted.write("persons.yml", {"ann": {"given": "Ann", "family": "Sample",
                                              "groups": ["engineers"]}})
    with pytest.raises(ModelError, match="groups are the directory's"):
        copy_hosted.load()


_HOSTED = {"type": "hosted-ldap", "uri": "ldaps://ldap.example.org",
           "users": "ou=Users,dc=example,dc=org", "groups": "ou=Groups,dc=example,dc=org",
           "id_range": {"first": 10000, "last": 20000}}
_ISSUER = {"type": "oidc-issuer", "issuer": "https://accounts.example.org"}


@pytest.mark.parametrize("entry,problem", [
    (_HOSTED, "a hosted directory beside the directory service"),
    (_ISSUER, "an external issuer beside the idp service"),
])
def test_one_user_store_and_one_issuer(copy, entry, problem):
    data = copy.data("site.yml")
    data["providers"]["workspace"] = entry
    copy.write("site.yml", data)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_dashboards_and_console_sign_in_through_the_provider(hosted):
    from fundament_model.bindings import bind_grafana

    dash = next(c for c in idp_clients(hosted) if c.id == "dashboards")
    assert dash.redirect_uris == ("https://dash.example.org/login/google",)
    bound = bind_grafana(hosted, "docs")
    assert bound["grafana_oauth_provider"] == "google"
    assert bound["grafana_oauth_realm_url"] == ""


def test_onboard_and_offboard_inputs(hosted):
    from fundament_model.hosted import offboard_inputs, onboard_inputs

    on = onboard_inputs(hosted, "ann")
    assert (on["primary_email"], on["groups"], on["retired_uids"]) == (
        "ann@example.org", ["engineers@example.org"], [10001])
    assert on["key_ref"] == "site/provider/workspace-ldap/admin-key"
    revokes = offboard_inputs(hosted, "ann")["revokes"]
    assert [(r["service"], r["host"], r["by"]) for r in revokes] == [
        ("chat", "docs", "mail"), ("dashboards", "docs", "login")]


def test_a_portal_admits_the_domain_and_refuses_groups(copy_hosted):
    copy_hosted.replace("segments.yml", 'logout_return: "https://portal.example.org/bye"}',
                        'logout_return: "https://portal.example.org/bye", groups: [engineers]}')
    with pytest.raises(ModelError, match="puts Dex in front of the provider"):
        copy_hosted.load()


# infra-sudo: the operators' root on the infrastructure, and the AUTH_SYS client rule.

def test_the_operators_are_root_on_the_infrastructure_only(hosted):
    assert infrastructure(hosted) == ["docs"]
    assert "infra-root" in [g.name for g in grants_on(hosted, "docs")]
    assert "infra-root" not in [g.name for g in grants_on(hosted, "desk1")]
    assert bind_ldap_client(hosted, "docs")["ldap_client_grants"][0]["commands"] == ["ALL"]
    assert "grant infra-root: group admins-it runs every command as root on docs" \
        in hosted.findings


def test_a_root_group_of_the_server_may_mount_on_a_client(hosted):
    # it-admin runs fixed commands as anyone on desk1: no full root, no refusal.
    assert "it-admin" in [g.name for g in grants_on(hosted, "desk1")]
    assert "/srv/shared" in bind_nfs_client(hosted, "desk1")["nfs_client_mounts"]


_DESK_ROOT = ("  desk-root: {description: x, group: %s, commands: [ALL],\n"
              "              hosts: [workstation]}\n")


@pytest.mark.parametrize("old,new,problem", [
    ("commands: [ALL]", "commands: [ALL, /usr/bin/apt]", "it stands alone"),
    ("  admins-it: {tier: role, gid: 20002, watch: true}\n",
     "  admins-it: {tier: role, gid: 20002, watch: true}\n"
     "  keyholders: {tier: entitlement, gid: 20003}\n", None),
])
def test_bad_grants_are_refused(copy_hosted, old, new, problem):
    copy_hosted.replace("identity.yml", old, new)
    if problem is None:
        # An entitlement with root on the server and the client still refuses the mount.
        copy_hosted.append("identity.yml", _DESK_ROOT % "keyholders" + (
            "  keys-root: {description: x, group: keyholders, commands: [ALL],\n"
            "              hosts: [infrastructure]}\n"))
        problem = "desk1 mounts it, but grant desk-root gives a person root"
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy_hosted.load()


def test_a_group_without_root_on_the_server_may_not_mount(copy_hosted):
    copy_hosted.append("identity.yml", _DESK_ROOT % "engineers")
    with pytest.raises(ModelError, match="desk1 mounts it, but grant desk-root"):
        copy_hosted.load()


def test_the_operators_full_root_on_a_client_passes(copy_hosted):
    copy_hosted.append("identity.yml", _DESK_ROOT % "admins-it")
    assert "grant desk-root: group admins-it runs every command as root on desk1" \
        in copy_hosted.load().findings


def test_fixed_commands_as_root_are_no_root_for_the_client_rule(copy_hosted):
    copy_hosted.append("identity.yml", "  seat: {description: x, group: engineers,\n"
                       "         commands: [/usr/libexec/seat-claim], runas: root,\n"
                       "         hosts: [workstation]}\n")
    copy_hosted.load()


def test_infrastructure_is_no_class_name(copy_hosted):
    copy_hosted.write("catalogue/classes.yml",
                      {"infrastructure": {"description": "x", "implies": ["managed"]}})
    with pytest.raises(ModelError, match="class infrastructure: the name is a grant's"):
        copy_hosted.load()


# The mail alias <given>.<family> of a person on a hosted directory (name_alias).

def aliased(copy_hosted, persons: dict):
    """The hosted site stating name_alias, with `persons` as its rows."""
    copy_hosted.replace("site.yml", "    id_range: {first: 10000, last: 59999}\n",
                        "    id_range: {first: 10000, last: 59999}\n    name_alias: true\n")
    copy_hosted.write("persons.yml", persons)
    return copy_hosted


def row(given: str, family: str, **more) -> dict:
    return {"given": given, "family": family, **more}


DERIVED = [
    (("Ann", "Sample"), "ann.sample"),
    (("Jörg", "Müller"), "joerg.mueller"),
    (("Berthold", "Bäuml"), "berthold.baeuml"),
    (("ÄÖÜ", "Straße"), "aeoeue.strasse"),
    (("José", "Núñez"), "jose.nunez"),
    (("Zoë", "Ångström"), "zoe.angstroem"),
    (("Anna Maria", "Sample"), "anna-maria.sample"),
    (("Anna   Maria", "von  Sample"), "anna-maria.von-sample"),
    (("Jean-Luc", "Sample"), "jean-luc.sample"),
    ((" Ann ", "O'Brien"), "ann.obrien"),
    (("Ann", "O’Brien"), "ann.obrien"),
    # NFD input (a letter and its mark apart) is the same name.
    (("Jörg", "Sample"), "joerg.sample"),
]
REFUSED = [("Søren", "Sample"), ("Ann", "Smith.Jones"), ("Ann", "Smith_Jones"), ("李", "Wang"),
           ("Ann", "Sample-"), ("Ann", "-Sample"), ("Ann - Marie", "Sample"), ("Ann", "")]


@pytest.mark.parametrize("names,local", DERIVED)
def test_the_alias_of_a_name_is_derived_by_the_rule(names, local):
    from types import SimpleNamespace

    from fundament_model.hosted import alias_local

    assert alias_local(SimpleNamespace(given=names[0], family=names[1], alias=None)) == local


@pytest.mark.parametrize("names", REFUSED)
def test_a_name_outside_the_rule_gives_no_alias(names):
    from types import SimpleNamespace

    from fundament_model.hosted import alias_local

    assert alias_local(SimpleNamespace(given=names[0], family=names[1], alias=None)) is None


def test_a_name_that_gives_no_clean_alias_is_refused_at_load(copy_hosted):
    site = aliased(copy_hosted, {"sig": row("Søren", "Sample"), "ann": row("Ann", "Sample")})
    with pytest.raises(ModelError) as refusal:
        site.load()
    assert "person sig" in str(refusal.value) and "alias: in persons.yml" in str(refusal.value)
    assert "person ann" not in str(refusal.value)


def test_the_override_settles_a_name_outside_the_rule(copy_hosted):
    from fundament_model.hosted import onboard_inputs

    site = aliased(copy_hosted, {"sig": row("Søren", "Sample", alias="soeren.sample")}).load()
    assert onboard_inputs(site, "sig")["alias"] == "soeren.sample@example.org"


@pytest.mark.parametrize("alias", ["Soeren", "so eren", "soeren_s", "-soeren", "soeren.", ".a",
                                   "a..b", "a@example.org"])
def test_an_override_holds_the_character_rule_too(copy_hosted, alias):
    site = aliased(copy_hosted, {"sig": row("Søren", "Sample", alias=alias)})
    with pytest.raises(ModelError, match="person sig: alias"):
        site.load()


def test_an_override_without_the_option_is_refused(copy_hosted):
    copy_hosted.write("persons.yml", {"ann": row("Ann", "Sample", alias="ann")})
    with pytest.raises(ModelError, match=r"person ann: alias is the local part.*name_alias"):
        copy_hosted.load()


def test_the_option_is_a_flag(copy_hosted):
    site = aliased(copy_hosted, {"ann": row("Ann", "Sample")})
    site.replace("site.yml", "    name_alias: true\n", "    name_alias: yes please\n")
    with pytest.raises(ModelError, match="name_alias"):
        site.load()


def test_the_option_on_another_provider_is_refused(copy_hosted):
    copy_hosted.replace("site.yml", "    groups_api: google\n",
                        "    groups_api: google\n    name_alias: true\n")
    with pytest.raises(ModelError, match="name_alias"):
        copy_hosted.load()


def test_two_rows_never_claim_one_mail_alias(copy_hosted):
    # Two persons that derive one alias.
    site = aliased(copy_hosted, {"ann": row("Ann", "Sample"), "ann2": row("ann", "SAMPLE")})
    with pytest.raises(ModelError) as refusal:
        site.load()
    text = str(refusal.value)
    assert "person ann2: alias ann.sample@example.org is person ann's too" in text
    # The override is what settles it.
    site.write("persons.yml", {"ann": row("Ann", "Sample"),
                               "ann2": row("ann", "SAMPLE", alias="ann2.sample")})
    site.load()


@pytest.mark.parametrize("rows,problem", [
    # another person's primary address
    ({"bob": row("Bob", "Other", mail="ann.sample@example.org"), "ann": row("Ann", "Sample")},
     "person ann: alias ann.sample@example.org is person bob's address"),
    # a group's address at the provider
    ({"cy": row("Cy", "Third", alias="engineers")},
     "person cy: alias engineers@example.org is the address of group engineers"),
    # the provider's admin
    ({"cy": row("Cy", "Third", alias="admin")},
     "person cy: alias admin@example.org is the admin_email of provider workspace-ldap"),
])
def test_an_alias_that_is_taken_by_something_else_is_refused(copy_hosted, rows, problem):
    with pytest.raises(ModelError, match=re.escape(problem)):
        aliased(copy_hosted, rows).load()


def test_an_alias_equal_to_the_persons_own_primary_address_is_no_collision(copy_hosted):
    from fundament_model.hosted import onboard_inputs

    site = aliased(copy_hosted, {"ann": row("Ann", "Sample", mail="ann.sample@example.org")}).load()
    assert onboard_inputs(site, "ann")["alias"] is None


def test_a_site_without_the_option_has_no_alias(hosted):
    from fundament_model.hosted import onboard_inputs, person_alias

    assert person_alias(hosted, "ann") is None and onboard_inputs(hosted, "ann")["alias"] is None


def test_the_option_gives_the_onboarding_the_alias_and_the_people_page_shows_it(copy_hosted):
    from fundament_cli import doc
    from fundament_model.hosted import onboard_inputs

    site = aliased(copy_hosted, {"ann": row("Ann", "Sample")}).load()
    assert onboard_inputs(site, "ann")["alias"] == "ann.sample@example.org"
    page = "".join(doc.GENERATORS["services"](doc.environment(), site).values())
    assert "Mail alias" in page and "ann.sample@example.org" in page


def test_a_site_without_the_option_has_no_alias_column(hosted):
    from fundament_cli import doc

    pages = doc.GENERATORS["services"](doc.environment(), hosted)
    assert "Mail alias" not in "".join(pages.values())


def test_a_host_presents_exactly_the_ldap_client_the_model_states(copy_hosted):
    """A host on a shared client reads that client's site-wide slot and has none of its own; a
    host not on one keeps its own; a host stated on two clients is refused."""
    spec = copy_hosted.data("site.yml")
    ldap = spec["providers"]["workspace-ldap"]
    ldap["shared_clients"] = {"user-machines": {"hosts": ["desk1"]}}
    copy_hosted.write("site.yml", spec)
    site = copy_hosted.load()
    slots, shared, _ = derive(site)
    refs = {d.ref for d in slots}
    assert shared == {"host/desk1/ldap-client": "site/ldap-client/user-machines"}
    assert "site/ldap-client/user-machines" in refs and "host/desk1/ldap-client" not in refs
    assert "host/docs/ldap-client" in refs
    gated = set(run_slots(site, ["desk1"]))
    assert "site/ldap-client/user-machines" in gated and "host/desk1/ldap-client" not in gated
    gated = set(run_slots(site, ["docs"]))
    assert "host/docs/ldap-client" in gated and "site/ldap-client/user-machines" not in gated
    ldap["shared_clients"]["others"] = {"hosts": ["desk1", "docs"]}
    copy_hosted.write("site.yml", spec)
    with pytest.raises(ModelError, match="desk1 is on the client user-machines too"):
        copy_hosted.load()
