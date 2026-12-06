"""step-ca: the signer's ca.json as the role renders it from the binding, and the offboarding
step that revokes."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import yaml

from fundament_model import load_site
from fundament_model.bindings import bind_step_ca

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections" / "ansible_collections" / "fundament" / "identity" / "roles" / "step_ca"
PLAYBOOKS = ROLE.parents[1] / "playbooks"
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
REVOKE_KEY = {"kty": "EC", "crv": "P-256", "kid": "k1", "x": "x", "y": "y", "use": "sig"}


def _render(**variables) -> dict:
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    text = Templar(loader=DataLoader(), variables=variables).template(
        trust_as_template((ROLE / "templates" / "ca.json.j2").read_text()))
    return json.loads(text)


def _bound(site_dir: Path) -> dict:
    bound = bind_step_ca(load_site(site_dir), "hv2")
    client_id, secret = bound["step_ca_login_client_id"], bound["step_ca_login_secret"]
    return {**yaml.safe_load((ROLE / "vars" / "main.yml").read_text()), **bound,
            "step_ca_login_client_id": "assigned-id" if client_id else "",
            "step_ca_login_secret": "s3cret" if secret else "",
            "step_ca_revoke_key": REVOKE_KEY}


def test_ca_json_with_a_login_provisioner(tmp_path):
    site = tmp_path / "example-two"
    shutil.copytree(SITES / "example-two", site)
    text = (site / "site.yml").read_text().replace("providers:\n", (
        "providers:\n  sso-issuer:\n    type: oidc-issuer\n"
        "    issuer: https://login.example.net\n"))
    (site / "site.yml").write_text(text)
    services = (site / "services.yml").read_text().replace("  params: {oidc: false}\n", "")
    (site / "services.yml").write_text(services)
    ca = _render(**_bound(site))
    login, acme, revoke = ca["authority"]["provisioners"]
    assert (login["type"], login["name"], login["clientID"], login["clientSecret"]) == (
        "OIDC", "login", "assigned-id", "s3cret")
    assert login["claims"]["maxTLSCertDuration"] == "720h"
    assert login["listenAddress"] == "127.0.0.1:10000"
    assert login["options"]["x509"]["templateFile"] == "/etc/step-ca/templates/vpn-client.tpl"
    assert login["options"]["x509"]["templateData"]["admitted"]["carol@example.net"] == "carol"
    assert acme["type"] == "ACME" and acme["challenges"] == ["http-01", "dns-01", "tls-alpn-01"]
    # The revoke key signs tokens; its template makes no certificate, and it renews nothing.
    assert revoke["type"] == "JWK" and revoke["key"] == REVOKE_KEY
    assert revoke["claims"]["disableRenewal"] is True
    assert revoke["options"]["x509"]["templateFile"].endswith("refuse.tpl")
    assert ca["crl"] == {"enabled": True, "generateOnRevoke": True, "cacheDuration": "24h",
                         "renewPeriod": "16h"}
    assert ca["logger"] == {"format": "json"}
    assert ca["dnsNames"][0] == "hv2.admin.example.net" and ca["address"] == ":443"


def test_ca_json_without_an_issuer():
    ca = _render(**_bound(SITES / "example-two"))
    assert [p["name"] for p in ca["authority"]["provisioners"]] == ["acme", "revoke"]


def test_the_offboarding_revokes_at_the_signer():
    tasks = yaml.safe_load((PLAYBOOKS / "tasks/leaver/ca.yml").read_text())
    assert tasks[0]["ansible.builtin.command"]["argv"] == [
        "/usr/local/sbin/fundament-ca-revoke", "--person", "{{ ask.by }}"]
