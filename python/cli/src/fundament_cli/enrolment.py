"""The site bundle, the one-time code with its tag, the enrolment request and the VPN
certificate's document, as the approval tools' formats define them (their
`doc/approval-formats.md`, sections 2 and 10 to 12 and 14): bytes in, bytes out, no site, no
store. A clock only where a certificate's validity is judged, and then it is given.

A request comes from outside. `read_envelope` takes it apart without reading the document in it,
`tagged` checks the tag over the document's bytes, and only a document whose tag verified is read
(`read_document`) and its signature verified (`verify`). A refusal names the member and the rule,
never a value of the file.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtensionOID, NameOID

from fundament_model._check import DOTTED, LOGIN, OFFSITE_LOGIN, SITE_NAME
from fundament_model.approvals import RELEASE_TAG
from fundament_model.entities import APPROVAL_KEY_TYPES, APPROVAL_PURPOSES
from fundament_secrets.generators import ssh_line, ssh_public_key

# What a tag is over: a tag of one kind never verifies as the other.
BUNDLE = b"pledge-setup-v1@procession"
REQUEST = b"enrolment-v1@procession"
NAMESPACE = "enrolment-v1@procession"
MAX_DOC = 4 * 1024
MAX_FILE = 16 * 1024
MAX_REQUEST = 1024  # the signing request in DER
CODE_BYTES = 10
CODE = re.compile(r"[A-Z2-7]{4}(-[A-Z2-7]{4}){3}")
TIME = "%Y-%m-%dT%H:%M:%SZ"
_UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_HASH = re.compile(r"sha256:[0-9a-f]{64}")
_SIGNER = re.compile(rf"https://{DOTTED.pattern}(:[1-9][0-9]{{0,4}})?")
_SEGMENT = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")
_ADDRESS = re.compile(rf"{DOTTED.pattern}:[1-9][0-9]{{0,4}}")
_PEM = re.compile(r"-----BEGIN CERTIFICATE-----\n([A-Za-z0-9+/=]+\n)+"
                  r"-----END CERTIFICATE-----\n")
_TIME = re.compile(r"[0-9]{4}(-[0-9]{2}){2}T[0-9]{2}(:[0-9]{2}){2}Z")
_VERIFY_SEC = 30


class Invalid(Exception):
    """Why a request is refused, or a bundle is not written: the member and the rule, never a
    value."""


# -- the code ----------------------------------------------------------------------------------


def new_code() -> str:
    """A one-time code of 80 random bits, as it is shown: four groups of four."""
    text = base64.b32encode(secrets.token_bytes(CODE_BYTES)).decode()
    return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


def tag(kind: bytes, code: str, doc: bytes) -> bytes:
    key = base64.b32decode(code.replace("-", ""))
    return hmac.digest(key, kind + b"\0" + doc, "sha256")


def document_hash(doc: bytes) -> str:
    return f"sha256:{hashlib.sha256(doc).hexdigest()}"


# -- the members of a document -----------------------------------------------------------------


@dataclass(frozen=True)
class Member:
    name: str
    kind: Callable[[Any, str], Any]  # (value, name) -> the value, or Invalid
    required: bool = True


def _take(data: Any, what: str, members: tuple[Member, ...], prefix: str = "") -> dict[str, Any]:
    """The members by name, in the table's order, each as its kind reads it; one that is missing
    or that the table does not have is refused."""
    needed = {m.name for m in members if m.required}
    if not isinstance(data, dict) or not needed <= set(data) <= {m.name for m in members}:
        raise Invalid(f"{what} is not one JSON object with the members "
                      f"{', '.join(m.name for m in members)} and no other")
    return {m.name: m.kind(data[m.name], prefix + m.name) for m in members if m.name in data}


def _is(expected: Any) -> Callable[[Any, str], Any]:
    def kind(value: Any, name: str) -> Any:
        if type(value) is not type(expected) or value != expected:
            raise Invalid(f"the member {name} is not {expected}")
        return value
    return kind


def _matches(pattern: re.Pattern[str], rule: str) -> Callable[[Any, str], str]:
    def kind(value: Any, name: str) -> str:
        if not isinstance(value, str) or not pattern.fullmatch(value):
            raise Invalid(f"the member {name} is not {rule}")
        return value
    return kind


def _object(*members: Member) -> Callable[[Any, str], dict[str, Any]]:
    return lambda value, name: _take(value, f"the member {name}", members, f"{name}.")


def _base64(value: Any, name: str) -> str:
    """Padded standard base64, the one spelling of its bytes."""
    try:
        spelled = base64.b64encode(base64.b64decode(value, validate=True)).decode()
    except (TypeError, ValueError):
        spelled = None
    if spelled is None or spelled != value:
        raise Invalid(f"the member {name} is not padded standard base64")
    return spelled


def _time(value: Any, name: str) -> str:
    rule = "a UTC time to the second"
    text = _matches(_TIME, rule)(value, name)
    try:
        datetime.strptime(text, TIME)
    except ValueError:
        raise Invalid(f"the member {name} is not {rule}") from None
    return text


def _key(value: Any, name: str) -> str:
    key = ssh_public_key(value) if isinstance(value, str) else None
    if key is None or ssh_line(key) != value or value.split()[0] not in APPROVAL_KEY_TYPES:
        raise Invalid(f"the member {name} is not a key line `<type> <base64>` of "
                      f"{' or '.join(APPROVAL_KEY_TYPES)}")
    return value


def _keys(value: Any, name: str) -> dict[str, str]:
    keys = _object(*(Member(purpose, _key) for purpose in APPROVAL_PURPOSES))(value, name)
    if len(set(keys.values())) != len(keys):
        raise Invalid(f"the member {name} is not four different keys")
    return keys


def _backup_key(value: Any, name: str) -> str:
    """The bound key a Mac's backup logs in with: a Mac's key hardware makes P-256 only."""
    kind = "ecdsa-sha2-nistp256"
    key = ssh_public_key(value) if isinstance(value, str) else None
    if key is None or ssh_line(key) != value or value.split()[0] != kind:
        raise Invalid(f"the member {name} is not a key line `{kind} <base64>`")
    return value


def _number(low: int, high: int) -> Callable[[Any, str], int]:
    def kind(value: Any, name: str) -> int:
        if type(value) is not int or not low <= value <= high:
            raise Invalid(f"the member {name} is not a whole number from {low} to {high}")
        return value
    return kind


_REPO_PATH = re.compile(r"(?!\.{1,2}(/|$))[A-Za-z0-9._-]+(/(?!\.{1,2}(/|$))[A-Za-z0-9._-]+)*")
_HASHED = _matches(_HASH, "a digest, sha256:<64 hex digits>")
_WHOSE = (Member("site", _matches(SITE_NAME, "a site's name")),
          Member("person", _matches(LOGIN, "a person's name")),
          Member("invite", _matches(_UUID4, "a version 4 UUID")))
BUNDLE_MEMBERS = (
    Member("v", _is(1)), Member("type", _is("pledge-setup")), *_WHOSE,
    Member("expires", _time),
    Member("broker", _object(
        Member("address", _matches(_ADDRESS, "host:port")),
        Member("server_name", _matches(DOTTED, "a DNS name")))),
    Member("tls_root", _matches(_PEM, "exactly one PEM certificate")),
    Member("approvals_ca", _key), Member("ssh_ca", _key),
    Member("release", _object(
        Member("tag", _matches(RELEASE_TAG, "a release's tag")), Member("sha256", _HASHED))),
    Member("vpn", _object(
        Member("server", _matches(DOTTED, "a DNS name")),
        Member("remote_id", _matches(DOTTED, "a DNS name")),
        Member("client_ca", _matches(_PEM, "exactly one PEM certificate")),
        Member("domain", _matches(DOTTED, "a DNS name")),
        Member("signer", _matches(_SIGNER, "https://<DNS name>[:<port>], no path")),
        Member("key_exchange", _matches(re.compile("hybrid|classical"), "hybrid or classical"),
               required=False)),
        required=False),
    Member("backup", _object(
        Member("host", _matches(DOTTED, "a DNS name")),
        Member("port", _number(1, 65535)),
        Member("user", _matches(OFFSITE_LOGIN, "a plain word")),
        Member("path", _matches(_REPO_PATH, "a relative path of `/`-separated segments")),
        Member("host_key", _key),
        Member("fresh_within_hours", _number(1, 8760)),
        Member("stale_after_hours", _number(1, 8760))), required=False))
REQUEST_MEMBERS = (
    Member("v", _is(1)), Member("type", _is("enrolment")), *_WHOSE,
    Member("bundle", _HASHED), Member("at", _time), Member("keys", _keys),
    Member("vpn_request", _base64, required=False),
    Member("backup_key", _backup_key, required=False))
ENVELOPE_MEMBERS = (Member("doc", _base64), Member("doc_sig", _base64), Member("mac", _base64))


# -- the bundle --------------------------------------------------------------------------------


def _line(value: dict[str, Any]) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()


def bundle_document(said: dict[str, Any]) -> bytes:
    """The bundle's document of the members `said` gives by name, in the formats' order."""
    doc = _take({"v": 1, "type": "pledge-setup", **said}, "the bundle", BUNDLE_MEMBERS)
    if "backup" in doc:
        _target_is_no_anchor(doc)
        if doc["backup"]["stale_after_hours"] <= doc["backup"]["fresh_within_hours"]:
            raise Invalid("the member backup.stale_after_hours is not above "
                          "backup.fresh_within_hours")
    return _line(doc)


def _target_is_no_anchor(doc: dict[str, Any]) -> None:
    """The provider's host key vouches for one server and certifies nothing: it is none of the
    bundle's anchors' keys (the TLS root's and the VPN CA's by their certificates)."""
    held = {"approvals_ca": doc["approvals_ca"], "ssh_ca": doc["ssh_ca"]}
    for name, pem in (("tls_root", doc["tls_root"]),
                      ("vpn.client_ca", doc.get("vpn", {}).get("client_ca"))):
        if pem is not None:
            try:
                held[name] = ssh_line(x509.load_pem_x509_certificate(pem.encode()).public_key())
            except (ValueError, UnsupportedAlgorithm):
                pass  # a key no SSH line holds cannot be the host's
    same = [name for name, line in held.items()
            if line.split()[:2] == doc["backup"]["host_key"].split()[:2]]
    if same:
        raise Invalid(f"the member backup.host_key is the key of {', '.join(same)}")


def bundle_file(doc: bytes, code: str) -> bytes:
    return _line({"doc": base64.b64encode(doc).decode(),
                  "mac": base64.b64encode(tag(BUNDLE, code, doc)).decode()}) + b"\n"


# -- the request -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Envelope:
    doc: bytes
    signature: bytes
    mac: bytes


@dataclass(frozen=True)
class Enrolment:
    site: str
    person: str
    invite: str
    bundle: str
    keys: dict[str, str]  # purpose -> key line
    vpn_request: x509.CertificateSigningRequest | None = None
    backup_key: str | None = None  # the bound key's line, of a bundle with `backup`


def _read(raw: bytes, limit: int, what: str, members: tuple[Member, ...]) -> dict[str, Any]:
    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out = dict(pairs)
        if len(out) != len(pairs):
            raise Invalid(f"{what} has a member twice")
        return out

    if len(raw) > limit:
        raise Invalid(f"{what} is more than {limit} bytes")
    if b"\n" in raw or b"\r" in raw:
        raise Invalid(f"{what} is not one line")
    try:
        # Decoded here: json.loads guesses UTF-16 and UTF-32 from bytes.
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=once)
    except (ValueError, RecursionError):
        raise Invalid(f"{what} is not JSON in UTF-8") from None
    return _take(data, what, members)


def read_envelope(raw: bytes) -> Envelope:
    said = _read(raw.removesuffix(b"\n"), MAX_FILE, "the file", ENVELOPE_MEMBERS)
    parts = {name: base64.b64decode(text) for name, text in said.items()}
    return Envelope(doc=parts["doc"], signature=parts["doc_sig"], mac=parts["mac"])


def tagged(envelope: Envelope, code: str) -> bool:
    """Whether the request's tag is one made with this code, compared in constant time."""
    return hmac.compare_digest(tag(REQUEST, code, envelope.doc), envelope.mac)


