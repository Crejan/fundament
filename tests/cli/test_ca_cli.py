"""`fundament ca list` and `ca revoke --host`: what the list says of the signer's certificates
and the appliances, and how a host certificate's revocation is recorded."""

from __future__ import annotations

import datetime
import shutil
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from fundament_cli import ca
from fundament_cli.converge import play
from fundament_cli.converge.errors import OK, USAGE
from fundament_model import load_site
from fundament_model.revocations import REVOKED_FILE, parse

SITES = Path(__file__).resolve().parents[1] / "model" / "fixtures" / "sites"
LATER = (datetime.datetime.now(datetime.UTC) + datetime.timedelta(days=30)).isoformat()


@pytest.fixture(autouse=True)
def operator_session(monkeypatch):
    from fundament_secrets.provider import AGENT_SESSION

    monkeypatch.delenv(AGENT_SESSION, raising=False)


@pytest.fixture
def two(tmp_path):
    shutil.copytree(SITES / "example-two", tmp_path / "example-two")
    return tmp_path / "example-two"


def _crl(*serials: int) -> str:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "signer")])
    now = datetime.datetime.now(datetime.UTC)
    crl = (x509.CertificateRevocationListBuilder().issuer_name(name).last_update(now)
           .next_update(now + datetime.timedelta(days=1)))
    for serial in serials:
        crl = crl.add_revoked_certificate(x509.RevokedCertificateBuilder()
                                          .serial_number(serial).revocation_date(now).build())
    return crl.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode()


def _stated(certificates, crl, short=""):
    return {"stated": {
        "hv2": {"vpn_issued": [{"certificates": certificates, "short": short}]},
        "fw": {"vpn_appliance_crl": [{"text": crl}]}}}


def _cert(serial, login="carol", revoked=False):
    return {"serial": serial, "login": login, "valid_to": LATER, "revoked": revoked,
            "names": [f"{login}@example.net"], "unread": ""}


def test_every_vpn_certificate_is_listed(two):
    """Whatever the signer's ledger holds is in the list, revoked or not, whoever it was
    issued to; a ledger that says nothing is no empty list."""
    site = load_site(two)
    held = [_cert("11"), _cert("12", revoked=True), _cert("13", login="dave"),
            _cert("14", login="nobody")]
    found = ca.report(site, _stated(held, _crl(12)))
    assert [c["serial"] for c in found["certificates"]] == ["11", "12", "13", "14"]
    silent = ca.report(site, {"stated": {}})
    assert silent["certificates"] == []
    assert any("nothing is listed" in line for line in silent["unanswered"])
    short = ca.report(site, _stated(held, _crl(12), short="the journal starts too late"))
    assert any("journal starts too late" in line for line in short["unanswered"])


def test_a_site_without_a_signer_has_no_list_to_make(two, capsys):
    services = two / "services.yml"
    services.write_text(services.read_text().replace(
        "signer:\n  type: ca\n  provided_by: {host: hv2}\n  segments: [admin]\n"
        "  params: {oidc: false}\n", ""))
    assert ca.main(["list", "--site", str(two)]) == USAGE
    assert "keeps no record" in capsys.readouterr().err


def test_a_revoked_person_has_no_live_tunnel_or_the_run_says_so(two):
    """A revoked serial the appliance's list does not name, an appliance that did not answer
    and one that keeps its own IPsec are each said by name, so the run does not end well."""
    site = load_site(two)
    held = [_cert("12", revoked=True)]
    assert ca.report(site, _stated(held, _crl(12)))["unanswered"] == []
    lacking = ca.report(site, _stated(held, _crl(99)))
    assert lacking["unanswered"] == ["appliance fw: its list lacks the revoked 12"]
    silent = ca.report(site, {"stated": {"hv2": _stated(held, "")["stated"]["hv2"]}})
    assert silent["unanswered"] == ["appliance fw: no answer"]
    refused = _stated(held, "")
    refused["stated"]["fw"] = {"vpn_appliance_crl": [{"failed": "ssh refused"}]}
    assert ca.report(site, refused)["unanswered"] == ["appliance fw: ssh refused"]


def test_a_host_certificate_is_recorded_and_taken_to_the_servers(two, monkeypatch, capsys):
    taken = []
    monkeypatch.setattr(play, "main", lambda argv: taken.append(argv) or OK)
    path = two / REVOKED_FILE
    assert not path.exists()
    assert ca.main(["revoke", "--host", "4242", "--site", str(two)]) == OK
    assert taken == [["--site", str(two), "storage.nfs_crl"]]
    assert [serial for serial, _ in parse(path.read_text())] == ["4242"]
    # Said twice, it is recorded once and taken to the servers again.
    assert ca.main(["revoke", "--host", "4242", "--site", str(two)]) == OK
    assert [serial for serial, _ in parse(path.read_text())] == ["4242"]
    assert len(taken) == 2
    assert "already" in capsys.readouterr().out
    assert ca.main(["revoke", "--host", "17", "--site", str(two)]) == OK
    assert [serial for serial, _ in parse(path.read_text())] == ["4242", "17"]
    assert load_site(two).revoked_host_certificates[1][0] == "17"


def test_a_check_of_a_host_revocation_writes_nothing(two, monkeypatch):
    monkeypatch.setattr(play, "main", lambda argv: pytest.fail("a check runs no play"))
    assert ca.main(["revoke", "--host", "4242", "--check", "--site", str(two)]) == OK
    assert not (two / REVOKED_FILE).exists()


def test_a_host_serial_is_decimal(two, capsys):
    assert ca.main(["revoke", "--host", "0xAB12", "--site", str(two)]) == USAGE
    assert "decimal" in capsys.readouterr().err
    assert not (two / REVOKED_FILE).exists()


def test_an_agent_session_records_no_host_revocation(two, monkeypatch, capsys):
    from fundament_secrets.provider import AGENT_SESSION

    monkeypatch.setenv(AGENT_SESSION, "1")
    assert ca.main(["revoke", "--host", "4242", "--site", str(two)]) == USAGE
    assert "never runs it" in capsys.readouterr().err
    assert not (two / REVOKED_FILE).exists()
