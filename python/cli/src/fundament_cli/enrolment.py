"""The site bundle, the one-time code with its tag and the enrolment request, as the approval
tools' formats define them (their `doc/approval-formats.md`, sections 2 and 10 to 12): bytes in,
bytes out, no site, no store, no clock.

A request comes from outside. `read_envelope` takes it apart without reading the document in it,
`tagged` checks the tag over the document's bytes, and only a document whose tag verified is read
(`read_document`) and its signature verified (`verify`). A refusal names the member and the rule,
never a value of the file.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from fundament_model._check import DOTTED, LOGIN, SITE_NAME
from fundament_model.approvals import RELEASE_TAG
from fundament_model.entities import APPROVAL_KEY_TYPES, APPROVAL_PURPOSES
from fundament_secrets.generators import ssh_line, ssh_public_key

# What a tag is over: a tag of one kind never verifies as the other.
BUNDLE = b"pledge-setup-v1@procession"
REQUEST = b"enrolment-v1@procession"
NAMESPACE = "enrolment-v1@procession"
MAX_DOC = 4 * 1024
MAX_FILE = 16 * 1024
CODE_BYTES = 10
CODE = re.compile(r"[A-Z2-7]{4}(-[A-Z2-7]{4}){3}")
TIME = "%Y-%m-%dT%H:%M:%SZ"
_UUID4 = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
_HASH = re.compile(r"sha256:[0-9a-f]{64}")
_ADDRESS = re.compile(rf"{DOTTED.pattern}:[1-9][0-9]{{0,4}}")
_PEM = re.compile(r"-----BEGIN CERTIFICATE-----\n([A-Za-z0-9+/=]+\n)+"
                  r"-----END CERTIFICATE-----\n")
_TIME = re.compile(r"[0-9]{4}(-[0-9]{2}){2}T[0-9]{2}(:[0-9]{2}){2}Z")
_VERIFY_SEC = 30


class Invalid(Exception):
    """Why a request is refused, or a bundle is not written: the member and the rule, never a
    value."""


# -- the code ----------------------------------------------------------------------------------


def new_code() -> str:
    """A one-time code of 80 random bits, as it is shown: four groups of four."""
    text = base64.b32encode(secrets.token_bytes(CODE_BYTES)).decode()
    return "-".join(text[i:i + 4] for i in range(0, len(text), 4))


def tag(kind: bytes, code: str, doc: bytes) -> bytes:
    key = base64.b32decode(code.replace("-", ""))
    return hmac.digest(key, kind + b"\0" + doc, "sha256")


def document_hash(doc: bytes) -> str:
    return f"sha256:{hashlib.sha256(doc).hexdigest()}"


# -- the members of a document -----------------------------------------------------------------


@dataclass(frozen=True)
class Member:
    name: str
    kind: Callable[[Any, str], Any]  # (value, name) -> the value, or Invalid
    required: bool = True


def _take(data: Any, what: str, members: tuple[Member, ...], prefix: str = "") -> dict[str, Any]:
    """The members by name, in the table's order, each as its kind reads it; one that is missing
    or that the table does not have is refused."""
    needed = {m.name for m in members if m.required}
    if not isinstance(data, dict) or not needed <= set(data) <= {m.name for m in members}:
        raise Invalid(f"{what} is not one JSON object with the members "
                      f"{', '.join(m.name for m in members)} and no other")
    return {m.name: m.kind(data[m.name], prefix + m.name) for m in members if m.name in data}


def _is(expected: Any) -> Callable[[Any, str], Any]:
    def kind(value: Any, name: str) -> Any:
        if type(value) is not type(expected) or value != expected:
            raise Invalid(f"the member {name} is not {expected}")
        return value
    return kind


def _matches(pattern: re.Pattern[str], rule: str) -> Callable[[Any, str], str]:
    def kind(value: Any, name: str) -> str:
        if not isinstance(value, str) or not pattern.fullmatch(value):
            raise Invalid(f"the member {name} is not {rule}")
        return value
    return kind


def _object(*members: Member) -> Callable[[Any, str], dict[str, Any]]:
    return lambda value, name: _take(value, f"the member {name}", members, f"{name}.")


def _base64(value: Any, name: str) -> str:
    """Padded standard base64, the one spelling of its bytes."""
    try:
        spelled = base64.b64encode(base64.b64decode(value, validate=True)).decode()
    except (TypeError, ValueError):
        spelled = None
    if spelled is None or spelled != value:
        raise Invalid(f"the member {name} is not padded standard base64")
    return spelled


def _time(value: Any, name: str) -> str:
    rule = "a UTC time to the second"
    text = _matches(_TIME, rule)(value, name)
    try:
        datetime.strptime(text, TIME)
    except ValueError:
        raise Invalid(f"the member {name} is not {rule}") from None
    return text


def _key(value: Any, name: str) -> str:
    key = ssh_public_key(value) if isinstance(value, str) else None
    if key is None or ssh_line(key) != value or value.split()[0] not in APPROVAL_KEY_TYPES:
        raise Invalid(f"the member {name} is not a key line `<type> <base64>` of "
                      f"{' or '.join(APPROVAL_KEY_TYPES)}")
    return value


def _keys(value: Any, name: str) -> dict[str, str]:
    keys = _object(*(Member(purpose, _key) for purpose in APPROVAL_PURPOSES))(value, name)
    if len(set(keys.values())) != len(keys):
        raise Invalid(f"the member {name} is not four different keys")
    return keys


_HASHED = _matches(_HASH, "a digest, sha256:<64 hex digits>")
_WHOSE = (Member("site", _matches(SITE_NAME, "a site's name")),
          Member("person", _matches(LOGIN, "a person's name")),
          Member("invite", _matches(_UUID4, "a version 4 UUID")))
BUNDLE_MEMBERS = (
    Member("v", _is(1)), Member("type", _is("pledge-setup")), *_WHOSE,
    Member("expires", _time),
    Member("broker", _object(
        Member("address", _matches(_ADDRESS, "host:port")),
        Member("server_name", _matches(DOTTED, "a DNS name")))),
    Member("tls_root", _matches(_PEM, "exactly one PEM certificate")),
    Member("approvals_ca", _key), Member("ssh_ca", _key),
    Member("release", _object(
        Member("tag", _matches(RELEASE_TAG, "a release's tag")), Member("sha256", _HASHED))))
REQUEST_MEMBERS = (
    Member("v", _is(1)), Member("type", _is("enrolment")), *_WHOSE,
    Member("bundle", _HASHED), Member("at", _time), Member("keys", _keys))
ENVELOPE_MEMBERS = (Member("doc", _base64), Member("doc_sig", _base64), Member("mac", _base64))


# -- the bundle --------------------------------------------------------------------------------


def _line(value: dict[str, Any]) -> bytes:
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()


def bundle_document(said: dict[str, Any]) -> bytes:
    """The bundle's document of the members `said` gives by name, in the formats' order."""
    return _line(_take({"v": 1, "type": "pledge-setup", **said}, "the bundle", BUNDLE_MEMBERS))


def bundle_file(doc: bytes, code: str) -> bytes:
    return _line({"doc": base64.b64encode(doc).decode(),
                  "mac": base64.b64encode(tag(BUNDLE, code, doc)).decode()}) + b"\n"


# -- the request -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Envelope:
    doc: bytes
    signature: bytes
    mac: bytes


@dataclass(frozen=True)
class Enrolment:
    site: str
    person: str
    invite: str
    bundle: str
    keys: dict[str, str]  # purpose -> key line


def _read(raw: bytes, limit: int, what: str, members: tuple[Member, ...]) -> dict[str, Any]:
    def once(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        out = dict(pairs)
        if len(out) != len(pairs):
            raise Invalid(f"{what} has a member twice")
        return out

    if len(raw) > limit:
        raise Invalid(f"{what} is more than {limit} bytes")
    if b"\n" in raw or b"\r" in raw:
        raise Invalid(f"{what} is not one line")
    try:
        # Decoded here: json.loads guesses UTF-16 and UTF-32 from bytes.
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=once)
    except (ValueError, RecursionError):
        raise Invalid(f"{what} is not JSON in UTF-8") from None
    return _take(data, what, members)


def read_envelope(raw: bytes) -> Envelope:
    said = _read(raw.removesuffix(b"\n"), MAX_FILE, "the file", ENVELOPE_MEMBERS)
    parts = {name: base64.b64decode(text) for name, text in said.items()}
    return Envelope(doc=parts["doc"], signature=parts["doc_sig"], mac=parts["mac"])


def tagged(envelope: Envelope, code: str) -> bool:
    """Whether the request's tag is one made with this code, compared in constant time."""
    return hmac.compare_digest(tag(REQUEST, code, envelope.doc), envelope.mac)


