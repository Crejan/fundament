"""The profile table per host: its profiles, its ordered role list, each role option's value
and the level it came from (`profile-table.md` 3.1-3.3).

The table is catalogue data (`profiles.yml`, product and site layers, validated at load).
A host's roles follow from its classes and hardware row alone: profiles of its classes,
rows whose predicate holds, sorted by phase then table position, each role once. Its
values resolve top-down: host (per-host options only), hardware row, the row's CPU, site
class, product class, role default.
"""

from __future__ import annotations

import ipaddress
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from . import bindings

# ROLE and ANSIBLE_TAGS are the runner's too: a role it resolves, a --tags it passes.
from ._check import ANSIBLE_TAGS, ROLE, Check, ref_entity  # noqa: F401
from .catalogue import row_key
from .datasets import (
    backups_on,
    cold_restores_on,
    runs_sanoid,
    scratch_datasets_on,
    scratch_shares_on,
    shares_on,
    volumes_on,
)
from .dns_zone import forwards as zone_forwards
from .domain import DERIVED_INPUTS
from .edge import certificates
from .entities import Cpu, HardwareProfile, ProfileRow, Site
from .entitlements import group_limits
from .errors import ModelError
from .guests import CONTAINER_MANAGERS, cluster_of, reach_hop
from .homes import homes_on_pools, served_homes
from .idp import idp_service
from .machine import isolated_flavour
from .memo import per_site
from .netboot import bmc_redfish, provided
from .operations import INSTALLED_KINDS, diag_nouns, install_layout
from .opnsense import served_segments, written_areas
from .params import check_value, lookup_problem
from .people import (
    backend,
    converged,
    directory_services,
    hosted_client,
    local_users,
    realm_member,
)
from .policy import flows_to
from .query import (
    CLOUD_HUB,
    classes_of,
    endpoints,
    expand_classes,
    home_mounts,
    os_like,
    os_of,
    providers,
    require_host,
    ssh_service,
)
from .resolve import host_addresses, site_addresses
from .secret_slots import derive_all, host_slots, parse_ref
from .split_dns import split_dns

LEVELS = ("binding", "host", "hardware", "cpu", "part-class", "site-class", "product-class",
          "derived", "default")
# No bound string spans a line of a configuration file (design note base-roles 1.1). A PEM
# certificate does, and only it: each line a marker or base64 carries no directive, and its
# roles write it whole, as a file or an API field.
_PLAIN = re.compile(r"[^\x00-\x1f\x7f]*")
_PEM = re.compile(r"(?:-----BEGIN CERTIFICATE-----\n(?:[A-Za-z0-9+/=]+\n)+"
                  r"-----END CERTIFICATE-----\n)+")


@dataclass(frozen=True)
class RoleEntry:
    role: str
    phase: str
    tags: tuple[str, ...]


@dataclass(frozen=True)
class Param:
    value: Any
    level: str  # one of LEVELS


def _hardware(site: Site, host: str) -> HardwareProfile | None:
    return site.catalogue.hardware.get(site.hosts[host].hardware or "")


def _cpu(site: Site, host: str) -> Cpu | None:
    hw = _hardware(site, host)
    return site.catalogue.cpus.get(hw.cpu or "") if hw else None


def realm_ca_consumer(site: Site, host: str) -> bool:
    """A directory site's host outside the realm that provides a service whose type reads
    the realm CA (certificates 3.5): ca_trust gives it the CA. Whether the CA file exists
    is the binding's to refuse."""
    cat = site.catalogue
    return backend(site) == "directory" and not realm_member(site, host) and any(
        host in providers(site, s.name) and s.type in cat.service_types
        and cat.service_types[s.type].realm_ca is not None for s in site.services.values())


def kernel_audit(site: Site, host: str) -> bool:
    """The host owns its kernel's audit subsystem: an installed kind, never a container or
    an appliance (baseline 3.8)."""
    return require_host(site, host).kind in INSTALLED_KINDS


def _carries_guests(site: Site, host: str) -> bool:
    return any(spec.guests for cls in classes_of(site, host)
               if (spec := site.catalogue.classes.get(cls)) is not None)


def sshd_policy(site: Site, host: str) -> bool:
    """The product owns the host's sshd: never an appliance's or a device's, nor a
    hypervisor's, whose cluster tooling depends on its own."""
    return require_host(site, host).kind not in ("appliance", "device") \
        and not _carries_guests(site, host)


def host_firewall(site: Site, host: str) -> bool:
    """The host sets its own ufw firewall: installed, on the apt family, carrying no guests
    (a Proxmox node's is written by fundament.virt.proxmox_firewall, ufw's forward policy
    would cut its guests), no tunnel hub, whose raw iptables rules ufw would flush. A
    container's is set from its node."""
    return kernel_audit(site, host) and not _carries_guests(site, host) \
        and os_like(site, host) in ("debian", "ubuntu") \
        and CLOUD_HUB not in classes_of(site, host)


def _covers(rule: Any, port: int) -> bool:
    return rule.proto in ("tcp", "any") and (
        rule.ports is None or rule.ports.first <= port <= rule.ports.last)


