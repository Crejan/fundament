"""One domain: `base_domain` is the one entry a domain change is (`domain.py`); what it
derives is left out of the site files, and a stated value that equals its derivation is named
redundant."""

from __future__ import annotations

import shutil

import pytest

from fundament_model import all_flows, load_site, names, params_for
from fundament_model.hosted import external_issuer, hosted_ldap

SITES = ("example", "example-two", "example-home", "example-hosted")
NEW = "moved.example.com"
LOGOUT = "fundament.edge.nginx_reverse_proxy.nginx_reverse_proxy_index_logout_url"
PORTAL = ('sso: {origin: "https://portal.example.org", '
          'logout_return: "https://portal.example.org/bye"}')


@pytest.mark.parametrize("name", SITES)
def test_a_sites_domain_changes_by_one_entry(sites_dir, tmp_path, name):
    shutil.copytree(sites_dir / name, tmp_path / name)
    # The fixture portal states its own names; the site's pass leaves a port, and the proxy's
    # landing page follows the portal's logout.
    segments = tmp_path / name / "segments.yml"
    segments.write_text(segments.read_text().replace(PORTAL, "sso: {port: 8443}"))
    before = load_site(tmp_path / name)
    old = before.info.base_domain
    site_yml = tmp_path / name / "site.yml"
    site_yml.write_text(site_yml.read_text().replace(f"base_domain: {old}", f"base_domain: {NEW}"))
    # A pinned passkey RP ID is the one value a domain change must not carry along: it would
    # orphan every passkey, so the load refuses the moved domain until the pin is moved too.
    services = tmp_path / name / "services.yml"
    services.write_text(services.read_text().replace(f"rp_id: {old}", f"rp_id: {NEW}"))
    after = load_site(tmp_path / name)
    if name == "example":
        assert params_for(before, "jump")[LOGOUT].value == f"https://visitors.{old}:8443/?do=logout"
        assert params_for(after, "jump")[LOGOUT].value == f"https://visitors.{NEW}:8443/?do=logout"

    assert after.info.realm == NEW.upper()
    assert {h: {n.fqdn for n in names(after, h)} for h in after.hosts} == {
        h: {n.fqdn.replace(old, NEW) for n in names(before, h)} for h in before.hosts}
    assert all_flows(after) == all_flows(before)
    assert [f.replace(NEW, old) for f in after.findings] == list(before.findings)


@pytest.mark.parametrize("old,new", [
    ("base_domain: example.org\n", "base_domain: example.org\nrealm: EXAMPLE.ORG\n"),
    ("driver: rfc2136", "zone: example.org, driver: rfc2136"),
], ids=["realm", "zone"])
def test_a_stated_value_that_equals_its_derivation_is_named_redundant(copy, old, new):
    copy.replace("site.yml", old, new)
    assert [f for f in copy.load().findings if "is redundant" in f] == [
        f"site example{': realm' if 'realm' in new else ' provider dns-host: zone'} "
        f"{'EXAMPLE.ORG' if 'realm' in new else 'example.org'} is redundant, base_domain "
        "derives it; leave it out unless the site means it to differ"]


def test_a_stated_hosted_provider_value_is_redundant_only_where_it_equals(copy_hosted):
    copy_hosted.replace("site.yml", "    id_range: {first: 10000, last: 59999}\n",
                        "    id_range: {first: 10000, last: 59999}\n"
                        "    users: ou=Users,dc=example,dc=org\n"
                        "    groups: ou=People,dc=example,dc=org\n"
                        "    admin_email: root@example.org\n")
    found = [f for f in copy_hosted.load().findings if "is redundant" in f]
    assert len(found) == 1 and "users ou=Users,dc=example,dc=org" in found[0]


def test_a_stated_portal_origin_with_a_port_is_redundant_and_asks_for_the_port(copy):
    copy.replace("segments.yml", "zone: visitors, template: welcome,",
                 "zone: portal, template: welcome,")
    copy.replace("segments.yml", 'origin: "https://portal.example.org"',
                 'origin: "https://portal.example.org:8000"')
    assert any("state `port: 8000` instead" in f for f in copy.load().findings)


def test_a_portal_origin_follows_its_zone_and_port(copy):
    copy.replace("segments.yml", 'sso: {origin: "https://portal.example.org", '
                 'logout_return: "https://portal.example.org/bye"}', "sso: {port: 8000}")
    sso = copy.load().segments["guest"].portal["sso"]
    assert sso["origin"] == "https://visitors.example.org:8000"
    assert sso["logout_return"] == "https://visitors.example.org:8000/?do=logout"


def test_a_stated_value_wins_over_its_derivation(copy_hosted):
    site = copy_hosted.load()
    assert hosted_ldap(site).users == "ou=Users,dc=example,dc=org"
    assert external_issuer(site).group_domain == "example.org"
    copy_hosted.replace("site.yml", "    groups_api: google\n",
                        "    groups_api: google\n    group_domain: groups.example.org\n")
    assert external_issuer(copy_hosted.load()).group_domain == "groups.example.org"


def test_a_stated_proxy_logout_wins_and_one_that_equals_the_portals_is_redundant(copy):
    copy.replace("segments.yml", PORTAL, "sso: {port: 8443}")
    host = copy.data("hosts/jump.yml")
    stated = "https://visitors.example.org:8443/?do=logout"
    for value, redundant in ((stated, True), ("https://login.example.org/out", False)):
        host["params"] = {LOGOUT: value}
        copy.write("hosts/jump.yml", host)
        site = copy.load()
        assert params_for(site, "jump")[LOGOUT].value == value
        assert any(LOGOUT.rpartition(".")[2] in f and "is redundant" in f
                   for f in site.findings) is redundant
