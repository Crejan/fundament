"""The catalogue in two layers, typed parameters, the active rule and site.yml."""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest
import yaml

from fundament_model import (
    ModelError,
    active_classes,
    active_types,
    load_catalogue,
    product_catalogue,
)
from fundament_model.catalogue import PRODUCT


def write(root: Path, rel: str, data) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(yaml.safe_dump(data, sort_keys=False))


def test_the_product_catalogue_ships_in_the_package_without_hardware():
    product = product_catalogue()
    assert PRODUCT.joinpath("service-types.yml").is_file()
    assert {"nfs", "dhcp", "pxe", "identity"} <= set(product.service_types)
    assert {"managed", "hypervisor", "firewall"} <= set(product.classes)
    assert product.hardware == {}
    media = {e.name: e for e in product.service_types["media-relay"].endpoints}
    assert str(media["media"].ports) == "49152-49407"


def test_the_site_catalogue_merges_over_the_product(site, second):
    cat = site.catalogue
    assert set(product_catalogue().service_types) < set(cat.service_types)
    assert cat.classes["kiosk"].implies == ("workstation",)
    server = cat.hardware["generic-server"]
    assert (server.manufacturer, server.model) == ("Example Systems", "ES-1100")
    assert second.catalogue.hardware["generic-server"].model == "SW-R7"
    assert "wiki" not in second.catalogue.service_types


def test_load_catalogue_merges_product_then_each_site_directory(sites_dir):
    cat = load_catalogue(sites_dir / "example" / "catalogue")
    assert "wiki" in cat.service_types and "nfs" in cat.service_types


def test_a_site_row_named_like_a_product_row_is_refused(copy):
    copy.write("catalogue/classes.yml", {"managed": {"description": "Mine", "profiles": []}})
    with pytest.raises(ModelError, match="class managed is a product row"):
        copy.load()


def test_a_site_class_implying_nothing_known_is_refused(copy):
    copy.write("catalogue/classes.yml", {"kiosk": {"description": "x", "profiles": [],
                                                   "implies": ["lectern"]}})
    with pytest.raises(ModelError, match="class kiosk: implies lectern, which is no class"):
        copy.load()


def test_hardware_is_unique_by_manufacturer_model_and_cpu(copy):
    copy.write("catalogue/hardware/twin.yml", {
        "manufacturer": "Example Systems", "model": "ES-1100", "description": "x",
        "firmware": "efi", "tpm": True, "cpu": "example-cpu16"})
    with pytest.raises(ModelError, match="hardware twin: Example Systems ES-1100 with cpu "
                                         "example-cpu16 is hardware generic-server's already"):
        copy.load()


def test_typed_params_bind_with_defaults(site):
    assert site.services["wiki"].params == {"theme": "dark", "editors": ["team"],
                                            "max_upload_mb": 20}
    spec = site.catalogue.service_types["wiki"].params["editors"]
    assert (spec.type, spec.required) == ("list", True)


@pytest.mark.parametrize("params, problem", [
    ("{}", "service wiki: param editors is required (list, no default)"),
    ("{editors: [team], theme: neon}", "param theme 'neon' is not a enum of light, dark"),
    ("{editors: [team], max_upload_mb: big}", "param max_upload_mb 'big' is not a int"),
    ("{editors: [team], colour: red}", "service wiki: unknown param(s) colour"),
])
def test_bad_bindings_are_refused(copy, params, problem):
    copy.replace("services.yml", "params: {editors: [team], theme: dark}", f"params: {params}")
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


@pytest.mark.parametrize("spec, problem", [
    ({"type": "colour"}, "type 'colour' is not one of"),
    ({"type": "enum"}, "choices belong to an enum, and an enum has them"),
    ({"type": "int", "default": "x"}, "default 'x' is not a int"),
    ({"type": "str", "choices": ["a"]}, "choices belong to an enum"),
])
def test_bad_param_declarations_are_refused(copy, spec, problem):
    types = copy.data("catalogue/service-types.yml")
    types["wiki"]["params"]["bad"] = spec
    copy.write("catalogue/service-types.yml", types)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_catalogue_slots_carry_their_namespace(site):
    (slot,) = site.catalogue.service_types["wiki"].secrets
    assert (slot.ns, slot.slot.key, slot.slot.generator) == ("service", "admin-password",
                                                              "password")


@pytest.mark.parametrize("entry, problem", [
    ({"ns": "person", "key": "x", "kind": "text", "gate": "stop"}, "ns is one of host, site"),
    ({"ns": "host", "key": "x", "kind": "text", "gate": "generate"},
     "a generate slot names its generator"),
])
def test_bad_catalogue_slots_are_refused(copy, entry, problem):
    classes = copy.data("catalogue/classes.yml")
    classes["kiosk"]["secrets"] = [entry]
    copy.write("catalogue/classes.yml", classes)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_a_block_is_active_while_its_type_has_a_provider_or_its_class_a_host(site, copy):
    assert "wiki" in active_types(site) and "media-relay" not in active_types(site)
    assert {"managed", "workstation", "hypervisor"} <= active_classes(site)
    assert "kiosk" not in active_classes(site)
    copy.replace("hosts/desk1.yml", "classes: [laptop]", "classes: [kiosk]")
    assert "kiosk" in active_classes(copy.load())


