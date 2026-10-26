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

from ._check import DOTTED, NAME, Check
from .addressing import host_address
from .catalogue import load_catalogue
from .entities import (
    ACTIONS,
    ANY,
    BMC_PORT,
    EXPOSURES,
    GROUP_TIERS,
    GUEST_KINDS,
    HOST_KINDS,
    NFS_SEC,
    ORDERS,
    PROTOS,
    SEGMENT_ROLES,
    TLS_MODES,
    Catalogue,
    Dataset,
    DatasetMount,
    Endpoint,
    ExtraName,
    Flow,
    Group,
    Host,
    Identity,
    Job,
    Monitoring,
    Placement,
    Port,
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
from .query import expand_classes, hosts_with_class, scrape_via
from .resolve import host_addresses, resolve_addresses, resolve_names
from .yamlio import read_yaml

_REALM = re.compile(r"^[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?(\.[A-Z0-9]([A-Z0-9-]*[A-Z0-9])?)+$")
_DATASET = re.compile(r"^[a-z0-9][a-z0-9_.-]*(/[a-z0-9][a-z0-9_.-]*)*$")
CHASSIS_KEYS = ("memory", "cores", "disk", "onboot", "startup")


class _Files:
    """Where a site's files are read from: its own directory first, then the
    base site it twins. A file the twin holds replaces the base's file whole."""

    def __init__(self, site_dir: Path) -> None:
        self.dirs = [site_dir]

    def file(self, rel: str) -> Path | None:
        return next((d / rel for d in self.dirs if (d / rel).is_file()), None)

    def data(self, rel: str) -> Any:
        path = self.file(rel)
        return read_yaml(path) if path else None

    def tables(self, sub: str) -> dict[str, Path]:
        out: dict[str, Path] = {}
        for d in reversed(self.dirs):
            for path in sorted((d / sub).glob("*.yml")):
                out[path.stem] = path
        return dict(sorted(out.items()))


def _site_info(c: Check, site_dir: Path, files: _Files) -> tuple[SiteInfo | None, dict]:
    path = site_dir / "site.yml"
    if not path.is_file():
        raise ModelError([f"site {site_dir}: no site.yml"])
    data = read_yaml(path)
    if not isinstance(data, dict):
        raise ModelError([f"{path}: expected a mapping"])
    twin_of = data.get("twin_of")
    rebind: dict = {}
    if twin_of is not None:
        if not isinstance(twin_of, str) or not NAME.match(twin_of):
            raise ModelError([f"site {site_dir.name}: twin_of {twin_of!r} is not a site name"])
        base_dir = site_dir.parent / twin_of
        base = read_yaml(base_dir / "site.yml") if (base_dir / "site.yml").is_file() else None
        if not isinstance(base, dict):
            raise ModelError([f"site {site_dir.name}: twin_of {twin_of}: no site at {base_dir}"])
        if "twin_of" in base:
            raise ModelError([f"site {site_dir.name}: twin_of {twin_of}, which twins "
                              f"{base['twin_of']}; a base site is no twin"])
        rebind = data.get("rebind") or {}
        if not isinstance(rebind, dict):
            c.add(f"site {site_dir.name}: rebind is a mapping of segment to {{network, network6}}")
            rebind = {}
        files.dirs.append(base_dir)
        data = {**base, **{k: v for k, v in data.items() if k not in ("twin_of", "rebind")}}
    elif "rebind" in data:
        c.add(f"site {site_dir.name}: rebind without twin_of")
    where = f"site {data.get('name', site_dir.name)}"
    if not c.mapping({k: v for k, v in data.items() if k != "rebind"}, where,
                     ("name", "base_domain", "realm", "prefix"), ("timezone", "providers")):
        return None, rebind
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
    return SiteInfo(
        name=name or site_dir.name,
        base_domain=c.text(data, "base_domain", where, pattern=DOTTED) or "",
        realm=c.text(data, "realm", where, pattern=_REALM) or "",
        prefix=c.text(data, "prefix", where, pattern=NAME) or "",
        timezone=c.text(data, "timezone", where, default="Etc/UTC"),
        providers=providers, twin_of=twin_of), rebind


def _network(c: Check, value: Any, where: str, version: int) -> Any:
    try:
        net = ipaddress.ip_network(str(value).strip(), strict=True)
    except ValueError as exc:
        c.add(f"{where}: {exc}")
        return None
    if net.version != version:
        c.add(f"{where}: {value} is not an IPv{version} network")
        return None
    return net


def _segments(c: Check, data: Any, rebind: dict) -> dict[str, Segment]:
    out: dict[str, Segment] = {}
    if not isinstance(data, dict) or not data:
        c.add("segments.yml: expected a mapping of segment name to segment")
        return out
    for name, spec in rebind.items():
        where = f"rebind {name}"
        if name not in data:
            c.add(f"{where}: no such segment; a twin moves segments, it does not invent them")
        elif not c.mapping(spec, where, (), ("network", "network6")) or not spec:
            c.add(f"{where}: a binding is {{network, network6}}")
    for name, raw in data.items():
        where = f"segment {name}"
        if not NAME.match(str(name)):
            c.add(f"{where}: not a valid segment name")
            continue
        if not c.mapping(raw, where, ("network",),
                         ("roles", "vlan", "network6", "gateway", "zone", "port", "dhcp")):
            continue
        spec = {**raw, **(rebind.get(name) if isinstance(rebind.get(name), dict) else {})}
        network = _network(c, spec["network"], f"{where} network", 4)
        network6 = (_network(c, spec["network6"], f"{where} network6", 6)
                    if spec.get("network6") else None)
        roles = c.names(spec, "roles", where)
        for role in roles:
            if role not in SEGMENT_ROLES:
                c.add(f"{where}: role {role} is not one of {', '.join(sorted(SEGMENT_ROLES))}")
        gateway = c.integer(spec, "gateway", where, default=None)
        if network is None:
            continue
        if network6 is not None and network.prefixlen < 24:
            c.add(f"{where}: IPv6 by the hex-octet rule needs a /24 or longer, "
                  f"{network} would give two indices one octet")
        if gateway is not None:
            try:
                host_address(network, gateway, f"{where} gateway")
            except ValueError as exc:
                c.add(str(exc))
        out[name] = Segment(
            name=name, roles=roles, network=network, network6=network6,
            vlan=c.integer(spec, "vlan", where, default=None, low=1, high=4094),
            gateway=gateway, zone=c.text(spec, "zone", where, default=None, pattern=DOTTED),
            port=c.text(spec, "port", where, default=None, pattern=NAME),
            dhcp=c.flag(spec, "dhcp", where))
    segs = list(out.values())
    for i, a in enumerate(segs):
        for b in segs[i + 1:]:
            if a.network.overlaps(b.network):
                c.add(f"segment {a.name}: {a.network} overlaps segment {b.name}'s {b.network}")
            if a.network6 and b.network6 and a.network6.overlaps(b.network6):
                c.add(f"segment {a.name}: {a.network6} overlaps segment {b.name}'s {b.network6}")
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
                             ("port", "static", "plain", "retired", "ipv6", "mac")):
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
                port=c.text(raw, "port", where, default=None, pattern=NAME),
                static=c.flag(raw, "static", where), plain=c.flag(raw, "plain", where),
                retired=c.flag(raw, "retired", where), ipv6=ipv6,
                mac=c.mac(raw["mac"], where) if raw.get("mac") is not None else None))
    return tuple(rows)