def ssh_beyond_segment(site: Site, host: str) -> bool:
    """The host's sshd is reached from beyond its own segments: an allow rule to its ssh
    service's port (by the service, or a segment or interface target covering the port)
    from a source prefix inside no prefix of a segment it holds an attachment on, in the
    same family (decision 22 (8)). The controller's reach counts as beyond."""
    svc = ssh_service(site, host)
    if svc is None:
        return False
    port = next(e.ports.first for e in endpoints(site, svc) if e.name == "ssh")
    own = []
    for rec in host_addresses(site_addresses(site), host):
        seg = site.segments[rec.segment]
        own += [p for p in (seg.prefix, seg.prefix6) if p is not None]
    for rule in flows_to(site, host):
        if rule.action != "allow":
            continue
        if not (rule.service == svc or (rule.service is None and _covers(rule, port))):
            continue
        for source in rule.sources:
            net = ipaddress.ip_network(source)
            if not any(net.version == p.version and net.subnet_of(p) for p in own):
                return True
    return False


def directory_provider(site: Site, host: str) -> bool:
    """The host provides the site's directory (identity collection)."""
    return any(host in providers(site, s) for s in directory_services(site))


def idp_provider(site: Site, host: str) -> bool:
    """The host provides the site's IdP (identity collection)."""
    svc = idp_service(site)
    return svc is not None and host in providers(site, svc.name)
def network_homes(site: Site, host: str) -> bool:
    """A converged host mounting /home, or a path below it, from a share another host
    serves; a home served from the host's own disk is local already."""
    shares = site.storage.shares
    return converged(site, host) and any(
        site.services[shares[m.share].service].provider_host != host
        for m in home_mounts(site, host))


def _provides_type(site: Site, host: str, kind: str) -> bool:
    return any(s.type == kind and host in providers(site, s.name)
               for s in site.services.values())


@dataclass(frozen=True)
class Predicate:
    """A fact a profile row's `when` names: what it is true for, and its test."""
    description: str
    holds: Callable[[Site, str], bool]

    def __call__(self, site: Site, host: str) -> bool:
        return self.holds(site, host)


def _provider_of(kind: str) -> Predicate:
    return Predicate(f"The host provides a service of type `{kind}`.",
                     lambda site, host: _provides_type(site, host, kind))


def _observed(kind: str) -> Predicate:
    return Predicate(f"The host provides a service of type `{kind}`.",
                     lambda site, host: bindings.provides(site, host, kind))


