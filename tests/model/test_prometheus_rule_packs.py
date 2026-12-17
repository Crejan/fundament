"""Every rule pack template the prometheus role carries is one it deploys: the role renders the
packs a site activates that its `prometheus_shipped_packs` names, so a template left off the list
is a pack that never reaches the server."""

from __future__ import annotations

from pathlib import Path

import yaml

ROLE = (Path(__file__).resolve().parents[2] / "collections/ansible_collections/fundament"
        / "observability/roles/prometheus")


def test_every_rule_pack_template_is_deployed():
    vars_ = yaml.safe_load((ROLE / "vars/main.yml").read_text())
    shipped = set(vars_["prometheus_shipped_packs"])
    templates = {p.name.removesuffix(".yml.j2")
                 for p in (ROLE / "templates/rules").glob("*.yml.j2")}
    assert templates == shipped
