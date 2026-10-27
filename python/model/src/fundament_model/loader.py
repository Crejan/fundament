"""Read a site directory and the catalogue into a Site, and validate it.

Parsing checks each file's shape; validation checks every reference across
files and runs the derivations once, so a site that loads is a site every
query can answer. All problems are collected and raised as one ModelError.
"""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from typing import Any

from fundament_secrets.routes import parse_config

from ._check import DOTTED, NAME, Check
from .addressing import host_address
from .catalogue import load_catalogue
from .entities import (
    ACTIONS,
    ANY,
    BMC_INTERFACE,
    GROUP_TIERS,
    GUEST_KINDS,
    HOST_KINDS,
    INTERFACE_TYPES,
    NFS_SEC,
    ORDERS,
    SEGMENT_ROLES,
    TLS_MODES,
    Catalogue,
    Dataset,
    DatasetMount,
    Endpoint,
    Exposure,
    ExtraName,
    Flow,
    Group,
    Host,
    Identity,
    Interface,
    Job,
    Monitoring,
    Placement,
    Ref,
    Row,
    Segment,
    Service,
    Share,
    Site,
    SiteInfo,
    SourceGroup,
    Storage,
    ZfsPool,
)
from .errors import ModelError
from .query import expand_classes, hosts_with_class, scrape_via, serving
from .resolve import host_addresses, resolve_addresses, resolve_names
from .yamlio import read_yaml

_REALM = re.compile(r"^[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?(\.[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?)+$")
_DATASET = re.compile(r"^[a-z0-9][a-z0-9_.-]*(/[a-z0-9][a-z0-9_.-]*)*$")
# A guest's size, in the units NetBox and Infrahub take whole numbers in:
# memory in MiB, disk in GiB, vcpus as a count.
CHASSIS_INTS = {"memory": 1, "vcpus": 1, "disk": 1, "startup": 0}
CHASSIS_KEYS = (*CHASSIS_INTS, "onboot")


def _data(site_dir: Path, rel: str) -> Any:
    path = site_dir / rel
    return read_yaml(path) if path.is_file() else None


def _tables(site_dir: Path, sub: str) -> dict[str, Path]:
    return {p.stem: p for p in sorted((site_dir / sub).glob("*.yml"))}


def _table(c: Check, data: dict, key: str, where: str) -> list[tuple[Any, Any]]:
    """The entries of a name-keyed table inside a file; a non-mapping is a problem."""
    value = data.get(key)
    if value is None:
        return []
    if not isinstance(value, dict):
        c.add(f"{where}: {key} is a mapping of name to entry")
        return []
    return list(value.items())


def _named(c: Check, name: Any, where: str) -> bool:
    """Names are slugs: they key the export as much as the model."""
    if isinstance(name, str) and NAME.match(name):
        return True
    c.add(f"{where}: {name!r} is not a valid name (lower case, digits, hyphens)")
    return False


def _site_info(c: Check, site_dir: Path) -> SiteInfo | None:
    path = site_dir / "site.yml"
    if not path.is_file():
        raise ModelError([f"site {site_dir}: no site.yml"])
    data = read_yaml(path)
    where = f"site {site_dir.name}"
    if not c.mapping(data, where, ("name", "base_domain", "realm", "prefix"),
                     ("timezone", "providers", "secrets")):
        return None
    name = c.text(data, "name", where, pattern=NAME)
    if name and name != site_dir.name:
        c.add(f"{where}: name {name} differs from its directory {site_dir.name}")
    providers = data.get("providers") or {}
    if not isinstance(providers, dict):
        c.add(f"{where}: providers is a mapping of provider name to {{type, ...}}")
        providers = {}
    for key, spec in providers.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("type"), str):
            c.add(f"{where} provider {key}: a provider is {{type, ...}}")
    secrets = None
    if data.get("secrets") is not None:
        secrets = parse_config(data["secrets"], where, c.problems)
    return SiteInfo(
        name=name or site_dir.name,
        base_domain=c.text(data, "base_domain", where, pattern=DOTTED) or "",
        realm=c.text(data, "realm", where, pattern=_REALM) or "",
        prefix=c.text(data, "prefix", where, pattern=NAME) or "",
        timezone=c.text(data, "timezone", where, default="Etc/UTC"),
        providers=providers,
        secrets=secrets)


