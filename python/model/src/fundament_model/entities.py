"""The entities of the site model: what a site declares, as frozen dataclasses.

Declared entities only. Everything derived (addresses, names, rules, scrape
targets, mounts, DHCP options) is computed by the query layer and has its own
record types there; nothing here stores a value that can be derived.
"""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from fundament_secrets.routes import StoreConfig
from fundament_secrets.site import public_rel, site_key
from fundament_secrets.slots import Slot

# Vocabularies code selects on. Product-level, so they live here and not in a
# site; the catalogue holds what a site may extend (types, classes, hardware).
SEGMENT_ROLES = frozenset({"management", "internal", "guest", "backend", "vpn", "public",
                           "node-tunnel"})
# The segment roles a tunnel address sits on: a cloud VM's, a VPN client's.
TUNNEL_ROLES = ("vpn", "node-tunnel")
HOST_KINDS = frozenset({"machine", "container", "vm", "appliance", "device", "cloud_vm"})
GUEST_KINDS = frozenset({"container", "vm"})
INTERFACE_TYPES = frozenset({"ethernet", "bond", "bridge", "vlan", "wireguard", "ipsec",
                             "wireless"})
# An interface the host dials itself, with no NIC and no MAC behind it. On an
# appliance it is a VPN segment's gateway row; on a guest its node bridges nothing for it.
TUNNEL_TYPES = frozenset({"wireguard", "ipsec"})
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
# An IP protocol with neither ports nor ICMP types, in both families (an IPsec listener's ESP).
PLAIN_PROTOS = frozenset({"esp"})
PROTOS = PORT_PROTOS | frozenset(ICMP_FAMILY) | PLAIN_PROTOS
VDEVS = frozenset({"single", "mirror", "raidz1", "raidz2", "raidz3"})
POOL_KEYS = frozenset({"file", "prompt", "none"})
# The pool root properties a site sets; the cipher and the creation-only ones are the
# product's and refused here.
POOL_PROPERTIES = frozenset({"compression", "acltype", "xattr", "atime", "dnodesize", "sync",
                             "recordsize"})
FIXED_POOL_PROPERTIES = frozenset({"encryption", "keyformat", "keylocation", "casesensitivity",
                                   "normalization", "utf8only"})
DATASET_PROPERTIES = frozenset({"recordsize", "snapdir", "mountpoint"})
# Where a share mounted here gives the persons their homes: it names a homes parent.
HOME_PATH = "/home"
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
# A container image row names the source its parent's container manager boots: `template` for
# Proxmox (`pct`), `incus-image` for Incus. A VM takes any other kind.
CONTAINER_IMAGE_KINDS = frozenset({"template", "incus-image"})
IMAGE_KINDS = frozenset({"cloud", "appliance", "iso"}) | CONTAINER_IMAGE_KINDS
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
# The first host id of an unprivileged container's range where the node's /etc/subuid and
# /etc/subgid give it nothing else (pve-container, LXC's default for a guest without idmap lines),
# the size of that block, and the highest id a user namespace holds (4294967295 is (gid_t)-1).
PVE_ID_BASE = 100000
PVE_ID_BLOCK = 65536
ID_TOP = 4294967294
# ICMP message types a flow may narrow an ICMP endpoint to, in Aerleon's names.
ICMP_TYPES = frozenset({"echo-request", "echo-reply", "destination-unreachable",
                        "time-exceeded", "parameter-problem", "packet-too-big", "redirect",
                        "router-solicitation", "router-advertisement",
                        "neighbor-solicitation", "neighbor-advertisement"})
EGRESS = frozenset({"allow", "deny"})
INTERNET = "internet"  # the reserved flow target: every address outside the site's prefixes
# Flow targets the segment appliance alone matches: a multicast group on the source's own
# segment, a host name its firewall resolves.
MULTICAST = "multicast"
FQDN = "fqdn"
# The reserved source group the product reads for trusted admin sources (the jail's ignore
# list, the connection projection); its members are site data.
ADMIN_SOURCES = "admin-sources"
# fundament.linux: the reserved groups of sshd's remote forwarding: who keeps it, who never.
SSH_FORWARDING_OPEN = "ssh-forwarding-open"
SSH_FORWARDING_CLOSED = "ssh-forwarding-closed"
ACTIONS = frozenset({"allow", "deny", "reject"})  # deny drops silently, reject answers
ORDERS = ("early", "normal", "late")  # rule order classes, in rendering order
TLS_MODES = frozenset({"none", "acme", "internal-ca", "provider"})
# How an ACME certificate reaches its consumer: share and push derive, self is declared.
DELIVERIES = frozenset({"share", "push", "self"})
# `plain` (home-fix-a2): the segment carries the upstream in clear and the site accepts that;
# `none` is refused off a backend segment, `plain` passes unchanged.
UPSTREAM_TLS = frozenset({"none", "plain", "internal-ca", "insecure"})
RATE_CLASSES = frozenset({"general", "auth"})
AUTH_KINDS = frozenset({"oidc", "basic", "network"})
RECORD_TYPES = frozenset({"A", "AAAA", "CNAME", "MX", "TXT", "SRV", "CAA", "NS"})
RECORD_MODES = frozenset({"single", "multi"})
SHARE_PROTOCOLS = frozenset({"nfs", "smb"})
NFS_SEC = frozenset({"sys", "krb5", "krb5i", "krb5p"})
KERBEROS_SEC = NFS_SEC - {"sys"}
# site-ca: an NFS export's transport security, RPC-with-TLS through tlshd; `mtls` also
# authenticates the client by its certificate from the site CA.
XPRTSEC = frozenset({"none", "tls", "mtls"})
GROUP_TIERS = frozenset({"role", "entitlement", "builtin"})
PRESENCE = frozenset({"always", "on-demand", "ephemeral"})
# `outbound: fenced`: the host's outbound default is drop and it may open what a rendered
# flow from it states; absent, outbound is open.
FENCED = "fenced"
OUTBOUND = frozenset({FENCED})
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
COMMAND_AT = frozenset({"providers", "push-consumers", "seats"})
# Below this, ids belong to the distribution's system accounts and groups (adm, sudo).
FIRST_ID = 1000
# The product class every converged class implies: a host the product configures.
MANAGED = "managed"
# The one value of a class's `directory_client`.
NO_CLIENT = "none"
ACCESS_ALL = "all"  # the access key for every joined host
# A grant's `commands: [ALL]`: sudo's own, every command; alone in its list.
GRANT_ALL = "ALL"
# A grant's `hosts` entry for the derived infrastructure (people.infrastructure), beside classes.
INFRASTRUCTURE = "infrastructure"
FIRMWARE = frozenset({"efi", "bios"})


def memory_reserve_default(memory: int) -> int:
    """What a hypervisor keeps for itself where its row says nothing: 2 GiB for the
    system and a tenth of the memory, the ZFS ARC's default ceiling (Proxmox VE 8.1+)."""
    return 2048 + memory // 10
