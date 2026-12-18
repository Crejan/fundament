"""Certificates on a host: their expiry as textfile metrics, and a person's certificates
revoked at the signer.

The parsing is openssl's and ssh-keygen's: these programs only run them and shape the answer.

- `fundament-cert-expiry` (a slow-tier collector) reads every `*.paths` under the watch
  directory, one path per line, which the roles that install a certificate or a CRL drop: an
  X.509 certificate's notAfter, an OpenSSH certificate's end of validity, a CRL's nextUpdate.
  A path it cannot read is a sample of its own, never a missing one.
- `fundament-ca-revoke` (the signer's host) revokes a serial, or every certificate still
  valid that the signer issued to a login. The signer logs each issued certificate as one
  JSON line (serial, subject, valid-to, the certificate); the journal is the ledger, so it
  must keep at least the longest validity the signer issues. Which of them are revoked the
  signer's CRL says, asked of the signer itself: it keeps no file of it. The journal counts as
  whole when it reaches back that long, or back to `--key-handed`, the moment the key first lay
  on a signer's host (the store holds it, so a rebuilt host with the restored key does not
  pass): a signer younger than the window answers by it, not by its age. `--except SERIAL`
  with `--person` leaves that one certificate out: the enrolment of a replaced machine has
  just signed it. `--list` drops
  those and `--issued` marks them, with the mail-form names of each; both fail where the CRL
  cannot be read.
- `fundament-ca-sign` (the signer's host) signs one person's VPN request: the request in
  base64 DER on stdin, the login and the identities the controller derived as arguments. It
  asks step-ca for a token of the enrol provisioner (the login the subject, the identities the
  claim `user.names`) and has the request signed with it; step-ca logs the certificate to its
  journal as for any other. It then reads what was issued: a certificate whose identities are
  not the asked ones is not handed on. It answers one JSON object with the chain: the
  person's certificate, then the signer's intermediate.
"""

from __future__ import annotations

import argparse
import base64
import calendar
import datetime
import json
import re
import ssl
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from .files import atomic_write
from .http import http_request
from .metrics import Metric, metric, render_metrics
from .process import Result, run

WATCH_DIR = "/etc/fundament/certs.d"
NOT_AFTER = "fundament_cert_not_after_seconds"
NEXT_UPDATE = "fundament_crl_next_update_seconds"
UNREADABLE = "fundament_cert_unreadable"
TIMEOUT_SEC = 30.0
_OPENSSL_TIME = "%b %d %H:%M:%S %Y GMT"
# Where step-ca serves its CRL; `?pem` answers PEM instead of DER.
CRL_PATH = "/1.0/crl?pem"
_REVOKED = re.compile(r"^\s*Serial Number:\s*([0-9A-F]+)\s*$", re.M)
_MAIL_NAME = re.compile(r"\bemail:([^,\s]+)")

Runner = Callable[[list[str]], Result]


def _run(argv: list[str]) -> Result:
    return run(argv, timeout=TIMEOUT_SEC)


def _openssl_time(line: str, key: str) -> float | None:
    """`notAfter=Nov 20 10:00:00 2027 GMT` -> Unix time; None for another shape."""
    name, _, value = line.strip().partition("=")
    if name != key:
        return None
    try:
        # Day of month is space-padded by openssl; strptime takes either.
        return calendar.timegm(time.strptime(" ".join(value.split()), _OPENSSL_TIME))
    except ValueError:
        return None


def _ssh_valid_to(text: str) -> float | None:
    """ssh-keygen -L's `Valid: from <local> to <local>` -> Unix time of the end."""
    for line in text.splitlines():
        head, _, rest = line.strip().partition(":")
        if head == "Valid" and " to " in rest:
            end = rest.rsplit(" to ", 1)[1].strip()
            try:
                return time.mktime(time.strptime(end, "%Y-%m-%dT%H:%M:%S"))
            except ValueError:
                return None
    return None