def load_site_info(site_dir: str | Path) -> SiteInfo:
    """site.yml alone, validated: for a reader that needs the site's settings, not its model."""
    c = Check()
    info = _site_info(c, Path(site_dir))
    if c.problems or info is None:
        raise ModelError(c.problems)
    return info


def _prefix(c: Check, value: Any, where: str, version: int) -> Any:
    try:
        net = ipaddress.ip_network(str(value).strip(), strict=True)
    except ValueError as exc:
        c.add(f"{where}: {exc}")
        return None
    if net.version != version:
        c.add(f"{where}: {value} is not an IPv{version} prefix")
        return None
    return net


def _segments(c: Check, data: Any) -> dict[str, Segment]:
    out: dict[str, Segment] = {}
    if not isinstance(data, dict) or not data:
        c.add("segments.yml: expected a mapping of segment name to segment")
        return out
    for name, spec in data.items():
        where = f"segment {name}"
        if not _named(c, name, where):
            continue
        if not c.mapping(spec, where, ("prefix", "role"),
                         ("prefix6", "vlan", "gateway", "zone", "interface_prefix", "dhcp")):
            continue
        prefix = _prefix(c, spec["prefix"], f"{where} prefix", 4)
        prefix6 = (_prefix(c, spec["prefix6"], f"{where} prefix6", 6)
                   if spec.get("prefix6") else None)
        role = c.text(spec, "role", where, choices=SEGMENT_ROLES)
        gateway = c.integer(spec, "gateway", where, default=None)
        if prefix is None or role is None:
            continue
        if prefix6 is not None and prefix.prefixlen < 24:
            c.add(f"{where}: IPv6 by the hex-octet rule needs a /24 or longer, "
                  f"{prefix} would give two indices one octet")
        if gateway is not None:
            try:
                host_address(prefix, gateway, f"{where} gateway")
            except ValueError as exc:
                c.add(str(exc))
        out[name] = Segment(
            name=name, role=role, prefix=prefix, prefix6=prefix6,
            vlan=c.integer(spec, "vlan", where, default=None, low=1, high=4094),
            gateway=gateway, zone=c.text(spec, "zone", where, default=None, pattern=DOTTED),
            interface_prefix=c.text(spec, "interface_prefix", where, default=None, pattern=NAME),
            dhcp=c.flag(spec, "dhcp", where))
    segs = list(out.values())
    for i, a in enumerate(segs):
        for b in segs[i + 1:]:
            if a.prefix.overlaps(b.prefix):
                c.add(f"segment {a.name}: {a.prefix} overlaps segment {b.name}'s {b.prefix}")
            if a.prefix6 and b.prefix6 and a.prefix6.overlaps(b.prefix6):
                c.add(f"segment {a.name}: {a.prefix6} overlaps segment {b.name}'s {b.prefix6}")
            if a.vlan is not None and a.vlan == b.vlan:
                c.add(f"segment {a.name}: vlan {a.vlan} is segment {b.name}'s already")
    return out


def _rows(c: Check, tables: dict[str, Path]) -> tuple[Row, ...]:
    rows = []
    for segment, path in tables.items():
        data = read_yaml(path) or {}
        if not isinstance(data, dict):
            c.add(f"attachments {segment}: a table is a mapping of index to row")
            continue
        for key, raw in data.items():
            where = f"attachments {segment} {key}"
            if isinstance(key, bool) or not isinstance(key, int):
                c.add(f"{where}: an index is an integer")
                continue
            if not c.mapping(raw, where, ("owner",),
                             ("interface", "static", "plain", "retired", "ipv6", "mac")):
                continue
            owner = c.text(raw, "owner", where, pattern=NAME)
            ipv6 = raw.get("ipv6")
            if ipv6 is not None and ipv6 is not False and not isinstance(ipv6, str):
                c.add(f"{where}: ipv6 is false or an interface id like ::a")
                ipv6 = None
            if owner is None:
                continue
            rows.append(Row(
                segment=segment, index=key, owner=owner,
                interface=c.text(raw, "interface", where, default=None, pattern=NAME),
                static=c.flag(raw, "static", where), plain=c.flag(raw, "plain", where),
                retired=c.flag(raw, "retired", where), ipv6=ipv6,
                mac=c.mac(raw["mac"], where) if raw.get("mac") is not None else None))
    return tuple(rows)


