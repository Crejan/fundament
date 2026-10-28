"""Hosts outside the converge, parked hosts, host keys, hubs and the inventory projection."""

from __future__ import annotations

import re
from dataclasses import replace

import pytest

from fundament_model import (
    Finding,
    HostKey,
    Hub,
    ModelError,
    connection,
    host_keys,
    hosts_with_class,
    hubs_of,
    inventory,
    reboot_tiers,
    role_list,
    tier_of,
    unreachable_targets,
)
from fundament_model.guests import Connection
from fundament_model.inventory import check_inventory, group_name


def fails(copy, problem: str) -> None:
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


def test_a_play_target_outside_the_converge(site, second):
    robot = site.hosts["robot1"]
    assert robot.login == {"user": "robot", "become": "none"} and robot.reach == "jump"
    assert connection(site, "robot1") == Connection("ssh", "198.51.100.10", "jump", "robot")
    assert connection(second, "lab1").user == "bench"


def test_a_cloud_vm_is_reached_on_its_tunnel_after_the_first_contact(site):
    assert connection(site, "spoke1") == Connection("ssh", "198.51.100.138", None,
                                                    bootstrap="provider-address")


@pytest.mark.parametrize("rel, old, new, problem", [
    ("hosts/desk1.yml", "kind: machine\n", "kind: machine\nlogin: {user: a, become: sudo}\n",
     "machine desk1: login and reach are for a play target outside the converge"),
    ("hosts/robot1.yml", "reach: {via: jump}", "reach: {via: carrier}",
     "machine robot1: reach via carrier, which is no host"),
    ("hosts/robot1.yml", "login: {user: robot, become: none}\n", "",
     "machine robot1: reach without login"),
    ("hosts/robot1.yml", "become: none", "become: su",
     "host robot1 login: become 'su' is not one of none, sudo, sudo-password"),
    ("hosts/robot1.yml", "reach: {via: jump}", "reach: {host: jump}",
     "host robot1 reach: missing via"),
    ("hosts/old1.yml", "parked: true", "parked: maybe",
     "host old1: parked 'maybe' is not true or false"),
])
def test_bad_play_targets_are_refused(copy, rel, old, new, problem):
    copy.replace(rel, old, new)
    fails(copy, problem)


def test_a_parked_host_takes_part_in_nothing(site):
    assert role_list(site, "old1") == () and tier_of(site, "old1") is None
    assert hubs_of(site, "old1") == ()
    assert "old1" not in hosts_with_class(site, "workstation")
    assert all("old1" not in tier for tier in reboot_tiers(site))
    assert inventory(site).groups["parked"] == ("old1",)
    assert inventory(site).hosts["old1"] == {"fundament_host": "old1", "fundament_kind": "machine"}


def test_a_parked_host_is_no_flow_source(copy):
    copy.append("policy.yml", "  old-desk: {from: {host: old1}, to: {service: wiki}, "
                              "action: allow}\n")
    fails(copy, "flow old-desk from: old1 is parked; a parked host is no flow source")


def test_host_keys_and_the_become_password(site, second, copy):
    managed = ("anchor1", "desk1", "hv1", "jump", "old1", "spoke1", "store")
    keys = host_keys(site)
    assert {h: k for h, k in keys.items() if k.public} == {
        h: HostKey(f"host/{h}/ssh-host-key", True) for h in managed}
    # A play target has a slot too (review 5 ruling 12, revising decision 36 C2): the
    # operator imports its public key lines; the product never makes it.
    assert keys["robot1"] == HostKey("host/robot1/ssh-host-key", False)
    assert host_keys(second)["lab1"] == HostKey("host/lab1/ssh-host-key", False)
    from fundament_model.secret_slots import derive
    refs = {d.ref: d.slot for d in derive(second)[0]}
    assert refs["host/lab1/become-password"].gate == "stop"
    target = refs["host/lab1/ssh-host-key"]
    assert (target.kind, target.gate, target.generator) == ("text", "stop", None)
    assert refs["host/hv1/ssh-host-key"].generator == "ssh-key"
    assert "host/robot1/become-password" not in {d.ref for d in derive(site)[0]}
    # A pointer sends the runner to the value the host key slot points at.
    copy.append("hosts/hv1.yml", "secrets: {ssh-host-key: host/jump/ssh-host-key}\n")
    assert host_keys(copy.load())["hv1"] == HostKey("host/jump/ssh-host-key", True)


