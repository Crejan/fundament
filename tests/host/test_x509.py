"""`x509`: the embedded certificate, the cryptography spelling, every refusal of the reader."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from importlib import resources

import pytest

from fundament_host.x509 import Name, certificate, crl, pem_certificates

OCSP = "1.3.6.1.5.5.7.48.1"
EKU_SERVER = "1.3.6.1.5.5.7.3.1"


def tlv(tag: int, content: bytes) -> bytes:
    length = len(content)
    if length < 0x80:
        head = bytes([length])
    else:
        raw = length.to_bytes((length.bit_length() + 7) // 8, "big")
        head = bytes([0x80 | len(raw)]) + raw
    return bytes([tag]) + head + content


def seq(*items: bytes) -> bytes:
    return tlv(0x30, b"".join(items))


def set_(*items: bytes) -> bytes:
    return tlv(0x31, b"".join(items))


def oid(text: str) -> bytes:
    parts = [int(p) for p in text.split(".")]
    body = [parts[0] * 40 + parts[1]]
    body += parts[2:]
    out = bytearray()
    for value in body:
        chunk = [value & 0x7F]
        value >>= 7
        while value:
            chunk.append(0x80 | (value & 0x7F))
            value >>= 7
        out += bytes(reversed(chunk))
    return tlv(0x06, bytes(out))


def integer(value: int) -> bytes:
    size = max(1, (value.bit_length() + 8) // 8)
    return tlv(0x02, value.to_bytes(size, "big", signed=True))


def utf8(text: str) -> bytes:
    return tlv(0x0C, text.encode())


def utctime(text: str) -> bytes:
    return tlv(0x17, text.encode())


def gentime(text: str) -> bytes:
    return tlv(0x18, text.encode())


def ctx(number: int, content: bytes) -> bytes:
    return tlv(0xA0 | number, content)


ALG = seq(oid("1.2.840.10045.4.3.2"))
SPKI = seq(ALG, tlv(0x03, b"\x00key"))
SIG = tlv(0x03, b"\x00sig")


def name(*rdns: tuple[tuple[str, str], ...]) -> bytes:
    return seq(*[set_(*[seq(oid(attr), utf8(value)) for attr, value in rdn]) for rdn in rdns])


def extension(ext_oid: str, value: bytes, critical: bool = False) -> bytes:
    flag = tlv(0x01, b"\xff") if critical else b""
    return seq(oid(ext_oid), flag, tlv(0x04, value))


def cert(*, serial: bytes = integer(7), issuer: bytes | None = None, subject: bytes | None = None,
         not_before: bytes = utctime("260101000000Z"), not_after: bytes = utctime("270101000000Z"),
         extensions: list[bytes] | None = None, version: bytes = ctx(0, integer(2))) -> bytes:
    issuer = issuer if issuer is not None else name((("2.5.4.10", "EXAMPLE.ORG"),))
    subject = subject if subject is not None else name((("2.5.4.10", "EXAMPLE.ORG"),),
                                                       (("2.5.4.3", "host.example.org"),))
    tail = ctx(3, seq(*extensions)) if extensions is not None else b""
    tbs = seq(version, serial, ALG, issuer, seq(not_before, not_after), subject, SPKI, tail)
    return seq(tbs, ALG, SIG)


@pytest.fixture(scope="module")
def embedded() -> bytes:
    pem = resources.files("fundament_host").joinpath("selftest.pem").read_bytes()
    blocks = pem_certificates(pem)
    assert len(blocks) == 1
    return blocks[0]


def test_embedded_certificate(embedded):
    found = certificate(embedded)
    assert found.subject.rfc4514() == "CN=selftest.example.org,O=EXAMPLE.ORG"
    assert found.issuer == found.subject
    assert found.subject.values("2.5.4.3") == ["selftest.example.org"]
    assert found.serial == 0x0A6A50E5179803D7173FAF2AE831A7E84BFAB472
    assert found.not_before == int(datetime(2026, 10, 26, 15, 18, 57, tzinfo=UTC).timestamp())
    assert found.not_after == int(datetime(2126, 10, 2, 15, 18, 57, tzinfo=UTC).timestamp())
    assert found.extended_key_usage() == [EKU_SERVER]
    assert found.ocsp_responders() == ["http://ocsp.example.org/"]
    assert "2.5.29.19" in found.extensions


def test_built_certificate_and_absent_extensions():
    found = certificate(cert())
    assert found.serial == 7 and found.extensions == {}
    assert found.extended_key_usage() is None and found.ocsp_responders() == []
    assert isinstance(found.subject, Name) and hash(found.subject) == hash(found.subject)


def test_rfc4514_is_spelled_as_cryptography_does():
    multi = name((("2.5.4.6", "XX"),), (("2.5.4.10", "a,b+c"), ("2.5.4.11", " lead")),
                 (("2.5.4.3", "#hash\x00 "),), (("1.2.3.4", "odd"),))
    found = certificate(cert(subject=multi))
    assert found.subject.rfc4514() == \
        "1.2.3.4=odd,CN=\\#hash\\00\\ ,O=a\\,b\\+c+OU=\\ lead,C=XX"
    raw_value = seq(oid("2.5.4.3"), tlv(0x04, b"\x01"))
    odd = seq(set_(raw_value))
    found = certificate(cert(subject=odd))
    assert found.subject.rfc4514() == "CN=#01"
    assert found.subject.values("2.5.4.3") == [b"\x01"]


AWKWARD = ["plain", " lead", "trail ", " ", "#hash", 'q"uote', "a,b", "a+b", "a=b", "a;b",
           "<a>", "back\\slash", "nul\x00", "Z\u00fcrich \u00e9", "\u65e5\u672c"]


def test_rfc4514_agrees_with_cryptography_on_awkward_values():
    cryptography = pytest.importorskip("cryptography.x509")
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    rdns = [cryptography.RelativeDistinguishedName([
        cryptography.NameAttribute(NameOID.COMMON_NAME, value)]) for value in AWKWARD]
    rdns.append(cryptography.RelativeDistinguishedName([
        cryptography.NameAttribute(NameOID.ORGANIZATION_NAME, "multi"),
        cryptography.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, "valued")]))
    # cryptography has no public way to ask for a BitString attribute; `_type` is the
    # only one (a bytes value without it is a TypeError).
    rdns.append(cryptography.RelativeDistinguishedName([cryptography.NameAttribute(
        NameOID.X500_UNIQUE_IDENTIFIER, b"\x00\x01\x02",
        _type=cryptography.name._ASN1Type.BitString)]))
    rdns.append(cryptography.RelativeDistinguishedName([
        cryptography.NameAttribute(cryptography.ObjectIdentifier("1.2.3.4"), "odd")]))
    for oid_ in (NameOID.COUNTRY_NAME, NameOID.LOCALITY_NAME, NameOID.STATE_OR_PROVINCE_NAME,
                 NameOID.STREET_ADDRESS, NameOID.DOMAIN_COMPONENT, NameOID.USER_ID):
        rdns.append(cryptography.RelativeDistinguishedName([
            cryptography.NameAttribute(oid_, "XX")]))
    subject = cryptography.Name(rdns)
    built = (cryptography.CertificateBuilder().subject_name(subject).issuer_name(subject)
             .public_key(key.public_key()).serial_number(9)
             .not_valid_before(datetime(2026, 1, 1, tzinfo=UTC))
             .not_valid_after(datetime(2027, 1, 1, tzinfo=UTC)).sign(key, hashes.SHA256()))
    found = certificate(built.public_bytes(Encoding.DER))
    assert found.subject.rfc4514() == built.subject.rfc4514_string()
    assert found.issuer.rfc4514() == built.issuer.rfc4514_string()
    assert found.serial == 9


def test_utctime_year_rule_and_generalized_time():
    found = certificate(cert(not_before=utctime("490101000000Z"),
                             not_after=gentime("20500101000000Z")))
    assert found.not_before == int(datetime(2049, 1, 1, tzinfo=UTC).timestamp())
    assert found.not_after == int(datetime(2050, 1, 1, tzinfo=UTC).timestamp())
    assert certificate(cert(not_before=utctime("500101000000Z"))).not_before == \
        int(datetime(1950, 1, 1, tzinfo=UTC).timestamp())


@pytest.mark.parametrize("label, der", [
    ("multi-byte tag", tlv(0x1F, b"") + b""),
    ("indefinite length", b"\x30\x80" + cert()[2:] + b"\x00\x00"),
    ("length over 4 bytes", b"\x30\x85\x00\x00\x00\x00\x10" + cert()[2:]),
    ("non-minimal length", b"\x30\x81\x05" + b"\x02\x01\x01" + b"\x05\x00"),
    ("non-minimal long length", b"\x30\x82\x00\x05" + b"\x02\x01\x01" + b"\x05\x00"),
    ("longer than container", seq(b"\x02\x05\x01")),
    ("trailing data", cert() + b"\x00"),
    ("truncated", cert()[:-3]),
    ("duplicated extension", cert(extensions=[extension("2.5.29.19", seq()),
                                               extension("2.5.29.19", seq())])),
    ("serial over 20 octets", cert(serial=tlv(0x02, b"\x01" * 21))),
    ("month 13", cert(not_before=utctime("261301000000Z"))),
    ("malformed time", cert(not_before=utctime("tomorrow"))),
    ("time wrong tag", cert(not_before=utf8("260101000000Z"))),
    ("missing Z", cert(not_before=gentime("20260101000000"))),
    ("empty rdn", cert(subject=seq(set_()))),
    ("not a certificate", seq(integer(1))),
    ("empty", b""),
])
def test_refusals_are_value_errors(label, der):
    with pytest.raises(ValueError):
        certificate(der)


def test_non_oid_eku_member_is_refused():
    found = certificate(cert(extensions=[extension("2.5.29.37", seq(integer(1)))]))
    with pytest.raises(ValueError):
        found.extended_key_usage()
    found = certificate(cert(extensions=[extension("2.5.29.37", seq(oid(EKU_SERVER),
                                                                     oid("1.3.6.1.5.5.7.3.2")))]))
    assert found.extended_key_usage() == [EKU_SERVER, "1.3.6.1.5.5.7.3.2"]


def test_ocsp_responders_from_aia():
    aia = seq(seq(oid(OCSP), tlv(0x86, b"http://ocsp.example.org/")),
              seq(oid("1.3.6.1.5.5.7.48.2"), tlv(0x86, b"http://ca.example.org/ca.crt")),
              seq(oid(OCSP), tlv(0x86, b"http://ocsp2.example.org/")))
    found = certificate(cert(extensions=[extension("1.3.6.1.5.5.7.1.1", aia, critical=True)]))
    assert found.ocsp_responders() == ["http://ocsp.example.org/", "http://ocsp2.example.org/"]


def _crl(*, next_update: bytes = gentime("20260201000000Z"), revoked: bytes | None = None,
         version: bytes = integer(1)) -> bytes:
    issuer = name((("2.5.4.10", "EXAMPLE.ORG"),))
    entries = revoked if revoked is not None else seq(
        seq(integer(5), utctime("260110000000Z")),
        seq(integer(300), utctime("260111000000Z"), seq()),
    )
    tbs = seq(version, ALG, issuer, utctime("260101000000Z"), next_update, entries,
              ctx(0, seq()))
    return seq(tbs, ALG, SIG)


def test_crl_fields():
    found = crl(_crl())
    assert found.issuer.rfc4514() == "O=EXAMPLE.ORG"
    assert found.this_update == int(datetime(2026, 1, 1, tzinfo=UTC).timestamp())
    assert found.next_update == int(datetime(2026, 2, 1, tzinfo=UTC).timestamp())
    assert found.revoked == frozenset({5, 300})
    assert crl(_crl(next_update=b"", revoked=b"", version=b"")).next_update is None
    assert crl(_crl(revoked=b"")).revoked == frozenset()
    with pytest.raises(ValueError):
        crl(_crl(revoked=seq(seq(tlv(0x02, b"\x01" * 21), utctime("260110000000Z")))))


def test_pem_certificates_order_text_bytes_and_refusals(embedded):
    pem = resources.files("fundament_host").joinpath("selftest.pem").read_text()
    two = pem + "junk between\n" + pem.replace("CERTIFICATE", "PRIVATE KEY") + pem
    assert pem_certificates(two) == [embedded, embedded]
    assert pem_certificates(two.encode()) == [embedded, embedded]
    assert pem_certificates("nothing here") == []
    with pytest.raises(ValueError):
        pem_certificates("-----BEGIN CERTIFICATE-----\nAAA\n-----END CERTIFICATE-----\n")


def test_pem_scan_is_linear_over_unterminated_blocks():
    bundle = "-----BEGIN CERTIFICATE-----\nQUJD\n" * 3000
    started = time.monotonic()
    assert pem_certificates(bundle) == []
    assert time.monotonic() - started < 1