def _interfaces(c: Check, raw: Any, where: str) -> tuple[Interface, ...]:
    if not isinstance(raw, list):
        c.add(f"{where}: interfaces is a list of {{name, type, mac, members, parent, bridge}}")
        return ()
    out = []
    for n, spec in enumerate(raw):
        here = f"{where} interface {spec.get('name', n) if isinstance(spec, dict) else n}"
        if not c.mapping(spec, here, ("name", "type"),
                         ("mac", "members", "parent", "bridge", "description")):
            continue
        name = c.text(spec, "name", here, pattern=NAME)
        kind = c.text(spec, "type", here, choices=INTERFACE_TYPES)
        if name is None or kind is None:
            continue
        out.append(Interface(
            name=name, type=kind,
            mac=c.mac(spec["mac"], here) if spec.get("mac") is not None else None,
            members=c.names(spec, "members", here),
            parent=c.text(spec, "parent", here, default=None),
            bridge=c.text(spec, "bridge", here, default=None),
            description=c.text(spec, "description", here, default=None)))
    by_name = {i.name: i for i in out}
    names = [i.name for i in out]
    for name in sorted({n for n in names if names.count(n) > 1}):
        c.add(f"{where}: interface {name} written twice")
    for iface in out:
        here = f"{where} interface {iface.name}"
        for ref in (*iface.members, *(r for r in (iface.parent, iface.bridge) if r)):
            if ref not in by_name:
                c.add(f"{here}: {ref} is not an interface")
        if (iface.type == "vlan") != (iface.parent is not None):
            c.add(f"{here}: a vlan has a parent, and only a vlan")
        if (iface.type == "bond") != bool(iface.members):
            c.add(f"{here}: a bond has members, and only a bond")
        if iface.type == "bond" and not iface.mac:
            # An unpinned bond takes the MAC of whichever member enslaves first.
            c.add(f"{here}: a bond pins its MAC; give member 0's")
        if iface.bridge and iface.bridge in by_name and by_name[iface.bridge].type != "bridge":
            c.add(f"{here}: bridge {iface.bridge} is a {by_name[iface.bridge].type}")
        if iface.type in ("vlan", "wireguard") and iface.mac:
            c.add(f"{here}: a {iface.type} has no MAC of its own")
    return tuple(out)


def _placement(c: Check, raw: Any, where: str) -> Placement | None:
    here = f"{where} placement"
    if not c.mapping(raw, here, ("parent", "vmid"), ("chassis",)):
        return None
    chassis = raw.get("chassis") or {}
    if not c.mapping(chassis, f"{here} chassis", (), CHASSIS_KEYS):
        return None
    for key, low in CHASSIS_INTS.items():
        c.integer(chassis, key, f"{here} chassis", default=None, low=low)
    c.flag(chassis, "onboot", f"{here} chassis", default=True)
    parent = c.text(raw, "parent", here, pattern=NAME)
    vmid = c.integer(raw, "vmid", here, low=100)
    return Placement(parent, vmid, dict(chassis)) if parent and vmid else None


def _host(c: Check, name: str, path: Path) -> Host | None:
    where = f"host {name}"
    if not _named(c, name, where):
        return None
    data = read_yaml(path)
    if not c.mapping(data, where, ("kind",),
                     ("classes", "hardware", "interfaces", "names", "placement")):
        return None
    kind = c.text(data, "kind", where, choices=HOST_KINDS)
    extra = []
    raw_names = data.get("names") or []
    if not isinstance(raw_names, list):
        c.add(f"{where}: names is a list of {{name, at}}")
        raw_names = []
    for entry in raw_names:
        if c.mapping(entry, f"{where} names", ("name",), ("at",)):
            label = c.text(entry, "name", f"{where} names", pattern=DOTTED)
            if label:
                extra.append(ExtraName(label, c.text(entry, "at", f"{where} name {label}",
                                                     default=None)))
    placement = (_placement(c, data["placement"], where)
                 if data.get("placement") is not None else None)
    if kind is None:
        return None
    return Host(
        name=name, kind=kind, classes=c.names(data, "classes", where),
        hardware=c.text(data, "hardware", where, default=None),
        interfaces=(_interfaces(c, data["interfaces"], where)
                    if "interfaces" in data else None),
        names=tuple(extra), placement=placement)