def read_document(doc: bytes) -> Enrolment:
    """The request's document, whose tag verified."""
    said = _read(doc, MAX_DOC, "the document", REQUEST_MEMBERS)
    return Enrolment(site=said["site"], person=said["person"], invite=said["invite"],
                     bundle=said["bundle"], keys=said["keys"])


def verify(request: Enrolment, envelope: Envelope) -> None:
    """The document's signature by the connection key in it. The line is plain, so ssh-keygen
    refuses a signature that carries a certificate."""
    tool = shutil.which("ssh-keygen")
    if tool is None:
        raise Invalid("the signature cannot be checked: ssh-keygen is not on PATH")
    with tempfile.TemporaryDirectory(prefix="fundament-enrol-") as tmp:
        allowed, signature = Path(tmp, "allowed"), Path(tmp, "doc.sig")
        allowed.write_text(f'{request.person} namespaces="{NAMESPACE}" '
                           f'{request.keys["connection"]}\n', encoding="ascii")
        signature.write_bytes(envelope.signature)
        try:
            done = subprocess.run(
                [tool, "-Y", "verify", "-f", str(allowed), "-I", request.person, "-n", NAMESPACE,
                 "-s", str(signature)], input=envelope.doc, capture_output=True, check=False,
                timeout=_VERIFY_SEC, env={"PATH": os.environ.get("PATH", ""), "LC_ALL": "C"})
        except (OSError, subprocess.TimeoutExpired):
            raise Invalid("the signature cannot be checked: ssh-keygen did not run") from None
    if done.returncode != 0:
        raise Invalid("the signature does not verify under the connection key")
