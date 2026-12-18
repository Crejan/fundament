"""A person's approval keys, from the machine they are made on into `persons.yml`:
`fundament person invite [--site DIR] LOGIN` and `fundament person enrol [--site DIR] FILE`.

invite makes a one-time code, keeps it in `person/<login>/setup-code` with what it is for, writes
the site bundle `<login>-<site>.pledge` and shows the code on the terminal. The bundle holds no
secret; the code goes to the person by another channel. A person whose row has `mac_backup` gets
the site's backup target in it (`backup`). A new invitation voids the one before.
enrol takes the file the person's machine sends back, checks it against the open invitations,
writes the person's four keys into `persons.yml`, for a person with `mac_backup` the request's
`backup_key` as `mac_backup.key` too, runs `fundament check` where a key or a date changes, and
deletes the code. A `mac_backup.key` that is another key is never replaced. It never commits. A
refusal changes nothing.
Where the request carries a `vpn_request` (the bundle had a `vpn`), enrol asks the holder of the
memberships first (the directory, Google, or persons.yml on a local site), has the online
signer sign the request for the segments that admit the person, and writes the document
`<login>-<site>.vpn` (`--out`, default the working directory) before the keys. A person no
segment admits gets the keys and no document. An answer that does not come, or a signature
that fails, refuses the run before anything is written and keeps the code.

`fundament person offboard [--site DIR] LOGIN [--check] [--json]` ends what a person holds at
every holder a task file ends (`identity.offboard`), then says what is left as status does
and exits with status's code; a holder that fails is named and the run goes on. `--check`
is status.

`fundament person vpn-cert [--site DIR] LOGIN REQUEST [--out DIR] [--at HOST=ADDRESS]` is the
signing of enrol without an invitation, for a site with a `ca` service and a machine that has no
enrolment: the first certificate of the one who administers over the VPN. REQUEST is a PEM
signing request in the form of enrol's `vpn_request`, whose key stays on that machine. The holder
of the memberships is asked, the online signer signs for the segments that admit the person, and
the command writes `<login>-<site>.pem` (the certificate, then the signer's intermediate) and
`site-ca.pem` into DIR. Nothing of the site or the store is changed. `--at` is for the cloud VM
whose responder ends the VPN, and is refused where no key of it is known here.

`fundament person status [--site DIR] LOGIN [--json]` says what a person still holds, one row per
holder; it runs `identity.person_status`, which changes no state of the site or of a holder (an
admin ticket is on the directory's host while its CA is read). Exit 0 only when every row is
`nothing`.

All five are the operator's: an agent session is refused before the site loads and the store
opens.
The code is shown on a terminal only, never on stderr, in a pipe, a file, an argument or an
environment (doc/model/approvals.md, "A person's machine").

Exit: 0 ok, 1 failure, 2 usage or refused, 3 missing, 4 store locked, denied or unreachable.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import shlex
import stat
import sys
import tempfile
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from ruamel.yaml.comments import CommentedMap

from fundament_model import ModelError, leaver, load_site
from fundament_model._check import ref_entity
from fundament_model.approvals import (
    RESERVED_NAMES,
    SETUP_CODE,
    approval_broker,
    mac_backup_release,
    setup_members,
)
from fundament_model.backup_plan import example_name
from fundament_model.ca import signer
from fundament_model.entities import APPROVAL_PURPOSES, Person, Site
from fundament_model.mac_backup import provider as mac_provider
from fundament_model.mac_backup import target as mac_target
from fundament_model.people import backend
from fundament_model.query import providers
from fundament_model.secret_site import view
from fundament_model.vpn import admitting, vpn_domain, vpn_identity
from fundament_secrets.errors import SecretError, SettingsError
from fundament_secrets.generators import ssh_fingerprint, ssh_line, ssh_public_key
from fundament_secrets.kinds import encode
from fundament_secrets.provider import AGENT_SESSION, agent_session
from fundament_secrets.site import add_site_option, site_directory
from fundament_secrets.store import Store, open_store

from . import check, enrolment, yamledit
from .converge import cli, release
from .converge.errors import FAILED, OK, USAGE, Refused

DAYS = 7
MAX_DAYS = 30
PERSONS = "persons.yml"
KEYS = "approval_keys"
# What the slot holds of an invitation, and what of it a request repeats; by name.
RECORD = ("code", "site", "person", "invite", "bundle", "expires", "vpn", "backup")
ANSWERED = ("site", "person", "invite", "bundle")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament person", allow_abbrev=False,
                                description=__doc__.splitlines()[0].rstrip(":"))
    verbs = p.add_subparsers(dest="verb", required=True)
    inv = verbs.add_parser("invite", allow_abbrev=False,
                           help="make a one-time code and the site bundle of a person")
    inv.add_argument("login", metavar="LOGIN", help="the person's login in persons.yml")
    inv.add_argument("--days", type=int, default=DAYS,
                     help=f"how long the invitation holds, 1 to {MAX_DAYS} (default {DAYS})")
    inv.add_argument("--out", metavar="DIR", type=Path, default=Path(),
                     help="where the bundle is written (default: the working directory)")
    enr = verbs.add_parser("enrol", allow_abbrev=False,
                           help="write the keys a person's machine sent back into persons.yml")
    enr.add_argument("file", metavar="FILE", type=Path, help="the person's .enrolment file")
    enr.add_argument("--out", metavar="DIR", type=Path, default=Path(),
                     help="where the VPN certificate's document is written (default: the "
                          "working directory)")
    enr.add_argument("--in-person", action="store_true",
                     help="record today as the date the keys were compared with their owner in "
                          "person (verified_on)")
    sta = verbs.add_parser("status", allow_abbrev=False,
                           help="what a person still holds, from every holder; writes nothing")
    sta.add_argument("login", metavar="LOGIN", help="a person of persons.yml or a retired login")
    sta.add_argument("--json", action="store_true", help="print the rows as JSON")
    off = verbs.add_parser("offboard", allow_abbrev=False,
                           help="end what a person holds at every holder, then status")
    off.add_argument("login", metavar="LOGIN",
                     help="a person whose row is disabled, or a retired login")
    off.add_argument("--check", action="store_true",
                     help="status, and what would be ended; writes nothing")
    off.add_argument("--json", action="store_true", help="print the rows as JSON")
    crt = verbs.add_parser("vpn-cert", allow_abbrev=False,
                           help="have the online signer sign a person's VPN request from a file")
    crt.add_argument("login", metavar="LOGIN", help="the person's login in persons.yml")
    crt.add_argument("request", metavar="REQUEST", type=Path,
                     help="their PEM signing request; the key stays on their machine")
    crt.add_argument("--out", metavar="DIR", type=Path, default=Path(),
                     help="where the certificate and site-ca.pem are written (default: the "
                          "working directory)")
    cli.add_at_option(crt, "dial the cloud VM whose responder ends the VPN at this address; "
                           "only where a key of it is known here already, as its converge "
                           "leaves one")
    add_site_option(p, inv, enr, sta, off, crt)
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
    if warning := release.pin_warning(site.info.release):
        _say(f"warning: {warning}")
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


def backup_member(site: Site, person: Person) -> dict[str, Any] | None:
    """The `backup` member of the person's bundle, None where they have none. A target at a
    placeholder host is refused: the pledge would keep it and bind the Mac's key to it, and a
    person set up without a backup would have to be set up again."""
    backup = mac_target(site, person)
    if backup is None and person.mac_backup is not None:
        raise Refused(f"{person.login}'s row states mac_backup, and the provider names its "
                      "accounts itself: make the person's account there, state its name in the "
                      "row as `mac_backup: {account: <name>}`, then invite again")
    if backup is not None and example_name(str(backup["host"])):
        name = mac_provider(site)[0]
        raise Refused(f"{person.login}'s row states mac_backup, and provider {name} states host "
                      f"{backup['host']}, a documentation or example name; state the provider's "
                      f"host and its host key in site.yml providers.{name}, then invite again")
    return backup


def invite(args: argparse.Namespace) -> int:
    if not sys.stdout.isatty():
        raise Refused("the code is written only to a terminal, never into a pipe or a file")
    if not 1 <= args.days <= MAX_DAYS:
        raise Refused(f"--days {args.days}: 1 to {MAX_DAYS}")
    path, site = _site(args.site)
    person = _person(site, args.login)
    login = person.login
    if login in RESERVED_NAMES:
        raise Refused(f"{login}: the approval tools refuse it as a person's name")
    members = setup_members(site)
    if backup := backup_member(site, person):
        members = {**members, "backup": backup}
    store, ref = _store(path, site), _slot(login)
    store.derived(ref)
    expires = (now() + timedelta(days=args.days)).strftime(enrolment.TIME)
    code, invitation = enrolment.new_code(), str(uuid.uuid4())
    whose = {"site": site.info.name, "person": login, "invite": invitation, "expires": expires}
    doc = enrolment.bundle_document({**whose, **members})
    record = {**whose, "code": code, "bundle": enrolment.document_hash(doc),
              "vpn": "yes" if "vpn" in members else "no",
              "backup": "yes" if "backup" in members else "no"}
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
    if "backup" in members:
        _say(f"The bundle names {login}'s backup target. "
             f"{mac_backup_release(members['release']['tag'])}.")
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
    vpn: str  # "yes" where the bundle it made has a `vpn` member
    backup: str  # "yes" where it has a `backup` member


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
    person = _person(site, mine.person)
    if (request.vpn_request is not None) != (mine.vpn == "yes"):
        raise Refused("the request's vpn_request is there exactly when the bundle it answers "
                      "has a vpn member")
    _accept_backup(request, mine, person)


def _accept_backup(request: enrolment.Enrolment, mine: Invitation, person: Person) -> None:
    """`backup_key` is there exactly when the bundle had `backup` and the row states
    `mac_backup`, and it never takes the place of another key."""
    login, row = person.login, person.mac_backup
    if request.backup_key is None and mine.backup == "yes":
        raise Refused("the request has no backup_key, and the bundle it answers has a backup "
                      "member: the person's pledge does not send one yet. Pin a release that "
                      "does (doc/model/findings.md, \"A Mac's backup and the pinned "
                      "pledge\"), have them install it and invite them again")
    if request.backup_key is not None and mine.backup != "yes":
        raise Refused("the request has a backup_key, and the bundle it answers has no backup "
                      "member: it is there exactly when the bundle has one")
    if request.backup_key is None:
        if row is not None:
            raise Refused(f"{login}'s row states mac_backup, and the request has no backup_key: "
                          "its bundle was made before the row did. Invite them again")
        return
    if row is None:
        raise Refused(f"the request has a backup_key, and {login}'s row states no mac_backup: "
                      "state `mac_backup: {}` there again, or invite them again for a bundle "
                      "without a backup")
    if row.key is None:
        return
    held = ssh_public_key(row.key)
    assert held is not None  # the load refused anything else
    if ssh_line(held) != request.backup_key:
        raise Refused(f"{login}'s mac_backup.key ({ssh_fingerprint(held)}) is another key than "
                      "the request's backup_key, and is not replaced. A new Mac, backup account "
                      "or host key of the provider makes a new one: where that is why, take "
                      "`key` out of the row (`mac_backup: {}`), run enrol again, and replace "
                      "the line in the account at the provider")


def _run_play(path: Path, playbook: str, extra: list[str], check: bool, ask: bool,
              at: list[str] | None = None) -> tuple[int, dict[str, Any]]:
    """A play through the runner: its exit code and what it reported."""
    from .converge import play as plays

    run = plays.arguments(path, playbook, extra, check, at)
    seen: dict[str, Any] = {}

    def body(facts: dict[str, Any]) -> int:
        seen["facts"] = facts
        return plays.play(run, facts)

    code = cli.run_verb(body, "play", ask=ask)
    return code, ((seen.get("facts") or {}).get("play") or {})


def _stated(reported: dict[str, Any], key: str) -> list[dict[str, Any]]:
    return [row for host in (reported.get("stated") or {}).values() for row in host.get(key, [])]


def _member_of(path: Path, site: Site, login: str, at: list[str] | None = None, kept: str = ""
               ) -> list[str] | None:
    """The person's groups from the holder of the memberships, asked now; None on a local site,
    where persons.yml answers. No answer is a refusal, and nothing is kept of an earlier one."""
    if backend(site) == "local":
        return None
    code, reported = _run_play(path, GROUPS_PLAY, [f"person={login}"], True, True, at)
    rows = _stated(reported, "vpn_member_of")
    if code != OK or len(rows) != 1 or "member_of" not in rows[0]:
        why = rows[0].get("failed", "") if rows else ""
        raise Refused(f"the holder of {login}'s memberships gave no answer, so nothing is "
                      f"signed and nothing written{': ' + why if why else ''}{kept}")
    return [str(g) for g in rows[0]["member_of"]]


def _signed(path: Path, site: Site, login: str, request: x509.CertificateSigningRequest,
            names: tuple[str, ...], at: list[str] | None = None, kept: str = "") -> list[str]:
    """The person's certificate and the signer's intermediate, signed at the online signer for
    exactly these identities and checked as the person's machine will check them."""
    assert site.site_ca_vpn is not None
    der = request.public_bytes(serialization.Encoding.DER)
    code, reported = _run_play(path, SIGN_PLAY, [
        f"person={login}", f"csr={base64.b64encode(der).decode()}",
        f"names={' '.join(names)}"], False, True, at)
    rows = _stated(reported, "vpn_signed")
    if code != OK or len(rows) != 1 or "chain" not in rows[0]:
        raise Refused(f"the online signer did not sign the request, so nothing is written{kept}")
    domain = vpn_domain(site)
    return enrolment.vpn_chain(
        rows[0]["chain"], site.site_ca_vpn, request, login, domain,
        [n for n in names if n.endswith(f".{domain}")], now())


