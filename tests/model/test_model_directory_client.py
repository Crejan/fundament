"""A class with `directory_client: none`: what its hosts get, what the load refuses on them,
and the MOK pair a class takes in place of the site's shared one."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, monitored_units, role_list
from fundament_model.bindings import bind_admin_keys
from fundament_model.leaver import HAND_KEYS, NOT_ASKED, holders, report
from fundament_model.people import grants_on, realm_member
from fundament_model.policy import flows_to
from fundament_model.secret_slots import derive, host_slots

MOK = ("dkms-mok-key", "dkms-mok-cert", "mok-enroll-password")
OWN = {key: f"site/outside/{key}" for key in MOK}
HOST = ("kind: machine\nos: debian-12\nclasses: [outside]\nhardware: generic-desktop\n"
        'interfaces:\n  - {{name: lan0, type: ethernet, mac: "02:00:00:00:07:{n}", '
        "uplink: true}}\n")


def _outside(copy, **rows) -> None:
    copy.write("catalogue/classes.yml", {"outside": {
        "description": "A development host outside the internal network.",
        "implies": ["workstation"], "directory_client": "none", **rows}})


@pytest.fixture
def bench(copy_hosted):
    """The hosted site with two hosts of a class without the client, which takes a MOK pair
    of its own; the fleet shares one."""
    _outside(copy_hosted, shared_slots=OWN,
             grants={"probe": {"description": "The probe runs one command.", "account": "probe",
                               "commands": ["/usr/bin/true"]}},
             command_accounts={"probe": {"command": "/usr/bin/true", "from": {"type": "dashboards"},
                                         "expiry_days": 365, "at": "providers", "grant": "probe"}})
    for n, name in (("11", "bench1"), ("12", "bench2")):
        copy_hosted.write(f"hosts/{name}.yml", {})
        (copy_hosted.root / f"hosts/{name}.yml").write_text(HOST.format(n=n))
    copy_hosted.append("attachments/office.yml",
                       "30: {owner: bench1, interface: lan0, static: true}\n"
                       "31: {owner: bench2, interface: lan0, static: true}\n")
    shared = ", ".join(f"{key}: site/{key}" for key in MOK)
    copy_hosted.append("site.yml", f"shared_slots: {{{shared}}}\n")
    persons = copy_hosted.data("persons.yml")
    persons["ann"]["root"] = True
    copy_hosted.write("persons.yml", persons)
    return copy_hosted


def test_host_without_directory_client_gets_no_client_and_no_directory_secret(bench):
    site = bench.load()
    roles = {e.role.rpartition(".")[2] for e in role_list(site, "bench1")}
    assert "admin_keys" in roles
    assert not roles & {"ldap_client", "local_accounts", "identity_client", "login_gate",
                        "ticket_sync"}
    refs = {d.ref for d in derive(site)[0]}
    assert "host/desk1/ldap-client" in refs and "host/bench1/ldap-client" not in refs
    assert "sssd.service" in monitored_units(site, "desk1")
    assert "sssd.service" not in monitored_units(site, "bench1")


def test_a_failed_ticket_sync_run_is_watched_on_realm_members_only(bench):
    site = bench.load()
    assert "fundament-krb-sync.service" in monitored_units(site, "desk1")
    assert "fundament-krb-sync.service" not in monitored_units(site, "bench1")


def test_host_without_directory_client_gets_no_holder_from_the_product(bench):
    """Root's keys are the administrator's, placed by hand: no `root` person's key and no
    group's grant reaches the host, the automation key and a command account's grant do, and
    sshd keeps reading /root/.ssh/authorized_keys."""
    site = bench.load()
    ann = site.persons["ann"].keys[0]
    assert ann in bind_admin_keys(site, "desk1")["admin_keys_root_persons"]
    bound = bind_admin_keys(site, "bench1")
    assert bound["admin_keys_root_persons"] == []
    assert [g["name"] for g in bound["admin_keys_grants"]] == ["probe"]
    assert [g.name for g in grants_on(site, "bench1")] == ["probe"]
    assert bound["admin_keys_home_fallback"] and bound["admin_keys_no_directory_client"]
    assert not bind_admin_keys(site, "desk1")["admin_keys_no_directory_client"]


def test_hand_keyed_root_is_never_reported_as_ended(bench):
    rows = {h.host: h for h in holders(bench.load(), "ann") if h.holder == HAND_KEYS}
    assert sorted(rows) == ["bench1", "bench2"]
    assert rows["bench1"].state == NOT_ASKED and rows["bench1"].ask is None
    # No holder asks the hand-keyed root, so the report never says "nothing" for it.
    reported = report(holders(bench.load(), "ann"), [])
    assert {r["state"] for r in reported if r["holder"] == HAND_KEYS} == {NOT_ASKED}
    assert "/root/.ssh/authorized_keys" in rows["bench1"].do


def test_class_mok_pair_never_resolves_to_the_fleets(bench):
    site = bench.load()
    for key in MOK:
        shared = derive(site)[1]
        assert shared[f"host/desk1/{key}"] == f"site/{key}"
        assert {shared[f"host/{h}/{key}"] for h in ("bench1", "bench2")} == {OWN[key]}
    resolved = {str(s) for s in host_slots(site, "bench1")}
    assert not any(f"site/{key}" in resolved for key in MOK)


def test_a_class_that_shares_the_fleets_mok_loads(bench):
    """The operator asked for no refusal: the pages state the rule."""
    classes = bench.data("catalogue/classes.yml")
    del classes["outside"]["shared_slots"]
    bench.write("catalogue/classes.yml", classes)
    assert derive(bench.load())[1]["host/bench1/dkms-mok-key"] == "site/dkms-mok-key"


def test_a_class_pointer_no_host_of_the_class_has_a_slot_for_is_refused(bench):
    classes = bench.data("catalogue/classes.yml")
    classes["outside"]["shared_slots"] = {"dkms-mok-kye": "site/outside/dkms-mok-key"}
    bench.write("catalogue/classes.yml", classes)
    with pytest.raises(ModelError, match="no host of the class has a catalogue slot"):
        bench.load()


def _provides(copy, kind: str, **row) -> None:
    copy.write("catalogue/service-types.yml", {kind: {
        "description": "Reads persons.", "user_text": "Reads.", "endpoints": {}, "units": [],
        **row}})
    services = copy.data("services.yml")
    services[kind] = {"type": kind, "provided_by": {"host": "bench1"}}
    copy.write("services.yml", services)


@pytest.mark.parametrize("break_it, problem", [
    (lambda c: _provides(c, "indexer", infopipe_readers=["indexer"]),
     "host bench1: runs without the directory client (directory_client: none) and provides "
     "indexer (indexer), which reads people over the client's InfoPipe"),
    (lambda c: c.replace("identity.yml", "access:\n", "access:\n  outside: [engineers]\n"),
     "identity access outside: its hosts run without the directory client"),
    (lambda c: c.replace("identity.yml", "grants:\n",
                         "grants:\n  dev-sudo: {description: x, group: engineers, "
                         "commands: [ALL], hosts: [outside]}\n"),
     "identity grant dev-sudo: class outside runs without the directory client"),
])
def test_the_load_refuses_what_needs_the_client(bench, break_it, problem):
    break_it(bench)
    with pytest.raises(ModelError, match=re.escape(problem)):
        bench.load()


def _classed(copy, implies: str) -> None:
    copy.write("catalogue/classes.yml", {**copy.data("catalogue/classes.yml"), "outside": {
        "description": "Outside.", "implies": [implies], "directory_client": "none"}})


def test_on_a_directory_site_the_host_is_no_realm_member(copy):
    _classed(copy, "directory-client")
    copy.write("hosts/dev1.yml", {})
    (copy.root / "hosts/dev1.yml").write_text(
        HOST.format(n="40").replace("[outside]", "[directory-client]"))
    copy.append("attachments/office.yml", "40: {owner: dev1, interface: lan0, static: true}\n")
    before = copy.load()
    assert realm_member(before, "dev1")
    copy.replace("hosts/dev1.yml", "[directory-client]", "[outside]")
    site = copy.load()
    assert not realm_member(site, "dev1")
    assert "host/dev1/join-password" not in {d.ref for d in derive(site)[0]}
    assert "sssd.service" not in monitored_units(site, "dev1")

    def sources(of):
        return {str(s) for r in flows_to(of, "dir1") for s in r.sources}

    assert sources(before) - sources(site)  # the realm's flows no longer admit it


def test_a_kerberos_share_needs_the_client(copy):
    _classed(copy, "workstation")
    copy.replace("hosts/desk1.yml", "classes: [", "classes: [outside, ")
    with pytest.raises(ModelError, match="mounts share .* Kerberos needs the client"):
        copy.load()


def test_a_site_without_a_directory_has_no_client_to_leave_out(copy_two):
    _classed(copy_two, "managed")
    copy_two.replace("hosts/desk1.yml", "classes: [", "classes: [outside, ")
    with pytest.raises(ModelError, match="a site without a directory has none"):
        copy_two.load()
