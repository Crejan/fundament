"""`fundament person invite` and `enrol`: the code on a terminal and nowhere else, and what enrol
refuses before a key is written. A site and persons that are invented, a store in memory, a clock
and a random source that are fixed; ssh-keygen makes the signatures, and the expected tags come
from openssl and from another HMAC than the command's."""

from __future__ import annotations

import base64
import io
import json
import os
import shutil
import subprocess
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest
import yaml
from cryptography import x509
from cryptography.hazmat.primitives import hashes, hmac, serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from secret_fakes import MemoryProvider, home_at

from fundament_cli import enrolment, person
from fundament_cli.converge.errors import Refused
from fundament_host import certs
from fundament_host.process import Result
from fundament_model import load_site
from fundament_model.mac_backup import mac_backup_findings
from fundament_model.secret_site import view
from fundament_secrets import Store, StoreConfig
from fundament_secrets.generators import (
    SshCa,
    SshKey,
    X509Ca,
    ssh_fingerprint,
    ssh_public_key,
)
from fundament_secrets.provider import AGENT_SESSION

ROOT = Path(__file__).resolve().parents[2]
SITES = ROOT / "tests" / "model" / "fixtures" / "sites"
NOW = datetime(2026, 11, 30, 12, 0, tzinfo=UTC)
# The fixed random source: the first code is bytes 0 to 9, the second 10 to 19.
CODE, KEY = "AAAQ-EAYE-AUDA-OCAJ", bytes(range(10))
SECOND_KEY, THIRD_KEY = bytes(range(10, 20)), bytes(range(20, 30))
SLOT = "person/carol/setup-code"
PURPOSES = ("confirmed", "automatic", "delegation", "connection")
ONE = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIqI4910CfGV/VLbLTy6XXLKZwm/HZQSG/N0iAG0D29c"
TWO = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIIE5dw6ofRdfVqNUZsNMfszLjYqRtO43ol32D1uPybOU"
BUNDLE = "pledge-setup-v1@procession"
REQUEST = "enrolment-v1@procession"


def tag(label: str, key: bytes, doc: bytes) -> bytes:
    made = hmac.HMAC(key, hashes.SHA256())
    made.update(label.encode() + b"\x00" + doc)
    return made.finalize()


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def line(data: dict) -> bytes:
    return json.dumps(data, separators=(",", ":")).encode()


def key_line(key) -> str:
    return key.public_key().public_bytes(
        serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()


def public() -> str:
    return key_line(ed25519.Ed25519PrivateKey.generate())


def bound_key() -> str:
    """The line of a bound key as a Mac's key hardware makes one: P-256."""
    return key_line(ec.generate_private_key(ec.SECP256R1()))


class Pki:
    """The VPN CA and the signer's intermediate of the site, made here, and the signing the
    signer's host does: a certificate for the names it is given, over the request's key, client
    usage only, with the chain the way `step ca sign` writes it. Whatever the model decides is
    the caller's."""

    def __init__(self) -> None:
        self.root_key, self.signer_key = (ec.generate_private_key(ec.SECP256R1())
                                          for _ in range(2))
        self.root = self._cert("site VPN CA", self.root_key, self.root_key.public_key(),
                               "site VPN CA", ca=True)
        self.intermediate = self._cert("site VPN signer", self.signer_key,
                                       self.signer_key.public_key(), "site VPN CA", ca=True,
                                       issuer_key=self.root_key)

    @staticmethod
    def _cert(subject, key, public, issuer, *, ca=False, issuer_key=None, names=(),
              start=NOW - timedelta(days=1), days=60):
        name = lambda cn: x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])  # noqa: E731
        built = (x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name(issuer))
                 .public_key(public).serial_number(x509.random_serial_number())
                 .not_valid_before(start).not_valid_after(start + timedelta(days=days))
                 .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
        if names:
            built = built.add_extension(x509.SubjectAlternativeName(
                [x509.RFC822Name(n) for n in names]), critical=False).add_extension(
                x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
        return built.sign(issuer_key or key, hashes.SHA256())

    def sign(self, login: str, csr_der: bytes, names: list[str]) -> list[str]:
        request = x509.load_der_x509_csr(csr_der)
        leaf = self._cert(login, self.signer_key, request.public_key(), "site VPN signer",
                          names=names, issuer_key=self.signer_key)
        return [c.public_bytes(serialization.Encoding.PEM).decode()
                for c in (leaf, self.intermediate)]

    @property
    def root_pem(self) -> bytes:
        return self.root.public_bytes(serialization.Encoding.PEM)


def vpn_request(person_name: str = "carol") -> tuple[ec.EllipticCurvePrivateKey, bytes]:
    """A new VPN key and the signing request the formats allow: one common name, no attribute."""
    key = ec.generate_private_key(ec.SECP256R1())
    csr = x509.CertificateSigningRequestBuilder().subject_name(x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, person_name)])).sign(key, hashes.SHA256())
    return key, csr.public_bytes(serialization.Encoding.DER)


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


@pytest.fixture(scope="module")
def pki() -> Pki:
    return Pki()