def _ports(c: Check, raw: Any, where: str) -> tuple[Port, ...]:
    if not isinstance(raw, list):
        c.add(f"{where}: ports is a list of {{name, mac, members, over, description}}")
        return ()
    ports = []
    for n, spec in enumerate(raw):
        here = f"{where} port {spec.get('name', n) if isinstance(spec, dict) else n}"
        if not c.mapping(spec, here, ("name",), ("mac", "members", "over", "description")):
            continue
        name = c.text(spec, "name", here, pattern=NAME)
        if name is None:
            continue
        ports.append(Port(
            name=name, mac=c.mac(spec["mac"], here) if spec.get("mac") is not None else None,
            members=c.names(spec, "members", here),
            over=c.text(spec, "over", here, default=None),
            description=c.text(spec, "description", here, default=None)))
    names = [p.name for p in ports]
    for name in sorted({n for n in names if names.count(n) > 1}):
        c.add(f"{where}: port {name} written twice")
    for port in ports:
        for ref in (*port.members, *((port.over,) if port.over else ())):
            if ref not in names:
                c.add(f"{where} port {port.name}: {ref} is not a port")
        if port.members and not port.mac:
            # An unpinned bond takes the MAC of whichever member enslaves first.
            c.add(f"{where} port {port.name}: a bond pins its MAC; give member 0's")
    return tuple(ports)


