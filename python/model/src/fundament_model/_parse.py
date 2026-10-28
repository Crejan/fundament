"""Helpers every site-file parser shares: file access, name-keyed tables, slugs, prefixes, refs."""

from __future__ import annotations

import ipaddress
from pathlib import Path
from typing import Any

from fundament_secrets.errors import RefError
from fundament_secrets.refs import parse_ref

from ._check import NAME, Check
from .entities import ANY, INTERNET, Ref, Site
from .yamlio import read_yaml


def data_of(site_dir: Path, rel: str) -> Any:
    path = site_dir / rel
    return read_yaml(path) if path.is_file() else None


def tables_of(site_dir: Path, sub: str) -> dict[str, Path]:
    return {p.stem: p for p in sorted((site_dir / sub).glob("*.yml"))}


def table(c: Check, data: dict, key: str, where: str) -> list[tuple[Any, Any]]:
    """The entries of a name-keyed table inside a file; a non-mapping is a problem."""
    value = data.get(key)
    if value is None:
        return []
    if not isinstance(value, dict):
        c.add(f"{where}: {key} is a mapping of name to entry")
        return []
    return list(value.items())


def named(c: Check, name: Any, where: str) -> bool:
    """Names are slugs: they key the export as much as the model."""
    if isinstance(name, str) and NAME.fullmatch(name):
        return True
    c.add(f"{where}: {name!r} is not a valid name (lower case, digits, hyphens)")
    return False


def prefix_of(c: Check, value: Any, where: str, version: int) -> Any:
    try:
        net = ipaddress.ip_network(str(value).strip(), strict=True)
    except ValueError as exc:
        c.add(f"{where}: {exc}")
        return None
    if net.version != version:
        c.add(f"{where}: {value} is not an IPv{version} prefix")
        return None
    return net


def ref_of(c: Check, value: Any, where: str, kinds: tuple[str, ...]) -> Ref | None:
    """A source or target: a group by bare name, `internet` bare, `{interface:
    {host, name}}`, or `{<kind>: <name>}`."""
    if value == INTERNET and "internet" in kinds:
        return Ref("internet", INTERNET)
    if isinstance(value, str) and "group" in kinds:
        return Ref("group", value)
    if isinstance(value, dict) and len(value) == 1:
        ((kind, name),) = value.items()
        if kind == "interface" and "interface" in kinds:
            if c.mapping(name, f"{where} interface", ("host", "name")):
                return Ref("interface", f"{name['host']}/{name['name']}")
            return None
        if kind in kinds and isinstance(name, str):
            return Ref(kind, name)
    spelled = [("<group>" if k == "group" else INTERNET if k == "internet"
                else "{interface: {host, name}}" if k == "interface" else f"{{{k}: <name>}}")
               for k in kinds]
    c.add(f"{where}: expected {' or '.join(spelled)}")
    return None


def check_ref(c: Check, site: Site, ref: Ref, where: str) -> None:
    if ref.kind == "internet":
        return
    if ref.kind == "interface":
        host, _, name = ref.name.partition("/")
        if host not in site.hosts:
            c.add(f"{where}: no such host {host}")
        elif not any(i.name == name for i in site.hosts[host].interfaces or ()):
            c.add(f"{where}: {host} has no interface {name}")
        return
    known = {"group": site.groups, "segment": site.segments, "host": site.hosts,
             "service": site.services}[ref.kind]
    if ref.name not in known and not (ref.kind == "group" and ref.name == ANY):
        c.add(f"{where}: no such {ref.kind} {ref.name}")


def pointers_of(c: Check, raw: Any, where: str) -> dict[str, str]:
    """An entity's `secrets: {<slot key>: <ref>}`: its slot of that key points at the ref."""
    out: dict[str, str] = {}
    for key, ref in table(c, {"secrets": raw}, "secrets", where):
        try:
            parse_ref(f"site/{key}")
            out[str(key)] = parse_ref(ref)
        except RefError as exc:
            c.add(f"{where} secrets {key}: {exc}")
    return out
