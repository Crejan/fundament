"""The host certificates the site has revoked: the serials the site CA's CRL names.

The file is `public/site/ca/revoked.txt`, written by `fundament ca revoke --host` and never by
hand: one line per revocation, the serial in decimal and the time, UTC. The site CA signs the CRL
from it at a run (`fundament.core.site_ca_sign`, kind crl); the file is the whole record, since
the controller keeps none of what it signed.
"""

from __future__ import annotations

import datetime
import re
from typing import Any

from .entities import Site

REVOKED_FILE = "public/site/ca/revoked.txt"
HEADER = (
    "# The host certificates of the site CA that are revoked, one per line: the serial in\n"
    "# decimal, then the time, UTC. Written by `fundament ca revoke --host`, never by\n"
    "# hand.\n")
TIME = "%Y-%m-%dT%H:%M:%SZ"
_LINE = re.compile(r"(\d+) (\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)")
# RFC 5280: a serial is at most 20 octets, and positive.
_MAX_SERIAL = 1 << 159


def parse(text: str) -> tuple[tuple[str, str], ...]:
    """(serial, time) of each line, in file order. A line that is neither a comment nor a
    serial with a time, a serial out of range and a serial named twice are refused."""
    rows: list[tuple[str, str]] = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        found = _LINE.fullmatch(line)
        if found is None:
            raise ValueError(f"line {number}: expected `<decimal serial> <YYYY-MM-DDTHH:MM:SSZ>`")
        serial, when = found.groups()
        if not 0 < int(serial) < _MAX_SERIAL or serial != str(int(serial)):
            raise ValueError(f"line {number}: {serial} is no certificate serial")
        try:
            datetime.datetime.strptime(when, TIME)
        except ValueError:
            raise ValueError(f"line {number}: {when} is no time") from None
        if any(serial == held for held, _ in rows):
            raise ValueError(f"line {number}: serial {serial} is named twice")
        rows.append((serial, when))
    return tuple(rows)


def line(serial: str, now: datetime.datetime) -> str:
    return f"{serial} {now.astimezone(datetime.UTC).strftime(TIME)}\n"


def revoked_rows(site: Site) -> list[dict[str, Any]]:
    """What the roles that publish the CRL are bound to: {serial, at} per revocation."""
    return [{"serial": serial, "at": when} for serial, when in site.revoked_host_certificates]
