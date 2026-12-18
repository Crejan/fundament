"""step-ca: the expiry collector reads openssl's and ssh-keygen's answers; the revoke finds a
person's live certificates in the signer's log."""

from __future__ import annotations

import datetime
import json

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from fundament_host import certs, process
from fundament_host.metrics import parse_metrics
from fundament_host.process import Result


def _ok(stdout: str) -> Result:
    return Result(0, stdout, "", False, True)


def test_each_kind_and_an_unreadable_file(tmp_path):
    (tmp_path / "x.pem").write_text("-----BEGIN CERTIFICATE-----\n")
    (tmp_path / "c.pem").write_text("-----BEGIN X509 CRL-----\n")
    (tmp_path / "h-cert.pub").write_text("ssh-ed25519-cert-v01@openssh.com AAAA\n")
    watch = tmp_path / "certs.d"
    watch.mkdir()
    (watch / "role.paths").write_text("# watched\n" + "\n".join(
        str(tmp_path / n) for n in ("x.pem", "c.pem", "h-cert.pub", "gone.pem")) + "\n")
    answers = {"x509": _ok("notAfter=Nov 20 10:00:00 2027 GMT\n"),
               "crl": _ok("nextUpdate=Nov  21 10:00:00 2026 GMT\n"),
               "ssh-keygen": _ok("  Valid: from 2026-11-20T10:00:00 to 2027-11-20T10:00:00\n")}

    def runner(argv):
        return answers[argv[1] if argv[0] == "openssl" else argv[0]]

    text = certs.render_metrics(certs.expiry_metrics(str(watch), runner))
    found = {(m.name, m.labels.get("kind", ""), m.labels["path"].rsplit("/", 1)[-1]): m.value
             for m in parse_metrics(text)}
    assert found[(certs.NOT_AFTER, "x509", "x.pem")] == 1826704800
    assert found[(certs.NEXT_UPDATE, "", "c.pem")] == 1795255200
    assert (certs.NOT_AFTER, "ssh", "h-cert.pub") in found
    assert found[(certs.UNREADABLE, "", "gone.pem")] == 1


def test_a_person_s_live_certificates(tmp_path):
    lines = [json.dumps(e) for e in (
        {"serial": "11", "subject": "carol", "valid-to": "2030-01-01T00:00:00Z"},
        {"serial": "12", "subject": "carol", "valid-to": "2020-01-01T00:00:00Z"},
        {"serial": "13", "subject": "dave", "valid-to": "2030-01-01T00:00:00Z"},
        {"serial": "11", "subject": "carol", "valid-to": "2030-01-01T00:00:00Z"})]
    assert certs.issued([*lines, "not json", "{}"], "carol", 1_800_000_000) == ["11"]


# A serial as long as the signer's own, one openssl prints in hexadecimal and the journal in
# decimal.
REVOKED_SERIAL = 0xC3A1F00D5B9E47A2810F6D2C94B7E501


def _crl(*serials: int) -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime.now(datetime.UTC)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "signer.example.org")])
    crl = x509.CertificateRevocationListBuilder().issuer_name(name).last_update(now).next_update(
        now + datetime.timedelta(days=1))
    for serial in serials:
        crl = crl.add_revoked_certificate(
            x509.RevokedCertificateBuilder().serial_number(serial).revocation_date(now).build())
    return crl.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode()


@pytest.mark.parametrize(("crl", "code", "listed"), [
    ((_crl(REVOKED_SERIAL), ""), 0, ["12"]),
    ((_crl(REVOKED_SERIAL, 12), ""), 0, []),
    ((_crl(), ""), 0, [str(REVOKED_SERIAL), "12"]),
    (("", "no CRL from u: refused"), 1, []),
    (("-----BEGIN X509 CRL-----\ncut off", ""), 1, []),
])
def test_a_revoked_certificate_is_not_held(monkeypatch, capsys, crl, code, listed):
    """The signer's list drops what its CRL names, as openssl reads it; a CRL that cannot be
    had or read fails the list, so the signer is never `nothing` without it."""
    entries = "\n".join(json.dumps(
        {"serial": str(s), "subject": "carol", "valid-to": "2999-01-01T00:00:00Z"})
        for s in (REVOKED_SERIAL, 12))

    def run(argv, **kwargs):
        if argv[0] != "journalctl":
            return process.run(argv, **kwargs)
        return _ok(entries)

    monkeypatch.setattr(certs, "run", run)
    monkeypatch.setattr(certs, "fetch_crl", lambda url, root: crl)
    assert certs.revoke_main(["--person", "carol", "--list", "--ca-url", "u", "--root", "r",
                              "--provisioner", "p", "--key", "k", "--days", "30"]) == code
    assert capsys.readouterr().out.split() == listed


def test_a_signer_without_its_journal_is_not_asked(monkeypatch, capsys):
    entry = json.dumps({"serial": "11", "subject": "carol", "valid-to": "2999-01-01T00:00:00Z"})

    def journal(older: str):
        def run(argv, **_):
            return _ok(older if "--until" in argv else entry)
        return run

    args = ["--person", "carol", "--list", "--ca-url", "u", "--root", "r", "--provisioner", "p",
            "--key", "k", "--days", "30"]
    monkeypatch.setattr(certs, "fetch_crl", lambda url, root: (_crl(), ""))
    monkeypatch.setattr(certs, "revoked_serials", lambda pem: (set(), ""))
    monkeypatch.setattr(certs, "run", journal(""))
    assert certs.revoke_main(args) == certs.OPEN_LEDGER
    assert capsys.readouterr().out.split() == ["11"]
    monkeypatch.setattr(certs, "run", journal("started\n"))
    assert certs.revoke_main(args) == 0