@pytest.fixture(scope="module")
def template(tmp_path_factory, pki) -> Path:
    """The site without a directory, with a broker, its pinned release, the three anchors and
    the VPN CA of the test's PKI."""
    site = tmp_path_factory.mktemp("sites") / "example-two"
    shutil.copytree(SITES / "example-two", site)
    services = yaml.safe_load((site / "services.yml").read_text())
    services["approvals"] = {
        "type": "approval-broker", "provided_by": {"host": "jump"},
        "params": {"release": {"path": "/srv/tools.tar.gz", "sha256": "0" * 64},
                   "client_release": {"tag": "v1.2.3", "sha256": "f" * 64}}}
    (site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    for ref, made in (("x509", X509Ca()), ("ssh", SshCa()), ("approvals", SshKey())):
        half = made.generate({})[1].public_half
        path = site / "public" / "site" / "ca" / f"{ref}.pub"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(half.rstrip(b"\n") + b"\n")
    (site / "public" / "site" / "ca" / "vpn.pub").write_bytes(pki.root_pem)
    with (site / "persons.yml").open("a") as handle:
        handle.write("# The end of the people.\n")
    return site


@pytest.fixture(scope="module")
def key_file(tmp_path_factory) -> Path:
    """The connection key of carol's machine, a throwaway."""
    path = tmp_path_factory.mktemp("keys") / "connection"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "", "-f", str(path)],
                   check=True)
    return path


class World:
    def __init__(self, site: Path, work: Path, key_file: Path, monkeypatch, capsys,
                 pki: Pki) -> None:
        self.site, self.work, self.key_file = site, work, key_file
        self.monkeypatch, self.capsys, self.pki = monkeypatch, capsys, pki
        self.provider = MemoryProvider()
        self.opened = 0
        self.plays: list[tuple[str, dict[str, str]]] = []
        # The signer's journal, one line per certificate it issued, and the serials it revoked.
        # A certificate of another person is in it from the start.
        self.journal = [self._logged(1, "dave")]
        self.revoked: set[int] = set()
        self.vpn_key, self.vpn_der = vpn_request()
        monkeypatch.setattr(person, "open_store", self._open)
        monkeypatch.setattr(person, "_run_play", self._play)

    @staticmethod
    def _logged(serial: int, login: str) -> str:
        return json.dumps({"serial": str(serial), "subject": login,
                           "valid-to": "2999-01-01T00:00:00Z"})

    def _play(self, path, playbook, extra, check, ask, at=None):
        """What the signer's host answers: the VPN CA of the test's PKI signs for the names
        the controller named, as `fundament-ca-sign` would have step-ca do, and logs it; the
        revocation is the host's own program run against that journal."""
        said = dict(pair.split("=", 1) for pair in extra)
        self.plays.append((playbook, said))
        assert playbook in (person.SIGN_PLAY, person.REVOKE_PLAY), "a local site asks no holder"
        if playbook == person.REVOKE_PLAY:
            return self._revoke(said)
        chain = self.pki.sign(said["person"], base64.b64decode(said["csr"]),
                              said["names"].split())
        serial = x509.load_pem_x509_certificate(chain[0].encode()).serial_number
        self.journal.append(self._logged(serial, said["person"]))
        return 0, {"stated": {"signer": {"vpn_signed": [{"chain": chain}]}}}

    def _revoke(self, said):
        """`identity.ca_revoke` for a person: the program of the signer's host over the journal
        above, its lines read as the play reads them."""
        def run(argv, **_):
            if argv[0] == "journalctl":
                return Result(0, "started\n" if "--until" in argv else "\n".join(self.journal),
                              "", False, True)
            serial = int(argv[3])  # step ca token|revoke SERIAL
            if argv[2] == "revoke":
                if serial in self.revoked:
                    return Result(1, "", "already revoked", False, True)
                self.revoked.add(serial)
            return Result(0, str(serial), "", False, True)

        self.monkeypatch.setattr(certs, "run", run)
        out = io.StringIO()
        with self.monkeypatch.context() as m:
            m.setattr("sys.stdout", out)
            code = certs.revoke_main(["--person", said["person"], "--except", said["keep_serial"],
                                      "--ca-url", "u", "--root", "r", "--provisioner", "p",
                                      "--key", "k", "--days", "30"])
        revoked = [n.removeprefix("revoked ") for n in out.getvalue().splitlines()
                   if n.startswith("revoked ")]
        return (0 if code in (0, certs.OPEN_LEDGER) else 1,
                {"stated": {"signer": {"ca_revoked": [{"revoked": revoked, "failed": []}]}}})

    @property
    def vpn_file(self) -> Path:
        return self.work / "carol-example-two.vpn"

    def _open(self, path, view):
        self.opened += 1
        return Store(replace(view, config=StoreConfig("memory", ())), {"memory": self.provider})

    def run(self, *argv: str, terminal: bool = True) -> tuple[int, str, str]:
        out = Terminal() if terminal else io.StringIO()
        with self.monkeypatch.context() as m:
            m.setattr("sys.stdout", out)
            code = person.main(list(argv))
        return code, out.getvalue(), self.capsys.readouterr().err

    def invite(self, *argv: str) -> dict:
        code, _out, err = self.run("invite", "--site", str(self.site), "carol", "--out",
                                   str(self.work), *argv)
        assert code == 0, err
        return self.bundle()

    @property
    def bundle_file(self) -> Path:
        return self.work / "carol-example-two.pledge"

    def bundle(self) -> dict:
        return json.loads(base64.b64decode(json.loads(self.bundle_file.read_bytes())["doc"]))

    def document(self, **changes) -> dict:
        """The request that answers the bundle written last."""
        doc = base64.b64decode(json.loads(self.bundle_file.read_bytes())["doc"])
        said = json.loads(doc)
        digest = hashes.Hash(hashes.SHA256())
        digest.update(doc)
        keys = {p: public() for p in PURPOSES[:3]}
        keys["connection"] = self.key_file.with_suffix(".pub").read_text().strip()
        asked = {"vpn_request": b64(self.vpn_der)} if "vpn" in said else {}
        if "backup" in said:
            asked["backup_key"] = bound_key()
        return {"v": 1, "type": "enrolment", "site": said["site"], "person": said["person"],
                "invite": said["invite"], "bundle": f"sha256:{digest.finalize().hex()}",
                "at": "2026-11-30T12:00:00Z", "keys": keys, **asked, **changes}

    def sign(self, doc: bytes, key: Path | None = None) -> bytes:
        return subprocess.run(
            ["ssh-keygen", "-q", "-Y", "sign", "-n", REQUEST, "-f", str(key or self.key_file)],
            input=doc, capture_output=True, check=True).stdout

    def request(self, doc: bytes | dict, *, key: bytes = KEY, label: str = REQUEST,
                signature: bytes | None = None) -> Path:
        doc = line(doc) if isinstance(doc, dict) else doc
        path = self.work / "carol.enrolment"
        path.write_bytes(line({"doc": b64(doc), "doc_sig": b64(signature or self.sign(doc)),
                               "mac": b64(tag(label, key, doc))}) + b"\n")
        return path

    def enrol(self, file: Path, *argv: str) -> tuple[int, str]:
        code, out, err = self.run("enrol", "--site", str(self.site), str(file), *argv,
                                  terminal=False)
        return code, out + err

    def state(self) -> tuple[bytes, dict]:
        return (self.site / "persons.yml").read_bytes(), dict(self.provider.data)

    def refuses(self, file: Path, why: str) -> None:
        before = self.state()
        code, said = self.enrol(file)
        assert code == 2 and why in said, said
        assert self.state() == before


