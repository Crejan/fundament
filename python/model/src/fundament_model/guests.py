"""Guests as their node creates them: hardware, NICs, mounts, memory, cluster, connection."""

from __future__ import annotations

import ipaddress
from dataclasses import dataclass
from typing import Any, NamedTuple

from .derived import COMMAND_ORIGIN, rendered_flows
from .edge import CERT_MOUNT, certificate_share
from .entities import (
    CONTAINER_IMAGE_KINDS,
    MANAGED,
    TUNNEL_ROLES,
    TUNNEL_TYPES,
    Cluster,
    Host,
    Image,
    MountRow,
    Site,
    ZfsPool,
)
from .errors import ModelError
from .hostnet import carried_by, default_of
from .operations import presence
from .policy import routed_segments
from .query import (
    endpoint_segments,
    expand_classes,
    gateway,
    name_on,
    public_names,
    ssh_service,
)
from .resolve import Address, host_addresses, site_addresses
from .servers import verdict
from .sources import ref_sources
from .vpn import box_segments


class ContainerManager(NamedTuple):
    tool: str  # how a node reads and sets a container's run state
    image_kind: str  # the kind of image row it creates a container from


# The roles that create a node's containers: the one map of them.
CONTAINER_MANAGERS = {
    "fundament.virt.lxc_container": ContainerManager("pct", "template"),
    "fundament.virt.incus_container": ContainerManager("incus", "incus-image")}


@dataclass(frozen=True)
class Nic:
    interface: str  # the guest's interface, in declared order
    bridge: str  # the parent's interface on the same segment
    segment: str
    cidr: str
    cidr6: str | None
    gateway: str | None  # None where the guest itself is the gateway or there is none
    mac: str | None


@dataclass(frozen=True)
class GuestMount:
    slot: int | None  # a pinned `mpN`; None: the role keeps the live number or takes a free one
    source: str  # `dataset <pool/path>` or `share <name>`
    host_path: str  # the directory on the parent
    path: str  # where the guest sees it
    ro: bool
    subdir: str | None
    shift: bool
    home: bool = False  # a derived mount of a home this load makes: `storage.make_homes` sets it


@dataclass(frozen=True)
class GuestSpec:
    name: str
    kind: str
    vmid: int
    node: str
    memory: int | None
    vcpus: int | None
    disk: int | None
    swap: int | None
    onboot: bool
    startup: dict[str, Any] | None
    storage: str | None
    efi_storage: str | None
    image: Image | None
    nics: tuple[Nic, ...]
    mounts: tuple[GuestMount, ...]
    options: dict[str, Any]  # the VM's or the container's keys, defaults filled in
    # The types of the tunnels the guest dials itself (no NIC, no bridge)
    tunnels: tuple[str, ...] = ()
    # A container whose run state is the operator's (`operator_run`)
    operator_run: bool = False


# MiB a guest without `memory` gets: the hypervisor's config defaults (Proxmox pct.conf
# and qm.conf `memory`, both 512). Counted by the budget only; the guest spec keeps None.
GUEST_MEMORY_DEFAULT = {"container": 512, "vm": 512}


@dataclass(frozen=True)
class MemoryBudget:
    node: str
    total: int | None  # the node's memory from its hardware profile, MiB
    reserve: int | None  # what the profile keeps for the node itself, MiB
    guests: int  # the memory of the guests that start with the node, defaults counted
    free: int | None  # total less the reserve and the guests


@dataclass(frozen=True)
class ClusterPeer:
    host: str
    address: str  # on the cluster's link segment
    fqdn: str | None


@dataclass(frozen=True)
class Connection:
    method: str  # ssh, or pct through the parent
    address: str  # where ssh connects: the host's, or for pct its parent's
    via: str | None  # the parent a pct connection runs on, or the carrier an ssh hop jumps
    user: str = "root"  # the converge's login (decision 12); a play target's own otherwise
    # A cloud VM reached at its tunnel address: the public name it answers on outside the
    # tunnel, empty where it has none. None for every other host. A run chooses between them.
    public: str | None = None
    # The gateway whose WireGuard peer the host is, where the controller's own segment is a
    # pool that gateway's responder ends (`spoke_of`): the way left while it is down.
    behind: str | None = None


def _guest(site: Site, host: str) -> Host:
    h = site.hosts.get(host)
    if h is None or h.placement is None:
        raise ModelError([f"{host}: no guest of site {site.info.name}"])
    return h


