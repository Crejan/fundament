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


class _Store:
    """The two store calls the intermediate makes, in memory."""

    def __init__(self):
        self.values, self.halves = {}, {}

    def derived(self, ref):
        return ref

    def exists(self, ref):
        return ref in self.values

    def get(self, ref, kind):
        return self.values[ref]

    def put(self, ref, data, kind, replace=False):
        import json

        self.values[ref] = json.loads(data)

    def put_minted(self, ref, data, replace=False, half=None):
        self.put(ref, data, "record", replace)
        self.halves[ref] = half


def _intermediate_args(**extra):
    return {"common_name": "", "days": 1825, "renew_days": 180, "with_key": False, **extra}


def test_the_intermediate_is_path_length_0_under_the_root_and_kept(sign):
    store = _Store()
    ca = decode("record", generator("x509-ca").generate()[0])
    first = sign._intermediate(store, ca, _intermediate_args(with_key=True), NOW, False)
    cert = x509.load_pem_x509_certificate(first["certificate"].encode())
    root = x509.load_pem_x509_certificate(ca["certificate"].encode())
    cert.verify_directly_issued_by(root)
    constraints = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
    usage = cert.extensions.get_extension_for_class(x509.KeyUsage).value
    assert constraints.ca and constraints.path_length == 0
    assert usage.key_cert_sign and usage.crl_sign
    assert first["changed"] and "key" in first
    assert store.halves["site/ca/intermediate"] == first["certificate"].encode()
    again = sign._intermediate(store, ca, _intermediate_args(), NOW, False)
    assert not again["changed"] and "key" not in again
    # Due: re-signed with the same key, so its CRLs still verify.
    later = sign._intermediate(store, ca, _intermediate_args(renew_days=4000), NOW, False)
    renewed = x509.load_pem_x509_certificate(later["certificate"].encode())
    assert later["changed"] and renewed.public_key() == cert.public_key()


def test_a_path_length_0_root_is_reissued_first(sign):
    store = _Store()
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "old root")])
    old = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
           .public_key(key.public_key()).serial_number(1).not_valid_before(NOW)
           .not_valid_after(NOW + datetime.timedelta(days=3650))
           .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
           .sign(key, hashes.SHA256()))
    ca = {"key": key.private_bytes(serialization.Encoding.PEM,
                                   serialization.PrivateFormat.PKCS8,
                                   serialization.NoEncryption()).decode(),
          "certificate": old.public_bytes(serialization.Encoding.PEM).decode()}
    with pytest.raises(ValueError, match="path length 0"):
        sign._intermediate(store, ca, _intermediate_args(), NOW, False)
    out = sign._root(store, ca, False)
    new = x509.load_pem_x509_certificate(out["certificate"].encode())
    assert out["changed"] and new.public_key() == old.public_key()
    assert new.subject == old.subject and new.not_valid_after_utc == old.not_valid_after_utc
    assert new.extensions.get_extension_for_class(x509.BasicConstraints).value.path_length == 1
    assert not sign._root(store, store.values["site/ca/x509"], False)["changed"]