@pytest.fixture
def world(template, key_file, tmp_path, monkeypatch, capsys, pki) -> World:
    home_at(monkeypatch, tmp_path)
    monkeypatch.delenv(AGENT_SESSION, raising=False)
    site = tmp_path / "example-two"
    shutil.copytree(template, site)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)  # enrol writes the VPN document into the working directory
    random = iter(range(256))
    monkeypatch.setattr("secrets.token_bytes", lambda n: bytes(next(random) for _ in range(n)))
    ids = iter(range(1, 256))
    monkeypatch.setattr("uuid.uuid4", lambda: UUID(int=next(ids), version=4))
    monkeypatch.setattr(person, "now", lambda: NOW)
    return World(site, work, key_file, monkeypatch, capsys, pki)


@pytest.fixture
def invited(world, template, monkeypatch) -> World:
    """carol has an open invitation; the model is loaded once, for what is refused before a
    key is written."""
    loaded = load_site(template)
    monkeypatch.setattr(person, "load_site", lambda path: loaded)
    world.invite()
    return world


# -- the formats -------------------------------------------------------------------------------


def test_the_bundle_has_the_formats_bytes_and_openssls_tag():
    said = {
        "release": {"sha256": f"sha256:{'0' * 62}ff", "tag": "v1.2.3"}, "ssh_ca": TWO,
        "broker": {"address": "broker.example.net:8443", "server_name": "broker.example.net"},
        "tls_root": "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n",
        "approvals_ca": ONE, "site": "moorhen", "person": "quill",
        "invite": "00000000-0000-4000-8000-00000000000a", "expires": "2026-12-07T12:00:00Z"}
    doc = enrolment.bundle_document(said)
    assert doc == (
        b'{"v":1,"type":"pledge-setup","site":"moorhen","person":"quill",'
        b'"invite":"00000000-0000-4000-8000-00000000000a","expires":"2026-12-07T12:00:00Z",'
        b'"broker":{"address":"broker.example.net:8443","server_name":"broker.example.net"},'
        b'"tls_root":"-----BEGIN CERTIFICATE-----\\nMIIB\\n-----END CERTIFICATE-----\\n",'
        b'"approvals_ca":"' + ONE.encode() + b'","ssh_ca":"' + TWO.encode() + b'",'
        b'"release":{"tag":"v1.2.3","sha256":"sha256:' + b"0" * 62 + b'ff"}}')
    assert enrolment.document_hash(doc) == (
        "sha256:2f25ecc009bd1ddc217f770738df8f9998519426072db5070f1a052be242e4d5")
    assert enrolment.bundle_file(doc, CODE) == (
        b'{"doc":"' + b64(doc).encode()
        + b'","mac":"vEhCGUX+CSlNThn4N+cU3fxCDFWhU9gZqTg/eBNkkIU="}\n')
    assert enrolment.tag(enrolment.REQUEST, CODE, doc).hex() == (
        "1e8e5825ad7e2642202d18d1c24f33ce7a1e3b9e5cf4f9097552c6f7ee6d0253")
    for member in ("vpn", "note"):  # no member the table does not have
        with pytest.raises(enrolment.Invalid, match="and no other"):
            enrolment.bundle_document({**said, member: "AAAA"})


def test_a_tag_of_one_kind_never_verifies_as_the_other(invited):
    invited.refuses(invited.request(invited.document(), label=BUNDLE), "the tag verifies under no")


# -- the code ----------------------------------------------------------------------------------


@pytest.mark.parametrize("verb", ["invite", "enrol", "status", "vpn-cert"])
def test_an_agent_session_is_refused_before_the_site_loads_and_the_store_opens(
        world, monkeypatch, verb):
    monkeypatch.setenv(AGENT_SESSION, "1")
    monkeypatch.setattr(person, "load_site", lambda path: pytest.fail("the site was loaded"))
    more = ["carol.csr"] if verb == "vpn-cert" else []
    code, out, err = world.run(verb, "--site", str(world.site), "carol", *more)
    assert (code, out, world.opened) == (2, "", 0)
    assert f"fundament person {verb} is the operator's" in err and f"{AGENT_SESSION}=1" in err


