"""hosted-dir: a hosted directory read over LDAP and an external issuer, on the invented
site example-hosted."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, idp_clients, load_site
from fundament_model.bindings import Lookup, bind_docs_portal, bind_ldap_client
from fundament_model.people import backend, local_users
from fundament_model.secret_slots import derive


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


def test_the_client_binding(hosted):
    bound = bind_ldap_client(hosted, "desk1")
    assert bound["ldap_client_search_base"] == "dc=example,dc=org"
    assert bound["ldap_client_tls"] == Lookup("host/desk1/ldap-client")
    assert bound["ldap_client_access_groups"] == ["admins-it", "engineers"]
    assert bind_ldap_client(hosted, "docs")["ldap_client_access_groups"] == ["admins-it"]


def test_the_external_issuer_imports_secrets_and_gates_by_the_group_api(hosted):
    slots = {d.ref: d.slot.gate for d in derive(hosted)[0]}
    assert slots["host/desk1/ldap-client"] == "stop"
    assert slots["service/handbook/oidc-client-secret"] == "stop"
    assert slots["site/provider/workspace-sso/service-account"] == "stop"
    assert [c.id for c in idp_clients(hosted)] == ["handbook", "dashboards",
                                                     "portal-guest"]
    bound = bind_docs_portal(hosted, "docs")
    assert bound["docs_portal_oauth2_provider"] == "google"
    assert bound["docs_portal_allowed_groups"] == ["engineers@example.org"]


@pytest.mark.parametrize("old,new,problem", [
    ("uri: ldaps://ldap.example.org", "uri: ldap://ldap.example.org", "uri is ldaps://"),
    ("first: 10000", "first: 500", "id_range starts at 1000"),
    ("    admin_email: admin@example.org\n", "", "groups_api google needs admin_email"),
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
        ("dashboards", "docs", "login")]


def test_a_portal_admits_the_domain_and_refuses_groups(copy_hosted):
    copy_hosted.replace("segments.yml", 'logout_return: "https://portal.example.org/bye"}',
                        'logout_return: "https://portal.example.org/bye", groups: [engineers]}')
    with pytest.raises(ModelError, match="puts Dex in front of the provider"):
        copy_hosted.load()
