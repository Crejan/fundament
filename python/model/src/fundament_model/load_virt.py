"""Guests and the virtualisation layer: placement, virt.yml, mount rows, and their checks."""

from __future__ import annotations

import re
from typing import Any

from ._check import NAME, OS_KEY, Check
from ._parse import named, table
from .entities import (
    BACKUP_COMPRESSION,
    BACKUP_KEEP,
    BACKUP_MODES,
    CLOUD_INIT,
    CONTAINER_DEFAULTS,
    CONTAINER_DEVICES,
    CONTAINER_IMAGE_KINDS,
    FIRMWARE,
    ID_TOP,
    IMAGE_KINDS,
    MACHINES,
    MANAGED,
    PVE_ID_BLOCK,
    STORAGE_CONTENT,
    STORAGE_TYPES,
    VM_DEFAULTS,
    Cluster,
    GuestBackup,
    Host,
    Image,
    MountRow,
    Placement,
    PveStorage,
    Site,
    Virt,
)
from .guests import (
    backup_nodes,
    cluster_of,
    image_candidates,
    image_of,
    memory_budget,
    node_pool,
    operator_run,
    parent_image_kinds,
    prompt_pools,
)
from .hostnet import carried_by, tunnel_interfaces
from .query import expand_classes, os_of, os_stated, os_unknown, providers
from .resolve import Address, host_addresses

# A guest's size, in the units NetBox and Infrahub take whole numbers in:
# memory and swap in MiB, disk in GiB, vcpus as a count.
CHASSIS_INTS = {"memory": 1, "vcpus": 1, "disk": 1, "swap": 0}
CHASSIS_KEYS = (*CHASSIS_INTS, "onboot", "startup")
PLACEMENT_KEYS = ("chassis", "storage", "efi_storage", "image", *VM_DEFAULTS,
                  *CONTAINER_DEFAULTS)
_PCI = re.compile(r"[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]")
_USB = re.compile(r"[0-9a-f]{4}:[0-9a-f]{4}")
# pvecm create: letters, digits and hyphens, at most 15 (corosync's cluster_name).
PVE_CLUSTER_NAME = re.compile(r"[A-Za-z0-9-]{1,15}")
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
                idmap.append((n, kind, nums[0], nums[1], count))
    if len(idmap) == len(raw.get("idmap") or []):
        _whole_id_map(c, idmap, out["unprivileged"], here)
    out["idmap"] = tuple(row[1:] for row in idmap)
    return out


def _whole_id_map(c: Check, rows: list[tuple[int, str, int, int, int]], unprivileged: bool,
                  here: str) -> None:
    """A map the node or the kernel would refuse is refused here. pve-container adds its default
    rows only where the config holds no `lxc.idmap` line at all, so a site that states one row
    states them all: each kind covers the ids 0-65535 inside the container."""
    if not rows:
        return
    if not unprivileged:
        c.add(f"{here}: idmap on a privileged container, whose root is the node's root and which "
              "has no id map; remove idmap, or state `unprivileged: true`")
        return
    for n, _kind, inside, outside, count in rows:
        for side, start in (("inside", inside), ("outside", outside)):
            if start + count - 1 > ID_TOP:
                c.add(f"{here} idmap {n}: {side} {start} with count {count} ends at "
                      f"{start + count - 1}, past {ID_TOP} (4294967295 is never an id); "
                      f"state a count of at most {ID_TOP - start + 1}")
                return
    for kind in ("uid", "gid"):
        mine = [row for row in rows if row[1] == kind]
        for side, at in (("inside the container", 2), ("on the node", 3)):
            ordered = sorted(mine, key=lambda row: row[at])
            for before, after in zip(ordered, ordered[1:], strict=False):
                end = before[at] + before[4]
                if after[at] < end:
                    last = min(end, after[at] + after[4]) - 1
                    c.add(f"{here}: idmap {kind} rows {before[0]} and {after[0]} overlap {side} "
                          f"from {after[at]} to {last}; the kernel refuses a map whose ranges "
                          "overlap, state each id once")
                    return
        reach = 0
        for _n, _kind, inside, _outside, count in sorted(mine, key=lambda row: row[2]):
            if inside > reach:
                break
            reach = max(reach, inside + count)
        if reach < PVE_ID_BLOCK:
            row = f"{{type: {kind}, inside: 0, outside: 100000, count: {PVE_ID_BLOCK}}}"
            c.add(f"{here}: idmap states no {kind} row for the ids {reach}-{PVE_ID_BLOCK - 1} "
                  "inside the container; pve-container adds its default rows only where the "
                  "config has no id map line, so state the whole map, the ids "
                  f"0-{PVE_ID_BLOCK - 1} usually as `{row}`")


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


