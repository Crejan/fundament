"""The catalogue: service types, host classes, hardware profiles.

Two layers. The product catalogue ships in this package (`catalogue/`, read
through importlib.resources) and holds the product's types and classes, no
hardware. A site's catalogue is `<site>/catalogue/`, same layout, every file
optional: its own types, classes and the site's hardware profiles. The layers
merge product first; a site row named like a product row is refused, so a site
extends the product and never redefines it. A site class may imply a product
class.
"""

from __future__ import annotations

from dataclasses import replace
from functools import cache
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Any

from fundament_secrets.slots import parse_slot

from ._check import NAME, Check
from .entities import (
    BIOS_KEYS,
    CLASS_SLOT_NS,
    FIRMWARE,
    HOST_KINDS,
    PRESENCE,
    SHARE_PROTOCOLS,
    TYPE_SLOT_NS,
    Catalogue,
    CatalogueSlot,
    EndpointSpec,
    HardwareProfile,
    HostClass,
    ServiceType,
)
from .errors import ModelError
from .load_identity import command_accounts_of, grants_of
from .load_ops import contribution_of
from .params import parse_specs
from .yamlio import read_yaml

PRODUCT = resources.files(__package__) / "catalogue"
DISK_PASSPHRASE = "disk-passphrase"
TYPE_KEYS = ("units", "monitoring", "exports", "leases", "boot_files", "params", "secrets",
             "restore", "directory", "grants", "command_accounts", "observability", "own_auth",
             "trusts_proxy")
CLASS_KEYS = ("kinds", "implies", "guests", "params", "secrets", "grants", "command_accounts",
              "observability", "encrypted", "presence")


def _slots(c: Check, raw: Any, where: str, allowed: frozenset[str]) -> tuple[CatalogueSlot, ...]:
    """A `secrets` block: slots as the store's parse_slot reads them, plus the namespace."""
    if raw is None:
        return ()
    if not isinstance(raw, list):
        c.add(f"{where} secrets: a list of slots {{ns, key, kind, gate, ...}}")
        return ()
    out = []
    for n, entry in enumerate(raw):
        here = f"{where} secret {n}"
        if not isinstance(entry, dict) or entry.get("ns") not in allowed:
            c.add(f"{here}: ns is one of {', '.join(sorted(allowed))}")
            continue
        slot = parse_slot({k: v for k, v in entry.items() if k != "ns"}, here, c.problems)
        if slot is not None:
            out.append(CatalogueSlot(entry["ns"], slot))
    keys = [(s.ns, s.slot.key) for s in out]
    for ns, key in sorted({k for k in keys if keys.count(k) > 1}):
        c.add(f"{where} secrets: {ns} slot {key} declared twice")
    return tuple(out)


def _restore(c: Check, raw: Any, where: str) -> dict[str, str] | None:
    """How a provider's state is dumped and loaded back: what a service backup source reads."""
    if raw is None:
        return None
    if not c.mapping(raw, f"{where} restore", ("dump",), ("guard", "load")):
        return None
    return {k: c.text(raw, k, f"{where} restore") or "" for k in raw}


