"""An estate's families are model names, lowercase; the provider spells its types in capitals.

The binding hands the service the model's names as prefixes and the service picks the
template; the two meet here with no stand-in for either.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from fundament_booking.model import BookingConfig, TemplateEntry
from fundament_booking.resolve import template_for
from fundament_model import load_site
from fundament_model.cloud import estate_templates

EXAMPLE = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites" / "example"

FAMILIES = ["cpu", "rtxpro6000", "gb300", "b300", "a100"]

ROWS = "".join(
    f'  - {{provider: cloudy, families: [{f}], name: "_ex_ {f} 1", version: "1"}}\n'
    for f in FAMILIES)


@pytest.fixture
def config(tmp_path) -> BookingConfig:
    root = tmp_path / "example"
    shutil.copytree(EXAMPLE, root)
    text = (root / "cloud.yml").read_text()
    text = text.replace("estates:\n", ROWS + "estates:\n")
    text = text.replace("families: [desktop]\n    warm", f"families: [{', '.join(FAMILIES)}]\n    warm")
    (root / "cloud.yml").write_text(text)
    rows = estate_templates(load_site(root), "lab")
    return BookingConfig(node_group="ex-nodes", node_group_gid=2000,
                         template=[TemplateEntry(**row) for row in rows])


@pytest.mark.parametrize("instance_type, family", [
    ("CPU.4V.16G", "cpu"),
    ("1RTXPRO6000.30V", "rtxpro6000"),
    ("1GB300.36V", "gb300"),
    ("1B300.30V", "b300"),
    ("8A100.176V", "a100"),
])
def test_lowercase_family_names_match_the_providers_capitalised_types(
        config, instance_type, family):
    assert template_for(config, instance_type, "eu-1") == f"_ex_ {family} 1"
