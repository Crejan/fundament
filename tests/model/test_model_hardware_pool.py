"""home-fix-a: a device's pool on a segment, the hypervisor's default memory reserve, a console
on another host's serial port, and wake-on-LAN owned by the boot role."""

from __future__ import annotations

import pytest

from fundament_model import ModelError, memory_budget
from fundament_model.bindings import bind_boot
from fundament_model.entities import memory_reserve_default
from fundament_model.guests import MemoryBudget
from fundament_model.query import device_pool


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError) as caught:
        copy.load()
    assert any(problem in p for p in caught.value.problems), caught.value.problems


# --- a device's pool ------------------------------------------------------------------------


def _device_pool(copy, first: int = 40, last: int = 60, provider: str = "sw1") -> None:
    copy.replace("segments.yml", "  zone: guest\n  dhcp: true\n",
                 f"  zone: guest\n  pool: {{provider: {provider}, first: {first}, last: {last}}}\n")
    copy.replace("services.yml", "segments: [admin, office, guest]", "segments: [admin, office]")


def test_a_device_leases_a_pool_the_product_documents_and_stays_out_of(copy):
    _device_pool(copy)
    site = copy.load()
    assert not site.segments["guest"].dhcp
    assert device_pool(site, "guest") == ("sw1", "192.0.2.168", "192.0.2.188")
    assert device_pool(site, "office") is None


def test_an_attachment_inside_a_devices_pool_is_refused(copy):
    _device_pool(copy, first=1, last=5)  # the firewall's gateway address is index 1
    fails(copy, "segment guest pool: fw's attachment 1 lies in the range 1-5 that sw1 leases")


def test_a_devices_pool_names_a_device(copy):
    _device_pool(copy, provider="hv1")
    fails(copy, "segment guest pool: provider hv1 is no host of kind device")


def test_a_segment_is_leased_by_the_product_or_by_a_device(copy):
    copy.replace("segments.yml", "  zone: guest\n  dhcp: true\n",
                 "  zone: guest\n  dhcp: true\n  pool: {provider: sw1, first: 40, last: 60}\n")
    fails(copy, "segment guest: dhcp and pool together")


# --- the memory reserve -------------------------------------------------------------------


def test_a_profile_without_a_reserve_gets_the_products_default(copy):
    copy.replace("catalogue/hardware/generic-server.yml", "memory_reserve: 8192\n", "")
    site = copy.load()
    assert memory_reserve_default(65536) == 2048 + 6553
    assert memory_budget(site, "hv1") == MemoryBudget("hv1", 65536, 8601, 6912, 65536 - 8601 - 6912)


# --- a console on another host --------------------------------------------------------------


def test_a_console_via_another_host_is_a_recorded_relation(copy):
    copy.append("hosts/desk1.yml", "console: {via: hv1}\n")
    assert copy.load().hosts["desk1"].console_via == "hv1"


@pytest.mark.parametrize("via, problem", [
    ("desk1", "host desk1: console via itself"),
    ("nobody", "host desk1: console via nobody is no host of the site"),
])
def test_a_console_hangs_on_a_site_host_and_never_on_itself(copy, via, problem):
    copy.append("hosts/desk1.yml", f"console: {{via: {via}}}\n")
    fails(copy, problem)


# --- wake-on-LAN -------------------------------------------------------------------------


def test_boot_sets_wake_on_lan_on_the_default_routes_port(site):
    # hv1's board wakes on LAN; its default route leaves the bridge vmbr0, whose port lan0 the
    # product pins: the drop-in mechanism.
    values = bind_boot(site, "hv1")
    assert (values["boot_wol_interface"], values["boot_wol_pinned"]) == ("lan0", True)
    desk = bind_boot(site, "desk1")  # a board without wol
    assert (desk["boot_wol_interface"], desk["boot_wol_pinned"]) == ("", False)


def test_an_unpinned_port_gets_the_ethtool_unit(copy):
    copy.replace("hosts/hv1.yml", "classes: [hypervisor, rack-server]",
                 "classes: [hypervisor, rack-server]\nnetwork_managed: false")
    values = bind_boot(copy.load(), "hv1")
    assert (values["boot_wol_interface"], values["boot_wol_pinned"]) == ("lan0", False)