def _vpn_document(path: Path, site: Site, request: enrolment.Enrolment
                  ) -> tuple[bytes, int] | None:
    """The document of the person's VPN certificate and the serial of the certificate in it;
    None, with the reason said, where no segment admits them."""
    if request.vpn_request is None:
        return None
    kept = " and the code is kept"
    member_of = _member_of(path, site, request.person, kept="; the code is kept")
    if not admitting(site, request.person, member_of):
        _say(f"person enrol {request.person}: no vpn segment admits them: no VPN certificate "
             "was asked for, and the four keys are written as usual")
        return None
    said = vpn_identity(site, request.person, member_of)
    chain = _signed(path, site, request.person, request.vpn_request, said.names, kept=kept)
    serial = x509.load_pem_x509_certificate(chain[0].encode("ascii")).serial_number
    return enrolment.vpn_file(site.info.name, request.person, chain), serial


def vpn_cert(args: argparse.Namespace) -> int:
    """The signature of an enrolment for a request that came as a file: the holder of the
    memberships first, then the online signer, the answer checked as the machine will."""
    path, site = _site(args.site)
    _person(site, args.login)
    if signer(site) is None:
        raise Refused("the site has no ca service, so the VPN CA signs: fundament play "
                      f"network.vpn_client_cert -e person={args.login} -e csr=<path> "
                      "-e dest=<path>")
    if site.site_ca_vpn is None or site.site_ca_cert is None:
        raise Refused("public/site/ca/vpn.pub or public/site/ca/x509.pub is missing: commit the "
                      "public halves of the VPN CA and the site CA")
    request = _request_file(args.request, args.login)
    member_of = _member_of(path, site, args.login, args.at)
    said = vpn_identity(site, args.login, member_of)
    chain = _signed(path, site, args.login, request, said.names, args.at)
    written = args.out / f"{args.login}-{site.info.name}.pem"
    anchor = args.out / "site-ca.pem"
    for target, pem in ((written, "".join(chain)), (anchor, site.site_ca_cert)):
        os.replace(_beside(target, pem.encode("ascii"), 0o644), target)
    until = x509.load_pem_x509_certificate(chain[0].encode("ascii")).not_valid_after_utc
    _say(f"{written}: {args.login}'s certificate for {', '.join(said.segments)}, then the "
         f"signer's intermediate; valid until {until:%Y-%m-%d}")
    _say(f"{anchor}: the site CA's certificate, which the VPN server's is checked by")
    return OK