def test_hubs_of_a_host(site, second):
    assert hubs_of(site, "desk1") == (
        Hub("dir1", ("identity",)),  # a realm member
        Hub("fw", ("dhcp", "dns", "router")),
        Hub("store", ("scrape",)))
    assert hubs_of(second, "desk1") == (Hub("fw", ("dhcp", "router")),)  # local: no realm


def test_a_backup_host_is_a_hub_of_its_source(copy):
    copy.replace("backups.yml", "  wiki-state:\n    host: jump", "  wiki-state:\n    host: store")
    assert Hub("store", ("backup", "scrape")) in hubs_of(copy.load(), "jump")


def test_the_projection(site):
    inv = inventory(site)
    assert "sw1" not in inv.hosts and "ups1" not in inv.hosts  # devices are never projected
    hv1 = inv.hosts["hv1"]
    assert (hv1["ansible_host"], hv1["ansible_user"]) == ("192.0.2.10", "root")
    assert hv1["fundament_classes"] == ["hypervisor", "managed", "rack-server"]
    assert hv1["fundament_profiles"] == ["base", "rack"] and hv1["fundament_tier"] == "hypervisor"
    assert hv1["fundament_roles"][2] == {"role": "example.site.realtime", "phase": "os",
                                         "tags": []}
    assert hv1["fundament_params"]["example.site.realtime.realtime_isolcpus"] == {
        "value": "2-15", "level": "cpu"}
    assert hv1["realtime_isolcpus"] == "2-15"  # the role input under its own name
    assert list(hv1) == sorted(hv1)
    # acme1 provides no sshd: reached through its node.
    acme = inv.hosts["acme1"]
    assert (acme["ansible_connection"], acme["proxmox_vmid"], acme["ansible_host"],
            acme["fundament_parent"]) == ("community.proxmox.proxmox_pct_remote", 204,
                                          "192.0.2.10", "hv1")
    robot = inv.hosts["robot1"]
    assert robot["fundament_jump"] == {"host": "jump", "address": "192.0.2.67", "user": "root"}
    assert robot["ansible_become"] is False and robot["fundament_roles"] == []
    assert inv.hosts["spoke1"]["fundament_bootstrap"] == "provider-address"
    assert inv.all_vars["ansible_ssh_common_args"] == "-o IdentitiesOnly=yes"


def test_a_managed_host_without_a_connection_is_listed(copy):
    # The deny takes jump's ssh too, which leaves it a pct carrier: robot1 hops through
    # hv1 here (test_a_container_carrier_denied_ssh_is_a_finding has the other case).
    copy.replace("hosts/robot1.yml", "reach: {via: jump}", "reach: {via: hv1}")
    copy.append("policy.yml", "  no-office-ssh: {from: admin-sources, to: {segment: office}, "
                              "action: deny, order: early}\n")
    site = copy.load()
    inv = inventory(site)
    assert "desk1" in inv.unreachable
    assert "ansible_host" not in inv.hosts["desk1"]
    # Decision 43: the load reports it, naming the rule that denied the connection.
    assert _reach(site.findings) == (inv.unreachable["desk1"],)
    assert "192.0.2.84: flow no-office-ssh (deny) on desk1" in site.findings[0]


def _reach(findings: tuple[str, ...]) -> tuple[str, ...]:
    """The reach findings (decision 43), without the binding refusals (decision 51)."""
    return tuple(f for f in findings if "automation-key.pub is missing" not in f)


def test_the_fixture_findings(site, second):
    assert [f.split(":")[0] for f in _reach(site.findings)] == ["desk1"]
    assert [f.split(":")[0] for f in _reach(second.findings)] == ["desk1"]
    # Without the automation key's public half every admin_keys host is a finding too.
    assert {f.split(":")[0] for f in site.findings} - {"desk1"} == {
        f"host {h}" for h in inventory(site).groups["managed"]}


