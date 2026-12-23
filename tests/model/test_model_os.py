"""The OS as a model fact: the load table, the keyed definition, a site's own
statements, and the image following the OS."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from fundament_model import (
    ModelError,
    guest,
    inventory,
    load_catalogue,
    os_like,
    os_of,
    product_catalogue,
    profiles,
    role_list,
)
from fundament_model._check import Check
from fundament_model.catalogue import _validate_os
from fundament_model.entities import OsFamily

IDENTITY = [f"fundament.linux.{r}" for r in ("identity_client", "login_gate", "ticket_sync")]
WORKSTATION = [f"fundament.linux.{r}" for r in ("performance", "dkms_signing", "dkms_module",
                                                 "app_updates", "group_limits")] + [
    f"fundament.workstation.{r}"
    for r in ("realtime_limits", "rt_tools", "developer", "user_proxy")] + [
    f"fundament.network.{r}" for r in ("network_interfaces", "workstation_network", "ptp")]
RHEL_CT = ("  rhel-ct: {kind: template, os: rhel-9, arch: amd64, "
           "source: http://images.example.org/r.tar.zst, cloud_init: none}\n")


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def host_os(copy, host: str, key: str) -> None:
    copy.replace(f"hosts/{host}.yml", "os: debian-12\n", f"os: {key}\n")


def roles(site, host: str) -> list[str]:
    return [e.role for e in role_list(site, host)]


def os_file(copy, families=None, definitions=None) -> None:
    copy.write("catalogue/os.yml", {"families": families or {}, "definitions": definitions or {}})


# -- 1, 2: the load table, the definition ----------------------------------------------------


@pytest.mark.parametrize("families, definitions, problem", [
    ({"x": {"like": "freebsd", "distributions": ["X"]}}, {},
     "family x: like freebsd is no product family with a collection"),
    ({"x": {"like": "y", "distributions": ["X"]}, "y": {"distributions": ["Y"]}}, {},
     "family x: like y is no product family with a collection"),
    ({"x": {"collection": "example.site", "distributions": ["X"]}}, {},
     "family x: unknown key(s) collection"),
    ({"x": {"like": "rhel"}}, {}, "os family x: missing distributions"),
    ({"x": {"distributions": ["{{ 1 }}"]}}, {}, "family x: distributions: {{ 1 }} not valid"),
    ({"ubuntu": {"like": "debian"}}, {}, "os family ubuntu is the product's; a site adds"),
    ({"rhel": {"distributions": ["Oracle"]}}, {}, "os family rhel is the product's; a site adds"),
    ({}, {"x-1": {"family": "plan", "release": "1"}}, "x-1: family plan is in no os.yml"),
    ({}, {"x-1": {"family": "debian", "release": 22.10}},
     "x-1: release 22.1 is not a non-empty string"),
    ({}, {"x-1": {"family": "debian", "release": "1%"}}, "x-1: release '1%' is not a valid name"),
    ({}, {"X_1": {"family": "debian", "release": "1"}}, "definition X_1: not a valid key"),
    ({}, {"x-1": {"family": "debian", "release": "1", "source": "http://images.example.org/x",
                  "sha256": "0"}}, "x-1: unknown key(s) sha256, source"),
    ({}, {"debian-12": {"family": "debian", "release": "12"}},
     "os definition debian-12 is a product row; delete what the product now ships"),
    ({}, {"bookworm": {"family": "debian", "release": "12"}},
     "bookworm: states what debian-12 states"),
    ({"rhel": {"also_runs": ["example.site.lectern"]}}, {},
     "family rhel: also_runs example.site.lectern: no such role"),
    ({"rhel": {"also_runs": ["fundament.linux.base"]}}, {},
     "family rhel: also_runs fundament.linux.base: no row of it excludes the family"),
    ({"ubuntu": {"also_runs": IDENTITY[:1]}}, {},
     "family ubuntu: also_runs fundament.linux.identity_client: no row of it excludes"),
])
def test_the_table_refuses(copy, families, definitions, problem):
    os_file(copy, families, definitions)
    fails(copy, problem)


def test_managed_host_without_os_or_default_is_refused(copy):
    copy.replace("hosts/anchor1.yml", "os: debian-12\n", "")
    fails(copy, "machine anchor1: managed, so it states os: <definition> in its host file or "
                "takes default_os: <definition> of site.yml, which states none")


@pytest.mark.parametrize("host, old, new, problem", [
    ("anchor1", "os: debian-12\n", "os: plan-9\n",
     "machine anchor1: os plan-9 is no definition (there are debian-12"),
    ("anchor1", "os: debian-12\n", "os: duskos-99\n", "os duskos-99 is no definition"),
])
def test_a_host_is_refused(copy, host, old, new, problem):
    copy.replace(f"hosts/{host}.yml", old, new)
    fails(copy, problem)


def test_a_class_mapping_is_refused(copy):
    copy.append("catalogue/classes.yml", "desk: {description: x, implies: [managed], "
                                         "profiles: {plan: [kiosk]}}\n")
    fails(copy, "class desk: profiles: plan is no family of os.yml")


def test_a_class_mapping_lacking_the_family_is_refused_and_a_foreign_family_exempt(copy):
    copy.append("catalogue/classes.yml", "rack-debian: {description: x, implies: [managed], "
                                         "profiles: {debian: [rack]}}\n")
    copy.replace("hosts/anchor1.yml", "classes: [managed]", "classes: [rack-debian]")
    assert "rack" in profiles(copy.load(), "anchor1")
    host_os(copy, "anchor1", "ubuntu-24.04-server")
    fails(copy, "class rack-debian has profiles for debian, none for family ubuntu")


def test_a_row_names_a_known_family(copy):
    copy.replace("catalogue/profiles.yml", "{role: example.site.kiosk, phase: service, bind: base}",
                 "{role: example.site.kiosk, phase: service, bind: base, os: [plan]}")
    fails(copy, "role example.site.kiosk: os plan is no family of os.yml")


def test_a_product_family_with_a_collection_has_a_base_profile():
    cat = product_catalogue()
    c = Check()
    _validate_os(c, replace(cat, os_families={
        **cat.os_families, "plan": OsFamily("plan", "fundament.linux", ("Plan",))}))
    assert c.problems == ["os.yml family plan: no base profile: class managed has no key for it"]


def test_one_family_or_definition_in_two_site_layers_is_refused(tmp_path):
    for layer in ("a", "b"):
        (tmp_path / layer).mkdir()
        (tmp_path / layer / "os.yml").write_text(
            "families: {x: {distributions: [X]}}\n"
            "definitions: {x-1: {family: x, release: '1'}}\n")
    with pytest.raises(ModelError) as caught:
        load_catalogue(tmp_path / "a", tmp_path / "b")
    text = str(caught.value)
    assert "os family x is stated by another site layer" in text
    assert "os definition x-1 is stated by another site layer" in text


# -- OS rows ---------------------------------------------------------------


def test_a_realm_member_on_rhel_is_refused(copy):
    host_os(copy, "desk1", "rhel-9")
    fails(copy, "host desk1: role fundament.linux.identity_client runs on debian, ubuntu, the "
                "host's family is rhel; also_runs in the site's catalogue/os.yml takes it on")


def test_a_local_sites_bastion_on_rhel_runs_no_identity_row(copy_two):
    copy_two.replace("virt.yml", "images:\n", f"images:\n{RHEL_CT}")
    host_os(copy_two, "jump", "rhel-9")
    site = copy_two.load()
    assert "fundament.linux.base" in roles(site, "jump")
    assert not set(IDENTITY) & set(roles(site, "jump"))


def test_managed_host_without_os_takes_site_default(copy_two):
    # The fixture states `default_os: debian-12`; desk1 and quorum name no os of their own.
    site = copy_two.load()
    for host in ("desk1", "quorum"):
        assert (os_of(site, host).name, site.hosts[host].os_defaulted) == ("debian-12", True)
    assert inventory(site).hosts["desk1"]["fundament_os"]["name"] == "debian-12"
    assert guest(site, "quorum").image.os == "debian-12"
    assert os_of(site, "lab1") is None  # not managed: nothing is given to it


def test_stated_host_os_wins_over_site_default(copy_two):
    copy_two.replace("hosts/desk1.yml", "kind: machine\n", "kind: machine\nos: debian-13\n")
    site = copy_two.load()
    assert (os_of(site, "desk1").name, site.hosts["desk1"].os_defaulted) == ("debian-13", False)


def test_site_default_never_gives_guest_image_of_another_os(copy_two):
    copy_two.replace("site.yml", "default_os: debian-12\n", "default_os: debian-13\n")
    fails(copy_two, "container quorum: os debian-13 (site.yml default_os): no image of virt.yml")
    copy_two.replace("hosts/quorum.yml", "  vmid: 250\n",
                     "  vmid: 250\n  image: debian-ct\n")
    fails(copy_two, "container quorum: os debian-13 (site.yml default_os), but image debian-ct "
                    "has os debian-12")


def test_an_unknown_default_is_refused_by_its_own_name(copy_two):
    copy_two.replace("site.yml", "default_os: debian-12\n", "default_os: plan-9\n")
    with pytest.raises(ModelError) as refused:
        copy_two.load()
    assert [p.split(" (")[0] for p in refused.value.problems] == [
        "site.yml default_os: os plan-9 is no definition"]


# -- 4: the image follows the OS; a host outside the converge --------------------------------


def _image(name: str, key: str, kind: str = "template") -> str:
    return (f"  {name}: {{kind: {kind}, os: {key}, arch: amd64, "
            "source: http://images.example.org/x, cloud_init: none}\n")


def test_a_guests_os_selects_its_image(copy):
    copy.append("virt.yml", _image("trixie-ct", "debian-13"))
    assert guest(copy.load(), "jump").image.name == "debian-ct"
    host_os(copy, "jump", "debian-13")
    assert guest(copy.load(), "jump").image.name == "trixie-ct"


@pytest.mark.parametrize("named_os", ['os: debian-13', ''])
def test_a_named_image_of_another_os_is_refused(copy, named_os):
    text = "    os: debian-12\n    arch: amd64\n    source: http://images.example.org/debian-12-s"
    copy.replace("virt.yml", text, text.replace("os: debian-12", named_os))
    copy.append("virt.yml", _image("other-ct", "debian-12"))  # jump still finds one
    fails(copy, "container store: os debian-12, but image debian-ct has "
                + (named_os.replace(": ", " ") or "no os"))


def test_several_images_are_refused_and_none_is_refused(copy):
    host_os(copy, "jump", "debian-13")
    fails(copy, "container jump: os debian-13: no image of virt.yml has that os")
    copy.append("virt.yml", _image("one-ct", "debian-13") + _image("two-ct", "debian-13"))
    fails(copy, "container jump: os debian-13: images one-ct, two-ct all fit; name one")


def test_an_unmanaged_guest_keeps_its_named_image_or_none(site, copy):
    assert guest(site, "acme1").image.name == "debian-ct"  # named, though the host states no os
    copy.replace("hosts/vm1.yml", "kind: vm\n", "kind: vm\nos: debian-13\n")
    assert guest(copy.load(), "vm1").image.name == "debian-cloud"  # not held to its os


def test_an_images_unknown_key_is_refused(copy):
    copy.append("virt.yml", _image("plan-ct", "plan-9"))
    fails(copy, "image plan-ct: os plan-9 is no definition")


def test_an_appliance_states_a_family_without_a_collection(copy):
    copy.replace("hosts/fw.yml", "kind: appliance\n", "kind: appliance\nos: freebsd-14\n")
    site = copy.load()
    assert os_of(site, "fw").family == "freebsd"
    projected = inventory(site).hosts
    assert "fundament_os" not in projected.get("fw", {})
    assert projected["anchor1"]["fundament_os"] == {
        "name": "debian-12", "family": "debian", "release": "12", "distributions": ["Debian"]}
    copy.replace("hosts/fw.yml", "os: freebsd-14\n", "os: plan-9\n")
    fails(copy, "appliance fw: os plan-9 is no definition")


@pytest.mark.parametrize("key", ["freebsd-14", "nimbus-7.6"])
def test_a_family_nothing_ships_runs_only_its_site_classes_rows(copy, key):
    host_os(copy, "anchor1", key)
    fails(copy, f"host anchor1: family {key.split('-')[0]}: no class names a profile for it")
    copy.replace("hosts/anchor1.yml", "classes: [managed]", "classes: [rack-server]")
    site = copy.load()
    assert roles(site, "anchor1") and all(r.startswith("example.site.")
                                          for r in roles(site, "anchor1"))


# -- 5: what a site adds ---------------------------------------------------------------------


def test_like_selects_the_product_familys_profile(copy):
    host_os(copy, "anchor1", "duskos-41")
    # anchor1 anchors the estate and holds the node tunnel, whose apt-only rows a site's family
    # takes on by statement.
    copy.replace("catalogue/os.yml", "also_runs: [",
                 "also_runs: [fundament.cloud.node_anchor, fundament.network.wireguard, ")
    site = copy.load()
    assert (os_of(site, "anchor1").site, os_like(site, "anchor1")) == (True, "rhel")
    assert profiles(site, "anchor1") == ("base", "storage", "observability")


def test_a_release_of_a_product_family_is_a_row(copy):
    host_os(copy, "anchor1", "ubuntu-26.10-server")
    assert profiles(copy.load(), "anchor1") == ("base", "storage", "network-machine",
                                         "observability")


def test_also_runs_and_like_admit_an_identity_row_leaving_when_and_bind(site, copy):
    product = {r.role: r for r in site.catalogue.profiles["directory-client"]}
    for key in ("sundial-22", "duskos-41"):  # like ubuntu; like rhel with also_runs
        host_os(copy, "desk1", key)
        loaded = copy.load()
        assert set(IDENTITY) <= set(roles(loaded, "desk1"))
        assert {r.role: r for r in loaded.catalogue.profiles["directory-client"]} == product
        copy.replace("hosts/desk1.yml", f"os: {key}\n", "os: debian-12\n")


def test_also_runs_on_a_product_family_lifts_the_row(copy):
    host_os(copy, "desk1", "rhel-9")
    also = [*IDENTITY, *WORKSTATION, "fundament.storage.nfs_client", "fundament.linux.user_scratch"]
    os_file(copy, {"rhel": {"also_runs": also}})
    assert set(IDENTITY) <= set(roles(copy.load(), "desk1"))
