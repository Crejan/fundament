"""hosted-dir: a hosted directory read over LDAP and an external issuer, on the invented
site example-hosted."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import jinja2
import pytest

from fundament_model import ModelError, idp_clients, load_site
from fundament_model.bindings import Lookup, bind_docs_portal, bind_ldap_client, bind_nfs_client
from fundament_model.hosted import unprivileged_client_findings
from fundament_model.load_identity import check_identity
from fundament_model.people import backend, grants_on, infrastructure, local_users
from fundament_model.secret_slots import derive, run_slots

ROLE = (Path(__file__).resolve().parents[2]
        / "collections/ansible_collections/fundament/linux/roles/ldap_client")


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
])
def test_bad_hosted_entries_are_refused(copy_hosted, old, new, problem):
    copy_hosted.replace("site.yml", old, new)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy_hosted.load()


def test_hosted_group_gid_is_refused_outside_a_booking_estate(copy_hosted, sites_dir):
    copy_hosted.replace("identity.yml", "engineers: {tier: role}",
                        "engineers: {tier: role, gid: 20001}")
    with pytest.raises(ModelError, match=r"identity group engineers: .*remove its gid"):
        copy_hosted.load()
    # The estate's group alone keeps one, outside the uid range; an estate is real data
    # of the example site, grafted on the hosted site's identity.
    site = load_site(sites_dir / "example-hosted")
    estate = replace(load_site(sites_dir / "example").cloud.estates["lab"], group="engineers")
    for gid, inside in ((70001, False), (10500, True)):
        groups = {**site.identity.groups, "engineers": replace(site.identity.groups["engineers"],
                                                               gid=gid)}
        grafted = replace(site, identity=replace(site.identity, groups=groups),
                          cloud=replace(site.cloud, estates={"lab": estate}))
        found = [p for p in check_identity(grafted, "hosted-ldap") if "group engineers" in p]
        assert bool(found) == inside
        assert not inside or "inside the id range 10000-59999" in found[0]


def test_ldap_client_admits_group_numbers_above_the_uid_range(hosted):
    """The provider's group numbers lie far above the uid range: SSSD gets no upper limit."""
    bound = bind_ldap_client(hosted, "desk1")
    assert "ldap_client_max_id" not in bound
    template = jinja2.Environment(undefined=jinja2.StrictUndefined).from_string(
        (ROLE / "templates/sssd.conf.j2").read_text())
    conf = template.render(**bound, ldap_client_domain="example.org",
                           ldap_client_cacert="/etc/ssl/ca.pem", ldap_client_cache_timeout=600,
                           ldap_client_offline_days=30)
    assert re.findall(r"(?m)^min_id = (\d+)$", conf) == ["10000"]
    assert not re.search(r"(?m)^max_id", conf)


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
        "ann.sample@example.org", ["engineers@example.org"], [10001])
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
    ("  admins-it: {tier: role, watch: true}\n",
     "  admins-it: {tier: role, watch: true}\n"
     "  keyholders: {tier: entitlement}\n", None),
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


# A person's one address on a hosted directory: <given>.<family>@<base domain>.

def rows(copy_hosted, persons: dict):
    """The hosted site with `persons` as its rows."""
    copy_hosted.write("persons.yml", persons)
    return copy_hosted


def row(given: str, family: str, **more) -> dict:
    return {"given": given, "family": family, **more}


DERIVED = [
    (("Ann", "Sample"), "ann.sample"),
    (("Jörg", "Müller"), "joerg.mueller"),
    (("Berta", "Häuser"), "berta.haeuser"),
    (("ÄÖÜ", "Straße"), "aeoeue.strasse"),
    (("José", "Núñez"), "jose.nunez"),
    (("Zoë", "Ångström"), "zoe.angstroem"),
    (("Anna Maria", "Sample"), "anna-maria.sample"),
    (("Anna   Maria", "von  Sample"), "anna-maria.von-sample"),
    (("Jean-Luc", "Sample"), "jean-luc.sample"),
    ((" Ann ", "O'Brien"), "ann.obrien"),
    (("Ann", "O’Brien"), "ann.obrien"),
    # NFD input (a letter and its mark apart) is the same name.
    (("Jörg", "Sample"), "joerg.sample"),
]
REFUSED = [("Søren", "Sample"), ("Ann", "Smith.Jones"), ("Ann", "Smith_Jones"), ("李", "Wang"),
           ("Ann", "Sample-"), ("Ann", "-Sample"), ("Ann - Marie", "Sample"), ("Ann", "")]