BMC_INTERFACE = "bmc"  # a BMC's own NIC: no OS sees it, its name is <owner>-bmc
ANY = "any"  # the reserved source group: every address, both families
# A catalogue command account's `from:` that leaves the callers to the site (policy.yml
# command_callers); reserved as a source group name so the two never read alike.
SITE_CALLERS = "site"
# A parameter's type; `map` is a table of name -> value (a static site's sites,
# a proxy's redirects), `record` a mapping of declared fields, each typed itself, `url`
# an https URL or empty (params.url_problem), `path` a canonical absolute path
# (params.path_problem).
PARAM_TYPES = frozenset({"str", "int", "bool", "list", "enum", "map", "record", "url",
                         "path", "rows"})
# The namespaces a catalogue slot may derive in, per kind of entry: a type's
# slot lives per provider host, per service or once per site; a class's per
# member host or once per site.
# `person`: one slot per enabled person and service of the type (the key holds
# `{service}`), in the scope of the service's providers.
TYPE_SLOT_NS = frozenset({"host", "service", "site", "person"})
CLASS_SLOT_NS = frozenset({"host", "site"})
PROVIDER_TYPES = frozenset({"public-dns", "acme", "web-hosting", "mesh", "offsite-backup",
                            "cloud",
                            # hosted-dir: a hosted directory read over LDAP, an external issuer
                            "hosted-ldap", "oidc-issuer",
                            # the site's one mail relay, mail_relay.py
                            "smtp-relay"})
# The acme provider's one key by which a site registers an account at its CA and agrees to the
# CA's terms (the rule: doc/adr, "a vendor's terms").
ACME_AGREEMENT = "register_account_and_agree_to_terms"
MIRROR_FAMILIES = frozenset({"debian", "rhel"})
# What a cloud provider account is for: service VMs, booked nodes, image bakes.
CLOUD_PURPOSES = frozenset({"service", "booking", "image"})
# The keepalive a node's tunnel peer sends, seconds: under any NAT's idle timeout.
NODE_KEEPALIVE = 25
# How a person logs in: by key, by password, by both, or not at all (a mail-only person).
LOGIN_METHODS = frozenset({"key", "password", "key+password", "none"})
# The people events a delivery takes part in.
DELIVERY_EVENTS = frozenset({"onboard", "offboard", "retire"})
DELIVERY_KEYS = frozenset({"login", "mail"})  # what a delivery addresses a person by
# A person's approval keys, one per purpose, and the key types the approval system certifies.
APPROVAL_PURPOSES = ("confirmed", "automatic", "delegation", "connection")
APPROVAL_KEY_TYPES = ("ssh-ed25519", "ecdsa-sha2-nistp256")
HBAC = frozenset({"enforced", "allow-all"})  # the directory's built-in allow-all rule
RP_PROTOCOLS = frozenset({"saml", "oidc"})  # an external relying party's protocol
REVOKE_BY = frozenset({"mail", "login"})  # what a consumer's session revoke addresses
# The task files that ask a holder what a person still holds (`leaver.ask`): the names under
# the identity collection's playbooks/tasks/leaver/.
LEAVER_ASKS = frozenset({"account", "approval_broker", "ca", "dashboards", "directory",
                         "directory_certificate", "hosted_directory", "idp", "key_files",
                         "scratch", "vpn"})
# The attribute on every realm client the product created: removal touches only those
# (decision 1, fixed product names).
MANAGED_MARKER = "fundament.managed"
# How a play target outside the converge gains root: not at all, sudo, sudo with a password.
BECOME = frozenset({"none", "sudo", "sudo-password"})
# The in-host converge's phases, in order; a profile row runs in one.
PHASES = ("os", "access", "identity", "storage", "service", "observe", "harden")
# The order hosts converge in; reboots run it backwards, the hypervisor tier never.
TIERS = ("appliance", "hypervisor", "identity", "storage", "shared", "client", "hub")
# The tiers a service type may place its providers in (appliance and hypervisor come from
# the host's kind and classes).
TYPE_TIERS = frozenset({"identity", "storage", "shared", "client", "hub"})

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
    fields: dict[str, ParamSpec] | None = None  # a record's fields
    # A url the role fetches signature-checked (meta/fundament.yml `signed`): http admitted
    # (decision 51).
    signed: bool = False
    role_only: bool = False  # a service type's required param the model never reads


# What runs a site role on its host. Its input is a controller path the runner writes, so the
# product's own roles that only the runner may start have one home here: no profile row names
# one (decision 70).
SITE_ROLE = "fundament.linux.site_role"
RUNNER_ROLES = frozenset({SITE_ROLE})


@dataclass(frozen=True)
class RoleSpec:
    """A role's parameters as its meta/argument_specs.yml declares them."""
    name: str  # the fully qualified role name
    params: dict[str, ParamSpec]
    # The options the row's binding alone sets (meta/fundament.yml `bound`): no level may.
    # Every other option any level sets, the host's own `params` first.
    bound: frozenset[str] = frozenset()
    # From the site's layer: it runs on its host through fundament.linux.site_role, never in
    # the controller child. `catalogue._merge` sets it; nothing guesses from a namespace.
    site: bool = False
    # A site role's option -> the key of a slot its host's class declares
    # (meta/fundament.yml `secrets`): a secret param, set by no level.
    secrets: dict[str, str] = field(default_factory=dict)
    # A required option -> what its refusal says a site states (meta/fundament.yml `unstated`),
    # for an input the site must state itself and that a bare "required" does not explain.
    unstated: dict[str, str] = field(default_factory=dict)

    @property
    def written(self) -> frozenset[str]:
        """The options no level may set: the binding's and the slots'."""
        return self.bound | frozenset(self.secrets)


@dataclass(frozen=True)
class CatalogueSlot:
    """A secret slot a catalogue entry declares, the namespace its ref derives in, the
    reader no role input shows (`slot_reads`) and, on a class's host slot, whether it derives
    for hosts with a `placement` alone or without one alone."""
    ns: str
    slot: Slot
    read_by: str | None = None
    placed: bool | None = None


@dataclass(frozen=True)
class EndpointSpec:
    name: str
    proto: str
    ports: PortRange | None  # None for ICMP
    icmp_types: tuple[str, ...] = ()  # an ICMP endpoint narrowed to these types; empty: all


