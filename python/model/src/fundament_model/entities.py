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
from fundament_secrets.slots import Slot

# Vocabularies code selects on. Product-level, so they live here and not in a
# site; the catalogue holds what a site may extend (types, classes, hardware).
SEGMENT_ROLES = frozenset({"management", "internal", "guest", "backend", "vpn", "public"})
HOST_KINDS = frozenset({"machine", "container", "vm", "appliance", "device", "cloud_vm"})
GUEST_KINDS = frozenset({"container", "vm"})
INTERFACE_TYPES = frozenset({"ethernet", "bond", "bridge", "vlan", "wireguard", "wireless"})
BOND_MODES = frozenset({"802.3ad", "active-backup", "balance-xor", "balance-rr", "broadcast",
                        "balance-tlb", "balance-alb"})
# What an interface without an attachment is for: a fieldbus port, a cabled test pair.
INTERFACE_ROLES = frozenset({"field", "test-pair"})
# The BIOS settings a site may state per host and a board may require.
BIOS_KEYS = frozenset({"boot_mode", "secure_boot", "virtualization", "iommu", "sriov",
                       "hyperthreading", "c_states", "power_on_ac", "wake_on_lan", "pxe_boot",
                       "tpm"})
PORT_PROTOS = frozenset({"tcp", "udp"})
ICMP_FAMILY = {"icmp": 4, "icmpv6": 6}  # an ICMP endpoint exists in one family only
PROTOS = PORT_PROTOS | frozenset(ICMP_FAMILY)
VDEVS = frozenset({"single", "mirror", "raidz1", "raidz2", "raidz3"})
POOL_KEYS = frozenset({"file", "prompt", "none"})
# The pool root properties a site sets; the cipher and the creation-only ones are the
# product's and refused here.
POOL_PROPERTIES = frozenset({"compression", "acltype", "xattr", "atime", "dnodesize", "sync",
                             "recordsize"})
FIXED_POOL_PROPERTIES = frozenset({"encryption", "keyformat", "keylocation", "casesensitivity",
                                   "normalization", "utf8only"})
DATASET_PROPERTIES = frozenset({"recordsize", "snapdir", "mountpoint"})
# Every dataset's properties before its own: the product's defaults.
DATASET_DEFAULTS = {"compression": "lz4", "atime": "off"}
NFS_EXPORT_DEFAULTS = {"rw": True, "sync": True, "root_squash": True, "crossmnt": False,
                       "subtree_check": False}
SMB_KEYS = ("writable", "write_list", "create_mode", "directory_mask", "inherit_acls",
            "force_group", "guest_ok")
OFFSITE_KINDS = frozenset({"zfs-host", "sftp-box"})
BACKUP_DEFAULT_KEYS = ("lock_wait", "read_lock_wait", "dataset_timeout", "sync_timeout",
                       "prune_lock_wait", "check_lock_wait", "verify_lock_wait",
                       "upload_limit_hours")
STORAGE_TYPES = frozenset({"dir", "lvmthin", "zfspool"})
IMAGE_KINDS = frozenset({"template", "cloud", "appliance", "iso"})
CLOUD_INIT = frozenset({"pve", "nocloud", "none"})
CONTAINER_DEVICES = frozenset({"tun", "autofs", "fuse", "kvm"})
MACHINES = frozenset({"q35", "i440fx"})
# A guest's keys per kind, with the product's default; a key of the other kind is refused.
VM_DEFAULTS: dict[str, Any] = {
    "firmware": "efi", "secure_boot": False, "machine": "q35", "cpu": "host",
    "cpu_affinity": None, "balloon": True, "agent": True, "serial": False, "pci": (),
    "pci_primary": None, "usb": ()}
CONTAINER_DEFAULTS: dict[str, Any] = {
    "unprivileged": True, "features": (), "devices": (), "idmap": ()}
# ICMP message types a flow may narrow an ICMP endpoint to, in Aerleon's names.
ICMP_TYPES = frozenset({"echo-request", "echo-reply", "destination-unreachable",
                        "time-exceeded", "parameter-problem", "packet-too-big", "redirect",
                        "router-solicitation", "router-advertisement",
                        "neighbor-solicitation", "neighbor-advertisement"})