def read_document(doc: bytes) -> Enrolment:
    """The request's document, whose tag verified."""
    said = _read(doc, MAX_DOC, "the document", REQUEST_MEMBERS)
    request = vpn_request(base64.b64decode(said["vpn_request"]), said["person"],
                          said["keys"].values()) if "vpn_request" in said else None
    backup = said.get("backup_key")
    if backup in said["keys"].values():
        raise Invalid("the member backup_key is one of the four keys")
    if backup and request and ssh_line(request.public_key()) == backup:
        raise Invalid("the member backup_key is the key of vpn_request")
    return Enrolment(site=said["site"], person=said["person"], invite=said["invite"],
                     bundle=said["bundle"], keys=said["keys"], vpn_request=request,
                     backup_key=backup)


def vpn_request(der: bytes, person: str, keys: Any,
                what: str = "the member vpn_request") -> x509.CertificateSigningRequest:
    """The signing request for the person's VPN key, in the one form the formats allow: ECDSA
    P-256 uncompressed and none of the four keys, a subject of one common name that is the
    person's, no attribute and so no requested extension, signed by its own key with SHA-256.
    Whoever has it signed takes the public key from it and nothing else. `what` names where it
    came from in a refusal."""
    if len(der) > MAX_REQUEST:
        raise Invalid(f"{what} is more than {MAX_REQUEST} bytes")
    try:
        csr = x509.load_der_x509_csr(der)
        key = csr.public_key()
    except ValueError:
        raise Invalid(f"{what} is not a PKCS#10 request in DER") from None
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name != "secp256r1":
        raise Invalid(f"{what}: the key is not ECDSA P-256")
    spki = key.public_bytes(serialization.Encoding.DER,
                            serialization.PublicFormat.SubjectPublicKeyInfo)
    if spki not in csr.tbs_certrequest_bytes:
        raise Invalid(f"{what}: the key's point is not uncompressed")
    if ssh_line(key) in set(keys):
        raise Invalid(f"{what}: the key is one of the four keys")
    if (csr.subject.public_bytes() != x509.Name(
            [x509.NameAttribute(NameOID.COMMON_NAME, person)]).public_bytes()):
        raise Invalid(f"{what}: the subject is not one common name, a UTF8String that is the "
                      "person's")
    if (len(csr.attributes) or csr.signature_algorithm_oid
            != x509.SignatureAlgorithmOID.ECDSA_WITH_SHA256):
        raise Invalid(f"{what}: it has an attribute or is not signed with ecdsa-with-SHA256")
    if not csr.is_signature_valid:
        raise Invalid(f"{what}: it is not signed by its own key")
    return csr


