"""The DCV token verifier: who may attach to a seat is decided here.

DCV asks http://127.0.0.1:<port>/verify with the token a client presented,
and the answer names the Linux user the session then belongs to. The port is
loopback, which keeps the network out and every local user in - so the cases
are the ways a local user, or a damaged reservation file, could make the
daemon answer anything but a clean denial.
"""

import importlib.machinery
import importlib.util
import io
import json
import pathlib
import time

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
ROLES = ROOT / "collections/ansible_collections/fundament/workstation/roles"
SCRIPT = ROLES / "dcv_server/files/_fundament-token-verifier"
UNIT = ROLES / "dcv_server/templates/fundament-token-verifier.service.j2"
TOKEN = "3f9c2a71d0e84b5f"


def _load():
    loader = importlib.machinery.SourceFileLoader("fundament_token_verifier", str(SCRIPT))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("fundament_token_verifier", loader))
    loader.exec_module(module)
    return module


verifier = _load()


@pytest.fixture
def reservation(tmp_path, monkeypatch):
    """Writes the reservation file the claim helper would, and aims the
    verifier at it."""
    path = tmp_path / "reservation.json"
    monkeypatch.setattr(verifier, "RESERVATION_FILE", str(path))

    def write(content=None, **fields):
        if content is None:
            content = json.dumps({"user": "person", "host": "desk1", "expires": time.time() + 600,
                                  "token": TOKEN, **fields})
        path.write_text(content)
        return path
    return write


# --- the decision -----------------------------------------------------------

def test_the_reserved_token_names_its_user(reservation):
    reservation()
    assert verifier.verify_token(TOKEN) == ("person", None)


@pytest.mark.parametrize("fields,token,error", [
    ({}, "", "missing token"),
    ({}, "another-token", "token does not match reservation"),
    ({}, TOKEN[:-1], "token does not match reservation"),
    ({"expires": 1}, TOKEN, "connect token expired - re-run fundament-claim-seat for a fresh URL"),
    ({"token": ""}, TOKEN, "reservation has no token"),
    ({"user": ""}, TOKEN, "reservation has no user"),
])
def test_everything_else_is_a_denial_with_its_reason(reservation, fields, token, error):
    reservation(**fields)
    assert verifier.verify_token(token) == (None, error)


def test_no_reservation_file_is_no_reservation(reservation):
    assert verifier.verify_token(TOKEN) == (None, "no active reservation")


def test_a_token_that_is_not_ascii_is_a_denial_and_not_a_crash(reservation):
    """hmac.compare_digest raises TypeError on a str outside ASCII. The token
    is whatever a client sent, so any local user could make every such
    request die in a traceback with no answer for DCV."""
    reservation()
    assert verifier.verify_token("tökën") == (None, "token does not match reservation")


@pytest.mark.parametrize("content", [
    "[]", '["person"]', '"person"', "42", "null", "{ not json", "",
    json.dumps({"user": "person", "token": TOKEN, "expires": "tomorrow"}),
    json.dumps({"user": "person", "token": TOKEN, "expires": None}),
    json.dumps({"user": "person", "token": TOKEN, "expires": True}),
    json.dumps({"user": "person", "token": 12345, "expires": 9999999999}),
    json.dumps({"user": ["person"], "token": TOKEN, "expires": 9999999999}),
], ids=["empty list", "list", "string", "number", "null", "not json", "empty file", "expires a string",
        "expires null", "expires a boolean", "token a number", "user a list"])
def test_a_reservation_that_is_not_what_the_helper_writes_is_a_denial(reservation, content):
    """Each raised out of the request thread: a JSON list has no .get, a
    string does not compare with a clock. Fail closed, with an answer."""
    reservation(content)
    user, error = verifier.verify_token(TOKEN)
    assert user is None and error


def test_a_reservation_that_cannot_be_read_is_a_denial_and_is_logged(tmp_path, monkeypatch, caplog):
    """Only a missing file was caught. EACCES - or, as here, a directory where
    the file should be - raised out of the handler."""
    monkeypatch.setattr(verifier, "RESERVATION_FILE", str(tmp_path))
    with caplog.at_level("ERROR"):
        assert verifier.verify_token(TOKEN) == (None, "no active reservation")
    assert "is not readable" in caplog.text


# --- over HTTP, through the real handler -------------------------------------

class Connection:
    """Enough of a socket for one request."""

    def __init__(self, sent):
        self.sent, self.received, self.timeout = sent, b"", None

    def makefile(self, *_a, **_kw):
        return io.BytesIO(self.sent)

    def sendall(self, data):
        self.received += data

    def settimeout(self, seconds):
        self.timeout = seconds


def post(body, path="/verify", length=None):
    body = body.encode() if isinstance(body, str) else body
    head = "POST %s HTTP/1.0\r\nContent-Length: %s\r\n\r\n" % (path, len(body) if length is None else length)
    connection = Connection(head.encode() + body)
    verifier.Verifier(connection, ("127.0.0.1", 1), None)
    head, _, answer = connection.received.partition(b"\r\n\r\n")
    return int(head.split()[1]), answer.decode(), connection


def form(token=TOKEN):
    return "sessionId=console&authenticationToken=%s&clientAddress=10.0.0.7" % token