def _monitoring(c: Check, raw: Any, base: dict | None, where: str) -> Monitoring | None:
    if raw is False or (raw is None and base is None):
        return None
    if raw is not None and not c.mapping(raw, where, (), ("exporter", "endpoint", "path", "via")):
        return None
    merged = {**(base or {}), **(raw or {})}
    if not c.mapping(merged, where, ("exporter", "endpoint", "path"), ("via",)):
        return None
    return Monitoring(exporter=c.text(merged, "exporter", where, pattern=NAME) or "",
                      endpoint=str(merged["endpoint"]), path=str(merged["path"]),
                      via=c.names(merged, "via", where))


def _services(c: Check, data: Any, catalogue: Catalogue) -> dict[str, Service]:
    out: dict[str, Service] = {}
    if data is None:
        return out
    if not isinstance(data, dict):
        c.add("services.yml: expected a mapping of service name to service")
        return out
    for name, raw in data.items():
        where = f"service {name}"
        if not _named(c, name, where):
            continue
        if not c.mapping(raw, where, ("type", "provided_by"),
                         ("segments", "endpoints", "exposure", "tls", "monitoring", "units")):
            continue
        type_name = c.text(raw, "type", where)
        stype = catalogue.service_types.get(type_name) if type_name else None
        if type_name and stype is None:
            c.add(f"{where}: unknown service type {type_name}")
        by = raw["provided_by"]
        provider_host = provider_class = None
        if isinstance(by, dict) and len(by) == 1 and set(by) <= {"host", "class"}:
            provider_host = c.text(by, "host", where, default=None)
            provider_class = c.text(by, "class", where, default=None)
        else:
            c.add(f"{where}: provided_by is {{host: <name>}} or {{class: <name>}}")
        segments = c.names(raw, "segments", where)
        specs: dict[str, dict] = {}
        for e in stype.endpoints if stype else ():
            specs[e.name] = {"proto": e.proto}
            if e.ports is not None:
                specs[e.name]["port"] = str(e.ports) if e.ports.first != e.ports.last else (
                    e.ports.first)
        overrides = raw.get("endpoints") or {}
        if not isinstance(overrides, dict):
            c.add(f"{where}: endpoints is a mapping of endpoint name to "
                  "{port, proto, segments}")
            overrides = {}
        for ep_name, override in overrides.items():
            here = f"{where} endpoint {ep_name}"
            if not _named(c, ep_name, here) or not c.mapping(
                    override, here, (), ("port", "proto", "segments")):
                continue
            merged = {**specs.get(ep_name, {}), **override}
            if "proto" not in merged:
                c.add(f"{here}: not an endpoint of type {type_name}; give proto and port")
                continue
            specs[ep_name] = merged
        endpoints = []
        for ep_name, spec in specs.items():
            here = f"{where} endpoint {ep_name}"
            parsed = c.endpoint(spec, here)
            if parsed:
                own = c.names(spec, "segments", here) if "segments" in spec else segments
                endpoints.append(Endpoint(name, ep_name, *parsed, own))
        exposure = None
        if raw.get("exposure") is not None:
            if c.mapping(raw["exposure"], f"{where} exposure", ("segment", "index")):
                segment = c.text(raw["exposure"], "segment", f"{where} exposure")
                index = c.integer(raw["exposure"], "index", f"{where} exposure", low=1)
                if segment and index:
                    exposure = Exposure(segment, index)
        out[name] = Service(
            name=name, type=type_name or "", provider_host=provider_host,
            provider_class=provider_class, endpoints=tuple(endpoints), exposure=exposure,
            tls=c.text(raw, "tls", where, default="none", choices=TLS_MODES),
            monitoring=_monitoring(c, raw.get("monitoring"),
                                   stype.monitoring if stype else None, f"{where} monitoring"),
            units=(c.names(raw, "units", where) if "units" in raw
                   else stype.units if stype else ()))
    return out


def _ref(c: Check, value: Any, where: str, kinds: tuple[str, ...]) -> Ref | None:
    if isinstance(value, str) and "group" in kinds:
        return Ref("group", value)
    if isinstance(value, dict) and len(value) == 1:
        ((kind, name),) = value.items()
        if kind in kinds and isinstance(name, str):
            return Ref(kind, name)
    spelled = [("<group>" if k == "group" else f"{{{k}: <name>}}") for k in kinds]
    c.add(f"{where}: expected {' or '.join(spelled)}")
    return None


