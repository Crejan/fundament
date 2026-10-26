"""A strict DER reader for certificates and CRLs; not a validator.

No signature, algorithm or key is looked at and nothing here decides trust. It exists so
no host carries a second OpenSSL (the `cryptography` wheel bundles one) and no security
check parses `openssl x509 -text` prose. Anything the reader cannot take as well-formed
DER is `ValueError`, never `IndexError` and never half a result.

    >>> cert = certificate(pem_certificates(data)[0])
    >>> cert.subject.rfc4514()
    'CN=selftest.example.org,O=EXAMPLE.ORG'
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass
from datetime import UTC, datetime

_SEQUENCE = 0x30
_SET = 0x31
_INTEGER = 0x02
_BOOLEAN = 0x01
_OCTET_STRING = 0x04
_OID = 0x06
_UTC_TIME = 0x17
_GENERALIZED_TIME = 0x18
_URI = 0x86
_STRINGS = {0x13: "ascii", 0x0C: "utf-8", 0x16: "ascii", 0x14: "latin-1", 0x1A: "ascii",
            0x1E: "utf-16-be", 0x1C: "utf-32-be"}
_MAX_SERIAL_OCTETS = 20
_OID_EKU = "2.5.29.37"
_OID_AIA = "1.3.6.1.5.5.7.1.1"
_OID_OCSP = "1.3.6.1.5.5.7.48.1"
_ATTRIBUTES = {
    "2.5.4.3": "CN", "2.5.4.6": "C", "2.5.4.7": "L", "2.5.4.8": "ST", "2.5.4.9": "STREET",
    "2.5.4.10": "O", "2.5.4.11": "OU", "0.9.2342.19200300.100.1.1": "UID",
    "0.9.2342.19200300.100.1.25": "DC",
}
_PEM = re.compile(rb"-----BEGIN CERTIFICATE-----([A-Za-z0-9+/=\s]*)-----END CERTIFICATE-----")


class _Seq:
    """A cursor over the elements of one DER constructed value."""

    def __init__(self, data: bytes, start: int, end: int):
        self.data = data
        self.pos = start
        self.end = end

    def at_end(self) -> bool:
        return self.pos >= self.end

    def peek(self) -> int | None:
        return None if self.at_end() else self.data[self.pos]

    def read(self, expected: int | None = None) -> tuple[int, int, int]:
        """(tag, value start, value end) of the next element; advances past it."""
        data, pos, end = self.data, self.pos, self.end
        if pos >= end:
            raise ValueError("DER: element missing")
        tag = data[pos]
        if tag & 0x1F == 0x1F:
            raise ValueError("DER: multi-byte tag")
        if expected is not None and tag != expected:
            raise ValueError(f"DER: expected tag 0x{expected:02x}, found 0x{tag:02x}")
        pos += 1
        if pos >= end:
            raise ValueError("DER: length missing")
        first = data[pos]
        pos += 1
        if first < 0x80:
            length = first
        elif first == 0x80:
            raise ValueError("DER: indefinite length")
        else:
            count = first & 0x7F
            if count > 4:
                raise ValueError("DER: length over 4 bytes")
            if pos + count > end:
                raise ValueError("DER: length truncated")
            raw = data[pos:pos + count]
            pos += count
            length = int.from_bytes(raw, "big")
            if raw[0] == 0 or length < 0x80:
                raise ValueError("DER: non-minimal length")
        if pos + length > end:
            raise ValueError("DER: element longer than its container")
        self.pos = pos + length
        return tag, pos, pos + length

    def read_bytes(self, expected: int | None = None) -> bytes:
        _tag, start, end = self.read(expected)
        return self.data[start:end]

    def read_seq(self, expected: int = _SEQUENCE) -> _Seq:
        _tag, start, end = self.read(expected)
        return _Seq(self.data, start, end)


def _oid(raw: bytes) -> str:
    if not raw or raw[-1] & 0x80:
        raise ValueError("DER: malformed OID")
    parts: list[int] = []
    value = 0
    for byte in raw:
        value = (value << 7) | (byte & 0x7F)
        if not byte & 0x80:
            parts.append(value)
            value = 0
    first = parts[0]
    if first < 40:
        head = [0, first]
    elif first < 80:
        head = [1, first - 40]
    else:
        head = [2, first - 80]
    return ".".join(str(part) for part in head + parts[1:])


def _serial(raw: bytes) -> int:
    if not raw:
        raise ValueError("DER: empty serial")
    if len(raw) > _MAX_SERIAL_OCTETS:
        raise ValueError(f"serial longer than {_MAX_SERIAL_OCTETS} octets")
    return int.from_bytes(raw, "big", signed=True)


def _time(tag: int, raw: bytes) -> int:
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        raise ValueError("malformed time") from None
    if tag == _UTC_TIME:
        match = re.fullmatch(r"(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})Z", text)
        if not match:
            raise ValueError(f"malformed UTCTime {text!r}")
        fields = [int(group) for group in match.groups()]
        # RFC 5280: a two-digit year below 50 is 20YY, otherwise 19YY.
        fields[0] += 2000 if fields[0] < 50 else 1900
    elif tag == _GENERALIZED_TIME:
        match = re.fullmatch(r"(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})Z", text)
        if not match:
            raise ValueError(f"malformed GeneralizedTime {text!r}")
        fields = [int(group) for group in match.groups()]
    else:
        raise ValueError(f"DER: tag 0x{tag:02x} is not a time")
    try:
        when = datetime(*fields, tzinfo=UTC)
    except ValueError as exc:
        raise ValueError(f"malformed time {text!r}: {exc}") from None
    return int(when.timestamp())


def _escape(value: str) -> str:
    # The `cryptography` package's spelling, held by a test against it.
    if not value:
        return ""
    value = value.replace("\\", "\\\\")
    for char in '"+,;<>':
        value = value.replace(char, "\\" + char)
    value = value.replace("\x00", "\\00")
    if value[0] == "#" or (value[0] == " " and len(value) > 1):
        value = "\\" + value
    if value[-1] == " ":
        value = value[:-1] + "\\ "
    return value


class Name:
    """An X.501 name: RDNs in carried order, each a tuple of (OID, value)."""

    def __init__(self, rdns: tuple[tuple[tuple[str, str | bytes], ...], ...]):
        self.rdns = rdns

    def values(self, oid: str) -> list[str | bytes]:
        return [value for rdn in self.rdns for attr, value in rdn if attr == oid]

    def rfc4514(self) -> str:
        """Spelled as the `cryptography` package spells it, so metric labels agree."""
        parts = []
        for rdn in reversed(self.rdns):
            parts.append("+".join(
                f"{_ATTRIBUTES.get(oid, oid)}="
                f"{_escape(value) if isinstance(value, str) else '#' + value.hex()}"
                for oid, value in rdn))
        return ",".join(parts)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Name) and self.rdns == other.rdns

    def __hash__(self) -> int:
        return hash(self.rdns)

    def __repr__(self) -> str:
        return f"Name({self.rfc4514()!r})"


def _name(seq: _Seq) -> Name:
    rdns = []
    while not seq.at_end():
        rdn_seq = seq.read_seq(_SET)
        attrs = []
        while not rdn_seq.at_end():
            attr = rdn_seq.read_seq(_SEQUENCE)
            oid = _oid(attr.read_bytes(_OID))
            element = attr.read()
            tag, start, end = element
            if tag in _STRINGS:
                try:
                    value: str | bytes = attr.data[start:end].decode(_STRINGS[tag])
                except UnicodeDecodeError:
                    raise ValueError(f"malformed string in attribute {oid}") from None
            else:
                value = attr.data[start:end]
            if not attr.at_end():
                raise ValueError("DER: trailing data in attribute")
            attrs.append((oid, value))
        if not attrs:
            raise ValueError("DER: empty RDN")
        rdns.append(tuple(attrs))
    return Name(tuple(rdns))


def _extensions(seq: _Seq) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    while not seq.at_end():
        ext = seq.read_seq(_SEQUENCE)
        oid = _oid(ext.read_bytes(_OID))
        if ext.peek() == _BOOLEAN:
            ext.read(_BOOLEAN)
        value = ext.read_bytes(_OCTET_STRING)
        if not ext.at_end():
            raise ValueError("DER: trailing data in extension")
        if oid in found:
            raise ValueError(f"duplicated extension {oid}")
        found[oid] = value
    return found


def _outer(der: bytes) -> _Seq:
    whole = _Seq(der, 0, len(der))
    seq = whole.read_seq(_SEQUENCE)
    if not whole.at_end():
        raise ValueError("DER: trailing data after the outer sequence")
    return seq


@dataclass(frozen=True)
class Certificate:
    serial: int
    issuer: Name
    subject: Name
    not_before: int
    not_after: int
    extensions: dict[str, bytes]

    def extended_key_usage(self) -> list[str] | None:
        """The EKU OIDs, or None without the extension."""
        raw = self.extensions.get(_OID_EKU)
        if raw is None:
            return None
        seq = _outer(raw)
        oids = []
        while not seq.at_end():
            tag, start, end = seq.read()
            if tag != _OID:
                raise ValueError("extended key usage: member is not an OID")
            oids.append(_oid(raw[start:end]))
        return oids

    def ocsp_responders(self) -> list[str]:
        """The OCSP URIs from authority information access; empty without any."""
        raw = self.extensions.get(_OID_AIA)
        if raw is None:
            return []
        uris = []
        seq = _outer(raw)
        while not seq.at_end():
            access = seq.read_seq(_SEQUENCE)
            method = _oid(access.read_bytes(_OID))
            tag, start, end = access.read()
            if method == _OID_OCSP and tag == _URI:
                uris.append(raw[start:end].decode("ascii", errors="replace"))
        return uris


def certificate(der: bytes) -> Certificate:
    """Read one DER certificate: serial, names, validity (UTC epoch seconds), extensions."""
    tbs = _outer(der).read_seq(_SEQUENCE)
    if tbs.peek() == 0xA0:
        tbs.read()
    serial = _serial(tbs.read_bytes(_INTEGER))
    tbs.read(_SEQUENCE)
    issuer = _name(tbs.read_seq(_SEQUENCE))
    validity = tbs.read_seq(_SEQUENCE)
    tag, start, end = validity.read()
    not_before = _time(tag, der[start:end])
    tag, start, end = validity.read()
    not_after = _time(tag, der[start:end])
    subject = _name(tbs.read_seq(_SEQUENCE))
    tbs.read(_SEQUENCE)
    extensions: dict[str, bytes] = {}
    while not tbs.at_end():
        tag, start, end = tbs.read()
        if tag == 0xA3:
            extensions = _extensions(_Seq(der, start, end).read_seq(_SEQUENCE))
        elif tag not in (0xA1, 0xA2):
            raise ValueError(f"DER: unexpected element 0x{tag:02x} in tbsCertificate")
    return Certificate(serial, issuer, subject, not_before, not_after, extensions)


@dataclass(frozen=True)
class Crl:
    issuer: Name
    this_update: int
    next_update: int | None
    revoked: frozenset[int]


def crl(der: bytes) -> Crl:
    """Read one DER certificate list: issuer, update times, revoked serials."""
    tbs = _outer(der).read_seq(_SEQUENCE)
    if tbs.peek() == _INTEGER:
        tbs.read(_INTEGER)
    tbs.read(_SEQUENCE)
    issuer = _name(tbs.read_seq(_SEQUENCE))
    tag, start, end = tbs.read()
    this_update = _time(tag, der[start:end])
    next_update = None
    if tbs.peek() in (_UTC_TIME, _GENERALIZED_TIME):
        tag, start, end = tbs.read()
        next_update = _time(tag, der[start:end])
    revoked: set[int] = set()
    if tbs.peek() == _SEQUENCE:
        entries = tbs.read_seq(_SEQUENCE)
        while not entries.at_end():
            entry = entries.read_seq(_SEQUENCE)
            revoked.add(_serial(entry.read_bytes(_INTEGER)))
            tag, start, end = entry.read()
            _time(tag, der[start:end])
    return Crl(issuer, this_update, next_update, frozenset(revoked))


def pem_certificates(data: str | bytes) -> list[bytes]:
    """The DER of every CERTIFICATE block, in file order."""
    raw = data.encode("ascii", errors="replace") if isinstance(data, str) else bytes(data)
    found = []
    for match in _PEM.finditer(raw):
        body = b"".join(match.group(1).split())
        try:
            found.append(base64.b64decode(body, validate=True))
        except ValueError:
            raise ValueError("malformed PEM certificate block") from None
    return found
