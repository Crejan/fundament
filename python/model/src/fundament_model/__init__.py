"""The site model of fundament: load a site, validate it, query and derive from it.

    site = load_site("sites/<site>", "model/catalogue")
    address(site, "<host>", "<segment>")
    flows_to(site, "<host>")

Nothing here imports Ansible; plugins are thin wrappers over this package.
"""

from importlib.metadata import PackageNotFoundError, version

from .catalogue import load_catalogue
from .entities import Catalogue, Host, Site
from .errors import ModelError
from .loader import load_site
from .policy import Rule, flows_between_segments, flows_to, routed_segments
from .query import (
    Export,
    Mount,
    ScrapeTarget,
    address,
    addresses,
    classes_of,
    containers,
    dhcp_pool,
    endpoints,
    exports_on,
    gateway,
    hosts_with_class,
    names,
    profiles,
    providers,
    scrape_targets,
    segments_with_role,
    services_on,
    shares_for_class,
)
from .resolve import Address, Name

try:
    __version__ = version("fundament-model")
except PackageNotFoundError:  # imported from the source tree before `uv sync` installed it
    __version__ = "0+source"

__all__ = [
    "Address", "Catalogue", "Export", "Host", "ModelError", "Mount", "Name", "Rule",
    "ScrapeTarget", "Site", "address", "addresses", "classes_of", "containers", "dhcp_pool",
    "endpoints", "exports_on", "flows_between_segments", "flows_to", "gateway",
    "hosts_with_class", "load_catalogue", "load_site", "names", "profiles", "providers",
    "routed_segments", "scrape_targets", "segments_with_role", "services_on",
    "shares_for_class",
]