# The facts a profile row's `when` may name: the one vocabulary, the load check reads it.
PREDICATES: dict[str, Predicate] = {
    "hardware_gpu": Predicate(
        "The host's hardware row names a GPU.",
        lambda site, host: bool((hw := _hardware(site, host)) and hw.gpu)),
    "hardware_module": Predicate(
        "The host's hardware row lists out-of-tree kernel modules.",
        lambda site, host: bool((hw := _hardware(site, host)) and hw.modules)),
    "hardware_psu_sensors": Predicate(
        "The host's hardware row has a BMC with its PSU sensors switched on.",
        lambda site, host: bool((hw := _hardware(site, host)) and hw.bmc
                                and hw.bmc.get("sensors"))),
    "backups": Predicate(
        "A backup entry of backups.yml runs on the host, or the host states a ZFS tree "
        "snapshotted whole (`snapshot_root`).",
        lambda site, host: bool(backups_on(site, host) or runs_sanoid(site, host))),
    "cold_restore": Predicate(
        "A backup entry of backups.yml names the host in its `cold_restore`: the host proves "
        "that entry's restic repository from the store's secrets alone.",
        lambda site, host: bool(cold_restores_on(site, host))),
    # fundament.storage
    "zfs_pools": Predicate(
        "The host keeps a ZFS pool the role manages: a file-keyed one, or one it may create.",
        lambda site, host: bool(bindings.managed_pools(site, host))),
    "nfs_server": Predicate(
        "The host serves an NFS share.",
        lambda site, host: bool(shares_on(site, host, "nfs"))),
    "nfs_client": Predicate(
        "A class of the host mounts an NFS share another host serves.",
        lambda site, host: bool(bindings.nfs_mounts(site, host))),
    "nfs_scratch": Predicate(
        "The host's pools hold a scratch dataset, or it serves the NFS share of one.",
        lambda site, host: bool(scratch_datasets_on(site, host)
                                or scratch_shares_on(site, host))),
    "homes": Predicate(
        "The host's pools hold the dataset of a home, or it serves the share of their parent.",
        lambda site, host: bool(homes_on_pools(site, host) or served_homes(site, host))),
    "network_homes": Predicate(
        "A managed host that mounts /home, or a path below it, from a share another host "
        "serves.", network_homes),
    "nfs_tls": Predicate(
        "The host serves or mounts an NFS share that asks for TLS (xprtsec).",
        lambda site, host: any(bindings.tls_shares(site, host))),
    "site_ca": Predicate(
        "The load has a site CA: a site's does, a part's has none.",
        lambda site, host: site.part is None),
    "host_tls": Predicate(
        "A managed host with a TLS certificate from the site's authority: of class tls-host, "
        "an end of an xprtsec share, or a provider of an approval service.", bindings.host_tls),
    "ca_provider": _provider_of("ca"),
    "approval_broker_provider": _provider_of("approval-broker"),
    "player_provider": _provider_of("player"),
    "porter_provider": _provider_of("porter"),
    "group_limits": Predicate(
        "An entitlement in force on the host brings resource limits to a group.",
        lambda site, host: bool(group_limits(site, host))),
    "diag": Predicate(
        "An observability contribution that applies to the host names diag verbs.",
        lambda site, host: bool(diag_nouns(site, host))),
    "realm_member": Predicate(
        "A host of a directory site with a class that carries the directory client; never a "
        "parked host, nor one of a class with `directory_client: none`.", realm_member),
    "realm_ca_consumer": Predicate(
        "A directory site's host outside the realm that provides a service whose type reads "
        "the realm CA.", realm_ca_consumer),
    "encrypted_layout": Predicate(
        "A host installed onto its own disk whose class asks for an encrypted layout.",
        lambda site, host: install_layout(site, host) == "encrypted"),
    "kernel_audit": Predicate(
        "The host owns its kernel's audit subsystem: a machine, VM or cloud VM, never a "
        "container, appliance or device.", kernel_audit),
    "ssh_beyond_segment": Predicate(
        "An allow flow reaches the host's sshd from a source outside every segment the host "
        "is attached to; the controller counts as outside.", ssh_beyond_segment),
    # fundament.linux
    "sshd_policy": Predicate(
        "The product owns the host's sshd: no appliance or device, and no host that carries "
        "guests.", sshd_policy),
    # ws-8ug: without the half the binding would refuse the host, and the half is first made
    # by that host's converge.
    "host_key_half": Predicate(
        "A managed host whose SSH host key's public half the site holds.",
        lambda site, host: host in site.host_key_public),
    "local_accounts": Predicate(
        "A managed host of a site without a directory: it renders its accounts itself.",
        lambda site, host: backend(site) == "local" and converged(site, host)),
    "ldap_client": Predicate(
        "A managed host of a site whose people live in a hosted LDAP directory; none of a "
        "class with `directory_client: none`.", hosted_client),
    "host_firewall": Predicate(
        "An installed Debian or Ubuntu host that carries no guests and is no cloud-hub: it "
        "sets its own ufw firewall. A Proxmox node's is fundament.virt.proxmox_firewall's.",
        host_firewall),
    "host_jobs": Predicate(
        "A job of jobs.yml runs on the host.",
        lambda site, host: any(j.host == host for j in site.jobs.values())),
    "cloud_hub": Predicate(
        "The host has the class cloud-hub: a rented host that terminates the node tunnel.",
        lambda site, host: CLOUD_HUB in classes_of(site, host)),
    # fundament.virt
    "guest_containers": Predicate(
        "The node carries containers.",
        lambda site, host: bool(bindings.guests_on(site, host, "container"))),
    "encrypted_volumes": Predicate(
        "The host holds a LUKS volume of storage.yml, whose directories its guests receive.",
        lambda site, host: bool(volumes_on(site, host))),
    "guest_vms": Predicate(
        "The node carries VMs.",
        lambda site, host: bool(bindings.guests_on(site, host, "vm"))),
    "cluster_member": Predicate(
        "The host is a member of a cluster of virt.yml.",
        lambda site, host: cluster_of(site, host) is not None),
    "qnetd_provider": _provider_of("qnetd"),
    "guest_backup_jobs": Predicate(
        "The node holds guest backup jobs of virt.yml.",
        lambda site, host: any(j.host == host for j in site.virt.guest_backups.values())),
    "dns_zone_provider": _provider_of("dns-zone"),
    "dns_resolver": Predicate(
        "A managed host, no appliance, that provides a service of the product's type `dns`: "
        "Unbound is installed by `unbound_resolver`. A service of a site's own type flagged "
        "`resolver` is the site role's, and gets no Unbound.",
        lambda site, host: converged(site, host) and site.hosts[host].kind != "appliance"
        and _provides_type(site, host, "dns")),
    "zone_resolver": Predicate(
        "A managed host, no appliance, that forwards DNS zones to their servers: it provides "
        "a `dns` service of the product on a site with zones. A site's own resolver gets the "
        "forwards from the `site_zone_forwards` binding.",
        lambda site, host: converged(site, host) and site.hosts[host].kind != "appliance"
        and _provides_type(site, host, "dns") and bool(zone_forwards(site, host))),
    "split_dns": Predicate(
        "A managed cloud VM that provides a Linux resolver of the site or is handed one, and is "
        "no image builder of an estate: `split_dns` routes the site's private names to it.",
        lambda site, host: converged(site, host) and split_dns(site, host) is not None),
    "mesh_peer": Predicate(
        "The host provides a service of type `mesh-peer` whose provider names a driver.",
        lambda site, host: any(
            s.type == "mesh-peer" and host in providers(site, s.name)
            and site.info.providers.get(s.params.get("provider", ""), {}).get("driver")
            for s in site.services.values())),
    # identity
    "directory_provider": Predicate(
        "The host provides the site's directory.", directory_provider),
    "idp_provider": Predicate(
        "The host provides the site's identity provider.", idp_provider),
    # fundament.edge
    "reverse_proxy": _provider_of("reverse-proxy"),
    "acme_issuer": _provider_of("acme-issuer"),
    "acme_issuer_node": Predicate(
        "The node carries an ACME issuer container.",
        lambda site, host: bool(bindings.issuer_guests(site, host))),
    "acme_share_consumer": Predicate(
        "The host receives an ACME certificate by share delivery.",
        lambda site, host: any(c.host == host and c.delivery == "share"
                               for c in certificates(site))),
    "cert_receiver": Predicate(
        "The host's certificate is pushed by the issuer or signed by the site CA, and a type "
        "it provides says where its server reads it.",
        lambda site, host: bindings.received_certificate(site, host) is not None),
    "static_site": Predicate(
        "The host provides a service of type `static-site` that serves a site itself.",
        lambda site, host: any(host in providers(site, s.name) and bindings.local_sites(s)
                               for s in site.services.values() if s.type == "static-site")),
    # fundament.enroll
    "bmc_redfish": Predicate(
        "The host's BMC speaks Redfish and has an address.", bmc_redfish),
    "pxe_provider": Predicate(
        "The host provides a service of type `pxe`.",
        lambda site, host: bool(provided(site, host, "pxe"))),
    "remote_console_provider": Predicate(
        "The host provides a service of type `remote-console`.",
        lambda site, host: bool(provided(site, host, "remote-console"))),
    "zulip_provider": _provider_of("zulip"),
    # fundament.cloud
    "cloud_booking_provider": _provider_of("cloud-booking"),
    "node_anchor": Predicate(
        "The host provides an estate's `node-anchor` service, where its booking peers land.",
        lambda site, host: bindings.anchor_estate(site, host) is not None),
    # fundament.workstation
    "seat_manager_provider": _provider_of("seat-manager"),
    "place_provider": _provider_of("place"),
    # fundament.linux.boot and fundament.workstation
    "own_kernel": Predicate(
        "The host owns its kernel: a machine, VM or cloud VM.", kernel_audit),
    "stock_kernel": Predicate(
        "The host's kernel flavour isolates no CPUs: not the realtime flavour.",
        lambda site, host: not isolated_flavour(site, host)),
    "hardware_nvidia": Predicate(
        "The host's hardware row names an NVIDIA GPU.",
        lambda site, host: bool((hw := _hardware(site, host)) and hw.gpu
                                and hw.gpu.get("vendor") == "nvidia")),
    # network collection
    "machine": Predicate(
        "The host is of kind machine.",
        lambda site, host: site.hosts[host].kind == "machine"),
    "cloud_vm": Predicate(
        "The host is of kind cloud_vm: a rented VM whose image and network are the provider's.",
        lambda site, host: site.hosts[host].kind == "cloud_vm"),
    "network_managed": Predicate(
        "The model owns the host's network configuration; a cold spare keeps its installer's, "
        "a cloud VM the provider's.",
        lambda site, host: site.hosts[host].network_managed),
    "ikev2_responder": Predicate(
        "The host is a Linux host that terminates IKEv2 for a vpn segment that takes "
        "certificates: it provides an `ikev2` service and gateways the segment on an `ipsec` "
        "interface.", bindings.ikev2_responder),
    "wireguard_interfaces": Predicate(
        "The host has a wireguard interface: the role renders each from the model.",
        lambda site, host: any(i.type == "wireguard" for i in site.hosts[host].interfaces or ())),
    "roaming_uplink": Predicate(
        "The host's file states a roaming_uplink: a travelling node takes whatever egress "
        "uplink appears.",
        lambda site, host: site.hosts[host].roaming_uplink is not None),
    "router_vm": Predicate(
        "The host has a placement: the appliance runs as a VM on a node.",
        lambda site, host: site.hosts[host].placement is not None),
    "captive_portal": Predicate(
        "A segment the appliance gateways has a portal with single sign-on.",
        lambda site, host: any((site.segments[seg].portal or {}).get("sso")
                               for seg in served_segments(site, host))),
    # fundament.observability
    "metrics_server": _observed("prometheus"),
    "alerting": _observed("alerting"),
    "dashboards": _observed("dashboards"),
    "log_store": _observed("log-store"),
    "log_sink": _observed("syslog"),
    "pull_source": Predicate(
        "The host carries a read-only pull account: `log-pull` as a `log-source` provider, "
        "`inventory-pull` as a host whose package inventory the scanner pulls.",
        lambda site, host: bool(bindings.pull_accounts(site, host))),
    "inventory_source": Predicate(
        "The scanner beside the metrics server pulls the host's package inventory: a managed "
        "host with an `ssh` endpoint at a site with a `prometheus` provider.",
        lambda site, host: host in bindings.inventory_hosts(site)),
    "node_exporter": _observed("node-exporter"),
    "gpu_exporter": _observed("gpu-exporter"),
    "topology_exporter": _observed("topology-exporter"),
    "ups": _observed("ups"),
    "log_puller": Predicate(
        "The host provides the `syslog` sink and some host provides a `log-source` service.",
        lambda site, host: bool(bindings.provides(site, host, "syslog")
                                and bindings.providers_of(site, "log-source"))),
    "log_shipper": Predicate(
        "The host provides the `syslog` sink and some host provides a `log-store` service.",
        lambda site, host: bool(bindings.provides(site, host, "syslog")
                                and bindings.providers_of(site, "log-store"))),
    "log_forwarder": Predicate(
        "A `syslog` sink exists, receives by push, and is another host.",
        bindings.log_forwarder),
    "physical_disks": Predicate(
        "The host is of kind machine: its disks are its own to watch.",
        lambda site, host: site.hosts[host].kind == "machine"),
    "diag_host": Predicate(
        "The host provides a service with an `ssh` endpoint.",
        lambda site, host: ssh_service(site, host) is not None),
}


