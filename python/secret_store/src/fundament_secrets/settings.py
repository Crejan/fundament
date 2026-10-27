"""Controller-local settings: where this controller finds the site's store.

`~/.config/fundament/<site>.toml`, one table per provider type; a run overrides a key
with `FUNDAMENT_SECRETS_<TYPE>_<KEY>` (type upper case, hyphens as underscores). The site
repository says which provider; only the controller knows where its checkout sits.
"""

from __future__ import annotations

import os
import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .errors import SettingsError

ENV_PREFIX = "FUNDAMENT_SECRETS_"


def settings_path(site: str) -> Path:
    return Path.home() / ".config" / "fundament" / f"{site}.toml"


def load_settings(site: str, *, path: str | os.PathLike | None = None,
                  env: Mapping[str, str] = os.environ,
                  types: Iterable[str] | None = None) -> dict[str, dict[str, Any]]:
    """The settings per provider type; no file is no settings (the provider is unconfigured)."""
    if types is None:
        from .provider import provider_types

        types = provider_types()
    types = list(types)
    file = Path(path) if path is not None else settings_path(site)
    out: dict[str, dict[str, Any]] = {}
    try:
        data = tomllib.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError:
        data = {}
    except (OSError, UnicodeDecodeError) as exc:
        raise SettingsError(f"{file}: unreadable: {exc}") from None
    except tomllib.TOMLDecodeError as exc:
        raise SettingsError(f"{file}: not TOML: {exc}") from None
    for key, table in data.items():
        if key not in types:
            raise SettingsError(f"{file}: [{key}] is not a provider type "
                                f"(known: {', '.join(types) or 'none'})")
        if not isinstance(table, dict):
            raise SettingsError(f"{file}: {key} is a table of settings")
        out[key] = dict(table)
    tokens = {t.upper().replace("-", "_"): t for t in types}
    for name, value in env.items():
        if not name.startswith(ENV_PREFIX):
            continue
        rest = name[len(ENV_PREFIX):]
        # The longest type token first, so one type's name cannot shadow another's prefix.
        match = next((tok for tok in sorted(tokens, key=len, reverse=True)
                      if rest.startswith(tok + "_") and len(rest) > len(tok) + 1), None)
        if match is None:
            raise SettingsError(f"{name}: names no provider type "
                                f"(known: {', '.join(types) or 'none'})")
        out.setdefault(tokens[match], {})[rest[len(match) + 1:].lower()] = value
    return out
