"""Generators: the only way a value is created inside the store (decisions 14, 34).

A generator returns the secret bytes, which the store writes and drops, and a `Public`
that is all the caller ever sees. Registered in the entry-point group
`fundament.secrets.generators`; the built-ins register the same way, so a domain package
adds its own without patching this one.
"""

from __future__ import annotations

import base64
import datetime
import functools
import json
import secrets
import string
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import EntryPoint, entry_points
from typing import Any, ClassVar

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, padding, rsa, x25519
from cryptography.hazmat.primitives.serialization import SSHPublicKeyTypes
from cryptography.x509.oid import NameOID

from .errors import GeneratorError

GROUP = "fundament.secrets.generators"


@dataclass(frozen=True)
class Public:
    """What a generator declares public: fields for the caller, the half a consumer installs."""

    fields: Mapping[str, str] = field(default_factory=dict)
    public_half: bytes | None = None


class Generator:
    """A named generator; `params` maps a parameter to (type, default, choices or None)."""

    name: ClassVar[str]
    kind: ClassVar[str]
    # True for a key pair: its public half is a site file `check` expects beside the ref.
    pair: ClassVar[bool] = False
    params: ClassVar[dict[str, tuple[type, Any, tuple | None]]] = {}

    def public_of(self, value: bytes, params: Mapping[str, Any] | None = None) -> Public:
        """The public part of a stored value: what `generate` returns beside it, derived
        from the value alone, so an imported value gets the public file a generated one
        does. A pair overrides it; GeneratorError when the value is not of its kind."""
        return Public()

    def same_public(self, a: bytes, b: bytes) -> bool:
        """Whether two public halves are the same key; bytewise unless the format carries
        parts that are not the key."""
        return a == b

    def stored(self, value: bytes) -> bytes:
        """An imported value in the form the store keeps; the value itself by default."""
        return value

    def check(self, given: Mapping[str, Any] | None) -> dict[str, Any]:
        """The parameters with defaults filled in; strings coerced (they come from a CLI)."""
        given = dict(given or {})
        unknown = sorted(set(given) - set(self.params))
        if unknown:
            takes = ", ".join(self.params) or "none"
            raise GeneratorError(f"generator {self.name}: unknown parameter(s) "
                                 f"{', '.join(unknown)} (takes: {takes})")
        out: dict[str, Any] = {}
        for key, (kind, default, choices) in self.params.items():
            value = given.get(key, default)
            if kind is int and isinstance(value, str) and value.isdigit():
                value = int(value)
            if not isinstance(value, kind) or isinstance(value, bool):
                raise GeneratorError(f"generator {self.name}: {key} is not a {kind.__name__}")
            if choices is not None and value not in choices:
                raise GeneratorError(f"generator {self.name}: {key} {value!r} is not one of "
                                     f"{', '.join(map(str, choices))}")
            out[key] = value
        return out

    def generate(self, params: Mapping[str, Any] | None = None) -> tuple[bytes, Public]:
        raise NotImplementedError


@functools.cache
def _registered() -> dict[str, EntryPoint]:
    """The installed generators by name, found once: a scan of every installed distribution's
    metadata costs about 5 ms and a model load asks for each of its slots."""
    found: dict[str, EntryPoint] = {}
    for ep in entry_points(group=GROUP):
        found.setdefault(ep.name, ep)
    return found


def generator(name: Any) -> Generator:
    """The registered generator `name`, instantiated."""
    found = _registered().get(name)
    if found is None:
        known = sorted(_registered())
        raise GeneratorError(f"generator {name!r} is not registered "
                             f"(known: {', '.join(known) or 'none'})")
    return found.load()()


def _bounded(gen: str, key: str, value: int, low: int, high: int) -> None:
    if not low <= value <= high:
        raise GeneratorError(f"generator {gen}: {key} {value} is outside {low}..{high}")


class Password(Generator):
    name = "password"
    kind = "text"
    params = {"length": (int, 24, None), "alphabet": (str, "alnum", ("alnum", "hex", "grouped"))}
    # Grouped passwords are read and typed by people: no 0/o, 1/l/i lookalikes.
    _GROUPED = "abcdefghjkmnpqrstuvwxyz23456789"
    _GROUP = 4

    def generate(self, params=None):
        p = self.check(params)
        _bounded(self.name, "length", p["length"], 12, 256)
        if p["alphabet"] == "grouped":
            chars = [secrets.choice(self._GROUPED) for _ in range(p["length"])]
            value = "-".join("".join(chars[i:i + self._GROUP])
                             for i in range(0, len(chars), self._GROUP))
        else:
            alphabet = (string.ascii_letters + string.digits if p["alphabet"] == "alnum"
                        else "0123456789abcdef")
            value = "".join(secrets.choice(alphabet) for _ in range(p["length"]))
        return value.encode(), Public({"length": str(p["length"]), "alphabet": p["alphabet"]})


