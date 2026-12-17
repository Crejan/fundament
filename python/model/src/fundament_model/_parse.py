"""Helpers every site-file parser shares: file access, name-keyed tables, slugs, prefixes, refs."""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from typing import Any

from fundament_secrets.errors import RefError
from fundament_secrets.refs import parse_ref

from ._check import DOTTED, NAME, Check
from .entities import ANY, CLASS_INTERFACE, INTERFACE_ROLES, INTERNET, KernelBlock, Ref, Site
from .resolve import site_addresses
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
    {host, name}}`, `{host, segment}` (kind `address`: the host's address on that segment),
    or `{<kind>: <name>}`."""
    if value == INTERNET and "internet" in kinds:
        return Ref("internet", INTERNET)
    if isinstance(value, str) and "group" in kinds:
        return Ref("group", value)
    if (isinstance(value, dict) and set(value) == {"host", "segment"} and "address" in kinds
            and all(isinstance(v, str) for v in value.values())):
        return Ref("address", f"{value['host']}/{value['segment']}")
    if isinstance(value, dict) and len(value) == 1:
        ((kind, name),) = value.items()
        if kind == "interface" and "interface" in kinds:
            if isinstance(name, dict) and "class" in name and "class" in kinds:
                if c.mapping(name, f"{where} interface", ("class", "role")):
                    return Ref(CLASS_INTERFACE, f"{name['class']}/{name['role']}")
                return None
            if c.mapping(name, f"{where} interface", ("host", "name")):
                return Ref("interface", f"{name['host']}/{name['name']}")
            return None
        if kind in kinds and isinstance(name, str):
            return Ref(kind, name)
    spelled = [("<group>" if k == "group" else INTERNET if k == "internet"
                else "{interface: {host, name}}" if k == "interface"
                else "{host, segment}" if k == "address" else f"{{{k}: <name>}}")
               for k in kinds]
    c.add(f"{where}: expected {' or '.join(spelled)}")
    return None


def check_ref(c: Check, site: Site, ref: Ref, where: str) -> None:
    if ref.kind == "internet":
        return
    if ref.kind == "multicast":
        try:
            group = ipaddress.ip_address(ref.name).is_multicast
        except ValueError:
            group = False
        if not group:
            c.add(f"{where}: {ref.name} is no multicast group address")
        return
    if ref.kind == "fqdn":
        if "." not in ref.name or not DOTTED.fullmatch(ref.name):
            c.add(f"{where}: {ref.name} is no host name with a domain")
        return
    if ref.kind == "portal":
        if ref.name not in site.segments:
            c.add(f"{where}: no such segment {ref.name}")
        elif site.segments[ref.name].portal is None:
            c.add(f"{where}: segment {ref.name} has no captive portal")
        return
    if ref.kind == "interface":
        host, _, name = ref.name.partition("/")
        if host not in site.hosts:
            c.add(f"{where}: no such host {host}")
        elif not any(i.name == name for i in site.hosts[host].interfaces or ()):
            c.add(f"{where}: {host} has no interface {name}")
        return
    if ref.kind == CLASS_INTERFACE:
        cls, _, role = ref.name.partition("/")
        if cls not in site.catalogue.classes:
            c.add(f"{where}: no such class {cls}")
        if role not in INTERFACE_ROLES:
            c.add(f"{where}: interface role {role!r} is not one of "
                  f"{', '.join(sorted(INTERFACE_ROLES))}")
        return
    if ref.kind == "address":
        host, _, seg = ref.name.partition("/")
        if host not in site.hosts:
            c.add(f"{where}: no such host {host}")
        elif seg not in site.segments:
            c.add(f"{where}: no such segment {seg}")
        elif not any(a.owner == host and a.segment == seg for a in site_addresses(site)):
            c.add(f"{where}: {host} has no address on {seg}")
        return
    if ref.kind == "mesh":
        spec = site.info.providers.get(ref.name) or {}
        if spec.get("type") != "mesh":
            c.add(f"{where}: no provider of type mesh named {ref.name}")
        elif not spec.get("prefix"):
            c.add(f"{where}: provider {ref.name} states no prefix, the range its peers are "
                  "numbered from")
        return
    known = {"group": site.groups, "segment": site.segments, "host": site.hosts,
             "service": site.services, "foreign": site.foreign,
             "class": site.catalogue.classes}[ref.kind]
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


# fundament.linux.boot: the block as hosts.yml, classes.yml, cpus.yml and a hardware row write it.
KERNEL_NONE = "none"
_BOOT_TOKEN = re.compile(r"[A-Za-z0-9_.,:=/+@%-]+")
_CPU_SET = re.compile(r"[0-9]+(-[0-9]+)?(,[0-9]+(-[0-9]+)?)*")
# Whose they are, so no level writes them.
OWNED_KEYS = {
    "console": "the board's consoles",
    "isolcpus": "isolated_cpus", "nohz_full": "isolated_cpus", "rcu_nocbs": "isolated_cpus",
    "quiet": "nobody's: it hides the passphrase prompt",
    "rhgb": "nobody's: it hides the passphrase prompt",
    "root": "the installer", "boot": "the installer", "rootflags": "the installer",
    "initrd": "the loader", "BOOT_IMAGE": "the loader",
}


# Parameters the kernel takes once per target named before the first `:` of the value
# (`video=efifb:off video=vesafb:off`), so the target is part of the key.
PER_TARGET = frozenset({"video"})


def boot_key(token: str) -> str:
    """The key of a boot-line token, as the kernel reads it: `-` and `_` are equal."""
    key, _, value = token.partition("=")
    key = key.replace("-", "_")
    if key in PER_TARGET and ":" in value:
        return f"{key}={value.split(':', 1)[0]}"
    return key


def cpu_ids(value: str) -> list[int]:
    """The ids of a grammatical set, sorted and once each."""
    out: set[int] = set()
    for part in value.split(","):
        first, _, last = part.partition("-")
        out.update(range(int(first), int(last or first) + 1))
    return sorted(out)


def kernel_block(c: Check, data: Any, where: str, fields: tuple[str, ...]) -> KernelBlock | None:
    """One level's block; a field the level may not write is refused by the mapping check."""
    if data is None:
        return None
    here = f"{where} kernel"
    if not c.mapping(data, here, (), fields):
        return None
    flavour = c.text(data, "flavour", here, default=None, pattern=NAME)
    isolated = data.get("isolated_cpus")
    if isolated is not None:
        isolated = str(isolated)
        if isolated != KERNEL_NONE:
            if not _CPU_SET.fullmatch(isolated):
                c.add(f"{here}: isolated_cpus {isolated!r} is no CPU set, ids and ranges by comma")
                isolated = None
            elif 0 in cpu_ids(isolated):
                c.add(f"{here}: isolated_cpus {isolated} holds CPU 0, which nohz_full keeps")
                isolated = None
    add: tuple[str, ...] = ()
    remove: tuple[str, ...] = ()
    cmdline = data.get("cmdline")
    if cmdline is not None and c.mapping(cmdline, f"{here} cmdline", (), ("add", "remove")):
        add = tuple(str(t) for t in c.names(cmdline, "add", f"{here} cmdline"))
        remove = tuple(boot_key(str(t)) for t in c.names(cmdline, "remove", f"{here} cmdline"))
        for token in add:
            if not _BOOT_TOKEN.fullmatch(token):
                c.add(f"{here}: cmdline token {token!r} holds a character a shell or sed reads")
            elif boot_key(token) in OWNED_KEYS:
                key = boot_key(token)
                c.add(f"{here}: {key} is written by {OWNED_KEYS[key]}, no level")
        keys = [boot_key(t) for t in add]
        for key in sorted({k for k in keys if keys.count(k) > 1}):
            c.add(f"{here}: cmdline adds {key} twice")
        for key in sorted(set(keys) & set(remove)):
            c.add(f"{here}: cmdline adds and removes {key}")
    return KernelBlock(flavour, isolated, add, remove)
