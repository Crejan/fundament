"""Secret slots derived from the model: catalogue slots, per-entity slots, pointers.

Slots are catalogue data: a type's or class's `secrets` block, and the product's
`catalogue/slots.yml` for the entities no catalogue entry owns (pool, volume, wireguard
interface, repository, provider, person, account, command account). Each derives one ref
per entity it applies to; `shared_slots` and an entity's own `secrets:` turn a ref into a
pointer at another (the entity's pointer wins). No slot key is written here.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from functools import cache
from typing import Any

from fundament_secrets.refs import SITE, parse_ref
from fundament_secrets.slots import DerivedSlot, Slot, parse_slot, slot_ref

from ._check import Check
from .catalogue import PRODUCT
from .entities import Site
from .errors import ModelError
from .people import backend, command_blocks
from .query import active_classes, active_types, hosts_with_class, providers
from .yamlio import read_yaml

# The entities slots.yml keys rows by, and the namespace each derives in.
ENTITY_NS = {"pool": "host", "volume": "host", "wireguard": "host", "repository": "site",
             "provider": "site", "person": "person", "account": "account",
             "command-account": "account"}
NESTED = ("provider", "account")  # keyed by provider type, by account kind
WHEN_KEYS = ("backend", "active", "key", "auth")


@dataclass(frozen=True)
class EntitySlot:
    ns: str
    slot: Slot  # its key may hold `{name}`
    when: dict[str, Any]


def _rows(c: Check, raw: Any, where: str, ns: str) -> tuple[EntitySlot, ...]:
    if not isinstance(raw, list):
        c.add(f"{where}: a list of slots")
        return ()
    out = []
    for n, entry in enumerate(raw):
        here = f"{where} {n}"
        if not isinstance(entry, dict) or entry.get("ns") != ns:
            c.add(f"{here}: ns is {ns}")
            continue
        when = entry.get("when") or {}
        if not isinstance(when, dict) or not set(when) <= set(WHEN_KEYS):
            c.add(f"{here}: when is a mapping of {', '.join(WHEN_KEYS)}")
            continue
        body = {k: v for k, v in entry.items() if k not in ("ns", "when")}
        # The key holds `{name}`; the store's grammar checks it with a slug in its place.
        probe = parse_slot({**body, "key": str(body.get("key", "")).replace("{name}", "x")},
                           here, c.problems)
        if probe is not None:
            out.append(EntitySlot(ns, replace(probe, key=str(body["key"])), dict(when)))
    return tuple(out)


@cache
def entity_slots() -> dict[str, Any]:
    """The product's slots.yml: entity -> rows, or provider type / account kind -> rows."""
    c = Check()
    data = read_yaml(PRODUCT / "slots.yml")
    out: dict[str, Any] = {}
    if not c.mapping(data, "slots.yml", (), tuple(ENTITY_NS)):
        raise ModelError(c.problems)
    for entity, raw in data.items():
        ns = ENTITY_NS[entity]
        if entity in NESTED:
            out[entity] = {sub: _rows(c, rows, f"slots.yml {entity} {sub}", ns)
                           for sub, rows in (raw or {}).items()}
        else:
            out[entity] = _rows(c, raw, f"slots.yml {entity}", ns)
    if c.problems:
        raise ModelError(c.problems)
    return out


def _applies(site: Site, row: EntitySlot, entity: Any) -> bool:
    for key, value in row.when.items():
        if key == "backend":
            ok = backend(site) == value
        elif key == "active":
            ok = value in active_types(site) | active_classes(site)
        else:
            have = getattr(entity, key, None)
            ok = value in have if isinstance(have, tuple) else have == value
        if not ok:
            return False
    return True


def _keyed(row: EntitySlot, name: str) -> Slot:
    return replace(row.slot, key=row.slot.key.replace("{name}", name))


