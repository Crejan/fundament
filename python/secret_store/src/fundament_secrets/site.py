"""The site as the store sees it, reached through one entry point the model registers.

This package never imports the model: `fundament.secrets.site` names a callable
`load(site_dir) -> SiteView`, registered by fundament-model.
"""

from __future__ import annotations

import argparse
import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path

from .errors import SettingsError
from .refs import PARTS
from .routes import StoreConfig
from .slots import DerivedSlot

GROUP = "fundament.secrets.site"
# The file at a site directory's root; what tells a directory from its parents.
SITE_FILE = "site.yml"
# Where a site's public halves lie, under its directory.
PUBLIC = "public"


def site_directory(argument: str | os.PathLike | None, cwd: str | os.PathLike | None = None,
                   *, part: bool = False) -> Path:
    """The site directory a fundament command works on (fix-7): `argument` resolved against
    the working directory, absolute and lexically normalised; without one, the nearest
    directory at or above the working directory that holds `site.yml`. Every rule a command
    has for the path (the boundary's real-path rule, the characters ssh cannot carry) runs on
    the result, so a relative spelling and an omitted site behave as the absolute path would.

    The path of a part of a site (`split_part`) is given back only to a command that says it
    takes one, with `part`. Any other is refused here, with the site's path to use: a part
    has no persons, CA, clients, controller or handbook of its own."""
    here = Path(os.path.abspath(os.getcwd() if cwd is None else cwd))
    if argument is not None:
        path = Path(os.path.normpath(here / os.fspath(argument)))
        # a link to a part's path names the part too
        for named in () if part else (path, path.resolve()):
            site_dir, name = split_part(named)
            if name is not None:
                raise SettingsError(f"{path} is part {name} of a site, and this command "
                                    f"takes the site: {site_dir}")
        return path
    for candidate in (here, *here.parents):
        if (candidate / SITE_FILE).is_file():
            return candidate
    raise SettingsError(f"no {SITE_FILE} at or above {here}; name the site directory")


def add_site_option(parser: argparse.ArgumentParser, *verbs: argparse.ArgumentParser,
                    part: bool = False) -> None:
    """`--site DIR` on `parser` and on each of its sub-verb parsers `verbs`, so it is taken
    before or after the verb. Read it as `args.site` and give it to `site_directory`; a
    sub-verb's copy has no default, so it never overrides one given before the verb."""
    where = "the site directory, or <site dir>/<part>" if part else "the site directory"
    help_text = f"{where} (default: the nearest site.yml at or above the working directory)"
    parser.add_argument("--site", metavar="DIR", default=None, help=help_text)
    for verb in verbs:
        verb.add_argument("--site", metavar="DIR", default=argparse.SUPPRESS, help=help_text)


def split_part(path: str | os.PathLike) -> tuple[Path, str | None]:
    """A site directory, or `<site directory>/<part>`: the directory and the part's name,
    None for a site. A path that is a directory is a site; else its last component names
    `parts/<part>.yml` of the directory above. Every command that takes a site takes a part
    of one this way."""
    path = Path(path)
    if not path.is_dir() and (path.parent / PARTS / f"{path.name}.yml").is_file():
        return path.parent, path.name
    return path, None


def parts_of(site_dir: str | os.PathLike) -> list[str]:
    """The parts of the site at `site_dir`, by the names of their files."""
    return sorted(path.stem for path in (Path(site_dir) / PARTS).glob("*.yml"))


def public_rel(part: str | None = None) -> str:
    """Where a load's public halves lie, relative to the site's directory: a part's under a
    directory of its own, since a twin carries its original's name and a key of its own."""
    return PUBLIC if part is None else f"{PUBLIC}/{PARTS}/{part}"


def public_dir(path: str | os.PathLike) -> Path:
    """The directory of the public halves of the load at `path`, a site's directory or a
    part's path in it."""
    site_dir, part = split_part(path)
    return site_dir / public_rel(part)


def site_key(name: str, base_domain: str, part: str | None = None) -> str:
    """What a site goes by on a controller: its store, its converge settings, its run state. A
    path component, made here alone and never taken apart. A site name holds no dot, so two
    different pairs never make one key: sites of one name meet only under one base domain.
    A part's key is its site's with the part's name behind a `+`, which no name and no domain
    holds, so no site's key is a part's: its converge settings and run state go by it, and
    its slots lie in its site's store."""
    key = f"{name}.{base_domain}"
    return key if part is None else f"{key}+{part}"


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
    # A part's view: its name; `name`, `site_dir` and the store are its site's. None: a site.
    part: str | None = None

    @property
    def key(self) -> str:
        """The store's key, the site's also for a part: its slots lie in its site's store."""
        return site_key(self.name, self.base_domain)

    @property
    def store_key(self) -> str:
        return self.key

    @property
    def public(self) -> Path:
        """Where the view's public halves lie in the site's directory."""
        return self.site_dir / public_rel(self.part)


def load_view(site_dir: str | Path) -> SiteView:
    found = list(entry_points(group=GROUP))
    if not found:
        raise SettingsError(f"no site loader registered in {GROUP}; install fundament-model")
    if len(found) > 1:
        raise SettingsError(f"{GROUP}: more than one site loader "
                            f"({', '.join(ep.value for ep in found)})")
    return found[0].load()(Path(site_dir))