def _service_types(c: Check, data: object, where: str) -> dict[str, ServiceType]:
    out: dict[str, ServiceType] = {}
    if not isinstance(data, dict):
        c.add(f"{where}: expected a mapping of type name to type")
        return out
    for name, spec in data.items():
        here = f"{where} {name}"
        if not NAME.match(str(name)):
            c.add(f"{here}: not a valid type name")
            continue
        if not c.mapping(spec, here, ("description", "endpoints"), TYPE_KEYS):
            continue
        endpoints = []
        if not isinstance(spec["endpoints"], dict):
            c.add(f"{here}: endpoints is a mapping of endpoint name to {{port, proto}}")
            continue
        for ep_name, ep in spec["endpoints"].items():
            ep_here = f"{here} endpoint {ep_name}"
            if not NAME.match(str(ep_name)):
                c.add(f"{ep_here}: not a valid endpoint name")
            elif c.mapping(ep, ep_here, ("proto",), ("port", "icmp_types")):
                parsed = c.endpoint(ep, ep_here)
                if parsed:
                    endpoints.append(EndpointSpec(str(ep_name), *parsed,
                                                  c.icmp_types(ep, parsed[0], ep_here)))
        monitoring = spec.get("monitoring")
        if monitoring is not None:
            if c.mapping(monitoring, f"{here} monitoring", ("exporter", "endpoint", "path")):
                if monitoring["endpoint"] not in spec["endpoints"]:
                    c.add(f"{here} monitoring: endpoint {monitoring['endpoint']} is not one "
                          "of the type's endpoints")
            else:
                monitoring = None
        boot_files = spec.get("boot_files")
        if boot_files is not None and not (
                isinstance(boot_files, dict) and set(boot_files) <= FIRMWARE
                and all(isinstance(v, str) and v for v in boot_files.values())):
            c.add(f"{here}: boot_files is a mapping of firmware ({', '.join(sorted(FIRMWARE))}) "
                  "to a file name")
            boot_files = None
        out[str(name)] = ServiceType(
            name=str(name), description=str(spec["description"]), endpoints=tuple(endpoints),
            units=c.names(spec, "units", here), monitoring=monitoring,
            exports=c.text(spec, "exports", here, default=None, choices=SHARE_PROTOCOLS),
            leases=c.flag(spec, "leases", here), boot_files=boot_files,
            params=parse_specs(c, spec.get("params"), here),
            secrets=_slots(c, spec.get("secrets"), here, TYPE_SLOT_NS),
            restore=_restore(c, spec.get("restore"), here),
            directory=c.flag(spec, "directory", here),
            grants=grants_of(c, spec.get("grants"), here, origin=here),
            command_accounts=command_accounts_of(c, spec.get("command_accounts"), here, here),
            observability=contribution_of(c, spec.get("observability"), here),
            own_auth=c.flag(spec, "own_auth", here),
            trusts_proxy=c.flag(spec, "trusts_proxy", here))
    return out


def _classes(c: Check, data: object, where: str) -> dict[str, HostClass]:
    out: dict[str, HostClass] = {}
    if not isinstance(data, dict):
        c.add(f"{where}: expected a mapping of class name to class")
        return out
    for name, spec in data.items():
        here = f"{where} {name}"
        if not NAME.match(str(name)):
            c.add(f"{here}: not a valid class name")
            continue
        if not c.mapping(spec, here, ("description", "profiles"), CLASS_KEYS):
            continue
        kinds = c.names(spec, "kinds", here) if "kinds" in spec else None
        for kind in kinds or ():
            if kind not in HOST_KINDS:
                c.add(f"{here}: kind {kind} is not one of {', '.join(sorted(HOST_KINDS))}")
        out[str(name)] = HostClass(
            name=str(name), description=str(spec["description"]), kinds=kinds,
            implies=c.names(spec, "implies", here), guests=c.flag(spec, "guests", here),
            profiles=c.names(spec, "profiles", here, pattern=NAME),
            params=parse_specs(c, spec.get("params"), here),
            secrets=_slots(c, spec.get("secrets"), here, CLASS_SLOT_NS),
            grants=grants_of(c, spec.get("grants"), here, origin=here),
            command_accounts=command_accounts_of(c, spec.get("command_accounts"), here, here),
            observability=contribution_of(c, spec.get("observability"), here),
            encrypted=c.flag(spec, "encrypted", here),
            presence=c.text(spec, "presence", here, default=None, choices=PRESENCE))
    return out


HARDWARE_KEYS = ("bmc", "memory", "memory_reserve", "cores", "wol", "consoles", "bios")


def _hardware(c: Check, name: str, data: Any) -> HardwareProfile | None:
    where = f"hardware {name}"
    if not NAME.match(name):
        c.add(f"{where}: not a valid profile name")
        return None
    if not c.mapping(data, where, ("manufacturer", "model", "description", "firmware", "tpm"),
                     HARDWARE_KEYS):
        return None
    bmc = data.get("bmc")
    if bmc is not None and not c.mapping(bmc, f"{where} bmc", ("protocol",)):
        bmc = None
    bios = data.get("bios")
    if bios is not None and not c.mapping(bios, f"{where} bios", (), tuple(sorted(BIOS_KEYS))):
        bios = None
    memory = c.integer(data, "memory", where, default=None, low=1)
    reserve = c.integer(data, "memory_reserve", where, default=None, low=0)
    if memory is not None and data.get("memory_reserve") is None:  # absent or null
        c.add(f"{where}: memory needs memory_reserve, the MiB the host keeps for itself")
    elif memory is None and reserve is not None:
        c.add(f"{where}: memory_reserve without memory; declare both or neither")
    elif memory is not None and reserve is not None and reserve >= memory:
        c.add(f"{where}: memory_reserve {reserve} is not below memory {memory}")
    return HardwareProfile(
        name=name, manufacturer=c.text(data, "manufacturer", where) or "",
        model=c.text(data, "model", where) or "", description=str(data["description"]),
        firmware=c.text(data, "firmware", where, choices=FIRMWARE),
        tpm=c.flag(data, "tpm", where), bmc=bmc,
        memory=memory, memory_reserve=reserve,
        cores=c.integer(data, "cores", where, default=None, low=1),
        wol=c.flag(data, "wol", where), consoles=c.names(data, "consoles", where),
        bios=dict(bios or {}))