class Token(Generator):
    name = "token"
    kind = "text"
    params = {"bytes": (int, 32, None), "encoding": (str, "base64url", ("base64url", "hex"))}

    def generate(self, params=None):
        p = self.check(params)
        _bounded(self.name, "bytes", p["bytes"], 16, 512)
        raw = secrets.token_bytes(p["bytes"])
        value = (raw.hex() if p["encoding"] == "hex"
                 else base64.urlsafe_b64encode(raw).rstrip(b"=").decode())
        return value.encode(), Public({"bytes": str(p["bytes"]), "encoding": p["encoding"]})


class WireGuard(Generator):
    name = "wireguard"
    kind = "text"
    pair = True

    def generate(self, params=None):
        self.check(params)
        private = x25519.X25519PrivateKey.generate().private_bytes_raw()
        secret = base64.b64encode(private)
        return secret, self.public_of(secret)

    def public_of(self, value, params=None):
        # As `wg` reads it: canonical base64, trailing whitespace only.
        try:
            private = base64.b64decode(value.rstrip(), validate=True)
        except ValueError:
            private = b""
        if len(private) != 32 or base64.b64encode(private) != value.rstrip():
            raise GeneratorError(f"generator {self.name}: not a base64 WireGuard private key")
        key = x25519.X25519PrivateKey.from_private_bytes(private)
        half = base64.b64encode(key.public_key().public_bytes_raw())
        return Public({"public_key": half.decode()}, half)


def ssh_public_key(line: str) -> SSHPublicKeyTypes | None:
    """The key of a public key line, with or without a leading host field; None when no
    two adjacent words of it load as one, or when they load as a key of another type than
    the line names (cryptography reads a certificate as its key, an sk key as a plain one)."""
    fields = line.split()
    for i in range(len(fields) - 1):
        try:
            key = serialization.load_ssh_public_key(f"{fields[i]} {fields[i + 1]}".encode())
        except (ValueError, UnsupportedAlgorithm):
            continue
        return key if ssh_line(key).split()[0] == fields[i] else None
    return None


def ssh_line(key: SSHPublicKeyTypes) -> str:
    """`<type> <base64>` of a public key, as authorized_keys and known_hosts carry it."""
    return key.public_bytes(serialization.Encoding.OpenSSH,
                            serialization.PublicFormat.OpenSSH).decode()


def ssh_fingerprint(key: SSHPublicKeyTypes) -> str:
    """The SHA256 fingerprint as `ssh-keygen -l` prints it."""
    digest = serialization.ssh_key_fingerprint(key, hashes.SHA256())
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


# Signed with the private key and verified with the public half: the pair check.
_PROBE = b"fundament ssh-key pair check"
_MAGIC = b"openssh-key-v1\0"


_BEGIN = "-----BEGIN OPENSSH PRIVATE KEY-----"
_END = "-----END OPENSSH PRIVATE KEY-----"


def _body(value: bytes) -> bytes:
    """The decoded body of a value that is one armoured block and nothing else:
    cryptography finds a block anywhere and decodes it leniently, so text around it or
    junk in it would be stored as the secret."""
    try:
        lines = value.decode("ascii").strip().split("\n")  # a CR line OpenSSH refuses
    except UnicodeDecodeError:
        lines = []
    if (len(lines) < 3 or lines[0] != _BEGIN or lines[-1] != _END
            or _BEGIN in lines[1:] or _END in lines[:-1]):
        raise ValueError("not exactly one OpenSSH private key block and nothing else")
    try:
        return base64.b64decode("".join(lines[1:-1]), validate=True)
    except ValueError:
        raise ValueError("the key block is not base64") from None


def _embedded(body: bytes) -> SSHPublicKeyTypes:
    """The public key an openssh-key-v1 body carries in its header, the one `ssh-keygen -y`
    prints and OpenSSH signs as: cryptography builds the key from the private section and
    never compares an ed25519 seed with it. Called after cryptography read the file."""
    at = len(_MAGIC)
    for _ in range(3):  # cipher, kdf, kdf options
        at += 4 + int.from_bytes(body[at:at + 4], "big")
    at += 4  # the key count, one
    blob = body[at + 4:at + 4 + int.from_bytes(body[at:at + 4], "big")]
    kind = blob[4:4 + int.from_bytes(blob[:4], "big")]
    return serialization.load_ssh_public_key(kind + b" " + base64.b64encode(blob))