@dataclass(frozen=True)
class Delivery:
    """What one people event does for a person, declared by the type that owns it."""
    name: str
    order: int
    needs: tuple[str, ...]  # deliveries that run before it
    params: dict[str, ParamSpec]  # set per profile and per person
    on: tuple[str, ...]  # onboard, offboard, retire
    keyed_by: str  # login or mail
    needs_mail: bool
    revoke_verifies: bool  # the offboard proves the revocation took
    origin: str = ""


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
    # {dump, guard?, load?, directory?, restore_point?}: a provider's state
    restore: dict[str, Any] | None
    # A provider is the site's directory (no local users): {users, groups}, its user and
    # group containers under the base DN.
    directory: dict[str, str] | None = None
    grants: dict[str, Grant] = field(default_factory=dict)
    command_accounts: dict[str, CommandAccount] = field(default_factory=dict)
    accounts: dict[str, Account] = field(default_factory=dict)
    entitlements: dict[str, Entitlement] = field(default_factory=dict)
    deliveries: dict[str, Delivery] = field(default_factory=dict)
    observability: Contribution | None = None
    persons: bool = False  # a provider serves every enabled person (an SMB passdb)
    own_auth: bool = False  # authenticates its own users: `auth: none` is admissible
    trusts_proxy: bool = False  # reads the proxy's forwarded headers
    oidc_gate: bool = False  # its unit gates an `auth: oidc` publication on the serving host
    tier: str | None = None  # where its providers converge; None: derived (tier_of)
    sso: dict[str, Any] | None = None  # how a provider is an OIDC client of the IdP
    # The IdP engine's client rules: {reserved: ids, service_account_roles: roles}.
    clients: dict[str, tuple[str, ...]] | None = None
    publish_defaults: dict[str, Any] | None = None  # what every publication of it gets
    # A provider outside the realm talks TLS to the directory: the units restarted when the
    # realm CA's trust changes (ca_trust); None: the type reads no realm CA.
    realm_ca: tuple[str, ...] | None = None
    # The logins of the service that read user attributes over SSSD's InfoPipe.
    infopipe_readers: tuple[str, ...] = ()
    # Fronts publications: a publication's `via` names a service of this type.
    # The product's reverse-proxy and a site's own proxy type alike.
    proxy: bool = False
    # A resolver of the site: the product's resolver contract (who is handed it, the derived
    # flow, split DNS) holds for every type with this flag. The product's `dns` carries it
    # and is the one whose provider the product installs Unbound on.
    resolver: bool = False
    # Speaks plain HTTP only; published through a proxy service that terminates TLS,
    # never `via: self`, and no foreign source reaches it but through that proxy.
    tls_front: bool = False
    # Endpoints never published and never opened to a foreign source.
    private_endpoints: tuple[str, ...] = ()
    # The endpoints a consumer relation reaches (the realm's clients at the directory); None:
    # every endpoint.
    client_endpoints: tuple[str, ...] | None = None
    # Where a provider's server reads its certificate: {key, chain, reload}; None: the type
    # takes no delivered certificate (cert_receive).
    certificate: dict[str, Any] | None = None
    # Offers actions to agents: its name is the service name on the wire, a provider host
    # carries at most one service of it, and a binding names the groups whose agents use it.
    agents: bool = False
    # What the type gives a person who uses it, in the user's words (the user guide); None:
    # no user meets it.
    user_text: str | None = None
    # A param naming identity groups -> what a member may do, in the user's words.
    user_rights: dict[str, str] = field(default_factory=dict)
    # How a leaver's access at a provider is found and ended: {by, ask}, asked by the task
    # file `ask` with the person's login or mail, or {do}, the step a hand does. None: the
    # type keeps no user.
    leaver: dict[str, str] | None = None


@dataclass(frozen=True)
class KernelBlock:
    """One level's statement about the kernel; which fields a level may write: `machine`."""
    flavour: str | None = None  # a word of kernels.yml, or none: the kernel is left alone
    isolated_cpus: str | None = None  # logical CPU ids as isolcpus counts them, or none
    add: tuple[str, ...] = ()  # boot-line tokens, key or key=value
    remove: tuple[str, ...] = ()  # keys taken off the lower levels


@dataclass(frozen=True)
class HostClass:
    name: str
    description: str
    kinds: tuple[str, ...] | None  # None: any kind
    implies: tuple[str, ...]
    guests: bool  # a host of this class may carry containers and VMs
    profiles: tuple[str, ...]
    secrets: tuple[CatalogueSlot, ...]
    # The mapping form of `profiles`: family -> profiles, the family's or its `like`'s.
    os_profiles: dict[str, tuple[str, ...]] = field(default_factory=dict)
    grants: dict[str, Grant] = field(default_factory=dict)
    command_accounts: dict[str, CommandAccount] = field(default_factory=dict)
    accounts: dict[str, Account] = field(default_factory=dict)
    entitlements: dict[str, Entitlement] = field(default_factory=dict)
    observability: Contribution | None = None
    encrypted: bool = False  # its hosts install onto an encrypted layout
    presence: str | None = None  # always, on-demand, ephemeral: whether a host is expected up
    realm: bool = False  # carries the directory client: its hosts join a directory site's realm
    # `none`: its hosts run without the directory client, whatever another class implies
    # (people.without_directory_client)
    directory_client: str | None = None
    # slot key -> the `site/` ref its hosts' slots of that key point at, over site.yml
    # shared_slots
    shared_slots: dict[str, str] = field(default_factory=dict)
    kernel: KernelBlock | None = None  # fundament.linux.boot: flavour, cmdline
    site: bool = False  # `catalogue._merge` sets it: a site's class outranks a product's
    # The DNS service its hosts use, a `dns` service or a mesh provider with `dns`.
    resolver: str | None = None
    outbound: str | None = None  # `fenced`: see FENCED


@dataclass(frozen=True)
class OnboardNic:
    """intake: an onboard port by its MAC's offset from the BMC's, the one NIC fact a BMC
    does not report; `uplink` marks the port the OS leases on."""
    offset: int
    name: str
    description: str | None
    uplink: bool


@dataclass(frozen=True)
class HardwareProfile:
    name: str
    manufacturer: str
    model: str
    description: str
    firmware: str
    tpm: bool
    bmc: dict[str, Any] | None  # {protocol, sensors, serial_field}
    memory: int | None  # MiB
    # MiB the host keeps for itself (OS, ARC): the row's, else MEMORY_RESERVE_DEFAULT of its memory
    memory_reserve: int | None
    cores: int | None
    wol: bool  # the board wakes on LAN
    consoles: tuple[str, ...]  # serial consoles the board offers, first the preferred
    bios: dict[str, Any]  # settings the board requires; a host's BIOS policy never contradicts
    params: dict[str, Any] = field(default_factory=dict)  # <role>.<option> -> value
    cpu: str | None = None  # the cpus.yml row: values that follow the CPU, not the board
    gpu: dict[str, str] | None = None  # {vendor, driver}
    modules: tuple[str, ...] = ()  # out-of-tree NIC driver modules the board needs
    kernel: KernelBlock | None = None  # fundament.linux.boot: cmdline
    onboard_nics: tuple[OnboardNic, ...] = ()  # intake: the board's ports by MAC offset


@dataclass(frozen=True)
class Cpu:
    """A CPU boards share: values per CPU, not per board."""
    name: str
    model: str
    cores: int
    base_mhz: int
    params: dict[str, Any]  # <role>.<option> -> value
    kernel: KernelBlock | None = None  # fundament.linux.boot: isolated_cpus, cmdline


@dataclass(frozen=True)
class ProfileRow:
    """One row of the profile table: a role a profile runs, in one phase."""
    profile: str
    role: str
    phase: str
    tags: tuple[str, ...]
    when: str | None  # a predicate; None: always
    after: tuple[str, ...]  # roles this row follows on the same host
    why: str | None  # the reason for `after`
    # The bindings (bind_<name>) that supply its model-derived inputs; a site
    # role's row may list several, each key from exactly one of them.
    bind: tuple[str, ...]
    position: int  # product rows in file order, then site rows
    os: tuple[str, ...] = ()  # the families it runs on, refused elsewhere; empty: any
    # A lifecycle action's inputs: projected like a row's, run by its playbook, never by the
    # converge.
    action: bool = False


