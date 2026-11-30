"""A person's approval keys, from the machine they are made on into `persons.yml`:
`fundament person invite [SITE_DIR] LOGIN` and `fundament person enrol [SITE_DIR] FILE`.

invite makes a one-time code, keeps it in `person/<login>/setup-code` with what it is for, writes
the site bundle `<login>-<site>.pledge` and shows the code on the terminal. The bundle holds no
secret; the code goes to the person by another channel. A new invitation voids the one before.
enrol takes the file the person's machine sends back, checks it against the open invitations,
writes the person's four keys into `persons.yml`, runs `fundament check` and deletes the code. It
never commits. A refusal changes nothing.

Both are the operator's: an agent session is refused before the site loads and the store opens.
The code is shown on a terminal only, never on stderr, in a pipe, a file, an argument or an
environment (doc/model/approvals.md, "A person's machine").

Exit: 0 ok, 1 failure, 2 usage or refused, 3 missing, 4 store locked, denied or unreachable.
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from ruamel.yaml.comments import CommentedMap

from fundament_model import ModelError, load_site
from fundament_model._check import ref_entity
from fundament_model.approvals import (
    RESERVED_NAMES,
    SETUP_CODE,
    approval_broker,
    setup_members,
)
from fundament_model.entities import APPROVAL_PURPOSES, Person, Site
from fundament_model.query import providers
from fundament_model.secret_site import view
from fundament_secrets.errors import SecretError, SettingsError
from fundament_secrets.generators import ssh_fingerprint, ssh_public_key
from fundament_secrets.kinds import encode
from fundament_secrets.provider import AGENT_SESSION, agent_session
from fundament_secrets.site import site_directory
from fundament_secrets.store import Store, open_store

from . import check, enrolment, yamledit
from .converge import cli, release
from .converge.errors import OK, USAGE, Refused

DAYS = 7
MAX_DAYS = 30
PERSONS = "persons.yml"
KEYS = "approval_keys"
# What the slot holds of an invitation, and what of it a request repeats; by name.
RECORD = ("code", "site", "person", "invite", "bundle", "expires")
ANSWERED = ("site", "person", "invite", "bundle")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament person", allow_abbrev=False,
                                description=__doc__.splitlines()[0].rstrip(":"))
    verbs = p.add_subparsers(dest="verb", required=True)
    site_help = "the site directory (default: the nearest site.yml at or above .)"
    inv = verbs.add_parser("invite", allow_abbrev=False,
                           help="make a one-time code and the site bundle of a person")
    inv.add_argument("site_dir", metavar="SITE_DIR", nargs="?", help=site_help)
    inv.add_argument("login", metavar="LOGIN", help="the person's login in persons.yml")
    inv.add_argument("--days", type=int, default=DAYS,
                     help=f"how long the invitation holds, 1 to {MAX_DAYS} (default {DAYS})")
    inv.add_argument("--out", metavar="DIR", type=Path, default=Path(),
                     help="where the bundle is written (default: the working directory)")
    enr = verbs.add_parser("enrol", allow_abbrev=False,
                           help="write the keys a person's machine sent back into persons.yml")
    enr.add_argument("site_dir", metavar="SITE_DIR", nargs="?", help=site_help)
    enr.add_argument("file", metavar="FILE", type=Path, help="the person's .enrolment file")
    enr.add_argument("--in-person", action="store_true",
                     help="record today as the date the keys were compared with their owner in "
                          "person (verified_on)")
    return p


def now() -> datetime:
    return datetime.now(UTC)


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _site(site_dir: str | None) -> tuple[Path, Site]:
    try:
        path = site_directory(site_dir).resolve()
        site = load_site(path)
    except SettingsError as exc:
        raise Refused(str(exc)) from None
    if refusal := release.pin_refusal(site.info.release):
        raise Refused(refusal)
    return path, site


def _store(path: Path, site: Site) -> Store:
    return open_store(path, view=view(site, path))


def _slot(login: str) -> str:
    return f"person/{ref_entity(login)}/{SETUP_CODE}"


def _person(site: Site, login: str) -> Person:
    person = site.persons.get(login)
    if person is None:
        raise Refused(f"{login}: no person of {PERSONS}")
    if not person.enabled:
        raise Refused(f"{login}: not enabled in {PERSONS}; a person who left gets no keys")
    return person


def _beside(path: Path, data: bytes, mode: int) -> Path:
    """`data` in a new file beside `path`, to be renamed onto it: a link there is replaced,
    never followed."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    with os.fdopen(fd, "wb") as handle:
        os.fchmod(handle.fileno(), mode)
        handle.write(data)
    return Path(name)


