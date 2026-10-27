"""The site model of fundament: load a site, validate it, query and derive from it.

    site = load_site("sites/<site>")
    address(site, "<host>", "<segment>")
    flows_to(site, "<host>")

Nothing here imports Ansible; plugins are thin wrappers over this package.
"""

from importlib.metadata import PackageNotFoundError, version

from .aerleon import AerleonExport, aerleon_export
from .catalogue import load_catalogue, product_catalogue
from .datasets import (
    backups_on,
    dataset_properties,
    datasets_on,
    export_options,
    pools_on,
    prompt_guests,
    restorable,
    share_protocol,
    shares_on,
    snapshot_policy,
    volumes_on,
)
from .derived import all_flows, rendered_flows
from .edge import cert_probes, certificates, public_records, publications
from .entities import Catalogue, Host, PortRange, Site
from .errors import ModelError
from .guests import (
    cloud_templates,
    cluster_peers,
    connection,
    guest,
    guest_mounts,
    memory_budget,
)
from .hostnet import (
    accept_ra,
    default_route,
    routes,
    unattached,
    uplink,
    wireguard_peers,
)
from .keys import entity_keys, key
from .loader import load_site, load_site_info
from .operations import (
    diag_nouns,
    expected_up,
    install_layout,
    monitored_units,
    observability_contributions,
    presence,
    reboot_tiers,
)
from .people import (
    backend,
    command_accounts,
    grants_on,
    hbac,
    local_users,
    persons,
    realm,
    root_keys,
    watched_groups,
)
from .policy import (
    Nat,
    Rule,
    admin_sources,
    egress,
    flows_between_segments,
    flows_to,
    nat,
    routed_segments,
)
from .query import (
    Export,
    Mount,
    ScrapeTarget,
    active_classes,
    active_types,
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
from .servers import DhcpOptions, dhcp_options, resolvers, search_list, time_servers

try:
    __version__ = version("fundament-model")
except PackageNotFoundError:  # imported from the source tree before `uv sync` installed it
    __version__ = "0+source"

__all__ = [
    "Address", "AerleonExport", "Catalogue", "DhcpOptions", "Export", "Host", "ModelError",
    "Mount", "Name", "Nat", "PortRange", "Rule", "ScrapeTarget", "Site", "accept_ra",
    "active_classes", "active_types", "address", "addresses", "admin_sources", "aerleon_export",
    "all_flows", "backend", "backups_on", "cert_probes", "certificates", "classes_of",
    "cloud_templates", "cluster_peers", "command_accounts", "connection", "containers",
    "dataset_properties", "datasets_on", "default_route", "dhcp_options", "dhcp_pool",
    "diag_nouns", "egress", "endpoints", "entity_keys", "expected_up", "export_options",
    "exports_on", "flows_between_segments", "flows_to", "gateway", "grants_on", "guest",
    "guest_mounts", "hbac", "hosts_with_class", "install_layout", "key", "load_catalogue",
    "load_site", "load_site_info", "local_users", "memory_budget", "monitored_units", "names",
    "nat", "observability_contributions", "persons", "pools_on", "presence",
    "product_catalogue", "profiles", "prompt_guests", "providers", "public_records",
    "publications", "realm", "reboot_tiers", "rendered_flows", "resolvers", "restorable",
    "root_keys",
    "routed_segments", "routes", "scrape_targets", "search_list", "segments_with_role",
    "services_on", "share_protocol", "shares_for_class", "shares_on", "snapshot_policy",
    "time_servers", "unattached", "uplink", "volumes_on", "watched_groups", "wireguard_peers",
]