def profiles(site: Site, host: str) -> tuple[str, ...]:
    """The profiles of every class the host has, implied ones included, in table order: a
    class's list, and from its family mapping the family's key, else its `like`'s."""
    cat = site.catalogue
    definition, like = os_of(site, host), os_like(site, host)
    family = definition.family if definition else None
    names: set[str] = set()
    for cls in classes_of(site, host):
        spec = cat.classes.get(cls)
        if spec is not None:
            names.update(spec.profiles)
            names.update(spec.os_profiles.get(family, spec.os_profiles.get(like, ())))
    return tuple(p for p in cat.profiles if p in names)


def container_roles(site: Site, host: str) -> tuple[str, ...]:
    """The roles creating containers that the host's profiles list, whether or not a row
    holds now (no `when`, no parking): the manager a container's image has to fit."""
    listed = {r.role for p in profiles(site, host) for r in site.catalogue.profiles[p]}
    return tuple(role for role in CONTAINER_MANAGERS if role in listed)


def runs_row(site: Site, host: str, role: str) -> bool:
    """Whether a row of the role holds on the host, read from its rows alone: an entitlement's
    anchor, which the group_limits predicate reads, so never through `role_list`."""
    if site.hosts[host].parked:
        return False
    return any(r.role == role and not r.action and (r.when is None
                                                    or PREDICATES[r.when](site, host))
               for p in profiles(site, host) for r in site.catalogue.profiles[p])