EGRESS = frozenset({"allow", "deny"})
INTERNET = "internet"  # the reserved flow target: every address outside the site's prefixes
# The reserved source group the product reads for trusted admin sources (the jail's ignore
# list, the connection projection); its members are site data.
ADMIN_SOURCES = "admin-sources"
ACTIONS = frozenset({"allow", "deny", "reject"})  # deny drops silently, reject answers
ORDERS = ("early", "normal", "late")  # rule order classes, in rendering order
TLS_MODES = frozenset({"none", "acme", "internal-ca", "provider"})
# How an ACME certificate reaches its consumer: share and push derive, self is declared.
DELIVERIES = frozenset({"share", "push", "self"})
UPSTREAM_TLS = frozenset({"none", "internal-ca", "insecure"})
RATE_CLASSES = frozenset({"general", "auth"})
AUTH_KINDS = frozenset({"oidc", "basic", "network"})
RECORD_TYPES = frozenset({"A", "AAAA", "CNAME", "MX", "TXT", "SRV", "CAA", "NS"})
SHARE_PROTOCOLS = frozenset({"nfs", "smb"})
NFS_SEC = frozenset({"sys", "krb5", "krb5i", "krb5p"})
GROUP_TIERS = frozenset({"role", "entitlement", "builtin"})
PRESENCE = frozenset({"always", "on-demand", "ephemeral"})
MAINTENANCE_SCOPES = frozenset({"security", "all"})
RECEIVER_KINDS = frozenset({"chat", "mail", "issues"})
# The diag dispatcher's core nouns on every host that carries it (observability/diag.md 2),
# beside the verbs the catalogue contributes.
DIAG_CORE_NOUNS = ("sys", "net", "fs")
# The product's command account the diag dispatcher's agent runs as (catalogue class
# `managed`): beside the site's persons, the one login a diag identity may name.
DIAG_AGENT = "diag-agent"
COLLECTOR_TIERS = frozenset({"fast", "slow"})
ACCOUNT_KINDS = frozenset({"bind", "service", "shared"})
ACCOUNT_AUTH = frozenset({"password", "keytab", "pubkey"})
PUBLIC_AUTH = "pubkey"  # the key is model data, so the one auth that needs no secret slot
KEYTAB_AUTH = "keytab"  # minted by the directory's KDC: a site without one has none
# A bind account exists to bind with a password (identity/model-shape.md 2.5).
BIND_KIND, BIND_AUTH = "bind", "password"
COMMAND_AT = frozenset({"providers", "push-consumers"})
# System accounts the product's own roles rely on: root is enrollment, automation and
# break-glass (decision 12), nobody the anonymous owner NFS and SMB map to, sshd the SSH
# server's privilege separation user, rlm the licence server's service user
# (workstation/dcv-license-server.md 3). A person, an account or a command account of that
# login would merge with them on every host. Not a distribution's list: only these.
RESERVED_LOGINS = frozenset({"root", "nobody", "sshd", "rlm"})
# Groups the product relies on: root's, the anonymous owner NFS exports and SMB guests
# map to (nobody:nogroup, the export directory default), and the licence server's.
# sshd: the privilege separation user's group on RHEL-family hosts.
RESERVED_GROUPS = frozenset({"root", "nobody", "nogroup", "sshd", "rlm"})
# Below this, ids belong to the distribution's system accounts and groups (adm, sudo).
FIRST_ID = 1000
# The product class every converged class implies: a host the product configures.
MANAGED = "managed"
ACCESS_ALL = "all"  # the access key for every joined host
FIRMWARE = frozenset({"efi", "bios"})
BMC_INTERFACE = "bmc"  # a BMC's own NIC: no OS sees it, its name is <owner>-bmc
ANY = "any"  # the reserved source group: every address, both families
# A catalogue command account's `from:` that leaves the callers to the site (policy.yml
# command_callers); reserved as a source group name so the two never read alike.
SITE_CALLERS = "site"
# A parameter's type; `map` is a table of name -> value (a static site's sites,
# a proxy's redirects), the one shape the scalar types cannot hold.
PARAM_TYPES = frozenset({"str", "int", "bool", "list", "enum", "map"})
# The namespaces a catalogue slot may derive in, per kind of entry: a type's
# slot lives per provider host, per service or once per site; a class's per
# member host or once per site.
TYPE_SLOT_NS = frozenset({"host", "service", "site"})
CLASS_SLOT_NS = frozenset({"host", "site"})
PROVIDER_TYPES = frozenset({"public-dns", "acme", "web-hosting", "mesh", "offsite-backup",
                            "cloud"})