def test_site_yml_carries_locale_contact_mirrors_and_typed_providers(site, second):
    assert (site.info.locale, site.info.contact) == ("en_US.UTF-8", "hostmaster@example.org")
    assert site.info.mirrors == {"debian": "https://mirror.example.org/debian"}
    assert site.info.providers["dns-host"]["type"] == "public-dns"
    assert (second.info.locale, second.info.contact, second.info.mirrors) == (
        "C.UTF-8", None, {})


@pytest.mark.parametrize("text, problem", [
    ("prefix: fnd\n", "unknown key(s) prefix"),
])
def test_bad_site_yml_is_refused(copy, text, problem):
    copy.append("site.yml", text)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_a_mirror_is_per_known_os_family(copy):
    copy.replace("site.yml", "mirrors: {debian:", "mirrors: {arch:")
    with pytest.raises(ModelError, match=re.escape("mirrors: unknown key(s) arch")):
        copy.load()


def test_an_unknown_model_file_is_refused(copy):
    copy.write("backup.yml", {"entries": {}})
    with pytest.raises(ModelError, match="backup.yml is no model file"):
        copy.load()


@pytest.mark.parametrize("rel", [
    "backup.yaml", "hosts/desk1.yaml", "attachments/office.yaml",
    # every directory the loader reads, any case of the suffix.
    # New stems: a case-insensitive file system would overwrite desk1.yml with desk1.YML.
    "hosts/desk9.YML", "backup.Yml", "catalogue/classes.yaml",
    "catalogue/hardware/generic-box.YAML"])
def test_a_yaml_file_is_refused_not_ignored(copy, rel):
    """The typo guard covers the other spelling of the extension too."""
    (copy.root / rel).write_text("x: 1\n")
    with pytest.raises(ModelError, match=re.escape(
            f"site example: {rel} is ignored; model files end in .yml")):
        copy.load()


@pytest.mark.parametrize("rel, problem", [
    ("hosts/sub/desk9.yml", "hosts/sub is no directory of the layout (none here)"),
    ("host/desk9.yml",
     "host is no directory of the layout "
     "(hosts, attachments, parts, catalogue, public, collections, doc)"),
    ("catalogue/hw/box.yml", "catalogue/hw is no directory of the layout (hardware)"),
    ("catalogue/slots.yml",
     "catalogue/slots.yml is no model file (service-types.yml, classes.yml, roles.yml, "
     "profiles.yml, cpus.yml, os.yml)"),
])
def test_a_path_the_layout_does_not_name_is_refused(copy, rel, problem):
    path = copy.root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x: 1\n")
    with pytest.raises(ModelError, match=re.escape(f"site example: {problem}")):
        copy.load()


def test_a_site_with_hand_written_pages_loads(copy):
    """`doc/` is the site's prose: named by the layout, its files never read or checked."""
    (copy.root / "doc" / "users").mkdir(parents=True, exist_ok=True)
    (copy.root / "doc" / "handover.md").write_text("# Handover\n")
    (copy.root / "doc" / "users" / "help.md").write_text("# Help\n")
    (copy.root / "doc" / "notes.yaml").write_text("x: [\n")
    copy.load()




@pytest.mark.parametrize("new, problem", [
    ("", "site example: missing release"),
    ("release: 0.7\n", 'release 0.7 is not an exact release; write the release the site runs on, '
                      'quoted, as three numbers: release: "0.7.0"'),
    ('release: "0.7"\n', "release '0.7' is not an exact release"),
    ('release: "v0.7.0"\n', "release 'v0.7.0' is not an exact release"),
])
def test_the_release_pin_is_the_exact_release_quoted(site, copy, new, problem):
    """cli-iface: the site names the exact product release it runs on; another shape is
    refused and says what to write."""
    assert site.info.release == "0.9.0"
    copy.replace("site.yml", 'release: "0.9.0"\n', new)
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_no_two_profiles_order_two_of_their_roles_oppositely():
    # A tier's order is one for the hosts of the whole site: two profiles that disagree leave a
    # site holding both kinds of host with no order for it ("no one order fits them all").
    positions = {name: {row.role: i for i, row in enumerate(rows)}
                 for name, rows in product_catalogue().profiles.items()}
    clashes = [(a, b, x, y)
               for a, b in itertools.combinations(positions, 2)
               for x, y in itertools.combinations(sorted(positions[a].keys() & positions[b]), 2)
               if (positions[a][x] < positions[a][y]) != (positions[b][x] < positions[b][y])]
    assert clashes == []
