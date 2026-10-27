"""The site as the secret store sees it: the model's registration in `fundament.secrets.site`.

The store never imports the model; it calls this through the entry point. Revision 3 adds
the slots on catalogue entries, the derived refs, the entity names and the pointers; until
then the view has no slots and every namespace is "not modelled yet".
"""

from __future__ import annotations

from pathlib import Path

from fundament_secrets.refs import NAMESPACES
from fundament_secrets.site import SiteView

from .loader import load_site_info


def load(site_dir: Path) -> SiteView:
    site_dir = Path(site_dir)
    info = load_site_info(site_dir)
    return SiteView(name=info.name, site_dir=site_dir, config=info.secrets,
                    entities={ns: None for ns in NAMESPACES}, slots=(), shared={})