def derive(site: Site) -> tuple[list[DerivedSlot], dict[str, str], list[str]]:
    """Every slot the site derives, the pointers, and the problems: a ref two entries
    derive differently, a shared key no slot has, a pointer that is no ref."""
    problems: list[str] = []
    found: dict[str, tuple[DerivedSlot, str]] = {}
    owner_of: dict[str, str] = {}  # ref -> the entity whose `secrets:` may point it

    def add(ns: str, entity: str | None, slot: Slot, source: str) -> None:
        ref = slot_ref(ns, entity, slot)
        other = found.get(ref)
        if other is not None and other[0].slot != slot:
            problems.append(f"slot {ref}: {other[1]} and {source} derive it differently")
            return
        found.setdefault(ref, (DerivedSlot(ref, slot), source))
        if entity is not None:
            owner_of[ref] = f"{ns}/{entity}"

    cat = site.catalogue
    for t in sorted(active_types(site)):
        stype = cat.service_types.get(t)
        for cs in stype.secrets if stype else ():
            services = [s for s in site.services.values() if s.type == t
                        and providers(site, s.name)]
            source = f"service type {t}"
            if cs.ns == "site":
                add(SITE, None, cs.slot, source)
            elif cs.ns == "service":
                for svc in services:
                    add("service", svc.name, cs.slot, source)
            else:
                for host in sorted({h for s in services for h in providers(site, s.name)}):
                    add("host", host, cs.slot, source)
    for name in sorted(active_classes(site)):
        cls = cat.classes.get(name)
        for cs in cls.secrets if cls else ():
            source = f"class {name}"
            if cs.ns == "site":
                add(SITE, None, cs.slot, source)
            else:
                for host in hosts_with_class(site, name):
                    add("host", host, cs.slot, source)
    rows = entity_slots()
    for pool in site.storage.pools.values():
        for row in rows.get("pool", ()):
            if _applies(site, row, pool):
                add("host", pool.host, _keyed(row, pool.name), f"pool {pool.name}")
    for vol in site.storage.volumes.values():
        for row in rows.get("volume", ()):
            if _applies(site, row, vol):
                add("host", vol.host, _keyed(row, vol.name), f"volume {vol.name}")
    for host in site.hosts.values():
        for iface in host.interfaces or ():
            if iface.type == "wireguard":
                for row in rows.get("wireguard", ()):
                    add("host", host.name, _keyed(row, iface.name),
                        f"wireguard {host.name}/{iface.name}")
    for repo in site.backups.repositories.values():
        for row in rows.get("repository", ()):
            add(SITE, None, _keyed(row, repo.name), f"repository {repo.name}")
    for name, spec in site.info.providers.items():
        for row in rows.get("provider", {}).get(spec.get("type"), ()):
            add(SITE, None, _keyed(row, name), f"provider {name}")
    for person in site.persons.values():
        for row in rows.get("person", ()):
            if _applies(site, row, person):
                add("person", person.login, _keyed(row, person.login),
                    f"person {person.login}")
    for acct in site.identity.accounts.values():
        for row in rows.get("account", {}).get(acct.kind, ()):
            if _applies(site, row, acct):
                add("account", acct.name, _keyed(row, acct.name), f"account {acct.name}")
    for _, accounts in command_blocks(site):
        for acct in accounts.values():
            for row in rows.get("command-account", ()):
                add("account", acct.name, _keyed(row, acct.name),
                    f"command account {acct.name}")

    shared: dict[str, str] = {}
    for key, owner in site.info.shared_slots.items():
        hits = [d for d, _ in found.values() if d.ref.key == key and d.ref.namespace != SITE]
        if not hits:
            declared = {cs.slot.key for e in (*cat.service_types.values(),
                                              *cat.classes.values()) for cs in e.secrets}
            if key not in declared:
                problems.append(f"site.yml shared_slots {key}: no catalogue entry declares "
                                "a slot of that key")
            continue
        for d in hits:
            shared[d.ref] = owner
        held = found.get(owner)
        if held is not None and held[0].slot.kind != hits[0].slot.kind:
            problems.append(f"site.yml shared_slots {key}: {owner} is a {held[0].slot.kind} "
                            f"slot already ({held[1]})")
            continue
        found.setdefault(owner, (DerivedSlot(parse_ref(owner), replace(
            hits[0].slot, key=parse_ref(owner).key)), "shared_slots"))
    for entity, pointers in _entity_pointers(site).items():
        for key, owner in pointers.items():
            ref = next((r for r, e in owner_of.items() if e == entity
                        and parse_ref(r).key == key), None)
            if ref is None:
                problems.append(f"{entity}: secrets {key}: no slot of the entity has that key")
                continue
            shared[ref] = owner  # the entity's pointer wins over shared_slots
    slots = [d for ref, (d, _) in sorted(found.items()) if ref not in shared]
    return slots, shared, problems


def _entity_pointers(site: Site) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for host in site.hosts.values():
        if host.secrets:
            out[f"host/{host.name}"] = host.secrets
    for svc in site.services.values():
        if svc.secrets:
            out[f"service/{svc.name}"] = svc.secrets
    for person in site.persons.values():
        if person.secrets:
            out[f"person/{person.login}"] = person.secrets
    for acct in site.identity.accounts.values():
        if acct.secrets:
            out[f"account/{acct.name}"] = acct.secrets
    return out


def entities(site: Site) -> dict[str, frozenset[str]]:
    accounts = set(site.identity.accounts)
    accounts |= {a for _, block in command_blocks(site) for a in block}
    out = {"host": frozenset(site.hosts), "service": frozenset(site.services),
           "account": frozenset(accounts), "person": frozenset(site.persons)}
    return out


