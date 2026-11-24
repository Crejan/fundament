"""host-tls: a host's TLS certificate from the site's authority, turned on by class."""

from __future__ import annotations

from fundament_model.bindings import Refusal, bind_host_tls
from fundament_model.ca import signer
from fundament_model.derived import all_flows
from fundament_model.profile_table import params_for, role_list
from fundament_model.query import fqdn

HOST_TLS = "fundament.linux.host_tls"


def tls_host(copy):
    copy.replace("hosts/quorum.yml", "classes: [managed]", "classes: [tls-host]")
    return copy.load()


def test_a_tls_host_gets_its_dns_name_renewed_at_the_signer(copy_two):
    site = tls_host(copy_two)
    assert HOST_TLS in [e.role for e in role_list(site, "quorum")]
    bound = bind_host_tls(site, "quorum")
    assert bound["host_tls_names"][0] == fqdn(site, "quorum") is not None
    assert bound["host_tls_ca_url"] == signer(site).url
    assert bound["host_tls_reload"] == []
    assert params_for(site, "quorum")[f"{HOST_TLS}.host_tls_renewal"].value == "daemon"
    # Its self-renewal reaches the signer.
    assert "ca-signer-quorum" in {f.name for f in all_flows(site)}


def test_without_the_authority_a_refusal_not_a_half_value(copy_two):
    copy_two.replace("services.yml", "  type: ca\n", "  type: http-app\n")
    copy_two.replace("services.yml", "  params: {oidc: false}\n", "")
    bound = bind_host_tls(tls_host(copy_two), "quorum")
    assert isinstance(bound["host_tls_ca_url"], Refusal)


def test_without_the_site_ca_the_names_are_refused(copy_two):
    copy_two.replace("storage.yml", "    xprtsec: mtls\n", "")
    copy_two.replace("site.yml", "site_ca: true", "site_ca: false")
    copy_two.replace("services.yml", "  type: ca\n", "  type: http-app\n")
    copy_two.replace("services.yml", "  params: {oidc: false}\n", "")
    assert isinstance(bind_host_tls(tls_host(copy_two), "quorum")["host_tls_names"], Refusal)
