"""Generators: the only way a value is created inside the store (decisions 14, 34).

A generator returns the secret bytes, which the store writes and drops, and a `Public`
that is all the caller ever sees. Registered in the entry-point group
`fundament.secrets.generators`; the built-ins register the same way, so a domain package
adds its own without patching this one.
"""

from __future__ import annotations

import base64
import hashlib
import math
import secrets
import string
import textwrap
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from typing import Any, ClassVar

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


def generator(name: Any) -> Generator:
    """The registered generator `name`, instantiated."""
    found = [ep for ep in entry_points(group=GROUP) if ep.name == name]
    if not found:
        known = sorted(ep.name for ep in entry_points(group=GROUP))
        raise GeneratorError(f"generator {name!r} is not registered "
                             f"(known: {', '.join(known) or 'none'})")
    return found[0].load()()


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


# Curve25519 field arithmetic in plain Python: generation runs once per key on the
# operator's controller, so a timing channel has no remote observer.
_P = 2**255 - 19


def x25519(scalar: bytes, u: bytes) -> bytes:
    """RFC 7748 section 5: the X25519 function on 32-byte strings."""
    k = bytearray(scalar)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    kn = int.from_bytes(k, "little")
    x1 = int.from_bytes(u, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in reversed(range(255)):
        bit = (kn >> t) & 1
        swap ^= bit
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a, b = (x2 + z2) % _P, (x2 - z2) % _P
        aa, bb = a * a % _P, b * b % _P
        e = (aa - bb) % _P
        c, d = (x3 + z3) % _P, (x3 - z3) % _P
        da, cb = d * a % _P, c * b % _P
        x3 = (da + cb) ** 2 % _P
        z3 = x1 * (da - cb) ** 2 % _P
        x2 = aa * bb % _P
        z2 = e * (aa + 121665 * e) % _P
    if swap:
        x2, z2 = x3, z3
    return (x2 * pow(z2, _P - 2, _P) % _P).to_bytes(32, "little")


_D = -121665 * pow(121666, _P - 2, _P) % _P
_BY = 4 * pow(5, _P - 2, _P) % _P
_BX = 15112221349535400772501151409588531511454012693041857206046113283949847762202
_BASE = (_BX, _BY, 1, _BX * _BY % _P)


def _ed_add(p: tuple, q: tuple) -> tuple:
    a = (p[1] - p[0]) * (q[1] - q[0]) % _P
    b = (p[1] + p[0]) * (q[1] + q[0]) % _P
    c = 2 * p[3] * q[3] * _D % _P
    d = 2 * p[2] * q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def ed25519_public(seed: bytes) -> bytes:
    """RFC 8032 section 5.1.5: the public key of a 32-byte private key."""
    h = bytearray(hashlib.sha512(seed).digest()[:32])
    h[0] &= 248
    h[31] &= 127
    h[31] |= 64
    s = int.from_bytes(h, "little")
    point, acc = _BASE, (0, 1, 1, 0)
    while s:
        if s & 1:
            acc = _ed_add(acc, point)
        point = _ed_add(point, point)
        s >>= 1
    zinv = pow(acc[2], _P - 2, _P)
    x, y = acc[0] * zinv % _P, acc[1] * zinv % _P
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


class WireGuard(Generator):
    name = "wireguard"
    kind = "text"
    pair = True

    def generate(self, params=None):
        self.check(params)
        private = bytearray(secrets.token_bytes(32))
        private[0] &= 248
        private[31] &= 127
        private[31] |= 64
        secret = base64.b64encode(bytes(private))
        return secret, self.public_of(secret)

    def public_of(self, value, params=None):
        try:
            private = base64.b64decode(value.strip(), validate=True)
        except ValueError:
            private = b""
        if len(private) != 32:
            raise GeneratorError(f"generator {self.name}: not a base64 WireGuard private key")
        public = base64.b64encode(x25519(private, (9).to_bytes(32, "little")))
        return Public({"public_key": public.decode()}, public)


def _string(data: bytes) -> bytes:
    return len(data).to_bytes(4, "big") + data


def _mpint(value: int) -> bytes:
    """An SSH mpint: big-endian two's complement, minimal, a zero byte before a set top bit."""
    if value == 0:
        return _string(b"")
    raw = value.to_bytes((value.bit_length() + 8) // 8, "big")
    return _string(raw)


def openssh_private(key_type: str, public_blob: bytes, private_fields: bytes, comment: str,
                    check: bytes | None = None) -> bytes:
    """An unencrypted `openssh-key-v1` file; `check` fixed only to compare encodings in tests."""
    check = secrets.token_bytes(4) if check is None else check
    private = (check + check + _string(key_type.encode()) + private_fields
               + _string(comment.encode()))
    pad = 1
    while len(private) % 8:
        private += bytes([pad])
        pad += 1
    body = (b"openssh-key-v1\0" + _string(b"none") + _string(b"none") + _string(b"")
            + (1).to_bytes(4, "big") + _string(public_blob) + _string(private))
    return ("-----BEGIN OPENSSH PRIVATE KEY-----\n"
            + "\n".join(textwrap.wrap(base64.b64encode(body).decode(), 70))
            + "\n-----END OPENSSH PRIVATE KEY-----\n").encode()


def public_line(public_blob: bytes, comment: str) -> tuple[str, str]:
    """The authorized_keys line and the SHA256 fingerprint of a public key blob."""
    key_type = public_blob[4:4 + int.from_bytes(public_blob[:4], "big")].decode()
    line = f"{key_type} {base64.b64encode(public_blob).decode()}" + (
        f" {comment}" if comment else "")
    digest = base64.b64encode(hashlib.sha256(public_blob).digest()).decode().rstrip("=")
    return line, f"SHA256:{digest}"


def openssh_ed25519(seed: bytes, comment: str, check: bytes | None = None
                    ) -> tuple[bytes, str, str]:
    """The private key file, the public line and its fingerprint of an ed25519 seed."""
    public = ed25519_public(seed)
    blob = _string(b"ssh-ed25519") + _string(public)
    pem = openssh_private("ssh-ed25519", blob, _string(public) + _string(seed + public),
                          comment, check)
    return (pem, *public_line(blob, comment))


# Trial division by the primes below this rejects most candidates before a modexp.
_SIEVE_LIMIT = 2000
_SMALL_PRIMES = [n for n in range(3, _SIEVE_LIMIT, 2)
                 if all(n % d for d in range(3, int(n ** 0.5) + 1, 2))]
# Miller-Rabin rounds with random bases: an error bound of 4**-64 per accepted prime.
_MR_ROUNDS = 64
RSA_E = 65537


def probably_prime(n: int, rounds: int = _MR_ROUNDS) -> bool:
    if n < 2:
        return False
    for q in (2, *_SMALL_PRIMES):
        if n % q == 0:
            return n == q
    d, r = n - 1, 0
    while d % 2 == 0:
        d //= 2
        r += 1
    for _ in range(rounds):
        x = pow(2 + secrets.randbelow(n - 3), d, n)
        if x in (1, n - 1):
            continue
        for _ in range(r - 1):
            x = pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


def _rsa_prime(bits: int) -> int:
    while True:
        # The top two bits set make p*q exactly 2*bits long; the low bit makes it odd.
        p = secrets.randbits(bits) | (3 << (bits - 2)) | 1
        if math.gcd(p - 1, RSA_E) == 1 and probably_prime(p):
            return p


def rsa_key(bits: int) -> tuple[int, int, int, int, int, int]:
    """(n, e, d, iqmp, p, q) of a fresh key; d modulo lcm(p-1, q-1) as FIPS 186 asks."""
    half = bits // 2
    while True:
        p, q = _rsa_prime(half), _rsa_prime(bits - half)
        # FIPS 186-4 B.3.1: |p - q| > 2**(bits/2 - 100), so Fermat factoring cannot apply.
        if abs(p - q) <= 1 << (half - 100):
            continue
        n = p * q
        if n.bit_length() != bits:
            continue
        lam = (p - 1) * (q - 1) // math.gcd(p - 1, q - 1)
        d = pow(RSA_E, -1, lam)
        return n, RSA_E, d, pow(q, -1, p), p, q


def openssh_rsa(key: tuple[int, int, int, int, int, int], comment: str,
                check: bytes | None = None) -> tuple[bytes, str, str]:
    n, e, d, iqmp, p, q = key
    blob = _string(b"ssh-rsa") + _mpint(e) + _mpint(n)
    fields = b"".join(_mpint(v) for v in (n, e, d, iqmp, p, q))
    return (openssh_private("ssh-rsa", blob, fields, comment, check),
            *public_line(blob, comment))


def _take(data: bytes, at: int) -> tuple[bytes, int]:
    if at + 4 > len(data):
        raise ValueError("truncated")
    size = int.from_bytes(data[at:at + 4], "big")
    if at + 4 + size > len(data):
        raise ValueError("truncated")
    return data[at + 4:at + 4 + size], at + 4 + size


def _rsa_bits(blob: bytes) -> int:
    _, at = _take(blob, 0)
    _, at = _take(blob, at)  # e
    n, _ = _take(blob, at)
    return int.from_bytes(n, "big").bit_length()


def openssh_public_blob(value: bytes, name: str = "ssh-key") -> bytes:
    """The public key blob of an unencrypted ed25519 or rsa openssh-key-v1 file, checked
    against the key its private section holds."""
    try:
        text = value.decode("ascii").strip()
        head, tail = "-----BEGIN OPENSSH PRIVATE KEY-----", "-----END OPENSSH PRIVATE KEY-----"
        if not (text.startswith(head) and text.endswith(tail)):
            raise ValueError("not an OpenSSH private key")
        body = base64.b64decode("".join(text[len(head):-len(tail)].split()), validate=True)
        magic = b"openssh-key-v1\0"
        if not body.startswith(magic):
            raise ValueError("not openssh-key-v1")
        cipher, at = _take(body, len(magic))
        kdf, at = _take(body, at)
        _, at = _take(body, at)  # kdf options
        if cipher != b"none" or kdf != b"none":
            raise ValueError("passphrase-protected; import the key without a passphrase")
        if int.from_bytes(body[at:at + 4], "big") != 1:
            raise ValueError("not exactly one key")
        blob, at = _take(body, at + 4)
        private, _ = _take(body, at)
        if private[:4] != private[4:8]:
            raise ValueError("check bytes differ")
        key_type, inner = _take(private, 8)
        if key_type == b"ssh-ed25519":
            public, inner = _take(private, inner)
            pair, _ = _take(private, inner)
            if blob != _string(b"ssh-ed25519") + _string(public) or len(pair) != 64 \
                    or ed25519_public(pair[:32]) != public or pair[32:] != public:
                raise ValueError("the private key does not match its public key")
        elif key_type == b"ssh-rsa":
            n, inner = _take(private, inner)
            e, inner = _take(private, inner)
            if blob != _string(b"ssh-rsa") + _string(e) + _string(n):
                raise ValueError("the private key does not match its public key")
        else:
            raise ValueError(f"key type {key_type.decode(errors='replace')} is neither "
                             "ssh-ed25519 nor ssh-rsa")
        return blob
    except (ValueError, UnicodeDecodeError) as exc:
        raise GeneratorError(f"generator {name}: {exc}") from None


class SshKey(Generator):
    name = "ssh-key"
    kind = "blob"
    pair = True
    # rsa for an appliance that accepts nothing else; ed25519 everywhere it can.
    params = {"type": (str, "ed25519", ("ed25519", "rsa")), "bits": (int, 3072, None),
              "comment": (str, "", None)}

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
        if p["type"] == "rsa":
            private = openssh_rsa(rsa_key(p["bits"]), p["comment"])[0]
        else:
            private = openssh_ed25519(secrets.token_bytes(32), p["comment"])[0]
        return private, self.public_of(private, params)

    def public_of(self, value, params=None):
        """The public line of an unencrypted openssh-key-v1 file, the comment the slot
        declares (as `generate` writes it); a key whose private part does not hold the
        public key of its header, or a passphrase-protected one, is refused."""
        p = self.check(params)
        blob = openssh_public_blob(value, self.name)
        key_type = blob[4:4 + int.from_bytes(blob[:4], "big")].decode()
        fields = {"type": "ed25519"} if key_type == "ssh-ed25519" else {
            "type": "rsa", "bits": str(_rsa_bits(blob))}
        line, fingerprint = public_line(blob, p["comment"])
        return Public({**fields, "public_key": line, "fingerprint": fingerprint},
                      line.encode())
