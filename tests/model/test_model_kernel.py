"""The kernel block: the boot line's merge and the load's refusals."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError
from fundament_model.bindings import Refusal, bind_boot, bind_dcv_license_server, bind_dcv_server
from fundament_model.machine import boot_line, isolated_cpus, kernel_row
from fundament_model.policy import flows_between_segments
from fundament_model.profile_table import input_refusals, params_for
from fundament_model.query import address, seat_manager_seats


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


def test_a_seat_reaches_a_license_server_without_a_name_through_its_forward(second):
    # The licence server sits on the spoke's bridge; the spoke publishes it on its tunnel address.
    tunnel = address(second, "probe", "remote")
    assert bind_dcv_server(second, "jump")["dcv_server_license_endpoint"] == f"5053@{tunnel}"
    tunnel = f"{tunnel}/32"
    # The seat's flow crosses the appliance toward the forward, on both of the forwarded ports.
    assert sorted({(r.destinations, str(r.ports)) for r in flows_between_segments(second)
                   if r.flow == "license-cloud-license-jump"}) == [
        ((tunnel,), "5053"), ((tunnel,), "5054")]


@pytest.mark.parametrize("forwards, endpoint", [
    ("", None),
    ("  forwards:\n    - {endpoint: rlm, via: hv1, segment: admin, port: 15053, from: any}\n",
     r"15053@hv1\.admin\..*"),
], ids=["refused", "forwarded"])
def test_a_license_server_without_a_name_is_reached_through_a_forward_or_refused(
        copy, forwards, endpoint):
    copy.append("services.yml", "license:\n  type: dcv-license\n  provided_by: {host: robot1}\n"
                                f"{forwards}"
                                "seat:\n  type: dcv\n  provided_by: {host: desk1}\n"
                                "  segments: [office]\n  params: {license: license}\n")
    bound = bind_dcv_server(copy.load(), "desk1")["dcv_server_license_endpoint"]
    if endpoint is None:
        assert isinstance(bound, Refusal) and bound.why.endswith("no forward of its rlm endpoint")
    else:
        # The via host's name on a zoned segment, so moving the forward is a DNS edit.
        assert re.fullmatch(endpoint, bound)


@pytest.mark.parametrize("seat, endpoint", [
    ("", None),
    ("seat:\n  type: dcv\n  provided_by: {class: desktop}\n  params: {license: license}\n",
     r"5053@jump\..*"),
    ("seat:\n  type: dcv\n  provided_by: {class: desktop}\n  params: {license: ''}\n", ""),
], ids=["refused", "licensed", "provider-licensed"])
def test_a_host_that_runs_the_dcv_server_states_its_dcv_service(copy, seat, endpoint):
    # The product never guesses a licence: no dcv service is refused, an empty license is stated.
    copy.replace("hosts/desk1.yml", "os: debian-12\nclasses: [laptop]\n",
                 "os: ubuntu-24.04-server\nclasses: [laptop, desktop]\n")
    copy.append("services.yml", "license:\n  type: dcv-license\n  provided_by: {host: jump}\n"
                                f"  segments: [office]\n{seat}")
    site = copy.load()
    key = "fundament.workstation.dcv_server.dcv_server_license_endpoint"
    assert key in params_for(site, "desk1")
    refused = input_refusals(site, "desk1").get(key)
    if endpoint is None:
        assert refused == (
            "host desk1 runs the DCV server but provides no dcv service: state a dcv service its "
            "class provides, with params.license naming the dcv-license service (empty when the "
            "provider licenses DCV itself)")
    else:
        assert refused is None
        assert re.fullmatch(endpoint, params_for(site, "desk1")[key].value)


@pytest.mark.parametrize("provider, forwards", [
    ("jump", "  segments: [backend]\n  forwards:\n    - {endpoint: rlm, via: hv1, segment: admin, "
             "port: 15053, from: {segment: nodes}}\n"),
    ("store", ""),
], ids=["routed", "unrouted"])
def test_a_booked_node_checks_out_at_an_address_its_tunnel_routes(copy, provider, forwards):
    # The builder's values are the image's: a clone routes only the tunnel's destinations, so
    # neither the provider's name nor the forward's address on a site segment reaches it, nor
    # an address routed for another service (jump's wiki).
    copy.replace("hosts/spoke1.yml", "os: debian-12\nclasses: [edge-node]\n",
                 "os: ubuntu-24.04-server\nclasses: [edge-node, cloud-node]\n")
    copy.append("services.yml", "license:\n  type: dcv-license\n"
                                f"  provided_by: {{host: {provider}}}\n{forwards}"
                                "node-seat:\n  type: dcv\n  provided_by: {class: cloud-node}\n"
                                "  params: {license: license}\n")
    site = copy.load()
    bound = bind_dcv_server(site, "spoke1")["dcv_server_license_endpoint"]
    if forwards:
        assert bound == f"5053@{address(site, 'jump', 'backend')}"
    else:
        assert isinstance(bound, Refusal) and bound.why.endswith(
            "at no address their tunnel nodes routes; state a forward or a flow from nodes to it")


@pytest.mark.parametrize(("flavour", "packages"), [
    ("hwe", ["linux-image-generic-hwe-26.04", "linux-headers-generic-hwe-26.04"]),
    ("realtime", ["linux-image-realtime", "linux-headers-realtime", "linux-tools-realtime"]),
    ("lowlatency", None),
])
def test_a_26_04_host_binds_only_kernels_its_release_ships(copy, flavour, packages):
    copy.replace("hosts/desk1.yml", "os: debian-12\n", "os: ubuntu-26.04-server\n")
    copy.append("hosts/desk1.yml", f"kernel: {{flavour: {flavour}}}\n")
    if packages is None:
        with pytest.raises(ModelError, match="flavour lowlatency has no packages for ubuntu 26.04"):
            copy.load()
        return
    wanted = bind_boot(copy.load(), "desk1")["boot_kernel"]["packages"]
    assert wanted.get("26.04", wanted.get("any")) == packages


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


def test_a_seat_the_seat_manager_does_not_offer_is_not_a_seat(copy):
    """The seats are the dcv providers on the manager's trusted segments, less the booking
    estate's node class, whose DCV is the booked nodes' own."""
    copy.replace("hosts/spoke1.yml", "os: debian-12\nclasses: [edge-node]\n",
                 "os: ubuntu-24.04-server\nclasses: [edge-node, cloud-node]\n")
    copy.append("services.yml", "desk-seat:\n  type: dcv\n  provided_by: {host: desk1}\n"
                                "  params: {license: ''}\n"
                                "node-seat:\n  type: dcv\n  provided_by: {class: cloud-node}\n"
                                "  params: {license: ''}\n"
                                "bench-seat:\n  type: dcv\n  provided_by: {host: hv1}\n"
                                "  params: {license: ''}\n")
    site = copy.load()
    assert seat_manager_seats(site) == ["desk1", "hv1"]
    copy.replace("services.yml", "trusted_segments: [admin, office]", "trusted_segments: [backend]")
    assert seat_manager_seats(copy.load()) == ["hv1"]


def test_a_site_without_a_seat_manager_has_no_seat_set(copy_two):
    assert seat_manager_seats(copy_two.load()) is None