TYPES_FILE, CLASSES_FILE, HARDWARE_DIR = "service-types.yml", "classes.yml", "hardware"
CATALOGUE_FILES = (TYPES_FILE, CLASSES_FILE)  # the files a catalogue layer reads


def _layer(c: Check, root: Path | Traversable, required: bool) -> Catalogue:
    """One catalogue directory as it stands, before merging."""
    def data(rel: str) -> Any:
        path = root / rel
        if not path.is_file():
            if required:
                c.add(f"catalogue {root}: no {rel}")
            return None
        return read_yaml(path)

    types = data(TYPES_FILE)
    classes = data(CLASSES_FILE)
    hardware = {}
    folder = root / HARDWARE_DIR
    if folder.is_dir():
        for path in sorted(folder.iterdir(), key=lambda p: p.name):
            if path.name.endswith(".yml"):
                profile = _hardware(c, path.name[:-len(".yml")], read_yaml(path))
                if profile is not None:
                    hardware[profile.name] = profile
    return Catalogue(
        service_types=_service_types(c, types, "service type") if types is not None else {},
        classes=_classes(c, classes, "class") if classes is not None else {},
        hardware=hardware)


def _validate(c: Check, cat: Catalogue) -> None:
    for cls in cat.classes.values():
        if cls.encrypted and not any(
                s.ns == "host" and s.slot.key == DISK_PASSPHRASE and s.slot.generator == "password"
                for s in cls.secrets):
            # One passphrase per host (decision 26); shared_slots may make it fleet-wide.
            c.add(f"class {cls.name}: encrypted, so it declares the host slot "
                  f"{DISK_PASSPHRASE} with generator password")
        for implied in cls.implies:
            if implied not in cat.classes:
                c.add(f"class {cls.name}: implies {implied}, which is no class")
    models: dict[tuple[str, str], str] = {}
    for profile in cat.hardware.values():
        # manufacturer + model is the natural key an inventory export uses.
        other = models.setdefault((profile.manufacturer, profile.model), profile.name)
        if other != profile.name:
            c.add(f"hardware {profile.name}: {profile.manufacturer} {profile.model} is "
                  f"hardware {other}'s already")


def _merge(c: Check, base: Catalogue, layer: Catalogue, where: str) -> Catalogue:
    for kind, mine, theirs in (("service type", layer.service_types, base.service_types),
                               ("class", layer.classes, base.classes),
                               ("hardware", layer.hardware, base.hardware)):
        for name in sorted(set(mine) & set(theirs)):
            c.add(f"{where}: {kind} {name} is a product row; a site adds rows under its own "
                  "names and never redefines one")
    return replace(base, service_types={**base.service_types, **layer.service_types},
                   classes={**base.classes, **layer.classes},
                   hardware={**base.hardware, **layer.hardware})


@cache
def product_catalogue() -> Catalogue:
    """The product's own catalogue, shipped in this package."""
    c = Check()
    cat = _layer(c, PRODUCT, required=True)
    _validate(c, cat)
    if c.problems:
        raise ModelError(c.problems)
    return cat


def extend(base: Catalogue, *dirs: Path | str) -> Catalogue:
    """`base` with each site catalogue directory merged on top, in order."""
    c = Check()
    out = base
    for directory in dirs:
        root = Path(directory)
        if root.is_dir():
            out = _merge(c, out, _layer(c, root, required=False), f"site catalogue {root}")
    _validate(c, out)
    if c.problems:
        raise ModelError(c.problems)
    return out


def load_catalogue(*dirs: Path | str) -> Catalogue:
    """The product catalogue with the site catalogue directories `dirs` merged on top.
    Raises ModelError naming every problem."""
    return extend(product_catalogue(), *dirs)
