"""Signing with the site CA in the controller process (site-ca).

The CA key is read from the store into memory and used through `cryptography`, the store's
own dependency: community.crypto's signing modules take the CA key as a file and run in a
target's process, and a product role never delegates to the controller
(doc/converge/index.md#no-delegation), so the key would have to cross a disk or a host.
"""

from __future__ import annotations

import datetime
import ipaddress
import secrets

from ansible_collections.fundament.core.plugins.modules.site_ca_sign import DOCUMENTATION
from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction
from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import _site, site_dir
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

X509_REF = "site/ca/x509"
SSH_REF = "site/ca/ssh"
_USAGE = {"server": ExtendedKeyUsageOID.SERVER_AUTH, "client": ExtendedKeyUsageOID.CLIENT_AUTH}
# A clock a little behind the controller's still accepts a fresh certificate.
_SKEW = datetime.timedelta(minutes=5)


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION
    # The CA key is in memory: a failure quoting it must never be shown.
    NO_LOG = True

    def act(self, store, args, task_vars):
        names = [str(n) for n in args["names"]]
        if args["person"]:
            if args["kind"] != "x509" or names or args["common_name"]:
                return {"failed": True, "msg": "site_ca_sign: person is for kind x509 and "
                                               "takes no names or common_name"}
            from fundament_model import vpn_identity

            cn, names = vpn_identity(_site(site_dir(task_vars)), args["person"])
            args = {**args, "common_name": cn}
        if not names:
            return {"failed": True, "msg": "site_ca_sign: names is empty"}
        now = datetime.datetime.now(datetime.UTC)
        if args["kind"] == "x509":
            store.derived(X509_REF)  # no slot: the site CA is off, refused here
            ca = store.get(X509_REF, "record")
            cert, changed = _x509(ca, args, names, now)
            return {"changed": changed, "certificate": cert, "ca": ca["certificate"]}
        store.derived(SSH_REF)
        key = serialization.load_ssh_private_key(store.get(SSH_REF, "blob"), None)
        cert, changed = _ssh(key, args, names, now)
        line = key.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                             serialization.PublicFormat.OpenSSH).decode()
        return {"changed": changed, "certificate": cert, "ca": line}


def _san(name: str) -> x509.GeneralName:
    try:
        return x509.IPAddress(ipaddress.ip_address(name))
    except ValueError:
        pass
    return x509.RFC822Name(name) if "@" in name else x509.DNSName(name)


def _x509(ca: dict, args: dict, names: list[str], now) -> tuple[str, bool]:
    ca_key = serialization.load_pem_private_key(ca["key"].encode("ascii"), None)
    ca_cert = x509.load_pem_x509_certificate(ca["certificate"].encode("ascii"))
    csr = x509.load_pem_x509_csr(args["csr"].encode("ascii"))
    if not csr.is_signature_valid:
        raise ValueError("the CSR's signature does not verify")
    cn = args["common_name"] or names[0]
    sans = [_san(n) for n in names]
    usage = [_USAGE[u] for u in args["usage"]]
    if args["current"].strip() and _x509_current(args["current"], ca_cert, csr, cn, sans,
                                                 usage, args["renew_days"], now):
        return args["current"].strip() + "\n", False
    rsa_key = isinstance(csr.public_key(), rsa.RSAPublicKey)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
        .issuer_name(ca_cert.subject).public_key(csr.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - _SKEW)
        .not_valid_after(now + datetime.timedelta(days=args["days"]))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(
            digital_signature=True, key_encipherment=rsa_key, content_commitment=False,
            data_encipherment=False, key_agreement=False, key_cert_sign=False, crl_sign=False,
            encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage(usage), critical=False)
        .add_extension(x509.SubjectAlternativeName(sans), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(csr.public_key()),
                       critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
                       critical=False))
    cert = builder.sign(ca_key, hashes.SHA256())
    return cert.public_bytes(serialization.Encoding.PEM).decode("ascii"), True


def _x509_current(text, ca_cert, csr, cn, sans, usage, renew_days, now) -> bool:
    """The held certificate still serves: the CA's, the CSR's key, same subject, names and
    usage, and not due for renewal."""
    try:
        cert = x509.load_pem_x509_certificate(text.strip().encode("ascii"))
        cert.verify_directly_issued_by(ca_cert)
        held_sans = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        held_usage = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    except (ValueError, TypeError, InvalidSignature, x509.ExtensionNotFound):
        return False
    held_cn = [a.value for a in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)]
    return (cert.public_key() == csr.public_key() and held_cn == [cn]
            and set(held_sans) == set(sans) and list(held_usage) == usage
            and cert.not_valid_after_utc - now > datetime.timedelta(days=renew_days))


def _ssh(ca_key, args: dict, names: list[str], now) -> tuple[str, bool]:
    public = serialization.load_ssh_public_key(" ".join(args["public_key"].split()[:2]).encode())
    if args["current"].strip() and _ssh_current(args["current"], ca_key, public, names,
                                                args["renew_days"], now):
        return args["current"].strip() + "\n", False
    cert = (serialization.SSHCertificateBuilder()
            .public_key(public).serial(secrets.randbits(64))
            .type(serialization.SSHCertificateType.HOST).key_id(names[0].encode())
            .valid_principals([n.encode() for n in names])
            .valid_after(int((now - _SKEW).timestamp()))
            .valid_before(int((now + datetime.timedelta(days=args["days"])).timestamp()))
            .sign(ca_key))
    return cert.public_bytes().decode("ascii") + "\n", True


def _ssh_current(text, ca_key, public, names, renew_days, now) -> bool:
    try:
        cert = serialization.load_ssh_public_identity(" ".join(text.split()[:2]).encode())
        if not isinstance(cert, serialization.SSHCertificate):
            return False
        cert.verify_cert_signature()
    except (ValueError, TypeError, InvalidSignature):
        return False
    ca_line = ca_key.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                               serialization.PublicFormat.OpenSSH)
    signer = cert.signature_key().public_bytes(serialization.Encoding.OpenSSH,
                                               serialization.PublicFormat.OpenSSH)
    mine = public.public_bytes(serialization.Encoding.OpenSSH,
                               serialization.PublicFormat.OpenSSH)
    held = cert.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                          serialization.PublicFormat.OpenSSH)
    left = cert.valid_before - now.timestamp()
    return (signer == ca_line and held == mine
            and cert.type == serialization.SSHCertificateType.HOST
            and [p.decode() for p in cert.valid_principals] == names
            and left > renew_days * 86400)
