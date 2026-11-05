"""The kernel block: the boot line's merge and the load's refusals."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError
from fundament_model.bindings import bind_dcv_license_server, bind_dcv_server
from fundament_model.machine import boot_line, isolated_cpus, kernel_row


def test_the_line_is_consoles_then_isolation_then_the_merge(copy):
    copy.replace("catalogue/classes.yml", "laptop:\n",
                 "laptop:\n  kernel: {cmdline: {add: [skew_tick=1]}}\n")
    copy.append("hosts/desk1.yml", "kernel:\n  flavour: realtime\n  isolated_cpus: 2-3,4\n"
                                   "  cmdline: {add: [nosmt]}\n")
    site = copy.load()
    assert kernel_row(site, "desk1")["flavour"] == "realtime"
    assert isolated_cpus(site, "desk1") == [2, 3, 4]
    assert boot_line(site, "desk1") == [
        "isolcpus=domain,managed_irq,2-4", "nohz_full=2-4", "rcu_nocbs=2-4", "skew_tick=1", "nosmt"]


def test_a_parameter_per_target_is_one_key_per_target(copy):
    # `video=` is read once per driver or connector, not once.
    copy.append("hosts/desk1.yml",
                "kernel:\n  cmdline: {add: [video=efifb:off, video=vesafb:off]}\n")
    assert boot_line(copy.load(), "desk1")[-2:] == ["video=efifb:off", "video=vesafb:off"]


@pytest.mark.parametrize(("block", "problem"), [
    ("kernel: {cmdline: {add: [console=ttyS0]}}", "console is written by the board's consoles"),
    ("kernel: {cmdline: {add: [a=1], remove: [a]}}", "cmdline adds and removes a"),
    ("kernel: {flavour: realtime, isolated_cpus: 0-3}", "holds CPU 0"),
    ("kernel: {flavour: nonesuch}", "flavour nonesuch is not in kernels.yml"),
    ("kernel: {isolated_cpus: 2-3}", "which isolates nothing"),
])
def test_a_bad_block_is_refused(copy, block, problem):
    copy.append("hosts/desk1.yml", block + "\n")
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_a_higher_level_replaces_only_by_removing(copy):
    copy.replace("catalogue/hardware/generic-desktop.yml", "cores: 8\n",
                 "cores: 8\nkernel: {cmdline: {add: [mitigations=off]}}\n")
    copy.append("hosts/desk1.yml", "kernel: {cmdline: {add: [mitigations=auto]}}\n")
    with pytest.raises(ModelError, match="to replace a lower level"):
        copy.load()


def test_the_seat_names_its_license_service_by_dns_name(copy):
    copy.append("services.yml", "license:\n  type: dcv-license\n  provided_by: {host: jump}\n"
                                "  segments: [office]\n"
                                "seat:\n  type: dcv\n  provided_by: {host: desk1}\n"
                                "  segments: [office]\n  params: {license: license}\n")
    site = copy.load()
    bound = bind_dcv_server(site, "desk1")
    assert re.fullmatch(r"5053@jump\..*", bound["dcv_server_license_endpoint"])
    assert bound["dcv_server_login_mode"] == "password_greeter"
    assert bind_dcv_license_server(site, "jump")["dcv_license_server_license"].ref == \
        "service/license/license-file"