@dataclass(frozen=True)
class OsDefinition:
    """An operating system by the key a host writes; its media are `Image` rows."""
    name: str
    family: str
    release: str  # the distribution's own number, at the precision it promises
    variant: str | None = None
    # Its strongSwan provides ML-KEM, so an IKEv2 responder on it may offer the hybrid exchange
    # (fundament.network.ikev2_responder). Stated where the OS's own package does, never from a
    # release number: no OS of the product does today.
    ike_ml_kem: bool = False
    site: bool = False  # `catalogue._merge` sets it: the site's own statement


@dataclass(frozen=True)
class OsFamily:
    name: str
    collection: str | None  # the shipped collection supporting it; None: none ships
    distributions: tuple[str, ...]  # what a host of it may report as its distribution fact
    like: str | None = None  # a product family with a collection; only on a site's family
    also_runs: tuple[str, ...] = ()  # roles whose rows' `os` the site lifts for this family
    site: bool = False  # `catalogue._merge` sets it: the site's own statement


@dataclass(frozen=True)
class Catalogue:
    service_types: dict[str, ServiceType]
    classes: dict[str, HostClass]
    hardware: dict[str, HardwareProfile]
    roles: dict[str, RoleSpec] = field(default_factory=dict)
    cpus: dict[str, Cpu] = field(default_factory=dict)
    phases: tuple[str, ...] = ()
    profiles: dict[str, tuple[ProfileRow, ...]] = field(default_factory=dict)
    profile_descriptions: dict[str, str] = field(default_factory=dict)  # a site's may lack one
    # Class values of role options: the product's (product classes), the site's (any class)
    # and, in a part's load, the part's (`parts/<name>.yml classes`), each level above the one
    # before.
    class_params: dict[str, dict[str, Any]] = field(default_factory=dict)
    site_class_params: dict[str, dict[str, Any]] = field(default_factory=dict)
    part_class_params: dict[str, dict[str, Any]] = field(default_factory=dict)
    os_families: dict[str, OsFamily] = field(default_factory=dict)
    os_definitions: dict[str, OsDefinition] = field(default_factory=dict)


@dataclass(frozen=True)
class PolicyModes:
    """site.yml `policy`: how the implicit flows of a kind (a derived flow's origin) apply.
    `auto` renders them, `check` and `manual` render none and report what lacks a flow.
    `mode` None: each kind takes its product default (derived.DEFAULT_MODES)."""
    mode: str | None = None
    kinds: dict[str, str] = field(default_factory=dict)  # kind -> mode where it differs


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
    # cli-iface: the exact product release the site runs on; the CLI refuses another
    # unless the run asks for it (doc/converge/index.md).
    release: str
    # Where the controller runs: a segment or group inside `admin-sources`; `connection`
    # checks the rules from it, never from any member. None: no admin sources.
    controller: Ref | None = None
    # Domains a short name is also tried in, after the segments' zones and the base
    search: tuple[str, ...] = ()
    # A collections directory the sites of one repository share, relative to the
    # site (`../collections`); None: the site's own `collections/`.
    site_roles: str | None = None
    policy: PolicyModes = field(default_factory=PolicyModes)
    # The OS a managed host without `os` takes; None: every managed host states its own.
    default_os: str | None = None
    # A part's load: the name of the site whose `parts/<name>.yml` describes it, `name` being
    # the part's; None: a site.
    part_of: str | None = None
    # What the load found stated that the base domain derives (`domain.redundant_findings`).
    redundant: tuple[str, ...] = ()

    @property
    def key(self) -> str:
        """What the load's converge settings and run state go by: a part's is its site's
        key with its own name (`site_key`)."""
        if self.part_of is None:
            return site_key(self.name, self.base_domain)
        return site_key(self.part_of, self.base_domain, self.name)

    @property
    def store_key(self) -> str:
        """What the store goes by: the site's, a part's slots lying in its site's store."""
        return site_key(self.part_of or self.name, self.base_domain)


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
    gateway6: str | None  # the IPv6 router, link-local or on prefix6; wins over the derived one
    search: tuple[str, ...] | None  # zones a short name is tried in; None: the segment's own
    egress: str | None  # a routed segment's default toward the internet: allow or deny
    masquerade: bool  # a backend segment leaves through its gateway host by NAT
    portal: dict[str, Any] | None  # a guest segment's captive portal {zone, template, sso?}
    members: str | None = None  # a vpn segment's identity group
    # Clients reach their gateway appliance's resolver, time server and echo unasked
    gateway_access: bool = True
    # A pool a device leases (`pool: {provider, first, last}`), indices; the product
    # writes no DHCP server for it and keeps every attachment out of the range.
    pool: tuple[str, int, int] | None = None
    # The segment's router announces prefixes by RA; hosts on it autoconfigure
    slaac: bool = False
    note: str | None = None  # `notes`: for the handbook's reader; nothing converges from it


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
    # One host's address on one segment routed to the peer: `<host>/<segment>` (Ref address).
    addresses: tuple[str, ...] = ()
    # Instead of `endpoint`: one of the peer's public names, `<name>.<base domain>`, dialled as it
    # is, for a peer whose address is no model value (a cloud VM's).
    endpoint_name: str | None = None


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
    # network collection: an address without a segment (a 1:1 link, a host-only bridge)
    static: str | None = None
    # The segment a bridge carries for guests, the host holding no address on it
    carries: str | None = None
    # A bridge pins its MAC to a port beneath it, so the address survives a bond
    # failover; None: the kernel's choice (the first port that joins)
    mac_from: str | None = None
    # The operator's acknowledgement that this NIC's MAC is on one other host too
    # (a licence hostid on two L2 domains), and the reason; never a default
    shared_mac: bool = False
    why: str | None = None
    # A field port with an isolated foreign device behind it: a flow to the class's field
    # interfaces passes it by, so only a row to this interface admits anything there.
    sealed: bool = False


@dataclass(frozen=True)
class ExtraName:
    name: str  # relative to the base domain, or to the segment's zone where `zoned`
    at: str | None
    retired: bool  # kept so it is never handed out again; answered by nobody
    public: bool  # also a public record; the name sits at a public segment
    # home-fix-a2: the name lands under the zone of its attachment's segment, like the
    # attachment's own name; off, it lands under the base domain (a realm's CA name).
    zoned: bool = False
    # The public name a VPN client dials, on an appliance with more than one.
    vpn: bool = False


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
class Candidate:
    """One combination a placement accepts: an instance type in a region of the provider."""
    instance_type: str
    location: str