def verify(request: Enrolment, envelope: Envelope) -> None:
    """The document's signature by the connection key in it. The line is plain, so ssh-keygen
    refuses a signature that carries a certificate."""
    tool = shutil.which("ssh-keygen")
    if tool is None:
        raise Invalid("the signature cannot be checked: ssh-keygen is not on PATH")
    with tempfile.TemporaryDirectory(prefix="fundament-enrol-") as tmp:
        allowed, signature = Path(tmp, "allowed"), Path(tmp, "doc.sig")
        allowed.write_text(f'{request.person} namespaces="{NAMESPACE}" '
                           f'{request.keys["connection"]}\n', encoding="ascii")
        signature.write_bytes(envelope.signature)
        try:
            done = subprocess.run(
                [tool, "-Y", "verify", "-f", str(allowed), "-I", request.person, "-n", NAMESPACE,
                 "-s", str(signature)], input=envelope.doc, capture_output=True, check=False,
                timeout=_VERIFY_SEC, env={"PATH": os.environ.get("PATH", ""), "LC_ALL": "C"})
        except (OSError, subprocess.TimeoutExpired):
            raise Invalid("the signature cannot be checked: ssh-keygen did not run") from None
    if done.returncode != 0:
        raise Invalid("the signature does not verify under the connection key")