def _request_file(path: Path, login: str) -> x509.CertificateSigningRequest:
    try:
        csr = x509.load_pem_x509_csr(_read(path))
    except ValueError:
        raise Refused(f"{path} is not a PEM signing request") from None
    return enrolment.vpn_request(csr.public_bytes(serialization.Encoding.DER), login, (),
                                 what=str(path))


def _position(row: CommentedMap) -> int:
    """Where a new key of the row goes: behind its last plain value that no comment follows,
    since a comment belongs to what stands below it."""
    for index, (key, value) in reversed(list(enumerate(row.items()))):
        if key not in row.ca.items and not isinstance(value, dict | list):
            return index + 1
    return len(row)


def with_keys(text: str, login: str, keys: dict[str, str], verified_on: str | None,
              backup_key: str | None = None) -> str | None:
    """`persons.yml` with the person's four approval keys, what else it says and its comments
    kept; None where no key and no date changes. A key line the same as the one held keeps its
    `verified_on`; a changed one loses it. `verified_on` given sets it on all four. The tools
    write a key line one way only, so the lines compare exactly. `backup_key` goes into a
    `mac_backup` that states none; one it states is the same key (`_accept_backup`) and keeps
    its spelling."""
    data = yamledit.load(text)
    row = data[login]
    changed = False
    if row.get(KEYS) is None:
        row.pop(KEYS, None)
        row.insert(_position(row), KEYS, CommentedMap(
            (purpose, yamledit.flow({})) for purpose in APPROVAL_PURPOSES))
        changed = True
    for purpose in APPROVAL_PURPOSES:
        held = row[KEYS][purpose]
        same = held.get("key") == keys[purpose]
        held["key"] = keys[purpose]
        if verified_on is not None:
            same = same and str(held.get("verified_on")) == verified_on
            # A date of its own per row: one object four times is written as an anchor.
            held["verified_on"] = date.fromisoformat(verified_on)
        elif (not same and held.pop("verified_on", None) is not None
              and "verified_on" in held.ca.items):
            held.ca.items.setdefault("key", held.ca.items.pop("verified_on"))
        changed = changed or not same
    if backup_key is not None and row["mac_backup"].get("key") is None:
        row["mac_backup"]["key"] = backup_key
        row["mac_backup"].fa.set_flow_style()  # as the key rows are written
        changed = True
    return yamledit.dump(data) if changed else None