@dataclass(frozen=True)
class CloudPlacement:
    """Where a cloud VM is booked; its public address is the provider's, never stored."""
    provider: str  # a cloud provider of site.yml
    account: str
    instance_type: str  # one combination, or empty where candidates are stated
    location: str  # a region of the provider, or auto; empty where candidates are stated
    spot: bool
    image: str | None  # a provider image by name
    template: str | None  # or the newest registry row of this family
    os_volume: int  # GiB
    description: str | None
    instance_name: str  # the provider's name for it: the host name unless an A/B slot
    # The site's order of preference, first row preferred, instead of one type and location.
    candidates: tuple[Candidate, ...] = ()

    @property
    def rows(self) -> tuple[Candidate, ...]:
        """Every combination an order may take, in the site's order: the one stated, or the list."""
        return self.candidates or (Candidate(self.instance_type, self.location),)


@dataclass(frozen=True)
class RoamingUplink:
    """A travelling node's egress uplink: whatever appears, taken on site, never a model value
    per venue."""
    wired: bool  # any USB Ethernet port or tether but the home ports
    wireless: bool  # any radio, its network joined on site
    away: bool  # the home default route's bridge releases its port to the wired match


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
    params: dict[str, Any] = field(default_factory=dict)  # <role>.<option> -> per-host value
    # A play target outside the converge: the login the product does not own, the
    # carrier it is reached through. Only on a host without the managed class.
    login: dict[str, Any] | None = None  # {user, become, requiretty}
    reach: str | None = None  # the carrier host
    parked: bool = False  # kept in the model, reached by no converge
    # In the model and its derived sets, not installed yet: no run reaches it, and nothing a
    # run does for another host (a scrape, a pull) takes it in; removing the word installs it.
    planned: bool = False
    cloud: CloudPlacement | None = None  # a cloud_vm's booking
    # An OS definition's key: the host file's, on a managed host without one the site's
    # `default_os`; None: only on a host without `managed`.
    os: str | None = None
    os_defaulted: bool = False  # `os` is the site's `default_os`, not the host file's
    kernel: KernelBlock | None = None  # fundament.linux.boot: every field
    # The host whose serial port this host's console hangs on; a recorded relation,
    # rendered by nothing.
    console_via: str | None = None
    # The DNS service the host uses, a `dns` service or a mesh provider with `dns`;
    # None: its classes', else every `dns` service the host reaches (servers.resolvers).
    resolver: str | None = None
    # The host's name in the realm where it is not its name on the attachment the
    # realm reaches it on (`query.realm_name`); `reenrol`: a principal that differs from the
    # model's name is unenrolled and joined again, not refused.
    realm_name: str | None = None
    reenrol: bool = False
    # intake: the vendor's carton serial (the factory login's key) and the board's own.
    serial: str | None = None
    board_serial: str | None = None
    note: str | None = None  # `notes`
    roaming_uplink: RoamingUplink | None = None
    # A Proxmox node that holds a subscription: its key is the host's slot, and the node reads
    # the enterprise repository instead of the free one. Money is the site's to state.
    subscription: bool = False
    outbound: str | None = None  # `fenced`: see FENCED; None: its classes', else open
    # The part of the site the host file belongs to (`part: <name>`): the site's load leaves
    # the host out, that part's load takes it; None: the site's own.
    part: str | None = None
    # In a part's load: a machine of the site that travels to the part, a device here that
    # the site converges; a guest of the site the part runs a twin of, converged here.
    travelling: bool = False
    twin: bool = False

    @property
    def reached(self) -> bool:
        """Whether a run may reach the host: neither parked nor planned. A device is no host
        of a run by its kind."""
        return not (self.parked or self.planned)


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
    # Who may come through: segments, foreign rows and source groups, or the group `any` alone.
    sources: tuple[Ref, ...]
    # net-rest: further segments the appliance takes the published address on, each on its
    # own interface, so clients there reach the listener at the same address and port.
    entries: tuple[str, ...] = ()


@dataclass(frozen=True)
class NetworkAuth:
    """`auth: {network: {segments, foreign, mesh}}`: who reaches a publication, by source
    prefix; segments of the site, foreign rows of `policy.yml` and mesh providers (their
    `prefix`), at least one of them."""
    segments: tuple[str, ...]
    foreign: tuple[str, ...] = ()
    mesh: tuple[str, ...] = ()


@dataclass(frozen=True)
class Publication:
    """A service published under names: through a proxy service, or by itself."""
    names: tuple[str, ...]  # relative to the base domain; the first is canonical
    aliases: tuple[str, ...]  # redirect to the canonical name
    via: str  # a reverse-proxy service, or `self`
    path: str | None  # a subpath under the names
    endpoint: str  # the upstream endpoint
    upstream_tls: str
    # (none, None) | (oidc, groups) | (basic, slot) | (network, NetworkAuth)
    auth: tuple[str, Any]
    rate_limit: str | None
    locations: tuple[dict[str, Any], ...]  # {path, return}
    listen: str | None  # bind to the proxy's address on this segment only
    hidden: bool  # left off the landing page
    default: bool  # the proxy's single purpose
    port: int | None = None  # the proxy's port for it alone; None: its https endpoint's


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
    unstated: tuple[str, ...] = ()  # the type's `role_only` params the binding leaves out
    note: str | None = None  # `notes`


@dataclass(frozen=True)
class Ref:
    """A reference by kind: group, segment, host, service, class, internet, foreign, interface
    (name `<host>/<interface>`), class-interface (`<class>/<role>`), multicast (a group
    address), fqdn (a host name), or portal (a segment whose captive portal signed the client
    in)."""
    kind: str
    name: str


# A flow target: every interface of one role on the hosts of one class (name `<class>/<role>`).
CLASS_INTERFACE = "class-interface"


# Where a flow renders: on the segment appliance, on the hosts' own firewalls.
AT_ROUTER = "router"
AT_HOST = "host"
FLOW_PLACES = (AT_ROUTER, AT_HOST)


@dataclass(frozen=True)
class Foreign:
    """Prefixes that are no segment of the site, named so a flow or a forward can."""
    name: str
    prefixes: tuple[Any, ...]  # IPv4 and IPv6 networks
    description: str | None = None


@dataclass(frozen=True)
class FlowPort:
    """What a flow to a segment or a foreign row narrows to: one protocol and port."""
    proto: str
    ports: PortRange | None  # None for ICMP
    icmp_types: tuple[str, ...] = ()


@dataclass(frozen=True)
class SourceGroup:
    name: str
    segments: tuple[str, ...]  # a VPN pool is a segment too
    hosts: tuple[str, ...]
    groups: tuple[str, ...]
    note: str | None = None  # `notes`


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
    category: str | None = None  # `fundament doc` draws a diagram per category
    origin: str | None = None  # None: declared; else what the model derived it from
    # A derived flow narrows its target: to these providers, endpoints and segments.
    hosts: tuple[str, ...] | None = None
    endpoints: tuple[str, ...] | None = None
    segments: tuple[str, ...] | None = None
    at: tuple[str, ...] = FLOW_PLACES
    ports: tuple[FlowPort, ...] = ()  # empty: every port
    # `notes`: for the handbook's reader; `description` is the rule's comment on the firewall
    note: str | None = None


