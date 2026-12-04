"""Who NetworkManager's polkit YES rule admits where a site maps the entitlement network-admin
to a group of its own (doc/model/groups.md)."""

from __future__ import annotations

import re
from pathlib import Path

from fundament_model.profile_table import bound_values

ROOT = Path(__file__).resolve().parents[2]
ROLE = (ROOT / "collections" / "ansible_collections" / "fundament" / "network" / "roles"
        / "workstation_network")
PREFIX = "fundament.network.workstation_network."


def _rule(bound: dict) -> str:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    template = (ROLE / "templates" / "50-network.rules.j2").read_text()
    return Templar(loader=DataLoader(), variables=bound).template(trust_as_template(template))


def test_network_admin_mapped_to_a_sites_group_reaches_the_polkit_rule(copy_two):
    identity = copy_two.data("identity.yml")
    identity["groups"]["net-operators"] = {"tier": "entitlement"}
    identity["entitlements"] = {"network-admin": {"group": "net-operators"}}
    copy_two.write("identity.yml", identity)

    values, problems = bound_values(copy_two.load(), "desk1")
    assert problems == []
    rule = _rule({k.removeprefix(PREFIX): p.value for k, p in values.items()
                  if k.startswith(PREFIX)})

    assert re.findall(r"isInGroup\(([^)]*)\)", rule) == ['"net-operators"']
    assert "ent-network-admin" not in rule