# -- invite ------------------------------------------------------------------------------------


def invite(args: argparse.Namespace) -> int:
    if not sys.stdout.isatty():
        raise Refused("the code is written only to a terminal, never into a pipe or a file")
    if not 1 <= args.days <= MAX_DAYS:
        raise Refused(f"--days {args.days}: 1 to {MAX_DAYS}")
    path, site = _site(args.site_dir)
    login = _person(site, args.login).login
    if login in RESERVED_NAMES:
        raise Refused(f"{login}: the approval tools refuse it as a person's name")
    members = setup_members(site)
    store, ref = _store(path, site), _slot(login)
    store.derived(ref)
    expires = (now() + timedelta(days=args.days)).strftime(enrolment.TIME)
    code, invitation = enrolment.new_code(), str(uuid.uuid4())
    whose = {"site": site.info.name, "person": login, "invite": invitation, "expires": expires}
    doc = enrolment.bundle_document({**whose, **members})
    record = {**whose, "code": code, "bundle": enrolment.document_hash(doc)}
    target = args.out / f"{login}-{site.info.name}.pledge"
    written = _beside(target, enrolment.bundle_file(doc, code), 0o600)
    try:
        store.put(ref, encode("record", record), "record", replace=True)
        os.replace(written, target)
    except BaseException:
        written.unlink(missing_ok=True)
        raise
    _say(f"person invite {login}: {target} written, good until {expires}; an invitation made "
         "before is void")
    _say("Send the file; give the code by another channel (in person, by phone), never with it. "
         "Then clear the scrollback.")
    print(code, flush=True)
    return OK


# -- enrol -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Invitation:
    ref: str
    code: str
    site: str
    person: str
    invite: str
    bundle: str
    expires: str


def _read(path: Path) -> bytes:
    """The file's bytes, at most one over the limit; a link, a device or a pipe is refused."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError as exc:
        raise Refused(f"{path}: {exc.strerror}; a request is a regular file, never a link"
                      ) from None
    with os.fdopen(fd, "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise Refused(f"{path}: not a regular file")
        return handle.read(enrolment.MAX_FILE + 1)


def _invitations(store: Store, site: Site) -> list[Invitation]:
    """The site's open invitations: the setup codes of its persons."""
    held = set(store.list("person"))
    out = []
    for login in sorted(site.persons):
        ref = _slot(login)
        if ref not in held:
            continue
        record = store.get(ref, "record")
        if not set(RECORD) <= set(record) or not enrolment.CODE.fullmatch(record["code"]):
            raise Refused(f"{ref}: not what fundament person invite wrote; invite the person "
                          "again")
        out.append(Invitation(ref, **{name: record[name] for name in RECORD}))
    return out


def _accept(request: enrolment.Enrolment, mine: Invitation, site: Site) -> None:
    """The request answers this invitation, in time, for a person who may have keys."""
    for what in ANSWERED:
        if getattr(request, what) != getattr(mine, what):
            raise Refused(f"the request's {what} is not the one its code was made for")
    if mine.site != site.info.name:
        raise Refused(f"{mine.ref} was made for another site's name; invite the person again")
    if now() >= datetime.strptime(mine.expires, enrolment.TIME).replace(tzinfo=UTC):
        raise Refused(f"the invitation ended at {mine.expires}; invite the person again")
    _person(site, mine.person)


def _position(row: CommentedMap) -> int:
    """Where a new key of the row goes: behind its last plain value that no comment follows,
    since a comment belongs to what stands below it."""
    for index, (key, value) in reversed(list(enumerate(row.items()))):
        if key not in row.ca.items and not isinstance(value, dict | list):
            return index + 1
    return len(row)