def read_one(path: str, runner: Runner = _run) -> tuple[str, float] | None:
    """(kind, time) of one file: x509 notAfter, ssh end of validity, crl nextUpdate."""
    try:
        head = Path(path).read_text(encoding="ascii", errors="replace")[:4096]
    except OSError:
        return None
    if "BEGIN X509 CRL" in head:
        result = runner(["openssl", "crl", "-noout", "-nextupdate", "-in", path])
        when = _openssl_time(result.stdout, "nextUpdate") if result.ok else None
        return ("crl", when) if when is not None else None
    if "BEGIN CERTIFICATE" in head:
        result = runner(["openssl", "x509", "-noout", "-enddate", "-in", path])
        when = _openssl_time(result.stdout, "notAfter") if result.ok else None
        return ("x509", when) if when is not None else None
    result = runner(["ssh-keygen", "-L", "-f", path])
    when = _ssh_valid_to(result.stdout) if result.ok else None
    return ("ssh", when) if when is not None else None


def watched(directory: str) -> list[tuple[str, str]]:
    """(source, path) of every line of every `*.paths` in the watch directory."""
    out: list[tuple[str, str]] = []
    for listing in sorted(Path(directory).glob("*.paths")):
        for line in listing.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                out.append((listing.stem, line))
    return out


_HELP = {NOT_AFTER: "Unix time a certificate on the host stops being valid",
         NEXT_UPDATE: "Unix time a CRL on the host is due for its next update",
         UNREADABLE: "A watched certificate or CRL that cannot be read (1)"}


def expiry_metrics(directory: str, runner: Runner = _run) -> list[Metric]:
    out = [metric(name, text, None) for name, text in _HELP.items()]
    for source, path in watched(directory):
        labels = {"path": path, "source": source}
        found = read_one(path, runner)
        if found is None:
            out.append(metric(UNREADABLE, _HELP[UNREADABLE], 1, labels))
        elif found[0] == "crl":
            out.append(metric(NEXT_UPDATE, _HELP[NEXT_UPDATE], found[1], labels))
        else:
            out.append(metric(NOT_AFTER, _HELP[NOT_AFTER], found[1],
                              {**labels, "kind": found[0]}))
    return out


def expiry_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-cert-expiry", description=__doc__)
    parser.add_argument("--out", required=True, help="the textfile to write")
    parser.add_argument("--dir", default=WATCH_DIR, help="the watch directory")
    args = parser.parse_args(argv)
    found = expiry_metrics(args.dir)
    atomic_write(args.out, render_metrics(found))
    print(f"wrote {sum(1 for m in found if m.value is not None)} samples", flush=True)
    return 0


def fetch_crl(url: str, root: str) -> tuple[str, str]:
    """(the CRL's PEM, "") over TLS checked against the signer's root, or ("", why not)."""
    context = ssl.create_default_context(cafile=root)
    answer = http_request(url, timeout=TIMEOUT_SEC, context=context, max_bytes=16 << 20)
    body = answer.body.decode("ascii", errors="replace") if answer.ok else ""
    if "-----BEGIN X509 CRL-----" not in body:
        return "", f"no CRL from {url}: {answer.error or answer.status}"
    return body, ""


def revoked_serials(pem: str) -> tuple[set[str], str]:
    """(the serials, decimal, a CRL names, "") or (nothing, why openssl cannot read it)."""
    result = run(["openssl", "crl", "-noout", "-text"], timeout=TIMEOUT_SEC, input=pem)
    if not result.ok:
        return set(), f"openssl cannot read the CRL: {result.stderr.strip()}"
    return {str(int(found, 16)) for found in _REVOKED.findall(result.stdout)}, ""


