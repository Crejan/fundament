"""The site as the store sees it, reached through one entry point the model registers.

This package never imports the model: `fundament.secrets.site` names a callable
`load(site_dir) -> SiteView`, registered by fundament-model.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path

from .errors import SettingsError
from .routes import StoreConfig
from .slots import DerivedSlot

GROUP = "fundament.secrets.site"
# The file at a site directory's root; what tells a directory from its parents.
SITE_FILE = "site.yml"


def site_directory(argument: str | os.PathLike | None, cwd: str | os.PathLike | None = None
                   ) -> Path:
    """The site directory a fundament command works on (fix-7): `argument` resolved against
    the working directory, absolute and lexically normalised; without one, the nearest
    directory at or above the working directory that holds `site.yml`. Every rule a command
    has for the path (the boundary's real-path rule, the characters ssh cannot carry) runs on
    the result, so a relative spelling and an omitted site behave as the absolute path would."""
    here = Path(os.path.abspath(os.getcwd() if cwd is None else cwd))
    if argument is not None:
        return Path(os.path.normpath(here / os.fspath(argument)))
    for candidate in (here, *here.parents):
        if (candidate / SITE_FILE).is_file():
            return candidate
    raise SettingsError(f"no {SITE_FILE} at or above {here}; name the site directory")


def site_key(name: str, base_domain: str) -> str:
    """What a site goes by on a controller: its store, its converge settings, its run state. A
    path component, made here alone and never taken apart. A site name holds no dot, so two
    different pairs never make one key: sites of one name meet only under one base domain."""
    return f"{name}.{base_domain}"


@dataclass(frozen=True)
class SiteView:
    name: str
    site_dir: Path
    config: StoreConfig | None
    base_domain: str
    # namespace -> entity names; None: the model does not model the namespace yet.
    entities: Mapping[str, frozenset[str] | None] = field(default_factory=dict)
    slots: tuple[DerivedSlot, ...] = ()
    # pointer ref -> the owning ref it shares.
    shared: Mapping[str, str] = field(default_factory=dict)

    @property
    def key(self) -> str:
        return site_key(self.name, self.base_domain)


def load_view(site_dir: str | Path) -> SiteView:
    found = list(entry_points(group=GROUP))
    if not found:
        raise SettingsError(f"no site loader registered in {GROUP}; install fundament-model")
    if len(found) > 1:
        raise SettingsError(f"{GROUP}: more than one site loader "
                            f"({', '.join(ep.value for ep in found)})")
    return found[0].load()(Path(site_dir))