def _verify(private, public) -> None:
    if isinstance(private, rsa.RSAPrivateKey):
        signature = private.sign(_PROBE, padding.PKCS1v15(), hashes.SHA256())
        public.verify(signature, _PROBE, padding.PKCS1v15(), hashes.SHA256())
    else:
        public.verify(private.sign(_PROBE), _PROBE)


class SshKey(Generator):
    name = "ssh-key"
    kind = "blob"
    pair = True
    # rsa for an appliance that accepts nothing else; ed25519 everywhere it can.
    params = {"type": (str, "ed25519", ("ed25519", "rsa")), "bits": (int, 3072, None),
              "comment": (str, "", None)}
    # OpenSSH's choice and the only exponent every consumer takes.
    RSA_E = 65537

    def check(self, given):
        if (given or {}).get("type", "ed25519") == "ed25519" and "bits" in (given or {}):
            raise GeneratorError(f"generator {self.name}: bits is for type rsa only")
        p = super().check(given)
        if p["type"] == "rsa":
            _bounded(self.name, "bits", p["bits"], 2048, 16384)
            if p["bits"] % 8:
                raise GeneratorError(f"generator {self.name}: bits is a multiple of 8")
        if any(c in p["comment"] for c in "\r\n\0"):
            raise GeneratorError(f"generator {self.name}: comment is one line")
        return p

    def generate(self, params=None):
        p = self.check(params)
        key = (rsa.generate_private_key(self.RSA_E, p["bits"]) if p["type"] == "rsa"
               else ed25519.Ed25519PrivateKey.generate())
        private = key.private_bytes(serialization.Encoding.PEM,
                                    serialization.PrivateFormat.OpenSSH,
                                    serialization.NoEncryption())
        return private, self.public_of(private, params)

    def stored(self, value):
        # ssh-keygen -y refuses a file without its final newline or with blank lines first.
        return value.strip() + b"\n"

    def same_public(self, a, b):
        """Equal bytes, or the same key type and blob: the comment and trailing whitespace
        are the site's."""
        if a == b:
            return True
        keys = [ssh_public_key(half.decode("utf-8", "replace")) for half in (a, b)]
        return None not in keys and ssh_line(keys[0]) == ssh_line(keys[1])

    def public_of(self, value, params=None):
        """The public line of an unencrypted OpenSSH private key with the comment the slot
        declares (as `generate` writes it). The pair is checked: the key derived from the
        private section must be the public key the file carries, and a signature of the
        private key must verify with that one. A slot's public half already in place is
        the store's to compare. Refused: anything but one armoured block, a
        passphrase-protected key, a key of another type than the slot's, an rsa key below
        2048 bits or with another exponent than RSA_E."""
        p = self.check(params)
        try:
            body = _body(value)
            key = serialization.load_ssh_private_key(value, None)
        except TypeError:
            raise GeneratorError(f"generator {self.name}: passphrase-protected; import the "
                                 "key without a passphrase") from None
        except (ValueError, UnsupportedAlgorithm) as exc:
            raise GeneratorError(f"generator {self.name}: {exc}") from None
        if not isinstance(key, ed25519.Ed25519PrivateKey | rsa.RSAPrivateKey):
            raise GeneratorError(f"generator {self.name}: the key is neither ssh-ed25519 "
                                 "nor ssh-rsa")
        found = "rsa" if isinstance(key, rsa.RSAPrivateKey) else "ed25519"
        if found != p["type"]:
            raise GeneratorError(f"generator {self.name}: the slot takes type "
                                 f"{p['type']}, the key is {found}")
        if found == "rsa" and (key.key_size < 2048
                               or key.public_key().public_numbers().e != self.RSA_E):
            raise GeneratorError(f"generator {self.name}: an rsa key has at least 2048 "
                                 f"bits and exponent {self.RSA_E}")
        derived = ssh_line(key.public_key())
        try:
            half = _embedded(body)
        except (ValueError, UnsupportedAlgorithm) as exc:
            raise GeneratorError(f"generator {self.name}: {exc}") from None
        if ssh_line(half) != derived:
            raise GeneratorError(f"generator {self.name}: the private key does not match "
                                 "the public key the file carries")
        try:
            _verify(key, half)
        except (InvalidSignature, TypeError):
            raise GeneratorError(f"generator {self.name}: a signature of the private key "
                                 "does not verify with the public key the file carries"
                                 ) from None
        fields = {"type": "ed25519"} if found == "ed25519" else {
            "type": "rsa", "bits": str(key.key_size)}
        line = derived + (f" {p['comment']}" if p["comment"] else "")
        return Public({**fields, "public_key": line,
                       "fingerprint": ssh_fingerprint(key.public_key())}, line.encode())