def test_dcv_gets_the_xml_it_expects(reservation):
    reservation()
    assert post(form())[:2] == (200, '<auth result="yes"><username>person</username></auth>')
    assert post(form("wrong"))[:2] == \
        (200, '<auth result="no"><message>token does not match reservation</message></auth>')


def test_a_user_name_cannot_write_xml_into_the_answer(reservation):
    """The name went into the answer unescaped. The file is root's, so this
    is the second line of defence and not the first - but the element DCV
    reads the session owner from should not be for a name to restructure."""
    reservation(user="max</username><username>root")
    status, answer, _ = post(form())
    assert status == 200
    assert answer == '<auth result="yes"><username>max&lt;/username&gt;&lt;username&gt;root</username></auth>'


def test_a_denial_is_a_warning_and_a_grant_is_not(reservation, caplog):
    """`journalctl -u fundament-token-verifier -p warning` is the list of refused
    attempts. It was empty: basicConfig wrote every line bare."""
    reservation()
    with caplog.at_level("INFO"):
        post(form())
        post(form("wrong"))
    assert [record.levelname for record in caplog.records] == ["INFO", "WARNING"]
    assert "auth DENIED: token does not match reservation session='console' client='10.0.0.7'" in caplog.text
    assert TOKEN not in caplog.text and "wrong" not in caplog.text


def test_a_newline_in_what_the_caller_sent_does_not_become_a_journal_entry(reservation, caplog):
    """sessionId and clientAddress come out of a POST any local user can make.
    Written with %s, a newline in one of them started a second line, and the
    journal handler gives every line its own priority marker: one denied
    request left a well-formed `auth OK: user=root` entry under the unit's
    tag. The record of who attached to a seat was anyone's to write."""
    reservation()
    forged = "console%0Aauth+OK%3A+user%3Droot+session%3Dconsole+client%3D10.0.0.9"
    with caplog.at_level("INFO"):
        post("sessionId=%s&authenticationToken=wrong&clientAddress=x%%0Ay" % forged)
    record, = caplog.records
    message = record.getMessage()
    assert "\n" not in message
    assert message.startswith("auth DENIED: token does not match reservation session='console\\nauth OK: user=root")
    assert message.endswith("client='x\\ny'")


@pytest.mark.parametrize("expires", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_an_expiry_that_is_no_point_in_time_is_a_denial(reservation, expires):
    """Python's json reads all four, and `nan < now` is false: the token
    verified as never expiring."""
    reservation('{"user": "person", "token": "%s", "expires": %s}' % (TOKEN, expires))
    assert verifier.verify_token(TOKEN) == (None, "reservation has no usable expiry")


def test_a_lone_surrogate_gets_an_answer_and_not_a_dropped_connection(reservation):
    """json decodes "\\ud800" to a lone surrogate, which does not encode as
    UTF-8: in the token it raised out of the comparison, in the user name out
    of the reply. DCV got no XML either way."""
    reservation('{"user": "person", "token": "\\ud800", "expires": 9999999999}')
    assert post(form())[:2] == (200, '<auth result="no"><message>token does not match reservation</message></auth>')
    assert post(form("%ED%A0%80"))[0] == 200
    reservation('{"user": "max\\ud800", "token": "%s", "expires": 9999999999}' % TOKEN)
    status, answer, _ = post(form())
    assert status == 200 and answer == '<auth result="yes"><username>max&#55296;</username></auth>'


@pytest.mark.parametrize("length,status", [("many", 400), ("-1", 400), (str(10 ** 12), 413), ("8193", 413)])
def test_a_length_that_is_a_lie_is_refused_before_anything_is_read(reservation, length, status):
    """`int()` on the header raised, and a large number was read: any local
    user could hold a thread, and memory, for as long as they kept sending."""
    reservation()
    assert post(form(), length=length)[0] == status


def test_a_peer_that_says_nothing_is_timed_out():
    assert post(form())[2].timeout == 30


def test_only_the_one_path_answers(reservation):
    reservation()
    assert post(form(), path="/")[0] == 404


# --- the unit and the role ---------------------------------------------------



def _unit(link: str | None) -> str:
    """The unit as ansible renders it for a kit whose `current` link stat reads as given."""
    from ansible.parsing.dataloader import DataLoader
    from ansible.template import Templar, trust_as_template

    stat = {"exists": True, "lnk_source": link} if link else {"exists": False}
    return Templar(loader=DataLoader(), variables={
        "dcv_server_kit": {"stat": stat}, "dcv_server_kit_prefix": "/opt/fundament",
        "dcv_server_token_verifier_port": 9999}).template(
        trust_as_template(UNIT.read_text()))


def test_verifier_runs_on_live_kit_build():
    """A converge restarts the verifier exactly when the kit's live build changed: the
    handler fires on the unit changing, so the unit must say the build. Not shown: the
    restart itself, which needs a host with DCV."""
    from fundament_host import names

    old, new = _unit("/opt/fundament/builds/aaa111"), _unit("/opt/fundament/builds/bbb222")
    assert f"Environment={names.BUILD_ENV}=aaa111\n" in old
    assert f"Environment={names.BUILD_ENV}=bbb222\n" in new
    assert old != new
    assert old == _unit("/opt/fundament/builds/aaa111")