def node_pool(site: Site, node: str, zpool: str) -> ZfsPool | None:
    """The pool a node carries under that name on the host."""
    return next((p for p in site.storage.pools.values() if p.host == node and p.zpool == zpool),
                None)


def prompt_pools(site: Site, host: Host) -> list[str]:
    """The passphrase-keyed pools the guest's root disk or a dataset mounted into it sits on."""
    pools = site.storage.pools
    names = []
    for key in (host.placement.storage, host.placement.efi_storage):
        store = site.virt.storages.get(key or "")
        if store is not None and store.type == "zfspool":
            pool = node_pool(site, host.placement.parent, store.backing.split("/")[0])
            if pool is not None:
                names.append(pool.name)
    names += [ds.name.split("/")[0] for ds in site.storage.datasets.values()
              if any(m.host == host.name for m in ds.mounts)]
    return [n for n in dict.fromkeys(names) if n in pools and pools[n].key == "prompt"]


def parent_image_kinds(site: Site, host: Host) -> frozenset[str]:
    """The image kinds the container's parent boots: those of the container roles its
    profiles list, a parked parent's too. A parent that lists none (a site's class whose own
    role creates the containers) takes either; one that lists both is refused by the load."""
    from .profile_table import container_roles  # profile_table imports this module

    kinds = frozenset(CONTAINER_MANAGERS[r].image_kind
                      for r in container_roles(site, host.placement.parent))
    return kinds or CONTAINER_IMAGE_KINDS


def image_candidates(site: Site, host: Host) -> list[str]:
    """The images of the guest's OS whose kind its kind boots: a container the kinds its
    parent's manager takes, a VM any other."""
    if host.kind == "container":
        kinds = parent_image_kinds(site, host)
        return [i.name for i in site.virt.images.values() if i.os == host.os
                and i.kind in kinds]
    return [i.name for i in site.virt.images.values() if i.os == host.os
            and i.kind not in CONTAINER_IMAGE_KINDS]


def image_of(site: Site, host: Host) -> Image | None:
    """The guest's medium: the one its placement names, else on a managed guest the one image
    of its OS. An unmanaged guest that names none has none; the load refuses a managed guest's
    bad choice."""
    images = site.virt.images
    if host.placement.image is not None:
        return images.get(host.placement.image)
    if host.os is None or MANAGED not in expand_classes(site.catalogue, host.classes):
        return None
    found = image_candidates(site, host)
    return images[found[0]] if len(found) == 1 else None


def operator_run(site: Site, host: Host) -> bool:
    """A container guest of `presence: on-demand` is started and stopped by the
    operator, never by its node's converge: a standby that must not run beside its active
    twin. Its node creates it with autostart off and starts it only when it creates it."""
    return host.kind == "container" and host.placement is not None \
        and presence(site, host.name) == "on-demand"


def onboot(site: Site, host: Host) -> bool:
    """The chassis' onboot; left out: true, but false on a passphrase-keyed pool,
    which is locked until a hand unlocks it after the node's boot, and on a guest whose run
    state is the operator's (the load refuses a declared true there)."""
    if operator_run(site, host):
        return False
    declared = host.placement.chassis.get("onboot")
    if declared is None:
        return not prompt_pools(site, host)
    return declared


def guest_mounts(site: Site, host: str) -> list[GuestMount]:
    """Every directory mounted into the guest, known by its path, in the order of its
    source's name, each home below a mount of its parent among them: the order a new guest's
    numbers are given in. The number (`mpN`) is the hypervisor's: the role keeps the one the
    live config holds for a path and gives a new path the lowest free one between those of the
    mounts above and below it; only a row that pins `slot` carries it."""
    from .datasets import zfs_dataset  # the storage queries import this module
    from .homes import derived_mounts, mountpoint

    _guest(site, host)
    rows = []
    for ds in site.storage.datasets.values():
        for row in ds.mounts:
            if row.host == host:
                rows.append((f"dataset {ds.name}", zfs_dataset(site, ds.name).mountpoint, row))
    derived = {}
    for home, row in derived_mounts(site):
        if row.host == host:
            rows.append((f"dataset {home.dataset}", mountpoint(site, home), row))
            derived[row.path] = not home.received
    for share in site.storage.shares.values():
        for row in share.binds:
            if row.host == host:
                rows.append((f"share {share.name}", share.mount_path, row))
    for vol in site.storage.volumes.values():
        rows += [(f"volume {vol.name}", vol.mount, r) for r in vol.mounts if r.host == host]
    share = certificate_share(site, host)
    if share is not None:
        dataset, directory = share
        rows.append((f"certificates {dataset}", zfs_dataset(site, dataset).mountpoint,
                     MountRow(host, CERT_MOUNT, None, True, directory, False)))
    return [GuestMount(row.slot, source, host_path, row.path, row.ro, row.subdir, row.shift,
                       derived.get(row.path, False))
            for source, host_path, row in sorted(rows, key=lambda x: x[0])]


