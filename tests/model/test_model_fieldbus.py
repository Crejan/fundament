"""The fieldbus capability: the class realtime's entitlement, bound into ethercat_cap's group
wherever the role runs (doc/model/groups.md)."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError
from fundament_model.bindings import bind_ethercat_cap

NOBODY = "host desk1: entitlement fieldbus-use brings right fieldbus-ports, and no local user"
STATED = ("profiles.yml site class realtime param "
          "fundament.workstation.ethercat_cap.ethercat_cap_groups: ethercat_cap_groups is bound")
GLOB = "{fundament.workstation.ethercat_cap.ethercat_cap_port_glob: 'fb[0-9]'}"


def test_the_fieldbus_group_comes_from_the_entitlement_never_from_a_class_value(copy_two):
    copy_two.replace("hosts/desk1.yml", "classes: [family-desk]",
                     "classes: [family-desk, realtime]")
    copy_two.append("hosts/desk1.yml", "kernel: {isolated_cpus: 2-3}\n")
    copy_two.append("catalogue/profiles.yml", f"  realtime: {{params: {GLOB}}}\n")
    site = copy_two.load()
    assert bind_ethercat_cap(site, "desk1") == {"ethercat_cap_groups": ["ent-fieldbus-use"]}
    assert any(f.startswith(NOBODY) for f in site.findings)
    # A site with a group of its own maps the entitlement to it.
    identity = copy_two.data("identity.yml")
    identity["groups"]["fieldbus-users"] = {"tier": "entitlement"}
    identity["entitlements"] = {"fieldbus-use": {"group": "fieldbus-users"}}
    copy_two.write("identity.yml", identity)
    assert bind_ethercat_cap(copy_two.load(), "desk1") == {
        "ethercat_cap_groups": ["fieldbus-users"]}
    # The class value of old is refused: the binding is the input's one writer.
    copy_two.replace("catalogue/profiles.yml", "{fundament.workstation.ethercat_cap.",
                     "{fundament.workstation.ethercat_cap.ethercat_cap_groups: [fieldbus-users], "
                     "fundament.workstation.ethercat_cap.")
    with pytest.raises(ModelError, match=re.escape(STATED)):
        copy_two.load()


def test_the_right_lands_where_the_role_runs_through_a_site_class_without_the_class(copy_two):
    # rig1 takes the profile realtime through a site class; desk1 has the class itself.
    copy_two.replace("hosts/desk1.yml", "classes: [family-desk]",
                     "classes: [family-desk, realtime]")
    copy_two.append("hosts/desk1.yml", "kernel: {isolated_cpus: 2-3}\n")
    copy_two.append("catalogue/classes.yml", "rig:\n  description: x\n  kinds: [machine]\n"
                    "  implies: [managed]\n  profiles: [realtime]\n")
    copy_two.append("catalogue/profiles.yml",
                    f"  realtime: {{params: {GLOB}}}\n  rig: {{params: {GLOB}}}\n")
    copy_two.write("hosts/rig1.yml", {
        "kind": "machine", "os": "debian-12", "classes": ["rig"], "hardware": "generic-desktop",
        "interfaces": [{"name": "lan0", "type": "ethernet", "mac": "02:00:00:00:03:09"}]})
    copy_two.append("attachments/office.yml", "21: {owner: rig1}\n")
    assert bind_ethercat_cap(copy_two.load(), "rig1") == {
        "ethercat_cap_groups": ["ent-fieldbus-use"]}
