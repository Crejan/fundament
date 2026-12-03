"""What a program that asks a directory through `ldapsearch` needs: the kit's interpreter sees
no distribution package, so the answer is LDIF and the question a filter string."""

from __future__ import annotations

import base64


def parse_ldif(text: str) -> list[tuple[str, dict[str, list[bytes]]]]:
    """Entries of `ldapsearch -LLL -o ldif-wrap=no` as (dn, {attribute: [bytes]}),
    attribute names lowercased and without their options (`;binary`). Strict:
    a line that is not LDIF raises, because a half-read answer drops entries."""
    entries: list[tuple[str, dict[str, list[bytes]]]] = []
    entry: dict[str, list[bytes]] | None = None
    for line in text.splitlines():
        if not line.strip():
            entry = None
            continue
        if line.startswith("#"):
            continue
        name, marker, rest = line.partition(":")
        if not marker or line[0] == " " or rest.startswith("<"):
            raise ValueError(f"not an LDIF line: {line[:60]!r}")
        # `attr:: base64`, for a certificate and for any value that is not plain ASCII.
        if rest.startswith(":"):
            value = base64.b64decode(rest[1:].strip(), validate=True)
        else:
            value = rest.strip().encode("utf-8")
        key = name.lower().split(";")[0]
        if key == "dn":
            entry = {}
            entries.append((value.decode("utf-8", "replace"), entry))
        elif entry is not None:
            entry.setdefault(key, []).append(value)
        elif key != "ref":  # a search reference stands alone and names another server
            raise ValueError(f"an LDIF attribute outside an entry: {line[:60]!r}")
    return entries


def escape_filter(value: str) -> str:
    """RFC 4515: the five characters a filter value may not carry bare."""
    return "".join(f"\\{ord(char):02x}" if char in "\\*()\0" else char for char in value)