def guest(site: Site, host: str) -> GuestSpec:
    h = _guest(site, host)
    place = h.placement
    parent = site.hosts[place.parent]
    addrs = site_addresses(site)
    bridges = {**carried_by(parent),
               **{a.segment: a.interface for a in host_addresses(addrs, parent.name)}}
    own = host_addresses(addrs, host)
    nics = []
    for iface in h.interfaces or ():
        if iface.type in TUNNEL_TYPES:
            continue
        for rec in (a for a in own if a.interface == iface.name):
            gw = gateway(site, rec.segment)[0]
            nics.append(Nic(iface.name, bridges[rec.segment], rec.segment, rec.cidr, rec.cidr6,
                            None if gw == rec.address else gw, rec.mac))
    chassis = place.chassis
    return GuestSpec(
        name=host, kind=h.kind, vmid=place.vmid, node=place.parent,
        memory=chassis.get("memory"), vcpus=chassis.get("vcpus"), disk=chassis.get("disk"),
        swap=chassis.get("swap"), onboot=onboot(site, h), startup=chassis.get("startup"),
        storage=place.storage, efi_storage=place.efi_storage,
        image=image_of(site, h),
        nics=tuple(nics), mounts=tuple(guest_mounts(site, host)),
        options=dict(place.vm or place.container),
        tunnels=tuple(sorted({i.type for i in h.interfaces or () if i.type in TUNNEL_TYPES})),
        operator_run=operator_run(site, h))


def memory_budget(site: Site, node: str) -> MemoryBudget:
    """The node's memory against its reserve and the guests that start with it; a guest
    without `memory` counts its kind's GUEST_MEMORY_DEFAULT."""
    if node not in site.hosts:
        raise ModelError([f"no host {node} in site {site.info.name}"])
    profile = site.catalogue.hardware.get(site.hosts[node].hardware or "")
    total = profile.memory if profile else None
    reserve = profile.memory_reserve if profile else None
    # A placement on another kind is refused by the host check; it counts nothing here.
    used = sum(h.placement.chassis.get("memory") or GUEST_MEMORY_DEFAULT.get(h.kind, 0)
               for h in site.hosts.values()
               if h.placement and h.placement.parent == node and onboot(site, h))
    return MemoryBudget(node, total, reserve, used,
                        None if total is None else total - (reserve or 0) - used)


def cluster_of(site: Site, host: str) -> Cluster | None:
    """The cluster the host is a member of, or None."""
    return next((c for c in site.virt.clusters.values() if host in c.members), None)


def backup_nodes(site: Site, job: str) -> tuple[str, ...]:
    """The nodes a guest backup job covers: its host's cluster's members, or
    the host alone."""
    found = site.virt.guest_backups.get(job)
    if found is None:
        raise ModelError([f"no guest backup {job} in site {site.info.name}"])
    cluster = cluster_of(site, found.host)
    return cluster.members if cluster is not None else (found.host,)


def cluster_peers(site: Site, host: str) -> list[ClusterPeer]:
    """The other members of the host's cluster at their link address; none on a single node."""
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    cluster = next((c for c in site.virt.clusters.values() if host in c.members), None)
    if cluster is None:
        return []
    out = []
    for member in cluster.members:
        if member == host:
            continue
        rec = next(a for a in host_addresses(site_addresses(site), member)
                   if a.segment == cluster.link)
        out.append(ClusterPeer(member, rec.address, name_on(site, member, cluster.link)))
    return out


