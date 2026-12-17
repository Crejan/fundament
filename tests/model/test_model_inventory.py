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
    load_site,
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
    assert robot.login == {"user": "robot", "become": "none", "requiretty": False}
    assert robot.reach == "jump"
    assert connection(site, "robot1") == Connection("ssh", "198.51.100.10", "jump", "robot")
    assert connection(second, "lab1").user == "bench"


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
    managed = ("anchor1", "desk1", "dir1", "hv1", "jump", "old1", "spoke1", "store")
    keys = host_keys(site)
    assert {h: k for h, k in keys.items() if k.public} == {
        h: HostKey(f"host/{h}/ssh-host-key", True) for h in managed}
    # A play target has a slot too: the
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


def test_managed_host_binds_its_own_host_key_slot(site, second, sites_dir):
    """The ref the role installs from is the host's own slot; the half it writes and every
    pin reads is the committed one; without a committed half the input is refused."""
    from fundament_model.bindings import Refusal, bind_ssh_host_key

    half = (sites_dir / "example-two" / "public" / "host" / "hv1" / "ssh-host-key.pub").read_text()
    bound = bind_ssh_host_key(second, "hv1")
    assert bound == {"ssh_host_key_ref": "host/hv1/ssh-host-key",
                     "ssh_host_key_public": " ".join(half.split()[:2])}
    refused = bind_ssh_host_key(site, "jump")
    assert refused["ssh_host_key_ref"] == "host/jump/ssh-host-key"
    assert isinstance(refused["ssh_host_key_public"], Refusal)
    assert "public/host/jump/ssh-host-key.pub is missing" in refused["ssh_host_key_public"].why


def test_hubs_of_a_host(site, second):
    assert hubs_of(site, "desk1") == (
        Hub("dir1", ("identity",)),  # a realm member
        Hub("fw", ("dhcp", "dns", "router")),
        Hub("store", ("scrape",)))
    assert hubs_of(second, "desk1") == (Hub("fw", ("dhcp", "router")),)  # local: no realm


