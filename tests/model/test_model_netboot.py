"""The boot set and what the boot service is handed: the contracts of netboot and its binding."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import jinja2
import pytest

from fundament_model import ModelError, load_site
from fundament_model.bindings import Lookup, bind_pxe_server
from fundament_model.inventory import inventory
from fundament_model.netboot import (
    boot_set,
    default_medium,
    kernel_consoles,
    known_macs,
    serial_units,
)
from fundament_model.profile_table import role_list

SITES = Path(__file__).parent / "fixtures" / "sites"
PXE = (Path(__file__).resolve().parents[2]
       / "collections/ansible_collections/fundament/enroll/roles/pxe_server")


@pytest.fixture(scope="module")
def site():
    return replace(load_site(SITES / "example"), automation_public="ssh-ed25519 AAAA x")


def test_a_hypervisor_boots_from_its_ports_in_use_never_the_bmc(site):
    assert boot_set(site, "hv1") == ["02:00:00:00:01:01"]


def test_one_mac_on_two_hosts_names_both(site):
    h = site.hosts["hv1"]
    desk = site.hosts["desk1"]
    twin = replace(desk, interfaces=(replace(h.interfaces[0], bridge=None, uplink=True),))
    other = replace(site, hosts={**site.hosts, "desk1": twin})
    with pytest.raises(ModelError, match="is desk1 and hv1"):
        known_macs(other)


def test_the_binding_hands_a_bare_address_and_lazy_secrets(site):
    bound = bind_pxe_server(site, "hv1")
    assert "/" not in bound["pxe_server_address"]
    assert bound["pxe_server_known"]["02:00:00:00:01:01"] == "hv1"
    assert bound["pxe_server_install_passphrase"] == Lookup("service/netboot/install-passphrase")
    assert [m["version"] for m in bound["pxe_server_ubuntu_media"]] == ["24.04.5"]


def test_a_coverage_exemption_names_a_host(site):
    svc = replace(site.services["netboot"], params={"coverage_exempt": ["nobody"]})
    other = replace(site, services={**site.services, "netboot": svc})
    with pytest.raises(ModelError, match="coverage_exempt: no host nobody"):
        bind_pxe_server(other, "hv1")


def test_every_board_console_reaches_the_menu(site):
    assert kernel_consoles(site).split()[0] == "console=tty0"
    assert "console=ttyS1,115200n8" in kernel_consoles(site)
    assert serial_units(site) == ["1"]


def test_an_action_row_projects_inputs_and_never_runs(site):
    assert "fundament.enroll.bmc_setup" not in [e.role for e in role_list(site, "hv1")]
    projected = inventory(site).hosts["hv1"]
    assert projected["bmc_setup_address"]
    assert "fundament.enroll.pxe_server" in [e.role for e in role_list(site, "hv1")]
    assert inventory(site).groups["type_pxe"] == ("hv1",)


def test_a_machine_may_read_the_install_passphrase_nothing_else_of_the_boot_service(site):
    from fundament_model import host_slots

    assert "service/netboot/install-passphrase" in host_slots(site, "desk1")
    assert "service/netboot/install-root-hash" not in host_slots(site, "desk1")
    assert "service/netboot/install-passphrase" not in host_slots(site, "vm1")


# --- one medium per Ubuntu release -------------------------------------------

ROW_24 = '    version: "24.04.5"\n    cloud_init: none\n'


def add_image(copy, row: str) -> None:
    copy.replace("virt.yml", ROW_24, ROW_24 + row)


def two_releases(copy):
    """The fixture with an installer for 24.04 and one for 26.04, and a machine of each."""
    add_image(copy, "  ubuntu-installer-26:\n    kind: iso\n    os: ubuntu-26.04-server\n"
              "    arch: amd64\n    source: http://images.example.org/ubuntu-26.04.1-live.iso\n"
              '    version: "26.04.1"\n    cloud_init: none\n')
    copy.replace("hosts/desk1.yml", "os: debian-12", "os: ubuntu-24.04-server")
    copy.replace("hosts/anchor1.yml", "os: debian-12", "os: ubuntu-26.04-server")
    return copy.load()


def test_the_boot_service_serves_one_medium_per_release_and_arms_the_hosts_own(copy):
    both = replace(two_releases(copy), automation_public="ssh-ed25519 AAAA x")
    bound = bind_pxe_server(both, "hv1")
    assert [(m["release"], m["version"]) for m in bound["pxe_server_ubuntu_media"]] == [
        ("24.04", "24.04.5"), ("26.04", "26.04.1")]
    assert bound["pxe_server_installable"] == {"anchor1": "26.04", "desk1": "24.04"}
    assert "hv1" not in bound["pxe_server_installable"]  # debian: no medium
    for host, kernel, iso in (("desk1", "/ubuntu/24.04/vmlinuz", "${ubuntu_iso_2404}"),
                              ("anchor1", "/ubuntu/26.04/vmlinuz", "${ubuntu_iso_2604}")):
        armed = render("armed.cfg.j2", bound, pxe_server_target=host)
        assert kernel in armed and f"url={iso} " in armed and f"/autoinstall/{host}/" in armed
    menu = render("grub.cfg.j2", bound)
    assert "set ubuntu_iso_2404=http://${http_server}/ubuntu/ubuntu-24.04.5-live-server" in menu
    assert "set ubuntu_iso_2604=http://${http_server}/ubuntu/ubuntu-26.04.1-live-server" in menu
    assert menu.count("/autoinstall/\" ") == 2


def test_two_media_of_one_release_are_refused_naming_both(copy):
    add_image(copy, "  second-installer: {kind: iso, os: ubuntu-24.04-server, arch: amd64, "
              'source: "http://images.example.org/other.iso", version: "24.04.4", '
              "cloud_init: none}\n")
    with pytest.raises(ModelError, match="second-installer, ubuntu-installer.*one medium per"):
        copy.load()


def test_the_medium_meant_without_a_name_is_the_only_one_or_the_default_os(copy):
    both = two_releases(copy)
    assert default_medium(both) is None
    chosen = replace(both, info=replace(both.info, default_os="ubuntu-26.04-server"))
    assert default_medium(chosen).os == "ubuntu-26.04-server"


def render(template: str, bound: dict, **extra) -> str:
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(PXE / "templates")),
                             trim_blocks=True, undefined=jinja2.StrictUndefined)
    return env.get_template(template).render(**bound, pxe_server_http_port=8080,
                                             pxe_server_grub_timeout=30,
                                             pxe_server_known_exit_seconds=3,
                                             pxe_server_rescue_user="ansible", **extra)