def ledger(lines: list[str], now: float) -> list[dict[str, str]]:
    """The certificates still valid that the signer's log names, in its order, each once:
    {serial, login (the subject), valid_to, certificate (base64 DER, "" where not logged)}."""
    out: dict[str, dict[str, str]] = {}
    for line in lines:
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if not isinstance(entry, dict) or not entry.get("subject"):
            continue
        serial, valid_to = entry.get("serial"), entry.get("valid-to")
        try:
            end = datetime.datetime.fromisoformat(str(valid_to)).timestamp()
        except ValueError:
            continue
        if serial and end > now:
            out.setdefault(str(serial), {
                "serial": str(serial), "login": str(entry["subject"]),
                "valid_to": str(valid_to), "certificate": str(entry.get("certificate") or "")})
    return list(out.values())


def issued(lines: list[str], login: str, now: float) -> list[str]:
    """The serials still valid that the signer's log names for `login` as the subject."""
    return [e["serial"] for e in ledger(lines, now) if e["login"] == login]


def mail_names(certificate: str) -> tuple[list[str], str]:
    """(the e-mail form alternative names of a base64 DER certificate, "") as openssl reads
    them, or (nothing, why it cannot)."""
    if not certificate:
        return [], "the log holds no certificate"
    body = "\n".join(certificate[i:i + 64] for i in range(0, len(certificate), 64))
    result = run(["openssl", "x509", "-noout", "-ext", "subjectAltName"], timeout=TIMEOUT_SEC,
                 input=f"-----BEGIN CERTIFICATE-----\n{body}\n-----END CERTIFICATE-----\n")
    if not result.ok:
        return [], f"openssl cannot read the certificate: {result.stderr.strip()}"
    return _MAIL_NAME.findall(result.stdout), ""


# The journal is the ledger of what was issued. It is whole where it reaches back as far as a
# certificate lives, or back to the key's first hand-over to the signer's host: a key signs
# nothing before it lies there, so a signer younger than the window with a journal from then on
# has nothing unseen. Otherwise a certificate issued earlier may exist unseen, which is no
# "nothing to revoke".
OPEN_LEDGER = 3
# The moment is the controller's, the journal's first line the host's, written when the unit
# starts a few seconds later. A host clock up to this far ahead still passes; a journal that
# lost its first minutes passes too, and nothing signs in them: the first request needs a
# person's enrolment.
HANDOVER_SKEW_SEC = 600
NO_REACH = ("the signer's journal does not reach back {days} days (nothing of the signer older "
            "than the window): a certificate issued earlier is not seen; the signer's key has "
            "no recorded hand-over, so a young signer cannot be told from a lost journal")
LOST = ("the signer's journal does not reach back to the key's first hand-over to this host "
        "({handed}): the journal was lost or cut, or the host rebuilt with the same key; a "
        "certificate issued earlier is not seen")


def _journal_before(unit: str, until: str) -> bool:
    older = run(["journalctl", "-u", unit, "-o", "cat", "--no-pager", "--until", until,
                 "-n", "1"], timeout=120.0)
    return older.ok and bool(older.stdout.strip())


def ledger_short(unit: str, days: int, handed: str) -> str:
    """"" where the journal shows every certificate the signer's key ever signed, else why it
    may not. `handed` is when the key first lay on the signer's host, from the store that holds
    the key; a rebuilt host gets the old moment, so only a journal that starts with the key
    passes. Without it a young signer answers no: the safe side, since an empty ledger and a
    lost one look alike."""
    if _journal_before(unit, f"-{days}d"):
        return ""
    if not handed:
        return NO_REACH.format(days=days)
    limit = datetime.datetime.fromisoformat(handed).timestamp() + HANDOVER_SKEW_SEC
    return "" if _journal_before(unit, f"@{int(limit)}") else LOST.format(handed=handed)


