"""step-ca: the expiry collector reads openssl's and ssh-keygen's answers; the revoke finds a
person's live certificates in the signer's log."""

from __future__ import annotations

import json

from fundament_host import certs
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


def test_a_signer_without_its_journal_is_not_asked(monkeypatch, capsys):
    entry = json.dumps({"serial": "11", "subject": "carol", "valid-to": "2999-01-01T00:00:00Z"})

    def journal(older: str):
        def run(argv, **_):
            return _ok(older if "--until" in argv else entry)
        return run

    args = ["--person", "carol", "--list", "--ca-url", "u", "--root", "r", "--provisioner", "p",
            "--key", "k", "--days", "30"]
    monkeypatch.setattr(certs, "run", journal(""))
    assert certs.revoke_main(args) == certs.OPEN_LEDGER
    assert capsys.readouterr().out.split() == ["11"]
    monkeypatch.setattr(certs, "run", journal("started\n"))
    assert certs.revoke_main(args) == 0
