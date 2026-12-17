"""Signing with the site's CAs in the controller process: the site CA (certificates and the
CRL of the host certificates it revoked), the VPN CA for persons' VPN certificates and the
online signer under it, and the SSH CAs.

A CA key is read from the store into memory and used through `cryptography`, the store's
own dependency: community.crypto's signing modules take the CA key as a file and run in a
target's process, and a product role never delegates to the controller
(doc/converge/index.md#no-delegation), so the key would have to cross a disk or a host.
"""

from __future__ import annotations

import datetime
import ipaddress
import json
import secrets
from pathlib import Path

from ansible_collections.fundament.core.plugins.modules.site_ca_sign import DOCUMENTATION
from ansible_collections.fundament.core.plugins.plugin_utils.secret_action import SecretAction
from ansible_collections.fundament.core.plugins.plugin_utils.secret_store import _site, site_dir
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

X509_REF = "site/ca/x509"
# The root of persons' VPN certificates; its certificate is public/site/ca/vpn.pub.
VPN_REF = "site/ca/vpn"
SSH_REF = "site/ca/ssh"
CA_PREFIX = "site/ca/"
# step-ca: the online signer's key and certificate, signed by the VPN CA; a mint slot, since
# only this process holds the root that signs it.
INTERMEDIATE_REF = "site/ca/intermediate"
_USAGE = {"server": ExtendedKeyUsageOID.SERVER_AUTH, "client": ExtendedKeyUsageOID.CLIENT_AUTH}
_TIME = "%Y-%m-%dT%H:%M:%SZ"
# A clock a little behind the controller's still accepts a fresh certificate.
_SKEW = datetime.timedelta(minutes=5)


class ActionModule(SecretAction):
    DOCUMENTATION = DOCUMENTATION
    # The CA key is in memory: a failure quoting it must never be shown.
    NO_LOG = True

    def act(self, store, args, task_vars):
        if (args.get("with_key") or args.get("handed_over")) and (
                problem := self.signer_refusal(task_vars)):
            return {"failed": True, "msg": f"site_ca_sign: {problem}"}
        now = datetime.datetime.now(datetime.UTC)
        if args.get("handed_over"):
            if args["kind"] != "intermediate" or args["with_key"]:
                return {"failed": True, "msg": "site_ca_sign: handed_over is a call of its own "
                                               "for kind intermediate, without with_key"}
            return _handed_over(store, now, self._task.check_mode)
        if args["kind"] == "intermediate":
            root = _vpn_root_certificate(_site(site_dir(task_vars)))
            return _intermediate(store, root, args, now, self._task.check_mode)
        if args["person"]:
            return self.person(store, args, task_vars, now)
        if args["member_of"] is not None or args.get("dest"):
            return {"failed": True, "msg": "site_ca_sign: member_of and dest go with person"}
        if args["kind"] == "crl":
            if args["person"] or args["names"] or args["csr"]:
                return {"failed": True, "msg": "site_ca_sign: kind crl takes revoked, days, "
                                               "renew_days, max_bytes and current alone"}
            store.derived(X509_REF)
            ca = store.get(X509_REF, "record")
            crl, changed = _crl(ca, args, now)
            return {"changed": changed, "crl": crl, "ca": ca["certificate"]}
        names = [str(n) for n in args["names"]]
        if not names:
            return {"failed": True, "msg": "site_ca_sign: names is empty"}
        if args["kind"] == "x509":
            store.derived(X509_REF)
            ca = store.get(X509_REF, "record")
            cert, changed = _x509(ca, args, names, now)
            return {"changed": changed, "certificate": cert, "ca": ca["certificate"]}
        ref = _ssh_ca(args)
        store.derived(ref)  # no slot: the caller's CA is not bound, refused here
        key = serialization.load_ssh_private_key(store.get(ref, "blob"), None)
        cert, changed = _ssh(key, args, names, now)
        line = key.public_key().public_bytes(serialization.Encoding.OpenSSH,
                                             serialization.PublicFormat.OpenSSH).decode()
        return {"changed": changed, "certificate": cert, "ca": line}

    def person(self, store, args, task_vars, now):
        """A person's VPN certificate under the VPN CA: only where the site has no online
        signer, only for a segment the model or the given answer of the memberships admits,
        with the identity of each such segment. Without an answer, off a local site, nothing
        is signed, whoever asks."""
        from fundament_model.ca import signer
        from fundament_model.vpn import vpn_identity

        if args["kind"] != "x509" or args["names"] or args["common_name"]:
            return {"failed": True, "msg": "site_ca_sign: person is for kind x509 and takes "
                                           "no names or common_name"}
        site = _site(site_dir(task_vars))
        if found := signer(site):
            return {"failed": True,
                    "msg": f"site_ca_sign: the online signer {found.service} issues the "
                           "persons' VPN certificates; the controller signs none. A request "
                           "in a file goes to the signer with `fundament person vpn-cert`"}
        member_of = args["member_of"]
        said = vpn_identity(site, args["person"],
                            None if member_of is None else [str(g) for g in member_of])
        if site.site_ca_cert is None:
            raise ValueError("public/site/ca/x509.pub is missing: the device verifies the "
                             "VPN server by it")
        store.derived(VPN_REF)
        ca = store.get(VPN_REF, "record")
        args = {**args, "common_name": said.login, "usage": ["client"]}
        cert, changed = _x509(ca, args, list(said.names), now)
        if args["dest"]:
            dest = Path(args["dest"])
            for path, pem in ((dest, cert), (dest.parent / "site-ca.pem", site.site_ca_cert)):
                changed = _publish(path, pem, self._task.check_mode) or changed
        return {"changed": changed, "certificate": cert, "ca": ca["certificate"],
                "server_ca": site.site_ca_cert, "segments": list(said.segments)}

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


