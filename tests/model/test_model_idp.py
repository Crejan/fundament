"""The IdP: its type, binding, issuer, federation, clients, flows and slots."""

from __future__ import annotations

import re

import pytest

from fundament_model import (
    ModelError,
    all_flows,
    idp_clients,
    idp_federation,
    idp_issuer,
    idp_noninteractive,
    idp_recovery_group,
    product_catalogue,
)
from fundament_model.entities import MANAGED_MARKER
from fundament_model.secret_slots import derive


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_the_product_idp_type():
    idp = product_catalogue().service_types["idp"]
    assert (idp.own_auth, idp.trusts_proxy, idp.tier) == (True, True, "identity")
    assert [e.name for e in idp.endpoints] == ["http", "management"]
    assert {s.slot.key for s in idp.secrets} == {"db-password", "admin-password",
                                                 "bootstrap-password"}
    assert idp.accounts["idp-bind"].kind == "bind"
    assert idp.params["browser_flow"].required and idp.params["offline_max"].required
    assert idp.params["federation"].default == {"full_sync": 60, "cache_lifespan": 3600,
                                               "connect_timeout": 5, "read_timeout": 10}
    assert idp.publish_defaults["listen_only"] == ("/admin",)
    assert product_catalogue().service_types["identity"].directory == {
        "users": "cn=users,cn=accounts", "groups": "cn=groups,cn=accounts",
        "roles": ("read-only",)}
    assert "admin-cli" in idp.clients["reserved"]
    assert "realm-admin" not in idp.clients["service_account_roles"]


def test_the_binding(site):
    params = site.services["login"].params
    assert params["webauthn"]["rp_id"] == "example.org"
    assert params["webauthn"]["algorithms"] == ["ES256", "RS256"]  # the record's default
    assert params["federation"]["read_timeout"] == 20 and params["federation"]["full_sync"] == 60
    assert idp_recovery_group(site) == "ent-recovery"


def test_issuer_and_federation(site):
    issuer = idp_issuer(site)
    assert (issuer.url, issuer.account_url, issuer.realm) == (
        "https://id.example.org/realms/example",
        "https://id.example.org/realms/example/account", "example")
    fed = idp_federation(site)
    assert (fed.url, fed.base_dn, fed.users_dn) == (
        "ldaps://dir1.office.example.org:636", "dc=example,dc=org",
        "cn=users,cn=accounts,dc=example,dc=org")
    assert (fed.bind_account, fed.bind_ref) == ("idp-bind", "account/idp-bind/password")
    assert "team" in fed.groups


def test_the_site_without_an_idp_has_no_issuer(second):
    with pytest.raises(ModelError, match="no idp service"):
        idp_issuer(second)
    assert idp_clients(second) == []


def test_clients(site):
    by_id = {c.id: c for c in idp_clients(site)}
    assert set(by_id) == {"proxy", "wiki", "portal-guest", "urn:example:broker", "partner-app"}
    assert all(c.attributes == {MANAGED_MARKER: "true"} for c in by_id.values())
    gate = by_id["proxy"]
    assert gate.redirect_uris == ("https://wiki.example.org/oauth2/callback",
                                  "https://docs.example.org/oauth2/callback")
    assert gate.secret_ref == "service/proxy/oidc-client-secret" and gate.groups_claim
    wiki = by_id["wiki"]
    assert (wiki.redirect_uris, wiki.confidential, wiki.service_account_roles) == (
        ("https://wiki.example.org/oidc/callback",), True, ())
    portal = by_id["portal-guest"]
    assert portal.post_logout_uris == ("https://portal.example.org/bye",)
    assert portal.secret_ref == "site/portal/guest/oidc-client-secret"
    broker = by_id["urn:example:broker"]
    assert (broker.protocol, broker.secret_ref, broker.saml["groups"]) == ("saml", None, "all")
    assert by_id["partner-app"].secret_ref == "site/relying-party/partner/client-secret"


