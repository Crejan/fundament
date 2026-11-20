"""step-ca: the online signer's slot, binding, flows and refusals, and its CRL on the
appliance."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError
from fundament_model.bindings import Lookup, bind_nfs_tls, bind_step_ca
from fundament_model.ca import client_config, crl_url, signer
from fundament_model.derived import all_flows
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
    assert "site/ca/intermediate" in {str(d.ref) for d in derive(second)[0]}
    # The action hands the key to the role; no lookup renders it.
    assert not any("site/ca/intermediate" in host_slots(second, h) for h in second.hosts)
    assert second.site_ca_intermediate.startswith("-----BEGIN CERTIFICATE-----")


def test_the_binding_without_an_issuer(second):
    bound = bind_step_ca(second, "hv2")
    assert bound["step_ca_dns_names"][0] == "hv2.admin.example.net"
    assert bound["step_ca_login"] == {} and bound["step_ca_login_secret"] == ""
    assert bound["step_ca_root"] == second.site_ca_cert
    assert bound["step_ca_acme"] == {"name": "acme",
                                     "challenges": ["http-01", "dns-01", "tls-alpn-01"]}
    assert (bound["step_ca_vpn_days"], bound["step_ca_crl_hours"]) == (30, 24)


def test_the_login_provisioner_admits_the_vpn_members(copy_two):
    site = with_issuer(copy_two)
    bound = bind_step_ca(site, "hv2")
    login = bound["step_ca_login"]
    assert login["configuration_endpoint"] == (
        "https://login.example.net/.well-known/openid-configuration")
    assert login["client_id"] == "signer"
    assert bound["step_ca_login_secret"] == Lookup("service/signer/oidc-client-secret")
    assert login["admitted"] == {"carol@example.net": "carol", "dave@example.net": "dave"}


def test_the_crl_reaches_the_nfs_server_and_the_appliance(second):
    assert crl_url(second) == "https://hv2.admin.example.net/1.0/crl?pem"
    assert bind_nfs_tls(second, "store")["nfs_tls_crl_url"] == crl_url(second)
    # A client checks no client certificates: no CRL there.
    assert bind_nfs_tls(second, "desk1")["nfs_tls_crl_url"] == ""
    crl = signer_crl(second, "[t]", "", ["trust", "ipsec"])
    authorities = items(second, "fw", "[t]", "", ["trust", "ipsec"])["ca"]
    assert [a["fields"]["crt_payload"] for a in authorities] == [
        second.site_ca_cert, second.site_ca_intermediate]
    assert crl["caref"] == authorities[1]["fields"]["refid"]
    assert signer_crl(second, "[t]", "", ["rule"]) == {}


def test_who_reaches_the_signer(second):
    flows = {f.name: f for f in all_flows(second) if f.origin == "ca"}
    assert {"ca-signer-remote", "ca-signer-roam", "ca-signer-store", "ca-signer-desk1"} <= set(
        flows)
    assert flows["ca-signer-roam"].endpoints == ("https",)


def test_the_client_contract(second):
    config = client_config(second)
    assert config["ca_url"] == "https://hv2.admin.example.net"
    assert re.fullmatch(r"[0-9a-f]{64}", config["root_fingerprint"])
    assert config["provisioners"] == {"person": "", "acme": "acme"}


def test_a_ca_needs_the_site_ca(copy_two):
    copy_two.replace("site.yml", "site_ca: true", "site_ca: false")
    fails(copy_two, "service signer: a ca signs under the site CA; site.yml site_ca: true")


def test_one_ca_per_site(copy_two):
    copy_two.append("services.yml", "second-signer:\n  type: ca\n  provided_by: {host: hv1}\n"
                                    "  params: {oidc: false}\n")
    fails(copy_two, "services signer, second-signer: one ca per site")


def test_a_login_provisioner_needs_an_issuer(copy_two):
    copy_two.replace("services.yml", "  params: {oidc: false}\n", "")
    fails(copy_two, "service signer: the login provisioner signs a person in at the site's "
                    "issuer and the site has none")