@per_site
def _rows(site: Site, host: str) -> list[ProfileRow]:
    cat = site.catalogue
    rows = [r for p in profiles(site, host) for r in cat.profiles[p]
            if r.when is None or PREDICATES[r.when](site, host)]
    return sorted(rows, key=lambda r: row_key(cat, r))


_APPLIANCE_ROLE = "fundament.network.opnsense_converge"
# Options naming the host an appliance role's API calls, with the appliance's API key, are
# delegated to (doc/adr/no-product-role-delegates.md): empty, or a converged host of the site.
_DELEGATES = frozenset({
    f"{_APPLIANCE_ROLE}.opnsense_converge_delegate",
    "fundament.network.opnsense_captive_portal.opnsense_captive_portal_delegate"})


def converge_areas(site: Site, box: str) -> list[str] | None:
    """The areas the appliance's converge role writes (its resolved `opnsense_converge_areas`);
    None where the host does not run that role."""
    if not any(r.role == _APPLIANCE_ROLE for r in role_list(site, box)):
        return None
    found = level_values(site, box)[0].get(f"{_APPLIANCE_ROLE}.opnsense_converge_areas")
    return written_areas(site, list(found.value)) if found is not None and isinstance(
        found.value, list) else []


def role_list(site: Site, host: str) -> tuple[RoleEntry, ...]:
    """The host's roles in converge order: phase, then table position; a role two
    profiles list runs once, at its earliest row (`after` holds by the load check)."""
    require_host(site, host)
    if site.hosts[host].parked:
        return ()
    seen: dict[str, RoleEntry] = {}
    for row in _rows(site, host):
        if not row.action:
            seen.setdefault(row.role, RoleEntry(row.role, row.phase, row.tags))
    return tuple(seen.values())


def input_roles(site: Site, host: str) -> tuple[RoleEntry, ...]:
    """The roles whose inputs the host carries: what it runs, and the action rows, whose
    playbook runs them. Never the converge's list."""
    if site.hosts[host].parked:
        return ()
    actions = {row.role: RoleEntry(row.role, row.phase, row.tags)
               for row in _rows(site, host) if row.action}
    return (*role_list(site, host), *(e for r, e in sorted(actions.items())))


def _same(values: list[Any]) -> bool:
    return all(v == values[0] for v in values[1:])


@per_site
def level_values(site: Site, host: str) -> tuple[dict[str, Param], list[str]]:
    """Every option of every role the host runs that no binding sets, with its value and
    level, and the problems: classes disagreeing with nothing above them. A required option
    no level sets is a `Refusal`, a finding like a binding's: the site loads, the host does
    not converge."""
    cat = site.catalogue
    h = site.hosts[host]
    hw, cpu = _hardware(site, host), _cpu(site, host)
    classes = sorted(expand_classes(cat, h.classes))
    out: dict[str, Param] = {}
    problems: list[str] = []
    c = Check()
    for entry in input_roles(site, host):
        role = cat.roles[entry.role]
        for option, spec in role.params.items():
            if option in role.written:
                continue
            key = f"{role.name}.{option}"
            found: Param | None = None
            if key in h.params:  # A host may set any option of its roles
                found = Param(h.params[key], "host")
            elif hw is not None and key in hw.params:
                found = Param(hw.params[key], "hardware")
            elif cpu is not None and key in cpu.params:
                found = Param(cpu.params[key], "cpu")
            else:
                for level, table in (("part-class", cat.part_class_params),
                                     ("site-class", cat.site_class_params),
                                     ("product-class", cat.class_params)):
                    given = [(cls, table[cls][key]) for cls in classes
                             if key in table.get(cls, {})]
                    if not given:
                        continue
                    if not _same([v for _, v in given]):
                        problems.append(
                            f"host {host}: {key}: {level} values disagree ("
                            + ", ".join(f"{cls} {v!r}" for cls, v in given)
                            + "); set it on the host's hardware row or a class above")
                    found = Param(given[0][1], level)
                    break
            if found is None and key in DERIVED_INPUTS:
                value = DERIVED_INPUTS[key](site, host)
                found = None if value is None else Param(value, "derived")
            if found is None:
                if spec.required:
                    why = f"host {host}: {key} is required and no level sets it"
                    if hint := role.unstated.get(option):
                        why += f": {hint}"
                    out[key] = Param(bindings.Refusal(why), "default")
                    continue
                found = Param(spec.default, "default")
            value = check_value(c, spec, found.value, f"host {host} {key}")
            # The value a host gets, defaults and a record's field defaults filled in: the
            # one point every level passes (decision 46 ruling 3, review L3a).
            if not lookup_problem(c, value, f"host {host} {key} ({found.level})"):
                out[key] = Param(value, found.level)
            if key in _DELEGATES and value and not _delegate_ok(site, value):
                c.add(f"host {host}: {key} ({found.level}) is {value!r}, which names no "
                      "converged host of the site; empty runs the calls on the box")
    return out, problems + c.problems


