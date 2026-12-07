"""`fundament ca client-config`, `ca list` and `ca revoke`, each with `[--site DIR]`.

client-config prints, as JSON, what a person's device needs to enrol at the site's online
signer and renew there: its URL, the root's fingerprint, the provisioner names, the VPN
validity and when to renew, the CRL's URL. A tool outside the product (or a site's device
management) relies on exactly these keys. list runs `network.vpn_list`: every certificate the
signer issued that is still valid, whether it is revoked, the segments it names that no longer
admit its person, and the revocation list each appliance holds. revoke runs
`identity.ca_revoke`: a decimal serial, or a person's login for every certificate still valid
issued to them, at the signer and then on the appliances, whose live tunnels of the person end.
revoke --host takes a host certificate's serial, which the site CA signed: it goes into
public/site/ca/revoked.txt, and the play storage.nfs_crl signs the CRL from that file and takes it
to the NFS-over-TLS servers.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from fundament_model import ModelError, load_site
from fundament_model.ca import client_config, signer
from fundament_model.entities import Site
from fundament_model.revocations import HEADER, REVOKED_FILE
from fundament_model.revocations import line as revocation_line
from fundament_model.revocations import parse as parse_revocations
from fundament_model.vpn import appliances, crl_held, listing
from fundament_secrets.errors import SettingsError
from fundament_secrets.site import add_site_option, site_directory

from .converge import cli
from .converge.errors import FAILED, OK, USAGE

LIST_PLAY = "network.vpn_list"


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament ca", description=__doc__.splitlines()[0],
                                allow_abbrev=False)
    verbs = p.add_subparsers(dest="verb", required=True)
    cfg = verbs.add_parser("client-config", help="the enrolment contract, JSON on stdout")
    lst = verbs.add_parser("list", help="every certificate the signer issued that is valid")
    lst.add_argument("person", metavar="PERSON", nargs="?", help="one person's alone")
    lst.add_argument("--json", action="store_true", help="the report as JSON")
    rev = verbs.add_parser("revoke", help="revoke a serial or a person's certificates")
    rev.add_argument("target", metavar="SERIAL|PERSON",
                     help="a decimal serial, or a person's login")
    rev.add_argument("--host", action="store_true",
                     help="the serial is a host certificate's (the site CA's), not the signer's")
    rev.add_argument("--check", action="store_true", help="say what would run, revoke nothing")
    add_site_option(p, cfg, lst, rev)
    return p


def report(site: Site, reported: dict[str, Any]) -> dict[str, Any]:
    """What the list play stated, read against the model: {certificates, appliances,
    unanswered}. A holder that stated nothing is named in `unanswered`; its silence is
    never an empty answer."""
    stated = reported.get("stated") or {}

    def said(key: str, host: str | None = None) -> list[Any]:
        return [row for name, facts in stated.items() if host in (None, name)
                for row in facts.get(key, [])]

    found = signer(site)
    assert found is not None  # the verb refused a site without one
    issued = said("vpn_issued", found.host)
    unanswered = [] if issued else [f"the signer on {found.host}: nothing is listed"]
    certificates = listing(site, issued[0]["certificates"], said("vpn_member_of")) \
        if issued else []
    if issued and issued[0]["short"]:
        unanswered.append(f"the signer on {found.host}: {issued[0]['short']}")
    unanswered += [f"{c['login']}, certificate {c['serial']}: {c['not_confirmed']}"
                   for c in certificates if c["not_confirmed"] and not c["revoked"]]
    revoked = [c["serial"] for c in certificates if c["revoked"]]
    held = []
    for box in appliances(site):
        row: dict[str, Any] = {"host": box["host"]}
        answer = said("vpn_appliance_crl", box["host"])
        if not box["managed"]:
            row["not_read"] = "it keeps its own IPsec: look there"
        elif not answer or "failed" in answer[0]:
            row["not_read"] = answer[0]["failed"] if answer else "no answer"
        else:
            try:
                row |= crl_held(answer[0]["text"], revoked)
            except ValueError:
                row["not_read"] = "it holds no revocation list of the signer"
        if "not_read" in row:
            unanswered.append(f"appliance {box['host']}: {row['not_read']}")
        elif row["lacks"]:
            unanswered.append(f"appliance {box['host']}: its list lacks the revoked "
                              f"{', '.join(row['lacks'])}")
        held.append(row)
    return {"certificates": certificates, "appliances": held, "unanswered": unanswered}


def lines(found: dict[str, Any]) -> list[str]:
    out = []
    for c in found["certificates"]:
        state = "revoked" if c["revoked"] else "valid"
        out.append(f"{state:<8} {c['serial']}  {c['login']}  ends {c['valid_to']}  "
                   f"segments: {', '.join(c['segments']) or 'none'}")
        if c["no_longer"] and not c["revoked"]:
            out.append(f"{'':<9}no longer admitted: {', '.join(c['no_longer'])}; do: "
                       f"fundament ca revoke {c['serial']}")
    if not found["certificates"]:
        out.append("no certificate of the signer is valid")
    out += [f"appliance {a['host']}: revocation list of {a['made']}, the next due {a['next']}"
            for a in found["appliances"] if "made" in a]
    out += [f"not answered: {line}" for line in found["unanswered"]]
    return out


def _list(site_dir: Path, site: Site, args: argparse.Namespace) -> int:
    """Exit 0 only where every holder answered, every appliance names every revocation and no
    valid certificate opens a segment that no longer admits its person."""
    from .converge import play as plays

    run = argparse.Namespace(site=str(site_dir), playbook=LIST_PLAY,
                             extra=[f"person={args.person}"] if args.person else [],
                             check=True, diff=False)
    seen: dict[str, Any] = {}

    def body(facts: dict[str, Any]) -> int:
        seen["facts"] = facts
        return plays.play(run, facts)

    code = cli.run_verb(body, "play", ask=not args.json)
    found = report(site, (seen.get("facts") or {}).get("play") or {})
    print(json.dumps(found, indent=2) if args.json else "\n".join(lines(found)), flush=True)
    if code not in (OK, FAILED):
        return code
    stale = any(c["no_longer"] and not c["revoked"] for c in found["certificates"])
    return FAILED if code != OK or found["unanswered"] or stale else OK


def revoke_host(site_dir: Path, args: argparse.Namespace) -> int:
    """A host certificate of the site CA: its serial into the site's list, then the CRL signed
    from the list and taken to the servers. The list is written first and is the record: a
    server that does not answer is named by the play and takes the list at its next converge."""
    import datetime

    from .converge.play import agent_refusal
    from .converge.play import main as play

    if refusal := agent_refusal("storage.nfs_crl"):  # before the list is written
        print(refusal, file=sys.stderr)
        return USAGE
    if not args.target.isdigit():
        found = args.target.removeprefix("serial=").replace(":", "")
        how = (f"`python3 -c 'print(int(\"{found}\", 16))'` converts what you gave"
               if re.fullmatch(r"[0-9A-Fa-f]+", found) else
               "`python3 -c 'import sys; print(int(sys.argv[1], 16))'` converts it, given the "
               "hex after serial= as its argument")
        print("model: --host takes the serial in decimal: `openssl x509 -noout -serial` prints "
              f"it in hex, {how}", file=sys.stderr)
        return USAGE
    serial = str(int(args.target))
    path = site_dir / REVOKED_FILE
    try:
        held = path.read_text(encoding="ascii") if path.exists() else ""
        known = {s for s, _ in parse_revocations(held)}
    except (OSError, ValueError) as exc:
        print(f"model: {REVOKED_FILE}: {exc}", file=sys.stderr)
        return USAGE
    if serial in known:
        print(f"{serial} is in {REVOKED_FILE} already; the CRL is taken to the servers again")
    elif args.check:
        print(f"would add {serial} to {REVOKED_FILE}, then run storage.nfs_crl")
        return OK
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((held or HEADER) + revocation_line(serial, datetime.datetime.now(
            datetime.UTC)), encoding="ascii")
        print(f"revoked {serial}: written to {REVOKED_FILE}; commit it, a converge from a "
              "checkout without it signs a list without the serial", flush=True)
    site = ["--site", args.site] if args.site else []
    return play([*site, "storage.nfs_crl", *(["--check"] if args.check else [])])


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    try:  # before either verb: the play of revoke would take a part's path, and a part has no CA
        site_dir = site_directory(args.site)
    except SettingsError as exc:
        print(f"model: {exc}", file=sys.stderr)
        return USAGE
    if args.verb == "revoke" and args.host:
        return revoke_host(site_dir, args)
    if args.verb == "revoke":
        from .converge.play import main as play

        key = "cert_serial" if args.target.isdigit() else "person"
        site = ["--site", args.site] if args.site else []
        return play([*site, "identity.ca_revoke", "-e", f"{key}={args.target}",
                     *(["--check"] if args.check else [])])
    try:
        site = load_site(site_dir.resolve())
        if args.verb == "list":
            if signer(site) is None:
                raise ModelError([f"site {site.info.name}: no ca service; the controller keeps "
                                  "no record of what it signed"])
            return _list(site_dir.resolve(), site, args)
        config = client_config(site)
    except ModelError as exc:
        for line in exc.problems:
            print(f"model: {line}", file=sys.stderr)
        return USAGE
    print(json.dumps(config, indent=2, sort_keys=True))
    return OK