@pytest.mark.parametrize("names,local", DERIVED)
def test_the_address_of_a_name_is_derived_by_the_rule(names, local):
    from types import SimpleNamespace

    from fundament_model.hosted import derived_local

    assert derived_local(SimpleNamespace(given=names[0], family=names[1])) == local


@pytest.mark.parametrize("names", REFUSED)
def test_a_name_outside_the_rule_gives_no_address(names):
    from types import SimpleNamespace

    from fundament_model.hosted import derived_local

    assert derived_local(SimpleNamespace(given=names[0], family=names[1])) is None


def test_a_name_that_gives_no_clean_address_is_refused_at_load(copy_hosted):
    site = rows(copy_hosted, {"sig": row("Søren", "Sample"), "ann": row("Ann", "Sample")})
    with pytest.raises(ModelError) as refusal:
        site.load()
    assert "person sig" in str(refusal.value) and "mail: in persons.yml" in str(refusal.value)
    assert "person ann" not in str(refusal.value)


def test_a_mail_in_the_base_domain_states_the_address_in_full(copy_hosted):
    from fundament_model.hosted import onboard_inputs

    site = rows(copy_hosted, {"sig": row("Søren", "Sample", mail="soeren.sample@example.org")}
                ).load()
    assert onboard_inputs(site, "sig")["primary_email"] == "soeren.sample@example.org"


@pytest.mark.parametrize("old,new,problem", [
    ("    id_range: {first: 10000, last: 59999}\n",
     "    id_range: {first: 10000, last: 59999}\n    name_alias: true\n",
     "name_alias is gone"),
])
def test_the_provider_option_of_the_alias_is_refused_with_what_holds_now(
        copy_hosted, old, new, problem):
    copy_hosted.replace("site.yml", old, new)
    with pytest.raises(ModelError, match=problem):
        copy_hosted.load()


def test_the_row_key_of_the_alias_is_refused_with_what_holds_now(copy_hosted):
    copy_hosted.write("persons.yml", {"ann": row("Ann", "Sample", alias="ann")})
    with pytest.raises(ModelError, match=r"person ann: alias is gone.*mail:"):
        copy_hosted.load()


def test_two_rows_never_claim_one_address(copy_hosted):
    site = rows(copy_hosted, {"ann": row("Ann", "Sample"), "ann2": row("ann", "SAMPLE")})
    with pytest.raises(ModelError) as refusal:
        site.load()
    assert "person ann2: address ann.sample@example.org is person ann's too" in str(
        refusal.value)
    # A row's mail is what settles it.
    site.write("persons.yml", {"ann": row("Ann", "Sample"),
                               "ann2": row("ann", "SAMPLE", mail="ann2.sample@example.org")})
    site.load()


@pytest.mark.parametrize("persons,problem", [
    # a group's address at the provider
    ({"cy": row("Cy", "Third", mail="engineers@example.org")},
     "person cy: address engineers@example.org is the address of group engineers"),
    # the provider's admin
    ({"cy": row("Cy", "Third", mail="admin@example.org")},
     "person cy: address admin@example.org is the admin_email of provider workspace-ldap"),
])
def test_an_address_that_is_taken_by_something_else_is_refused(copy_hosted, persons, problem):
    with pytest.raises(ModelError, match=re.escape(problem)):
        rows(copy_hosted, persons).load()


@pytest.mark.parametrize("persons,problem", [
    # a person's own row states the address of their login
    ({"ann": row("Ann", "Sample", mail="ann@example.org")},
     "person ann: the address ann@example.org has the login of person ann as its local part"),
    # one person's mail is another's login, a person who has left included
    ({"ann": row("Ann", "Sample"),
      "bob": row("Bob", "Other", enabled=False, left="2026-01-15"),
      "cy": row("Cy", "Third", mail="bob@example.org")},
     "person cy: the address bob@example.org has the login of person bob as its local part"),
    # the admin of the provider named like a login
    ({"admin": row("Ada", "Third")},
     "admin_email of provider workspace-ldap admin@example.org: its local part is the login of "
     "person admin"),
])
def test_no_address_at_a_hosted_directory_has_a_login_as_its_local_part(
        copy_hosted, persons, problem):
    with pytest.raises(ModelError, match=re.escape(problem)):
        rows(copy_hosted, persons).load()