def _guest_backup(c: Check, name: str, raw: Any) -> GuestBackup | None:
    """One vzdump job, keys as the tool names them; the selection is `guests:
    all` with `exclude`, or `guests: {classes}` or `{hosts}`."""
    where = f"guest backup {name}"
    if not named(c, name, where) or not c.mapping(
            raw, where, ("host", "storage", "schedule", "keep", "guests"),
            ("exclude", "mode", "compress", "mail", "bandwidth", "content")):
        return None
    keep: dict[str, int] = {}
    if c.mapping(raw["keep"], f"{where} keep", (), BACKUP_KEEP):
        keep = {k: v for k in BACKUP_KEEP
                if (v := c.integer(raw["keep"], k, f"{where} keep", default=None, low=0))
                is not None}
        if not keep:
            c.add(f"{where} keep: names at least one of {', '.join(BACKUP_KEEP)}")
    guests, classes, hosts = raw.get("guests"), (), ()
    if guests == "all":
        pass
    elif isinstance(guests, dict) and c.mapping(guests, f"{where} guests", (),
                                                ("classes", "hosts")):
        classes = c.names(guests, "classes", f"{where} guests", pattern=NAME)
        hosts = c.names(guests, "hosts", f"{where} guests", pattern=NAME)
        if bool(classes) == bool(hosts):
            c.add(f"{where} guests: all, {{classes: [...]}} or {{hosts: [...]}}")
        guests = None
    else:
        c.add(f"{where} guests: all, {{classes: [...]}} or {{hosts: [...]}}")
        guests = None
    exclude, exclude_ids = _exclusions(c, raw, where)
    if (exclude or exclude_ids) and guests != "all":
        c.add(f"{where}: exclude goes with guests: all")
    mail = c.text(raw, "mail", where, default=None)
    if mail is not None and "@" not in mail:
        c.add(f"{where}: mail {mail!r} is no address")
    content = c.names(raw, "content", where) or ("backup",)
    bad = sorted(set(content) - STORAGE_CONTENT)
    if bad:
        c.add(f"{where}: content {', '.join(bad)} not one of {', '.join(sorted(STORAGE_CONTENT))}")
    if "backup" not in content:
        c.add(f"{where}: content holds backup, or the job has nowhere to dump")
    return GuestBackup(
        name=name, host=c.text(raw, "host", where, pattern=NAME) or "",
        storage=c.text(raw, "storage", where, pattern=NAME) or "",
        schedule=c.text(raw, "schedule", where) or "", keep=keep, guests=guests,
        classes=classes, hosts=hosts, exclude=exclude,
        mode=c.text(raw, "mode", where, default="snapshot", choices=BACKUP_MODES) or "snapshot",
        compress=c.text(raw, "compress", where, default="zstd", choices=BACKUP_COMPRESSION)
        or "zstd",
        mail=mail, bandwidth=c.integer(raw, "bandwidth", where, default=None, low=0),
        content=content, exclude_ids=exclude_ids)


def _exclusions(c: Check, raw: Any, where: str) -> tuple[tuple[str, ...], tuple[int, ...]]:
    """`exclude` lists modelled guests by name and, beside them, guests the model does
    not hold by their id on the hypervisor (the tool excludes by id either way)."""
    value = raw.get("exclude") or []
    if not isinstance(value, list):
        c.add(f"{where}: exclude is a list of guest names and ids")
        return (), ()
    names: list[str] = []
    ids: list[int] = []
    for item in value:
        if isinstance(item, str) and NAME.fullmatch(item):
            names.append(item)
        elif isinstance(item, int) and not isinstance(item, bool) and item > 0:
            ids.append(item)
        else:
            c.add(f"{where}: exclude {item!r} is neither a guest name nor a guest id")
    for dup in sorted({v for v in (*names, *ids) if (*names, *ids).count(v) > 1}, key=str):
        c.add(f"{where}: exclude lists {dup} twice")
    return tuple(dict.fromkeys(names)), tuple(dict.fromkeys(ids))


