"""Hosts outside the converge, parked hosts, host keys, hubs and the inventory projection."""

from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest

from fundament_model import (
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
    assert host_keys(site) == {h: f"host/{h}/ssh-host-key"
                               for h in ("anchor1", "desk1", "hv1", "jump", "old1", "spoke1",
                                         "store")}
    assert "lab1" not in host_keys(second)  # outside the converge: no product-owned key
    from fundament_model.secret_slots import derive
    refs = {d.ref: d.slot for d in derive(second)[0]}
    assert refs["host/lab1/become-password"].gate == "stop"
    assert "host/robot1/become-password" not in {d.ref for d in derive(site)[0]}
    # A pointer sends the runner to the value the host key slot points at.
    copy.append("hosts/hv1.yml", "secrets: {ssh-host-key: host/jump/ssh-host-key}\n")
    assert host_keys(copy.load())["hv1"] == "host/jump/ssh-host-key"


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
    assert hv1["fundament_roles"][1] == {"role": "example.site.realtime", "phase": "os",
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
    copy.append("policy.yml", "  no-office-ssh: {from: admin-sources, to: {segment: office}, "
                              "action: deny, order: early}\n")
    inv = inventory(copy.load())
    assert "desk1" in inv.unreachable
    assert "ansible_host" not in inv.hosts["desk1"]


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


def test_the_projection_is_byte_stable(sites_dir):
    from fundament_model import load_site

    def dump() -> str:
        inv = inventory(load_site(sites_dir / "example"))
        return json.dumps([inv.hosts, inv.groups, inv.all_vars], sort_keys=False)
    assert dump() == dump()


def test_colliding_group_names_are_refused(site):
    assert group_name("hw", "a-b.c") == "hw_a_b_c"
    cat = site.catalogue
    clash = replace(site, catalogue=replace(cat, profiles={**cat.profiles, "x-y": (), "x_y": ()}),
                    cache={})
    assert check_inventory(clash) == [
        "inventory group profile_x_y: profile x-y and profile x_y map to it"]
    with pytest.raises(ModelError, match="profile x-y and profile x_y"):
        inventory(clash)


@pytest.mark.parametrize("via", ["fw", "sw1"])
def test_a_play_target_behind_an_unreachable_carrier_is_listed(copy, via):
    copy.replace("hosts/robot1.yml", "reach: {via: jump}", f"reach: {{via: {via}}}")
    inv = inventory(copy.load())
    assert inv.unreachable["robot1"].startswith(f"robot1: carrier {via}: ")
    assert "ansible_host" not in inv.hosts["robot1"]
