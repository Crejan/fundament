"""Controller-local settings: where this controller finds the site's store.

`~/.config/fundament/secrets/<key>.toml`, the key being the site's name and base domain
(`SiteView.key`): one table per provider type and `[site]`, whose store it is (`owner`). A run
overrides a provider's key with `FUNDAMENT_SECRETS_<TYPE>_<KEY>` (type upper case, hyphens as
underscores). The site repository says which provider; only the controller knows where its
checkout sits.

The file says where the store is, so it is held to the store's path rule (decision 40): an
agent that could rewrite it could point the operator's next write at a store it reads.
"""

from __future__ import annotations

import os
import re
import stat
import tomllib
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from .errors import SettingsError, StoreDenied

ENV_PREFIX = "FUNDAMENT_SECRETS_"
# The one table that is no provider type: whose store the settings are for (`owner`).
OWNER, OWNER_KEY = "site", "repository"
_COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")


def _home() -> Path:
    """The real passwd home: the path rule refuses a path through a symlink, and a symlinked
    home (a Linux /home link, a macOS /tmp) is the controller's, not an agent's pointer."""
    from .provider import caller_home

    return caller_home()


def settings_path(key: str) -> Path:
    return _home() / ".config" / "fundament" / "secrets" / f"{key}.toml"


def _trusted(file: Path) -> None:
    """The settings file passes the path rule, is the caller's and nobody else writes it;
    StoreDenied otherwise, a boundary violation and not a setting to fix."""
    from .provider import outside_sandbox

    problem = outside_sandbox(file)
    if problem:
        raise StoreDenied(f"settings file {problem}")
    info = os.stat(file)
    if info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) & 0o022:
        raise StoreDenied(f"{file}: owner uid {info.st_uid}, mode "
                            f"{stat.S_IMODE(info.st_mode):04o}; the settings file must be owned "
                            f"by uid {os.getuid()} and not group or other writable")


def _read(file: Path) -> dict[str, Any]:
    """The file's tables, held to the path rule; no file is none."""
    try:
        if not os.path.lexists(file):
            return {}
        _trusted(file)
        return tomllib.loads(file.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as exc:
        raise SettingsError(f"{file}: unreadable: {exc}") from None
    except tomllib.TOMLDecodeError as exc:
        raise SettingsError(f"{file}: not TOML: {exc}") from None


def recorded_owner(file: Path) -> str | None:
    """The root commit the settings file records, None where it records none."""
    table = _read(file).get(OWNER)
    if table is None:
        return None
    root = table.get(OWNER_KEY) if isinstance(table, dict) and len(table) == 1 else None
    if not isinstance(root, str) or not _COMMIT.fullmatch(root):
        raise SettingsError(
            f"{file}: the table [{OWNER}] holds {OWNER_KEY} alone, the root commit of the site "
            "repository in quotes (`git rev-list --max-parents=0 --first-parent HEAD` in the "
            "site checkout prints it)")
    return root


def load_settings(key: str, *, path: str | os.PathLike | None = None,
                  env: Mapping[str, str] = os.environ,
                  types: Iterable[str] | None = None) -> dict[str, dict[str, Any]]:
    """The settings per provider type; no file is no settings (the provider is unconfigured)."""
    if types is None:
        from .provider import provider_types

        types = provider_types()
    types = list(types)
    file = Path(path) if path is not None else settings_path(key)
    out: dict[str, dict[str, Any]] = {}
    for type_, table in _read(file).items():
        if type_ == OWNER:
            continue
        if type_ not in types:
            raise SettingsError(f"{file}: [{type_}] is not a provider type "
                                f"(known: {', '.join(types) or 'none'})")
        if not isinstance(table, dict):
            raise SettingsError(f"{file}: {type_} is a table of settings")
        out[type_] = dict(table)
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
