"""step-ca: the online signer's slots, binding, sign-in, flows and refusals, and its CRL on the
appliance."""

from __future__ import annotations

import re

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes

from fundament_model import ModelError
from fundament_model.bindings import Lookup, bind_step_ca
from fundament_model.ca import client_config, crl_url, login_kind, signer
from fundament_model.derived import all_flows
from fundament_model.idp import sso_services
from fundament_model.opnsense import items, signer_crl
from fundament_model.secret_slots import derive, host_slots

ISSUER = ("  sso-issuer:\n    type: oidc-issuer\n    issuer: https://login.example.net\n")


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def with_issuer(copy):
    copy.replace("site.yml", "providers:\n", f"providers:\n{ISSUER}")
    copy.replace("services.yml", "  params: {oidc: false}\n", "")
    return copy.load()


def test_the_signer_and_its_slot(second):
    found = signer(second)
    assert (found.host, found.name, found.url) == (
        "hv2", "hv2.admin.example.net", "https://hv2.admin.example.net")
    assert {"site/ca/vpn", "site/ca/intermediate"} <= {str(d.ref) for d in derive(second)[0]}
    # The actions sign with the one and hand the other to the role; no lookup renders them.
    assert not any(r.startswith("site/ca/") for h in second.hosts for r in host_slots(second, h))
    online = x509.load_pem_x509_certificate(second.site_ca_intermediate.encode())
    online.verify_directly_issued_by(
        x509.load_pem_x509_certificate(second.site_ca_vpn.encode()))


def test_the_binding_without_an_issuer(second):
    bound = bind_step_ca(second, "hv2")
    assert bound["step_ca_dns_names"][0] == "hv2.admin.example.net"
    assert bound["step_ca_login"] == {} and bound["step_ca_login_secret"] == ""
    assert bound["step_ca_root"] == second.site_ca_vpn != second.site_ca_cert
    assert (bound["step_ca_vpn_days"], bound["step_ca_crl_hours"]) == (60, 24)


def test_a_local_sites_sign_in_is_rendered_from_persons_yml(copy_two):
    site = with_issuer(copy_two)
    bound = bind_step_ca(site, "hv2")
    login = bound["step_ca_login"]
    assert login["configuration_endpoint"] == (
        "https://login.example.net/.well-known/openid-configuration")
    assert bound["step_ca_login_client_id"] == Lookup("service/signer/oidc-client-id")
    assert bound["step_ca_login_secret"] == Lookup("service/signer/oidc-client-secret")
    assert login["data"] == {
        "persons": {"carol@example.net": "carol", "dave@example.net": "dave"},
        "segments": [{"domain": "roam.vpn.example.net", "logins": ["carol", "dave"],
                      "groups": []}]}


def test_a_hosted_directory_gets_no_sign_in_at_the_signer(copy_hosted):
    """A Google token names no group, so nothing could say whom a segment admits: no
    provisioner, no client and no secret slot."""
    copy_hosted.append("services.yml", "signer:\n  type: ca\n  provided_by: {host: docs}\n"
                                       "  segments: [office]\n")
    hosted = copy_hosted.load()
    assert login_kind(hosted) is None
    assert bind_step_ca(hosted, "docs")["step_ca_login"] == {}
    assert "signer" not in sso_services(hosted)
    assert not any(str(d.ref).startswith("service/signer/oidc-client") for d in derive(hosted)[0])


def test_the_crl_reaches_the_appliance(second):
    assert crl_url(second) == "https://hv2.admin.example.net/1.0/crl?pem"
    crl = signer_crl(second, "fw", "[t]", "", ["trust", "ipsec"])
    authorities = items(second, "fw", "[t]", "", ["trust", "ipsec"])["ca"]
    assert [a["fields"]["crt_payload"] for a in authorities] == [
        second.site_ca_cert, second.site_ca_vpn, second.site_ca_intermediate]
    assert crl["caref"] == authorities[2]["fields"]["refid"]
    assert crl["root"] == second.site_ca_vpn
    assert signer_crl(second, "fw", "[t]", "", ["rule"]) == {}


def test_who_reaches_the_signer(second):
    """The people of the segments that take certificates: the IPsec pool, not the WireGuard
    segment, and no host."""
    flows = {f.name for f in all_flows(second) if f.origin == "ca"}
    assert flows == {"ca-signer-roam"}


def test_the_client_contract(second):
    config = client_config(second)
    assert config["ca_url"] == "https://hv2.admin.example.net"
    vpn = x509.load_pem_x509_certificate(second.site_ca_vpn.encode())
    assert config["root_fingerprint"] == vpn.fingerprint(hashes.SHA256()).hex()
    assert config["provisioners"] == {"person": ""}


def test_one_ca_per_site(copy_two):
    copy_two.append("services.yml", "second-signer:\n  type: ca\n  provided_by: {host: hv1}\n"
                                    "  params: {oidc: false}\n")
    fails(copy_two, "services signer, second-signer: one ca per site")


def test_a_login_provisioner_needs_an_issuer(copy_two):
    copy_two.replace("services.yml", "  params: {oidc: false}\n", "")
    fails(copy_two, "service signer: the login provisioner signs a person in at the site's "
                    "issuer and the site has none")
