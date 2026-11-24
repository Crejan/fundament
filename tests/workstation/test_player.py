"""The root daemon of p-layer: the settings its role renders against the keys of the approval
tools' example, and the binding (doc/model/approvals.md)."""

from __future__ import annotations

import shutil
import tomllib
from pathlib import Path

import yaml

from fundament_model import load_site
from fundament_model.bindings import Refusal
from fundament_model.profile_table import bound_values

ROOT = Path(__file__).resolve().parents[2]
ROLE = (ROOT / "collections" / "ansible_collections" / "fundament" / "workstation" / "roles"
        / "player")
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
PREFIX = "fundament.workstation.player."
SHA = "0" * 64

# The keys of the tools' example settings (crates/p-layer/contrib/p-layer.toml), written here
# rather than vendored; the daemon's reader refuses any other.
EXAMPLE_KEYS = {"socket", "sample_interval"}


def _site(tmp_path: Path, release: bool = True) -> Path:
    """The local fixture site with a broker on jump and the service for agents on quorum."""
    site = tmp_path / "example-two"
    shutil.copytree(SITES / "example-two", site)
    services = yaml.safe_load((site / "services.yml").read_text())
    player: dict = {"groups": ["team"]}
    if release:
        player["release"] = {"url": "https://releases.example.net/tools.tar.gz", "sha256": SHA}
    services["approvals"] = {"type": "approval-broker", "provided_by": {"host": "jump"},
                             "params": {"release": {"path": "/srv/tools.tar.gz", "sha256": SHA}}}
    services["agents"] = {"type": "player", "provided_by": {"host": "quorum"}, "params": player}
    (site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    return site


def _bound(site_dir: Path) -> dict:
    values, problems = bound_values(load_site(site_dir), "quorum")
    assert problems == []
    return {k.removeprefix(PREFIX): p.value for k, p in values.items() if k.startswith(PREFIX)}


def test_the_settings_the_role_renders_carry_exactly_the_keys_of_the_tools_example(tmp_path):
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    variables = {**yaml.safe_load((ROLE / "defaults" / "main.yml").read_text()),
                 **yaml.safe_load((ROLE / "vars" / "main.yml").read_text()),
                 **_bound(_site(tmp_path))}
    text = Templar(loader=DataLoader(), variables=variables).template(
        trust_as_template((ROLE / "templates" / "p-layer.toml.j2").read_text()))
    settings = tomllib.loads(text)
    assert set(settings) == EXAMPLE_KEYS
    assert settings == {"socket": "/run/p-layer/p-layer.sock", "sample_interval": "1s"}


def test_the_player_binding_refuses_a_left_out_release(tmp_path):
    assert _bound(_site(tmp_path))["player_release"]["sha256"] == SHA
    site = load_site(_site(tmp_path / "unstated", release=False))
    release = bound_values(site, "quorum")[0][f"{PREFIX}player_release"].value
    assert isinstance(release, Refusal) and release.why in site.findings
    assert sum("leaves out param release" in f and "quorum" in f for f in site.findings) == 1