def _publish(path: Path, pem: str, check_mode: bool) -> bool:
    """A certificate at a path of the controller's, whether it was written."""
    if path.exists() and path.read_text(encoding="ascii") == pem:
        return False
    if not check_mode:
        path.write_text(pem, encoding="ascii")
        path.chmod(0o644)
    return True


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


def _crl(ca: dict, args: dict, now) -> tuple[str, bool]:
    """The site CA's CRL of the revoked host certificates. The held one is kept while it is
    this CA's, names the same serials and has more than `renew_days` left, so a converge that
    changes nothing changes nothing."""
    from fundament_model.revocations import TIME

    ca_key = serialization.load_pem_private_key(ca["key"].encode("ascii"), None)
    ca_cert = x509.load_pem_x509_certificate(ca["certificate"].encode("ascii"))
    revoked = {str(row["serial"]): row["at"] for row in args["revoked"]}
    if args["current"].strip() and _crl_current(args["current"], ca_cert, set(revoked),
                                                args["renew_days"], now):
        return args["current"].strip() + "\n", False
    builder = (x509.CertificateRevocationListBuilder()
               .issuer_name(ca_cert.subject)
               .last_update(now - _SKEW)
               .next_update(now + datetime.timedelta(days=args["days"]))
               .add_extension(x509.CRLNumber(int(now.timestamp())), critical=False)
               .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                   ca_key.public_key()), critical=False))
    for serial, at in revoked.items():
        when = datetime.datetime.strptime(at, TIME)
        builder = builder.add_revoked_certificate(
            x509.RevokedCertificateBuilder().serial_number(int(serial))
            .revocation_date(when).build())
    crl = builder.sign(ca_key, hashes.SHA256())
    size = len(crl.public_bytes(serialization.Encoding.DER))
    if args.get("max_bytes") and size > args["max_bytes"]:
        raise ValueError(f"the list of {len(revoked)} revoked serials is {size} bytes of DER, "
                         f"over the {args['max_bytes']} its reader takes")
    return crl.public_bytes(serialization.Encoding.PEM).decode("ascii"), True


def _crl_current(text, ca_cert, serials: set[str], renew_days, now) -> bool:
    try:
        crl = x509.load_pem_x509_crl(text.strip().encode("ascii"))
    except (ValueError, TypeError):
        return False
    return (crl.is_signature_valid(ca_cert.public_key())
            and crl.issuer == ca_cert.subject
            and {str(r.serial_number) for r in crl} == serials
            and crl.next_update_utc is not None
            and crl.next_update_utc - now > datetime.timedelta(days=renew_days))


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


def _vpn_root_certificate(site):
    """The VPN CA's certificate from its committed public half: whether the signer's
    certificate still stands under it is asked without reading the root."""
    if site.site_ca_vpn is None:
        raise ValueError("public/site/ca/vpn.pub is missing: run the secret gate and commit "
                         "the public half")
    return x509.load_pem_x509_certificate(site.site_ca_vpn.encode("ascii"))


