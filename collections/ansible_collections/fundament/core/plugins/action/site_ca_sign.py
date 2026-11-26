"""Signing with the site CA in the controller process (site-ca).

The CA key is read from the store into memory and used through `cryptography`, the store's
own dependency: community.crypto's signing modules take the CA key as a file and run in a
target's process, and a product role never delegates to the controller
(doc/converge/index.md#no-delegation), so the key would have to cross a disk or a host.
"""

from __future__ import annotations

import datetime
import ipaddress
import json
import secrets

from ansible_collections.fundament.core.plugins.modules.site_ca_sign import DOCUMENTATION
from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction
from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import _site, site_dir
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

X509_REF = "site/ca/x509"
SSH_REF = "site/ca/ssh"
CA_PREFIX = "site/ca/"
# step-ca: the online signer's key and certificate, signed by the root; a mint slot, since
# only this process holds the root that signs it.
INTERMEDIATE_REF = "site/ca/intermediate"
_USAGE = {"server": ExtendedKeyUsageOID.SERVER_AUTH, "client": ExtendedKeyUsageOID.CLIENT_AUTH}
# A clock a little behind the controller's still accepts a fresh certificate.
_SKEW = datetime.timedelta(minutes=5)


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION
    # The CA key is in memory: a failure quoting it must never be shown.
    NO_LOG = True

    def act(self, store, args, task_vars):
        if args.get("with_key") and (problem := self.signer_refusal(task_vars)):
            return {"failed": True, "msg": f"site_ca_sign: {problem}"}
        now = datetime.datetime.now(datetime.UTC)
        if args["kind"] in ("intermediate", "root"):
            store.derived(X509_REF)
            ca = store.get(X509_REF, "record")
            if args["kind"] == "root":
                return _root(store, ca, self._task.check_mode)
            return _intermediate(store, ca, args, now, self._task.check_mode)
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
        if args["kind"] == "x509":
            store.derived(X509_REF)  # no slot: the site CA is off, refused here
            ca = store.get(X509_REF, "record")
            cert, changed = _x509(ca, args, names, now)
            return {"changed": changed, "certificate": cert, "ca": ca["certificate"]}
        ref = _ssh_ca(args)
        store.derived(ref)  # no slot: the site CA or the caller's CA is off, refused here
        key = serialization.load_ssh_private_key(store.get(ref, "blob"), None)
        cert, changed = _ssh(key, args, names, now)
        line = key.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                             serialization.PublicFormat.OpenSSH).decode()
        return {"changed": changed, "certificate": cert, "ca": line}

    def signer_refusal(self, task_vars) -> str | None:
        """`with_key` hands the online signer's key to the host the task writes on: the ca
        service's host only. Its slot is in no host's scope (no lookup renders it), so this
        relation is its scope check, before the store is read."""
        from fundament_model.ca import signer

        host = self._task.delegate_to or task_vars.get("inventory_hostname")
        found = signer(_site(site_dir(task_vars)))
        if found is None or found.host != host:
            return (f"{INTERMEDIATE_REF}: not a slot of {host}; the online signer's key goes "
                    "only to the host of the ca service")
        return None


def _ssh_ca(args: dict) -> str:
    """The CA slot an ssh kind signs with. A user certificate names its own: the site's ssh
    CA is what known_hosts trusts for a host, and must not certify persons as well. Only a
    site CA slot qualifies: any other blob (a host key) would make the action a signing
    oracle for it."""
    if args["kind"] == "ssh":
        if args["ca"]:
            raise ValueError("ca is for kind ssh_user; kind ssh signs with " + SSH_REF)
        return SSH_REF
    if not args["ca"] or args["ca"] == SSH_REF:
        raise ValueError(f"kind ssh_user needs ca, a slot other than {SSH_REF}")
    if not args["ca"].startswith(CA_PREFIX):
        raise ValueError(f"{args['ca']}: not a certificate authority slot of the site; "
                         f"ca must be a ref under {CA_PREFIX}")
    return args["ca"]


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
    """A host or user certificate. Neither carries a critical option or an extension: the
    builder adds none, so a user certificate lacks even ssh-keygen's default permit-pty."""
    public = serialization.load_ssh_public_key(" ".join(args["public_key"].split()[:2]).encode())
    kind = serialization.SSHCertificateType.HOST
    if args["kind"] == "ssh_user":
        kind = serialization.SSHCertificateType.USER
        # The approval verifiers accept these two key types only, for the key and the CA.
        if not all(_ed25519_or_p256(k) for k in (public, ca_key.public_key())):
            raise ValueError("a user certificate certifies and is signed by Ed25519 or "
                             "P-256 keys only")
    key_id = args["key_id"] or names[0]
    if args["current"].strip() and _ssh_current(args["current"], ca_key, public, kind, key_id,
                                                names, args["renew_days"], now):
        return args["current"].strip() + "\n", False
    cert = (serialization.SSHCertificateBuilder()
            .public_key(public).serial(secrets.randbits(64))
            .type(kind).key_id(key_id.encode())
            .valid_principals([n.encode() for n in names])
            .valid_after(int((now - _SKEW).timestamp()))
            .valid_before(int((now + datetime.timedelta(days=args["days"])).timestamp()))
            .sign(ca_key))
    return cert.public_bytes().decode("ascii") + "\n", True


