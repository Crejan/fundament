"""The bot credential file Zulip hands out, read as what it is.

Stdlib only and free of the service's dependencies, so the parser can be
exercised without them.
"""

from __future__ import annotations

import configparser


def read_zuliprc(path: str) -> tuple[str, str, str]:
    """email, key and site from the zuliprc Zulip hands out for a bot.

    INI, not TOML: the values are unquoted, so tomllib refuses the file. No
    inline comment prefixes and no interpolation, so a key containing # or %
    survives verbatim.
    """
    parser = configparser.ConfigParser(interpolation=None)
    if not parser.read(path, encoding="utf-8"):
        raise RuntimeError(f"{path}: missing or unreadable")
    if not parser.has_section("api"):
        raise RuntimeError(f"{path}: no [api] section, so it is not a zuliprc")
    missing = [k for k in ("email", "key", "site") if not parser["api"].get(k)]
    if missing:
        raise RuntimeError(f"{path}: [api] lacks {', '.join(missing)}")
    return (parser["api"]["email"], parser["api"]["key"],
            parser["api"]["site"])
