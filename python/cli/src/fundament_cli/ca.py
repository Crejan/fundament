"""`fundament ca client-config [SITE_DIR]` and `fundament ca revoke [SITE_DIR] <serial|person>`.

client-config prints, as JSON, what a person's device needs to enrol at the site's online
signer and renew there: its URL, the root's fingerprint, the provisioner names, the VPN
validity and when to renew, the CRL's URL. A tool outside the product (or a site's device
management) relies on exactly these keys. revoke runs `identity.ca_revoke` on the signer's
host: a decimal serial, or a person's login for every certificate still valid issued to them.
"""

from __future__ import annotations

import argparse
import json
import sys

from fundament_model import ModelError, load_site
from fundament_model.ca import client_config
from fundament_secrets.errors import SettingsError
from fundament_secrets.site import site_directory

from .converge.errors import OK, USAGE


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament ca", description=__doc__.splitlines()[0],
                                allow_abbrev=False)
    verbs = p.add_subparsers(dest="verb", required=True)
    cfg = verbs.add_parser("client-config", help="the enrolment contract, JSON on stdout")
    cfg.add_argument("site_dir", metavar="SITE_DIR", nargs="?",
                     help="the site directory (default: the nearest site.yml at or above .)")
    rev = verbs.add_parser("revoke", help="revoke a serial or a person's certificates")
    rev.add_argument("site_dir", metavar="SITE_DIR", nargs="?",
                     help="the site directory (default: the nearest site.yml at or above .)")
    rev.add_argument("target", metavar="SERIAL|PERSON",
                     help="a decimal serial, or a person's login")
    rev.add_argument("--check", action="store_true", help="say what would run, revoke nothing")
    return p


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    try:
        args = parser().parse_args(argv)
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    try:  # before either verb: the play of revoke would take a part's path, and a part has no CA
        site_dir = site_directory(args.site_dir)
    except SettingsError as exc:
        print(f"model: {exc}", file=sys.stderr)
        return USAGE
    if args.verb == "revoke":
        from .converge.play import main as play

        key = "cert_serial" if args.target.isdigit() else "person"
        site = [args.site_dir] if args.site_dir else []
        return play([*site, "identity.ca_revoke", "-e", f"{key}={args.target}",
                     *(["--check"] if args.check else [])])
    try:
        site = load_site(site_dir.resolve())
        config = client_config(site)
    except ModelError as exc:
        for line in exc.problems:
            print(f"model: {line}", file=sys.stderr)
        return USAGE
    print(json.dumps(config, indent=2, sort_keys=True))
    return OK