def test_a_public_client_with_a_wildcard(copy):
    copy.replace("catalogue/service-types.yml",
                 "backchannel_logout: false, session_revoke: {by: mail}}",
                 "backchannel_logout: true, public: true, wildcard_redirect: true,\n"
                 "        logout_return: /bye}")
    wiki = next(c for c in idp_clients(copy.load()) if c.id == "wiki")
    assert (wiki.confidential, wiki.secret_ref, wiki.redirect_uris) == (
        False, None, ("https://wiki.example.org/*",))
    assert wiki.post_logout_uris == ("https://wiki.example.org/bye",)
    refs = {d.ref for d in derive(copy.load())[0]}
    assert "service/wiki/oidc-client-secret" not in refs  # a public client has no secret


def test_a_service_account_is_confidential_with_the_idps_roles(copy):
    old = "backchannel_logout: false, session_revoke: {by: mail}}"
    copy.replace("catalogue/service-types.yml", old,
                 old[:-1] + ", service_account: {roles: [view-users]}}")
    wiki = next(c for c in idp_clients(copy.load()) if c.id == "wiki")
    assert (wiki.confidential, wiki.service_account_roles) == (True, ("view-users",))
    copy.replace("catalogue/service-types.yml", "roles: [view-users]", "roles: [realm-admin]")
    fails(copy, "service type wiki sso service_account: realm-admin not among the idp's "
                "service account roles")
    copy.replace("catalogue/service-types.yml", "service_account:", "public: true, "
                 "service_account:")
    fails(copy, "service type wiki sso: a service_account needs a confidential client; drop "
                "public")


def test_noninteractive_accounts(site):
    assert idp_noninteractive(site) == ("demo", "idp-bind", "svc-bind", "svc-desktops",
                                        "wiki-bind")


def test_the_federation_flow(site):
    flow = next(f for f in all_flows(site) if f.name == "idp-federation")
    assert (flow.source.name, flow.target.name, flow.hosts, flow.endpoints, flow.origin) == (
        "store", "directory", ("dir1",), ("ldaps",), "idp-federation")


@pytest.mark.parametrize("old, new, problem", [
    ("    recovery_group: ent-recovery\n", "",
     "service login: browser_flow passkey-only needs a recovery_group"),
    ("    recovery_group: ent-recovery\n", "    recovery_group: admins\n",
     "service login: recovery_group admins is no entitlement group"),
    ("    webauthn: {rp_id: example.org, display_name: Example}\n",
     "    webauthn: {rp_id: example.net}\n",
     "service login: webauthn rp_id example.net is neither the idp's public name"),
    ("    browser_flow: passkey-only\n", "",
     "service login: param browser_flow is required (enum, no default)"),
    ("    offline_max: 60d\n", "", "service login: param offline_max is required"),
    ("    webauthn: {rp_id: example.org, display_name: Example}\n",
     "    webauthn: {display_name: Example}\n", "service login: param webauthn"),
    ("    - {names: [id], via: proxy, endpoint: http, auth: none}\n",
     "    - {names: [id], via: proxy, endpoint: http, auth: none, listen: office}\n",
     "service login: an idp needs a public publication"),
])
def test_bad_idp_bindings_are_refused(copy, old, new, problem):
    copy.replace("services.yml", old, new)
    fails(copy, problem)


def test_the_recovery_group_is_no_login_right(copy):
    # An entitlement never decides a login: the identity check refuses it in access.
    copy.replace("identity.yml", "  bastion: [team, admins]",
                 "  bastion: [team, admins, ent-recovery]")
    fails(copy, "identity access bastion: ent-recovery is a entitlement group")


def test_no_profile_seeds_the_recovery_group(copy):
    copy.replace("people.yml", "    groups: [team, files-users, ent-cloud]",
                 "    groups: [team, files-users, ent-cloud, ent-recovery]")
    fails(copy, "person profile staff: ent-recovery is the IdP's recovery group")


def test_an_idp_needs_a_directory(second_copy):
    second_copy.append("services.yml", "login:\n  type: idp\n  provided_by: {host: store}\n"
                       "  params: {realm: home, browser_flow: password, offline_max: 30d,\n"
                       "           webauthn: {rp_id: example.net}, sessions: {max: 8h, "
                       "idle: 1h}}\n")
    fails(second_copy, "service login: an idp federates a directory; this site has local users")