def _delegate_ok(site: Site, name: Any) -> bool:
    return (isinstance(name, str) and name in site.hosts and not site.hosts[name].parked
            and converged(site, name))


def _control(value: Any) -> str | None:
    """The first string at any depth, keys included, that holds a control character and is
    no PEM certificate."""
    if isinstance(value, str):
        return None if _PLAIN.fullmatch(value) or _PEM.fullmatch(value) else value
    if isinstance(value, dict):
        value = [x for kv in value.items() for x in kv]
    if isinstance(value, list | tuple):
        return next((s for s in map(_control, value) if s is not None), None)
    return None


def _secret_ref(site: Site, host: str, key: str) -> str | None:
    """The ref of the slot `key` in the host's scope: its own, else the one other of that key;
    None when there is none, or several and none is its own. What a carrier holds for the
    play targets behind it (`carried_refs`) is never one: it reaches only their roles."""
    scope = host_slots(site, host) - carried_refs(site, host)
    hits = sorted(r for r in scope if parse_ref(r).key == key)
    own = f"host/{host}/{key}"
    return own if own in hits else hits[0] if len(hits) == 1 else None


def _bound(site: Site, host: str, names: tuple[str, ...], where: str,
           c: Check) -> dict[str, Any] | None:
    """The row's bindings run and merged: a key two of them return is a
    problem, since the option would have two writers; None when one refused the site."""
    out: dict[str, Any] = {}
    owner: dict[str, str] = {}
    for name in names:
        try:
            part = getattr(bindings, f"bind_{name}")(site, host)
        except ModelError as exc:
            c.problems += [f"{where}: {p}" for p in exc.problems]
            return None
        for key in part:
            if key in owner:
                c.add(f"{where}: {key} comes from {owner[key]} and {name}; one key, one "
                      "binding")
                return None
            owner[key] = name
        out.update(part)
    return out


def _secret_value(site: Site, host: str, role: Any, row: ProfileRow, option: str,
                  target: str, c: Check) -> Any:
    """What a site role's `secrets` option takes: a `Lookup` of a slot of the
    host's scope or of a provider's slot, or login -> `Lookup` over the persons the row's
    `site_persons` binding lists; None with a problem."""
    label = f"host {host} {role.name}: {option} takes"
    kind, sep, key = target.partition(":")
    if not sep:
        found = _secret_ref(site, host, target)
        if found is None:
            c.add(f"{label} the secret {target}, which no class of the host or service it "
                  "provides declares as one slot")
            return None
        return bindings.Lookup(found)
    slots, shared, _ = derive_all(site)
    known = {d.ref for d in slots} | set(shared) | set(shared.values())
    if kind == "provider":
        ref = f"site/provider/{key}"
        if ref not in known:
            c.add(f"{label} {target}, which no provider of site.yml derives as a slot")
            return None
        return bindings.Lookup(ref)
    if "site_persons" not in row.bind:
        c.add(f"{label} {target}; its row binds site_persons, which lists the persons it covers")
        return None
    out = {}
    for user in local_users(site, host):
        if user.kind != "person":
            continue
        ref = f"person/{ref_entity(user.name)}/{key}"
        if ref not in known:
            c.add(f"{label} {target}: person {user.name} has no slot {key}")
            return None
        out[user.name] = bindings.Lookup(ref)
    return out


def site_role_refs(site: Site, host: str) -> set[str]:
    """The refs the host's site roles declare beyond its own scope (`provider:`, `persons:`),
    the relation `secret_slots.host_slots` admits them by."""
    cat = site.catalogue
    out: set[str] = set()
    for entry in input_roles(site, host):
        role = cat.roles[entry.role]
        if not role.site:
            continue
        for target in role.secrets.values():
            kind, sep, key = target.partition(":")
            if kind == "provider" and sep:
                out.add(f"site/provider/{key}")
            elif kind == "persons" and sep:
                out |= {f"person/{ref_entity(u.name)}/{key}" for u in local_users(site, host)
                        if u.kind == "person"}
    return out


# A carrier's identity toward the play targets behind it whose site roles it runs.
CARRIER_KEY = "carrier-key"


