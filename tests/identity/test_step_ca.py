"""step-ca: the signer's ca.json as the role renders it from the binding, and the offboarding
step that revokes."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

import yaml

from fundament_model import load_site
from fundament_model.bindings import Lookup, bind_step_ca

ROOT = Path(__file__).resolve().parents[2]
ROLE = ROOT / "collections" / "ansible_collections" / "fundament" / "identity" / "roles" / "step_ca"
PLAYBOOKS = ROLE.parents[1] / "playbooks"
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
REVOKE_KEY = {"kty": "EC", "crv": "P-256", "kid": "k1", "x": "x", "y": "y", "use": "sig"}
ENROL_KEY = {**REVOKE_KEY, "kid": "k2"}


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
            "step_ca_revoke_key": REVOKE_KEY, "step_ca_enrol_key": ENROL_KEY}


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
    login, revoke, enrol = ca["authority"]["provisioners"]
    assert (login["type"], login["name"], login["clientID"], login["clientSecret"]) == (
        "OIDC", "login", "assigned-id", "s3cret")
    assert login["claims"]["maxTLSCertDuration"] == "1440h"
    assert login["listenAddress"] == "127.0.0.1:10000"
    assert login["options"]["x509"]["templateFile"] == "/etc/step-ca/templates/vpn-client.tpl"
    assert login["options"]["x509"]["templateData"] == bind_step_ca(
        load_site(site), "hv2")["step_ca_login"]["data"]
    # The revoke key signs tokens; its template makes no certificate, and it renews nothing.
    assert revoke["type"] == "JWK" and revoke["key"] == REVOKE_KEY
    assert revoke["claims"]["disableRenewal"] is True
    assert revoke["options"]["x509"]["templateFile"].endswith("refuse.tpl")
    # The enrol key signs the one request of an enrolment; what it issues renews at the signer
    # with itself, for the same days as the sign-in's.
    assert enrol["type"] == "JWK" and enrol["key"] == ENROL_KEY and enrol["name"] == "enrol"
    assert enrol["claims"]["disableRenewal"] is False
    assert enrol["claims"]["maxTLSCertDuration"] == "1440h"
    assert enrol["options"]["x509"]["templateFile"] == "/etc/step-ca/templates/enrol.tpl"
    assert ca["crl"] == {"enabled": True, "generateOnRevoke": True, "cacheDuration": "24h",
                         "renewPeriod": "16h"}
    assert ca["logger"] == {"format": "json"}
    assert ca["dnsNames"][0] == "hv2.admin.example.net" and ca["address"] == ":443"


def test_external_issuer_render_carries_no_client_name_as_id(tmp_path):
    """The issuer assigns the id: the render carries the stored value, never the client's
    name (`signer`) the site's own IdP would sign in under."""
    site = tmp_path / "example-two"
    shutil.copytree(SITES / "example-two", site)
    text = (site / "site.yml").read_text().replace("providers:\n", (
        "providers:\n  sso-issuer:\n    type: oidc-issuer\n"
        "    issuer: https://login.example.net\n"))
    (site / "site.yml").write_text(text)
    services = (site / "services.yml").read_text().replace("  params: {oidc: false}\n", "")
    (site / "services.yml").write_text(services)
    assert bind_step_ca(load_site(site), "hv2")["step_ca_login_client_id"] == Lookup(
        "service/signer/oidc-client-id")
    login, *_rest = _render(**_bound(site))["authority"]["provisioners"]
    assert login["clientID"] == "assigned-id"


def test_ca_json_without_an_issuer():
    ca = _render(**_bound(SITES / "example-two"))
    assert [p["name"] for p in ca["authority"]["provisioners"]] == ["revoke", "enrol"]
    # Renewal of a certificate issued at enrolment is on: the person's certificate renews at the
    # signer with itself, keeping key and names.
    assert ca["authority"]["claims"]["disableRenewal"] is False
    enrol = ca["authority"]["provisioners"][1]
    assert enrol["claims"]["disableRenewal"] is False
    assert ca["authority"]["claims"]["allowRenewalAfterExpiry"] is False


def test_the_offboarding_revokes_at_the_signer():
    tasks = yaml.safe_load((PLAYBOOKS / "tasks/leaver/ca.yml").read_text())
    assert tasks[0]["ansible.builtin.command"]["argv"] == [
        "/usr/local/sbin/fundament-ca-revoke", "--person", "{{ ask.by }}"]


def test_the_sign_command_is_the_kit_entry_with_the_enrol_provisioner():
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    bound = _bound(SITES / "example-two")
    text = Templar(loader=DataLoader(), variables={**bound, "ansible_managed": "x"}).template(
        trust_as_template((ROLE / "templates" / "fundament-ca-sign.j2").read_text()))
    assert f"{bound['step_ca_kit_prefix']}/current/venv/bin/fundament-ca-sign" in text
    assert "--provisioner enrol" in text and "/etc/step-ca/secrets/enrol.json" in text
    assert "--root /etc/step-ca/certs/root_ca.crt" in text


def test_step_ca_installs_exact_package_versions():
    defaults = yaml.safe_load((ROLE / "defaults" / "main.yml").read_text())
    for option in ("step_ca_version", "step_ca_cli_version"):
        assert re.fullmatch(r"\d+\.\d+\.\d+-\d+", defaults[option]), option
    install = next(t for t in yaml.safe_load((ROLE / "tasks" / "main.yml").read_text())
                   if t.get("register") == "step_ca_install")
    assert install["ansible.builtin.apt"]["name"] == [
        "step-ca={{ step_ca_version }}", "step-cli={{ step_ca_cli_version }}"]