def test_a_hosted_person_is_found_by_their_address_and_never_by_the_address_of_their_login(
        hosted):
    from fundament_model.hosted import onboard_inputs
    from fundament_model.load_identity import person_addresses
    from fundament_model.vpn import vpn_mail

    on = onboard_inputs(hosted, "ann")
    assert on["primary_email"] == "ann.sample@example.org"
    assert person_addresses(hosted, "ann") == {"ann.sample@example.org"}
    assert vpn_mail(hosted, hosted.persons["ann"]) == "ann.sample@example.org"
    # What the onboarding removes is named apart, and is no address of the person.
    assert on["legacy_address"] == "ann@example.org" and "alias" not in on


def test_the_people_page_shows_the_address(hosted):
    from fundament_cli import doc

    page = "".join(doc.GENERATORS["services"](doc.environment(), hosted).values())
    assert "Mail address" in page and "ann.sample@example.org" in page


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


BASE_MAP = ("{type: uid, inside: 0, outside: 100000, count: 65536}, "
            "{type: gid, inside: 0, outside: 100000, count: 65536}")
WIDE_GID = "{type: gid, inside: 165536, outside: 165536, count: 4294801759}"


def _container_with_client(copy_hosted, idmap: str) -> list[str]:
    """The hosted site with a node and an unprivileged container that runs the directory
    client, whose placement states `idmap`; the findings of its load."""
    (copy_hosted.root / "virt.yml").write_text(
        "storages:\n  guests: {type: dir, backing: /var/lib/vz, nodes: [hv1]}\n"
        "images:\n  debian-ct:\n    kind: template\n    os: debian-12\n    arch: amd64\n"
        "    source: http://images.example.org/debian-12-standard.tar.zst\n"
        '    version: "12"\n    cloud_init: none\n')
    copy_hosted.append("attachments/office.yml",
                       "30: {owner: box, interface: net0, static: true}\n"
                       "31: {owner: hv1, interface: vmbr0, static: true}\n")
    (copy_hosted.root / "hosts/hv1.yml").write_text(
        "kind: machine\nos: debian-12\nclasses: [hypervisor]\nhardware: generic-desktop\n"
        "interfaces:\n"
        '  - {name: lan0, type: ethernet, mac: "02:00:00:00:01:01", bridge: vmbr0}\n'
        "  - {name: vmbr0, type: bridge}\n")
    (copy_hosted.root / "hosts/box.yml").write_text(
        "kind: container\nos: debian-12\nclasses: [managed]\n"
        'interfaces:\n  - {name: net0, type: ethernet, mac: "02:00:00:00:02:09"}\n'
        "placement:\n  parent: hv1\n  vmid: 210\n  storage: guests\n  image: debian-ct\n"
        f"  chassis: {{memory: 512, vcpus: 1, disk: 4}}\n{idmap}")
    return unprivileged_client_findings(copy_hosted.load())


@pytest.mark.parametrize("idmap, listed", [
    ("", True),
    (f"  idmap: [{BASE_MAP}]\n", True),
    (f"  idmap: [{BASE_MAP}, {{type: gid, inside: 165536, outside: 165536, count: 1000}}]\n", True),
    (f"  idmap: [{BASE_MAP}, {{type: gid, inside: 165536, outside: 200000, "
     "count: 4294767295}]\n", True),
    (f"  idmap: [{BASE_MAP}, {WIDE_GID}]\n", False),
])
def test_an_unprivileged_client_stays_listed_unless_its_gid_map_covers_the_providers_range(
        copy_hosted, idmap, listed):
    findings = _container_with_client(copy_hosted, idmap)
    assert [f.split(":")[0] for f in findings] == (["host box"] if listed else [])