def test_the_become_password_is_a_lazy_lookup(second):
    lab = inventory(second).hosts["lab1"]
    assert lab["ansible_become_method"] == "sudo"
    assert lab["ansible_become_password"] == (
        "{{ lookup('fundament.core.secret', 'host/lab1/become-password') }}")


def test_groups(site):
    groups = inventory(site).groups
    assert groups["class_directory_client"] == ("desk1", "jump", "store")
    assert groups["kind_machine"] == ("anchor1", "desk1", "hv1", "robot1")
    assert groups["parent_hv1"] == ("acme1", "dir1", "jump", "store", "vm1")
    assert groups["hw_generic_server"] == ("hv1",)
    assert groups["profile_rack"] == ("hv1",)
    assert groups["profile_kiosk"] == () and groups["class_kiosk"] == ()  # kept empty
    assert groups["managed"] == ("anchor1", "desk1", "hv1", "jump", "spoke1", "store")
    assert "kind_device" not in groups
    assert list(groups) == sorted(groups)


# One process per hash seed: set and dict order would differ between runs, not within one.
_DUMP = ("import json, sys; from fundament_model import inventory, load_site; "
         "inv = inventory(load_site(sys.argv[1])); "
         "print(json.dumps([inv.hosts, inv.groups, inv.all_vars, inv.unreachable], "
         "sort_keys=False, default=str))")


@pytest.mark.parametrize("name", ["example", "example-two"])
def test_the_projection_is_byte_stable_across_processes(sites_dir, name):
    import os
    import subprocess
    import sys

    def dump(seed: str) -> str:
        env = {**os.environ, "PYTHONHASHSEED": seed}
        return subprocess.run([sys.executable, "-c", _DUMP, str(sites_dir / name)], env=env,
                              capture_output=True, text=True, check=True).stdout
    first = dump("1")
    assert first and all(dump(seed) == first for seed in ("2", "77"))


def test_colliding_group_names_are_refused(site):
    assert group_name("hw", "a-b.c") == "hw_a_b_c"
    cat = site.catalogue
    clash = replace(site, catalogue=replace(cat, profiles={**cat.profiles, "x-y": (), "x_y": ()}),
                    cache={})
    assert check_inventory(clash) == [
        "inventory group profile_x_y: profile x-y and profile x_y map to it"]
    with pytest.raises(ModelError, match="profile x-y and profile x_y"):
        inventory(clash)


@pytest.mark.parametrize("name", ["managed", "parked", "all", "ungrouped"])
def test_a_host_named_like_a_fixed_group_is_refused_at_load(copy, name):
    # The loader's check_inventory path: every axis name is a slug, so two model names
    # never share a computed group through files; a fixed group's name can be taken.
    copy.write(f"hosts/{name}.yml", {"kind": "machine", "login": {"user": "x",
                                                                  "become": "none"}})
    with pytest.raises(ModelError, match=re.escape(
            f"host {name}: named like the inventory group {name}; rename the host")):
        copy.load()


def test_a_play_target_behind_an_unreachable_carrier_is_a_finding(copy):
    copy.replace("hosts/robot1.yml", "reach: {via: jump}", "reach: {via: hv1}")
    copy.append("policy.yml", "  no-admin-ssh: {from: admin-sources, to: {segment: admin}, "
                              "action: deny, order: early}\n")
    site = copy.load()  # decision 43: it loads, the carrier's reason is the finding
    inv = inventory(site)
    assert inv.unreachable["robot1"].startswith("robot1: carrier hv1 has no connection: ")
    assert "ansible_host" not in inv.hosts["robot1"]
    assert inv.unreachable["robot1"] in site.findings
    # The structured form the runner's pre-flight reads, keyed by host (decision 43).
    found = unreachable_targets(site)
    assert {h: f.via for h, f in found.items()} == {
        "anchor1": None, "desk1": None, "hv1": None, "robot1": "hv1", "store": "hv1"}
    robot, store, desk = found["robot1"], found["store"], found["desk1"]
    assert (robot.via, store.via, desk.via) == ("hv1", "hv1", None)
    assert robot.rule.startswith("hv1: the controller reaches no ssh endpoint")
    assert "flow no-admin-ssh (deny) on hv1" in robot.rule
    assert desk.rule.startswith("the controller reaches no ssh endpoint on it")
    assert _reach(site.findings) == tuple(f.line for f in found.values())
    assert all(isinstance(f, Finding) and f.host == h for h, f in found.items())