def _ed25519_or_p256(key) -> bool:
    return isinstance(key, ed25519.Ed25519PublicKey) or (
        isinstance(key, ec.EllipticCurvePublicKey) and isinstance(key.curve, ec.SECP256R1))


def _ssh_current(text, ca_key, public, kind, key_id, names, renew_days, now) -> bool:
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
            and cert.type == kind and cert.key_id == key_id.encode()
            and not cert.critical_options and not cert.extensions
            and [p.decode() for p in cert.valid_principals] == names
            and left > renew_days * 86400)


def _pem_key(key) -> str:
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode("ascii")


def _pem(cert) -> str:
    return cert.public_bytes(serialization.Encoding.PEM).decode("ascii")


def _path_length(cert) -> int | None:
    return cert.extensions.get_extension_for_class(x509.BasicConstraints).value.path_length


def _root(store, ca: dict, check_mode: bool) -> dict:
    """The root re-issued with its own key, subject and expiry and path length 1: a root
    made with path length 0 signs no intermediate a relying party accepts. Every relying
    party takes the new certificate at its next converge; the old one still verifies every
    leaf, since key and subject are the same."""
    cert = x509.load_pem_x509_certificate(ca["certificate"].encode("ascii"))
    if _path_length(cert) != 0:
        return {"changed": False, "certificate": ca["certificate"], "ca": ca["certificate"]}
    key = serialization.load_pem_private_key(ca["key"].encode("ascii"), None)
    builder = (x509.CertificateBuilder().subject_name(cert.subject).issuer_name(cert.subject)
               .public_key(cert.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(cert.not_valid_before_utc)
               .not_valid_after(cert.not_valid_after_utc))
    for ext in cert.extensions:
        value = ext.value
        if isinstance(value, x509.BasicConstraints):
            value = x509.BasicConstraints(ca=True, path_length=1)
        builder = builder.add_extension(value, critical=ext.critical)
    pem = _pem(builder.sign(key, hashes.SHA256()))
    if not check_mode:
        store.put(X509_REF, json.dumps({"key": ca["key"], "certificate": pem}).encode(),
                  "record", replace=True)
    return {"changed": True, "certificate": pem, "ca": pem}


def _intermediate(store, ca: dict, args: dict, now, check_mode: bool) -> dict:
    """step-ca: the online signer's certificate, path length 0, signed by the root and kept
    in its own slot with its public half. Its key is made once and kept: a renewal re-signs
    it, so a CRL the signer issued still verifies against either certificate."""
    root = x509.load_pem_x509_certificate(ca["certificate"].encode("ascii"))
    if _path_length(root) == 0:
        raise ValueError("the site CA root has path length 0 and signs no intermediate; "
                         "re-issue it first (fundament play SITE identity.ca_root)")
    store.derived(INTERMEDIATE_REF)  # no slot: no ca service, refused here
    held = store.get(INTERMEDIATE_REF, "record") if store.exists(INTERMEDIATE_REF) else None
    root_cn = root.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    cn = args["common_name"] or f"{root_cn[0].value if root_cn else 'site CA'} online"
    if held is not None:
        key = serialization.load_pem_private_key(held["key"].encode("ascii"), None)
        if _intermediate_current(held["certificate"], root, key, cn, args["renew_days"], now):
            return _held(held, ca, args, changed=False)
    else:
        key = ec.generate_private_key(ec.SECP256R1())
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
            .issuer_name(root.subject).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - _SKEW)
            .not_valid_after(min(now + datetime.timedelta(days=args["days"]),
                                 root.not_valid_after_utc))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(
                digital_signature=True, key_cert_sign=True, crl_sign=True,
                content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()),
                           critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                root.public_key()), critical=False)
            .sign(serialization.load_pem_private_key(ca["key"].encode("ascii"), None),
                  hashes.SHA256()))
    record = {"key": _pem_key(key), "certificate": _pem(cert)}
    if not check_mode:
        store.put_minted(INTERMEDIATE_REF, json.dumps(record).encode(), replace=True,
                         half=record["certificate"].encode("ascii"))
    return _held(record, ca, args, changed=True)


def _held(record: dict, ca: dict, args: dict, *, changed: bool) -> dict:
    out = {"changed": changed, "certificate": record["certificate"], "ca": ca["certificate"]}
    if args["with_key"]:
        out["key"] = record["key"]
    return out


def _intermediate_current(text, root, key, cn, renew_days, now) -> bool:
    try:
        cert = x509.load_pem_x509_certificate(text.encode("ascii"))
        cert.verify_directly_issued_by(root)
    except (ValueError, TypeError, InvalidSignature):
        return False
    held_cn = [a.value for a in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)]
    return (cert.public_key() == key.public_key() and held_cn == [cn]
            and _path_length(cert) == 0
            and cert.not_valid_after_utc - now > datetime.timedelta(days=renew_days))
