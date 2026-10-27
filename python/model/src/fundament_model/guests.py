"""Guests as their node creates them: hardware, NICs, mounts, memory, cluster, connection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .derived import ssh_service
from .edge import certificate_share
from .entities import ADMIN_SOURCES, Host, Image, MountRow, Ref, Site
from .errors import ModelError
from .query import endpoint_segments, gateway
from .resolve import host_addresses, site_addresses
from .servers import admits
from .sources import ref_sources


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
    slot: int
    source: str  # `dataset <pool/path>` or `share <name>`
    host_path: str  # the directory on the parent
    path: str  # where the guest sees it
    ro: bool
    subdir: str | None
    shift: bool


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


@dataclass(frozen=True)
class MemoryBudget:
    node: str
    total: int | None  # the node's memory from its hardware profile, MiB
    guests: int  # the sum of the memory of the guests that start with the node
    free: int | None


@dataclass(frozen=True)
class ClusterPeer:
    host: str
    address: str  # on the cluster's link segment
    fqdn: str | None


@dataclass(frozen=True)
class Connection:
    method: str  # ssh, or pct through the parent
    address: str  # where ssh connects: the host's, or for pct its parent's
    via: str | None  # the parent a pct connection runs on


def _guest(site: Site, host: str) -> Host:
    h = site.hosts.get(host)
    if h is None or h.placement is None:
        raise ModelError([f"{host}: no guest of site {site.info.name}"])
    return h


def prompt_pools(site: Site, host: Host) -> list[str]:
    """The passphrase-keyed pools the guest's root disk or a dataset mounted into it sits on."""
    pools = site.storage.pools
    names = []
    for key in (host.placement.storage, host.placement.efi_storage):
        store = site.virt.storages.get(key or "")
        if store is not None and store.type == "zfspool":
            names.append(store.backing.split("/")[0])
    names += [ds.name.split("/")[0] for ds in site.storage.datasets.values()
              if any(m.host == host.name for m in ds.mounts)]
    return [n for n in dict.fromkeys(names) if n in pools and pools[n].key == "prompt"]


def onboot(site: Site, host: Host) -> bool:
    """The chassis' onboot; left out: true, but false on a passphrase-keyed pool,
    which is locked until a hand unlocks it after the node's boot."""
    declared = host.placement.chassis.get("onboot")
    if declared is None:
        return not prompt_pools(site, host)
    return declared


def guest_mounts(site: Site, host: str) -> list[GuestMount]:
    """Every directory mounted into the guest: rows with a slot keep it, the rest
    take the free slots in the order of their source's name."""
    _guest(site, host)
    rows = []
    for ds in site.storage.datasets.values():
        for row in ds.mounts:
            if row.host == host:
                rows.append((f"dataset {ds.name}", ds.properties.get("mountpoint", f"/{ds.name}"),
                             row))
    for share in site.storage.shares.values():
        for row in share.binds:
            if row.host == host:
                rows.append((f"share {share.name}", share.mount_path, row))
    share = certificate_share(site, host)
    if share is not None:
        dataset, store = share
        ds = site.storage.datasets[dataset]
        rows.append((f"certificates {dataset}", ds.properties.get("mountpoint", f"/{dataset}"),
                     MountRow(host, store, None, True, None, False)))
    taken = {r.slot for _, _, r in rows if r.slot is not None}
    free = (n for n in range(256) if n not in taken)
    out = []
    for source, host_path, row in sorted(rows, key=lambda x: (x[2].slot is None, x[0])):
        slot = row.slot if row.slot is not None else next(free)
        out.append(GuestMount(slot, source, host_path, row.path, row.ro, row.subdir, row.shift))
    return sorted(out, key=lambda m: m.slot)


def guest(site: Site, host: str) -> GuestSpec:
    h = _guest(site, host)
    place = h.placement
    parent = site.hosts[place.parent]
    addrs = site_addresses(site)
    bridges = {a.segment: a.interface for a in host_addresses(addrs, parent.name)}
    own = host_addresses(addrs, host)
    nics = []
    for iface in h.interfaces or ():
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
        image=site.virt.images.get(place.image) if place.image else None,
        nics=tuple(nics), mounts=tuple(guest_mounts(site, host)),
        options=dict(place.vm or place.container))


def memory_budget(site: Site, node: str) -> MemoryBudget:
    """The node's memory against the guests that start with it."""
    if node not in site.hosts:
        raise ModelError([f"no host {node} in site {site.info.name}"])
    profile = site.catalogue.hardware.get(site.hosts[node].hardware or "")
    total = profile.memory if profile else None
    used = sum(h.placement.chassis.get("memory") or 0 for h in site.hosts.values()
               if h.placement and h.placement.parent == node and onboot(site, h))
    return MemoryBudget(node, total, used, None if total is None else total - used)


def cluster_peers(site: Site, host: str) -> list[ClusterPeer]:
    """The other members of the host's cluster at their link address; none on a single node."""
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    cluster = next((c for c in site.virt.clusters.values() if host in c.members), None)
    if cluster is None:
        return []
    zone = site.segments[cluster.link].zone
    out = []
    for member in cluster.members:
        if member == host:
            continue
        rec = next(a for a in host_addresses(site_addresses(site), member)
                   if a.segment == cluster.link)
        out.append(ClusterPeer(member, rec.address,
                               f"{member}.{zone}.{site.info.base_domain}" if zone else None))
    return out


def cloud_templates(site: Site, family: str) -> list[tuple[str, Image]]:
    """The cloud node registry: the family's versions and their images, as declared."""
    return [(version, site.virt.images[image])
            for version, image in site.virt.templates.get(family, ())]


def _ssh_address(site: Site, host: str) -> str | None:
    """The host's address on its ssh endpoint that the effective rules (its firewall's,
    and the appliance's where the traffic crosses it) admit from `admin-sources`; an
    earlier deny counts. None without an ssh endpoint or such an address."""
    svc = ssh_service(site, host)
    if svc is None or ADMIN_SOURCES not in site.groups:
        return None
    addrs = site_addresses(site)
    ep = next(e for e in site.services[svc].endpoints if e.name == "ssh")
    segs = endpoint_segments(addrs, ep, host)
    sources = [s for s in ref_sources(site, Ref("group", ADMIN_SOURCES))
               if s.network.version == 4 and s.segment is not None]
    for rec in host_addresses(addrs, host):
        if rec.segment in segs and any(
                admits(site, src.network, src.segment, host, rec.address, rec.segment,
                       ep.proto, ep.ports.first) for src in sources):
            return rec.address
    return None


def connection(site: Site, host: str) -> Connection:
    """How the controller reaches a host: ssh where the rules admit `admin-sources` to
    its ssh endpoint, else `pct` through its parent."""
    h = site.hosts.get(host)
    if h is None:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    address = _ssh_address(site, host)
    if address is not None:
        return Connection("ssh", address, None)
    if h.kind == "container" and h.placement is not None:
        parent = connection(site, h.placement.parent)
        return Connection("pct", parent.address, h.placement.parent)
    raise ModelError([f"{host}: no flow admits {ADMIN_SOURCES} to an ssh endpoint on it, "
                      "and it is no container to reach through its node"])