def _policy(c: Check, data: Any) -> tuple[dict[str, SourceGroup], tuple[Flow, ...]]:
    groups: dict[str, SourceGroup] = {}
    flows: list[Flow] = []
    if data is None:
        return groups, ()
    if not c.mapping(data, "policy.yml", (), ("groups", "flows")):
        return groups, ()
    for name, raw in _table(c, data, "groups", "policy.yml"):
        where = f"source group {name}"
        if name == ANY:
            c.add(f"{where}: {ANY} is reserved")
            continue
        if _named(c, name, where) and c.mapping(raw, where, (), ("segments", "hosts", "groups")):
            groups[name] = SourceGroup(name, c.names(raw, "segments", where),
                                       c.names(raw, "hosts", where), c.names(raw, "groups", where))
    for position, (name, raw) in enumerate(_table(c, data, "flows", "policy.yml")):
        where = f"flow {name}"
        if not _named(c, name, where) or not c.mapping(
                raw, where, ("from", "to", "action"), ("log", "order", "description")):
            continue
        source = _ref(c, raw["from"], f"{where} from", ("group", "segment", "host"))
        target = _ref(c, raw["to"], f"{where} to", ("service", "segment"))
        action = c.text(raw, "action", where, choices=ACTIONS)
        order = c.text(raw, "order", where, default="normal", choices=ORDERS)
        if source and target and action and order:
            flows.append(Flow(name, source, target, action, c.flag(raw, "log", where), order,
                              position, c.text(raw, "description", where, default=None)))
    return groups, tuple(flows)


def _identity(c: Check, data: Any) -> Identity:
    groups: dict[str, Group] = {}
    access: dict[str, tuple[str, ...]] = {}
    if data is None:
        return Identity(groups, access)
    if not c.mapping(data, "identity.yml", (), ("groups", "access")):
        return Identity(groups, access)
    for name, raw in _table(c, data, "groups", "identity.yml"):
        where = f"identity group {name}"
        if _named(c, name, where) and c.mapping(raw, where, ("tier",), ("description",)):
            tier = c.text(raw, "tier", where, choices=GROUP_TIERS)
            if tier:
                groups[name] = Group(name, tier, c.text(raw, "description", where, default=""))
    for cls, names in _table(c, data, "access", "identity.yml"):
        access[cls] = c.names({"groups": names}, "groups", f"identity access {cls}")
    return Identity(groups, access)


def _storage(c: Check, data: Any) -> Storage:
    pools: dict[str, ZfsPool] = {}
    datasets: dict[str, Dataset] = {}
    shares: dict[str, Share] = {}
    if data is None:
        return Storage(pools, datasets, shares)
    if not c.mapping(data, "storage.yml", (), ("pools", "datasets", "shares")):
        return Storage(pools, datasets, shares)
    for name, raw in _table(c, data, "pools", "storage.yml"):
        where = f"pool {name}"
        if _named(c, name, where) and c.mapping(raw, where, ("host",)):
            pools[name] = ZfsPool(name, c.text(raw, "host", where) or "")
    for name, raw in _table(c, data, "datasets", "storage.yml"):
        where = f"dataset {name}"
        if not _DATASET.match(str(name)):
            c.add(f"{where}: not a dataset path")
            continue
        if not c.mapping(raw, where, (), ("quota", "backup", "mounts")):
            continue
        mounts = []
        for mount in raw.get("mounts") or []:
            if c.mapping(mount, f"{where} mount", ("host", "path")):
                path = c.text(mount, "path", f"{where} mount")
                if path and not path.startswith("/"):
                    c.add(f"{where} mount: path {path} is not absolute")
                mounts.append(DatasetMount(str(mount["host"]), path or ""))
        datasets[name] = Dataset(name, c.text(raw, "quota", where, default=None),
                                 c.flag(raw, "backup", where), tuple(mounts))
    for name, raw in _table(c, data, "shares", "storage.yml"):
        where = f"share {name}"
        if not _named(c, name, where) or not c.mapping(
                raw, where, ("service", "export", "clients", "sec", "mount"), ("dataset",)):
            continue
        mount = raw["mount"]
        if not c.mapping(mount, f"{where} mount", ("path", "classes"), ("options",)):
            continue
        clients = _ref(c, raw["clients"], f"{where} clients", ("group", "segment"))
        export = c.text(raw, "export", where) or ""
        path = c.text(mount, "path", f"{where} mount") or ""
        for value in (export, path):
            if value and not value.startswith("/"):
                c.add(f"{where}: {value} is not an absolute path")
        sec = c.text(raw, "sec", where, choices=NFS_SEC)
        if clients and sec:
            shares[name] = Share(
                name=name, service=c.text(raw, "service", where) or "",
                dataset=c.text(raw, "dataset", where, default=None), export=export,
                clients=clients, sec=sec, mount_path=path,
                options=c.names(mount, "options", f"{where} mount"),
                classes=c.names(mount, "classes", f"{where} mount"))
    return Storage(pools, datasets, shares)