MIRROR_FAMILIES = frozenset({"debian", "rhel"})

Prefix4 = ipaddress.IPv4Network
Prefix6 = ipaddress.IPv6Network


@dataclass(frozen=True, order=True)
class PortRange:
    first: int
    last: int

    def __str__(self) -> str:
        return str(self.first) if self.first == self.last else f"{self.first}-{self.last}"


@dataclass(frozen=True)
class ParamSpec:
    name: str
    type: str
    choices: tuple | None  # an enum's values
    default: Any
    required: bool  # declared without a default


@dataclass(frozen=True)
class CatalogueSlot:
    """A secret slot a catalogue entry declares, and the namespace its ref derives in."""
    ns: str
    slot: Slot


@dataclass(frozen=True)
class EndpointSpec:
    name: str
    proto: str
    ports: PortRange | None  # None for ICMP
    icmp_types: tuple[str, ...] = ()  # an ICMP endpoint narrowed to these types; empty: all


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
    params: dict[str, ParamSpec]
    secrets: tuple[CatalogueSlot, ...]
    restore: dict[str, str] | None  # {dump, guard?, load?}: how a provider's state is restored
    directory: bool = False  # a provider is the site's directory: the site has no local users
    grants: dict[str, Grant] = field(default_factory=dict)
    command_accounts: dict[str, CommandAccount] = field(default_factory=dict)
    observability: Contribution | None = None
    own_auth: bool = False  # authenticates its own users: `auth: none` is admissible
    trusts_proxy: bool = False  # reads the proxy's forwarded headers


@dataclass(frozen=True)
class HostClass:
    name: str
    description: str
    kinds: tuple[str, ...] | None  # None: any kind
    implies: tuple[str, ...]
    guests: bool  # a host of this class may carry containers and VMs
    profiles: tuple[str, ...]
    params: dict[str, ParamSpec]  # declared here, bound by the profile table (not built yet)
    secrets: tuple[CatalogueSlot, ...]
    grants: dict[str, Grant] = field(default_factory=dict)
    command_accounts: dict[str, CommandAccount] = field(default_factory=dict)
    observability: Contribution | None = None
    encrypted: bool = False  # its hosts install onto an encrypted layout
    presence: str | None = None  # always, on-demand, ephemeral: whether a host is expected up


@dataclass(frozen=True)
class HardwareProfile:
    name: str
    manufacturer: str
    model: str
    description: str
    firmware: str
    tpm: bool
    bmc: dict[str, Any] | None  # {protocol}
    memory: int | None  # MiB
    memory_reserve: int | None  # MiB the host keeps for itself (OS, ARC); set with memory
    cores: int | None
    wol: bool  # the board wakes on LAN
    consoles: tuple[str, ...]  # serial consoles the board offers, first the preferred
    bios: dict[str, Any]  # settings the board requires; a host's BIOS policy never contradicts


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
    timezone: str
    locale: str
    contact: str | None  # the site's role address: ACME account, vendor installers
    mirrors: dict[str, str]  # OS family -> package mirror URL; none: the distribution's own
    providers: dict[str, dict[str, Any]]  # name -> {type, ...}
    shared_slots: dict[str, str]  # slot key -> the one site ref every entity's slot points at
    secrets: StoreConfig | None  # the store binding; None: the site has no secret store yet
    # Where the controller runs: a segment or group inside `admin-sources`; `connection`
    # checks the rules from it, never from any member. None: no admin sources.
    controller: Ref | None = None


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
    gateway6: str | None  # a link-local IPv6 gateway the hex-octet rule cannot derive
    search: tuple[str, ...] | None  # zones a short name is tried in; None: the segment's own
    egress: str | None  # a routed segment's default toward the internet: allow or deny
    masquerade: bool  # a backend segment leaves through its gateway host by NAT
    portal: dict[str, str] | None  # a guest segment's captive portal {zone, template}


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
class FarEnd:
    """The switch port an interface is cabled to."""
    switch: str  # a host of kind device or appliance
    port: str
    bundle: str | None  # the switch's LACP bundle


