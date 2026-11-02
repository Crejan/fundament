"""The catalogue in two layers, typed parameters, the active rule and site.yml."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from fundament_model import (
    ModelError,
    active_classes,
    active_types,
    load_catalogue,
    load_site,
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


def test_a_test_may_hand_in_its_own_product(copy):
    product = product_catalogue()
    assert copy.load().catalogue.service_types["nfs"] is product.service_types["nfs"]
    assert load_site(copy.root, product=product).info.name == "example"


def test_hardware_is_unique_by_manufacturer_and_model(copy):
    copy.write("catalogue/hardware/twin.yml", {
        "manufacturer": "Example Systems", "model": "ES-1100", "description": "x",
        "firmware": "efi", "tpm": True})
    with pytest.raises(ModelError, match="hardware twin: Example Systems ES-1100 is hardware "
                                         "generic-server's already"):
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


def test_a_shared_slot_points_at_a_ref(copy):
    copy.replace("site.yml", "site/disk-passphrase}", "vault/x}")
    with pytest.raises(ModelError, match=re.escape("shared_slots disk-passphrase: ref")):
        copy.load()


def test_a_mirror_is_per_known_os_family(copy):
    copy.replace("site.yml", "mirrors: {debian:", "mirrors: {arch:")
    with pytest.raises(ModelError, match=re.escape("mirrors: unknown key(s) arch")):
        copy.load()


def test_a_provider_type_is_from_the_vocabulary(copy):
    copy.replace("site.yml", "type: public-dns", "type: rfc2136")
    with pytest.raises(ModelError, match="provider dns-host: type 'rfc2136' is not one of"):
        copy.load()


def test_an_unknown_model_file_is_refused(copy):
    copy.write("backup.yml", {"entries": {}})
    with pytest.raises(ModelError, match="backup.yml is no model file"):
        copy.load()


@pytest.mark.parametrize("rel", [
    "backup.yaml", "hosts/desk1.yaml", "attachments/office.yaml",
    # Ruling 6 (second round): every directory the loader reads, any case of the suffix.
    # New stems: a case-insensitive file system would overwrite desk1.yml with desk1.YML.
    "hosts/desk9.YML", "backup.Yml", "catalogue/classes.yaml",
    "catalogue/hardware/generic-box.YAML"])
def test_a_yaml_file_is_refused_not_ignored(copy, rel):
    """Decision 5's typo guard covers the other spelling of the extension too."""
    (copy.root / rel).write_text("x: 1\n")
    with pytest.raises(ModelError, match=re.escape(
            f"site example: {rel} is ignored; model files end in .yml")):
        copy.load()


@pytest.mark.parametrize("rel, problem", [
    ("hosts/sub/desk9.yml", "hosts/sub is no directory of the layout (none here)"),
    ("host/desk9.yml",
     "host is no directory of the layout (hosts, attachments, catalogue, public, collections)"),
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


def test_a_dot_file_is_no_model_file(copy):
    (copy.root / ".DS_Store").write_text("")
    (copy.root / "hosts" / ".desk1.yml.swp").write_text("")
    copy.load()


def test_the_store_public_halves_are_part_of_the_layout(copy):
    """Review round 1 finding 1: the secret store writes `public/<ref>.pub` into the site
    directory on init; the loader names the directory and never reads it, so the site
    loads afterwards, directly and through the registered site view."""
    from fundament_secrets import load_view
    from fundament_secrets.store import PUBLIC_DIR

    half = copy.root / PUBLIC_DIR / "site" / "automation-key.pub"
    half.parent.mkdir(parents=True)
    half.write_text("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIExampleKey automation\n")
    (copy.root / PUBLIC_DIR / "notes.yaml").write_text("never read\n")
    copy.load()
    copy.append("site.yml", "secrets: {type: git-crypt}\n")
    assert load_view(copy.root).name == "example"