def site_role_list(site: Site, host: str) -> tuple[RoleEntry, ...]:
    """The host's site roles in converge order; on a play target, what its carrier runs.
    A product row (an appliance's) runs by its own playbook and carries nobody."""
    cat = site.catalogue
    return tuple(e for e in role_list(site, host) if cat.roles[e.role].site)


def carried_targets(site: Site, carrier: str) -> tuple[str, ...]:
    """The play targets reached via the managed host `carrier` that a site row selects: their
    site roles run on it, against them over ssh (`fundament play linux.site_roles`)."""
    if carrier not in site.hosts or not converged(site, carrier):
        return ()
    return tuple(h for h in sorted(site.hosts) if site.hosts[h].reach == carrier
                 and site.hosts[h].login is not None and site.hosts[h].reached
                 and site_role_list(site, h))


@per_site
def carried_refs(site: Site, carrier: str) -> frozenset[str]:
    """What the carrier's root holds during the play for each target it carries: the target's
    become password where its sudo asks for one, and its site roles' secrets. Never gated by
    the carrier's converge (`secret_slots.run_slots`)."""
    out: set[str] = set()
    for target in carried_targets(site, carrier):
        if site.hosts[target].login["become"] == "sudo-password":
            out.add(f"host/{target}/become-password")
        roles = {e.role for e in site_role_list(site, target)}
        for key, param in bound_values(site, target)[0].items():
            if key.rpartition(".")[0] not in roles:
                continue
            value = param.value
            values = value.values() if isinstance(value, dict) else (value,)
            out |= {v.ref for v in values if isinstance(v, bindings.Lookup)}
    return frozenset(out)


def site_role_reach(site: Site, target: str) -> dict[str, Any]:
    """How the carrier reaches a play target for its site roles: the carrier, the target's
    address on the segment both hold, its login and the carrier's key slot. The load refused
    a target with site rows that has no such hop (`_site_row_problems`)."""
    h = site.hosts[target]
    hop = reach_hop(site, target)
    if h.login is None or h.reach is None or hop is None:
        raise ModelError([f"host {target}: no play target a carrier reaches"])
    return {"host": target, "carrier": h.reach, "address": str(hop[0].address),
            "user": h.login["user"], "become": h.login["become"],
            "requiretty": h.login["requiretty"],
            "key_ref": f"host/{h.reach}/{CARRIER_KEY}"}


def _site_row_problems(site: Site, host: str) -> list[str]:
    """A site row reaches a managed host or a play target, and a play target's site rows a
    managed carrier that reaches it on a segment both hold. A play target's product rows (an
    appliance's) are its own playbooks', as before."""
    h = site.hosts[host]
    if converged(site, host):
        return []
    cat = site.catalogue
    own = [e.role for e in input_roles(site, host) if cat.roles[e.role].site]
    if not own:
        return []
    if h.login is None:
        return [f"host {host}: site role {role} reaches a host that is neither managed nor a "
                "play target" for role in own]
    if h.reach is None:
        return [f"host {host}: its site roles run on its carrier, and it names none "
                "(reach: {via: <host>})"]
    if h.reach in site.hosts and not converged(site, h.reach):
        return [f"host {host}: its site roles run on carrier {h.reach}, which is not managed"]
    if h.reach in site.hosts and reach_hop(site, host) is None:
        return [f"host {host}: carrier {h.reach} does not reach it: they hold no segment in "
                "common"]
    return []


@per_site
def bound_values(site: Site, host: str) -> tuple[dict[str, Param], list[str]]:
    """The bound options of every role the host runs, from the earliest row's binding,
    and the problems: a binding's keys other than the role's `bound` set, a value that
    does not fit the option, a control character in any string but a PEM certificate, a
    `Lookup` outside the host's slots, a site value the binding refuses."""
    cat = site.catalogue
    rows = {}
    for row in _rows(site, host):
        rows.setdefault(row.role, row)
    out: dict[str, Param] = {}
    c = Check()
    scope: frozenset[str] | None = None
    for entry in input_roles(site, host):
        role, row = cat.roles[entry.role], rows[entry.role]
        for option, target in sorted(role.secrets.items()):
            value = _secret_value(site, host, role, row, option, target, c)
            if value is not None:
                out[f"{role.name}.{option}"] = Param(value, "binding")
        if not row.bind:
            continue
        where = f"host {host} {role.name} binding {' '.join(row.bind)}"
        values = _bound(site, host, row.bind, where, c)
        if values is None:
            continue
        if role.site:  # `<short>_<key>` of what it declares, never the product role's own name
            prefix = f"{role.name.rpartition('.')[2]}_"
            wanted = {o: o.removeprefix(prefix) for o in role.bound}
            values = {o: values[k] for o, k in wanted.items() if k in values} | {
                o: None for o, k in wanted.items() if k not in values}
            if lost := sorted(o for o, v in values.items() if v is None):
                c.add(f"{where}: {', '.join(lost)}: the binding has no such key "
                      "(an option is <role>_<binding's key>)")
                continue
        if set(values) != set(role.bound):
            c.add(f"{where}: returns {', '.join(sorted(values)) or 'nothing'}; the role "
                  f"declares bound {', '.join(sorted(role.bound)) or 'nothing'}")
            continue
        for option in sorted(values):
            value, key = values[option], f"{role.name}.{option}"
            if isinstance(value, bindings.Refusal):  # a finding, not a load problem
                out[key] = Param(value, "binding")
                continue
            # A secret input stands alone, or as login -> `Lookup` (local_accounts_passwords).
            lookups = [value] if isinstance(value, bindings.Lookup) else list(value.values()) \
                if isinstance(value, dict) and value and all(
                    isinstance(v, bindings.Lookup) for v in value.values()) else None
            if lookups is not None:
                if scope is None:
                    scope = host_slots(site, host)
                if outside := [v.ref for v in lookups if v.ref not in scope]:
                    c.add(f"{where}: {option} looks up {outside[0]}, which is no slot of host "
                          f"{host}")
                    continue
                out[key] = Param(value, "binding")
                continue
            if (spans := _control(value)) is not None:
                c.add(f"{where}: {option}: {spans!r} holds a control character and is no "
                      "PEM certificate")
                continue
            filled = check_value(c, role.params[option], value, f"{where} {option}")
            if not lookup_problem(c, filled, f"{where} {option}"):
                out[key] = Param(filled, "binding")
    return out, c.problems


