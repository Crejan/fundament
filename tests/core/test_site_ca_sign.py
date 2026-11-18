"""site-ca: signing keeps a good certificate and renews one that is due or changed."""

from __future__ import annotations

import datetime

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.x509.oid import NameOID

from fundament_secrets import decode
from fundament_secrets.generators import generator


@pytest.fixture(scope="module")
def sign():
    from collection_loader import init_collections

    init_collections()
    from ansible_collections.fundament.core.plugins.action import site_ca_sign

    return site_ca_sign


NOW = datetime.datetime.now(datetime.UTC)


def test_x509_kept_until_due(sign):
    ca = decode("record", generator("x509-ca").generate()[0])
    key = ec.generate_private_key(ec.SECP256R1())
    csr = (x509.CertificateSigningRequestBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "h")]))
           .sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode())
    args = {"csr": csr, "current": "", "common_name": "", "usage": ["server", "client"],
            "days": 365, "renew_days": 30}
    names = ["h.example.org", "192.0.2.1"]
    first, changed = sign._x509(ca, args, names, NOW)
    assert changed
    assert sign._x509(ca, {**args, "current": first}, names, NOW) == (first, False)
    assert sign._x509(ca, {**args, "current": first}, names[:1], NOW)[1]
    assert sign._x509(ca, {**args, "current": first, "renew_days": 400}, names, NOW)[1]
    other = decode("record", generator("x509-ca").generate()[0])
    assert sign._x509(other, {**args, "current": first}, names, NOW)[1]


def test_ssh_host_certificate_kept_until_due(sign):
    ca = serialization.load_ssh_private_key(generator("ssh-ca").generate()[0], None)
    host = ed25519.Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
    args = {"public_key": f"{host} root@h", "current": "", "days": 365, "renew_days": 30}
    first, changed = sign._ssh(ca, args, ["h", "h.example.org"], NOW)
    cert = serialization.load_ssh_public_identity(first.split()[0].encode() + b" "
                                                  + first.split()[1].encode())
    assert changed and cert.type == serialization.SSHCertificateType.HOST
    assert sign._ssh(ca, {**args, "current": first}, ["h", "h.example.org"], NOW) == (
        first, False)
    assert sign._ssh(ca, {**args, "current": first}, ["h"], NOW)[1]