def test_the_code_reaches_no_pipe(world, monkeypatch):
    monkeypatch.setattr(person, "load_site", lambda path: pytest.fail("the site was loaded"))
    code, out, err = world.run("invite", "--site", str(world.site), "carol", "--out",
                               str(world.work), terminal=False)
    assert (code, out, world.opened) == (2, "", 0) and "only to a terminal" in err
    assert world.provider.data == {} and list(world.work.iterdir()) == []


def test_the_code_reaches_the_terminal_and_no_file_log_argument_or_environment(
        world, monkeypatch):
    started = []
    run = subprocess.run
    monkeypatch.setattr("subprocess.run", lambda *a, **k: started.append((a, k)) or run(*a, **k))
    code, out, err = world.run("invite", "--site", str(world.site), "carol", "--out",
                               str(world.work))
    assert code == 0 and out == f"{CODE}\n"
    file = world.bundle_file.read_bytes()
    assert list(world.work.iterdir()) == [world.bundle_file]
    document = world.request(world.document())
    said = world.enrol(document)
    assert said[0] == 0
    spoken = [err, said[1], file.decode(), base64.b64decode(json.loads(file)["doc"]).decode(),
              repr(started), repr(dict(os.environ))]
    for spelling in (CODE, CODE.replace("-", ""), KEY.hex(), repr(KEY)):
        assert not any(spelling in text or spelling.lower() in text for text in spoken)


def test_the_bundle_names_the_site_for_seven_days_and_the_slot_keeps_what_it_is_for(world):
    said = world.invite()
    assert (said["site"], said["person"], said["expires"]) == (
        "example-two", "carol", "2026-12-07T12:00:00Z")
    assert said["release"] == {"tag": "v1.2.3", "sha256": f"sha256:{'f' * 64}"}
    assert json.loads(world.provider.data[SLOT])["code"] == CODE
    assert list(said["vpn"]) == ["server", "remote_id", "client_ca", "domain", "signer"]


def test_a_bundle_names_the_key_exchange_only_where_the_pinned_pledge_reads_it(world):
    """A pledge refuses a bundle with a member it does not know: the member is written only
    where the site states that its pin reads it."""
    assert "key_exchange" not in world.invite()["vpn"]
    services = yaml.safe_load((world.site / "services.yml").read_text())
    services["approvals"]["params"]["client_release"]["reads_key_exchange"] = True
    (world.site / "services.yml").write_text(yaml.safe_dump(services, sort_keys=False))
    assert world.invite()["vpn"]["key_exchange"] == "classical"


def _deliver_backup(world, host_key: str = TWO, host: str = "far.provider.net") -> None:
    """The provider states a Mac's backup target and carol's Mac is to be backed up; its host is
    a real one by default, as the example names are refused."""
    block = (f"    person_backups:\n      account: \"mac-{{login}}\"\n      path: restic\n"
             f"      host_key: \"{host_key}\"\n      fresh_within_hours: 72\n"
             "      stale_after_hours: 168\n")
    text = (world.site / "site.yml").read_text().replace("far.example.net", host)
    (world.site / "site.yml").write_text(text.replace("    snapshot_ttl: 30d\n",
                                                      "    snapshot_ttl: 30d\n" + block))
    persons = (world.site / "persons.yml").read_text()
    (world.site / "persons.yml").write_text(persons.replace(
        "  login: key+password\n  root: true\n", "  login: key+password\n  root: true\n"
        "  mac_backup: {}\n"))


def test_a_bundle_takes_a_backup_account_that_starts_with_a_digit(world):
    _deliver_backup(world)
    text = (world.site / "site.yml").read_text()
    (world.site / "site.yml").write_text(text.replace('"mac-{login}"', '"9-{login}"'))
    assert world.invite()["backup"]["user"] == "9-carol"


def test_a_persons_bundle_names_their_backup_target_only_where_the_site_delivers_it(world):
    assert "backup" not in world.invite()  # the provider states none
    assert json.loads(world.provider.data[SLOT])["backup"] == "no"
    _deliver_backup(world)
    said = world.invite()
    assert said["backup"] == {
        "host": "far.provider.net", "port": 22, "user": "mac-carol", "path": "restic",
        "host_key": TWO, "fresh_within_hours": 72, "stale_after_hours": 168}
    assert list(said)[-2:] == ["vpn", "backup"]
    assert json.loads(world.provider.data[SLOT])["backup"] == "yes"
    # dave states no Mac: the site delivers it to nobody else.
    code, _out, err = world.run("invite", "--site", str(world.site), "dave", "--out",
                                str(world.work))
    assert code == 0, err
    other = json.loads(base64.b64decode(
        json.loads((world.work / "dave-example-two.pledge").read_bytes())["doc"]))
    assert "backup" not in other


def test_an_invitation_never_carries_a_placeholder_backup_target(world):
    _deliver_backup(world, host="far.example.net")
    site = load_site(world.site)
    with pytest.raises(Refused, match=r"carol.*far-box.*far\.example\.net.*documentation or "
                                      r"example name.*providers\.far-box"):
        person.backup_member(site, site.persons["carol"])
    assert person.backup_member(site, site.persons["dave"]) is None  # no mac_backup: as before


def test_a_new_invitation_voids_the_one_before(invited):
    first = invited.request(invited.document()).read_bytes()
    invited.invite()
    again = invited.work / "first.enrolment"
    again.write_bytes(first)
    invited.refuses(again, "the tag verifies under no open invitation")
    assert list(invited.provider.data) == [SLOT]


# -- enrol: refusals, none of which changes anything -------------------------------------------


def test_a_wrong_code_refuses_before_the_document_is_read(invited, monkeypatch):
    for read in ("read_document", "verify"):
        monkeypatch.setattr(enrolment, read, lambda *a: pytest.fail("the document was read"))
    invited.refuses(invited.request(b"not JSON", key=SECOND_KEY), "the tag verifies under no")


