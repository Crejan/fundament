"""The site as the secret store sees it: the model's registration in `fundament.secrets.site`.

The store never imports the model; it calls `load` through the entry point. The slots,
entity names and pointers derive in `secret_slots`.
"""

from __future__ import annotations

from pathlib import Path

from fundament_secrets.site import SiteView

from .entities import Site
from .errors import ModelError
from .loader import load_site
from .secret_slots import derive, entities


def view(site: Site, site_dir: Path) -> SiteView:
    slots, shared, problems = derive(site)
    if problems:
        raise ModelError(problems)
    return SiteView(name=site.info.name, site_dir=site_dir, config=site.info.secrets,
                    base_domain=site.info.base_domain, entities=entities(site),
                    slots=tuple(slots), shared=shared)


def load(site_dir: Path) -> SiteView:
    site_dir = Path(site_dir)
    return view(load_site(site_dir), site_dir)