def _write_checked(path: Path, login: str, keys: dict[str, str], verified_on: str | None,
                   backup_key: str | None) -> bool:
    """The key rows, and the site that loads with them; else the file as it was. False, and
    the file untouched, where nothing in it would change."""
    target = path / PERSONS
    old = target.read_bytes()
    mode = stat.S_IMODE(target.stat().st_mode)
    text = with_keys(old.decode("utf-8"), login, keys, verified_on, backup_key)
    if text is None:
        return False
    os.replace(_beside(target, text.encode("utf-8"), mode), target)
    try:
        code = check.main(["--site", str(path)])
    except BaseException:
        os.replace(_beside(target, old, mode), target)
        raise
    if code == USAGE:
        os.replace(_beside(target, old, mode), target)
        raise Refused(f"the site does not load with these keys; {PERSONS} is as it was and the "
                      "code is kept")
    return True


def enrol(args: argparse.Namespace) -> int:
    path, site = _site(args.site)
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
    signed = _vpn_document(path, site, request)
    if signed is not None:
        target = args.out / f"{mine.person}-{site.info.name}.vpn"
        written_doc = _beside(target, signed[0], 0o644)
        try:
            os.replace(written_doc, target)
        except BaseException:
            written_doc.unlink(missing_ok=True)
            raise
        _say(f"person enrol {mine.person}: {target} written, the person's VPN certificate; "
             "send it to them as the bundle went, by any channel")
    today = now().astimezone().date().isoformat() if args.in_person else None
    backup = request.backup_key
    held = site.persons[mine.person].mac_backup
    new_backup = backup is not None and held is not None and held.key is None
    written = _write_checked(path, mine.person, request.keys, today, backup)
    for purpose, line in request.keys.items():
        _say(f"{purpose}: {_fingerprint(line)}")
    if backup is not None:
        _say(f"mac_backup.key: {_fingerprint(backup)}")
    what = "the four keys" + (" and mac_backup.key" if backup is not None else "")
    try:
        store.delete(mine.ref)
    except BaseException:
        _say(f"the keys are in {PERSONS}, but the code is still in {mine.ref}: run `fundament "
             f"secret rm --site {path} {mine.ref}`")
        raise
    if new_backup:
        _say(f"person enrol {mine.person}: mac_backup.key is new: put its line into the "
             "person's account at the provider, by hand (doc/operate/add-person.md, \"The "
             "account at the provider\")")
    code = _revoke_earlier(path, mine.person, signed[1]) if signed is not None else OK
    if written:
        _say(f"person enrol {mine.person}: {PERSONS} holds {what}, the code is deleted. "
             f"Commit the file, then {_converge(path, site)}")
    else:
        _say(f"person enrol {mine.person}: nothing changed in {PERSONS}, {what} and the dates "
             f"are what it holds; the code is deleted. The broker's converge is still what "
             f"makes new certificates: {_converge(path, site)}")
    return code