def _jobs(c: Check, data: Any) -> dict[str, Job]:
    out: dict[str, Job] = {}
    for name, raw in _table(c, {"jobs": data}, "jobs", "jobs.yml"):
        where = f"job {name}"
        if _named(c, name, where) and c.mapping(raw, where, ("host", "schedule")):
            out[name] = Job(name, str(raw["host"]), str(raw["schedule"]))
    return out


def _validate_hosts(c: Check, site: Site) -> None:
    cat = site.catalogue
    vmids: dict[int, str] = {}
    for host in site.hosts.values():
        where = f"{host.kind} {host.name}"
        for cls in host.classes:
            if cls not in cat.classes:
                c.add(f"{where}: class {cls} is not in the catalogue")
        for cls in sorted(expand_classes(cat, host.classes)):
            spec = cat.classes.get(cls)
            if spec and spec.kinds is not None and host.kind not in spec.kinds:
                c.add(f"{where}: class {cls} is for {', '.join(spec.kinds)}, not {host.kind}")
        if host.hardware is not None:
            hardware = cat.hardware.get(host.hardware)
            if hardware is None:
                c.add(f"{where}: hardware {host.hardware} is not in the catalogue")
            elif hardware.bmc is None and any(i.name == BMC_INTERFACE
                                              for i in host.interfaces or ()):
                c.add(f"{where}: interface {BMC_INTERFACE}, but hardware {hardware.name} "
                      "has no BMC")
        if host.kind in GUEST_KINDS and host.placement is None:
            c.add(f"{where}: a {host.kind} needs a placement")
        if host.kind not in GUEST_KINDS and host.placement is not None:
            c.add(f"{where}: only a container or a vm has a placement")
        if host.placement is not None:
            parent = site.hosts.get(host.placement.parent)
            if parent is None:
                c.add(f"{where}: placement parent {host.placement.parent} is no host")
            elif parent.kind != "machine" or not any(
                    cat.classes[cls].guests for cls in expand_classes(cat, parent.classes)
                    if cls in cat.classes):
                c.add(f"{where}: parent {parent.name} is no machine of a class that carries guests")
            other = vmids.setdefault(host.placement.vmid, host.name)
            if other != host.name:
                c.add(f"{where}: vmid {host.placement.vmid} is {other}'s already")
    macs: dict[str, str] = {}

    def seen(mac: str, here: str) -> None:
        other = macs.setdefault(mac, here)
        if other != here:
            c.add(f"duplicate mac {mac}: {other} and {here}")

    for host in site.hosts.values():
        for iface in host.interfaces or ():
            # A bridge or a bond carries a member's MAC: no duplicate.
            if iface.mac and iface.type == "ethernet":
                seen(iface.mac, f"{host.kind} {host.name} interface {iface.name}")
    for row in site.rows:
        if row.mac:
            seen(row.mac, f"attachments {row.segment} {row.index} ({row.owner})")