def _pem(cert: x509.Certificate) -> str:
    return cert.public_bytes(serialization.Encoding.PEM).decode()


def _issued(names: list[str]) -> str:
    """The PEM of a certificate for `carol` with exactly these e-mail form names (none: no
    extension, as the signer once issued it)."""
    key = ec.generate_private_key(ec.SECP256R1())
    who = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "carol")])
    builder = (x509.CertificateBuilder().subject_name(who).issuer_name(who)
               .public_key(key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(datetime.datetime(2026, 12, 1, tzinfo=datetime.UTC))
               .not_valid_after(datetime.datetime(2027, 1, 1, tzinfo=datetime.UTC)))
    if names:
        builder = builder.add_extension(x509.SubjectAlternativeName(
            [x509.RFC822Name(n) for n in names]), critical=False)
    return builder.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode()


@pytest.mark.parametrize(("issued", "handed_on"), [
    (["carol@roam.vpn.example.net", "carol@example.net"], True),
    (["carol@example.net"], False), ([], False),
    (["carol@roam.vpn.example.net", "carol@example.net", "mallory@example.net"], False)])
def test_a_certificate_whose_names_are_not_the_asked_ones_is_not_handed_on(
        monkeypatch, capsys, issued, handed_on):
    """Whatever the signer's template did, the command answers a certificate only if its
    identities are exactly the ones it was asked for. (`step` is a stand-in that issues what
    the case says; that the real step-ca issues these names from this token is shown on a
    machine with the real signer, not here.)"""
    key = ec.generate_private_key(ec.SECP256R1())
    csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "carol")])).sign(key, hashes.SHA256())
    names = ["carol@roam.vpn.example.net", "carol@example.net"]
    seen: dict[str, object] = {}

    def run(argv, **kwargs):
        if argv[:3] == ["step", "ca", "token"]:
            seen["claims"] = json.loads(open(argv[argv.index("--set-file") + 1]).read())
            return _ok("a.token.here\n")
        if argv[:2] == ["step", "ca"]:
            with open(argv[6], "w") as out:
                out.write(_issued(issued) + _issued(["x@example.net"]))
            return _ok("")
        return process.run(argv, **kwargs)

    monkeypatch.setattr(certs, "run", run)
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(
        __import__("base64").b64encode(csr.public_bytes(serialization.Encoding.DER)).decode()))
    assert certs.sign_main(["carol", *names, "--ca-url", "u", "--root", "r", "--provisioner",
                            "enrol", "--key", "k"]) == (0 if handed_on else 1)
    assert seen["claims"] == {"names": names}
    captured = capsys.readouterr()
    if handed_on:
        assert len(json.loads(captured.out)["chain"]) == 2
    else:
        assert captured.out == "" and "not the one asked for" in captured.err


def test_the_sign_command_refuses_a_request_that_is_not_base64_or_is_too_long(
        monkeypatch, capsys):
    monkeypatch.setattr(certs, "run", lambda *a, **k: pytest.fail("step was asked"))
    for text in ("not base64!", "A" * 4000):
        monkeypatch.setattr("sys.stdin", __import__("io").StringIO(text))
        assert certs.sign_main(["carol", "carol@example.net", "--ca-url", "u", "--root", "r",
                                "--provisioner", "enrol", "--key", "k"]) == 1


def test_a_whole_ledger_of_a_young_signer_is_not_reported_as_lost(monkeypatch, capsys):
    """A signer younger than the window whose journal starts with its key's hand-over is whole,
    however long before the key was made (minted, handed over days later: the host is told the
    hand-over only); the same journal on a host rebuilt with the old key is lost."""
    entry = json.dumps({"serial": "11", "subject": "carol", "valid-to": "2999-01-01T00:00:00Z"})
    key_handed = "2026-12-01T10:00:00Z"
    handed = int(datetime.datetime.fromisoformat(key_handed).timestamp())

    def journal(starts_at: int):
        def run(argv, **_):
            if "--until" not in argv:
                return _ok(entry)
            until = argv[argv.index("--until") + 1]
            # The window reaches before the signer's first entry; the hand-over may not.
            return _ok("started\n" if until.startswith("@") and int(until[1:]) >= starts_at
                       else "")
        return run

    args = ["--person", "carol", "--list", "--ca-url", "u", "--root", "r", "--provisioner", "p",
            "--key", "k", "--days", "30", "--key-handed", key_handed]
    monkeypatch.setattr(certs, "fetch_crl", lambda url, root: (_crl(), ""))
    monkeypatch.setattr(certs, "revoked_serials", lambda pem: (set(), ""))
    monkeypatch.setattr(certs, "run", journal(handed + 60))
    assert certs.revoke_main(args) == 0
    monkeypatch.setattr(certs, "run", journal(handed + 3 * 86400))
    assert certs.revoke_main(args) == certs.OPEN_LEDGER
    assert "lost or cut" in capsys.readouterr().err