def _revoke_earlier(path: Path, login: str, kept: int) -> int:
    """Every other certificate the signer holds valid for the person goes, the one just signed
    stays: it is the replaced machine's. Run after everything else is written, since a
    revocation cannot be taken back. Where it does not finish, the new certificate is valid and
    the earlier serials are named for `fundament ca revoke`; the exit is FAILED."""
    code, reported = _run_play(path, REVOKE_PLAY, [f"person={login}", f"keep_serial={kept}"],
                               False, True)
    rows = _stated(reported, "ca_revoked")
    revoked = [s for row in rows for s in row.get("revoked", [])]
    failed = [s for row in rows for s in row.get("failed", [])]
    if code == OK and rows and not failed:
        _say(f"person enrol {login}: revoked the earlier VPN certificates {', '.join(revoked)}"
             if revoked else f"person enrol {login}: no earlier VPN certificate was valid")
        return OK
    earlier = [*revoked, *failed]
    again = (f"`fundament ca revoke --site {path} SERIAL` for each of {', '.join(earlier)}"
             if earlier else f"`fundament ca list --site {path} {login}` names what is valid")
    _say(f"person enrol {login}: the new VPN certificate {kept} is valid, but the earlier ones "
         f"are not all revoked (not revoked: {', '.join(failed) or 'not known'}); the play's "
         f"output is above. To try again: {again}")
    return FAILED


