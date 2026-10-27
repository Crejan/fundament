"""The entities of the site model: what a site declares, as frozen dataclasses.

Declared entities only. Everything derived (addresses, names, rules, scrape
targets, mounts, DHCP options) is computed by the query layer and has its own
record types there; nothing here stores a value that can be derived.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from typing import Any

from fundament_secrets.routes import StoreConfig

# Vocabularies code selects on. Product-level, so they live here and not in a
# site; the catalogue holds what a site may extend (types, classes, hardware).
SEGMENT_ROLES = frozenset({"management", "internal", "guest", "backend", "vpn", "public"})
HOST_KINDS = frozenset({"machine", "container", "vm", "appliance", "device", "cloud_vm"})
GUEST_KINDS = frozenset({"container", "vm"})
INTERFACE_TYPES = frozenset({"ethernet", "bond", "bridge", "vlan", "wireguard"})
PORT_PROTOS = frozenset({"tcp", "udp"})
ICMP_FAMILY = {"icmp": 4, "icmpv6": 6}  # an ICMP endpoint exists in one family only
PROTOS = PORT_PROTOS | frozenset(ICMP_FAMILY)
ACTIONS = frozenset({"allow", "deny", "reject"})  # deny drops silently, reject answers
ORDERS = ("early", "normal", "late")  # rule order classes, in rendering order
TLS_MODES = frozenset({"none", "acme", "internal-ca"})
NFS_SEC = frozenset({"sys", "krb5", "krb5i", "krb5p"})
GROUP_TIERS = frozenset({"role", "entitlement", "builtin"})
FIRMWARE = frozenset({"efi", "bios"})
BMC_INTERFACE = "bmc"  # a BMC's own NIC: no OS sees it, its name is <owner>-bmc
ANY = "any"  # the reserved source group: every address, both families

Prefix4 = ipaddress.IPv4Network
Prefix6 = ipaddress.IPv6Network


@dataclass(frozen=True, order=True)
class PortRange:
    first: int
    last: int

    def __str__(self) -> str:
        return str(self.first) if self.first == self.last else f"{self.first}-{self.last}"


@dataclass(frozen=True)
class EndpointSpec:
    name: str
    proto: str
    ports: PortRange | None  # None for ICMP


@dataclass(frozen=True)
class ServiceType:
    name: str
    description: str
    endpoints: tuple[EndpointSpec, ...]
    units: tuple[str, ...]
    monitoring: dict[str, Any] | None  # {exporter, endpoint, path}
    exports: str | None  # the share protocol a provider of this type serves
    leases: bool  # a provider is the DHCP server of the segments its endpoints are on
    boot_files: dict[str, str] | None  # firmware -> boot file a provider hands to clients


@dataclass(frozen=True)
class HostClass:
    name: str
    description: str
    kinds: tuple[str, ...] | None  # None: any kind
    implies: tuple[str, ...]
    guests: bool  # a host of this class may carry containers and VMs
    profiles: tuple[str, ...]


@dataclass(frozen=True)
class HardwareProfile:
    name: str
    manufacturer: str
    model: str
    description: str
    firmware: str
    tpm: bool
    bmc: dict[str, Any] | None  # {protocol, console}


@dataclass(frozen=True)
class Catalogue:
    service_types: dict[str, ServiceType]
    classes: dict[str, HostClass]
    hardware: dict[str, HardwareProfile]


@dataclass(frozen=True)
class SiteInfo:
    name: str
    base_domain: str
    realm: str
    prefix: str
    timezone: str
    providers: dict[str, dict[str, Any]]
    secrets: StoreConfig | None  # the store binding; None: the site has no secret store yet


@dataclass(frozen=True)
class Segment:
    """An address plan: two prefixes, one role, what is served on it."""
    name: str
    role: str
    prefix: Prefix4
    prefix6: Prefix6 | None
    vlan: int | None
    gateway: int | None
    zone: str | None  # label under the base domain; None: no names on the segment
    interface_prefix: str | None  # a host's interface on the segment is <prefix>0
    dhcp: bool  # the segment has a pool


@dataclass(frozen=True)
class Row:
    """One attachment: what an owner holds on a segment at an index."""
    segment: str
    index: int
    owner: str
    interface: str | None
    static: bool
    plain: bool
    retired: bool
    ipv6: bool | str | None  # None: the hex-octet rule; False: no IPv6; str: an interface id
    mac: str | None  # only for an owner without an interfaces table


@dataclass(frozen=True)
class Interface:
    name: str
    type: str
    mac: str | None
    members: tuple[str, ...]  # a bond's members
    parent: str | None  # a vlan's parent interface
    bridge: str | None  # the bridge this interface is a port of
    description: str | None


@dataclass(frozen=True)
class ExtraName:
    name: str  # relative to the base domain
    at: str | None


@dataclass(frozen=True)
class Placement:
    parent: str
    vmid: int
    chassis: dict[str, Any]  # memory MiB, vcpus, disk GiB, onboot, startup


@dataclass(frozen=True)
class Host:
    name: str
    kind: str
    classes: tuple[str, ...]
    hardware: str | None
    interfaces: tuple[Interface, ...] | None  # None: no table; its rows carry the MAC
    names: tuple[ExtraName, ...]
    placement: Placement | None


@dataclass(frozen=True)
class Endpoint:
    service: str
    name: str
    proto: str
    ports: PortRange | None
    segments: tuple[str, ...]  # empty: on every address the provider holds


@dataclass(frozen=True)
class Monitoring:
    exporter: str
    endpoint: str
    path: str
    via: tuple[str, ...]  # segments the scraper reaches providers on, in preference order


@dataclass(frozen=True)
class Exposure:
    """The public address a service is reached on: a row on a public segment."""
    segment: str
    index: int


@dataclass(frozen=True)
class Service:
    name: str
    type: str
    provider_host: str | None
    provider_class: str | None
    endpoints: tuple[Endpoint, ...]
    exposure: Exposure | None
    tls: str
    monitoring: Monitoring | None
    units: tuple[str, ...]


@dataclass(frozen=True)
class Ref:
    """A reference by kind: group, segment, host or service."""
    kind: str
    name: str


@dataclass(frozen=True)
class SourceGroup:
    name: str
    segments: tuple[str, ...]  # a VPN pool is a segment too
    hosts: tuple[str, ...]
    groups: tuple[str, ...]


@dataclass(frozen=True)
class Flow:
    name: str
    source: Ref  # group, segment or host
    target: Ref  # service or segment
    action: str
    log: bool
    order: str
    position: int  # declaration order, the last sort key
    description: str | None


@dataclass(frozen=True)
class Group:
    name: str
    tier: str
    description: str


@dataclass(frozen=True)
class Identity:
    groups: dict[str, Group]
    access: dict[str, tuple[str, ...]]  # class -> groups that may log in


@dataclass(frozen=True)
class ZfsPool:
    name: str
    host: str


@dataclass(frozen=True)
class DatasetMount:
    host: str
    path: str


@dataclass(frozen=True)
class Dataset:
    name: str
    quota: str | None
    backup: bool
    mounts: tuple[DatasetMount, ...]


@dataclass(frozen=True)
class Share:
    name: str
    service: str
    dataset: str | None
    export: str
    clients: Ref  # group or segment
    sec: str
    mount_path: str
    options: tuple[str, ...]
    classes: tuple[str, ...]


@dataclass(frozen=True)
class Storage:
    pools: dict[str, ZfsPool]
    datasets: dict[str, Dataset]
    shares: dict[str, Share]


@dataclass(frozen=True)
class Job:
    """A stub: the scheduled-job entity is not designed yet."""
    name: str
    host: str
    schedule: str


@dataclass(frozen=True)
class Site:
    info: SiteInfo
    catalogue: Catalogue
    segments: dict[str, Segment]
    rows: tuple[Row, ...]
    hosts: dict[str, Host]
    services: dict[str, Service]
    groups: dict[str, SourceGroup]
    flows: tuple[Flow, ...]
    identity: Identity
    storage: Storage
    jobs: dict[str, Job]
    # Derived views, memoised per loaded site; never part of equality.
    cache: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)