def test_one_idp_per_site(copy):
    text = (copy.root / "services.yml").read_text()
    block = text[text.index("login:\n"):text.index("\nbooking:\n") + 1]
    copy.append("services.yml", block.replace("login:\n", "login2:\n").replace("names: [id]",
                                                                               "names: [id2]"))
    fails(copy, "services login, login2: one idp per site")


@pytest.mark.parametrize("old, new, problem", [
    ("backchannel_logout: false, session_revoke: {by: mail}}", "backchannel_logout: false}",
     "service type wiki sso: session_revoke {by: mail|login} is stated exactly where "
     "backchannel_logout is false"),
    ("backchannel_logout: false, session_revoke: {by: mail}}",
     "backchannel_logout: true, session_revoke: {by: mail}}",
     "is stated exactly where backchannel_logout is false"),
    ("session_revoke: {by: mail}}", "session_revoke: {by: phone}}",
     "service type wiki sso session_revoke: by 'phone' is not one of login, mail"),
    ("callback: /oidc/callback,", "callback: oidc/callback,",
     "service type wiki sso: callback oidc/callback is a path"),
    ("sso: {protocol: oidc,", "sso: {protocol: saml,",
     "service type wiki sso: protocol 'saml' is not one of oidc"),
])
def test_bad_sso_blocks_are_refused(copy, old, new, problem):
    copy.replace("catalogue/service-types.yml", old, new)
    fails(copy, problem)


def test_an_sso_service_needs_a_publication(copy):
    text = (copy.root / "services.yml").read_text()
    start = text.index("  publish:\n    - names: [wiki]")
    end = text.index("metrics:\n", start)
    (copy.root / "services.yml").write_text(text[:start] + text[end:])
    fails(copy, "service wiki: its type declares sso, but it has no publication")


@pytest.mark.parametrize("old, new, problem", [
    ("    acs: https://broker.example.net/acs\n", "",
     "relying party broker: a saml party states acs and entity_id"),
    ("    groups: [team]\n", "    groups: [partners]\n",
     "relying party partner: no identity group partners"),
    ("    client_id: partner-app\n", "    client_id: \"urn:example:broker\"\n",
     "idp client urn:example:broker: two clients derive this id"),
    ("    protocol: oidc\n    client_id: partner-app", "    protocol: ws-fed\n"
     "    client_id: partner-app", "relying party partner: protocol 'ws-fed' is not one of"),
])
def test_bad_relying_parties_are_refused(copy, old, new, problem):
    copy.replace("identity.yml", old, new)
    fails(copy, problem)


def test_a_portal_wildcard_is_refused(copy):
    copy.replace("segments.yml", 'origin: "https://portal.example.org"',
                 'origin: "https://portal.example.org/*"')
    fails(copy, "idp client portal-guest: a wildcard redirect is for a type that declares one")


def test_an_oidc_gate_needs_an_idp(second_copy):
    second_copy.append("services.yml", "front:\n  type: reverse-proxy\n  provided_by: {host: "
                       "jump}\n  segments: [office]\nmedia:\n  type: http-app\n  provided_by: "
                       "{host: store}\n  segments: [backend]\n  publish:\n    - {names: "
                       "[media], via: front, endpoint: https, upstream_tls: internal-ca,\n"
                       "       auth: {oidc: {groups: [family]}}}\n")
    fails(second_copy, "service front: gates a publication with auth oidc, but the site has no "
                       "idp service")


@pytest.mark.parametrize("old, new, problem", [
    ("    rate_limit: {paths: [/realms], class: auth}", "    rate_limit: {paths: [/realms], "
     "class: fast}", "service type idp publish_defaults rate_limit: class 'fast' is not one"),
    ("    listen_only: [/admin]", "    listen_only: /admin",
     "service type idp publish_defaults: listen_only is not a list of names"),
])
def test_bad_publish_defaults_are_refused(old, new, problem, tmp_path):
    from fundament_model._check import Check
    from fundament_model.catalogue import PRODUCT, _layer

    for name in ("service-types.yml", "classes.yml", "profiles.yml"):  # roles: collections/
        (tmp_path / name).write_text((PRODUCT / name).read_text())
    text = (tmp_path / "service-types.yml").read_text()
    assert old in text
    (tmp_path / "service-types.yml").write_text(text.replace(old, new))
    c = Check()
    _layer(c, tmp_path, required=True)
    assert any(problem in p for p in c.problems), c.problems