class X509Ca(Generator):
    """A certificate authority: an EC P-256 key and its self-signed certificate, one record
    (`key`, `certificate`, PEM). The certificate is the public half, the file a consumer
    trusts. P-256, not ed25519: the IPsec peers and the TLS stacks that verify the
    certificates it signs take ECDSA everywhere, ed25519 not."""

    name = "x509-ca"
    kind = "record"
    pair = True
    params = {"name": (str, "fundament site CA", None), "days": (int, 3650, None)}

    def check(self, given):
        p = super().check(given)
        _bounded(self.name, "days", p["days"], 365, 36500)
        if not p["name"] or any(c in p["name"] for c in "\r\n\0"):
            raise GeneratorError(f"generator {self.name}: name is one non-empty line")
        return p

    def generate(self, params=None):
        p = self.check(params)
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, p["name"])])
        now = datetime.datetime.now(datetime.UTC)
        ski = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
        cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(minutes=5))
                .not_valid_after(now + datetime.timedelta(days=p["days"]))
                # step-ca: one intermediate below the root, none below that.
                .add_extension(x509.BasicConstraints(ca=True, path_length=1), critical=True)
                .add_extension(x509.KeyUsage(
                    digital_signature=True, key_cert_sign=True, crl_sign=True,
                    content_commitment=False, key_encipherment=False, data_encipherment=False,
                    key_agreement=False, encipher_only=False, decipher_only=False),
                    critical=True)
                .add_extension(ski, critical=False)
                .sign(key, hashes.SHA256()))
        record = {
            "key": key.private_bytes(serialization.Encoding.PEM,
                                     serialization.PrivateFormat.PKCS8,
                                     serialization.NoEncryption()).decode("ascii"),
            "certificate": cert.public_bytes(serialization.Encoding.PEM).decode("ascii")}
        value = json.dumps(record, sort_keys=True, ensure_ascii=False).encode()
        return value, self.public_of(value, params)

    def public_of(self, value, params=None):
        """The CA certificate of a record holding a CA's key and certificate. The pair is
        checked: the certificate is a CA's and carries the key's public half."""
        self.check(params)
        try:
            record = json.loads(value)
        except ValueError:
            record = None
        if not isinstance(record, dict) or set(record) != {"key", "certificate"}:
            raise GeneratorError(f"generator {self.name}: a JSON record of key and "
                                 "certificate, nothing else")
        try:
            key = serialization.load_pem_private_key(record["key"].encode("ascii"), None)
            cert = x509.load_pem_x509_certificate(record["certificate"].encode("ascii"))
        except TypeError:
            raise GeneratorError(f"generator {self.name}: the key is passphrase-protected; "
                                 "import it without a passphrase") from None
        except (ValueError, KeyError, AttributeError, UnsupportedAlgorithm) as exc:
            raise GeneratorError(f"generator {self.name}: not a record of a PEM key and "
                                 f"certificate ({type(exc).__name__})") from None
        if cert.public_key() != key.public_key():
            raise GeneratorError(f"generator {self.name}: the certificate is not the key's")
        try:
            ca = cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
        except x509.ExtensionNotFound:
            ca = False
        if not ca:
            raise GeneratorError(f"generator {self.name}: the certificate is no CA's")
        pem = cert.public_bytes(serialization.Encoding.PEM)
        return Public({"subject": cert.subject.rfc4514_string(),
                       "not_after": cert.not_valid_after_utc.isoformat(),
                       "sha256": cert.fingerprint(hashes.SHA256()).hex(":")},
                      pem.rstrip(b"\n"))


class SshCa(SshKey):
    """An SSH certificate authority: an ed25519 key whose public half is the line clients
    append to known_hosts, `@cert-authority * <key>`. The principals each certificate
    carries bound what the CA vouches for; a client that wants a narrower pattern edits
    its copy of the line."""

    name = "ssh-ca"
    params = {"comment": (str, "", None)}
    MARKER = "@cert-authority * "

    def check(self, given):
        p = Generator.check(self, given)  # comment only: a CA here is ed25519
        if any(c in p["comment"] for c in "\r\n\0"):
            raise GeneratorError(f"generator {self.name}: comment is one line")
        return {**p, "type": "ed25519"}

    def public_of(self, value, params=None):
        public = super().public_of(value, params)
        return Public(public.fields, self.MARKER.encode() + public.public_half)
