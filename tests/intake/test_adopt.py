"""Adoption's stops: the lockout before the BMC locks, an onboard port the board's row does
not name, a CPU no row carries."""

import urllib.error

import pytest
from intake_fakes import FakeBmc, bmc_tree

from fundament_intake import adopt, redfish
from fundament_intake.errors import CPU_VARIANT, LOCKOUT, ONBOARD, IntakeError
from fundament_model import load_site

BMC = "02:00:00:00:0a:10"
NICS = [("Onboard_1", "02:00:00:00:0a:0e"), ("Onboard_2", "02:00:00:00:0a:0f"),
        ("Offboard_1_1", "02:00:00:00:0c:02"), ("Offboard_1_0", "02:00:00:00:0c:01")]


def facts(tree):
    bmc = FakeBmc(tree)
    rec = redfish.Recorder(bmc.connect("192.0.2.50", "admin", "secret"), {})
    return redfish.read_facts(rec, "/redfish/v1/Systems/Self")


def test_three_refusals_stop_before_the_lockout():
    bmc = FakeBmc(bmc_tree(BMC, NICS), password="none of these")
    factory = {f"SN-{n}": {"user": "admin", "password": f"pw{n}"} for n in range(5)}
    pauses = []
    with pytest.raises(IntakeError) as exc:
        redfish.identify(bmc.connect, "192.0.2.50", factory, set(), None, pauses.append,
                         lambda e: None, {})
    assert exc.value.code == LOCKOUT and len(pauses) == 2


def test_the_named_carton_is_tried_first_and_alone():
    bmc = FakeBmc(bmc_tree(BMC, NICS), password="pw3")
    factory = {f"SN-{n}": {"user": "admin", "password": f"pw{n}"} for n in range(5)}
    who = redfish.identify(bmc.connect, "192.0.2.50", factory, set(), "SN-3", lambda s: None,
                           lambda e: None, {})
    assert who.serial == "SN-3"


def test_layout_onboard_by_offset_then_addin_by_card_and_port(site_dir):
    site = load_site(site_dir)
    f = facts(bmc_tree(BMC, NICS))
    profile = adopt.match_hardware(site, f)
    rows = adopt.nic_rows(profile, f, BMC)
    assert [(r.name, r.mac) for r in rows] == [
        ("lan0", "02:00:00:00:0a:0e"), ("lan1", "02:00:00:00:0a:0f"),
        ("port0", "02:00:00:00:0c:01"), ("port1", "02:00:00:00:0c:02")]
    assert rows[2].description == "Example 2-port NIC port 1, PCI 00:41.0"
    assert redfish.board_serial(f, profile.bmc["serial_field"]) == "BRD-0001"


def test_an_unreported_onboard_port_is_a_todo(site_dir):
    f = facts(bmc_tree(BMC, NICS[1:]))
    rows = adopt.nic_rows(adopt.match_hardware(load_site(site_dir), f), f, BMC)
    assert rows[0].mac is None and rows[0].expected == "02:00:00:00:0a:0e"


def test_an_onboard_port_the_row_does_not_name_stops(site_dir):
    f = facts(bmc_tree(BMC, NICS + [("Onboard_3", "02:00:00:00:0a:0d")]))
    with pytest.raises(IntakeError) as exc:
        adopt.nic_rows(adopt.match_hardware(load_site(site_dir), f), f, BMC)
    assert exc.value.code == ONBOARD


def test_a_cpu_no_row_carries_stops(site_dir):
    with pytest.raises(IntakeError) as exc:
        adopt.match_hardware(load_site(site_dir), facts(bmc_tree(BMC, NICS, cpu="Other CPU")))
    assert exc.value.code == CPU_VARIANT


def test_a_refused_login_is_an_http_error_of_the_enroll_client():
    assert redfish.http_error() is urllib.error.HTTPError


def test_a_board_in_two_cpu_variants_loads_and_adopt_picks_by_the_cpu(site_dir):
    catalogue = site_dir / "catalogue"
    with (catalogue / "cpus.yml").open("a") as out:
        out.write("example-cpu32:\n  model: Example CPU 32\n  cores: 32\n  base_mhz: 2000\n")
    server = (catalogue / "hardware" / "generic-server.yml").read_text()
    (catalogue / "hardware" / "generic-server-32.yml").write_text(
        server.replace("cpu: example-cpu16", "cpu: example-cpu32"))
    site = load_site(site_dir)
    assert adopt.match_hardware(site, facts(bmc_tree(BMC, NICS, cpu="Example CPU 32"))
                                ).name == "generic-server-32"
    assert adopt.match_hardware(site, facts(bmc_tree(BMC, NICS))).name == "generic-server"
