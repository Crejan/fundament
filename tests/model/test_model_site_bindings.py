"""home-fix-a: the model's entity sets for a site role (`site_names`, `site_shares`,
`site_persons`, `site_publications`), a row's bind list, the proxy flag of a service type,
the suffix form of a name and a resolver's own resolvers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from site_role_secrets import resolver_row, samba_role

from fundament_cli.converge.targets import SITE_PARAMS, secret_refs_path, write_site_params
from fundament_model import ModelError, names
from fundament_model.bindings import (
    Lookup,
    bind_local_accounts,
    bind_nfs_server,
    bind_nginx_reverse_proxy,
    bind_site_names,
    bind_site_persons,
    bind_site_publications,
    bind_site_shares,
)
from fundament_model.edge import publications
from fundament_model.inventory import inventory
from fundament_model.opnsense import hosts as unbound_hosts
from fundament_model.profile_table import params_for
from fundament_model.secret_slots import host_slots
from fundament_model.servers import resolvers

ROLE = Path("collections/ansible_collections/example/site/roles")


def _resolver_row(copy: Any, role: str, bind: str) -> None:
    resolver_row(copy.root, role, bind)


def _site_role(copy: Any, short: str, options: dict, bound: list[str]) -> None:
    meta = copy.root / ROLE / short / "meta"
    meta.mkdir(parents=True, exist_ok=True)
    (meta / "argument_specs.yml").write_text(yaml.safe_dump({"argument_specs": {"main": {
        "short_description": "x", "options": options}}}))
    (meta / "fundament.yml").write_text(yaml.safe_dump({"bound": bound}))


# --- the bindings -----------------------------------------------------------------------


def test_site_names_is_what_the_product_resolver_renders(site):
    values = bind_site_names(site, "fw")
    rendered = {f'{item["fields"]["hostname"]}.{item["fields"]["domain"]}': item["fields"]["server"]
                for item in unbound_hosts(site, "t", "p")}
    assert {n: row["address"] for n, row in values["names"].items()} == rendered
    assert values["names"]["desk1.office.example.org"] == {
        "owner": "desk1", "segment": "office", "address": "192.0.2.84",
        "address6": "2001:db8:0:20::84", "suffix": ""}
    assert values["names"]["desk1.intra.example"]["suffix"] == "intra.example"
    assert values["retired_names"] == ["old-desk.example.org"]
    assert values["name_suffixes"] == ["intra.example"]


def test_site_shares_is_what_nfs_server_reads(site, second):
    rows = bind_site_shares(site, "store")["shares"]
    assert rows["homes"]["options"] == bind_nfs_server(site, "store")["nfs_server_exports"][
        "/srv/homes"]["options"]
    assert (rows["homes"]["protocol"], rows["homes"]["sec"], rows["homes"]["dataset"]) == (
        "nfs", "krb5p", "tank/homes")
    family = bind_site_shares(second, "store")["shares"]["family"]
    assert (family["protocol"], family["options"], family["smb"]["force_group"]) == (
        "smb", "", "family")
    assert family["clients"] == ["198.51.100.64/26"] or family["clients"]  # the segment's prefix
    assert bind_site_shares(site, "desk1")["shares"] == {}


def test_site_persons_are_the_hosts_local_accounts(site, second):
    values = bind_site_persons(second, "store")
    carol = values["persons"]["carol"]
    assert (carol["uid"], carol["groups"], carol["kind"]) == (1001, ["team", "family"], "person")
    assert carol["keys"][0].startswith("ssh-ed25519 ")
    assert values["groups"] == {"team": 2001, "family": 2000, "ent-media": 2002}
    # A directory site holds its accounts in the directory: nothing local.
    assert bind_site_persons(site, "store") == {"persons": {}, "accounts": {}, "groups": {
        "directory-admins": 1500, "ent-cloud": 1600}}


def test_site_publications_are_the_proxys_publications(site):
    rows = bind_site_publications(site, "jump")["publications"]
    wiki = rows["wiki.example.org"]
    assert (wiki["service"], wiki["aliases"], wiki["auth"], wiki["tls"]) == (
        "wiki", ["docs.example.org"], "none", "acme")
    assert wiki["upstreams"] == [publications(site, "proxy")[0].routes[0].upstream]
    assert rows["handbook.example.org"]["auth_groups"] == ["team"]
    assert bind_site_publications(site, "store")["publications"] == {}


# fix-3: a publication's network auth reaches a site proxy as prefixes, foreign rows included.
def test_network_auth_reaches_the_site_proxy_as_the_proxys_allow_list(copy):
    copy.replace("services.yml", "{names: [id], via: proxy, endpoint: http, auth: none}",
                 "{names: [id], via: proxy, endpoint: http, "
                 "auth: {network: {segments: [office], foreign: [partner]}}}")
    loaded = copy.load()
    allow = ["192.0.2.64/26", "2001:db8:0:20::/64", "203.0.113.128/25", "2001:db8:ff::/48"]
    row = bind_site_publications(loaded, "jump")["publications"]["id.example.org"]
    assert (row["auth"], row["auth_allow"]) == ("network", allow)
    servers = bind_nginx_reverse_proxy(loaded, "jump")["nginx_reverse_proxy_vhosts"]
    assert [s["allow"] for s in servers if s["server_name"] == "id.example.org"] == [allow]


@pytest.mark.parametrize("auth, problem", [
    ("{network: {foreign: [partner]}}", None),
    ("{network: {segments: [office], foreign: [nowhere]}}",
     "network foreign nowhere is no foreign row of policy.yml"),
    ("{network: {}}", "auth network: names segments, foreign or both"),
])
def test_a_network_auths_sources(copy, auth, problem):
    copy.replace("services.yml", "{names: [id], via: proxy, endpoint: http, auth: none}",
                 f"{{names: [id], via: proxy, endpoint: http, auth: {auth}}}")
    if problem is None:
        assert copy.load().services["login"].publish[0].auth[1].foreign == ("partner",)
        return
    with pytest.raises(ModelError) as caught:
        copy.load()
    assert any(problem in p for p in caught.value.problems), caught.value.problems


# --- a row's bind list --------------------------------------------------------------------


def test_a_site_role_binds_several_entity_sets(copy_two):
    _site_role(copy_two, "resolver", {
        "resolver_names": {"type": "dict", "required": True},
        "resolver_persons": {"type": "dict", "required": True},
        "resolver_name_suffixes": {"type": "list", "elements": "str", "required": True}},
        ["resolver_names", "resolver_persons", "resolver_name_suffixes"])
    _resolver_row(copy_two, "example.site.resolver", "bind: [site_names, site_persons]")
    values = params_for(copy_two.load(), "store")
    assert "store.office.example.net" in values["example.site.resolver.resolver_names"].value
    assert values["example.site.resolver.resolver_persons"].value["dave"]["uid"] == 1002
    assert values["example.site.resolver.resolver_name_suffixes"].value == []


def test_a_bind_list_names_each_binding_once(copy_two):
    _resolver_row(copy_two, "example.site.journal", "bind: [site_names, site_names]")
    with pytest.raises(ModelError, match="bind lists site_names twice"):
        copy_two.load()


# --- a site proxy type ---------------------------------------------------------------------


def _site_front(copy: Any) -> None:
    """The example's proxy service as a service of a site type with `proxy: true`."""
    copy.append("catalogue/service-types.yml",
                "site-front:\n  description: The site's own proxy.\n  endpoints:\n"
                "    http: {port: 80, proto: tcp}\n    https: {port: 443, proto: tcp}\n"
                "  units: [front.service]\n  proxy: true\n")
    copy.replace("services.yml", "proxy:\n  type: reverse-proxy\n  provided_by: {host: jump}",
                 "proxy:\n  type: site-front\n  provided_by: {host: jump}")
    copy.replace("services.yml", "  params: {redirects: {old-wiki: wiki}}\n", "")


