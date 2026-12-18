"""The site bundle's `vpn` member, the request's `vpn_request` and the VPN certificate's
document, against the approval tools' own examples (their `doc/approval-formats.md`, sections
10, 11, 12 and 14; the files are those of `crates/p-ledge/contrib` at their commit b2a3ce4,
test values whose code is public). What these tests pin is the contract: our bytes are theirs,
and what they refuse we refuse."""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from cryptography import x509

from fundament_cli import enrolment

EXAMPLES = Path(__file__).parent / "fixtures" / "approval_examples"
CODE = "TEST-CODE-ONLY-2345"
# Section 14's examples are judged at this time.
JUDGED = datetime(2026, 12, 10, tzinfo=UTC)
NAMES = ["eva@admins.vpn.lab.example", "eva@users.vpn.lab.example"]


def _envelope(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_bytes())


def _doc(name: str) -> bytes:
    return base64.b64decode(_envelope(name)["doc"])


def _chain(path: Path) -> list[str]:
    return json.loads(path.read_bytes())["chain"]


def test_the_bundle_with_a_vpn_has_their_tag_and_their_bytes():
    doc, envelope = _doc("eva-lab.pledge"), _envelope("eva-lab.pledge")
    assert len(doc) == 1805
    assert hashlib.sha256(doc).hexdigest() == (
        "a4c86bfa0bad11ab8c0a00421bc94172738a3542dae3591209e5757e7d6babe9")
    assert enrolment.tag(enrolment.BUNDLE, CODE, doc).hex() == (
        "ec09b146dc4536c2a2832b5c1947e7805bdd657177523b45e887c95c07942f84")
    assert envelope == json.loads(enrolment.bundle_file(doc, CODE))
    said = json.loads(doc)
    # Written from its members, the bundle is the same bytes: the order, the spelling, the vpn.
    assert enrolment.bundle_document({k: v for k, v in said.items()
                                      if k not in ("v", "type")}) == doc


def test_the_request_with_a_vpn_request_has_their_tag_and_is_read():
    doc = _doc("eva-lab.enrolment")
    assert len(doc) == 973
    assert enrolment.tag(enrolment.REQUEST, CODE, doc).hex() == (
        "c597ce784bde6e8ffc58dad9d1b52d2992538e668d017840e384369dd5d0ff8b")
    read = enrolment.read_document(doc)
    assert read.vpn_request is not None and read.person == "eva"


def test_a_bundle_member_that_is_no_dns_name_or_is_not_one_certificate_is_refused():
    said = {k: v for k, v in json.loads(_doc("eva-lab.pledge")).items() if k not in ("v", "type")}
    for member, value in (("server", "not a name"), ("signer", "https://signer.lab.example/x"),
                          ("signer", "http://signer.lab.example"), ("client_ca", "x"),
                          ("domain", "Upper.example")):
        broken = {**said, "vpn": {**said["vpn"], member: value}}
        with pytest.raises(enrolment.Invalid, match=member):
            enrolment.bundle_document(broken)


def _chain_of(path: Path, **changes):
    said = json.loads(_doc("eva-lab.pledge"))
    request = enrolment.read_document(_doc("eva-lab.enrolment"))
    args = {"chain": _chain(path), "root_pem": said["vpn"]["client_ca"],
            "request": request.vpn_request, "person": "eva", "domain": said["vpn"]["domain"],
            "names": NAMES, "now": JUDGED, **changes}
    return enrolment.vpn_chain(**args)


def test_their_good_certificate_passes_and_our_document_of_it_is_their_file():
    chain = _chain_of(EXAMPLES / "eva-lab.vpn")
    assert enrolment.vpn_file("lab", "eva", chain) == (EXAMPLES / "eva-lab.vpn").read_bytes()


@pytest.mark.parametrize("path", sorted((EXAMPLES / "vpn-refused").glob("*.vpn")),
                         ids=lambda p: p.stem)
def test_every_certificate_they_refuse_is_refused_here(path):
    # `older` is good alone; it is refused only where pledge holds a later one, which is no
    # question of the signer's answer. `other-person` is a fault of the document's `person`,
    # which enrol writes itself.
    if path.stem in ("older", "other-person"):
        assert _chain_of(path)
        return
    with pytest.raises(enrolment.Invalid):
        _chain_of(path)


def test_a_certificate_without_identities_is_refused_in_the_products_words():
    """What the signer once issued (a certificate with no extension at all) is no traceback."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    def name(cn):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])

    def make(subject, issuer, key, signer, *, ca):
        return (x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name(issuer))
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(datetime(2026, 12, 1, tzinfo=UTC))
                .not_valid_after(datetime(2027, 1, 1, tzinfo=UTC))
                .add_extension(x509.BasicConstraints(ca=ca, path_length=0 if ca else None),
                               critical=True).sign(signer, hashes.SHA256()))

    root_key, mid_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(
        ec.SECP256R1())
    request = enrolment.read_document(_doc("eva-lab.enrolment")).vpn_request
    root = make("root", "root", root_key, root_key, ca=True)
    mid = make("mid", "root", mid_key, root_key, ca=True)
    leaf = (x509.CertificateBuilder().subject_name(name("eva")).issuer_name(name("mid"))
            .public_key(request.public_key()).serial_number(1)
            .not_valid_before(datetime(2026, 12, 1, tzinfo=UTC))
            .not_valid_after(datetime(2027, 1, 1, tzinfo=UTC)).sign(mid_key, hashes.SHA256()))
    pem = [c.public_bytes(serialization.Encoding.PEM).decode() for c in (leaf, mid)]
    with pytest.raises(enrolment.Invalid, match="names no identity"):
        enrolment.vpn_chain(pem, root.public_bytes(serialization.Encoding.PEM).decode(),
                            request, "eva", "vpn.lab.example", NAMES, JUDGED)


def test_a_certificate_outside_its_validity_is_refused():
    with pytest.raises(enrolment.Invalid, match="not valid now"):
        _chain_of(EXAMPLES / "eva-lab.vpn", now=datetime(2027, 2, 1, tzinfo=UTC))


def test_the_signing_request_has_one_form():
    good = base64.b64decode(json.loads(_doc("eva-lab.enrolment"))["vpn_request"])
    keys = list(json.loads(_doc("eva-lab.enrolment"))["keys"].values())
    assert enrolment.vpn_request(good, "eva", keys)
    with pytest.raises(enrolment.Invalid, match="common name"):
        enrolment.vpn_request(good, "kim", keys)
    with pytest.raises(enrolment.Invalid, match="not a PKCS#10"):
        enrolment.vpn_request(good[:-3], "eva", keys)
    with pytest.raises(enrolment.Invalid, match="more than"):
        enrolment.vpn_request(good + b"\0" * 1024, "eva", keys)
    key = x509.load_der_x509_csr(good).public_key()
    from fundament_secrets.generators import ssh_line
    with pytest.raises(enrolment.Invalid, match="one of the four"):
        enrolment.vpn_request(good, "eva", [ssh_line(key)])
