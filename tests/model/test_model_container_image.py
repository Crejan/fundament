"""A container is created by its parent's manager: the image and the OS family it names."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from fundament_model import ModelError, guest, product_catalogue
from fundament_model.inventory import check_findings, refused_inputs

ROLES = Path(__file__).resolve().parents[2] / "collections/ansible_collections/fundament/virt/roles"
INCUS_ROW = ("  debian-incus: {kind: incus-image, os: debian-12, arch: amd64, "
             "source: 'images:debian/12', cloud_init: none}\n")


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def incus_parent(copy, host: str = "anchor1") -> None:
    copy.replace(f"hosts/{host}.yml", "classes: [managed]", "classes: [managed, incus-host]")


def incus_container(copy) -> None:
    """A managed Debian container on the Incus host beside the example site's Proxmox ones."""
    incus_parent(copy)
    copy.write("hosts/ict1.yml", {
        "kind": "container", "os": "debian-12", "classes": ["managed"],
        "interfaces": [{"name": "net0", "type": "ethernet", "mac": "02:00:00:00:0a:09"}],
        "placement": {"parent": "anchor1", "vmid": 901}})
    copy.append("attachments/admin.yml", "43: {owner: ict1, interface: net0}\n")


def test_a_container_takes_an_image_its_parent_boots(copy):
    incus_container(copy)
    fails(copy, "container ict1: os debian-12: no image of virt.yml has that os and kind "
                "incus-image, which its parent anchor1 boots")
    # The Proxmox containers keep their template and the Incus one gets its own row.
    copy.replace("virt.yml", "images:\n", f"images:\n{INCUS_ROW}")
    site = copy.load()
    assert guest(site, "ict1").image.name == "debian-incus"
    assert guest(site, "jump").image.name == "debian-ct"


@pytest.mark.parametrize("host, image, problem", [
    ("ict1", "debian-ct", "image debian-ct is a template; a container on anchor1 takes "
                          "incus-image"),
    ("jump", "debian-incus", "image debian-incus is a incus-image; a container on hv1 takes "
                             "template"),
    ("vm1", "debian-incus", "image debian-incus is a incus-image; a container takes a template "
                            "or incus-image, a vm any other kind"),
])
def test_a_named_image_of_the_other_manager_is_refused(copy, host, image, problem):
    incus_container(copy)
    copy.replace("virt.yml", "images:\n", f"images:\n{INCUS_ROW}")
    data = copy.data(f"hosts/{host}.yml")
    data["placement"]["image"] = image
    copy.write(f"hosts/{host}.yml", data)
    fails(copy, problem)


def test_a_container_host_without_an_image_is_named_by_check_and_refused_before_any_task(copy):
    copy.replace("hosts/acme1.yml", "  image: debian-ct\n", "")
    site = copy.load()  # a site whose later hosts are not finished keeps loading
    assert guest(site, "acme1").image is None
    why = refused_inputs(site)["hv1"]["fundament.virt.lxc_container.lxc_container_guests"]
    assert "container acme1 has no image" in why and "placement" in why
    assert why in check_findings(site)  # the pre-flight refuses the node's run with the same text


def test_a_parent_that_lists_both_container_roles_is_refused(copy):
    incus_container(copy)
    copy.replace("virt.yml", "images:\n", f"images:\n{INCUS_ROW}")
    copy.replace("hosts/hv1.yml", "classes: [hypervisor, rack-server]",
                 "classes: [hypervisor, rack-server, incus-host]")
    fails(copy, "parent hv1 lists fundament.virt.lxc_container and fundament.virt.incus_container;"
                " both would create it")


def test_an_incus_image_has_a_source_and_nothing_a_template_reads(copy):
    copy.replace("virt.yml", "images:\n", "images:\n" + INCUS_ROW.replace(
        "cloud_init: none}", f"cloud_init: none, sha256: '{'0' * 64}'}}"))
    fails(copy, "image debian-incus: sha256 on a kind incus-image")


def test_a_container_reaches_only_an_os_family_its_role_has_a_row_for(copy):
    copy.write("catalogue/os.yml", {
        "families": {"nix": {"distributions": ["NixOS"]}},
        "definitions": {"nix-1": {"family": "nix", "release": "1"}}})
    copy.replace("virt.yml", "images:\n", "images:\n  nix-ct: {kind: template, os: nix-1, "
                 "arch: amd64, source: http://images.example.org/n.tar.zst, cloud_init: none}\n")
    copy.replace("hosts/jump.yml", "os: debian-12\n", "os: nix-1\n")
    fails(copy, "container jump: os nix-1 is of family nix, which has no row in "
                "fundament.virt.lxc_container's family table; state `like`")
    copy.write("catalogue/os.yml", {
        "families": {"nix": {"like": "debian", "distributions": ["NixOS"]}},
        "definitions": {"nix-1": {"family": "nix", "release": "1"}}})
    assert guest(copy.load(), "jump").image.name == "nix-ct"


@pytest.mark.parametrize("role", ["lxc_container", "incus_container"])
def test_every_os_family_with_a_collection_has_a_row_in_both_container_roles(role):
    table = yaml.safe_load((ROLES / role / "vars/main.yml").read_text())[f"{role}_family"]
    shipped = {name for name, f in product_catalogue().os_families.items()
               if f.collection is not None}
    assert shipped <= set(table), f"{role}: no row for {sorted(shipped - set(table))}"