@pytest.mark.parametrize("via, problem", [
    ("robot1", "host robot1: reach via robot1: a host is not its own carrier"),
    ("fw", "host robot1: reach via fw: the carrier holds no segment of robot1"),
    ("sw1", "host robot1: reach via sw1: the carrier holds no segment of robot1"),
])
def test_a_carrier_is_a_direct_ssh_hop(copy, via, problem):
    copy.replace("hosts/robot1.yml", "reach: {via: jump}", f"reach: {{via: {via}}}")
    with pytest.raises(ModelError, match=re.escape(problem)):
        copy.load()


@pytest.mark.parametrize("deny", [False, True])
def test_a_pct_carrier_is_a_finding_not_a_refusal(copy, deny):
    """Ruling 3 as decided against decision 43: store is reached by pct always; jump only
    once a flow denies its ssh. Either way the target is a finding and the site loads."""
    via = "jump" if deny else "store"
    copy.replace("hosts/robot1.yml", "reach: {via: jump}", f"reach: {{via: {via}}}")
    if deny:
        copy.append("policy.yml", "  no-office-ssh: {from: admin-sources, to: {segment: "
                                  "office}, action: deny, order: early}\n")
    site = copy.load()
    found = unreachable_targets(site)["robot1"]
    assert (found.via, found.rule) == (
        via, f"{via} is reached by pct through its node hv1, no ssh hop")
    assert found.line == (f"robot1: carrier {via} reached by pct through its node hv1; name a "
                          "carrier the controller reaches by ssh")
    inv = inventory(site)
    assert inv.unreachable["robot1"] == found.line and found.line in site.findings
    assert "ansible_host" not in inv.hosts["robot1"] and "fundament_jump" not in inv.hosts[
        "robot1"]


def test_a_carrier_with_reach_of_its_own_is_refused(copy):
    # A second play target on the backend segment, reached through robot1: a chain.
    copy.write("hosts/robot2.yml", {"kind": "machine", "login": {"user": "robot",
                                                                 "become": "none"},
                                    "reach": {"via": "robot1"}})
    copy.append("attachments/backend.yml", '11: {owner: robot2, static: true, '
                                           'mac: "02:00:00:00:09:02"}\n')
    with pytest.raises(ModelError, match=re.escape(
            "host robot2: reach via robot1: the carrier has reach via jump itself; a carrier "
            "is reached directly")):
        copy.load()
    copy.replace("hosts/robot1.yml", "reach: {via: jump}", "reach: {via: robot2}")
    with pytest.raises(ModelError, match=re.escape(
            "host robot1: reach via robot2: robot1 -> robot2 -> robot1 is a cycle")):
        copy.load()


def test_every_projected_name_is_in_the_reserved_list(site, second):
    from fundament_model.inventory import PROJECTED

    for s in (site, second):
        inv = inventory(s)
        options = {k.rpartition(".")[2] for v in inv.hosts.values()
                   for k in v.get("fundament_params", {})}
        written = {k for v in inv.hosts.values() for k in v} | set(inv.all_vars)
        assert written - options <= PROJECTED, written - options - PROJECTED


@pytest.mark.parametrize("option", ["proxmox_vmid", "fundament_site_dir", "ansible_host"])
def test_a_role_option_named_like_a_projected_variable_is_refused(copy, option):
    # The build refuses it (one test for generation, build hook and load check) ...
    from fundament_model.rolespecs import option_problem

    assert option_problem("example.site.proxmox", option) == (
        f"role example.site.proxmox: option {option} would set a connection, product or magic "
        "variable")
    # ... and so does the load of a roles.yml written by hand.
    copy.write("catalogue/roles.yml", {**copy.data("catalogue/roles.yml"),
                                       "example.site.proxmox": {
                                           "params": {option: {"type": "int", "default": 1}},
                                           "per_host": []}})
    with pytest.raises(ModelError, match=re.escape(
            f"role example.site.proxmox: option {option} would set a connection")):
        copy.load()
