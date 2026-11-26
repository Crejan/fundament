"""The fieldbus capability: the class realtime's entitlement, bound into ethercat_cap's group
(doc/model/groups.md)."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError
from fundament_model.bindings import bind_ethercat_cap

NOBODY = "host desk1: entitlement fieldbus brings right fieldbus-ports, and no local user"
STATED = ("profiles.yml site class realtime param "
          "fundament.workstation.ethercat_cap.ethercat_cap_group: ethercat_cap_group is bound")


def test_the_fieldbus_group_comes_from_the_entitlement_never_from_a_class_value(copy_two):
    copy_two.replace("hosts/desk1.yml", "classes: [family-desk]",
                     "classes: [family-desk, realtime]")
    copy_two.append("hosts/desk1.yml", "kernel: {isolated_cpus: 2-3}\n")
    copy_two.append("catalogue/profiles.yml", "  realtime: {params: "
                    "{fundament.workstation.ethercat_cap.ethercat_cap_port_glob: 'fb[0-9]'}}\n")
    site = copy_two.load()
    assert bind_ethercat_cap(site, "desk1") == {"ethercat_cap_group": "ent-fieldbus"}
    assert any(f.startswith(NOBODY) for f in site.findings)
    # A site with a group of its own maps the entitlement to it.
    identity = copy_two.data("identity.yml")
    identity["groups"]["fieldbus-users"] = {"tier": "entitlement"}
    identity["entitlements"] = {"fieldbus": {"group": "fieldbus-users"}}
    copy_two.write("identity.yml", identity)
    assert bind_ethercat_cap(copy_two.load(), "desk1") == {"ethercat_cap_group": "fieldbus-users"}
    # The class value of old is refused: the binding is the input's one writer.
    copy_two.replace("catalogue/profiles.yml", "{fundament.workstation.ethercat_cap.",
                     "{fundament.workstation.ethercat_cap.ethercat_cap_group: fieldbus-users, "
                     "fundament.workstation.ethercat_cap.")
    with pytest.raises(ModelError, match=re.escape(STATED)):
        copy_two.load()