@pytest.mark.parametrize(("member", "value"), [
    ("site", "other"), ("person", "dave"), ("invite", "00000000-0000-4000-8000-0000000000ff"),
    ("bundle", f"sha256:{'0' * 64}")])
def test_a_request_for_another_invitation_is_refused(invited, member, value):
    # A request of another person carries a signing request that is theirs: the form is checked
    # before whose request it is.
    asked = {"vpn_request": b64(vpn_request("dave")[1])} if member == "person" else {}
    invited.refuses(invited.request(invited.document(**{member: value}, **asked)),
                    f"the request's {member} is not the one its code was made for")


def test_a_request_is_refused_from_the_moment_its_invitation_ends(invited, monkeypatch):
    monkeypatch.setattr(person, "now", lambda: NOW + timedelta(days=7))
    invited.refuses(invited.request(invited.document()), "the invitation ended")


def test_enrol_refuses_a_disabled_person(invited, monkeypatch):
    loaded = load_site(invited.site)
    left = replace(loaded.persons["carol"], enabled=False, left="2026-11-29")
    gone = replace(loaded, persons={**loaded.persons, "carol": left})
    monkeypatch.setattr(person, "load_site", lambda path: gone)
    invited.refuses(invited.request(invited.document()), "carol: not enabled")


def test_one_key_under_two_purposes_is_refused(invited):
    keys = invited.document()["keys"]
    keys["automatic"] = keys["confirmed"]
    invited.refuses(invited.request(invited.document(keys=keys)), "four different keys")


def test_the_signature_is_the_connection_keys_own_and_carries_no_certificate(invited):
    doc = line(invited.document())
    other, ca = invited.work / "other", invited.work / "ca"
    for path in (other, ca):
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(path)],
                       check=True)
    for path in (other, ca):
        invited.refuses(invited.request(doc, signature=invited.sign(doc, path)),
                        "the signature does not verify")
    mine = invited.work / "mine"
    shutil.copy(invited.key_file, mine)
    shutil.copy(invited.key_file.with_suffix(".pub"), mine.with_suffix(".pub"))
    subprocess.run(["ssh-keygen", "-q", "-s", str(ca), "-I", "x", "-n", "carol",
                    str(mine.with_suffix(".pub"))], check=True)
    certified = invited.sign(doc, invited.work / "mine-cert.pub")
    invited.refuses(invited.request(doc, signature=certified), "the signature does not verify")


@pytest.mark.parametrize(("change", "why"), [
    (lambda d: d[:-1] + b',"v":1}', "a member twice"),
    (lambda d: d.replace(b'"keys":{', b'"keys":{"confirmed":"x",'), "a member twice"),
    (lambda d: d[:-1] + b',"note":"x"}', "and no other"),
    (lambda d: d.replace(b'"at":"2026-11-30T12:00:00Z",', b""), "with the members v, type"),
    (lambda d: d.replace(b'"v":1', b'"v":true'), "the member v"),
    (lambda d: d.replace(b'"confirmed":"ssh-ed25519 ', b'"confirmed":"ssh-ed25519  '),
     "keys.confirmed"),
    (lambda d: d.replace(b'"person":"carol"', b'"person":"../carol"'), "the member person"),
    (lambda d: d.replace(b'"carol"', b'"carol\\u0000"'), "the member person"),
    (lambda d: b"[" * 4000, "not JSON"),
    (lambda d: d + b" " * 4096, "more than 4096 bytes"),
])
def test_a_document_is_read_strictly(invited, change, why):
    invited.refuses(invited.request(change(line(invited.document()))), why)


def test_the_file_is_a_bounded_regular_file_and_no_link(invited, tmp_path):
    file = invited.request(invited.document())
    link = tmp_path / "link.enrolment"
    link.symlink_to(file)
    invited.refuses(link, "never a link")
    file.write_bytes(file.read_bytes() + b" " * enrolment.MAX_FILE)
    invited.refuses(file, "more than 16384 bytes")


def test_a_key_the_site_holds_already_leaves_the_file_and_the_code_as_they_were(world):
    world.invite()
    document = world.document()
    persons = yaml.safe_load((world.site / "persons.yml").read_text())
    persons["dave"]["approval_keys"] = {
        p: {"key": document["keys"]["confirmed"] if p == "automatic" else public()}
        for p in PURPOSES}
    (world.site / "persons.yml").write_text(yaml.safe_dump(persons, sort_keys=False))
    world.refuses(world.request(document), "the site does not load with these keys")


# -- enrol: what it does -----------------------------------------------------------------------


def test_enrol_writes_the_four_keys_and_takes_an_invitation_once(world):
    world.invite()
    document = world.document()
    file = world.request(document)
    code, said = world.enrol(file)
    assert code == 0, said
    loaded = load_site(world.site).persons["carol"]
    assert {p: r.key for p, r in loaded.approval_keys.items()} == document["keys"]
    assert {r.verified_on for r in loaded.approval_keys.values()} == {None}
    text = (world.site / "persons.yml").read_text()
    assert text.endswith("# The end of the people.\n") and "&id" not in text
    assert world.provider.data == {}
    world.refuses(file, "a request that was taken already")


def _dates(world: World) -> dict[str, str | None]:
    rows = load_site(world.site).persons["carol"].approval_keys
    return {p: r.verified_on for p, r in rows.items()}


