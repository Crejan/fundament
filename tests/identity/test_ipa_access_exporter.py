"""The access exporter's readers and its scrape, against input of the kind they read: certificates
and a CRL made here with `cryptography`, read by the real `openssl`, the exporter served on
loopback. Only the directory is a stand-in: `ldapsearch` prints the LDIF a directory would."""

from __future__ import annotations

import base64
import datetime
import importlib.util
import os
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from host.fake_command import fake

from fundament_host import parse_metrics

ROOT = Path(__file__).resolve().parents[2]
PROGRAM = (ROOT / "collections/ansible_collections/fundament/identity/roles"
           "/ipa_access_exporter/files/fundament-ipa-access-exporter.py")
BASE = "dc=example,dc=org"
USERS = f"cn=users,cn=accounts,{BASE}"
HOSTS = f"cn=computers,cn=accounts,{BASE}"
NOW = datetime.datetime.now(datetime.UTC).replace(microsecond=0)
DAY = datetime.timedelta(days=1)


def _name(common_name):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


class Authority:
    """A self-signed CA that issues, and publishes a CRL."""

    def __init__(self, name="Example Realm CA"):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.subject = _name(name)
        self.cert = (
            x509.CertificateBuilder()
            .subject_name(self.subject).issuer_name(self.subject)
            .public_key(self.key.public_key()).serial_number(1)
            .not_valid_before(NOW - 30 * DAY).not_valid_after(NOW + 3650 * DAY)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(self.key.public_key()),
                           critical=False)
            .sign(self.key, hashes.SHA256()))

    def issue(self, common_name, serial, *, days):
        """A certificate that ends `days` from now; negative is already over."""
        return (
            x509.CertificateBuilder()
            .subject_name(_name(common_name)).issuer_name(self.subject)
            .public_key(ec.generate_private_key(ec.SECP256R1()).public_key())
            .serial_number(serial)
            .not_valid_before(NOW - 400 * DAY).not_valid_after(NOW + days * DAY)
            .sign(self.key, hashes.SHA256()))

    def crl(self, revoked, *, next_update_days=7):
        builder = (
            x509.CertificateRevocationListBuilder()
            .issuer_name(self.subject)
            .last_update(NOW - DAY).next_update(NOW + next_update_days * DAY)
            # The extensions a Dogtag CRL carries; the reader must not mistake their numbers
            # for revoked serials.
            .add_extension(x509.CRLNumber(4242), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                self.key.public_key()), critical=False))
        for serial in revoked:
            builder = builder.add_revoked_certificate(
                x509.RevokedCertificateBuilder().serial_number(serial)
                .revocation_date(NOW - 2 * DAY).build())
        return builder.sign(self.key, hashes.SHA256()).public_bytes(serialization.Encoding.DER)


def der(cert):
    return cert.public_bytes(serialization.Encoding.DER)


def pem(cert):
    return cert.public_bytes(serialization.Encoding.PEM)


def ldif(entries):
    """What `ldapsearch -LLL -o ldif-wrap=no` prints; a certificate is base64, `;binary`."""
    out = []
    for dn, attributes in entries:
        out.append(f"dn: {dn}")
        for name, value in attributes:
            if isinstance(value, bytes):
                out.append(f"{name}:: {base64.b64encode(value).decode()}")
            else:
                out.append(f"{name}: {value}")
        out.append("")
    return "\n".join(out)


@pytest.fixture
def ca():
    return Authority()


@pytest.fixture
def exporter(tmp_path, monkeypatch):
    """The program loaded afresh with its inputs; `directory` sets what ldapsearch answers."""
    password = tmp_path / "bind-password"
    password.write_text("secret\n")
    # What the directory has under each subtree; the stand-in takes the first word that matches.
    answers = {USERS: {"out": ""}, HOSTS: {"rc": 32}}  # 32: no such object

    def load(*, crl=None, ca_cert=None):
        crl_path = tmp_path / "MasterCRL.bin"
        if crl is not None:
            crl_path.write_bytes(crl)
        ca_path = tmp_path / "ca.crt"
        ca_path.write_bytes(ca_cert or b"")
        for name, value in {
            "BASE_DN": BASE,
            "BIND_DN": f"uid=access-exporter,cn=sysaccounts,cn=etc,{BASE}",
            "BIND_PASSWORD_FILE": str(password),
            "LDAPSEARCH": fake(tmp_path / "ldap", answers),
            "CRL_PATH": str(crl_path),
            "CA_CERT_PATH": str(ca_path),
            "LDAP_CA_CERT": str(ca_path),
        }.items():
            monkeypatch.setenv(f"IPA_EXPORTER_{name}", value)
        spec = importlib.util.spec_from_file_location("ipa_access_exporter", PROGRAM)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def answer(subtree, what):
        answers[subtree] = what
        fake(tmp_path / "ldap", answers)

    load.answer = answer
    return load