def test_idp_slots(site):
    refs = {d.ref: d.slot for d in derive(site)[0]}
    assert refs["service/login/bootstrap-password"].generator == "password"
    assert refs["service/wiki/oidc-client-secret"].generator == "token"
    assert refs["site/relying-party/partner/client-secret"].gate == "stop"
    assert "site/relying-party/broker/client-secret" not in refs  # saml: no secret


def _wiki_on_store(copy):
    copy.replace("services.yml", "  type: wiki\n  provided_by: {host: jump}",
                 "  type: wiki\n  provided_by: {host: store}")
    copy.replace("services.yml", "      endpoint: https\n", "      endpoint: https\n"
                 "      upstream_tls: internal-ca\n")


def test_a_client_off_the_front_reaches_it(copy):
    _wiki_on_store(copy)
    (flow,) = [f for f in all_flows(copy.load()) if f.origin == "oidc"]
    assert (flow.name, flow.source.name, flow.target.name, flow.hosts, flow.endpoints) == (
        "oidc-wiki", "store", "proxy", ("jump",), ("https",))


def test_one_client_flow_per_host_when_the_idp_publishes_itself(copy):
    # The IdP on store publishes itself; wiki and the gating proxy both sit on jump.
    copy.replace("services.yml", "    - {names: [id], via: proxy, endpoint: http, auth: none}",
                 "    - {names: [id], via: self, endpoint: http, auth: none}")
    flows = [f for f in all_flows(copy.load()) if f.origin == "oidc"]
    assert [(f.name, f.source.name, f.target.name, f.endpoints) for f in flows] == [
        ("oidc-wiki", "jump", "login", ("http",))]


def test_an_oidc_party_carries_its_redirect_uris(site):
    partner = next(c for c in idp_clients(site) if c.id == "partner-app")
    assert (partner.protocol, partner.redirect_uris) == (
        "oidc", ("https://partner.example.net/callback",))


@pytest.mark.parametrize("old, new, problem", [
    ("    redirect_uris: [https://partner.example.net/callback]\n", "",
     "relying party partner: an oidc party states redirect_uris"),
    ("    redirect_uris: [https://partner.example.net/callback]\n",
     "    redirect_uris: [http://partner.example.net/callback]\n",
     "relying party partner: http://partner.example.net/callback is not an https URL"),
    ("    client_id: partner-app\n", "    client_id: partner-app\n    acs: https://x.example.net\n",
     "relying party partner: acs are a saml party's"),
    ("    acs: https://broker.example.net/acs\n", "    acs: http://broker.example.net/acs\n",
     "relying party broker: http://broker.example.net/acs is not an https URL"),
    ("    acs: https://broker.example.net/acs\n", "    acs: not a url\n",
     "relying party broker: not a url is not an https URL"),
    ("    client_id: partner-app\n", "    client_id: admin-cli\n",
     "idp client admin-cli (relying-party): the id of one of the engine's built-in clients"),
    ("    group: admins\n    commands: [/usr/bin/journalctl]",
     "    group: ent-recovery\n    commands: [/usr/bin/journalctl]",
     "grant journal: group ent-recovery is the idp's recovery group; it holds no grant"),
])
def test_bad_relying_parties_and_recovery_grants_are_refused(copy, old, new, problem):
    copy.replace("identity.yml", old, new)
    fails(copy, problem)


def test_a_derived_client_may_not_take_a_built_in_id(copy):
    # The sso client takes the service's name: a wiki service named `account`.
    text = (copy.root / "services.yml").read_text()
    assert text.count("\nwiki:\n") == 1
    (copy.root / "services.yml").write_text(text.replace("\nwiki:\n", "\naccount:\n"))
    for rel in ("policy.yml", "services.yml"):
        body = (copy.root / rel).read_text()
        (copy.root / rel).write_text(body.replace("{service: wiki}", "{service: account}"))
    with pytest.raises(ModelError, match=re.escape(
            "idp client account (sso): the id of one of the engine's built-in clients")):
        copy.load()
