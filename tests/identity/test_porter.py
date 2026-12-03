"""porter's role: the binding, the settings and the sudo rule it renders against porter's
contrib files, and what a site binding it is refused for (doc/model/approvals.md)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
import yaml
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from fundament_model import ModelError, load_site
from fundament_model.approvals import approvals_serve_nobody
from fundament_model.profile_table import bound_values

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections" / "ansible_collections" / "fundament" / "identity" / "roles" / "porter"
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
PREFIX = "fundament.identity.porter."
SHA = "0" * 64
# The members of porter's example settings (crates/p-orter/contrib/porter.json at procession
# 6d62937), written here rather than vendored; the reader refuses an unknown member. url and
# host_cert are both or neither.
SETTINGS = {"host", "person", "service_key", "used_dir", "listen", "tls_cert", "tls_key",
            "max_waiting", "broker", "host_key", "sudo", "runner", "catalogues"}
ENTRY = {"url", "host_cert"}
BROKER = {"address", "server_name", "tls_root", "site_ca"}
# The fixture's service account of the group team, which every host admits, and a shared
# account only its workstations carry.
MAIL = {"account": "runner", "home": "/srv/runner", "city": "/srv/runner/city"}


def _public() -> str:
    """A throwaway key's public line; the private half never leaves memory."""
    return ed25519.Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()


def _site(tmp_path: Path, **params) -> Path:
    """The local fixture site with a broker on jump and porter on quorum; a param given as
    None is left out."""
    site = tmp_path / "example-two"
    shutil.copytree(SITES / "example-two", site)
    services = yaml.safe_load((site / "services.yml").read_text())
    release = {"url": "https://releases.example.net/tools.tar.gz", "sha256": SHA}
    given = {"groups": ["team"], "person": "carol", "mail": MAIL, "release": release, **params}
    services["approvals"] = {"type": "approval-broker", "provided_by": {"host": "jump"},
                             "params": {"release": release}}
    services["citymail"] = {"type": "porter", "provided_by": {"host": "quorum"},
                            "params": {k: v for k, v in given.items() if v is not None}}
    (site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    half = site / "public" / "site" / "ca" / "approvals.pub"
    half.parent.mkdir(parents=True, exist_ok=True)
    half.write_text(_public() + "\n")
    return site


def _bound(site_dir: Path) -> dict:
    values, problems = bound_values(load_site(site_dir), "quorum")
    assert problems == []
    return {k.removeprefix(PREFIX): p.value for k, p in values.items() if k.startswith(PREFIX)}


def _render(name: str, bound: dict, **extra) -> str:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    loader = DataLoader()
    variables = {}
    for rel in ("defaults/main.yml", "vars/main.yml"):
        variables |= loader.load_from_file(str(ROLE / rel), trusted_as_template=True)
    return Templar(loader=loader, variables=variables | bound | extra).template(
        trust_as_template((ROLE / "templates" / name).read_text()))


def test_the_settings_and_the_sudo_rule_are_porters_contrib_forms(tmp_path):
    bound = _bound(_site(tmp_path))
    settings = json.loads(_render("porter.json.j2", bound))
    assert set(settings) == SETTINGS and set(settings["broker"]) == BROKER
    assert settings["catalogues"] == {"mail": {**MAIL, "gc": "/usr/local/bin/gc"}}
    assert (settings["host"], settings["person"], settings["listen"]) == (
        "quorum", "carol", "0.0.0.0:8445")
    assert type(settings["max_waiting"]) is int
    assert settings["tls_key"] == "/run/credentials/porter.service/tls.key"
    entered = json.loads(_render("porter.json.j2", bound, porter_entry=True))
    assert set(entered) == SETTINGS | ENTRY
    assert entered["url"].startswith("https://") and entered["url"].endswith(":8445/mcp")
    rules = [line for line in _render("porter.sudoers.j2", bound).splitlines()
             if line and not line.startswith("#")]
    assert rules == ["porter-svc ALL=(runner) NOPASSWD: /usr/local/bin/porter run mail *"]


@pytest.mark.parametrize(("params", "problem"), [
    ({"groups": None}, "param groups is required"),
    ({"groups": []}, "groups is empty"),
    ({"mail": {**MAIL, "account": "media"}}, "account 'media' is not on quorum"),
    ({"mail": {**MAIL, "account": "nobody-here"}}, "account 'nobody-here' is not on quorum"),
    ({"person": "nobody-here"}, "'nobody-here' is no person of persons.yml"),
])
def test_a_binding_porter_could_not_serve_is_refused_at_load(tmp_path, params, problem):
    with pytest.raises(ModelError, match=problem):
        load_site(_site(tmp_path, **params))


def test_a_person_the_broker_never_admits_is_a_finding(tmp_path):
    # carol of the fixture holds no approval keys.
    found = approvals_serve_nobody(load_site(_site(tmp_path)))
    assert ("service citymail: its person carol is disabled or holds no approval keys, so "
            "porter performs for nobody") in found