def _intermediate(store, root, args: dict, now, check_mode: bool) -> dict:
    """step-ca: the online signer's certificate, path length 0, signed by the VPN CA and kept
    in its own slot with its public half. Its key is made once and kept: a renewal re-signs
    it, so a CRL the signer issued still verifies against either certificate. Making the key
    and signing its certificate are two acts, and only the second reads the root."""
    store.derived(INTERMEDIATE_REF)  # no slot: no ca service, refused here
    held = store.get(INTERMEDIATE_REF, "record") if store.exists(INTERMEDIATE_REF) else None
    root_cn = root.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    cn = args["common_name"] or f"{root_cn[0].value if root_cn else 'VPN CA'} online"
    if held is not None:
        key = serialization.load_pem_private_key(held["key"].encode("ascii"), None)
        if _intermediate_current(held["certificate"], root, key, cn, args["renew_days"], now):
            return _held(held, root, args, changed=False)
    else:
        key = ec.generate_private_key(ec.SECP256R1())
    cert = _sign_intermediate(store, root, key.public_key(), cn, args["days"], now)
    # `made` is when the key was made and `handed` (`_handed_over`) when it first lay on the
    # signer's host: both outlive every renewal, and only the store, which holds the key, may
    # write them. A slot made before `made` has none and keeps none.
    kept = ({k: held[k] for k in ("made", "handed") if k in held} if held is not None
            else {"made": now.strftime(_TIME)})
    record = {"key": _pem_key(key), "certificate": _pem(cert), **kept}
    if not check_mode:
        store.put_minted(INTERMEDIATE_REF, json.dumps(record).encode(), replace=True,
                         half=record["certificate"].encode("ascii"))
    return _held(record, root, args, changed=True)


def _handed_over(store, now, check_mode: bool) -> dict:
    """The moment the signer's key first lies on the signer's host, written once into the
    slot beside `made`. The signer's host counts its journal whole where that starts within
    a few minutes of it: a key signs nothing before it is on the host. The role calls this
    after every task that can fail and right before it starts the unit, so a failed first
    run leaves no moment that a retry days later would be measured against. A key without
    `made` predates the record and cannot be told from one handed over long ago: it gets
    none, and the host answers for it as for any signer without."""
    store.derived(INTERMEDIATE_REF)
    handed = now.strftime(_TIME)
    if not store.exists(INTERMEDIATE_REF):
        if check_mode:  # the mint is not stored in a check run
            return {"changed": True, "handed": handed}
        raise ValueError(f"{INTERMEDIATE_REF}: no signer is minted; run "
                         "`fundament play identity.ca_intermediate`")
    held = store.get(INTERMEDIATE_REF, "record")
    if "made" not in held or "handed" in held:
        return {"changed": False, "handed": held.get("handed", "")}
    if not check_mode:
        store.put_minted(INTERMEDIATE_REF, json.dumps({**held, "handed": handed}).encode(),
                         replace=True, half=held["certificate"].encode("ascii"))
    return {"changed": True, "handed": handed}


def _sign_intermediate(store, root, public_key, cn: str, days: int, now):
    """The VPN CA's signature on the signer's public key: the one use of the root's key."""
    store.derived(VPN_REF)
    ca = store.get(VPN_REF, "record")
    if x509.load_pem_x509_certificate(ca["certificate"].encode("ascii")) != root:
        raise ValueError("public/site/ca/vpn.pub is not the certificate of the VPN CA the "
                         "store holds: commit the store's public half")
    if _path_length(root) == 0:
        raise ValueError("the VPN CA's path length is 0: it signs no intermediate")
    return (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
            .issuer_name(root.subject).public_key(public_key)
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - _SKEW)
            .not_valid_after(min(now + datetime.timedelta(days=days), root.not_valid_after_utc))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.KeyUsage(
                digital_signature=True, key_cert_sign=True, crl_sign=True,
                content_commitment=False, key_encipherment=False, data_encipherment=False,
                key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key),
                           critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                root.public_key()), critical=False)
            .sign(serialization.load_pem_private_key(ca["key"].encode("ascii"), None),
                  hashes.SHA256()))


def _held(record: dict, root, args: dict, *, changed: bool) -> dict:
    out = {"changed": changed, "certificate": record["certificate"], "ca": _pem(root)}
    if args["with_key"]:
        out["key"] = record["key"]
        out["handed"] = record.get("handed", "")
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
