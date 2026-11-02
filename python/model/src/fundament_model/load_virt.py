"""Guests and the virtualisation layer: placement, virt.yml, mount rows, and their checks."""

from __future__ import annotations

import re
from typing import Any

from ._check import NAME, OS_KEY, Check
from ._parse import named, table
from .entities import (
    CLOUD_INIT,
    CONTAINER_DEFAULTS,
    CONTAINER_DEVICES,
    FIRMWARE,
    IMAGE_KINDS,
    MACHINES,
    MANAGED,
    STORAGE_TYPES,
    VM_DEFAULTS,
    Cluster,
    Image,
    MountRow,
    Placement,
    PveStorage,
    Site,
    Virt,
)
from .guests import image_candidates, image_of, memory_budget, node_pool, prompt_pools
from .hostnet import carried_by
from .query import expand_classes, os_unknown
from .resolve import Address, host_addresses

# A guest's size, in the units NetBox and Infrahub take whole numbers in:
# memory and swap in MiB, disk in GiB, vcpus as a count.
CHASSIS_INTS = {"memory": 1, "vcpus": 1, "disk": 1, "swap": 0}
CHASSIS_KEYS = (*CHASSIS_INTS, "onboot", "startup")
PLACEMENT_KEYS = ("chassis", "storage", "efi_storage", "image", *VM_DEFAULTS,
                  *CONTAINER_DEFAULTS)