def virt_of(c: Check, data: Any) -> Virt:
    storages: dict[str, PveStorage] = {}
    images: dict[str, Image] = {}
    clusters: dict[str, Cluster] = {}
    backups: dict[str, GuestBackup] = {}
    if data is None or not c.mapping(data, "virt.yml", (),
                                     ("storages", "images", "clusters", "guest_backups")):
        return Virt(storages, images, clusters)
    for name, raw in table(c, data, "guest_backups", "virt.yml"):
        job = _guest_backup(c, name, raw)
        if job is not None:
            backups[name] = job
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
        if kind == "incus-image":
            for key in ("sha256", "ostype", "secure_boot"):
                if key in raw:
                    c.add(f"{where}: {key} on a kind incus-image; incus_container reads the "
                          "source only")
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
                                                ("ha", "quorum_device", "name")):
            clusters[name] = Cluster(
                name=name, members=c.names(raw, "members", where, pattern=NAME),
                master=c.text(raw, "master", where, pattern=NAME) or "",
                link=c.text(raw, "link", where, pattern=NAME) or "",
                ha=c.flag(raw, "ha", where),
                quorum_device=c.text(raw, "quorum_device", where, default=None, pattern=NAME),
                cluster_name=c.text(raw, "name", where, default=name,
                                    pattern=PVE_CLUSTER_NAME) or name)
    return Virt(storages, images, clusters, backups)


def _container_manager_problems(site: Site, host: Host, where: str) -> list[str]:
    """What the container's parent has to be able to create it with: one container role, and
    a row in that role's family table for the container's OS."""
    from .profile_table import container_roles  # profile_table imports the catalogue

    parent = host.placement.parent
    roles = container_roles(site, parent)
    if len(roles) > 1:
        return [f"{where}: parent {parent} lists {' and '.join(roles)}; both would create it"]
    definition = os_of(site, host.name)
    if not roles or definition is None:
        return []
    families = site.catalogue.os_families
    family = families[definition.family]
    if (families[family.like] if family.like else family).collection is not None:
        return []
    return [f"{where}: {os_stated(host)} is of family {family.name}, which has no row in "
            f"{roles[0]}'s family table"
            + ("; state `like` on the family in catalogue/os.yml (a product family with a "
               "collection)" if family.site else "")]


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
        tunnels = tunnel_interfaces(host)
        for rec in host_addresses(addresses, host.name):
            # A tunnel is the guest's own interface; the node forwards nothing.
            if rec.segment not in held and rec.interface not in tunnels:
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
        if operator_run(site, host) and place.chassis.get("onboot"):
            problems.append(f"{where}: onboot on a guest of presence on-demand, whose run state "
                            "is the operator's; leave onboot out")
        locked = prompt_pools(site, host)
        if locked and place.chassis.get("onboot"):
            problems.append(f"{where}: onboot on pool {locked[0]}, which a hand unlocks after "
                            "every boot (key: prompt); leave onboot out")
        managed = MANAGED in expand_classes(cat, host.classes)
        image = image_of(site, host)
        takes = ""
        if host.kind == "container":
            problems += _container_manager_problems(site, host, where)
            takes = " or ".join(sorted(parent_image_kinds(site, host)))
        want = f"kind {takes}, which its parent {place.parent} boots" if takes \
            else f"a kind a {host.kind} boots"
        if place.image is not None and image is None:
            problems.append(f"{where}: image {place.image} is no image of virt.yml")
        elif place.image is None and image is None and managed and host.os is not None:
            found = image_candidates(site, host)
            own = ", or state the host's own os" if host.os_defaulted else ""
            problems.append(f"{where}: {os_stated(host)}: images {', '.join(found)} all fit; name "
                            "one in the placement" if found else
                            f"{where}: {os_stated(host)}: no image of virt.yml has that os and "
                            f"{want}; add one or name one in the placement{own}")
        elif image is not None:
            if managed and host.os is not None and image.os != host.os:
                problems.append(f"{where}: {os_stated(host)}, but image {image.name} has "
                                + (f"os {image.os}" if image.os else "no os")
                                + "; a managed guest's image carries its os"
                                + (f"; name an image of {host.os} or state os: {image.os} in the "
                                   "host file" if host.os_defaulted and image.os else ""))
            if host.kind == "container" and image.kind not in takes.split(" or "):
                problems.append(f"{where}: image {image.name} is a {image.kind}; a container "
                                f"on {place.parent} takes {takes}")
            elif host.kind != "container" and image.kind in CONTAINER_IMAGE_KINDS:
                problems.append(f"{where}: image {image.name} is a {image.kind}; a container "
                                "takes a template or incus-image, a vm any other kind")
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
        qd = cluster.quorum_device
        if qd is not None:
            # The device is a host, on the link, that provides a qnetd service
            # (the row runs the product's qnetd role) and votes from outside the cluster.
            if qd not in site.hosts:
                problems.append(f"{where}: quorum_device {qd} is no host")
            elif qd in cluster.members:
                problems.append(f"{where}: quorum_device {qd} is a member; the device votes "
                                "from outside the cluster")
            elif not any(s.type == "qnetd" and qd in providers(site, s.name)
                         for s in site.services.values()):
                problems.append(f"{where}: quorum_device {qd} provides no qnetd service")
            elif not any(a.segment == cluster.link for a in host_addresses(addresses, qd)):
                problems.append(f"{where}: quorum_device {qd} holds no address on link "
                                f"{cluster.link}")
    problems += _check_guest_backups(site, addresses)
    parents = sorted({h.placement.parent for h in site.hosts.values()
                      if h.placement and h.placement.parent in site.hosts})
    for node in parents:  # where the profile declares memory; a silent one stays a query
        budget = memory_budget(site, node)
        if budget.free is not None and budget.free < 0:
            problems.append(f"host {node}: the guests that start with it take "
                            f"{budget.guests} MiB, its profile has {budget.total} MiB and "
                            f"keeps {budget.reserve} MiB for the host")
    return problems


