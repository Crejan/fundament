"""The one-time boot: the uplink's own IPv4 PXE entry, the reset by power state, IPMI only
where it has a word for the target."""

import pytest

from fundament_intake import boot
from fundament_intake.errors import IntakeError

OPTIONS = [boot.BootOption("Boot0000", "UEFI PXE IPv6", "MAC(02000000000E,0x1)/IPv6(...)", True),
           boot.BootOption("Boot0001", "UEFI PXE IPv4", "MAC(02000000000E,0x1)/IPv4(...)", True),
           boot.BootOption("Boot0002", "UEFI PXE IPv4", "MAC(02000000000F,0x1)/IPv4(...)", True)]


def test_pxe_option_is_the_uplinks_ipv4_entry():
    assert boot.pxe_option(OPTIONS, "02:00:00:00:00:0e").id == "Boot0001"
    assert boot.pxe_option(OPTIONS, "02:00:00:00:00:aa") is None


def test_plan_resets_by_power_state():
    calls = boot.plan_redfish("/S", {"PowerState": "On"}, "e1", None, "bios")
    assert calls[0][2]["Boot"]["BootSourceOverrideTarget"] == "BiosSetup"
    assert calls[0][3] == {"If-Match": "e1"} and calls[1][2] == {"ResetType": "ForceRestart"}
    assert boot.plan_redfish("/S", {"PowerState": "Off"}, None, "Boot0001", "pxe")[1][2] == \
        {"ResetType": "On"}


def test_ipmi_has_no_shell():
    with pytest.raises(IntakeError):
        boot._ipmitool("h", "192.0.2.11", [{"user": "u", "password": "p"}], "shell",
                       lambda *a, **k: None, lambda e: None)
