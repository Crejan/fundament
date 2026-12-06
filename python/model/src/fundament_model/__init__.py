"""The site model of fundament: load a site, validate it, query and derive from it.

    site = load_site("sites/<site>")
    address(site, "<host>", "<segment>")
    flows_to(site, "<host>")

Nothing here imports Ansible; plugins are thin wrappers over this package.
"""

from importlib.metadata import PackageNotFoundError, version

from .aerleon import AerleonExport, aerleon_export
from .approvals import (
    agent_services,
    approval_directory,
    approval_hosts,
    approval_principals,
    approval_signers,
    approval_view,
)
from .catalogue import load_catalogue, product_catalogue
from .cloud import (
    NodeTunnel,
    cloud_templates,
    node_tunnel,
    provider_credential,
    provider_ingress,
    provision_inputs,
)
from .controller_reads import controller_refs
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
    zfs_dataset,
)
from .derived import all_flows, rendered_flows
from .edge import (
    cert_probes,
    certificates,
    public_dns_inputs,
    public_records,
    publications,
    web_deploy_inputs,
)
from .entities import Catalogue, Host, OsDefinition, OsFamily, PortRange, Site
from .entitlements import entitlement_effects, entitlement_holders, entitlements, group_limits
from .errors import ModelError
from .guests import (
    cluster_peers,
    connection,
    guest,
    guest_mounts,
    image_of,
    memory_budget,
)
from .hostnet import (
    accept_ra,
    address_source,
    default_route,
    roaming_uplink,
    routes,
    unattached,
    uplink,
    wireguard_peers,
)
from .idp import (
    Client,
    Federation,
    Issuer,
    idp_clients,
    idp_federation,
    idp_issuer,
    idp_noninteractive,
    idp_recovery_group,
)
from .inventory import Finding, Hub, Inventory, hubs_of, inventory, unreachable_targets
from .keys import entity_keys, key
from .loader import load_site, load_site_info, site_roles_root
from .operations import (
    diag_nouns,
    expected_up,
    install_layout,
    monitored_units,
    observability_contributions,
    presence,
    reboot_tiers,
    tier_of,
)
from .part import split_path
from .people import (
    LocalUser,
    PersonProfile,
    ProjectedPerson,
    active_deliveries,
    backend,
    command_accounts,
    estate_persons,
    grants_on,
    hbac,
    infopipe_readers,
    known_by,
    local_users,
    person_profile,
    persons,
    pubkey_only,
    realm,
    realm_ca,
    realm_member,
    root_keys,
    vpn_identities,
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
from .profile_table import (
    Param,
    RoleEntry,
    params_for,
    params_redundant,
    profiles,
    role_list,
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
    home_mounts,
    hosts_with_class,
    names,
    os_like,
    os_of,
    place_seats,
    providers,
    resolver_choice,
    resolver_owner,
    scrape_targets,
    seat_manager_seats,
    segments_with_role,
    services_on,
    shares_for_class,
)
from .resolve import Address, Name
from .secret_slots import HostKey, awaited_slots, converge_waves, host_keys, host_slots, run_slots
from .servers import DhcpOptions, dhcp_options, resolvers, search_list, time_servers
from .site_roles import site_role_problems
from .vpn import vpn_identity

try:
    __version__ = version("fundament-model")
except PackageNotFoundError:  # imported from the source tree before `uv sync` installed it
    __version__ = "0+source"

__all__ = [
    "Address", "AerleonExport", "Catalogue", "Client", "DhcpOptions", "Export", "Federation",
    "Finding", "Host", "HostKey", "Hub", "Inventory", "Issuer", "LocalUser", "ModelError", "Mount",
    "Name", "Nat", "NodeTunnel", "OsDefinition", "OsFamily", "Param", "PersonProfile",
    "PortRange", "ProjectedPerson",
    "RoleEntry", "Rule", "ScrapeTarget", "Site", "accept_ra", "address_source", "active_classes",
    "active_deliveries", "active_types", "address", "addresses", "admin_sources", "aerleon_export",
    "agent_services", "all_flows", "approval_directory", "approval_hosts",
    "approval_principals", "approval_signers", "approval_view", "backend", "backups_on",
    "cert_probes", "certificates", "classes_of",
    "cloud_templates", "cluster_peers", "command_accounts", "connection", "containers",
    "controller_refs",
    "dataset_properties", "datasets_on", "default_route", "dhcp_options", "dhcp_pool",
    "diag_nouns", "egress", "endpoints", "entitlement_effects", "entitlement_holders",
    "entitlements", "entity_keys", "estate_persons", "expected_up",
    "export_options", "exports_on", "flows_between_segments", "flows_to", "gateway", "grants_on",
    "group_limits",
    "guest", "guest_mounts", "hbac", "home_mounts", "host_keys", "host_slots",
    "hosts_with_class", "hubs_of", "image_of", "os_like", "os_of",
    "idp_clients", "idp_federation", "idp_issuer", "idp_noninteractive", "idp_recovery_group",
    "infopipe_readers", "install_layout",
    "inventory", "key", "known_by", "load_catalogue", "load_site", "load_site_info", "local_users",
    "memory_budget", "monitored_units", "names", "nat", "node_tunnel",
    "observability_contributions", "params_for", "params_redundant",
    "person_profile", "persons",
    "pools_on", "presence", "product_catalogue", "profiles", "prompt_guests", "provider_credential",
    "provider_ingress", "provision_inputs", "public_dns_inputs", "web_deploy_inputs",
    "providers", "public_records", "publications", "pubkey_only", "realm", "realm_ca",
    "realm_member", "reboot_tiers",
    "rendered_flows", "resolver_choice", "resolver_owner", "resolvers", "restorable",
    "roaming_uplink", "role_list", "root_keys", "routed_segments",
    "awaited_slots", "converge_waves",
    "routes", "run_slots", "scrape_targets", "place_seats", "seat_manager_seats",
    "search_list", "segments_with_role", "services_on",
    "share_protocol", "shares_for_class", "shares_on", "site_role_problems", "site_roles_root",
    "snapshot_policy", "split_path",
    "tier_of",
    "time_servers", "unattached", "unreachable_targets", "uplink", "volumes_on", "vpn_identities",
    "vpn_identity",
    "watched_groups", "wireguard_peers", "zfs_dataset",
]