def _check_guest_backups(site: Site, addresses: list[Address]) -> list[str]:
    """A job's host carries guests and is its cluster's master (the job is the
    datacenter's, written once); its storage is an NFS share every node reaches or a `dir`
    storage of every node; its classes exist and its hosts and exclusions are guests of
    those nodes."""
    problems: list[str] = []
    cat = site.catalogue
    for job in site.virt.guest_backups.values():
        where = f"guest backup {job.name}"
        host = site.hosts.get(job.host)
        if host is None or not any(cat.classes[c].guests for c in expand_classes(cat, host.classes)
                                   if c in cat.classes):
            problems.append(f"{where}: host {job.host} is no host that carries guests")
            continue
        cluster = cluster_of(site, job.host)
        if cluster is not None and cluster.master != job.host:
            problems.append(f"{where}: host {job.host} is a member of cluster {cluster.name}, "
                            f"whose jobs the master {cluster.master} holds")
            continue
        nodes = backup_nodes(site, job.name)
        share = site.storage.shares.get(job.storage)
        store = site.virt.storages.get(job.storage)
        if share is not None:
            svc = site.services[share.service]
            kind = cat.service_types.get(svc.type)  # an unknown type is the type check's
            if kind is None:
                continue
            if kind.exports != "nfs":
                problems.append(f"{where}: storage {job.storage} is no NFS share")
            else:
                server = svc.provider_host or ""
                held = {a.segment for a in host_addresses(addresses, server)}
                for node in nodes:
                    if not held & {a.segment for a in host_addresses(addresses, node)}:
                        problems.append(f"{where}: share {job.storage}'s server {server} holds "
                                        f"no address on a segment node {node} holds")
        elif store is not None:
            if store.type != "dir":
                problems.append(f"{where}: storage {job.storage} is {store.type}; dumps go to "
                                "a dir storage or an NFS share")
            for node in nodes:
                if node not in store.nodes:
                    problems.append(f"{where}: storage {job.storage} is not on node {node}")
        else:
            problems.append(f"{where}: storage {job.storage} is no NFS share of storage.yml "
                            "and no storage of virt.yml")
        for cls in job.classes:
            if cls not in cat.classes:
                problems.append(f"{where}: class {cls} is not in the catalogue")
        guests = {h.name for h in site.hosts.values()
                  if h.placement is not None and h.placement.parent in nodes}
        for name in (*job.hosts, *job.exclude):
            if name not in guests:
                problems.append(f"{where}: {name} is no guest of {', '.join(nodes)}")
        # An id is for a guest the model does not hold; a modelled one goes by name.
        held = {site.hosts[g].placement.vmid: g for g in guests}
        for vmid in job.exclude_ids:
            if vmid in held:
                problems.append(f"{where}: exclude id {vmid} is the modelled guest "
                                f"{held[vmid]}; exclude it by name")
    return problems


def _check_carried(site: Site, addresses: list[Address]) -> list[str]:
    """A `carries` bridge belongs to a parent, on a segment it holds no address on, once,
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
    """Share binds: a guest of a host that mounts the share; a mount is its guest and its
    path, so a path twice on one guest is refused, and so is a pinned slot twice."""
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
    rows += [(f"volume {v.name}", r) for v in site.storage.volumes.values() for r in v.mounts]
    paths: set[tuple[str, str]] = set()
    for source, row in rows:
        if (row.host, row.path) in paths:
            problems.append(f"{source}: {row.path} on {row.host} is mounted already")
        paths.add((row.host, row.path))
    for source, row in rows:
        if row.slot is None:
            continue
        other = slots.setdefault((row.host, row.slot), source)
        if other != source:
            problems.append(f"{source}: slot {row.slot} on {row.host} is {other}'s already")
    return problems