@pytest.fixture
def served():
    """The module's handler on an ephemeral loopback port; its URL."""
    running = []

    def serve(module):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", 0), module.Exporter)
        except PermissionError as refused:
            pytest.skip(f"the sandbox refuses binding a local port: {refused}")
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01},
                         daemon=True).start()
        running.append(server)
        return f"http://127.0.0.1:{server.server_address[1]}"

    yield serve
    for server in running:
        server.shutdown()
        server.server_close()


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=20) as answer:
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as failed:
        return failed.code, failed.read().decode()


def test_a_certificate_is_read_as_serial_end_and_names_by_openssl(exporter, ca):
    program = exporter()
    cert = ca.issue("alice", 0xABCDEF0123, days=40)
    read = program.read_certificate(der(cert))
    assert read.serial == 0xABCDEF0123
    assert read.not_after == int(cert.not_valid_after_utc.timestamp())
    assert read.subject == "CN=alice"
    assert read.issuer == "CN=Example Realm CA"


def test_a_certificate_in_pem_form_reads_the_same_and_is_parsed_once(exporter, ca):
    program = exporter()
    cert = ca.issue("alice", 77, days=40)
    first = program.read_certificate(pem(cert), "PEM")
    assert first == program.read_certificate(der(cert))
    assert program.read_certificate(pem(cert), "PEM") is first


def test_a_blob_openssl_refuses_is_a_value_error_not_a_certificate(exporter):
    program = exporter()
    with pytest.raises(ValueError, match="openssl refuses it"):
        program.read_certificate(b"not a certificate")


def test_a_crl_reads_as_its_revoked_serials_and_its_window(exporter, ca, tmp_path):
    program = exporter()
    path = tmp_path / "crl.der"
    path.write_bytes(ca.crl([0x10, 0xDEADBEEF], next_update_days=7))
    revoked, (this_update, next_update) = program.read_crl(str(path))
    # The CRL number (4242) and the key identifier are not revoked serials.
    assert revoked == frozenset({0x10, 0xDEADBEEF})
    assert this_update == int((NOW - DAY).timestamp())
    assert next_update == int((NOW + 7 * DAY).timestamp())


def test_a_crl_without_a_revocation_has_no_serials_but_still_a_window(exporter, ca, tmp_path):
    program = exporter()
    path = tmp_path / "crl.der"
    path.write_bytes(ca.crl([]))
    revoked, window = program.read_crl(str(path))
    assert revoked == frozenset() and None not in window


def test_a_crl_openssl_refuses_is_a_value_error(exporter, tmp_path):
    program = exporter()
    path = tmp_path / "crl.der"
    path.write_bytes(b"\x30\x03garbage")
    with pytest.raises(ValueError, match="openssl refuses it"):
        program.read_crl(str(path))


def test_the_crl_is_read_again_only_when_the_file_changed(exporter, ca, tmp_path):
    program = exporter(crl=ca.crl([5]))
    path = tmp_path / "MasterCRL.bin"
    cache = program.CrlCache(str(path))
    assert cache.load()[0] == frozenset({5})
    stat = path.stat()
    path.write_bytes(b"unreadable now")
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    assert cache.load()[0] == frozenset({5})  # same mtime: the parsed one answers
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 10_000_000_000))
    with pytest.raises(ValueError):
        cache.load()