# -- the VPN certificate's document ------------------------------------------------------------

_HASHES = (hashes.SHA256, hashes.SHA384)


def _pem(cert: x509.Certificate) -> str:
    return cert.public_bytes(serialization.Encoding.PEM).decode("ascii")


def _ca(cert: x509.Certificate) -> bool:
    try:
        return cert.extensions.get_extension_for_oid(ExtensionOID.BASIC_CONSTRAINTS).value.ca
    except x509.ExtensionNotFound:
        return False


def _signed_by(cert: x509.Certificate, issuer: x509.Certificate, what: str) -> None:
    """An ECDSA signature on P-256 or P-384 with SHA-256 or SHA-384 by the issuer's key, as the
    approval tools verify one and no other."""
    key = issuer.public_key()
    if not isinstance(key, ec.EllipticCurvePublicKey) or key.curve.name not in (
            "secp256r1", "secp384r1") or not isinstance(cert.signature_hash_algorithm, _HASHES):
        raise Invalid(f"{what}: not ECDSA on P-256 or P-384 with SHA-256 or SHA-384")
    try:
        cert.verify_directly_issued_by(issuer)
    except (InvalidSignature, ValueError, TypeError):
        raise Invalid(f"{what}: not signed by the certificate above it") from None


def vpn_chain(chain: list[str], root_pem: str, request: x509.CertificateSigningRequest,
              person: str, domain: str, names: list[str], now: datetime) -> list[str]:
    """What a person's machine checks of a certificate it is given, checked before the file is
    written: the signer's intermediate (a CA, valid, signed by the VPN CA's root), the person's
    certificate (no CA, valid, signed by the intermediate, over the request's key) and its
    identities, exactly `names`, each `<person>@<segment>.<domain>`. Returns the two as the
    document holds them."""
    try:
        certs = [x509.load_pem_x509_certificate(pem.encode("ascii")) for pem in chain]
        root = x509.load_pem_x509_certificate(root_pem.encode("ascii"))
    except ValueError:
        raise Invalid("the signer's answer is not two PEM certificates") from None
    if len(certs) != 2:
        raise Invalid("the signer's answer is not the person's certificate and the signer's "
                      "intermediate")
    leaf, intermediate = certs
    for cert, what in ((leaf, "the person's certificate"), (intermediate, "the intermediate")):
        if not cert.not_valid_before_utc <= now < cert.not_valid_after_utc:
            raise Invalid(f"{what} is not valid now")
    if intermediate.fingerprint(hashes.SHA256()) == root.fingerprint(hashes.SHA256()):
        raise Invalid("the root signed the person's certificate itself: a chain of three, with "
                      "the signer's intermediate between")
    if not _ca(intermediate) or _ca(leaf):
        raise Invalid("the intermediate is no CA's, or the person's certificate says it is one")
    _signed_by(intermediate, root, "the intermediate")
    _signed_by(leaf, intermediate, "the person's certificate")
    spki = serialization.PublicFormat.SubjectPublicKeyInfo
    if (leaf.public_key().public_bytes(serialization.Encoding.DER, spki)
            != request.public_key().public_bytes(serialization.Encoding.DER, spki)):
        raise Invalid("the person's certificate is over another key than the request's")
    try:
        found = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName
                                                        ).value.get_values_for_type(x509.RFC822Name)
    except x509.ExtensionNotFound:
        raise Invalid("the person's certificate names no identity: the signer issued it "
                      "without the model's names") from None
    under = [n for n in found if (n.rpartition("@")[2] == domain
                                  or n.rpartition("@")[2].endswith(f".{domain}"))]
    if sorted(under) != sorted(names) or len(set(under)) != len(under):
        raise Invalid("the identities of the person's certificate are not the ones the model "
                      "names for the person")
    for name in under:
        login, _, rest = name.partition("@")
        segment = rest.removesuffix(f".{domain}")
        if login != person or not _SEGMENT.fullmatch(segment) or name != name.lower():
            raise Invalid("an identity of the person's certificate is not "
                          "<person>@<segment>.<vpn.domain>, lower case")
    return [_pem(leaf), _pem(intermediate)]


def vpn_file(site: str, person: str, chain: list[str]) -> bytes:
    """The document `<person>-<site>.vpn`, one line: no envelope, no tag, no signature (the
    formats' section 14)."""
    for pem in chain:
        _matches(_PEM, "exactly one PEM certificate")(pem, "chain")
    line = _line({"v": 1, "type": "vpn-certificate", "site": site, "person": person,
                  "chain": chain}) + b"\n"
    if len(line) > MAX_FILE:
        raise Invalid(f"the VPN certificate's document is more than {MAX_FILE} bytes")
    return line