def _ssh_address(site: Site, host: str) -> tuple[str | None, list[str]]:
    """The host's address on its ssh endpoint that the effective rules (its firewall's,
    and the appliance's where the traffic crosses it) admit from the controller's every
    prefix, IPv4 first, on the port the endpoint answers; else None and what denied it."""
    svc = ssh_service(site, host)
    if svc is None:
        return None, [f"{host} provides no service with an ssh endpoint"]
    if site.info.controller is None:
        return None, [f"site {site.info.name} names no controller"]
    addrs = site_addresses(site)
    ep = next(e for e in site.services[svc].endpoints if e.name == "ssh")
    segs = endpoint_segments(addrs, ep, host)
    sources = [s for s in ref_sources(site, site.info.controller) if s.segment is not None]
    # A forced-command account's caller flow opens sshd to one command, never to the
    # controller's session: only declared flows and the other derived ones count.
    flows = tuple(f for f in rendered_flows(site) if f.origin != COMMAND_ORIGIN)
    denied: list[str] = []
    for family in (4, 6):
        mine = [s for s in sources if s.network.version == family]
        if not mine:
            continue
        for rec in host_addresses(addrs, host):
            address = rec.address if family == 4 else rec.address6
            if rec.segment not in segs or address is None:
                continue
            why = [w for src in mine if (w := verdict(
                site, src.network, src.segment, host, address, rec.segment, ep.proto,
                ep.ports.first, flows)) is not None]
            if not why:
                return address, []
            denied += [f"{address}: {w}" for w in dict.fromkeys(why)]
    return None, denied or [f"{host} has no ssh address in the controller's families"]


def check_reach(site: Site) -> list[str]:
    """A play target's carrier is structurally a direct hop (ruling 3 of review 5): not
    the host itself, no carrier with a `reach` of its own (a chain, or a cycle when it
    returns), and one sharing a segment with the target. A carrier reached by `pct` or
    without a derivable connection depends on the flows, so it is no refusal: the target
    is a check finding (decision 43, `inventory.unreachable_targets`)."""
    problems = []
    addrs = site_addresses(site)
    for host in sorted(site.hosts):
        h = site.hosts[host]
        via = h.reach
        if via is None or via not in site.hosts:
            continue
        where = f"host {host}: reach via {via}"
        if via == host:
            problems.append(f"{where}: a host is not its own carrier")
            continue
        chain = [host, via]
        while site.hosts[chain[-1]].reach is not None and chain[-1] not in chain[:-1]:
            chain.append(site.hosts[chain[-1]].reach)
        if site.hosts[via].reach is not None:
            problems.append(
                f"{where}: {' -> '.join(chain)} is a cycle" if chain[-1] in chain[:-1]
                else f"{where}: the carrier has reach via {site.hosts[via].reach} itself; a "
                     "carrier is reached directly")
            continue
        mine = {a.segment for a in host_addresses(addrs, host)}
        if not mine & {a.segment for a in host_addresses(addrs, via)}:
            problems.append(f"{where}: the carrier holds no segment of {host}, so the hop "
                            "has no address to land on")
    return problems


def reach_hop(site: Site, host: str) -> tuple[Address, Address] | None:
    """A play target's hop from its carrier: (its address, the carrier's) on a segment both
    hold. Its default route's segment where the carrier holds that one, since that is the side
    the box answers on wherever it stands; else the first in site order. The seed's rule and
    `connection` both read this."""
    h = site.hosts[host]
    addrs = site_addresses(site)
    own = host_addresses(addrs, host)
    carrier = {a.segment: a for a in host_addresses(addrs, h.reach or "")}
    out = default_of(site, h, addrs)
    shared = [a for a in own if a.segment in carrier]
    rec = next((a for a in shared if out is not None and a.segment == out.segment),
               shared[0] if shared else None)
    return (rec, carrier[rec.segment]) if rec is not None else None


def controller_segments(site: Site) -> set[str]:
    """The segments the controller's path reaches: its own and, where it sits on one the
    appliance routes, every routed one."""
    if site.info.controller is None:
        return set()
    own = {s.segment for s in ref_sources(site, site.info.controller) if s.segment is not None}
    routed = set(routed_segments(site))
    return own | (routed if own & routed else set())


def _parent_hop(site: Site, host: str) -> Connection | None:
    """A guest whose every address sits on a segment the controller's path does not
    route (a node's host-only bridge, an Incus host's bridge) is reached by ssh with its
    parent as the jump, on a segment both hold, where the guest's own rules admit the
    parent's address there to its ssh endpoint. None: the guest has an address the
    controller routes to, or no such hop admits it."""
    addrs = site_addresses(site)
    own = host_addresses(addrs, host)
    if not own or {a.segment for a in own} & controller_segments(site):
        return None
    svc = ssh_service(site, host)
    if svc is None:
        return None
    parent = site.hosts[host].placement.parent
    ep = next(e for e in site.services[svc].endpoints if e.name == "ssh")
    segs = endpoint_segments(addrs, ep, host)
    carrier = {a.segment: a for a in host_addresses(addrs, parent)}
    flows = tuple(f for f in rendered_flows(site) if f.origin != COMMAND_ORIGIN)
    for rec in own:
        hop = carrier.get(rec.segment)
        if hop is None or rec.segment not in segs:
            continue
        source = ipaddress.ip_network(hop.address)
        if verdict(site, source, rec.segment, host, rec.address, rec.segment, ep.proto,
                   ep.ports.first, flows) is None:
            return Connection("ssh", rec.address, parent)
    return None