def test_a_repeated_enrolment_of_the_keys_held_leaves_persons_yml_byte_for_byte(world):
    world.invite()
    keys = world.document()["keys"]
    assert world.enrol(world.request(world.document(keys=keys)), "--in-person")[0] == 0
    # A spelling the editor would normalise: a write of any kind shows.
    persons = world.site / "persons.yml"
    persons.write_text(persons.read_text().replace("{key: ", "{ key: "))
    before = persons.read_bytes()
    assert b"{ key: " in before
    world.invite()
    code, said = world.enrol(world.request(world.document(keys=keys), key=SECOND_KEY))
    assert code == 0, said
    assert persons.read_bytes() == before and world.provider.data == {}
    assert [p for p in PURPOSES if f"{p}: SHA256:" in said] == list(PURPOSES)
    last = said.splitlines()[-1]
    assert "nothing changed in persons.yml" in last and "still what makes new certificates" in last


def test_a_changed_key_alone_loses_its_date_and_in_person_dates_all_four(world, monkeypatch):
    world.invite()
    keys = world.document()["keys"]
    assert world.enrol(world.request(world.document(keys=keys)), "--in-person")[0] == 0
    world.invite()
    keys = {**keys, "delegation": public()}
    code, said = world.enrol(world.request(world.document(keys=keys), key=SECOND_KEY))
    assert code == 0, said
    rows = load_site(world.site).persons["carol"].approval_keys
    assert {p: r.key for p, r in rows.items()} == keys
    assert _dates(world) == {p: None if p == "delegation" else "2026-11-30" for p in PURPOSES}
    monkeypatch.setattr(person, "now", lambda: NOW + timedelta(days=1))
    world.invite()
    code, said = world.enrol(world.request(world.document(keys=keys), key=THIRD_KEY),
                             "--in-person")
    assert code == 0, said
    assert _dates(world) == dict.fromkeys(PURPOSES, "2026-12-01")


# -- enrol: a Mac's backup key -----------------------------------------------------------------


def _mac(world: World) -> str | None:
    return load_site(world.site).persons["carol"].mac_backup.key


def test_a_macs_backup_key_enters_the_model_only_through_a_verified_enrolment(world):
    _deliver_backup(world)
    world.invite()
    document = world.document()
    bound = document["backup_key"]
    # The tag and the signature are over the document, the member with it.
    world.refuses(world.request(document, key=SECOND_KEY), "under no open invitation")
    world.refuses(world.request({**document, "backup_key": bound_key()},
                                signature=world.sign(line(document))),
                  "the signature does not verify")
    for other, why in (
            (public(), "backup_key is not a key line `ecdsa-sha2-nistp256"),
            (f"{bound} laptop", "backup_key is not a key line"),
            (key_line(world.vpn_key), "backup_key is the key of vpn_request")):
        world.refuses(world.request({**document, "backup_key": other}), why)
    keys = {**document["keys"], "delegation": bound}
    world.refuses(world.request({**document, "keys": keys}), "backup_key is one of the four")
    without = {name: said for name, said in document.items() if name != "backup_key"}
    world.refuses(world.request(without), "the request has no backup_key")
    # A key the site holds as another's approval key.
    persons = (world.site / "persons.yml").read_bytes()
    data = yaml.safe_load(persons)
    taken = bound_key()
    data["dave"]["approval_keys"] = {p: {"key": taken if p == "confirmed" else public()}
                                     for p in PURPOSES}
    (world.site / "persons.yml").write_text(yaml.safe_dump(data, sort_keys=False))
    world.refuses(world.request({**document, "backup_key": taken}),
                  "the site does not load with these keys")
    (world.site / "persons.yml").write_bytes(persons)
    assert _mac(world) is None and mac_backup_findings(load_site(world.site))

    code, said = world.enrol(world.request(document))
    assert code == 0, said
    assert _mac(world) == bound and not mac_backup_findings(load_site(world.site))
    fingerprint = ssh_fingerprint(ssh_public_key(bound))
    assert f"mac_backup.key: {fingerprint}" in said and "at the provider" in said
    assert (world.site / "persons.yml").read_text().endswith("# The end of the people.\n")


def test_a_mac_backup_key_the_row_states_is_never_replaced(world):
    _deliver_backup(world)
    world.invite()
    first = world.document()
    assert world.enrol(world.request(first))[0] == 0
    held = (world.site / "persons.yml").read_bytes()

    world.invite()
    other = world.document(keys=first["keys"])
    world.refuses(world.request(other, key=SECOND_KEY),
                  f"mac_backup.key ({ssh_fingerprint(ssh_public_key(first['backup_key']))}) is "
                  "another key")
    again = {**other, "backup_key": first["backup_key"]}
    code, said = world.enrol(world.request(again, key=SECOND_KEY))
    assert code == 0, said
    assert (world.site / "persons.yml").read_bytes() == held and "at the provider" not in said

    # Taken out of the row by hand, the next request's key is written.
    (world.site / "persons.yml").write_bytes(
        held.replace(f"{{key: {first['backup_key']}}}".encode(), b"{}"))
    world.invite()
    new = world.document(keys=first["keys"])
    code, said = world.enrol(world.request(new, key=THIRD_KEY))
    assert code == 0, said
    assert _mac(world) == new["backup_key"]


def test_a_request_and_a_row_that_disagree_about_a_mac_backup_are_refused(world):
    persons = world.site / "persons.yml"
    without_row = persons.read_text()
    _deliver_backup(world)
    with_row = persons.read_text()

    persons.write_text(without_row)
    world.invite()
    plain = world.document()
    world.refuses(world.request({**plain, "backup_key": bound_key()}),
                  "has no backup member")
    persons.write_text(with_row)
    world.refuses(world.request(plain), "its bundle was made before the row did")

    world.invite()
    document = world.document()
    persons.write_text(without_row)
    world.refuses(world.request(document, key=SECOND_KEY), "carol's row states no mac_backup")