@dataclass(frozen=True)
class WireguardPeer:
    host: str
    allowed: tuple[str, ...]  # segments routed to the peer
    endpoint: str | None  # the segment the peer is dialled on (its address there)
    keepalive: int | None  # seconds


@dataclass(frozen=True)
class Interface:
    name: str
    type: str
    mac: str | None
    members: tuple[str, ...]  # a bond's members
    parent: str | None  # a vlan's parent interface
    bridge: str | None  # the bridge this interface is a port of
    description: str | None
    mtu: int | None
    dhcp: bool  # leases an IPv4 address of its own (a secondary port), optional at boot
    coalesce: dict[str, int] | None  # {rx_usecs, tx_usecs}
    match: dict[str, Any] | None  # {driver, wireless?} or {original_name}: no MAC to pin by
    mode: str | None  # a bond's mode
    primary: str | None  # a bond's primary member
    uplink: bool  # the endpoint's uplink, needed only where it holds two leases
    role: str | None  # an attachment-less interface's purpose
    far_end: FarEnd | None
    key: str | None  # an appliance's interface key (wan, lan, opt<N>); NIC order is list order
    listen_port: int | None  # wireguard
    peers: tuple[WireguardPeer, ...]  # wireguard


@dataclass(frozen=True)
class ExtraName:
    name: str  # relative to the base domain
    at: str | None
    retired: bool  # kept so it is never handed out again; answered by nobody
    public: bool  # also a public record; the name sits at a public segment


@dataclass(frozen=True)
class Placement:
    parent: str
    vmid: int
    # Whole numbers in fixed units: memory and swap MiB, disk GiB, vcpus a count;
    # onboot true, false or None (derived); startup {order, up?, down?} or None.
    chassis: dict[str, Any]
    storage: str | None  # the Proxmox storage of the root disk
    efi_storage: str | None
    image: str | None
    vm: dict[str, Any]  # a VM's keys with their defaults; empty for a container
    container: dict[str, Any]  # a container's keys with their defaults; empty for a VM


@dataclass(frozen=True)
class Host:
    name: str
    kind: str
    classes: tuple[str, ...]
    hardware: str | None
    interfaces: tuple[Interface, ...] | None  # None: no table; its rows carry the MAC
    names: tuple[ExtraName, ...]
    placement: Placement | None
    routes: tuple[tuple[str, str], ...]  # (prefix, gateway address)
    default_route: str | None  # the segment whose gateway carries the default route
    accept_ra: bool  # false: no interface accepts router advertisements
    passthrough: tuple[str, ...]  # PCI addresses guests may own, every function
    kernel_hold: dict[str, str] | None  # {series, reason}
    network_managed: bool  # false: a cold spare keeps what its installer wrote
    disposable: bool  # rebuilt rather than repaired; converged without confirmation
    bios: dict[str, Any]  # the host's BIOS policy
    presence: str | None  # always, on-demand, ephemeral; None: its classes' presence
    secrets: dict[str, str] = field(default_factory=dict)  # slot key -> the ref it points at