def _print_issued(args: argparse.Namespace, entries: list[dict[str, str]], short: str) -> int:
    gone: set[str] = set()
    why = ""
    if entries:
        body, why = fetch_crl(args.ca_url + CRL_PATH, args.root)
        if not why:
            gone, why = revoked_serials(body)
    if why:
        print(why, file=sys.stderr)
        return 1
    found = []
    for entry in entries:
        names, unread = mail_names(entry.pop("certificate"))
        found.append({**entry, "names": names, "unread": unread,
                      "revoked": entry["serial"] in gone})
    print(json.dumps({"certificates": found, "short": short}), flush=True)
    return 0


def revoke_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-ca-revoke", description=__doc__)
    who = parser.add_mutually_exclusive_group()
    who.add_argument("--serial", help="one certificate's serial, decimal")
    who.add_argument("--person", help="a login: every certificate still valid issued to it")
    parser.add_argument("--ca-url", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--provisioner", required=True, help="the revoke provisioner")
    parser.add_argument("--key", required=True, help="its private JWK")
    parser.add_argument("--days", type=int, required=True,
                        help="the longest validity the signer issues: the journal looked back")
    parser.add_argument("--unit", default="step-ca.service")
    parser.add_argument("--key-handed", default="", metavar="ISO_TIME",
                        help="when the signer's key first lay on this host: a journal that "
                             "starts with it is whole although younger than --days")
    parser.add_argument("--except", dest="keep", metavar="SERIAL",
                        help="with --person: the one certificate left valid, the one just "
                             "signed; every other still valid is the replaced machine's")
    parser.add_argument("--list", action="store_true",
                        help="with --person: print the serials still valid and not on the "
                             "signer's CRL, revoke none")
    parser.add_argument("--issued", action="store_true",
                        help="print as JSON every certificate still valid, of --person where "
                             "given, with its names and whether it is revoked; revoke none")
    args = parser.parse_args(argv)
    if args.list and not args.person:
        parser.error("--list goes with --person")
    if args.keep and not args.person:
        parser.error("--except goes with --person")
    if args.issued and (args.serial or args.list):
        parser.error("--issued goes alone or with --person")
    if not args.issued and not (args.serial or args.person):
        parser.error("one of --serial, --person and --issued")
    short = ""
    if args.key_handed:
        try:
            datetime.datetime.fromisoformat(args.key_handed)
        except ValueError:
            parser.error("--key-handed is a time, YYYY-MM-DDTHH:MM:SSZ")
    if args.serial:
        serials = [args.serial]
    else:
        log = run(["journalctl", "-u", args.unit, "-o", "cat", "--no-pager",
                   "--since", f"-{args.days}d"], timeout=120.0, limit=256 << 20)
        if not log.ok:
            print(f"cannot read the signer's journal: {log.stderr.strip()}", file=sys.stderr)
            return 1
        entries = [e for e in ledger(log.stdout.splitlines(), time.time())
                   if args.person in (None, e["login"]) and e["serial"] != args.keep]
        serials = [e["serial"] for e in entries]
        short = ledger_short(args.unit, args.days, args.key_handed)
    if args.issued:
        return _print_issued(args, entries, short)
    if args.list:
        if serials:
            body, why = fetch_crl(args.ca_url + CRL_PATH, args.root)
            gone, why = (set(), why) if why else revoked_serials(body)
            if why:
                print(why, file=sys.stderr)
                return 1
            serials = [s for s in serials if s not in gone]
        print("\n".join(serials), flush=True)
        if short:
            print(short, file=sys.stderr)
        return OPEN_LEDGER if short else 0
    common = ["--ca-url", args.ca_url, "--root", args.root]
    failed = 0
    for serial in serials:
        token = run(["step", "ca", "token", serial, "--revoke", "--provisioner",
                     args.provisioner, "--key", args.key, *common], timeout=TIMEOUT_SEC)
        done = run(["step", "ca", "revoke", serial, "--token", token.stdout.strip(), *common],
                   timeout=TIMEOUT_SEC) if token.ok else token
        if done.ok or "already revoked" in done.stderr:
            print(f"revoked {serial}", flush=True)
        else:
            failed += 1
            print(f"cannot revoke {serial}: {done.stderr.strip()}", file=sys.stderr)
    if short:
        print(short, file=sys.stderr)
        return OPEN_LEDGER if not failed else 1
    if not serials:
        print("nothing to revoke", flush=True)
    return 1 if failed else 0


_PEM_BLOCK = re.compile(
    r"-----BEGIN CERTIFICATE-----\n[A-Za-z0-9+/=\n]+?-----END CERTIFICATE-----\n")
MAX_REQUEST = 1024


def _issued_wrong(chain: list[str], names: list[str]) -> str:
    """Why the certificate step-ca issued is not what was asked, "" where it is: its
    identities are exactly `names`. The template refuses where the token names none; this
    is the check of what came out, whatever the template did."""
    if not chain:
        return "the signer's answer holds no certificate"
    body = "".join(line for line in chain[0].splitlines() if not line.startswith("-----"))
    found, why = mail_names(body)
    if why:
        return why
    if sorted(found) != sorted(names):
        serial = run(["openssl", "x509", "-noout", "-serial"], timeout=TIMEOUT_SEC, input=chain[0])
        number = serial.stdout.strip().partition("=")[2]
        return (f"it names {len(found)} identities, not the {len(names)} asked"
                + (f", serial {int(number, 16)}" if number else ""))
    return ""


def sign_main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fundament-ca-sign", description="sign one person's "
                                     "VPN request at the signer")
    parser.add_argument("login", help="the person: the certificate's subject, which the "
                        "request's common name must equal")
    parser.add_argument("names", nargs="+", help="the identities the certificate names")
    parser.add_argument("--ca-url", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--provisioner", required=True, help="the enrol provisioner")
    parser.add_argument("--key", required=True, help="its private JWK")
    args = parser.parse_args(argv)
    try:
        der = base64.b64decode(sys.stdin.read().strip(), validate=True)
    except ValueError:
        print("the request on stdin is not base64", file=sys.stderr)
        return 1
    if not der or len(der) > MAX_REQUEST:
        print(f"the request is empty or more than {MAX_REQUEST} bytes", file=sys.stderr)
        return 1
    body = base64.b64encode(der).decode()
    pem = ("-----BEGIN CERTIFICATE REQUEST-----\n"
           + "".join(body[i:i + 64] + "\n" for i in range(0, len(body), 64))
           + "-----END CERTIFICATE REQUEST-----\n")
    common = ["--ca-url", args.ca_url, "--root", args.root]
    with tempfile.TemporaryDirectory(prefix="fundament-ca-sign-") as tmp:
        request, claims, out = (f"{tmp}/{name}" for name in ("request.csr", "claims.json",
                                                              "out.crt"))
        for path, text in ((request, pem), (claims, json.dumps({"names": args.names}))):
            with open(path, "w", encoding="ascii") as handle:
                handle.write(text)
        token = run(["step", "ca", "token", args.login, "--provisioner", args.provisioner,
                     "--key", args.key, "--set-file", claims, *common], timeout=TIMEOUT_SEC)
        done = run(["step", "ca", "sign", "--token", token.stdout.strip(), request, out,
                    *common], timeout=TIMEOUT_SEC) if token.ok else token
        if not done.ok:
            print(f"the signer did not sign: {done.stderr.strip()}", file=sys.stderr)
            return 1
        with open(out, encoding="ascii") as handle:
            chain = _PEM_BLOCK.findall(handle.read())
    wrong = _issued_wrong(chain, args.names)
    if wrong:
        print(f"the signer issued a certificate that is not the one asked for ({wrong}); it "
              "is not handed on, and it stays in the signer's journal: "
              f"fundament-ca-revoke --serial N revokes it", file=sys.stderr)
        return 1
    print(json.dumps({"chain": chain}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(expiry_main())