def resolve(site: Site, host: str) -> tuple[dict[str, Param], list[str]]:
    """Every option of every role the host runs with its value and level (a bound one at
    level `binding`), and the problems of both."""
    levels, problems = level_values(site, host)
    bound, more = bound_values(site, host)
    return {**levels, **bound}, problems + more


def input_refusals(site: Site, host: str) -> dict[str, str]:
    """`<role>.<option>` -> why, for every input the host gets no value for: a binding
    refuses to render it, or it is required and no level sets it; and
    `<service>.<param>` -> why for a required param a service the host provides leaves
    out, one only its role reads (`role_only`)."""
    return {**{k: p.value.why for k, p in params_for(site, host).items()
               if isinstance(p.value, bindings.Refusal)}, **unstated_params(site, host)}


def unstated_params(site: Site, host: str) -> dict[str, str]:
    """`<service>.<param>` -> why, for every `role_only` param a service the host provides
    leaves out: the site loads, the host does not converge."""
    out = {}
    for name, svc in sorted(site.services.items()):
        if svc.unstated and host in providers(site, name):
            for param in svc.unstated:
                out[f"{name}.{param}"] = (
                    f"host {host}: service {name} (type {svc.type}) leaves out param {param}, "
                    "required and read by its role only")
    return out


def params_for(site: Site, host: str) -> dict[str, Param]:
    """`<role>.<option>` -> Param(value, level) for every role the host runs. A problem is
    raised, never dropped: the option it leaves out would fail its role at converge."""
    require_host(site, host)
    values, problems = resolve(site, host)
    if problems:
        raise ModelError(problems)
    return values


def _os_problems(site: Site, host: str) -> list[str]:
    """A row is refused on a family that neither it, its `like` nor its `also_runs` admits,
    not skipped: a silently absent login path is what decision 55 refuses. A family nothing
    ships and nothing resembles must run what a class names: a converge that does nothing
    reads as converged."""
    definition = os_of(site, host)
    if definition is None or site.hosts[host].parked or not converged(site, host):
        return []
    family = site.catalogue.os_families[definition.family]
    out = [f"host {host}: role {row.role} runs on {', '.join(row.os)}, the host's family is "
           f"{family.name}; also_runs in the site's catalogue/os.yml takes it on"
           for row in _rows(site, host)
           if row.os and family.name not in row.os and family.like not in row.os
           and row.role not in family.also_runs]
    if family.collection is None and family.like is None and not role_list(site, host):
        out.append(f"host {host}: family {family.name}: no class names a profile for it, so "
                   "it would run no role")
    return out


def check_table(site: Site) -> list[str]:
    """Every host's role list and values resolve; run by the loader, and again once the
    public halves a binding carries are read."""
    return [p for host in sorted(site.hosts)
            for p in (*_os_problems(site, host), *_site_row_problems(site, host),
                      *resolve(site, host)[1])]


def params_redundant(site: Site) -> list[str]:
    """Values that equal the role default: a copy of a default reads as a site decision
    (`profile-table.md` trap 12). Reported, not refused. In a part's load the site's class
    values and a twin's host values are the site's to report; the part's own are its own."""
    cat = site.catalogue

    def default(key: str) -> tuple[bool, Any]:
        role, _, option = key.rpartition(".")
        spec = cat.roles[role].params[option]
        return (not spec.required), spec.default

    tables = [(f"profiles.yml product class {cls}", v) for cls, v in cat.class_params.items()]
    if site.part is None:
        tables += [(f"profiles.yml site class {cls}", v)
                   for cls, v in cat.site_class_params.items()]
    tables += [(f"part class {cls}", v) for cls, v in cat.part_class_params.items()]
    tables += [(f"hardware {hw.name}", hw.params) for hw in cat.hardware.values()]
    tables += [(f"cpu {cpu.name}", cpu.params) for cpu in cat.cpus.values()]
    tables += [(f"host {h.name}", h.params) for h in site.hosts.values() if not h.twin]
    out = []
    for where, values in tables:
        for key, value in values.items():
            has, value_default = default(key)
            if has and value == value_default:
                out.append(f"{where}: {key} is the role default {value!r}")
    return out