@dataclass(frozen=True)
class Endpoint:
    service: str
    name: str
    proto: str
    ports: PortRange | None
    segments: tuple[str, ...]  # empty: on every address the provider holds
    icmp_types: tuple[str, ...] = ()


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
class Forward:
    """An endpoint published on another host's address by DNAT (not `exposure`)."""
    endpoint: str
    via: str  # the host whose address takes the traffic
    segment: str  # the segment of that address
    port: int  # the port on `via`; the endpoint's own by default


@dataclass(frozen=True)
class Publication:
    """A service published under names: through a proxy service, or by itself."""
    names: tuple[str, ...]  # relative to the base domain; the first is canonical
    aliases: tuple[str, ...]  # redirect to the canonical name
    via: str  # a reverse-proxy service, or `self`
    path: str | None  # a subpath under the names
    endpoint: str  # the upstream endpoint
    upstream_tls: str
    auth: tuple[str, Any]  # (none, None) | (oidc, groups) | (basic, slot) | (network, segments)
    rate_limit: str | None
    locations: tuple[dict[str, Any], ...]  # {path, return}
    listen: str | None  # bind to the proxy's address on this segment only
    hidden: bool  # left off the landing page
    default: bool  # the proxy's single purpose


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
    params: dict[str, Any]  # the type's declared params, bound
    forwards: tuple[Forward, ...]
    backup: str | None  # the backups.yml entry that backs the service up
    publish: tuple[Publication, ...] = ()
    delivery: str | None = None  # `self` where the service obtains its own ACME certificate
    secrets: dict[str, str] = field(default_factory=dict)  # slot key -> the ref it points at


@dataclass(frozen=True)
class Ref:
    """A reference by kind: group, segment, host, service, internet, or interface
    (name `<host>/<interface>`)."""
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
    category: str | None = None  # a label for generated diagrams
    origin: str | None = None  # None: declared; else what the model derived it from
    # A derived flow narrows its target: to these providers, endpoints and segments.
    hosts: tuple[str, ...] | None = None
    endpoints: tuple[str, ...] | None = None
    segments: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Group:
    name: str
    tier: str
    description: str
    watch: bool = False  # membership is a security decision: reported and alerted on
    gid: int | None = None  # required for a group local users need; a pin on a directory


@dataclass(frozen=True)
class Realm:
    """The realm's attributes; its name is site.yml's `realm`."""
    max_life: str  # ticket lifetime, like 18h
    max_renew: str
    reauth_after: str | None  # None: max_life
    auth_types: tuple[str, ...]
    default_shell: str
    cert_profiles: dict[str, dict[str, Any]]
    # The directory's id range, first and last: every uid and gid it allocates, and every
    # one a site pins, lies inside. None only on a site without a directory.
    id_range: tuple[int, int] | None = None


@dataclass(frozen=True)
class Grant:
    """A privilege rule: who may run which commands as whom, on which hosts."""
    name: str
    description: str
    group: str | None
    account: str | None
    commands: tuple[str, ...]
    runas: str  # a user, or any
    options: tuple[str, ...]  # sudo options verbatim
    hosts: tuple[str, ...] | None  # classes; None: every host
    origin: str | None = None  # the catalogue entry that contributes it; None: the site's


@dataclass(frozen=True)
class Account:
    name: str
    kind: str  # bind, service, shared
    description: str
    display: str | None
    auth: tuple[str, ...]  # password, keytab, pubkey
    groups: tuple[str, ...]  # structural memberships only
    rbac_role: str | None
    shell: str
    pubkey: str | None
    pubkeys_from_group: str | None
    home: bool
    unattended: bool
    secrets: dict[str, str] = field(default_factory=dict)  # slot key -> the ref it points at


@dataclass(frozen=True)
class CommandAccount:
    """A local account that exists to receive one forced command over SSH (decision 29)."""
    name: str
    command: str
    # Who may call: {type} the providers of a service type; None in the catalogue for
    # `from: site`, which command_blocks replaces with the site's group or segment.
    source: Ref | None
    expiry_days: int
    at: str  # providers (of the entry's type or members of its class) or push-consumers
    origin: str  # the catalogue entry that declares it