def _validate_services(c: Check, site: Site, addresses: list) -> None:
    cat = site.catalogue
    for svc in site.services.values():
        where = f"service {svc.name}"
        providers: list[str] = []
        if svc.provider_host is not None:
            if svc.provider_host in site.hosts:
                providers = [svc.provider_host]
            else:
                c.add(f"{where}: provided_by host {svc.provider_host} is no host")
        elif svc.provider_class is not None:
            if svc.provider_class not in cat.classes:
                c.add(f"{where}: provided_by class {svc.provider_class} is not in the catalogue")
            else:
                providers = hosts_with_class(site, svc.provider_class)
                if not providers:
                    c.add(f"{where}: provided_by class {svc.provider_class}, "
                          "but no host has that class")
        for ep in svc.endpoints:
            here = f"{where} endpoint {ep.name}"
            unknown = [s for s in ep.segments if s not in site.segments]
            if unknown:
                c.add(f"{here}: no segment {', '.join(unknown)}")
                continue
            for host in providers:
                own = {a.segment for a in host_addresses(addresses, host)}
                missing = [s for s in ep.segments if s not in own]
                if missing:
                    c.add(f"{here}: provider {host} holds no address on {', '.join(missing)}")
                elif not own:
                    c.add(f"{here}: provider {host} holds no address")
        if svc.exposure is not None:
            here = f"{where} exposure"
            seg = site.segments.get(svc.exposure.segment)
            if seg is None or seg.role != "public":
                c.add(f"{here}: {svc.exposure.segment} is no segment with role public")
            elif not any(r.segment == seg.name and r.index == svc.exposure.index
                         for r in site.rows):
                c.add(f"{here}: no attachment at {seg.name} {svc.exposure.index}")
        if svc.monitoring is not None:
            here = f"{where} monitoring"
            ep = next((e for e in svc.endpoints if e.name == svc.monitoring.endpoint), None)
            if ep is None or ep.ports is None or ep.ports.first != ep.ports.last:
                c.add(f"{here}: endpoint {svc.monitoring.endpoint} is no one-port endpoint "
                      "of the service")
                continue
            via = scrape_via(svc, ep)
            unknown = [s for s in via if s not in site.segments]
            if unknown:
                c.add(f"{here}: via names no segment {', '.join(unknown)}")
                continue
            for host in providers:
                own = {a.segment for a in host_addresses(addresses, host)}
                if not (own & set(via) if via else len(own) == 1):
                    c.add(f"{here}: provider {host} holds no address on "
                          f"{', '.join(via) if via else 'exactly one segment'}; say via")


def _validate_dhcp(c: Check, site: Site, addresses: list) -> None:
    """Who serves each pool: exactly one DHCP provider on a segment with a
    pool, none on one without, at most one boot provider and only where
    there is a pool."""
    for seg in site.segments.values():
        where = f"segment {seg.name}"
        servers = serving(site, addresses, seg.name, lambda t: t.leases)
        boot = serving(site, addresses, seg.name, lambda t: bool(t.boot_files))
        if seg.dhcp and len(servers) != 1:
            c.add(f"{where}: has a pool, but {len(servers)} DHCP provider(s) have an endpoint "
                  "on it; it needs one")
        if not seg.dhcp and servers:
            c.add(f"{where}: no pool, yet service {servers[0][0]} serves DHCP on it")
        if boot and not seg.dhcp:
            c.add(f"{where}: no pool, yet service {boot[0][0]} boots clients on it")
        if len(boot) > 1:
            c.add(f"{where}: {len(boot)} boot providers; a pool hands out one next server")
    for svc in site.services.values():
        stype = site.catalogue.service_types.get(svc.type)
        if stype is None or not (stype.leases or stype.boot_files):
            continue
        for ep in svc.endpoints:
            if not ep.segments:
                c.add(f"service {svc.name} endpoint {ep.name}: a {svc.type} endpoint names "
                      "its segments")


def _validate_ref(c: Check, site: Site, ref: Ref, where: str) -> None:
    known = {"group": site.groups, "segment": site.segments, "host": site.hosts,
             "service": site.services}[ref.kind]
    if ref.name not in known and not (ref.kind == "group" and ref.name == ANY):
        c.add(f"{where}: no such {ref.kind} {ref.name}")


def _validate_policy(c: Check, site: Site) -> None:
    for group in site.groups.values():
        where = f"source group {group.name}"
        for seg in group.segments:
            if seg not in site.segments:
                c.add(f"{where}: no such segment {seg}")
        for host in group.hosts:
            if host not in site.hosts:
                c.add(f"{where}: no such host {host}")
        for member in group.groups:
            if member not in site.groups and member != ANY:
                c.add(f"{where}: no such group {member}")

    def cycle(name: str, stack: tuple[str, ...]) -> None:
        if name in stack:
            c.add(f"source group {stack[0]}: groups form a cycle "
                  f"{' -> '.join((*stack[stack.index(name):], name))}")
            return
        for member in site.groups[name].groups if name in site.groups else ():
            cycle(member, (*stack, name))

    for name in site.groups:
        cycle(name, ())
    for flow in site.flows:
        _validate_ref(c, site, flow.source, f"flow {flow.name} from")
        _validate_ref(c, site, flow.target, f"flow {flow.name} to")


