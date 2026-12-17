"""`fundament query [--site DIR] domain | realm | host HOST | service SERVICE`: one value of
the loaded model per line, for a hand script or a page that must not write a name out a
second time (`doc/model/names.md#reading-the-names`).

`domain` is the base domain, `realm` the site's Kerberos realm (derived from the domain where
site.yml states none). `host` is the host's names, its FQDN first. `service` is the names the
service is published under, one per publication's canonical name, else the FQDN of the host
that provides it. It reads the working tree, a store never, and writes nothing: an agent may
run it.

Exit: 0, 1 the host or the service names nothing, 2 refused (usage, the site does not load,
no such host or service).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from fundament_model import ModelError, load_site
from fundament_model.entities import Site
from fundament_model.query import fqdn, names
from fundament_secrets.errors import SettingsError
from fundament_secrets.site import add_site_option, site_directory

from .converge.errors import FAILED, OK, USAGE


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament query", description=__doc__.splitlines()[0],
                                allow_abbrev=False)
    what = p.add_subparsers(dest="what", required=True)
    verbs = [what.add_parser("domain", help="the base domain"),
             what.add_parser("realm", help="the Kerberos realm"),
             what.add_parser("host", help="a host's names, its FQDN first"),
             what.add_parser("service", help="the names a service is published under")]
    verbs[2].add_argument("host")
    verbs[3].add_argument("service")
    add_site_option(p, *verbs)
    return p


def host_names(site: Site, host: str) -> list[str]:
    if host not in site.hosts:
        raise ModelError([f"no host {host}"])
    own = fqdn(site, host)
    rest = sorted({n.fqdn for n in names(site, host)} - {own})
    return [*([own] if own else []), *rest]


def service_names(site: Site, service: str) -> list[str]:
    svc = site.services.get(service)
    if svc is None:
        raise ModelError([f"no service {service}"])
    published = list(dict.fromkeys(f"{pub.names[0]}.{site.info.base_domain}"
                                   for pub in svc.publish))
    if published or svc.provider_host is None:
        return published
    return host_names(site, svc.provider_host)[:1]


def main(argv: list[str] | None = None) -> int:
    try:
        args = parser().parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    try:
        site = load_site(Path(site_directory(args.site)))
        if args.what == "domain":
            out = [site.info.base_domain]
        elif args.what == "realm":
            out = [site.info.realm]
        elif args.what == "host":
            out = host_names(site, args.host)
        else:
            out = service_names(site, args.service)
    except (SettingsError, ModelError) as exc:
        for line in getattr(exc, "problems", [str(exc)]):
            print(f"query: {line}", file=sys.stderr)
        return USAGE
    for line in out:
        print(line)
    return OK if out else FAILED
