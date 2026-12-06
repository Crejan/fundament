"""`fundament clients [--site DIR]`: the OIDC clients the site's issuer carries.

With the site's own IdP the converge makes them; with an external issuer (a `site.yml`
provider of type `oidc-issuer`) nothing can, so this is the list the operator registers by
hand at the provider: per client its name, redirect URIs, web origins, logout return URIs and
the imported slots the assigned id and the secret go into. The store is not opened, so no id
is printed. One block per client on stdout; exit 0, or 2 when the site does not load.
"""

from __future__ import annotations

import argparse
import sys

from fundament_model import ModelError, idp_clients, load_site
from fundament_model.hosted import external_issuer
from fundament_secrets.errors import SettingsError
from fundament_secrets.site import add_site_option, site_directory

from .converge.errors import OK, USAGE


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fundament clients", description=__doc__.splitlines()[0],
                                allow_abbrev=False)
    add_site_option(p)
    return p


def main(argv: list[str] | None = None) -> int:
    try:
        args = parser().parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit as exc:
        return OK if exc.code == 0 else USAGE
    try:
        site = load_site(site_directory(args.site).resolve())
    except (SettingsError, ModelError) as exc:
        for line in getattr(exc, "problems", None) or [str(exc)]:
            print(f"model: {line}", file=sys.stderr)
        return USAGE
    external = external_issuer(site)
    who = (f"register at {external.issuer} by hand" if external
           else "the site's IdP converge makes these")
    clients = idp_clients(site)
    print(f"clients {site.info.name}: {len(clients)}; {who}", file=sys.stderr)
    for c in clients:
        print(f"client {c.id} ({c.kind}, {c.protocol}, "
              f"{'confidential' if c.confidential else 'public'})")
        if external and c.kind == "portal":
            # The provider admits the organisation's accounts only: the portal's one check.
            print("  user type Internal")
        for label, values in (("redirect", c.redirect_uris), ("origin", c.web_origins),
                              ("logout", c.post_logout_uris)):
            for value in values:
                print(f"  {label} {value}")
        if c.id_ref:
            print(f"  id {c.id_ref}")
        if c.secret_ref:
            print(f"  secret {c.secret_ref}")
    return OK