@dataclass(frozen=True)
class Group:
    name: str
    tier: str
    description: str
    watch: bool = False  # membership is a security decision: reported and alerted on
    gid: int | None = None  # required for a group local users need; a pin on a directory
    holds: tuple[str, ...] = ()  # a role's: the entitlement-tier groups every holder has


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
    hbac: str | None = None  # enforced or allow-all; required on a directory site
    # The domain of a member's realm name where the realm reaches it on a
    # segment without a zone (`<host>.<domain>`); None: such a member has none and is refused.
    domain: str | None = None


@dataclass(frozen=True)
class Grant:
    """A privilege rule: who may run which commands as whom, on which hosts."""
    name: str
    description: str
    group: str | None
    account: str | None
    commands: tuple[str, ...]
    runas: str  # a user, or any
    options: tuple[str, ...]  # sudo Defaults settings, verbatim
    hosts: tuple[str, ...] | None  # classes; None: every host
    origin: str | None = None  # the catalogue entry that contributes it; None: the site's


@dataclass(frozen=True)
class Effect:
    """What an entitlement brings its holders on a host: one entry of its `brings`."""
    kind: str  # a key of entitlements.EFFECTS
    value: Any  # the kind's value as its parser returns it; `right`: the right's name


LIMIT_KEYS = ("rtprio", "nice", "memlock")


@dataclass(frozen=True)
class Limits:
    """The resource limits a `limits` effect raises for its group; None: not stated."""
    rtprio: int | None = None
    nice: int | None = None
    memlock: int | str | None = None  # KiB, or `unlimited`

    def stated(self) -> dict[str, int | str]:
        return {k: v for k in LIMIT_KEYS if (v := getattr(self, k)) is not None}

    def __str__(self) -> str:
        return ", ".join(f"{k} {v}" for k, v in self.stated().items())


@dataclass(frozen=True)
class Entitlement:
    """A right held person by person, declared once: the group that stands for it and what it
    brings on the hosts it applies to."""
    name: str
    description: str
    brings: tuple[Effect, ...]
    group: str | None = None  # None: the product's `ent-<name>`; a site states its own
    hosts: tuple[str, ...] | None = None  # a site entitlement's classes; None: by origin
    origin: str | None = None  # the catalogue entry that contributes it; None: the site's
    at: str | None = None  # a catalogue one's anchor role: delivered where it runs, not by origin
    user_text: str | None = None  # what a holder gets, in the user's words (the user guide)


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
    home: str | None  # the account's home directory; None: none
    unattended: bool
    secrets: dict[str, str] = field(default_factory=dict)  # slot key -> the ref it points at
    uid: int | None = None  # required for a local service or shared account
    known_by: str | None = None  # the group that knows a shared account's password
    origin: str | None = None  # the catalogue entry that contributes it; None: the site's


@dataclass(frozen=True)
class CommandAccount:
    """A local account that exists to receive one forced command over SSH (decision 29)."""
    name: str
    command: str
    # Who may call: {type} the providers of a service type; None in the catalogue for
    # `from: site`, which command_blocks replaces with the site's group or segment.
    source: Ref | None
    expiry_days: int
    at: str  # providers (of the entry's type or members of its class), push-consumers or seats
    origin: str  # the catalogue entry that declares it
    grant: str | None = None  # a grant of the same block for the privilege its command needs


@dataclass(frozen=True)
class PersonKey:
    key: str  # an SSH public key line
    verified_on: str | None  # the date its owner compared it in person; recorded, not proven


@dataclass(frozen=True)
class MacBackup:
    """A person whose Mac is backed up at the site's off-site provider (the provider's
    `person_backups`): the bound key's public half once `person enrol` has written it, and,
    where the provider names its accounts (an sftp-box), the person's account there."""
    key: str | None = None
    account: str | None = None


@dataclass(frozen=True)
class Person:
    login: str
    given: str
    family: str
    display: str  # "given family" unless stated
    mail: str | None
    uid: int | None
    key_rows: tuple[PersonKey, ...]
    root: bool  # may log in as root (break-glass)
    groups: tuple[str, ...] | None  # memberships, only where there is no directory
    enabled: bool
    secrets: dict[str, str] = field(default_factory=dict)  # slot key -> the ref it points at
    login_method: str = "key"  # key, password, key+password, none
    profile: str | None = None  # None: people.default_profile
    quotas: dict[str, str] = field(default_factory=dict)  # home, offsite
    deliveries: dict[str, dict[str, Any]] = field(default_factory=dict)  # delivery -> params
    left: str | None = None  # the departure date; set exactly when not enabled
    # purpose -> key, all of APPROVAL_PURPOSES or none; read by no login path
    approval_keys: dict[str, PersonKey] = field(default_factory=dict)
    note: str | None = None  # `notes`
    mac_backup: MacBackup | None = None  # None: no Mac of theirs is backed up by the site

    @property
    def keys(self) -> tuple[str, ...]:
        return tuple(k.key for k in self.key_rows)

    @property
    def gecos(self) -> str:
        return self.display


@dataclass(frozen=True)
class PersonProfileSpec:
    """A person profile (people.yml): what onboarding gives a person of this kind."""
    name: str
    description: str
    groups: tuple[str, ...]  # one role group plus entitlements, seeded once
    deliveries: dict[str, bool]  # every active delivery, on or off
    quotas: dict[str, str]
    params: dict[str, dict[str, Any]]  # delivery -> params


@dataclass(frozen=True)
class RetiredUid:
    uid: int
    login: str
    retired_on: str


@dataclass(frozen=True)
class People:
    default_profile: str | None = None
    retention_days: int | None = None  # a leaver's data is kept this long before retire
    recovery_max_hours: int | None = None  # an open recovery window alerts after this
    retired_uids: tuple[RetiredUid, ...] = ()
    profiles: dict[str, PersonProfileSpec] = field(default_factory=dict)


@dataclass(frozen=True)
class RelyingParty:
    """An external party the IdP issues tokens or assertions to; its id is the party's."""
    name: str
    protocol: str  # saml or oidc
    client_id: str
    acs: str | None
    entity_id: str | None
    name_id: str | None
    signed_requests: bool
    attributes: tuple[dict[str, str], ...]  # {name, source}
    groups: tuple[str, ...] | None  # None: all
    redirect_uris: tuple[str, ...] = ()  # an oidc party's allowed redirects


@dataclass(frozen=True)
class Certificate:
    """A server certificate the directory's CA issues and the store holds (identity)."""
    name: str
    cn: str  # the host principal's FQDN, also the certificate's only name


@dataclass(frozen=True)
class Identity:
    groups: dict[str, Group]
    access: dict[str, tuple[str, ...]]  # class (or `all`) -> groups that may log in
    realm: Realm | None = None
    grants: dict[str, Grant] = field(default_factory=dict)
    accounts: dict[str, Account] = field(default_factory=dict)
    relying_parties: dict[str, RelyingParty] = field(default_factory=dict)
    certificates: dict[str, Certificate] = field(default_factory=dict)
    entitlements: dict[str, Entitlement] = field(default_factory=dict)  # the site's own
    entitlement_groups: dict[str, str] = field(default_factory=dict)  # a catalogue one -> group
    # A catalogue one -> the site's limits values, over the product's key by key.
    entitlement_limits: dict[str, Limits] = field(default_factory=dict)