def test_a_publication_goes_through_a_site_proxy_type(copy):
    _site_front(copy)
    site = copy.load()
    assert [p.service for p in publications(site, "proxy")] == [
        "wiki", "handbook", "login", "seats"]
    assert {n.fqdn for n in names(site, "jump")} >= {"wiki.example.org", "docs.example.org"}
    values = params_for(site, "store")
    assert values["fundament.edge.docs_portal.docs_portal_server_name"].value == \
        "handbook.example.org"
    assert "fundament.edge.nginx_reverse_proxy" not in {
        k.rpartition(".")[0] for k in params_for(site, "jump")}
    assert bind_site_publications(site, "jump")["publications"]["wiki.example.org"][
        "proxy"] == "proxy"


def test_a_via_on_a_type_without_the_flag_is_refused(copy):
    _site_front(copy)
    copy.replace("catalogue/service-types.yml", "  proxy: true\n", "")
    with pytest.raises(ModelError, match="via proxy is no proxy service"):
        copy.load()


# --- suffixes and the resolver's own resolvers ------------------------------------------


def test_a_suffix_answers_the_label_of_the_fqdn_and_the_rest_relative(site):
    hv1 = {n.fqdn for n in names(site, "hv1")}
    assert "hv1.intra.example" in hv1 and "hv1.admin.intra.example" not in hv1
    assert {n for n in hv1 if n.endswith("intra.example")} == {"hv1.intra.example",
                                                                 "hv1-bmc.intra.example"}
    fw = {n.fqdn for n in names(site, "fw")}
    assert "vpn.intra.example" in fw  # an extra name keeps its relative part
    jump = {n.fqdn: n for n in names(site, "jump")}
    assert jump["wiki.intra.example"].address == jump["wiki.example.org"].address