def _fingerprint(line: str) -> str:
    key = ssh_public_key(line)
    assert key is not None  # enrolment read it as one
    return ssh_fingerprint(key)


def _converge(path: Path, site: Site) -> str:
    broker = approval_broker(site)
    if broker is None:
        return "converge the approval broker's host."
    host = providers(site, broker.name)[0]
    return (f"`fundament converge --site {path} --limit {host} --no-hubs` certifies "
            "`confirmed` and `automatic`.")


# -- status ------------------------------------------------------------------------------------

STATUS_PLAY = "identity.person_status"
GROUPS_PLAY = "network.vpn_groups"
SIGN_PLAY = "network.vpn_sign"
REVOKE_PLAY = "identity.ca_revoke"
OFFBOARD_PLAY = "identity.offboard"


def _line(row: dict[str, str]) -> str:
    where = f" on {row['host']}" if row["host"] else ""
    text = f"{row['state']:<9} {row['holder']}{where}"
    if row["detail"]:
        text += f": {row['detail']}"
    if row["do"] and row["state"] != leaver.NOTHING:
        text += f"\n{'':<10}do: {row['do']}"
    return text


def _asked(path: Path, site: Site, login: str, playbook: str, check: bool, ask: bool
           ) -> tuple[int, dict[str, Any], list[leaver.Holder]]:
    """A people play on the site's hosts through the runner: its code and what it reported."""
    from .converge import play as plays

    plan = leaver.holders(site, login)
    run = plays.arguments(path, playbook, [f"person={login}"], check)
    seen: dict[str, Any] = {}

    def body(facts: dict[str, Any]) -> int:
        seen["facts"] = facts
        return plays.play(run, facts)

    code = cli.run_verb(body, "play", ask=ask)
    return code, (seen["facts"].get("play") or {}), plan