@dataclass(frozen=True)
class ZfsPool:
    name: str
    host: str
    layout: dict[str, Any] | None  # {vdev, drives}; None: the pool exists, made by hand
    options: dict[str, Any]  # creation options: ashift
    properties: dict[str, Any]  # the root's site-set properties
    key: str  # file (from the store), prompt (a hand after every boot) or none
    snapshots: str | None  # the snapshot policy of every dataset without its own
    zpool: str = ""  # its name on the host; the site-unique key unless stated
    snapshot_root: bool = False  # sanoid takes the whole tree, backed up or not


@dataclass(frozen=True)
class MountRow:
    """A directory mounted into a host: from a dataset (`datasets[].mounts`) or
    from a share's mount on the guest's parent (`shares[].binds`)."""
    host: str
    path: str
    slot: int | None  # a pinned mount number (`mpN`); None: the role keeps the live one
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
    snapshot_root: bool = False
    scratch: Scratch | None = None  # nfs-scratch: the per-user scratch area of the NAS


# nfs-scratch: a NAS dataset of per-user directories holding rebuildable tool state.
@dataclass(frozen=True)
class Scratch:
    quota: int  # bytes per person, a ZFS userquota
    compression: str
    dedup: bool  # on this dataset only; needs OpenZFS 2.3 (fast dedup)
    dedup_table_quota: str | None  # the pool's: auto, none or bytes; with dedup only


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
    device: str | None  # the disk to set the volume up on, instead of the search
    type: str | None = None  # a cloud host's data volume type, the provider's name
    mounts: tuple[MountRow, ...] = ()  # directories of it handed to the host's guests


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
    xprtsec: str = "none"  # nfs only: XPRTSEC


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
    os: str | None  # an OS definition's key; None: a vendor image of an unmanaged guest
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
    master: str  # the node that creates the cluster; every other member joins it
    link: str  # the segment corosync runs on
    ha: bool
    # The host that provides the cluster's qnetd service, on the link; None: no
    # quorum device.
    quorum_device: str | None
    # The name pvecm and corosync know, which a live cluster may spell otherwise than
    # its key (case included); the key by default.
    cluster_name: str = ""


# A hypervisor's own guest backup (vzdump), virt.yml `guest_backups`.
BACKUP_MODES = frozenset({"snapshot", "suspend", "stop"})
BACKUP_COMPRESSION = frozenset({"zstd", "gzip", "lzo", "none"})
# The retention keys the tool's prune-backups takes, in its spelling.
BACKUP_KEEP = ("last", "hourly", "daily", "weekly", "monthly", "yearly")
# What a dump storage holds beside dumps; the tool's content names.
STORAGE_CONTENT = frozenset({"backup", "iso", "vztmpl", "snippets", "images", "rootdir"})


@dataclass(frozen=True)
class GuestBackup:
    name: str  # the job's id on the hypervisor
    host: str  # the node that holds the job: a cluster's master, or a standalone node
    storage: str  # an NFS share of storage.yml, or a `dir` storage of virt.yml
    schedule: str  # the tool's calendar grammar
    keep: dict[str, int]  # BACKUP_KEEP keys
    guests: str | None  # `all`, or None where classes or hosts select
    classes: tuple[str, ...]
    hosts: tuple[str, ...]
    exclude: tuple[str, ...]  # guests left out of `all`
    mode: str
    compress: str
    mail: str | None  # who hears of a failed run
    bandwidth: int | None  # KiB/s; None: the tool's default
    content: tuple[str, ...]  # what a share-backed storage holds
    # Ids of the hypervisor's guests the model does not hold, left out of `all`.
    exclude_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class Virt:
    storages: dict[str, PveStorage]
    images: dict[str, Image]
    clusters: dict[str, Cluster]
    guest_backups: dict[str, GuestBackup] = field(default_factory=dict)


@dataclass(frozen=True)
class CloudTemplate:
    """A bookable image in the registry: what a node of these families boots."""
    provider: str
    families: tuple[str, ...]
    name: str  # the provider's image name
    version: str | None
    region: str | None  # None: every region
    note: str | None


@dataclass(frozen=True)
class Estate:
    """One booking deployment: the service that books nodes, their tunnel and anchor."""
    name: str
    booking: str  # a cloud-booking service
    standby: str | None  # the cold standby host
    provider: str
    account: str
    service_id: str
    node_class: str
    families: tuple[str, ...]
    warm: dict[str, int]  # {warm, per_pair, max}
    concurrency: int
    poll_seconds: int
    retention_days: int
    max_wait_ceiling: int  # days
    notify: str  # the receiver
    group: str  # who may book and log in; its gid is the nodes' group
    tunnel: str  # a node-tunnel segment
    anchor: str  # a node-anchor service
    endpoint: str  # the anchor's public name, relative to the base domain
    zone: str  # the label instance names live under
    automation_keys: bool
    # The host holding the node tunnel's second row (the WireGuard management
    # peer): the booking host or its standby; None: the booking host.
    management_peer: str | None = None


@dataclass(frozen=True)
class Cloud:
    templates: tuple[CloudTemplate, ...] = ()
    estates: dict[str, Estate] = field(default_factory=dict)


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
    account: str | None = None  # its login; else the provider's own `account`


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
    # {host, schedule, timeout, stale_after, sources, lock_wait}: another host proves the entry's
    # restic repository from the store's secrets alone (`fundament-backup cold-restore`).
    cold_restore: dict[str, Any] | None = None


@dataclass(frozen=True)
class Backups:
    defaults: dict[str, Any]
    repositories: dict[str, Repository]
    pool_classes: dict[str, PoolClass]
    entries: dict[str, BackupEntry]
    # procession's Linux archive per architecture, {path, url, sha256}; none stated: empty.
    preserve_release: dict[str, dict[str, str]] = field(default_factory=dict)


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
class VulnerabilityAck:
    """An entry of vulnerabilities.yml: a known vulnerability the site accepts until a date,
    bound to the scanner as an ignore rule while it holds."""
    id: str  # the advisory id the scanner reports or aliases (CVE-, GHSA-, USN-, ...)
    targets: tuple[str, ...]  # hosts or product artifacts; empty: every target
    package: str | None  # the package name as the scanner reports it; None: any
    reason: str  # one Markdown paragraph
    since: date
    until: date  # the last day it holds


@dataclass(frozen=True)
class Receiver:
    name: str
    kind: str  # chat, mail, issues
    driver: str | None
    settings: dict[str, Any]
    persons: tuple[str, ...]
    group: str | None
    # A chat receiver's chat server where it is not the site's one: another chat service of
    # the site, a host name outside it, or `none` (`chat.bot_server`).
    server: str | None = None


@dataclass(frozen=True)
class Observability:
    receivers: dict[str, Receiver]
    digest: dict[str, Any] | None
    runbook_base: str | None
    retention: dict[str, Any]
    dashboard_roles: dict[str, str]  # dashboard role -> identity group
    packs: dict[str, dict[str, Any]]  # rule pack id -> bound params
    diag: dict[str, Any]  # {identities: login -> {nouns}}, validated