def test_the_slot_is_the_persons_alone_and_no_gate_asks_for_it(template):
    from fundament_model.secret_slots import host_slots, run_slots

    site = load_site(template)
    slots = {d.ref: d.slot for d in view(site, template).slots}
    assert (slots[SLOT].kind, slots[SLOT].required) == ("record", False)
    assert SLOT not in run_slots(site, site.hosts)
    assert not any(SLOT in host_slots(site, host) for host in site.hosts)


PLAYBOOKS = ROOT / "collections/ansible_collections/fundament/identity/playbooks"
# What the status play and its task files may use: reads, and the facts and stats that carry
# the answer.
READS = {"assert", "set_fact", "set_stats", "add_host", "include_tasks", "getent", "stat", "find",
         "slurp", "command", "uri", "workspace_person", "fail"}


def _modules(node):
    """(module short name, its task) for every task of a parsed task list."""
    if isinstance(node, list):
        for item in node:
            yield from _modules(item)
    elif isinstance(node, dict):
        if "leaver_end" in str(node.get("when", "")):
            return  # the offboarding's own steps; status never sets leaver_end
        for key, value in node.items():
            if key.startswith(("ansible.builtin.", "fundament.")):
                yield key.rsplit(".", 1)[1], node
            elif isinstance(value, list):
                yield from _modules(value)


def test_status_writes_nothing(world, monkeypatch):
    files = [PLAYBOOKS / "person_status.yml", PLAYBOOKS / "tasks/leaver.yml",
             PLAYBOOKS / "tasks/find_certificates.yml",
             *sorted(f for f in (PLAYBOOKS / "tasks/leaver").glob("*.yml")
                     if f.name != "idp_end.yml")]
    assert len(files) > 3
    for path in files:
        for module, task in _modules(yaml.safe_load(path.read_text())):
            where = f"{path.name}: {task.get('name')}"
            # The one thing written: the ticket of the read of the directory's CA, removed after.
            if path.name == "directory_certificate.yml" and (
                    module == "tempfile"
                    or module == "file" and task["ansible.builtin.file"]["state"] == "absent"):
                continue
            assert module in READS, f"{where}: {module} is no read"
            if module == "command":
                # find_certificates.yml is shared with the revocation; status marks its include.
                assert task.get("changed_when") is False and (
                    task.get("check_mode") is False or path.name == "find_certificates.yml"), where
            if module == "uri":
                body = task["ansible.builtin.uri"]
                assert body.get("method", "GET") == "GET" or "/openid-connect/token" in str(
                    body["url"]), where
            if module == "workspace_person":
                assert task["fundament.identity.workspace_person"]["action"] == "status", where
    # The command writes no file of the site and puts nothing into the store.
    from fundament_cli.converge import play as plays

    def stub(args, facts):
        facts["play"] = {"stated": {}, "recap": {}}
        return 0

    monkeypatch.setattr(plays, "play", stub)
    monkeypatch.setattr(person.cli, "run_verb", lambda body, verb, ask: body({}))
    tree = {p: p.read_bytes() for p in world.site.rglob("*") if p.is_file()}
    code, out, _err = world.run("status", "--site", str(world.site), "carol", "--json",
                                terminal=False)
    assert code == 1 and json.loads(out)
    assert {p: p.read_bytes() for p in world.site.rglob("*") if p.is_file()} == tree
    assert world.provider.data == {}


def test_offboard_refuses_an_enabled_row(world, monkeypatch):
    from fundament_cli.converge import play as plays

    def never(args, facts):
        raise AssertionError("a play started for an enabled person")

    monkeypatch.setattr(plays, "play", never)
    monkeypatch.setattr(person.cli, "run_verb", lambda body, verb, ask: body({}))
    for argv in (("offboard", "--site", str(world.site), "carol"),
                 ("offboard", "--site", str(world.site), "carol", "--check")):
        code, _out, err = world.run(*argv, terminal=False)
        assert code == 2 and "enabled" in err, err
    code, _out, err = world.run("offboard", "--site", str(world.site), "nobody", terminal=False)
    assert code == 2, err


# -- enrol: the VPN certificate ----------------------------------------------------------------


def _identities(world: World) -> set[str]:
    domain = f"vpn.{load_site(world.site).info.base_domain}"
    # `remote` is no IPsec segment of the fixture's appliance: only `roam` takes certificates.
    return {f"carol@roam.{domain}"}


def _names(document: dict) -> list[str]:
    leaf = x509.load_pem_x509_certificate(document["chain"][0].encode())
    return leaf.extensions.get_extension_for_class(
        x509.SubjectAlternativeName).value.get_values_for_type(x509.RFC822Name)


def test_enrol_has_the_signer_sign_the_request_and_writes_the_document_before_the_keys(world):
    world.invite()
    code, said = world.enrol(world.request(world.document()), "--out", str(world.work))
    assert code == 0, said
    assert [p for p, _ in world.plays] == [person.SIGN_PLAY, person.REVOKE_PLAY]
    raw = world.vpn_file.read_bytes()
    assert raw.endswith(b"\n") and raw.count(b"\n") == 1 and len(raw) <= enrolment.MAX_FILE
    document = json.loads(raw)
    assert list(document) == ["v", "type", "site", "person", "chain"]
    assert (document["v"], document["type"], document["site"], document["person"]) == (
        1, "vpn-certificate", "example-two", "carol")
    # F5: exactly <login>@<segment>.<vpn.domain>, lower case, beside the person's mail.
    identities = {n for n in _names(document) if "@" in n and ".vpn." in n}
    assert identities == _identities(world)
    assert all(n == n.lower() for n in identities)
    leaf = x509.load_pem_x509_certificate(document["chain"][0].encode())
    assert leaf.public_key().public_numbers() == world.vpn_key.public_key().public_numbers()
    assert "approval_keys" in (world.site / "persons.yml").read_text()