def spoke_of(site: Site, host: str, addresses: list[Address]) -> tuple[str, str] | None:
    """(gateway, segment) of a WireGuard spoke whose gateway also ends a pool the controller
    sits on: the gateway's responder down, the pool is gone and the spoke's tunnel address is
    left through the gateway alone. A guest has its parent for that hop, an appliance and a
    play target are not the converge's. The flow `jump-<gateway>-<host>` and `connection`
    both read this."""
    h = site.hosts[host]
    svc = ssh_service(site, host)
    if site.info.controller is None or svc is None or h.login is not None \
            or h.placement is not None or h.kind == "appliance":
        return None
    pools = {s.segment for s in ref_sources(site, site.info.controller)}
    ep = next(e for e in site.services[svc].endpoints if e.name == "ssh")
    segs = endpoint_segments(addresses, ep, host)
    own = {a.segment for a in host_addresses(addresses, host)
           if a.segment in segs and site.segments[a.segment].role in TUNNEL_ROLES}
    for name in sorted(site.hosts):
        gw = site.hosts[name]
        if name == host or gw.kind == "appliance" or not pools & set(box_segments(site, name)):
            continue
        if not any(p.host == host for i in gw.interfaces or () for p in i.peers):
            continue
        for rec in host_addresses(addresses, name):
            if rec.segment in own:
                return name, rec.segment
    return None


def _behind(site: Site, host: str, address: str) -> str | None:
    """The gateway of `spoke_of` where `address` is the one it routes to."""
    addrs = site_addresses(site)
    found = spoke_of(site, host, addrs)
    if found is None or not any(a.address == address and a.segment == found[1]
                                for a in host_addresses(addrs, host)):
        return None
    return found[0]


def connection(site: Site, host: str) -> Connection:
    """How the controller reaches a host. A play target outside the converge: its own
    login at its address, through its carrier where it names one. A cloud VM: its
    tunnel address, and the public name a run may dial instead (`public`). Else ssh where
    the rules admit the site's `controller` source to its ssh endpoint, else for a guest on
    segments the controller does not route alone ssh with its parent as the jump, else `pct`
    through its parent; otherwise refused with what denied it."""
    h = site.hosts.get(host)
    if h is None:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    own = host_addresses(site_addresses(site), host)
    if h.login is not None:
        if h.reach:  # the carrier's hop lands on a segment both hold; check_reach refuses none
            hop = reach_hop(site, host)
            rec = hop[0] if hop is not None else None
        else:
            rec = own[0] if own else None
        if rec is None:
            raise ModelError([f"{host}: a login, but no address to reach it on"
                              + (f" from carrier {h.reach}" if h.reach else "")])
        return Connection("ssh", rec.address, h.reach, h.login["user"])
    if h.kind == "cloud_vm":
        rec = next((a for a in own if site.segments[a.segment].role in TUNNEL_ROLES), None)
        if rec is not None:
            found = public_names(site, host)
            return Connection("ssh", rec.address, None, public=found[0] if found else "",
                              behind=_behind(site, host, rec.address))
    address, denied = _ssh_address(site, host)
    if address is not None:
        return Connection("ssh", address, None, behind=_behind(site, host, address))
    if h.placement is not None and (hop := _parent_hop(site, host)) is not None:
        return hop
    if h.kind == "container" and h.placement is not None:
        node = h.placement.parent
        # An Incus guest has no `pct`: its host is the ssh hop to the host-only bridge.
        if "incus-host" in site.hosts[node].classes and own:
            return Connection("ssh", own[0].address, node)
        try:
            parent = connection(site, node)
        except ModelError as exc:  # say why the container is unreachable: its node
            raise ModelError([f"{host}: reached through node {node}, which the controller "
                              f"does not reach ({'; '.join(exc.problems)})"]) from None
        return Connection("pct", parent.address, node)
    raise ModelError([f"{host}: the controller reaches no ssh endpoint on it, and it is no "
                      f"container to reach through its node ({'; '.join(denied)})"])