def _directory(answer, ca):
    """alice's certificate is valid, bob's is revoked, carol's is over; her account is locked."""
    certs = {
        "alice": ca.issue("alice", 101, days=40),
        "bob": ca.issue("bob", 102, days=40),
        "carol": ca.issue("carol", 103, days=-3),
    }
    users = ldif([
        (f"uid={name},{USERS}", [
            ("uid", name),
            *([("nsAccountLock", "TRUE")] if name == "carol" else []),
            ("userCertificate;binary", der(cert)),
        ]) for name, cert in certs.items()
    ])
    answer(USERS, {"out": users})
    return certs


def test_a_scrape_reports_each_certificate_by_its_standing_against_the_crl(
        exporter, served, ca, tmp_path):
    program = exporter(crl=ca.crl([102]), ca_cert=pem(ca.cert))
    _directory(exporter.answer, ca)
    status, body = get(served(program) + "/metrics")
    assert status == 200
    samples = [m for m in parse_metrics(body) if m.value is not None]
    standing = {m.labels["holder"]: (m.labels["status"], m.labels["serial"])
                for m in samples if m.name == "ipa_certificate_not_after_seconds"
                and m.labels["kind"] == "user"}
    assert standing == {"alice": ("valid", "101"), "bob": ("revoked", "102"),
                        "carol": ("expired", "103")}
    enabled = {m.labels["user"]: m.value for m in samples if m.name == "ipa_user_enabled"}
    assert enabled == {"alice": 1, "bob": 1, "carol": 0}
    by_name = {m.name: m for m in samples if not m.labels}
    assert by_name["ipa_crl_this_update_seconds"].value == int((NOW - DAY).timestamp())
    assert by_name["ipa_crl_next_update_seconds"].value == int((NOW + 7 * DAY).timestamp())
    sources = {m.labels["source"]: m.value for m in samples
               if m.name == "ipa_access_exporter_source_success"}
    assert sources == {"crl": 1, "ca_cert": 1}


def test_the_realm_ca_is_told_from_a_trust_anchor_by_having_issued_the_certificates(
        exporter, served, ca, tmp_path):
    other = Authority("Other Anchor")
    program = exporter(crl=ca.crl([]), ca_cert=pem(ca.cert) + pem(other.cert))
    _directory(exporter.answer, ca)
    _, body = get(served(program) + "/metrics")
    kinds = {m.labels["holder"]: m.labels["kind"] for m in parse_metrics(body)
             if m.name == "ipa_certificate_not_after_seconds" and m.labels["kind"] != "user"}
    assert kinds == {"CN=Example Realm CA": "ca", "CN=Other Anchor": "trust"}


def test_an_unreadable_crl_costs_the_revocation_but_not_the_scrape(
        exporter, served, ca, tmp_path):
    program = exporter(crl=b"unreadable", ca_cert=pem(ca.cert))
    _directory(exporter.answer, ca)
    status, body = get(served(program) + "/metrics")
    assert status == 200
    samples = [m for m in parse_metrics(body) if m.value is not None]
    states = {m.labels["holder"]: m.labels["status"] for m in samples
              if m.name == "ipa_certificate_not_after_seconds" and m.labels["kind"] == "user"}
    assert states == {"alice": "valid", "bob": "valid", "carol": "expired"}
    sources = {m.labels["source"]: m.value for m in samples
               if m.name == "ipa_access_exporter_source_success"}
    assert sources["crl"] == 0
    assert not any(m.name.startswith("ipa_crl_") for m in samples)


def test_a_failed_directory_search_fails_the_whole_scrape_with_500(
        exporter, served, ca, tmp_path):
    program = exporter(crl=ca.crl([]), ca_cert=pem(ca.cert))
    exporter.answer(USERS, {"rc": 49, "err": "ldap_bind: Invalid credentials (49)"})
    status, body = get(served(program) + "/metrics")
    assert status == 500
    assert "collection failed" in body and "ipa_user_enabled" not in body


def test_an_empty_directory_answer_is_not_a_failure(exporter, served, ca):
    """No such object is an empty tree, and the scrape still names its families."""
    program = exporter(crl=ca.crl([]), ca_cert=pem(ca.cert))
    status, body = get(served(program) + "/metrics")
    assert status == 200 and "# TYPE ipa_user_enabled gauge" in body


def test_health_and_an_unknown_path_answer_without_asking_the_directory(exporter, served):
    program = exporter()
    url = served(program)
    assert get(url + "/healthz") == (200, "ok\n")
    assert get(url + "/other")[0] == 404
