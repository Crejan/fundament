"""site-ca: signing keeps a good certificate and renews one that is due or changed."""

from __future__ import annotations

import datetime
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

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
SITES = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites"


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
    args = {"kind": "ssh", "key_id": "", "public_key": f"{host} root@h", "current": "",
            "days": 365, "renew_days": 30}
    first, changed = sign._ssh(ca, args, ["h", "h.example.org"], NOW)
    cert = serialization.load_ssh_public_identity(first.split()[0].encode() + b" "
                                                  + first.split()[1].encode())
    assert changed and cert.type == serialization.SSHCertificateType.HOST
    assert sign._ssh(ca, {**args, "current": first}, ["h", "h.example.org"], NOW) == (
        first, False)
    assert sign._ssh(ca, {**args, "current": first}, ["h"], NOW)[1]


class _Store:
    """The store calls the action makes, in memory; with `slots`, only those refs derive."""

    def __init__(self, slots=None):
        self.values, self.halves, self.slots = {}, {}, slots

    def derived(self, ref):
        if self.slots is not None and ref not in self.slots:
            raise LookupError(f"{ref}: no slot derives this ref")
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


def test_the_signers_key_goes_only_to_the_ca_host(sign):
    """with_key hands the online signer's key to the task's host: on any host but the ca
    service's (hv2 in the second fixture) it is refused before the store is read."""
    plugin = SimpleNamespace(_task=SimpleNamespace(delegate_to=None))
    plugin.signer_refusal = lambda tv: sign.ActionModule.signer_refusal(plugin, tv)
    site_dir = str(SITES / "example-two")
    store = _Store(slots=set())  # any read raises
    refused = sign.ActionModule.act(plugin, store, {"kind": "intermediate", "with_key": True},
                                    {"fundament_site_dir": site_dir, "inventory_hostname": "hv1"})
    assert refused == {"failed": True, "msg": "site_ca_sign: site/ca/intermediate: not a slot "
                       "of hv1; the online signer's key goes only to the host of the ca service"}
    assert plugin.signer_refusal({"fundament_site_dir": site_dir,
                                  "inventory_hostname": "hv2"}) is None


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


def _ssh_pub():
    return ed25519.Ed25519PrivateKey.generate().public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()


def _user_args(**extra):
    return {"kind": "ssh_user", "ca": "site/ca/approvals", "names": ["alice:confirmed"],
            "key_id": "alice-confirmed", "public_key": _ssh_pub(), "current": "",
            "days": 90, "renew_days": 60, "person": "", "common_name": "", **extra}


def test_a_user_certificate_needs_no_site_ca(sign):
    # A site without site_ca derives no site/ca/ssh: only the caller's slot is asked for.
    store = _Store(slots={"site/ca/approvals"})
    store.values["site/ca/approvals"] = generator("ssh-key").generate()[0]
    out = sign.ActionModule.act(None, store, _user_args(), {})
    assert out["changed"] and out["certificate"].startswith("ssh-ed25519-cert-v01@openssh.com")
    with pytest.raises(ValueError, match="needs ca"):
        sign.ActionModule.act(None, store, _user_args(ca="site/ca/ssh"), {})
    with pytest.raises(LookupError):
        sign.ActionModule.act(None, store, _user_args(kind="ssh", ca=""), {})
    p384 = ec.generate_private_key(ec.SECP384R1()).public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()
    with pytest.raises(ValueError, match="Ed25519 or P-256"):
        sign.ActionModule.act(None, store, _user_args(public_key=p384), {})


def test_site_ca_sign_signs_only_with_a_site_ca(sign):
    class Refusing(_Store):
        def get(self, ref, kind):
            raise AssertionError(f"read {ref}")

    store = Refusing()
    for ref in ("host/h1/ssh-host-key", "account/x/ssh-key", "site/cax/ssh", "approvals"):
        with pytest.raises(ValueError, match=f"{ref}: not a certificate authority slot.*site/ca/"):
            sign.ActionModule.act(None, store, _user_args(ca=ref), {})
    ok = _Store(slots={"site/ca/approvals"})
    ok.values["site/ca/approvals"] = generator("ssh-key").generate()[0]
    assert sign.ActionModule.act(None, ok, _user_args(), {})["changed"]


@pytest.mark.skipif(shutil.which("ssh-keygen") is None, reason="needs ssh-keygen")
def test_approval_certificate_carries_one_principal_and_no_extension(sign, tmp_path):
    ca = serialization.load_ssh_private_key(generator("ssh-key").generate()[0], None)
    args = _user_args()
    first, changed = sign._ssh(ca, args, args["names"], NOW)
    (tmp_path / "c-cert.pub").write_text(first)
    shown = subprocess.run(["ssh-keygen", "-L", "-f", str(tmp_path / "c-cert.pub")],
                           capture_output=True, text=True, check=True).stdout
    lines = [line.strip() for line in shown.splitlines()]
    assert changed and "Type: ssh-ed25519-cert-v01@openssh.com user certificate" in lines
    assert 'Key ID: "alice-confirmed"' in lines
    at = lines.index("Principals:")
    assert lines[at + 1:at + 3] == ["alice:confirmed", "Critical Options: (none)"]
    assert lines[-1] == "Extensions: (none)"
    assert sign._ssh(ca, {**args, "current": first}, args["names"], NOW) == (first, False)
    assert sign._ssh(ca, {**args, "current": first, "key_id": "other"}, args["names"], NOW)[1]
    assert sign._ssh(ca, {**args, "current": first, "kind": "ssh"}, args["names"], NOW)[1]
    assert sign._ssh(ca, {**args, "current": first, "renew_days": 91}, args["names"], NOW)[1]