@dataclass(frozen=True)
class Person:
    login: str
    name: str
    mail: str | None
    uid: int | None
    keys: tuple[str, ...]  # SSH public keys
    root: bool  # may log in as root (break-glass)
    groups: tuple[str, ...] | None  # memberships, only where there is no directory
    enabled: bool
    secrets: dict[str, str] = field(default_factory=dict)  # slot key -> the ref it points at


@dataclass(frozen=True)
class Identity:
    groups: dict[str, Group]
    access: dict[str, tuple[str, ...]]  # class (or `all`) -> groups that may log in
    realm: Realm | None = None
    grants: dict[str, Grant] = field(default_factory=dict)
    accounts: dict[str, Account] = field(default_factory=dict)


@dataclass(frozen=True)
class ZfsPool:
    name: str
    host: str
    layout: dict[str, Any] | None  # {vdev, drives}; None: the pool exists, made by hand
    options: dict[str, Any]  # creation options: ashift
    properties: dict[str, Any]  # the root's site-set properties
    key: str  # file (from the store), prompt (a hand after every boot) or none
    snapshots: str | None  # the snapshot policy of every dataset without its own


@dataclass(frozen=True)
class MountRow:
    """A directory mounted into a host: from a dataset (`datasets[].mounts`) or
    from a share's mount on the guest's parent (`shares[].binds`)."""
    host: str
    path: str
    slot: int | None  # the guest's fixed mount slot; None: assigned in name order
    ro: bool
    subdir: str | None  # a directory inside the source
    shift: bool  # id-shifted (an unprivileged guest writes as its own ids)


@dataclass(frozen=True)
class Dataset:
    name: str
    quota: str | None
    backup: bool
    mounts: tuple[MountRow, ...]
    parent: bool  # its children are capped one by one: `quota` here, `refquota` elsewhere
    properties: dict[str, Any]  # recordsize, snapdir, mountpoint
    received: bool  # created by its first `zfs receive`, never by the converge
    homes: dict[str, Any] | None  # the parent of the per-person homes: {quota} per home
    snapshots: str | None


@dataclass(frozen=True)
class SnapshotPolicy:
    name: str
    hourly: int
    daily: int
    monthly: int
    yearly: int
    offset: int | None  # minutes past the hour the schedule runs


@dataclass(frozen=True)
class Volume:
    """A LUKS volume on a host's data disk, unlocked by the host from its slot."""
    name: str
    host: str
    mount: str
    size: int  # GiB
    device: str | None  # the disk, where the host's first data disk is not it


@dataclass(frozen=True)
class Share:
    name: str
    service: str
    dataset: str | None
    export: str
    clients: Ref  # group or segment
    sec: str | None  # nfs only
    mount_path: str | None  # None: no class mounts it
    options: tuple[str, ...]  # the client's mount options
    classes: tuple[str, ...]
    binds: tuple[MountRow, ...]  # guests of a mounting parent that get the share's directory
    export_options: dict[str, bool]  # as declared; datasets.export_options adds the defaults
    owner: str | None  # the export directory's owner, group and mode
    group: str | None
    mode: str | None
    smb: dict[str, Any]  # smb: the share's settings


@dataclass(frozen=True)
class PveStorage:
    name: str
    type: str
    backing: str  # a dataset for zfspool, a directory for dir, a thin pool for lvmthin
    nodes: tuple[str, ...]


@dataclass(frozen=True)
class Image:
    name: str
    kind: str
    family: str
    arch: str
    source: str
    version: str | None
    sha256: str | None
    cloud_init: str
    ostype: str | None
    secure_boot: bool  # the image boots with Secure Boot on


@dataclass(frozen=True)
class Cluster:
    name: str
    members: tuple[str, ...]
    master: str  # the node every other one joins
    link: str  # the segment corosync runs on
    ha: bool
    qdevice: str | None  # a qnetd service


@dataclass(frozen=True)
class Virt:
    storages: dict[str, PveStorage]
    images: dict[str, Image]
    clusters: dict[str, Cluster]
    templates: dict[str, tuple[tuple[str, str], ...]]  # family -> ((version, image), ...)