def _valid(world: World, login: str) -> set[int]:
    """The serials the signer logged for the login that its CRL does not name."""
    return {int(json.loads(entry)["serial"]) for entry in world.journal
            if json.loads(entry)["subject"] == login} - world.revoked


def test_a_replaced_machine_holds_no_valid_vpn_certificate(world):
    world.invite()
    assert world.enrol(world.request(world.document()))[0] == 0
    (first,) = _valid(world, "carol")
    # The new machine: its own VPN key, its own request.
    world.vpn_key, world.vpn_der = vpn_request()
    world.invite()
    code, said = world.enrol(world.request(world.document(), key=SECOND_KEY), "--out",
                             str(world.work))
    assert code == 0, said
    document = json.loads(world.vpn_file.read_bytes())
    held = x509.load_pem_x509_certificate(document["chain"][0].encode())
    assert first in world.revoked
    assert _valid(world, "carol") == {held.serial_number}
    assert held.public_key().public_numbers() == world.vpn_key.public_key().public_numbers()
    assert _valid(world, "dave") == {1}


def test_a_person_no_segment_admits_gets_the_keys_and_no_document(world):
    world.invite()
    persons = yaml.safe_load((world.site / "persons.yml").read_text())
    persons["carol"]["groups"] = ["team"]
    (world.site / "persons.yml").write_text(yaml.safe_dump(persons, sort_keys=False))
    code, said = world.enrol(world.request(world.document()))
    assert code == 0, said
    assert world.plays == [] and not world.vpn_file.exists()
    assert "no vpn segment admits them" in said
    assert "approval_keys" in (world.site / "persons.yml").read_text()


def test_a_signer_that_does_not_sign_refuses_before_anything_is_written(world):
    world.invite()
    world.monkeypatch.setattr(person, "_run_play", lambda *a: (1, {}))
    world.refuses(world.request(world.document()), "the online signer did not sign")
    assert not world.vpn_file.exists() and SLOT in world.provider.data


def test_a_certificate_that_names_other_identities_than_the_model_is_not_written(world):
    world.invite()
    world.pki.sign, signed = (lambda login, der, names: signed(login, der, [*names, "carol@db."
                              f"remote.vpn.{load_site(world.site).info.base_domain}"]),
                              world.pki.sign)
    try:
        world.refuses(world.request(world.document()), "not the ones the model names")
    finally:
        world.pki.sign = signed
    assert not world.vpn_file.exists()


def test_a_request_without_vpn_request_answering_a_bundle_with_a_vpn_is_refused(world):
    world.invite()
    doc = world.document()
    del doc["vpn_request"]
    world.refuses(world.request(doc), "vpn_request is there exactly when")


def test_where_a_directory_holds_the_memberships_it_is_asked_and_no_answer_is_no_signature(
        world):
    world.invite()
    world.monkeypatch.setattr(person, "backend", lambda site: "directory")
    asked = []

    def answer(path, playbook, extra, check, ask, at=None):
        asked.append(playbook)
        if playbook == person.GROUPS_PLAY:
            return 0, {"stated": {"dir": {"vpn_member_of": [
                {"login": "carol", "failed": "ldapsearch failed: unreachable"}]}}}
        raise AssertionError("nothing is signed without the holder's answer")

    world.monkeypatch.setattr(person, "_run_play", answer)
    world.refuses(world.request(world.document()), "gave no answer")
    assert asked == [person.GROUPS_PLAY]


# -- vpn-cert: the first certificate, without an enrolment -------------------------------------


def _request_file(world: World, der: bytes) -> Path:
    path = world.work / "carol.csr"
    path.write_bytes(x509.load_der_x509_csr(der).public_bytes(serialization.Encoding.PEM))
    return path


def _vpn_cert(world: World, request: Path) -> tuple[int, str]:
    code, out, err = world.run("vpn-cert", "--site", str(world.site), "carol", str(request),
                               terminal=False)
    return code, out + err


def test_a_site_with_a_ca_service_gives_a_first_vpn_certificate_without_an_enrolment(world):
    """The cloud start's step: a request file, signed at the online signer for the identities
    the model names, with no invitation, no pledge and no store."""
    code, said = _vpn_cert(world, _request_file(world, world.vpn_der))
    assert code == 0, said
    assert [p for p, _ in world.plays] == [person.SIGN_PLAY] and world.opened == 0
    written = world.work / "carol-example-two.pem"
    leaf, intermediate = x509.load_pem_x509_certificates(written.read_bytes())
    assert leaf.public_key().public_numbers() == world.vpn_key.public_key().public_numbers()
    leaf.verify_directly_issued_by(intermediate)
    intermediate.verify_directly_issued_by(x509.load_pem_x509_certificate(world.pki.root_pem))
    names = leaf.extensions.get_extension_for_class(
        x509.SubjectAlternativeName).value.get_values_for_type(x509.RFC822Name)
    assert _identities(world) <= set(names)
    assert (world.work / "site-ca.pem").read_text() == load_site(world.site).site_ca_cert


def test_a_request_that_is_not_the_persons_or_not_signed_by_the_signer_writes_nothing(world):
    code, said = _vpn_cert(world, _request_file(world, vpn_request("alice")[1]))
    assert code == 2 and "subject" in said and world.plays == [], said
    world.monkeypatch.setattr(person, "_run_play", lambda *a: (1, {}))
    code, said = _vpn_cert(world, _request_file(world, world.vpn_der))
    assert code == 2 and "did not sign" in said, said
    assert not list(world.work.glob("*.pem"))