def with_keys(text: str, login: str, keys: dict[str, str], verified_on: str | None) -> str:
    """`persons.yml` with the person's four approval keys, what else it says and its comments
    kept."""
    data = yamledit.load(text)
    row = data[login]
    if row.get(KEYS) is None:
        row.pop(KEYS, None)
        row.insert(_position(row), KEYS, CommentedMap(
            (purpose, yamledit.flow({})) for purpose in APPROVAL_PURPOSES))
    for purpose in APPROVAL_PURPOSES:
        held = row[KEYS][purpose]
        held["key"] = keys[purpose]
        if verified_on is not None:
            # A date of its own per row: one object four times is written as an anchor.
            held["verified_on"] = date.fromisoformat(verified_on)
        elif held.pop("verified_on", None) is not None and "verified_on" in held.ca.items:
            held.ca.items.setdefault("key", held.ca.items.pop("verified_on"))
    return yamledit.dump(data)


def _write_checked(path: Path, login: str, keys: dict[str, str],
                   verified_on: str | None) -> None:
    """The key rows, and the site that loads with them; else the file as it was."""
    target = path / PERSONS
    old = target.read_bytes()
    mode = stat.S_IMODE(target.stat().st_mode)
    new = with_keys(old.decode("utf-8"), login, keys, verified_on).encode("utf-8")
    os.replace(_beside(target, new, mode), target)
    try:
        code = check.main([str(path)])
    except BaseException:
        os.replace(_beside(target, old, mode), target)
        raise
    if code == USAGE:
        os.replace(_beside(target, old, mode), target)
        raise Refused(f"the site does not load with these keys; {PERSONS} is as it was and the "
                      "code is kept")


def enrol(args: argparse.Namespace) -> int:
    path, site = _site(args.site_dir)
    envelope = enrolment.read_envelope(_read(args.file))
    store = _store(path, site)
    found = [i for i in _invitations(store, site) if enrolment.tagged(envelope, i.code)]
    if not found:
        raise Refused("the tag verifies under no open invitation of this site: another code, an "
                      "invitation a newer one voided, or a request that was taken already")
    request = enrolment.read_document(envelope.doc)
    enrolment.verify(request, envelope)
    mine = found[0]
    _accept(request, mine, site)
    today = now().astimezone().date().isoformat() if args.in_person else None
    _write_checked(path, mine.person, request.keys, today)
    for purpose, line in request.keys.items():
        _say(f"{purpose}: {_fingerprint(line)}")
    try:
        store.delete(mine.ref)
    except BaseException:
        _say(f"the keys are in {PERSONS}, but the code is still in {mine.ref}: run `fundament "
             f"secret {path} rm {mine.ref}`")
        raise
    _say(f"person enrol {mine.person}: {PERSONS} holds the four keys, the code is deleted. "
         f"Commit the file, then {_converge(path, site)}")
    return OK


def _fingerprint(line: str) -> str:
    key = ssh_public_key(line)
    assert key is not None  # enrolment read it as one
    return ssh_fingerprint(key)


def _converge(path: Path, site: Site) -> str:
    broker = approval_broker(site)
    if broker is None:
        return "converge the approval broker's host."
    host = providers(site, broker.name)[0]
    return (f"`fundament converge {path} --limit {host} --no-hubs` certifies `confirmed` and "
            "`automatic`.")


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    verbs: dict[str, Any] = {"invite": invite, "enrol": enrol}
    try:
        if agent_session():
            raise Refused(f"fundament person {args.verb} is the operator's: it works with a "
                          f"one-time code, and an agent session ({AGENT_SESSION}=1) never runs it")
        return verbs[args.verb](args)
    except ModelError as exc:
        for problem in exc.problems:
            _say(f"model: {problem}")
        code, reason = USAGE, "refused, nothing changed"
    except enrolment.Invalid as exc:
        code, reason = USAGE, f"refused: {exc}"
    except (Refused, SecretError, OSError) as exc:
        code = cli._code(exc)
        reason = f"{'refused' if code == USAGE else 'failed'}: {exc}"
    _say(f"person {args.verb}: {reason}")
    return code