def _host(c: Check, name: str, path: Path) -> Host | None:
    where = f"host {name}"
    if not NAME.match(name):
        c.add(f"{where}: not a valid host name")
        return None
    data = read_yaml(path)
    if not c.mapping(data, where, ("kind",),
                     ("classes", "hardware", "ports", "names", "placement")):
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
    placement = None
    if data.get("placement") is not None:
        raw = data["placement"]
        here = f"{where} placement"
        if c.mapping(raw, here, ("parent", "vmid"), ("chassis",)):
            chassis = raw.get("chassis") or {}
            if c.mapping(chassis, f"{here} chassis", (), CHASSIS_KEYS):
                parent = c.text(raw, "parent", here, pattern=NAME)
                vmid = c.integer(raw, "vmid", here, low=100)
                if parent and vmid:
                    placement = Placement(parent, vmid, dict(chassis))
    if kind is None:
        return None
    return Host(
        name=name, kind=kind, classes=c.names(data, "classes", where),
        hardware=c.text(data, "hardware", where, default=None),
        ports=_ports(c, data["ports"], where) if "ports" in data else None,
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
        if not NAME.match(str(name)):
            c.add(f"{where}: not a valid service name")
            continue
        if not c.mapping(raw, where, ("type", "provided_by"),
                         ("segment", "endpoints", "exposure", "tls", "monitoring", "units")):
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
        segment = c.text(raw, "segment", where, default=None)
        specs = {e.name: {"port": e.port, "proto": e.proto}
                 for e in (stype.endpoints if stype else ())}
        overrides = raw.get("endpoints") or {}
        if not isinstance(overrides, dict):
            c.add(f"{where}: endpoints is a mapping of endpoint name to {{port, proto, segment}}")
            overrides = {}
        for ep_name, override in overrides.items():
            here = f"{where} endpoint {ep_name}"
            if not c.mapping(override, here, (), ("port", "proto", "segment")):
                continue
            merged = {**specs.get(ep_name, {}), **override}
            if "port" not in merged or "proto" not in merged:
                c.add(f"{here}: not an endpoint of type {type_name}; give port and proto")
                continue
            specs[ep_name] = merged
        endpoints = []
        for ep_name, spec in specs.items():
            here = f"{where} endpoint {ep_name}"
            port = c.integer(spec, "port", here, low=1, high=65535)
            proto = c.text(spec, "proto", here, choices=PROTOS)
            if port and proto:
                endpoints.append(Endpoint(name, ep_name, port, proto,
                                          c.text(spec, "segment", here, default=segment)))
        out[name] = Service(
            name=name, type=type_name or "", provider_host=provider_host,
            provider_class=provider_class, endpoints=tuple(endpoints),
            exposure=c.text(raw, "exposure", where, default="internal", choices=EXPOSURES),
            tls=c.text(raw, "tls", where, default="none", choices=TLS_MODES),
            monitoring=_monitoring(c, raw.get("monitoring"),
                                   stype.monitoring if stype else None, f"{where} monitoring"),
            units=(c.names(raw, "units", where) if "units" in raw
                   else stype.units if stype else ()))
    return out


def _table(c: Check, data: dict, key: str, where: str) -> list[tuple[Any, Any]]:
    """The entries of a name-keyed table inside a file; a non-mapping is a problem."""
    value = data.get(key)
    if value is None:
        return []
    if not isinstance(value, dict):
        c.add(f"{where}: {key} is a mapping of name to entry")
        return []
    return list(value.items())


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
        if name == ANY or not NAME.match(str(name)):
            c.add(f"{where}: not a valid group name ({ANY} is reserved)")
            continue
        if c.mapping(raw, where, (), ("segments", "pools", "hosts", "groups")):
            groups[name] = SourceGroup(name, c.names(raw, "segments", where),
                                       c.names(raw, "pools", where), c.names(raw, "hosts", where),
                                       c.names(raw, "groups", where))
    for position, (name, raw) in enumerate(_table(c, data, "flows", "policy.yml")):
        where = f"flow {name}"
        if not c.mapping(raw, where, ("from", "to", "action"), ("log", "order")):
            continue
        source = _ref(c, raw["from"], f"{where} from", ("group", "segment", "host"))
        target = _ref(c, raw["to"], f"{where} to", ("service", "segment"))
        action = c.text(raw, "action", where, choices=ACTIONS)
        order = c.text(raw, "order", where, default="normal", choices=ORDERS)
        if source and target and action and order:
            flows.append(Flow(name, source, target, action, c.flag(raw, "log", where), order,
                              position))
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
        if c.mapping(raw, where, ("tier",), ("description",)):
            tier = c.text(raw, "tier", where, choices=GROUP_TIERS)
            if tier:
                groups[name] = Group(name, tier, c.text(raw, "description", where, default=""))
    raw_access = data.get("access") or {}
    if not isinstance(raw_access, dict):
        c.add("identity access: a mapping of class to the groups that may log in")
        raw_access = {}
    for cls, names in raw_access.items():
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
        if c.mapping(raw, where, ("host",)) and NAME.match(str(name)):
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
        if not c.mapping(raw, where, ("service", "export", "clients", "sec", "mount"),
                         ("dataset",)):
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
        if c.mapping(raw, where, ("host", "schedule")):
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
            elif hardware.bmc is None and any(p.name == BMC_PORT for p in host.ports or ()):
                c.add(f"{where}: port {BMC_PORT}, but hardware {hardware.name} has no BMC")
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
        for port in host.ports or ():
            # A bridge or a bond carries a member's MAC: no duplicate.
            if port.mac and port.over is None and not port.members:
                seen(port.mac, f"{host.kind} {host.name} port {port.name}")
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
            if ep.segment is not None and ep.segment not in site.segments:
                c.add(f"{here}: no segment {ep.segment}")
                continue
            for host in providers:
                own = host_addresses(addresses, host)
                if ep.segment is not None and not any(a.segment == ep.segment for a in own):
                    c.add(f"{here}: provider {host} holds no address on {ep.segment}")
                elif not own:
                    c.add(f"{here}: provider {host} holds no address")
        if svc.monitoring is not None:
            here = f"{where} monitoring"
            ep = next((e for e in svc.endpoints if e.name == svc.monitoring.endpoint), None)
            if ep is None:
                c.add(f"{here}: endpoint {svc.monitoring.endpoint} is not one of the service's")
                continue
            via = scrape_via(svc, ep)
            unknown = [s for s in via if s not in site.segments]
            if unknown:
                c.add(f"{here}: via names no segment {', '.join(unknown)}")
            elif not via:
                c.add(f"{here}: endpoint {ep.name} is on no one segment; say via")
            else:
                for host in providers:
                    if not any(a.segment in via for a in host_addresses(addresses, host)):
                        c.add(f"{here}: provider {host} holds no address on {', '.join(via)}")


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
            elif "vpn" in site.segments[seg].roles:
                c.add(f"{where}: {seg} is a pool; list it under pools")
        for seg in group.pools:
            if seg not in site.segments or "vpn" not in site.segments[seg].roles:
                c.add(f"{where}: pool {seg} is no segment with role vpn")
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
        if not svc.endpoints or svc.endpoints[0].segment is None:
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
    files = _Files(site_dir)
    info, rebind = _site_info(c, site_dir, files)
    if files.file("segments.yml") is None:
        c.add(f"site {site_dir.name}: no segments.yml")
    segments = _segments(c, files.data("segments.yml"), rebind)
    hosts = {}
    for name, path in files.tables("hosts").items():
        host = _host(c, name, path)
        if host is not None:
            hosts[name] = host
    groups, flows = _policy(c, files.data("policy.yml"))
    if info is None:
        raise ModelError(c.problems)
    site = Site(
        info=info, catalogue=catalogue, segments=segments,
        rows=_rows(c, files.tables("attachments")), hosts=hosts,
        services=_services(c, files.data("services.yml"), catalogue),
        groups=groups, flows=flows, identity=_identity(c, files.data("identity.yml")),
        storage=_storage(c, files.data("storage.yml")), jobs=_jobs(c, files.data("jobs.yml")))
    _validate_hosts(c, site)
    addresses, problems = resolve_addresses(site)
    c.problems += problems
    c.problems += resolve_names(site, addresses)[1]
    _validate_services(c, site, addresses)
    _validate_policy(c, site)
    _validate_rest(c, site)
    if c.problems:
        raise ModelError(c.problems)
    return site