def _rows(path: Path, site: Site, login: str, reported: dict[str, Any],
          plan: list[leaver.Holder]) -> list[dict[str, str]]:
    stated = reported.get("stated") or {}
    recap = reported.get("recap") or {}
    answers = [row for host in stated.values() for row in host.get("person_status", [])]
    refs: list[str] = []
    try:
        refs = _store(path, site).list("person")
        answers += leaver.slot_answers(login, refs)
    except SecretError as exc:
        _say(f"person status: the store was not read, its rows are not asked: {exc}")
    rows = leaver.report(plan, answers, [h for h, r in recap.items() if r.get("unreachable")])
    leaver.add_groups_row(site, login, plan, answers, rows)
    # The store's own listing names each command; a ref of a host's answer never does.
    if held := leaver.slots_of(login, refs):
        removal = "; ".join(shlex.join(["fundament", "secret", "rm", "--site", str(path), ref])
                            for ref in held)
        for row in rows:
            if row["holder"] == leaver.SLOTS:
                row["do"] = removal
    return rows


def _print(rows: list[dict[str, str]], as_json: bool) -> None:
    print(json.dumps(rows, indent=2) if as_json else "\n".join(map(_line, rows)), flush=True)


def _verdict(code: int, rows: list[dict[str, str]]) -> int:
    if code != OK:
        return code
    return OK if all(r["state"] == leaver.NOTHING for r in rows) else FAILED


def status(args: argparse.Namespace) -> int:
    """The play asks every holder a task file can ask, on the hosts, in check mode; the store's
    own rows come from its listing; the model names the rest. A holder without an answer is
    `not asked`. Exit 0 only where every row is `nothing`."""
    path, site = _site(args.site)
    code, reported, plan = _asked(path, site, args.login, STATUS_PLAY, True, not args.json)
    rows = _rows(path, site, args.login, reported, plan)
    _print(rows, args.json)
    return _verdict(code, rows)


def offboard(args: argparse.Namespace) -> int:
    """End at every holder a task file ends, then status. A row that is enabled is refused
    first: the next converge would undo the run. `--check` is status, and says which of the
    held rows the run would end. Exit code as status's; a failed holder is named and the run
    went on to the next."""
    path, site = _site(args.site)
    try:
        ending = {(e["holder"], e["host"]) for e in leaver.ends(site, args.login)}
    except ModelError as exc:
        raise Refused("; ".join(exc.problems)) from None
    ended, failed = OK, []
    if not args.check:
        ended, reported, _ = _asked(path, site, args.login, OFFBOARD_PLAY, False,
                                    not args.json)
        stated = (reported.get("stated") or {}).values()
        failed = [f"{row['holder']}: {row['failed']}" for host in stated
                  for row in host.get("person_offboard", [])]
        for line in failed:
            _say(f"person offboard: not ended: {line}")
    code, reported, plan = _asked(path, site, args.login, STATUS_PLAY, True, not args.json)
    rows = _rows(path, site, args.login, reported, plan)
    if args.check:
        would = [r["holder"] for r in rows if (r["holder"], r["host"]) in ending
                 and r["state"] != leaver.NOTHING]
        _say("person offboard --check: would end " + (", ".join(would) or "nothing")
             + "; nothing was written")
    _print(rows, args.json)
    if ended not in (OK, FAILED):
        return ended
    if failed or ended != OK:
        return FAILED if code == OK else code
    return _verdict(code, rows)


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    verbs: dict[str, Any] = {"invite": invite, "enrol": enrol, "status": status,
                             "offboard": offboard, "vpn-cert": vpn_cert}
    try:
        if agent_session():
            why = {"status": "it reads the store and every host that holds something of a "
                             "person",
                   "offboard": "it reads the store and every host that holds something of a "
                               "person",
                   "vpn-cert": "it has the signer sign a person's VPN request"}.get(
                       args.verb, "it works with a one-time code")
            raise Refused(f"fundament person {args.verb} is the operator's: {why}, and an agent "
                          f"session ({AGENT_SESSION}=1) never runs it")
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
