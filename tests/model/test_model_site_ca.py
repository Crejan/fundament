"""site-ca: the CA's slots and public halves, and the transport security of NFS shares."""

from __future__ import annotations

import re

import pytest

from fundament_model import ModelError, vpn_identity
from fundament_model.bindings import bind_host_tls, bind_nfs_client, bind_nfs_server
from fundament_model.secret_slots import derive, host_slots


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


def test_site_ca_slots_and_halves(second):
    refs = {str(d.ref) for d in derive(second)[0]}
    assert {"site/ca/x509", "site/ca/ssh"} <= refs
    assert not any(r.startswith("site/ca/") for h in second.hosts for r in host_slots(second, h))
    assert second.site_ca_cert.startswith("-----BEGIN CERTIFICATE-----")
    assert second.ssh_ca_public.startswith("ssh-ed25519 ")


def test_mtls_share_binds_both_ends(second):
    assert bind_nfs_server(second, "store")["nfs_server_exports"]["/srv/family"][
        "options"].endswith("sec=sys,xprtsec=mtls")
    opts = bind_nfs_client(second, "desk1")["nfs_client_mounts"]["/srv/family"]["opts"]
    assert opts.startswith("sec=sys,xprtsec=mtls,x-systemd.requires=tlshd.service")
    # The client checks the server's certificate against the name it mounts.
    assert "store.office.example.net" in bind_host_tls(second, "store")["host_tls_names"]


def test_sys_without_kerberos_needs_mtls(copy_two):
    copy_two.replace("storage.yml", "xprtsec: mtls", "xprtsec: tls")
    fails(copy_two, "share family-nfs: sec sys on a site without Kerberos needs xprtsec mtls")


def test_plain_sys_share_loads_as_a_finding_where_the_site_ca_is(copy_two):
    copy_two.replace("storage.yml", "    xprtsec: mtls\n", "")
    assert "share family-nfs: unauthenticated, unencrypted NFS: any host on the client set " \
        "may mount as any uid; the site CA is on: xprtsec mtls closes it" \
        in copy_two.load().findings


def test_sys_without_kerberos_or_site_ca_is_a_finding(copy_two):
    copy_two.replace("storage.yml", "    xprtsec: mtls\n", "")
    copy_two.replace("site.yml", "site_ca: true", "site_ca: false")
    copy_two.replace("services.yml", "  type: ca\n", "  type: http-app\n")
    copy_two.replace("services.yml", "  params: {oidc: false}\n", "")
    assert "share family-nfs: unauthenticated, unencrypted NFS: any host on the client set " \
        "may mount as any uid" in copy_two.load().findings


def test_xprtsec_needs_the_site_ca(copy_two):
    copy_two.replace("site.yml", "site_ca: true", "site_ca: false")
    fails(copy_two, "share family-nfs: xprtsec mtls needs the site CA")


def test_no_mtls_client_where_a_person_has_root(copy_two):
    copy_two.append("identity.yml", "grants:\n  desk-root:\n    description: x\n"
                                    "    group: family\n    commands: [ALL]\n"
                                    "    hosts: [family-desk]\n")
    fails(copy_two, "share family-nfs: desk1 mounts it, but grant desk-root gives a person root")


def test_vpn_identity(second):
    assert vpn_identity(second, "carol") == ("carol", ["carol@example.net"])
    assert vpn_identity(second, "dave") == ("dave", ["dave@example.net"])
    with pytest.raises(ModelError, match="no enabled person nobody"):
        vpn_identity(second, "nobody")


def test_an_ipsec_appliance_without_a_public_name_does_not_load(copy_two):
    copy_two.replace("hosts/fw.yml", "  - {name: vpn, at: uplink, public: true}\n", "")
    fails(copy_two, "host fw: terminates IPsec and has no public name")
