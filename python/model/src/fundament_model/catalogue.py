"""The product catalogue: service types, host classes, hardware profiles.

Product-level data every site shares; a site references it by name and never
copies it.
"""

from __future__ import annotations

from pathlib import Path

from ._check import NAME, Check
from .entities import (
    FIRMWARE,
    HOST_KINDS,
    PROTOS,
    Catalogue,
    EndpointSpec,
    HardwareProfile,
    HostClass,
    ServiceType,
)
from .errors import ModelError
from .yamlio import read_yaml


def _service_types(c: Check, data: object, where: str) -> dict[str, ServiceType]:
    out: dict[str, ServiceType] = {}
    if not isinstance(data, dict):
        c.add(f"{where}: expected a mapping of type name to type")
        return out
    for name, spec in data.items():
        here = f"{where} {name}"
        if not c.mapping(spec, here, ("description", "endpoints"),
                         ("units", "monitoring", "exports")):
            continue
        endpoints = []
        if not isinstance(spec["endpoints"], dict):
            c.add(f"{here}: endpoints is a mapping of endpoint name to {{port, proto}}")
            continue
        for ep_name, ep in spec["endpoints"].items():
            ep_here = f"{here} endpoint {ep_name}"
            if c.mapping(ep, ep_here, ("port", "proto")):
                port = c.integer(ep, "port", ep_here, low=1, high=65535)
                proto = c.text(ep, "proto", ep_here, choices=PROTOS)
                if port and proto:
                    endpoints.append(EndpointSpec(str(ep_name), port, proto))
        monitoring = spec.get("monitoring")
        if monitoring is not None:
            if c.mapping(monitoring, f"{here} monitoring", ("exporter", "endpoint", "path")):
                if monitoring["endpoint"] not in spec["endpoints"]:
                    c.add(f"{here} monitoring: endpoint {monitoring['endpoint']} is not one "
                          "of the type's endpoints")
            else:
                monitoring = None
        out[str(name)] = ServiceType(
            name=str(name), description=str(spec["description"]), endpoints=tuple(endpoints),
            units=c.names(spec, "units", here), monitoring=monitoring,
            exports=c.text(spec, "exports", here, default=None, choices={"nfs"}))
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
        if not c.mapping(spec, here, ("description", "profiles"), ("kinds", "implies", "guests")):
            continue
        kinds = c.names(spec, "kinds", here) if "kinds" in spec else None
        for kind in kinds or ():
            if kind not in HOST_KINDS:
                c.add(f"{here}: kind {kind} is not one of {', '.join(sorted(HOST_KINDS))}")
        out[str(name)] = HostClass(
            name=str(name), description=str(spec["description"]), kinds=kinds,
            implies=c.names(spec, "implies", here), guests=c.flag(spec, "guests", here),
            profiles=c.names(spec, "profiles", here, pattern=NAME))
    for cls in out.values():
        for implied in cls.implies:
            if implied not in out:
                c.add(f"{where} {cls.name}: implies {implied}, which is no class")
    return out


def _hardware(c: Check, path: Path) -> HardwareProfile | None:
    where = f"hardware {path.stem}"
    data = read_yaml(path)
    if not c.mapping(data, where, ("description", "firmware", "tpm"), ("bmc",)):
        return None
    bmc = data.get("bmc")
    if bmc is not None and not c.mapping(bmc, f"{where} bmc", ("protocol",), ("console",)):
        bmc = None
    return HardwareProfile(
        name=path.stem, description=str(data["description"]),
        firmware=c.text(data, "firmware", where, choices=FIRMWARE),
        tpm=c.flag(data, "tpm", where), bmc=bmc)


def load_catalogue(directory: Path | str) -> Catalogue:
    """The catalogue under `directory`: service-types.yml, classes.yml and
    hardware/<model>.yml. Raises ModelError naming every problem."""
    root = Path(directory)
    c = Check()
    for required in ("service-types.yml", "classes.yml"):
        if not (root / required).is_file():
            c.add(f"catalogue {root}: no {required}")
    if c.problems:
        raise ModelError(c.problems)
    types = _service_types(c, read_yaml(root / "service-types.yml"), "service type")
    classes = _classes(c, read_yaml(root / "classes.yml"), "class")
    hardware = {}
    for path in sorted((root / "hardware").glob("*.yml")):
        profile = _hardware(c, path)
        if profile is not None:
            hardware[profile.name] = profile
    if c.problems:
        raise ModelError(c.problems)
    return Catalogue(service_types=types, classes=classes, hardware=hardware)