def test_the_projection(site):
    inv = inventory(site)
    assert "sw1" not in inv.hosts and "ups1" not in inv.hosts  # devices are never projected
    hv1 = inv.hosts["hv1"]
    assert (hv1["ansible_host"], hv1["ansible_user"]) == ("192.0.2.10", "root")
    assert hv1["fundament_classes"] == ["hypervisor", "managed", "rack-server"]
    assert hv1["fundament_profiles"] == ["base", "storage", "hypervisor", "network-machine",
                                         "observability", "rack"]
    assert hv1["fundament_tier"] == "hypervisor"
    assert hv1["fundament_roles"][6] == {"role": "example.site.realtime", "phase": "os",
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
    assert inv.hosts["spoke1"]["fundament_public"] == ""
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
    # the load reports it, naming the rule that denied the connection.
    assert _reach(site.findings) == (inv.unreachable["desk1"],)
    assert "192.0.2.84: flow no-office-ssh (deny) on desk1" in site.findings[0]


def _reach(findings: tuple[str, ...]) -> tuple[str, ...]:
    """The reach findings, without the binding refusals, the host keys', the policy modes', the
    firewall's, the entitlements', the unread slots' and the off-site repositories'."""
    return tuple(f for f in findings if "automation-key.pub is missing" not in f
                 and "ssh-host-key.pub is missing" not in f
                 and not f.startswith("policy: ") and "no role writes its firewall" not in f
                 and "sets the firewall off" not in f and ": entitlement " not in f
                 and not f.startswith(("slot ", "entitlement "))
                 and "a documentation or example name" not in f
                 and "states no known_hosts line" not in f
                 and "does not pull it" not in f)


def test_the_fixture_findings(site, second):
    assert [f.split(":")[0] for f in _reach(site.findings)] == ["desk1"]
    assert [f.split(":")[0] for f in _reach(second.findings)] == ["desk1"]
    # Without the automation key's public half every admin_keys host is a finding too.
    assert {f.split(":")[0] for f in site.findings
            if "sets the firewall off" not in f and "does not pull it" not in f
            and not f.startswith(("slot ", "entitlement "))} - {"desk1"} == {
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
    assert groups["managed"] == ("anchor1", "desk1", "dir1", "hv1", "jump", "spoke1", "store")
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
    clash = replace(site, catalogue=replace(cat, profiles={**cat.profiles, "x-y": (), "x_y": ()}))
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
    site = copy.load()  # it loads, the carrier's reason is the finding
    inv = inventory(site)
    assert inv.unreachable["robot1"].startswith("robot1: carrier hv1 has no connection: ")
    assert "ansible_host" not in inv.hosts["robot1"]
    assert inv.unreachable["robot1"] in site.findings
    # The structured form the runner's pre-flight reads, keyed by host.
    found = unreachable_targets(site)
    assert {h: f.via for h, f in found.items()} == {
        "anchor1": None, "desk1": None, "dir1": "hv1", "hv1": None, "robot1": "hv1", "store": "hv1"}
    robot, store, desk = found["robot1"], found["store"], found["desk1"]
    assert (robot.via, store.via, desk.via) == ("hv1", "hv1", None)
    assert robot.rule.startswith("hv1: the controller reaches no ssh endpoint")
    assert "flow no-admin-ssh (deny) on hv1" in robot.rule
    assert desk.rule.startswith("the controller reaches no ssh endpoint on it")
    assert _reach(site.findings) == tuple(f.line for f in found.values())
    assert all(isinstance(f, Finding) and f.host == h for h, f in found.items())


@pytest.mark.parametrize("option", ["proxmox_vmid", "fundament_site_dir", "ansible_host"])
def test_a_role_option_named_like_a_projected_variable_is_refused(copy, option):
    # The build refuses it (one test for generation, build hook and load check) ...
    from fundament_model.rolespecs import option_problem

    assert option_problem("example.site.proxmox", option) == (
        f"role example.site.proxmox: option {option} would set a connection, product or magic "
        "variable")
    # ... and so does the load of a site role.
    copy.role("example.site.proxmox", {option: {"type": "int", "default": 1}})
    with pytest.raises(ModelError, match=re.escape(
            f"role example.site.proxmox: option {option} would set a connection")):
        copy.load()


# -- what leaves the projection ---------------------------------------------------

def test_a_site_roles_secret_reaches_the_inventory_as_its_ref_only(copy):
    """A site role's secret is resolved on the host by site_params from the refs the runner
    writes; the projection carries the ref under fundament_params and no lookup expression."""
    from fundament_model.profile_table import params_for

    host = copy.root / "hosts" / "desk1.yml"
    host.write_text(host.read_text().replace("classes: [laptop]", "classes: [laptop, kiosk]"))
    site = copy.load()
    assert params_for(site, "desk1")["example.site.kiosk.kiosk_token"].value.ref == (
        "host/desk1/kiosk-token")
    desk = inventory(site).hosts["desk1"]
    assert desk["fundament_params"]["example.site.kiosk.kiosk_token"] == {
        "secret": "host/desk1/kiosk-token", "level": "binding"}
    assert "kiosk_token" not in desk
    assert "kiosk_token" not in inventory(site).lookups.get("desk1", {})


def test_a_value_that_is_not_plain_data_is_a_projection_defect(site, monkeypatch):
    import importlib

    from fundament_model.profile_table import Param

    projection = importlib.import_module("fundament_model.inventory")
    real = projection.params_for

    def planted(s, host):
        values = dict(real(s, host))
        if host == "desk1":
            values["fundament.linux.base.base_fqdn"] = Param(frozenset({"x"}), "class")
        return values

    monkeypatch.setattr(projection, "params_for", planted)
    with pytest.raises(ModelError, match=re.escape(
            "host desk1: base_fqdn carries a frozenset, which no inventory holds")):
        inventory(site)


def test_a_bound_input_is_never_dropped_from_the_inventory(sites_dir, copy_two):
    # Every option of every role a host runs is in the inventory: a value, a lookup or a
    # refusal. The site CA's PEM, read after the load's first table check, included.
    for found in sorted(sites_dir.glob("*/site.yml")):
        site = load_site(found.parent)
        for host, given in inventory(site).hosts.items():
            have = set(given.get("fundament_params", {}))
            for entry in given.get("fundament_roles", []):
                role = site.catalogue.roles[entry["role"]]
                assert {f"{role.name}.{o}" for o in role.params} <= have, (found, host)
    # A value the bindings refuse that only a half brings is a load problem, named: the
    # loader and cryptography read a certificate with a space at a line's end.
    half = copy_two.root / "public" / "site" / "ca" / "vpn.pub"
    half.write_text(half.read_text().replace("\n", " \n", 2))
    with pytest.raises(ModelError) as refused:
        copy_two.load()
    assert any(p.startswith("host hv2 fundament.identity.step_ca binding step_ca: step_ca_root: ")
               for p in refused.value.problems)
