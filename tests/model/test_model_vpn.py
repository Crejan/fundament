"""The VPN: whom a segment's certificate admits and what it names, and the public name a
client dials."""

from __future__ import annotations

import re

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from fundament_model import ModelError
from fundament_model.bindings import bind_step_ca
from fundament_model.opnsense import items, server_certificates
from fundament_model.vpn import holder_ask, vpn_identity
from fundament_secrets import decode
from fundament_secrets.generators import generator


def fails(copy, expected: str) -> None:
    with pytest.raises(ModelError, match=re.escape(expected)):
        copy.load()


class _Vpn:
    """The store the signing action reads: the VPN CA and nothing else."""

    def __init__(self):
        self.ca = decode("record", generator("x509-ca").generate()[0])

    def derived(self, ref):
        assert ref == "site/ca/vpn"

    def get(self, ref, kind):
        assert ref == "site/ca/vpn"
        return self.ca


def _sign(root, store, person, member_of=None):
    from collection_loader import init_collections

    init_collections()
    from ansible_collections.fundament.core.plugins.action import site_ca_sign

    key = ec.generate_private_key(ec.SECP256R1())
    csr = (x509.CertificateSigningRequestBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "x")]))
           .sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode())
    args = {"kind": "x509", "person": person, "member_of": member_of, "names": [],
            "common_name": "", "csr": csr, "current": "", "dest": "", "usage": ["server", "client"],
            "days": 60, "renew_days": 20, "with_key": False}
    plugin = site_ca_sign.ActionModule
    action = plugin.__new__(plugin)
    return action.act(store, args, {"fundament_site_dir": str(root)})


def _emails(pem: str) -> list[str]:
    cert = x509.load_pem_x509_certificate(pem.encode())
    san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    return san.get_values_for_type(x509.RFC822Name)


def _without_the_signer(copy):
    copy.replace("services.yml", "signer:\n  type: ca\n  provided_by: {host: hv2}\n"
                                 "  segments: [admin]\n  params: {oidc: false}\n", "")


def _directory_pool(copy):
    """The directory site with an IPsec pool whose group a role holds."""
    copy.replace("hosts/fw.yml", "interfaces:\n",
                 "interfaces:\n  - {name: ipsec0, type: ipsec, key: enc0}\n")
    copy.append("segments.yml", "roam:\n  members: ent-vpn\n  egress: deny\n  role: vpn\n"
                                "  prefix: 198.51.100.96/27\n  gateway: 1\n")
    copy.write("attachments/roam.yml", {1: {"owner": "fw", "interface": "ipsec0",
                                            "static": True}})
    copy.replace("identity.yml", "  admins: {tier: role,",
                 "  ent-vpn: {tier: entitlement, description: Remote access}\n"
                 "  admins: {holds: [ent-vpn], tier: role,")


def test_a_person_outside_the_segments_group_gets_no_vpn_identity(sites_dir, copy_two, copy):
    """No way of issue names a segment whose group does not hold the person, and none issues
    without the answer: the model, the controller's signature and what the sign-in's template
    is rendered from."""
    # A local site: persons.yml answers. dave is not in the pool's group.
    copy_two.replace("segments.yml", "roam:\n  members: family", "roam:\n  members: team")
    copy_two.replace("site.yml", "providers:\n", "providers:\n  sso-issuer:\n"
                     "    type: oidc-issuer\n    issuer: https://login.example.net\n")
    copy_two.replace("services.yml", "  params: {oidc: false}\n", "")
    site = copy_two.load()
    assert vpn_identity(site, "carol").names == (
        "carol@example.net", "carol@roam.vpn.example.net")
    with pytest.raises(ModelError, match="no vpn segment that takes certificates admits"):
        vpn_identity(site, "dave")
    data = bind_step_ca(site, "hv2")["step_ca_login"]["data"]
    assert data["persons"] == {"carol@example.net": "carol"}
    assert [s["logins"] for s in data["segments"]] == [["carol"]]
    # With the signer the controller signs for nobody; without it, for carol alone.
    store = _Vpn()
    assert "the controller signs none" in _sign(sites_dir / "example-two", store, "carol")["msg"]
    copy_two.replace("services.yml", "signer:\n  type: ca\n  provided_by: {host: hv2}\n"
                                     "  segments: [admin]\n", "")
    signed = _sign(copy_two.root, store, "carol")
    assert _emails(signed["certificate"]) == ["carol@example.net", "carol@roam.vpn.example.net"]
    cert = x509.load_pem_x509_certificate(signed["certificate"].encode())
    cert.verify_directly_issued_by(x509.load_pem_x509_certificate(store.ca["certificate"].encode()))
    assert list(cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value) == [
        ExtendedKeyUsageOID.CLIENT_AUTH]
    with pytest.raises(ModelError, match="no vpn segment"):
        _sign(copy_two.root, store, "dave")

    # A directory site: the directory answers, and a role that holds the group admits.
    _directory_pool(copy)
    site = copy.load()
    login = next(p.login for p in site.persons.values() if p.enabled)
    assert holder_ask(site, login)["kind"] == "directory"
    for unasked in (lambda: vpn_identity(site, login), lambda: _sign(copy.root, store, login)):
        with pytest.raises(ModelError, match="was not asked"):
            unasked()
    with pytest.raises(ModelError, match="no vpn segment"):
        _sign(copy.root, store, login, member_of=["team"])
    for group in ("ent-vpn", "admins"):
        assert vpn_identity(site, login, [group]).segments == ("roam",)


