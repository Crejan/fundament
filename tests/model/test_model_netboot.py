"""The boot set and what the boot service is handed: the contracts of netboot and its binding."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from fundament_model import ModelError, load_site
from fundament_model.bindings import Lookup, bind_pxe_server
from fundament_model.inventory import inventory
from fundament_model.netboot import boot_set, kernel_consoles, known_macs, serial_units
from fundament_model.profile_table import role_list

SITES = Path(__file__).parent / "fixtures" / "sites"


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
    assert bound["pxe_server_ubuntu_version"] == "24.04.5"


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