@dataclass(frozen=True)
class Storage:
    pools: dict[str, ZfsPool]
    datasets: dict[str, Dataset]
    shares: dict[str, Share]
    snapshots: dict[str, SnapshotPolicy]
    volumes: dict[str, Volume]


@dataclass(frozen=True)
class Repository:
    name: str
    provider: str  # an offsite-backup provider of site.yml
    path: str
    known_hosts: tuple[str, ...]


@dataclass(frozen=True)
class PoolClass:
    """The local replica's rotating pools: <prefix><number>."""
    name: str
    prefix: str
    numbers: tuple[int, ...]
    retention: dict[str, int]


@dataclass(frozen=True)
class BackupEntry:
    name: str
    host: str
    source: tuple[str, Any]  # (zfs, roots) | (service, name) | (tree, paths)
    target: tuple[str, str]  # (restic, repository) | (zpool_class, class)
    schedule: str
    settings: dict[str, Any]  # engine, timeout, stale_after, lock_group, upload_limit, runbook
    prune: dict[str, Any] | None
    check: dict[str, Any] | None
    verify: dict[str, Any] | None


@dataclass(frozen=True)
class Backups:
    defaults: dict[str, Any]
    repositories: dict[str, Repository]
    pool_classes: dict[str, PoolClass]
    entries: dict[str, BackupEntry]


@dataclass(frozen=True)
class Schedule:
    on_calendar: str
    stale_after: str  # how long without a success before the stale alert fires
    timeout: str | None
    mode: str | None  # the command's one argument; the unit is <job>-<mode>


@dataclass(frozen=True)
class Job:
    """A scheduled job: a oneshot and a timer per schedule (host/programs.md 3.1)."""
    name: str
    host: str
    description: str
    command: str
    schedules: tuple[Schedule, ...]
    runbook: str | None
    after: tuple[str, ...]  # units this job starts after
    idle: bool
    stop_timeout: str | None


@dataclass(frozen=True)
class Contribution:
    """A catalogue entry's observability block: what the hubs render while it is active."""
    collectors: tuple[dict[str, str], ...]  # {name, tier, entry}
    rules: dict[str, dict[str, ParamSpec]]  # rule pack id -> its typed parameters
    dashboards: tuple[str, ...]
    verbs: tuple[str, ...]  # diag nouns
    units: tuple[str, ...]  # added to the monitored units of the hosts it applies to
    probes: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class Maintenance:
    windows: dict[str, str]  # refresh, install, apply, jitter
    scope: str  # security or all
    exclude: tuple[str, ...]  # classes left out of the all-hosts update
    overdue_days: int
    feature_updates: dict[str, Any] | None  # {classes, reference_host}
    tiers: tuple[tuple[str, ...], ...] | None  # declared reboot tiers; None: derived


@dataclass(frozen=True)
class Receiver:
    name: str
    kind: str  # chat, mail, issues
    driver: str | None
    settings: dict[str, Any]
    persons: tuple[str, ...]
    group: str | None


@dataclass(frozen=True)
class Observability:
    receivers: dict[str, Receiver]
    digest: dict[str, Any] | None
    relay: str | None  # the mail relay, host:port
    runbook_base: str | None
    retention: dict[str, Any]
    dashboard_roles: dict[str, str]  # dashboard role -> identity group
    packs: dict[str, dict[str, Any]]  # rule pack id -> bound params
    diag: dict[str, Any]  # {identities: login -> {nouns}}, validated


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
    virt: Virt
    backups: Backups
    persons: dict[str, Person]
    maintenance: Maintenance | None
    observability: Observability
    # policy.yml command_callers: account -> the group or segment its callers come from.
    command_callers: dict[str, Ref] = field(default_factory=dict)
    dns_records: tuple[dict[str, Any], ...] = ()  # declared public records
    dns_remove: tuple[dict[str, str], ...] = ()  # withdrawn public records, deleted where allowed
    # Derived views, memoised per loaded site; never part of equality.
    cache: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)
