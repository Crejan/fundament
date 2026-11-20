"""fundament-dns-source-static <settings>: the records the service lists, as they are."""

from __future__ import annotations

import json
import sys

from ..settings import SettingsError
from . import settings


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: fundament-dns-source-static <settings>", file=sys.stderr)
        return 2
    try:
        records = settings(args[0])["source"].get("records")
    except SettingsError as exc:
        print(exc, file=sys.stderr)
        return 1
    if not isinstance(records, list):
        print(f"{args[0]}: source.records is no list", file=sys.stderr)
        return 1
    json.dump(records, sys.stdout)
    return 0