@dataclass(frozen=True)
class NamePools:
    """intake: names.yml, the ordered pools a new machine's name is drawn from and the
    retired names with where each went. In use and parked derive from the hosts."""
    pools: dict[str, tuple[str, ...]]
    retired: dict[str, str]  # name -> where it went
    default: str | None  # the pool `names next` draws from; None: the first


@dataclass(frozen=True)
class Part:
    """`parts/<name>.yml` of a site: what makes a part of it that travels, as a part's load
    holds it. The rows the file states in the form of a site file (`segments`, `attachments`,
    `services`, `storage`, `virt`, `policy`) are parsed into the part's `Site`, not kept
    here."""
    name: str
    site: str  # the site that holds it
    node: str  # the part's host that carries its twins
    twins: tuple[str, ...] = ()  # guests of the site the part runs a twin of
    twin_storage: str | None = None  # their root disks' storage; None: the node's default
    twin_notes: dict[str, str] = field(default_factory=dict)  # a twin's note here
    classes: tuple[str, ...] = ()  # `travels`: the classes whose machines travel
    offset: int = 0  # `travels`: a travelling machine's index here is its own plus this
    ranges: dict[str, str] = field(default_factory=dict)  # segment of the site -> prefix here
    tag_offset: int = 0  # `ranges`: a ranged segment's VLAN tag is the site's plus this
    homes: tuple[str, ...] = ()  # the logins whose homes are sent before departure
    # Where the controller runs in the part, as site.yml `controller`; None: the site's.
    controller: Ref | None = None
    shares: tuple[str, ...] = ()  # the site's shares the part serves from its twins
    not_needed: dict[str, str] = field(default_factory=dict)  # service of the site -> why not
    # What only the two loads together can say, kept as lines: the part's load holds no
    # host or address of its site to say it from.
    findings: tuple[str, ...] = ()


def is_resolver(site: Site, service: Service) -> bool:
    """The service is a resolver of the site: its type says `resolver`, the product's `dns`
    or a site's own."""
    stype = site.catalogue.service_types.get(service.type)
    return stype is not None and stype.resolver


def public_file(site: Site, ref: str) -> str:
    """Where a slot's public half lies under the site's directory, as a finding names it: a
    part's in its own directory of `public/`."""
    return f"{public_rel(site.part.name if site.part is not None else None)}/{ref}.pub"


def site_option(site: Site) -> str:
    """The ` --site` option of a command a finding names, with a leading space: none for a
    site, which a command finds from the working directory; a part is named as it is from
    the site's directory."""
    return "" if site.part is None else f" --site ./{site.part.name}"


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
    # policy.yml implicit_off: derived flows the site switched off by name.
    implicit_off: tuple[str, ...] = ()
    dns_records: tuple[dict[str, Any], ...] = ()  # declared public records
    dns_remove: tuple[dict[str, str], ...] = ()  # withdrawn public records, deleted where allowed
    cloud: Cloud = field(default_factory=Cloud)
    people: People = field(default_factory=People)
    vulnerabilities: tuple[VulnerabilityAck, ...] = ()  # vulnerabilities.yml
    # Check findings of the load (decision 43), one line each; `load_site` fills them. A
    # converge refuses a target for some of them only (doc/model/findings.md).
    findings: tuple[str, ...] = ()
    # The automation key's public half (public/site/automation-key.pub), one key line; None
    # where the store has not written it yet.
    automation_public: str | None = None
    # Each estate's node login key, the public half (public/site/estate/<name>/node-key.pub);
    # no entry where the store has not written it yet. The image bakes it.
    node_keys: dict[str, str] = field(default_factory=dict)
    # Command account -> its key's public half (public/account/<name>/ssh-key.pub).
    account_public: dict[str, str] = field(default_factory=dict)
    # Cluster member -> the public half of its cluster key
    # (public/host/<name>/cluster-key.pub), root's identity toward the other members and
    # the quorum device; managed host -> the public half of its SSH host key
    # (public/host/<name>/ssh-host-key.pub), a known_hosts line's key part. No entry where
    # the store has not written the file yet.
    cluster_keys: dict[str, str] = field(default_factory=dict)
    host_key_public: dict[str, str] = field(default_factory=dict)
    # (host, wireguard interface) -> the public half of its private key
    # (public/host/<name>/wireguard-<interface>.pub), the key a peer lists it by. No entry
    # where the store has not written the file yet.
    wireguard_public: dict[tuple[str, str], str] = field(default_factory=dict)
    # A carrier of play targets with site rows -> the public half of its carrier key
    # (public/host/<name>/carrier-key.pub), which each target's login authorizes.
    carrier_keys: dict[str, str] = field(default_factory=dict)
    # The realm CA (public/realm-ca.pem), each certificate's DER as one base64 string; None
    # where the site holds no such file. The bindings that need it refuse without.
    realm_ca: tuple[str, ...] | None = None
    # site-ca: the site CA's public halves the store writes, the X.509 certificate (PEM,
    # public/site/ca/x509.pub) and the SSH CA key line (public/site/ca/ssh.pub); None where
    # the store has not written them yet.
    site_ca_cert: str | None = None
    ssh_ca_public: str | None = None
    # The VPN CA's certificate (public/site/ca/vpn.pub), the root of persons' VPN
    # certificates; None where the store has not written it.
    site_ca_vpn: str | None = None
    # step-ca: the online signer's certificate (public/site/ca/intermediate.pub), under the
    # VPN CA, written by fundament.core.site_ca_sign when it mints the signer; None until then.
    site_ca_intermediate: str | None = None
    # The host certificates of the site CA that are revoked (public/site/ca/revoked.txt),
    # (decimal serial, UTC time) each; empty where the file is absent. revocations.py.
    revoked_host_certificates: tuple[tuple[str, str], ...] = ()
    # The approvals CA's key line (public/site/ca/approvals.pub) and the broker's signing
    # key's (public/service/<broker>/signing-key.pub); None until the store writes them.
    approval_ca_public: str | None = None
    broker_key_public: str | None = None
    # The commit time of the site commit a converge pins (UTC, `YYYY-MM-DDTHH:MM:SSZ`), given by
    # the runner to the inventory source; None outside a converge. A load reads no clock.
    as_of: str | None = None
    foreign: dict[str, Foreign] = field(default_factory=dict)  # policy.yml `foreign`
    names: NamePools = field(default_factory=lambda: NamePools({}, {}, None))  # intake
    # A part's load: its `parts/<name>.yml`; None: a site.
    part: Part | None = None
    # A site's load: the host files it left out, each with the part it belongs to. Names
    # alone, so that a command naming one says which part to name instead.
    part_hosts: dict[str, str] = field(default_factory=dict)
    # Derived views, memoised per loaded site; never part of equality, and never carried by
    # `replace`: a replaced field may change any of them.
    cache: dict[Any, Any] = field(default_factory=dict, init=False, compare=False, repr=False)