def test_a_certificate_opens_only_the_pools_of_the_segments_it_names(copy_two):
    """The derived connections: each takes only a certificate under the VPN CA that names its
    own segment, offers that pool alone and carries only what the policy lets that pool
    reach. That the appliance enforces them is a check by hand."""
    copy_two.append("segments.yml", "ops:\n  members: team\n  egress: allow\n  role: vpn\n"
                                    "  prefix: 198.51.100.192/27\n  gateway: 1\n")
    copy_two.write("attachments/ops.yml", {1: {"owner": "fw", "interface": "ipsec0",
                                               "static": True}})
    site = copy_two.load()
    derived = items(site, "fw", "[t]", "", ["trust", "ipsec"])
    by_uuid = {area: {i["uuid"]: i["fields"] for i in derived[area]} for area in derived}
    [authority] = [f for f in by_uuid["ca"].values() if f["crt_payload"] == site.site_ca_vpn]

    opens = {}
    for conn in by_uuid["ipsec_connection"]:
        [remote], [child] = ([i for i in by_uuid[area].values() if i["connection"] == conn]
                             for area in ("ipsec_remote", "ipsec_child"))
        assert remote["cacerts"] == authority["refid"]
        assert remote["id"].startswith("*@")
        pool = by_uuid["ipsec_pool"][by_uuid["ipsec_connection"][conn]["pools"]]
        opens[pool["name"]] = (remote["id"][1:], pool["addrs"], child["local_ts"])
    assert {name: pool for name, (_, pool, _) in opens.items()} == {
        "roam": "192.0.2.128/27", "ops": "198.51.100.192/27"}
    assert "0.0.0.0/0" in opens["ops"][2] and "0.0.0.0/0" not in opens["roam"][2]

    def admitted(names):
        return {segment for segment, (suffix, _, _) in opens.items()
                if any(n.endswith(suffix) for n in names)}

    for login in ("carol", "dave"):
        who = vpn_identity(site, login)
        assert admitted(who.names) == set(who.segments)
        # The person's mail, the one name every certificate has, opens nothing.
        assert admitted([who.mail]) == set()
    assert vpn_identity(site, "carol").segments != vpn_identity(site, "dave").segments


def test_no_mail_reads_as_a_segments_identity(copy_two):
    copy_two.replace("persons.yml", "  uid: 1002\n",
                     "  uid: 1002\n  mail: dave@roam.vpn.example.net\n")
    fails(copy_two, "person dave: mail under vpn.example.net would read as a VPN segment's "
                    "identity")


def test_an_appliance_with_two_public_names_says_which_one_a_client_dials(copy_two):
    """The first public name is the responder's identity, so none is picked by its letters."""
    second_name = "  - {name: dial, at: uplink, public: true}\n"
    copy_two.replace("hosts/fw.yml", "  - {name: vpn, at: uplink, public: true}\n",
                     "  - {name: vpn, at: uplink, public: true}\n" + second_name)
    fails(copy_two, "mark the one a VPN client dials with `vpn: true`")
    copy_two.replace("hosts/fw.yml", "{name: vpn, at: uplink, public: true}",
                     "{name: vpn, at: uplink, public: true, vpn: true}")
    [server] = server_certificates(copy_two.load(), "fw", "[t]", "")
    assert server["names"] == ["vpn.example.net", "dial.example.net"]
    assert server["fields"]["commonname"] == "vpn.example.net"


def test_a_host_certificate_is_no_vpn_credential(copy_two):
    """The responder verifies a client by the VPN CA alone, a root of its own: a certificate
    the site CA signed for a host chains to no authority a connection names, and the site CA
    is not among the appliance's VPN authorities."""
    site = copy_two.load()
    assert site.site_ca_vpn != site.site_ca_cert
    derived = items(site, "fw", "[t]", "", ["trust", "ipsec"])
    by_uuid = {area: {i["uuid"]: i["fields"] for i in derived[area]} for area in derived}
    [vpn] = [f for f in by_uuid["ca"].values() if f["crt_payload"] == site.site_ca_vpn]
    [site_ca] = [f for f in by_uuid["ca"].values() if f["crt_payload"] == site.site_ca_cert]
    remotes = list(by_uuid["ipsec_remote"].values())
    assert remotes
    assert {r["cacerts"] for r in remotes} == {vpn["refid"]} != {site_ca["refid"]}


def test_an_identity_is_the_login_at_the_segment_under_the_domain_lower_case(copy_two):
    """What a person's machine reads: exactly <login>@<segment>.<vpn.domain>, no other form, and
    the bundle's person is the login."""
    site = copy_two.load()
    said = vpn_identity(site, "carol")
    domain = f"vpn.{site.info.base_domain}"
    identities = [n for n in said.names if n.endswith(f".{domain}")]
    assert identities == [f"carol@{segment}.{domain}" for segment in said.segments]
    assert all(n == n.lower() for n in identities) and said.login == "carol"
    assert said.mail not in identities
