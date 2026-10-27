"""The site as the store sees it, reached through one entry point the model registers.

This package never imports the model: `fundament.secrets.site` names a callable
`load(site_dir) -> SiteView`, registered by fundament-model.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import entry_points
from pathlib import Path

from .errors import SettingsError
from .routes import StoreConfig
from .slots import DerivedSlot

GROUP = "fundament.secrets.site"


@dataclass(frozen=True)
class SiteView:
    name: str
    site_dir: Path
    config: StoreConfig | None
    # namespace -> entity names; None: the model does not model the namespace yet.
    entities: Mapping[str, frozenset[str] | None] = field(default_factory=dict)
    slots: tuple[DerivedSlot, ...] = ()
    # pointer ref -> the owning ref it shares.
    shared: Mapping[str, str] = field(default_factory=dict)


def load_view(site_dir: str | Path) -> SiteView:
    found = list(entry_points(group=GROUP))
    if not found:
        raise SettingsError(f"no site loader registered in {GROUP}; install fundament-model")
    if len(found) > 1:
        raise SettingsError(f"{GROUP}: more than one site loader "
                            f"({', '.join(ep.value for ep in found)})")
    return found[0].load()(Path(site_dir))