_PCI = re.compile(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")
_USB = re.compile(r"[0-9a-f]{4}:[0-9a-f]{4}")
_CPUSET = re.compile(r"\d+(-\d+)?(,\d+(-\d+)?)*")
_SHA256 = re.compile(r"[0-9a-f]{64}")


def _chassis(c: Check, raw: Any, here: str) -> dict[str, Any]:
    chassis = raw or {}
    if not c.mapping(chassis, here, (), CHASSIS_KEYS):
        return {}
    out: dict[str, Any] = {k: c.integer(chassis, k, here, default=None, low=low)
                           for k, low in CHASSIS_INTS.items()}
    out["onboot"] = c.flag(chassis, "onboot", here) if "onboot" in chassis else None
    startup = chassis.get("startup")
    if startup is not None:
        if c.mapping(startup, f"{here} startup", ("order",), ("up", "down")):
            startup = {k: c.integer(startup, k, f"{here} startup", default=None, low=0)
                       for k in ("order", "up", "down")}
        else:
            startup = None
    out["startup"] = startup
    return out


def _vm(c: Check, raw: dict, here: str) -> dict[str, Any]:
    out = dict(VM_DEFAULTS)
    out["firmware"] = c.text(raw, "firmware", here, default="efi", choices=FIRMWARE)
    out["machine"] = c.text(raw, "machine", here, default="q35", choices=MACHINES)
    out["cpu"] = c.text(raw, "cpu", here, default="host")
    for key in ("secure_boot", "balloon", "agent", "serial"):
        out[key] = c.flag(raw, key, here, default=VM_DEFAULTS[key])
    affinity = raw.get("cpu_affinity")
    if affinity is not None and not _CPUSET.fullmatch(str(affinity)):
        c.add(f"{here}: cpu_affinity {affinity!r} is a core set like 0-7,16-23")
    out["cpu_affinity"] = str(affinity) if affinity is not None else None
    pci = tuple(v if v.count(":") == 2 else f"0000:{v}" for v in c.names(raw, "pci", here))
    for value in pci:
        if not _PCI.fullmatch(value):
            c.add(f"{here}: pci {value!r} is not a PCI address like 0000:41:00.0")
    out["pci"] = pci
    primary = c.text(raw, "pci_primary", here, default=None)
    if primary is not None:
        primary = primary if primary.count(":") == 2 else f"0000:{primary}"
        if primary not in pci:
            c.add(f"{here}: pci_primary {primary} is not one of its pci devices")
    out["pci_primary"] = primary
    usb = c.names(raw, "usb", here)
    for value in usb:
        if not _USB.fullmatch(value):
            c.add(f"{here}: usb {value!r} is vendor:product like 1d6b:0002")
    out["usb"] = usb
    return out


def _container(c: Check, raw: dict, here: str) -> dict[str, Any]:
    out = dict(CONTAINER_DEFAULTS)
    out["unprivileged"] = c.flag(raw, "unprivileged", here, default=True)
    out["features"] = c.names(raw, "features", here)
    devices = c.names(raw, "devices", here)
    bad = [d for d in devices if d not in CONTAINER_DEVICES]
    if bad:
        c.add(f"{here}: devices {', '.join(bad)} not one of "
              f"{', '.join(sorted(CONTAINER_DEVICES))}")
    out["devices"] = devices
    idmap = []
    for n, entry in enumerate(raw.get("idmap") or []):
        where = f"{here} idmap {n}"
        if c.mapping(entry, where, ("type", "inside", "outside", "count")):
            kind = c.text(entry, "type", where, choices={"uid", "gid"})
            nums = [c.integer(entry, k, where, low=0) for k in ("inside", "outside")]
            count = c.integer(entry, "count", where, low=1)
            if kind and None not in nums and count:
                idmap.append((kind, nums[0], nums[1], count))
    out["idmap"] = tuple(idmap)
    return out


def placement_of(c: Check, raw: Any, kind: str | None, where: str) -> Placement | None:
    here = f"{where} placement"
    if not c.mapping(raw, here, ("parent", "vmid"), PLACEMENT_KEYS):
        return None
    vm_keys = sorted(k for k in raw if k in VM_DEFAULTS)
    ct_keys = sorted(k for k in raw if k in CONTAINER_DEFAULTS)
    # An appliance with a placement is a VM of its parent (a router VM).
    is_vm = kind in ("vm", "appliance")
    if kind == "container" and vm_keys:
        c.add(f"{here}: {', '.join(vm_keys)} belong to a vm, not a container")
    if is_vm and ct_keys:
        c.add(f"{here}: {', '.join(ct_keys)} belong to a container, not a vm")
    parent = c.text(raw, "parent", here, pattern=NAME)
    vmid = c.integer(raw, "vmid", here, low=100)
    chassis = _chassis(c, raw.get("chassis"), f"{here} chassis")
    if not (parent and vmid):
        return None
    return Placement(
        parent=parent, vmid=vmid, chassis=chassis,
        storage=c.text(raw, "storage", here, default=None, pattern=NAME),
        efi_storage=c.text(raw, "efi_storage", here, default=None, pattern=NAME),
        image=c.text(raw, "image", here, default=None, pattern=NAME),
        vm=_vm(c, raw, here) if is_vm else {},
        container=_container(c, raw, here) if kind == "container" else {})


def mount_rows(c: Check, raw: Any, where: str) -> tuple[MountRow, ...]:
    """`{host, path, slot?, ro?, subdir?, shift?}` rows, the one mount shape."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        c.add(f"{where}: a list of {{host, path, slot?, ro?, subdir?, shift?}}")
        return ()
    out = []
    for n, row in enumerate(raw):
        here = f"{where} {n}"
        if not c.mapping(row, here, ("host", "path"), ("slot", "ro", "subdir", "shift")):
            continue
        path = c.text(row, "path", here) or ""
        if path and not path.startswith("/"):
            c.add(f"{here}: path {path} is not absolute")
        subdir = c.text(row, "subdir", here, default=None)
        if subdir is not None and (subdir.startswith("/") or ".." in subdir.split("/")):
            c.add(f"{here}: subdir {subdir} is relative and stays inside the source")
        out.append(MountRow(
            host=c.text(row, "host", here, pattern=NAME) or "", path=path,
            slot=c.integer(row, "slot", here, default=None, low=0, high=255),
            ro=c.flag(row, "ro", here), subdir=subdir, shift=c.flag(row, "shift", here)))
    return tuple(out)


def virt_of(c: Check, data: Any) -> Virt:
    storages: dict[str, PveStorage] = {}
    images: dict[str, Image] = {}
    clusters: dict[str, Cluster] = {}
    if data is None or not c.mapping(data, "virt.yml", (), ("storages", "images", "clusters")):
        return Virt(storages, images, clusters)
    for name, raw in table(c, data, "storages", "virt.yml"):
        where = f"pve storage {name}"
        if named(c, name, where) and c.mapping(raw, where, ("type", "backing", "nodes")):
            kind = c.text(raw, "type", where, choices=STORAGE_TYPES)
            if kind:
                storages[name] = PveStorage(name, kind, c.text(raw, "backing", where) or "",
                                            c.names(raw, "nodes", where, pattern=NAME))
    for name, raw in table(c, data, "images", "virt.yml"):
        where = f"image {name}"
        if not named(c, name, where) or not c.mapping(
                raw, where, ("kind", "arch", "source", "cloud_init"),
                ("os", "version", "sha256", "ostype", "secure_boot")):
            continue
        sha = c.text(raw, "sha256", where, default=None)
        if sha is not None and not _SHA256.fullmatch(sha):
            c.add(f"{where}: sha256 is 64 hex digits")
        kind = c.text(raw, "kind", where, choices=IMAGE_KINDS)
        dialect = c.text(raw, "cloud_init", where, choices=CLOUD_INIT)
        if kind and dialect:
            images[name] = Image(
                name=name, kind=kind, os=c.text(raw, "os", where, default=None, pattern=OS_KEY),
                arch=c.text(raw, "arch", where) or "", source=c.text(raw, "source", where) or "",
                version=str(raw["version"]) if raw.get("version") is not None else None,
                sha256=sha, cloud_init=dialect, ostype=c.text(raw, "ostype", where, default=None),
                secure_boot=c.flag(raw, "secure_boot", where))
    for name, raw in table(c, data, "clusters", "virt.yml"):
        where = f"cluster {name}"
        if named(c, name, where) and c.mapping(raw, where, ("members", "master", "link"),
                                                ("ha", "qdevice")):
            clusters[name] = Cluster(
                name=name, members=c.names(raw, "members", where, pattern=NAME),
                master=c.text(raw, "master", where, pattern=NAME) or "",
                link=c.text(raw, "link", where, pattern=NAME) or "",
                ha=c.flag(raw, "ha", where),
                qdevice=c.text(raw, "qdevice", where, default=None, pattern=NAME))
    return Virt(storages, images, clusters)


def check_guests(site: Site, addresses: list[Address]) -> list[str]:
    """What a guest needs of its parent and of virt.yml, and the cluster's shape."""
    problems: list[str] = []
    virt = site.virt
    cat = site.catalogue
    for host in site.hosts.values():
        place = host.placement
        if place is None or place.parent not in site.hosts:
            continue
        where = f"{host.kind} {host.name}"
        parent = site.hosts[place.parent]
        held = {a.segment for a in host_addresses(addresses, parent.name)} | set(
            carried_by(parent))
        for rec in host_addresses(addresses, host.name):
            if rec.segment not in held:
                problems.append(f"{where}: on segment {rec.segment}, where parent "
                                f"{parent.name} holds no address and carries no bridge")
        for pci in place.vm.get("pci", ()):
            if pci not in parent.passthrough:
                problems.append(f"{where}: pci {pci} is not in {parent.name}'s passthrough")
        for key in ("storage", "efi_storage"):
            name = getattr(place, key)
            if name is None:
                continue
            store = virt.storages.get(name)
            if store is None:
                problems.append(f"{where}: {key} {name} is no storage of virt.yml")
            elif parent.name not in store.nodes:
                problems.append(f"{where}: {key} {name} is not on {parent.name} (nodes: "
                                f"{', '.join(store.nodes)})")
        locked = prompt_pools(site, host)
        if locked and place.chassis.get("onboot"):
            problems.append(f"{where}: onboot on pool {locked[0]}, which a hand unlocks after "
                            "every boot (key: prompt); leave onboot out")
        managed = MANAGED in expand_classes(cat, host.classes)
        image = image_of(site, host)
        if place.image is not None and image is None:
            problems.append(f"{where}: image {place.image} is no image of virt.yml")
        elif place.image is None and image is None and managed and host.os is not None:
            found = image_candidates(site, host)
            problems.append(f"{where}: os {host.os}: images {', '.join(found)} all fit; name one "
                            "in the placement" if found else
                            f"{where}: os {host.os}: no image of virt.yml has that os and a kind "
                            f"a {host.kind} boots; add one or name one in the placement")
        elif image is not None:
            if managed and host.os is not None and image.os != host.os:
                problems.append(f"{where}: os {host.os}, but image {image.name} has "
                                + (f"os {image.os}" if image.os else "no os")
                                + "; a managed guest's image carries its os")
            if (host.kind == "container") != (image.kind == "template"):
                problems.append(f"{where}: image {image.name} is a {image.kind}; a container "
                                "takes a template, a vm any other kind")
            elif place.vm.get("secure_boot") and not image.secure_boot:
                problems.append(f"{where}: secure_boot on, but image {image.name} does not "
                                "boot with it")
    for image in virt.images.values():
        if image.os is not None and image.os not in cat.os_definitions:
            problems.append(os_unknown(cat, image.os, f"image {image.name}"))
    for store in virt.storages.values():
        where = f"pve storage {store.name}"
        if store.type == "zfspool":
            # One storage spans its nodes: the pool of that name exists on every one, and
            # a path below it is a declared dataset of each (virt/index.md row 59).
            zpool, _, path = store.backing.partition("/")
            for node in store.nodes:
                pool = node_pool(site, node, zpool)
                if pool is None:
                    problems.append(f"{where}: backing {store.backing}: {node} has no pool "
                                    f"named {zpool} in storage.yml")
                elif path and f"{pool.name}/{path}" not in site.storage.datasets:
                    problems.append(f"{where}: backing {store.backing}: no dataset "
                                    f"{pool.name}/{path} of storage.yml on {node}")
        elif store.type == "dir" and not store.backing.startswith("/"):
            problems.append(f"{where}: a dir storage is backed by an absolute path")
        for node in store.nodes:
            if node not in site.hosts or not any(
                    cat.classes[c].guests for c in expand_classes(cat, site.hosts[node].classes)
                    if c in cat.classes):
                problems.append(f"pve storage {store.name}: node {node} is no host that "
                                "carries guests")
    problems += _check_carried(site, addresses)
    seen: dict[str, str] = {}
    for cluster in virt.clusters.values():
        where = f"cluster {cluster.name}"
        if cluster.link not in site.segments:
            problems.append(f"{where}: link {cluster.link} is no segment")
        if cluster.master not in cluster.members:
            problems.append(f"{where}: master {cluster.master} is no member")
        for member in cluster.members:
            other = seen.setdefault(member, cluster.name)
            if other != cluster.name:
                problems.append(f"{where}: {member} is a member of cluster {other} already")
            if member not in site.hosts:
                problems.append(f"{where}: member {member} is no host")
            elif not any(a.segment == cluster.link for a in host_addresses(addresses, member)):
                problems.append(f"{where}: member {member} holds no address on link "
                                f"{cluster.link}")
        if cluster.qdevice is not None:
            svc = site.services.get(cluster.qdevice)
            if svc is None or svc.type != "qnetd":
                problems.append(f"{where}: qdevice {cluster.qdevice} is no qnetd service")
    parents = sorted({h.placement.parent for h in site.hosts.values()
                      if h.placement and h.placement.parent in site.hosts})
    for node in parents:  # where the profile declares memory; a silent one stays a query
        budget = memory_budget(site, node)
        if budget.free is not None and budget.free < 0:
            problems.append(f"host {node}: the guests that start with it take "
                            f"{budget.guests} MiB, its profile has {budget.total} MiB and "
                            f"keeps {budget.reserve} MiB for the host")
    return problems


def _check_carried(site: Site, addresses: list[Address]) -> list[str]:
    """fix-a: a `carries` bridge belongs to a parent, on a segment it holds no address on, once,
    for a guest of its own or, since the bridge must exist before a guest moves, of a cluster
    member's."""
    problems: list[str] = []
    cat = site.catalogue
    for host in site.hosts.values():
        rows = [i for i in host.interfaces or () if i.carries]
        if not rows:
            continue
        where = f"{host.kind} {host.name}"
        if not any(cat.classes[c].guests for c in expand_classes(cat, host.classes)
                   if c in cat.classes):
            problems.append(f"{where}: only a parent bridges for guests, and no class of it "
                            "carries any")
        if "incus-host" in host.classes:
            problems.append(f"{where}: an Incus host has its one managed bridge; it carries no "
                            "segment")
        cluster = next((c.members for c in site.virt.clusters.values() if host.name in c.members),
                       (host.name,))
        used = {a.segment for guest in site.hosts.values()
                if guest.placement and guest.placement.parent in cluster
                for a in host_addresses(addresses, guest.name)}
        held = {a.segment: a.index for a in host_addresses(addresses, host.name)}
        bridges: dict[str, str] = {}
        for iface in rows:
            here = f"{where} interface {iface.name}"
            seg = iface.carries
            if seg not in site.segments:
                problems.append(f"{here}: carries {seg}, which is no segment")
                continue
            other = bridges.setdefault(seg, iface.name)
            if other != iface.name:
                problems.append(f"{here}: {seg} is carried by {other} already")
            if seg in held:
                problems.append(f"{here}: carries {seg}, where it holds an address at index "
                                f"{held[seg]}; a carried bridge is for no address")
            if seg not in used:
                problems.append(f"{here}: carries {seg}, which no guest uses")
    return problems


def check_mounts(site: Site) -> list[str]:
    """Share binds: a guest of a host that mounts the share; one slot per guest."""
    problems: list[str] = []
    slots: dict[tuple[str, int], str] = {}
    for share in site.storage.shares.values():
        for row in share.binds:
            where = f"share {share.name} bind on {row.host}"
            guest = site.hosts.get(row.host)
            if guest is None or guest.placement is None:
                problems.append(f"{where}: {row.host} is no guest")
                continue
            if guest.kind != "container":
                problems.append(f"{where}: a {guest.kind}; mount slots are a container's")
                continue
            parent = site.hosts.get(guest.placement.parent)
            if parent is None or not expand_classes(site.catalogue, parent.classes) & set(
                    share.classes):
                problems.append(f"{where}: parent {guest.placement.parent} does not mount "
                                "the share (none of its classes is in the share's mount)")
    rows = [(f"dataset {d.name}", r) for d in site.storage.datasets.values() for r in d.mounts]
    rows += [(f"share {s.name}", r) for s in site.storage.shares.values() for r in s.binds]
    for source, row in rows:
        if row.slot is None:
            continue
        other = slots.setdefault((row.host, row.slot), source)
        if other != source:
            problems.append(f"{source}: slot {row.slot} on {row.host} is {other}'s already")
    return problems
