"""The site as the secret store sees it: the model's registration in `fundament.secrets.site`.

The store never imports the model; it calls `load` through the entry point. The slots,
entity names and pointers derive in `secret_slots`.
"""

from __future__ import annotations

from pathlib import Path

from fundament_secrets.errors import SiteLoadError
from fundament_secrets.site import SiteView

from .entities import Site
from .errors import ModelError
from .loader import load_site
from .part import split_path
from .secret_slots import derive, entities


def view(site: Site, site_dir: Path) -> SiteView:
    """The store's view of a load at `site_dir`, a site's directory or a part's path in it.
    A part's refs stay bare: the view names the part, and the store keeps them behind its
    prefix in the site's store."""
    slots, shared, problems = derive(site)
    if problems:
        raise ModelError(problems)
    part = site.info.name if site.info.part_of is not None else None
    return SiteView(name=site.info.part_of or site.info.name,
                    site_dir=split_path(site_dir)[0] if part else site_dir,
                    config=site.info.secrets, base_domain=site.info.base_domain,
                    entities=entities(site), slots=tuple(slots), shared=shared, part=part)


def load(site_dir: Path) -> SiteView:
    site_dir = Path(site_dir)
    try:
        return view(load_site(site_dir), site_dir)
    except ModelError as exc:
        raise SiteLoadError(f"{site_dir} does not load:\n  " + "\n  ".join(exc.problems)) from None
