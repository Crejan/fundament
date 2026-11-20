"""The push receiver: a pair that does not hold together never replaces the one in place, a
good one is written once and reloads its server."""

from __future__ import annotations

import datetime
import io
import json
import os

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from fundament_host import cert_receive
from fundament_host.process import Result

NAMES = ["chat.example.org"]


def _pair(names, days=30):
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime.now(datetime.UTC)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, names[0])])
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(1)
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=days))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName(n) for n in names]), False)
            .sign(key, hashes.SHA256()))
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    return pem, cert.public_bytes(serialization.Encoding.PEM).decode()


@pytest.fixture
def receiver(tmp_path, monkeypatch):
    places = [{"key": str(tmp_path / "private" / "srv.key"),
               "chain": str(tmp_path / "certs" / "srv.crt")}]
    settings = tmp_path / "cert-receive.json"
    settings.write_text(json.dumps({"names": NAMES, "places": places,
                                    "reload": ["nginx.service"]}))
    monkeypatch.setattr(cert_receive, "SETTINGS", str(settings))
    reloads = []
    real = cert_receive.run

    def run(argv, **kw):
        if argv[0] == "systemctl":
            reloads.append(argv[-1])
            return Result(0, "", "", False, True)
        return real(argv, **kw)

    monkeypatch.setattr(cert_receive, "run", run)

    def push(key, chain, capsys):
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"key": key, "fullchain": chain})))
        code = cert_receive.main()
        return code, capsys.readouterr().out.strip()

    return places[0], reloads, push


def test_a_good_pair_installs_once_and_reloads(receiver, capsys):
    place, reloads, push = receiver
    key, chain = _pair(NAMES)
    assert push(key, chain, capsys) == (0, "installed")
    assert open(place["key"]).read() == key and open(place["chain"]).read() == chain
    assert reloads == ["nginx.service"]
    assert push(key, chain, capsys) == (0, "unchanged") and reloads == ["nginx.service"]


@pytest.mark.parametrize("bad", ["foreign key", "wrong name", "expired"])
def test_a_pair_that_does_not_hold_together_is_refused(receiver, capsys, bad):
    place, reloads, push = receiver
    key, chain = _pair(["other.example.org"] if bad == "wrong name" else NAMES,
                       days=-1 if bad == "expired" else 30)
    if bad == "foreign key":
        key = _pair(NAMES)[0]
    assert push(key, chain, capsys)[0] == 1
    assert reloads == [] and not os.path.exists(place["key"])