def _validate_rest(c: Check, site: Site) -> None:
    cat = site.catalogue
    for cls, groups in site.identity.access.items():
        if cls not in cat.classes:
            c.add(f"identity access {cls}: class {cls} is not in the catalogue")
        for group in groups:
            if group not in site.identity.groups:
                c.add(f"identity access {cls}: no identity group {group}")
    for pool in site.storage.pools.values():
        if pool.host not in site.hosts:
            c.add(f"pool {pool.name}: no such host {pool.host}")
    for ds in site.storage.datasets.values():
        pool = site.storage.pools.get(ds.name.split("/")[0])
        if pool is None:
            c.add(f"dataset {ds.name}: no pool {ds.name.split('/')[0]}")
            continue
        for mount in ds.mounts:
            host = site.hosts.get(mount.host)
            if host is None:
                c.add(f"dataset {ds.name}: mount on {mount.host}, which is no host")
            elif host.name != pool.host and (host.placement is None
                                             or host.placement.parent != pool.host):
                c.add(f"dataset {ds.name}: mount on {host.name}, which does not run on "
                      f"the pool's host {pool.host}")
    for share in site.storage.shares.values():
        where = f"share {share.name}"
        _validate_ref(c, site, share.clients, f"{where} clients")
        for cls in share.classes:
            if cls not in cat.classes:
                c.add(f"{where}: class {cls} is not in the catalogue")
        svc = site.services.get(share.service)
        if svc is None:
            c.add(f"{where}: no such service {share.service}")
            continue
        stype = cat.service_types.get(svc.type)
        if stype is None:
            continue  # reported with the service
        if stype.exports != "nfs":
            c.add(f"{where}: service {svc.name} is a {svc.type}, which exports no share")
        if svc.provider_host is None:
            c.add(f"{where}: service {svc.name} is provided by a class; a share needs one host")
            continue
        if not svc.endpoints or not svc.endpoints[0].segments:
            c.add(f"{where}: service {svc.name} names no segment its clients mount from")
        if share.dataset is not None:
            ds = site.storage.datasets.get(share.dataset)
            if ds is None:
                c.add(f"{where}: no dataset {share.dataset}")
            elif not any(m.host == svc.provider_host and m.path == share.export
                         for m in ds.mounts):
                c.add(f"{where}: dataset {share.dataset} is not mounted at {share.export} "
                      f"on {svc.provider_host}")
    for job in site.jobs.values():
        if job.host not in site.hosts:
            c.add(f"job {job.name}: no such host {job.host}")


def load_site(site_dir: Path | str, catalogue: Catalogue | Path | str) -> Site:
    """The site under `site_dir`, validated against `catalogue` (a loaded
    Catalogue or its directory). Raises ModelError naming every problem."""
    site_dir = Path(site_dir).resolve()
    if not site_dir.is_dir():
        raise ModelError([f"site {site_dir}: no such directory"])
    if not isinstance(catalogue, Catalogue):
        catalogue = load_catalogue(catalogue)
    c = Check()
    info = _site_info(c, site_dir)
    if not (site_dir / "segments.yml").is_file():
        c.add(f"site {site_dir.name}: no segments.yml")
    segments = _segments(c, _data(site_dir, "segments.yml"))
    hosts = {}
    for name, path in _tables(site_dir, "hosts").items():
        host = _host(c, name, path)
        if host is not None:
            hosts[name] = host
    groups, flows = _policy(c, _data(site_dir, "policy.yml"))
    if info is None:
        raise ModelError(c.problems)
    site = Site(
        info=info, catalogue=catalogue, segments=segments,
        rows=_rows(c, _tables(site_dir, "attachments")), hosts=hosts,
        services=_services(c, _data(site_dir, "services.yml"), catalogue),
        groups=groups, flows=flows, identity=_identity(c, _data(site_dir, "identity.yml")),
        storage=_storage(c, _data(site_dir, "storage.yml")),
        jobs=_jobs(c, _data(site_dir, "jobs.yml")))
    _validate_hosts(c, site)
    addresses, problems = resolve_addresses(site)
    c.problems += problems
    c.problems += resolve_names(site, addresses)[1]
    _validate_services(c, site, addresses)
    _validate_dhcp(c, site, addresses)
    _validate_policy(c, site)
    _validate_rest(c, site)
    if c.problems:
        raise ModelError(c.problems)
    return site