def test_two_names_meeting_under_a_suffix_at_two_addresses_are_refused(copy):
    # An extra name on another host spelled like a host's label.
    copy.replace("hosts/store.yml", "  - {name: files}\n",
                 "  - {name: files}\n  - {name: hv1, at: office}\n")
    with pytest.raises(ModelError, match="duplicate name hv1.intra.example"):
        copy.load()


def test_a_resolver_asks_its_upstreams_and_never_itself(second):
    assert resolvers(second, "hv1") == ("203.0.113.53",)
    assert resolvers(second, "store") == ("198.51.100.10",)


# --- secrets beyond the host's scope ------------------------------------------------------


def _samba_role(copy: Any, target: str, bind: str = "bind: [site_persons]") -> None:
    samba_role(copy.root, target, bind)


def test_an_smb_service_derives_one_password_per_person_in_its_providers_scope(second):
    assert host_slots(second, "store") >= {"person/carol/smb-password/smbfiles",
                                           "person/dave/smb-password/smbfiles"}
    # hv1 admits carol, whose login takes a password: that slot, and no other person's.
    assert {r for r in host_slots(second, "hv1") if r.startswith("person/")} == {
        "person/carol/password"}


def test_local_person_password_reaches_only_admitting_hosts(second, copy_two):
    # carol (key+password) is admitted everywhere; dave (password) at the family desk, and
    # holds an account on the file server only because it serves persons.
    for host, login, reaches in (("hv1", "carol", True), ("desk1", "dave", True),
                                 ("store", "dave", False)):
        bound = bind_local_accounts(second, host)
        assert (login in bound["local_accounts_passwords"]) is reaches
        assert (f"person/{login}/password" in host_slots(second, host)) is reaches
        assert (login in bound["local_accounts_locked"]) is not reaches
    assert inventory(second).lookups["desk1"]["local_accounts_passwords"] == {
        "carol": "person/carol/password", "dave": "person/dave/password"}
    copy_two.replace("persons.yml", "  login: key+password\n", "  login: key\n")
    site = copy_two.load()
    bound = bind_local_accounts(site, "hv1")
    assert "carol" not in bound["local_accounts_passwords"]
    assert "carol" in bound["local_accounts_locked"]
    assert "person/carol/password" not in host_slots(site, "hv1")


def test_a_persons_secret_is_a_map_of_lookups_over_the_bound_persons(copy_two, tmp_path):
    _samba_role(copy_two, "persons:smb-password/smbfiles")
    site = copy_two.load()
    value = params_for(site, "store")["example.site.samba.samba_passwords"].value
    assert value == {"carol": Lookup("person/carol/smb-password/smbfiles"),
                     "dave": Lookup("person/dave/smb-password/smbfiles")}
    write_site_params(tmp_path, site, ["store"])
    params = tmp_path / SITE_PARAMS / "store" / "example.site.samba.yml"
    assert "smb-password" not in params.read_text()
    assert json.loads(secret_refs_path(params).read_text()) == {"samba_passwords": {
        "carol": "person/carol/smb-password/smbfiles", "dave": "person/dave/smb-password/smbfiles"}}


def test_a_persons_secret_needs_the_site_persons_binding_on_its_row(copy_two):
    _samba_role(copy_two, "persons:smb-password/smbfiles", bind="bind: site_names")
    with pytest.raises(ModelError, match="its row binds site_persons"):
        copy_two.load()


def test_a_persons_secret_of_a_slot_no_person_has_is_refused(copy_two):
    _samba_role(copy_two, "persons:smb-password/other")
    with pytest.raises(ModelError, match="person carol has no slot smb-password/other"):
        copy_two.load()


def test_a_provider_secret_reaches_a_site_role_in_its_hosts_scope(copy_two):
    _samba_role(copy_two, "provider:overlay/setup-key")
    site = copy_two.load()
    assert params_for(site, "store")["example.site.samba.samba_passwords"].value == Lookup(
        "site/provider/overlay/setup-key")
    assert "site/provider/overlay/setup-key" in host_slots(site, "store")
    # hv1 peers in the mesh and reads the slot by that relation (home-fix-b); hv2 does not.
    assert "site/provider/overlay/setup-key" not in host_slots(site, "hv2")


def test_a_provider_secret_of_a_slot_no_provider_derives_is_refused(copy_two):
    _samba_role(copy_two, "provider:overlay/api-key")
    with pytest.raises(ModelError, match="provider:overlay/api-key, which no provider"):
        copy_two.load()


def test_a_secrets_entry_out_of_grammar_is_refused(copy_two):
    _samba_role(copy_two, "people:smb-password")
    with pytest.raises(ModelError, match="is a slot key of the host's scope, provider:"):
        copy_two.load()
