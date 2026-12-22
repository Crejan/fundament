"""Secret slots derived from the model: catalogue slots, per-entity slots, pointers.

Slots are catalogue data: a type's or class's `secrets` block, and the product's
`catalogue/slots.yml` for the entities no catalogue entry owns (host, pool, volume,
wireguard interface, repository, provider, person, account, command account). Each derives one ref
per entity it applies to; `shared_slots` and an entity's own `secrets:` turn a ref into a
pointer at another (the entity's pointer wins). No slot key is written here.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from functools import cache
from typing import Any

from fundament_secrets.errors import RefError
from fundament_secrets.refs import SITE, parse_ref
from fundament_secrets.slots import DerivedSlot, Slot, parse_slot, slot_ref

from ._check import Check, ref_entity
from .approvals import SETUP_CODE
from .ca import CA_TYPE
from .catalogue import PRODUCT
from .chat import bot_server
from .datasets import replicas
from .dns_zone import token_ref, zones
from .entities import PUBLIC_AUTH, TIERS, Estate, Receiver, Site
from .errors import ModelError
from .hosted import external_issuer, hosted_ldap, shared_client_ref
from .idp import gate_services, has_issuer, idp_clients, idp_service, sso_services
from .mail_relay import mail_relay, mail_senders
from .memo import per_site
from .operations import tier_of
from .people import (
    account_hosts,
    active_accounts,
    backend,
    command_blocks,
    converged,
    directory_services,
    hosted_client,
    local_passwords,
    person_profile,
    realm_member,
)
from .query import active_classes, active_types, alert_receiver, hosts_with_class, providers
from .vpn import certificate_segments
from .yamlio import read_yaml

# The entities slots.yml keys rows by, and the namespaces each derives in: `host` per host,
# `site` once while one such entity exists.
ENTITY_NS = {"host": ("host",), "pool": ("host",), "volume": ("host",), "wireguard": ("host",),
             "bmc": ("host", "site"), "repository": ("site",), "shared-ldap-client": ("site",),
             "provider": ("site",), "cloud-account": ("site",), "estate": ("site",),
             "client": ("service",), "client-id": ("service",), "gate": ("service",),
             "portal": ("site",), "relying-party": ("site",),
             "receiver": ("site",), "person": ("person",),
             "account": ("account",), "command-account": ("account",),
             "certificate": ("site",), "site-ca": ("site",), "vpn-ca": ("site",),
             "ca": ("site",)}
# Keyed by provider type, account kind, receiver kind.
NESTED = ("provider", "account", "receiver")
WHEN_KEYS = ("backend", "active", "key", "auth", "managed", "become", "password", "estate",
             "param", "protocol", "target", "realm_member", "cluster_member", "carrier",
             "ldap_client", "subscription",
             # hosted-dir: engine (the site's IdP) or external (a provider's issuer);
             # groups_api, kind and user, a provider entry's fields (user: `true` asks that it
             # is stated)
             "issuer", "groups_api", "kind", "user",
             # a receiver or estate whose bot a chat service of the site writes
             "chat_server")
IFACE_ROWS = ("wireguard",)  # interface types slots.yml keys rows by
# What a pointer and its owner share: everything but the key.
SLOT_FIELDS = ("kind", "gate", "required", "generator", "params", "replace", "pinned")


@dataclass(frozen=True)
class EntitySlot:
    ns: str
    slot: Slot  # its key may hold `{name}`
    when: dict[str, Any]
    read_by: str | None = None  # the reader no role input shows (`slot_reads`)


def _rows(c: Check, raw: Any, where: str, ns: tuple[str, ...]) -> tuple[EntitySlot, ...]:
    if not isinstance(raw, list):
        c.add(f"{where}: a list of slots")
        return ()
    out = []
    for n, entry in enumerate(raw):
        here = f"{where} {n}"
        if not isinstance(entry, dict) or entry.get("ns") not in ns:
            c.add(f"{here}: ns is {' or '.join(ns)}")
            continue
        when = entry.get("when") or {}
        if not isinstance(when, dict) or not set(when) <= set(WHEN_KEYS):
            c.add(f"{here}: when is a mapping of {', '.join(WHEN_KEYS)}")
            continue
        read_by = c.text(entry, "read_by", here, default=None)
        body = {k: v for k, v in entry.items() if k not in ("ns", "when", "read_by")}
        # The key holds `{name}`; the store's grammar checks it with a slug in its place.
        probe = parse_slot({**body, "key": str(body.get("key", "")).replace(
            "{name}", "x").replace("{provider}", "x")}, here, c.problems)
        if probe is not None:
            out.append(EntitySlot(entry["ns"], replace(probe, key=str(body["key"])),
                                  dict(when), read_by))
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
        elif key == "managed":
            ok = converged(site, entity.name) == value
        elif key == "realm_member":
            ok = realm_member(site, entity.name) == value
        elif key == "ldap_client":
            ok = hosted_client(site, entity.name) == value
        elif key == "cluster_member":  # A member of a virt.yml cluster
            ok = any(entity.name in cl.members for cl in site.virt.clusters.values()) == value
        elif key == "become":
            ok = (entity.login or {}).get("become") == value
        elif key == "target":  # a play target: a host with its own login
            ok = (entity.login is not None) == value
        elif key == "carrier":  # runs the site roles of a play target behind it
            from .profile_table import carried_targets  # profile_table reads this module

            ok = bool(carried_targets(site, entity.name)) == value
        elif key == "password":
            ok = _uses_password(site, entity) == value
        elif key == "estate":
            ok = any(getattr(e, value) and e.group in _groups(site, entity)
                     for e in site.cloud.estates.values())
        elif key == "param":
            ok = _param_on(site, entity, value)
        elif key == "issuer":
            ok = ("external" if external_issuer(site) else "engine") == value
        elif key == "chat_server":
            ok = (bot_server(site, _bot_receiver(site, entity)) is not None) == value
        elif key == "active":
            ok = value in active_types(site) | active_classes(site)
        else:
            have = getattr(entity, key, None)
            ok = value in have if isinstance(have, tuple) else have == value
        if not ok:
            return False
    return True


def _bot_receiver(site: Site, entity: Receiver | Estate) -> Receiver | None:
    """The receiver whose chat server holds the bot of a receiver or of an estate."""
    return site.observability.receivers.get(entity.notify) if isinstance(entity, Estate) \
        else entity


# The slots.yml rows that give a bot, by entity: the short name its account is made under.
BOTS = {"receiver": "alerts", "estate": "booking"}


@dataclass(frozen=True)
class Written:
    """A slot the converge of `host` writes: the zuliprc of a bot its chat service makes."""
    ref: str
    host: str
    bot: str  # the bot account's short name
    title: str  # the name the bot shows


@per_site
def written_slots(site: Site) -> tuple[Written, ...]:
    """The slots a converge writes before another role reads them, with the writer's host."""
    rows = entity_slots()
    receiver = alert_receiver(site, "chat")
    entities = [("receiver", rows["receiver"].get("chat", ()), r) for r in (receiver,) if r]
    entities += [("estate", rows["estate"], e) for e in site.cloud.estates.values()]
    out = []
    for kind, kind_rows, entity in entities:
        for row in kind_rows:
            if row.when.get("chat_server") and _applies(site, row, entity):
                server = bot_server(site, _bot_receiver(site, entity))
                out.append(Written(slot_ref(SITE, None, _keyed(row, entity.name)),
                                   providers(site, server)[0], f"{BOTS[kind]}-{entity.name}",
                                   f"{BOTS[kind].capitalize()} ({entity.name})"))
    return tuple(out)


def _uses_password(site: Site, person: Any) -> bool:
    """A person's login takes a password. A type serving every person (an SMB passdb)
    derives its own per-service slot, never a second login password."""
    return person.login_method in ("password", "key+password")


def _person_slots(site: Site, service: str, slot: Slot) -> list[tuple[str, Slot]]:
    """A type's `ns: person` slot keyed for one service: (login entity, slot) per enabled
    person; a departed person derives no generate slot, as with the person rows."""
    key = slot.key.replace("{service}", service)
    return [(ref_entity(p.login), replace(slot, key=key)) for p in site.persons.values()
            if p.enabled or slot.gate != "generate"]


def person_type_refs(site: Site, host: str) -> set[str]:
    """The per-person refs of the services the host provides: the provider of
    an SMB service reads its persons' passdb passwords."""
    cat = site.catalogue
    out = set()
    for svc in site.services.values():
        stype = cat.service_types.get(svc.type)
        if stype is None or host not in providers(site, svc.name):
            continue
        for cs in stype.secrets:
            if cs.ns == "person":
                out |= {f"person/{login}/{slot.key}"
                        for login, slot in _person_slots(site, svc.name, cs.slot)}
    return out


def _groups(site: Site, person: Any) -> set[str]:
    """A person's groups: their own on a site without a directory, else the ones their
    profile seeds and what its role holds; an estate's members are its group's."""
    if person.groups is not None:
        return set(person.groups)
    try:
        seeded = person_profile(site, person.login).groups
    except (KeyError, ModelError):
        return set()
    rows = site.identity.groups
    return {*seeded, *(held for g in seeded if g in rows for held in rows[g].holds)}


def _param_on(site: Site, person: Any, key: str) -> bool:
    """A delivery parameter (`<delivery>.<param>`) is on for an enabled person whose
    profile switches the delivery on: an off delivery's params are inert."""
    delivery, _, name = key.partition(".")
    try:
        profile = person_profile(site, person.login)
    except (KeyError, ModelError):
        return False
    return person.enabled and bool(profile.deliveries.get(delivery)) and bool(
        profile.params.get(delivery, {}).get(name))


def _keyed(row: EntitySlot, name: str, provider: str = "") -> Slot:
    return replace(row.slot, key=row.slot.key.replace("{name}", name).replace("{provider}",
                                                                               provider))


def row_keys() -> list[tuple[str, EntitySlot, re.Pattern[str]]]:
    """Every slots.yml row with its entity and its key as a pattern (`{name}` any slug)."""
    out = []
    for entity, rows in entity_slots().items():
        for row in (r for rs in rows.values() for r in rs) if entity in NESTED else rows:
            pattern = re.escape(row.slot.key).replace(re.escape("{name}"), "[a-z0-9-]+")
            pattern = pattern.replace(re.escape("{provider}"), "[a-z0-9-]+")
            out.append((entity, row, re.compile(pattern)))
    return out


@per_site
def derive_all(site: Site) -> tuple[list[DerivedSlot], dict[str, str], list[str]]:
    """Every slot the site derives, the pointers, and the problems: a ref two entries
    derive differently, a shared key no catalogue slot has, a pointer whose owner is no
    slot of its shape, two refs one of which lies under the other."""
    found, shared, problems = derived_from(site)
    return [d for ref, (d, _) in sorted(found.items()) if ref not in shared], shared, problems


def derived_from(site: Site) -> tuple[dict[str, tuple[DerivedSlot, str]], dict[str, str],
                                      list[str]]:
    """`derive_all` before the pointing refs leave: every ref with its slot and what derives it."""
    problems: list[str] = []
    found: dict[str, tuple[DerivedSlot, str]] = {}
    owner_of: dict[str, str] = {}  # ref -> the entity whose `secrets:` may point it
    declared: set[str] = set()  # refs a catalogue type or class derives

    def add(ns: str, entity: str | None, slot: Slot, source: str,
            catalogue: bool = False) -> str | None:
        """The ref derived, or None where it is a problem."""
        try:
            ref = slot_ref(ns, entity, slot)
        except RefError as exc:  # the loader's grammars should prevent it; never a traceback
            problems.append(f"{source}: {exc}")
            return None
        other = found.get(ref)
        if other is not None and other[0].slot != slot:
            problems.append(f"slot {ref}: {other[1]} and {source} derive it differently")
            return None
        found.setdefault(ref, (DerivedSlot(ref, slot), source))
        if catalogue:
            declared.add(ref)
        if entity is not None:
            owner_of[ref] = f"{ns}/{entity}"
        return ref

    cat = site.catalogue
    for t in sorted(active_types(site)):
        stype = cat.service_types.get(t)
        for cs in stype.secrets if stype else ():
            services = [s for s in site.services.values() if s.type == t
                        and providers(site, s.name)]
            source = f"service type {t}"
            if cs.ns == "site":
                add(SITE, None, cs.slot, source, True)
            elif cs.ns == "service":
                for svc in services:
                    add("service", svc.name, cs.slot, source, True)
            elif cs.ns == "person":
                for svc in services:
                    for login, slot in _person_slots(site, svc.name, cs.slot):
                        add("person", login, slot, f"{source} service {svc.name}", True)
            else:
                for host in sorted({h for s in services for h in providers(site, s.name)}):
                    add("host", host, cs.slot, source, True)
    for name in sorted(active_classes(site)):
        cls = cat.classes.get(name)
        for cs in cls.secrets if cls else ():
            source = f"class {name}"
            if cs.ns == "site":
                add(SITE, None, cs.slot, source, True)
            else:
                for host in hosts_with_class(site, name):
                    if cs.placed in (None, site.hosts[host].placement is not None):
                        add("host", host, cs.slot, source, True)
    rows = entity_slots()
    pool_refs: dict[tuple[str, int], str] = {}  # (pool, row) -> ref, for the replicas
    for host in site.hosts.values():
        for row in rows.get("host", ()):
            if _applies(site, row, host):
                add("host", host.name, _keyed(row, host.name), f"host {host.name}")
    for pool in site.storage.pools.values():
        for n, row in enumerate(rows.get("pool", ())):
            if _applies(site, row, pool):
                ref = add("host", pool.host, _keyed(row, pool.name), f"pool {pool.name}")
                if ref is not None:
                    pool_refs[(pool.name, n)] = ref
    for vol in site.storage.volumes.values():
        for row in rows.get("volume", ()):
            if _applies(site, row, vol):
                add("host", vol.host, _keyed(row, vol.name), f"volume {vol.name}")
    for host in site.hosts.values():
        for iface in host.interfaces or ():
            for row in rows.get(iface.type, ()) if iface.type in IFACE_ROWS else ():
                add("host", host.name, _keyed(row, iface.name),
                    f"{iface.type} {host.name}/{iface.name}")
        profile = cat.hardware.get(host.hardware or "")
        if profile is not None and profile.bmc is not None:
            for row in rows.get("bmc", ()):
                if row.ns == SITE:
                    add(SITE, None, row.slot, "bmc")
                else:
                    add("host", host.name, row.slot, f"bmc {host.name}")
    for kind, kind_rows in rows.get("receiver", {}).items():
        rec = alert_receiver(site, kind)
        for row in kind_rows if rec is not None else ():
            if _applies(site, row, rec):
                add(SITE, None, _keyed(row, rec.name), f"receiver {rec.name}")
    for repo in site.backups.repositories.values():
        for row in rows.get("repository", ()):
            add(SITE, None, _keyed(row, repo.name), f"repository {repo.name}")
    for name, spec in site.info.providers.items():
        for row in rows.get("provider", {}).get(spec.get("type"), ()):
            # A provider's own fields; `true` asks that the field is stated.
            if all(bool(spec.get(k)) if v is True else spec.get(k) == v
                   for k, v in row.when.items()):
                add(SITE, None, _keyed(row, name), f"provider {name}")
        if spec.get("type") == "cloud":
            for account in spec.get("accounts") or {}:
                for row in rows.get("cloud-account", ()):
                    add(SITE, None, _keyed(row, account, name),
                        f"cloud account {name}/{account}")
    hosted = hosted_ldap(site)
    for name in sorted(hosted.shared_clients if hosted else ()):
        for row in rows.get("shared-ldap-client", ()):
            add(SITE, None, _keyed(row, name), f"shared LDAP client {name}")
    for estate in site.cloud.estates.values():
        for row in rows.get("estate", ()):
            if _applies(site, row, estate):
                add(SITE, None, _keyed(row, estate.name), f"estate {estate.name}")
    if has_issuer(site):
        for name in (*sso_services(site, confidential=True), *gate_services(site)):
            for row in rows.get("client", ()):
                if _applies(site, row, None):
                    add("service", name, _keyed(row, name), f"client {name}")
        for name in (*sso_services(site), *gate_services(site)):
            for row in rows.get("client-id", ()):
                if _applies(site, row, None):
                    add("service", name, _keyed(row, name), f"client {name}")
        for name in gate_services(site):
            for row in rows.get("gate", ()):
                add("service", name, _keyed(row, name), f"gate {name}")
        for seg in site.segments.values():
            if (seg.portal or {}).get("sso"):
                for row in rows.get("portal", ()):
                    if _applies(site, row, None):
                        add(SITE, None, _keyed(row, seg.name), f"portal {seg.name}")
        for rp in site.identity.relying_parties.values():
            for row in rows.get("relying-party", ()):
                if _applies(site, row, rp):
                    add(SITE, None, _keyed(row, rp.name), f"relying party {rp.name}")
    if backend(site) == "directory":
        for cert in site.identity.certificates.values():
            for row in rows.get("certificate", ()):
                add(SITE, None, _keyed(row, cert.name), f"certificate {cert.name}")
    if site.part is None:  # a part has no CA
        for row in rows.get("site-ca", ()):
            add(SITE, None, row.slot, "site CA")
    # step-ca: the online signer's slot, while a ca service exists; the VPN CA's, which it
    # stands under, also while a segment takes certificates the controller signs.
    signs = any(s.type == CA_TYPE for s in site.services.values())
    if site.part is None and (signs or certificate_segments(site)):
        for row in rows.get("vpn-ca", ()):
            add(SITE, None, row.slot, "VPN CA")
    if signs:
        for row in rows.get("ca", ()):
            add(SITE, None, row.slot, "online signer")
    for person in site.persons.values():
        for row in rows.get("person", ()):
            # A departed person is told no first password and gets no new one; their
            # delivery slots end with them (_param_on), the certificate stays a slot until
            # the retirement removes the person.
            if row.slot.gate == "generate" and not person.enabled:
                continue
            if _applies(site, row, person):
                add("person", ref_entity(person.login), _keyed(row, ref_entity(person.login)),
                    f"person {person.login}")
    for acct in active_accounts(site).values():
        kind_rows = rows.get("account", {}).get(acct.kind, ())
        by_auth = {r.when.get("auth") for r in kind_rows}
        secret_auth = [a for a in acct.auth if a != PUBLIC_AUTH]
        missing = [a for a in secret_auth if a not in by_auth]
        offered = ", ".join(sorted(str(a) for a in by_auth if a)) or "none"
        if missing:  # only an auth that needs a slot needs its row; pubkey or none loads
            problems.append(f"account {acct.name}: a {acct.kind} account has no slot for auth "
                            f"{', '.join(missing)} (slots.yml account {acct.kind}: {offered})")
        for row in kind_rows:
            if _applies(site, row, acct):
                add("account", ref_entity(acct.name), _keyed(row, ref_entity(acct.name)),
                    f"account {acct.name}")
    for entry, accounts in command_blocks(site):
        for acct in accounts.values():
            if not account_hosts(site, entry, acct):
                continue  # an account no host carries has no key to hold
            for row in rows.get("command-account", ()):
                add("account", ref_entity(acct.name), _keyed(row, ref_entity(acct.name)),
                    f"command account {acct.name}")

    shared: dict[str, str] = {}
    pointers: list[tuple[str, str, str]] = []  # (where, pointer ref, owner)
    for rep in replicas(site):  # a rotation pool opens with its source pool's key slots
        for (pool, n), mine in pool_refs.items():
            theirs = pool_refs.get((rep.source or "", n))
            if pool == rep.pool and theirs is not None:
                shared[mine] = theirs
                pointers.append((f"pool {rep.pool}", mine, theirs))
    rows = row_keys()
    for key, owner in site.info.shared_slots.items():
        where = f"site.yml shared_slots {key}"
        # The catalogue first: a site slot keyed like an entity row is still the site's.
        hits = sorted(r for r in declared if parse_ref(r).key == key
                      and parse_ref(r).namespace != SITE)
        row = next((e for e, _, pattern in rows if pattern.fullmatch(key)), None)
        if not hits and row is not None:
            problems.append(f"{where}: {key} is a slot of the {row} row of slots.yml; "
                            "shared_slots shares catalogue type and class slots only")
            continue
        if not hits:
            if key not in {cs.slot.key for e in (*cat.service_types.values(),
                                                 *cat.classes.values()) for cs in e.secrets}:
                problems.append(f"{where}: no catalogue entry declares a slot of that key")
            continue
        # The owner shared_slots creates is a site ref; an entity's refs are its own slots,
        # so an underived one there is refused by the pointer check below.
        if owner not in found and owner not in hits and parse_ref(owner).namespace == SITE:
            first = found[hits[0]]
            found[owner] = (DerivedSlot(parse_ref(owner), replace(
                first[0].slot, key=parse_ref(owner).key)), "shared_slots")
        for ref in hits:
            shared[ref] = owner
            pointers.append((where, ref, owner))
    claimed: dict[str, str] = {}  # ref -> the class that points it
    for name in sorted(active_classes(site)):
        cls = cat.classes.get(name)
        for key, owner in (cls.shared_slots if cls else {}).items():
            where = f"class {name} shared_slots {key}"
            hits = sorted(ref for h in hosts_with_class(site, name)
                          if (ref := f"host/{h}/{key}") in declared)
            if not hits:
                problems.append(f"{where}: no host of the class has a catalogue slot of that key")
                continue
            if owner not in found:
                found[owner] = (DerivedSlot(owner, replace(
                    found[hits[0]][0].slot, key=owner.key)), where)
            for ref in hits:
                other = claimed.setdefault(ref, name)
                if other != name and shared[ref] != owner:
                    problems.append(f"{where}: {ref} is pointed at {shared[ref]} by class {other}")
                    continue
                shared[ref] = owner  # the class's pointer wins over shared_slots
                pointers = [p for p in pointers if p[1] != ref]
                pointers.append((where, ref, owner))
    for name, hosts in (hosted.shared_clients if hosted else {}).items():
        owner = shared_client_ref(name)
        for host in hosts:
            ref = f"host/{host}/{LDAP_CLIENT}"
            where = f"hosted-ldap shared_clients {name}"
            if host not in site.hosts:
                problems.append(f"{where}: {host} is no host of the site")
            elif ref not in found:
                problems.append(f"{where}: host {host} presents no client of its own to give up "
                                "(it is not converged, is parked, or runs without the "
                                "directory client)")
            elif LDAP_CLIENT in (site.hosts[host].secrets or {}):
                problems.append(f"{where}: host {host} also points its {LDAP_CLIENT} slot in "
                                "its own `secrets`; one of the two")
            else:
                shared[ref] = owner
                pointers.append((where, ref, owner))
    for entity, entries in _entity_pointers(site).items():
        for key, owner in entries.items():
            ref = next((r for r, e in owner_of.items() if e == entity
                        and parse_ref(r).key == key), None)
            if ref is None:
                problems.append(f"{entity}: secrets {key}: no slot of the entity has that key")
                continue
            shared[ref] = owner  # the entity's pointer wins over shared_slots
            pointers = [p for p in pointers if p[1] != ref]
            pointers.append((f"{entity}: secrets {key}", ref, owner))
    known = entities(site)
    for where, ref, owner in pointers:
        problems += _pointer_problems(where, ref, owner, found, shared, known)
    problems += _prefix_problems({**{r: e[1] for r, e in found.items()},
                                  **{o: "a pointer's owner" for o in shared.values()
                                     if o not in found}})
    return found, shared, problems


def derive(site: Site) -> tuple[list[DerivedSlot], dict[str, str], list[str]]:
    """`derive_all`, and for a part only the receiver and provider slots something in the
    part reads: its store resolves nothing outside its prefix, so a slot of the site's
    alerting or providers that no host of the part reads would stop its run on a value it
    never holds. The pointers go with them: an unread one under those prefixes is no part's."""
    slots, shared, problems = derive_all(site)
    if site.part is None or problems:
        return slots, shared, problems
    read = _part_reads(site, slots, shared)
    slots = [d for d in slots if not d.ref.startswith(SITE_ONLY) or d.ref in read]
    shared = {ref: owner for ref, owner in shared.items()
              if not ref.startswith(SITE_ONLY) or ref in read}
    return slots, shared, problems


# What a site's own entities derive (receivers, providers) and mostly only the site's plays use.
SITE_ONLY = ("site/alerting/", "site/provider/")


def _part_reads(site: Site, slots: list[DerivedSlot], shared: dict[str, str]) -> set[str]:
    """What the hosts of the part read (`_host_slots`, owners of pointers included), the
    owners of the pointers outside `SITE_ONLY`, and the controller reads of a host of the
    part: a cloud host's account token and the public DNS token with it, a static site's
    deploy key. The plays over every account or provider of the site are the site's."""
    from .cloud import account_token_ref
    from .edge import deploy_key_ref, public_dns_token_ref

    out = {o for ref, o in shared.items() if not ref.startswith(SITE_ONLY)}
    for host in site.hosts:
        out |= _host_slots(site, host, (slots, shared))
    placed = {account_token_ref(h.cloud.provider, h.cloud.account)
              for h in site.hosts.values() if h.cloud is not None}
    out |= placed
    if placed and (ref := public_dns_token_ref(site)):
        out.add(ref)
    out |= {deploy_key_ref(spec["target"]) for svc in site.services.values()
            if svc.type == "static-site" for spec in (svc.params.get("sites") or {}).values()
            if "target" in spec}
    return out


def _pointer_problems(where: str, ref: str, owner: str, found: dict, shared: dict,
                      known: dict[str, frozenset[str]]) -> list[str]:
    """Decision 31 for pointers: the owner is a slot of the pointer's own shape (equal but
    for the key), on an entity the model knows, never the pointer or a pointer itself."""
    target = parse_ref(owner)
    if owner == ref:
        return [f"{where}: {owner} is the pointer itself; drop the pointer"]
    if target.namespace != SITE and target.entity not in known.get(target.namespace, ()):
        return [f"{where}: {owner}: {target.namespace} {target.entity!r} is not in the model"]
    if owner in shared:
        return [f"{where}: {owner} is a pointer itself (at {shared[owner]}); point at "
                "its owner"]
    held = found.get(owner)
    if held is None:
        return [f"{where}: {owner} is no slot the site derives"]
    mine, theirs = found[ref][0].slot, held[0].slot
    differ = [f"{name} {getattr(mine, name)!r} and {getattr(theirs, name)!r}"
              for name in SLOT_FIELDS if getattr(mine, name) != getattr(theirs, name)]
    if differ:
        return [f"{where}: {ref} ({found[ref][1]}) and its owner {owner} ({held[1]}) derive "
                f"differently: {'; '.join(differ)}"]
    return []


def _prefix_problems(refs: dict[str, str]) -> list[str]:
    """The store holds no ref beside one under it (`a` and `a/b`): refuse the pair here."""
    out = []
    for ref, source in sorted(refs.items()):
        parts = ref.split("/")
        for n in range(2, len(parts)):
            under = "/".join(parts[:n])
            if under in refs:
                out.append(f"slot {under} ({refs[under]}) lies above {ref} ({source}); "
                           "the store cannot hold both")
    return out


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
            out[f"person/{ref_entity(person.login)}"] = person.secrets
    for acct in site.identity.accounts.values():
        if acct.secrets:
            out[f"account/{ref_entity(acct.name)}"] = acct.secrets
    return out


def slot_refs(site: Site) -> dict[str, tuple[str, ...]]:
    """`<ns>/<entity>` -> the refs of its slots, a pointed one by its own ref."""
    slots, shared, _ = derive_all(site)
    out: dict[str, list[str]] = {}
    for ref in sorted({d.ref for d in slots} | set(shared)):
        parsed = parse_ref(ref)
        if parsed.namespace != SITE:
            out.setdefault(f"{parsed.namespace}/{parsed.entity}", []).append(ref)
    return {k: tuple(v) for k, v in out.items()}


def entities(site: Site) -> dict[str, frozenset[str]]:
    accounts = set(active_accounts(site))
    accounts |= {name for entry, block in command_blocks(site)
                 for name, acct in block.items() if account_hosts(site, entry, acct)}
    out = {"host": frozenset(site.hosts), "service": frozenset(site.services),
           "account": frozenset(map(ref_entity, accounts)),
           "person": frozenset(map(ref_entity, site.persons))}
    return out


@dataclass(frozen=True)
class HostKey:
    """Where the run's known_hosts line of a host comes from."""
    ref: str  # the host's ssh-host-key slot, a pointer resolved to its target
    # True: a generated key, whose public half the store writes beside the site
    # (`public/<ref>.pub`); False: the slot value is the host's public key lines, a play
    # target's, imported by the operator.
    public: bool


HOST_KEY = "ssh-host-key"
LDAP_CLIENT = "ldap-client"


def host_keys(site: Site) -> dict[str, HostKey]:
    """Each managed host's and play target's SSH host key slot (decisions 36 C2, as
    revised for play targets): the runner reads it for the run's known_hosts."""
    slots, shared, _ = derive_all(site)
    by_ref = {d.ref: d.slot for d in slots}
    out = {}
    for host in sorted(site.hosts):
        ref = shared.get(f"host/{host}/{HOST_KEY}", f"host/{host}/{HOST_KEY}")
        if ref in by_ref:
            out[host] = HostKey(ref, by_ref[ref].generator == "ssh-key")
    return out


def guest_host_keys(site: Site, node: str) -> dict[str, HostKey]:
    """The containers `node` creates (`bindings.guests_on`, their bindings' query) that have a
    generated ssh-host-key slot, to it: the node places that key at a guest's birth (ws-8ug).
    The node may look the refs up and never gates them (`run_slots`): a guest's pair is made
    by its own run or `secret init` and committed before the node's run creates it."""
    from .bindings import guests_on  # bindings reads this module

    guests = guests_on(site, node, "container")
    if not guests:
        return {}
    keys = host_keys(site)
    return {g: keys[g] for g in guests if g in keys and keys[g].public}


# The consumer relation of enrolment: a machine replaces the passphrase its install was
# given by the boot service (enroll/pxe-and-autoinstall.md 3.8).
INSTALL_PASSPHRASE = "install-passphrase"


def _host_scope(site: Site, host: str) -> tuple[set[str], set[str]]:
    """The services `host` provides and the command accounts it carries. A consumer
    relation, when one comes, adds refs or a ref prefix of one entity kind here, never a
    site-wide wildcard (decision 47 B1)."""
    services = {s for s in site.services if host in providers(site, s)}
    command = {name for entry, block in command_blocks(site) for name, acct in block.items()
               if host in account_hosts(site, entry, acct)}
    return services, command


def _consumed(site: Site, host: str, ref: str) -> bool:
    """The consumer relations of the identity collection (decision 47 B1's kind): the
    directory server creates the identity accounts and the persons, arms the members' join
    passwords and mints the certificates; the IdP reads its clients' secrets and its
    federation bind."""
    parsed = parse_ref(ref)
    ns, entity = parsed.namespace, parsed.entity
    # fundament.cloud: the booking host reads its estate's node key and notifier and the one
    # account token the estate books on. First: the IdP's branch below answers for its host.
    if ns == SITE and ref in {r for e in site.cloud.estates.values()
                              if host in providers(site, e.booking)
                              for r in (f"site/estate/{e.name}/node-key",
                                        f"site/estate/{e.name}/notifier",
                                        f"site/provider/{e.provider}/{e.account}/token")}:
        return True
    # The login of the site's mail relay: the chat server and the alert manager read it.
    relay = mail_relay(site)
    if relay is not None and ref == relay.password_ref and host in mail_senders(site):
        return True
    if any(host in providers(site, s) for s in directory_services(site)):
        if ns == "account" and entity in map(ref_entity, active_accounts(site)):
            return True
        if ns == "host" and parsed.key == "join-password":
            return True
        # The first password: identity.onboard sets it when it creates the person.
        if (ns == "person" and parsed.key in ("certificate", "initial-password")) or (
                ns == SITE and parsed.key.startswith("certificate/")):
            return True
    # A seat manager logs in at the seats as its service's account, with that account's keytab.
    if ns == "account" and parsed.key == "keytab" and any(
            s.type == "seat-manager" and host in providers(site, s.name)
            and ref_entity(str(s.params.get("account", ""))) == entity
            for s in site.services.values()):
        return True
    svc = idp_service(site)
    if svc is not None and host in providers(site, svc.name):
        if ns == "account" and active_accounts(site).get(entity, None) is not None \
                and entity in site.catalogue.service_types[svc.type].accounts:
            return True
        return ref in {c.secret_ref for c in idp_clients(site) if c.secret_ref}
    # hosted-dir: a gate asks the external issuer's group API with the provider's key.
    issuer = external_issuer(site)
    if issuer is not None and ref.startswith(f"site/provider/{issuer.name}/") and any(
            host in providers(site, s) for s in gate_services(site)):
        return True
    # dns-zone: a zone's host reads its cloud source's one account token, no other slot.
    if ns == SITE and ref in {token_ref(z) for z in zones(site) if z.host == host}:
        return True
    # A mesh peer enrols with its provider's setup key, and reads no other slot of
    # it: the management token is the controller's.
    if ns == SITE:
        meshes = {s.params.get("provider") for s in site.services.values()
                  if s.type == "mesh-peer" and host in providers(site, s.name)}
        return ref in {f"site/provider/{m}/setup-key" for m in meshes if m}
    return False


def _setup_code(ref: Any) -> bool:
    """A person's open invitation: `fundament person`'s alone, whatever a site role declares."""
    parsed = parse_ref(ref)
    return parsed.namespace == "person" and parsed.key == SETUP_CODE


def _host_slots(site: Site, host: str, derived: tuple[list, dict]) -> frozenset[str]:
    """The refs a play on `host` may touch: what it reads and what its converge writes."""
    return _read_by_host(site, host, derived) | {w.ref for w in written_slots(site)
                                                 if w.host == host}


def _read_by_host(site: Site, host: str, derived: tuple[list, dict],
                  carried: bool = True) -> frozenset[str]:
    slots, shared = derived
    services, command = _host_scope(site, host)
    machine = site.hosts[host].kind == "machine"
    # fundament.observability: the alerting provider reads its receivers' credentials, and
    # the caller of a command account holds the key's private half.
    alerting = any(site.services[s].type == "alerting" for s in services)
    types = {site.services[s].type for s in services}
    command = command | {name for _, block in command_blocks(site) for name, acct in block.items()
                         if acct.source is not None and acct.source.kind == "type"
                         and acct.source.name in types}
    # The per-person slots of the host's services, and what its site roles declare
    # beyond its own scope (`provider:`, `persons:` in meta/fundament.yml), each a relation the
    # model states, never a wildcard.
    from .bindings import backup_reads  # bindings reads this module
    from .profile_table import carried_refs, site_role_refs  # profile_table reads this scope

    # A local site's person password reaches exactly the hosts that admit the person, by the
    # query its binding reads (`local_passwords`); a backup host's repository secrets by its
    # binding's (`backup_reads`).
    declared = (person_type_refs(site, host) | site_role_refs(site, host)
                | set(local_passwords(site, host).values()) | backup_reads(site, host))
    # Read during the play for other hosts, never gated by this host's run: what a carrier
    # renders for the play targets behind it, the host keys a node gives its containers.
    if carried:
        declared |= carried_refs(site, host)
        declared |= {f"host/{g}/{HOST_KEY}" for g in guest_host_keys(site, host)}
    out = set()
    for ref in {d.ref for d in slots} | set(shared):
        parsed = parse_ref(ref)
        ns, entity = parsed.namespace, parsed.entity
        if _setup_code(ref):
            continue
        if ((ns == "host" and entity == host) or (ns == "service" and entity in services)
                or (ns == "account" and entity in map(ref_entity, command))
                or ref in declared
                or _consumed(site, host, ref)
                or (ns == "service" and parsed.key == INSTALL_PASSPHRASE and machine
                    and site.services[entity].type == "pxe")
                or (alerting and ref.startswith("site/alerting/"))):
            out.add(ref)
            out.add(str(shared.get(ref, ref)))
    return frozenset(out)


def host_slots(site: Site, host: str) -> frozenset[str]:
    """The slots derived for `host`: its own, those of the services it provides and of the
    command accounts it carries, the host keys of the containers it creates
    (`guest_host_keys`), the slots its converge writes (`written_slots`), each as derived and,
    for a pointer, as resolved. The secret lookup renders a ref for a host only from this set,
    and `run_slots` is built from it (decisions 46 ruling 3, 47 B)."""
    slots, shared, _ = derive_all(site)
    return _host_slots(site, host, (slots, shared))


def run_slots(site: Site, targets: Iterable[str],
              hubs: Iterable[str] = ()) -> tuple[str, ...]:
    """The slots a converge of `targets` and its hub-only `hubs` gates: each host's
    `host_slots`, pointers resolved to their owner, and, only where the run reaches every
    installed host (a whole-site run), the site-wide ones (`site/*`, every person, every
    identity account), less the setup codes, those only planned hosts read and every required
    `stop` slot: a value the operator brings is asked only where a host of the run reads it,
    which the first sentence covers. A `site/` slot the controller plays read
    (`controller_reads`) is no site-wide one: it reaches a converge through a host that reads
    it, or as a `generate` slot, which the gate makes. Nor is a slot a converge writes
    (`written_slots`): the run gates it only where a target writes or reads it, a hub running
    no role. A limited run asks for what its hosts read and no more: the lookup renders a ref
    for a host from its own set alone, so a slot no target reads is no use to it. One function
    for the runner and the pre-flight, which compare it."""
    from .controller_reads import controller_refs  # mesh -> derived -> people read this one

    slots, shared, _ = derive(site)
    identity = set(active_accounts(site))
    played = {r for refs in controller_refs(site).values() for r in refs}
    made = {d.ref for d in slots if d.slot.gate == "generate"}
    written = {w.ref: w.host for w in written_slots(site)}
    targets = set(targets)
    out = {ref for ref, host in written.items() if host in targets} | runner_slots(site)
    for host in targets | set(hubs):
        # A carrier's converge gates nothing of the play targets behind it, a node's nothing
        # of its containers: a guest key its gate made would come too late for the guest the
        # same run creates.
        refs = _read_by_host(site, host, (slots, shared), carried=False)
        if host not in targets:
            refs -= written.keys()
        out |= {str(shared.get(ref, ref)) for ref in refs}
    # A value only a planned host's converge can write does not exist yet: no gate asks for it.
    unwritten = {ref for ref, host in written.items() if site.hosts[host].planned}
    if not installed_hosts(site) <= targets:
        return tuple(sorted(out - unwritten))
    # What a planned host alone reads waits for its installation; a slot no host reads is
    # still made where the gate makes it.
    brought = {d.ref for d in slots if d.slot.gate == "stop" and d.slot.required}
    waiting = {str(shared.get(ref, ref)) for host in sorted(site.hosts)
               if site.hosts[host].planned and converged(site, host)
               for ref in _read_by_host(site, host, (slots, shared), carried=False)} - out
    for ref in {d.ref for d in slots} | set(shared):
        parsed = parse_ref(ref)
        ns, entity = parsed.namespace, parsed.entity
        if _setup_code(ref) or ref in written or str(shared.get(ref, ref)) in brought:
            continue
        if (ns == SITE and (ref not in played or ref in made)) or ns == "person" or (
                ns == "account" and entity in map(ref_entity, identity)):
            out.add(str(shared.get(ref, ref)))  # plain text: it is written into run vars
    return tuple(sorted(out - waiting - unwritten))


def runner_slots(site: Site) -> set[str]:
    """The `site/` slots the runner reads itself in every run, whoever the targets are: a
    class slot that states `read_by: the runner` (the automation key it connects with), for a
    class a host has."""
    used = active_classes(site)
    return {f"{SITE}/{cs.slot.key}" for name, cls in site.catalogue.classes.items()
            if name in used for cs in cls.secrets
            if cs.ns == SITE and cs.read_by == "the runner"}


def installed_hosts(site: Site) -> set[str]:
    """The hosts a whole-site converge targets: converged, and not parked or planned."""
    return {h for h in site.hosts if site.hosts[h].kind != "device" and site.hosts[h].reached
            and converged(site, h)}


def awaited_slots(site: Site, targets: Iterable[str]) -> dict[str, str]:
    """Of the run's slots, those a target reads and a host that is no target writes -> that
    host: the gate asks for such a value as for any missing one, naming the writer. A planned
    writer is none: nothing can write the value before it is installed, and the check says
    what waits on it."""
    slots, shared, _ = derive(site)
    targets = set(targets)
    read = {ref for host in targets for ref in _read_by_host(site, host, (slots, shared))}
    return {w.ref: w.host for w in written_slots(site)
            if w.host not in targets and w.ref in read and not site.hosts[w.host].planned}


def converge_waves(site: Site) -> tuple[dict[str, int], list[str]]:
    """Each host that reads a slot another host of its tier writes -> its wave in that tier
    (the writer's hosts come in earlier ones; every other host is in wave 0), and what refuses
    a load: a reader in an earlier tier than its writer, and hosts that each need at converge
    a value only another of them writes."""
    slots, shared, _ = derive_all(site)
    problems: list[str] = []
    after: dict[str, dict[str, str]] = {}  # reader -> writer in its tier -> one ref
    for w in written_slots(site):
        late = TIERS.index(tier_of(site, w.host))
        for host in sorted(site.hosts):
            if host == w.host or site.hosts[host].parked or not converged(site, host) \
                    or w.ref not in _read_by_host(site, host, (slots, shared), carried=False):
                continue
            early = TIERS.index(tier_of(site, host))
            if early < late:
                problems.append(
                    f"slot {w.ref}: host {host} (tier {TIERS[early]}) reads it at converge and "
                    f"host {w.host} (tier {TIERS[late]}) writes it; the tiers converge in order, "
                    "so the writer's host may not be of a later tier than a reader's")
            elif early == late:
                after.setdefault(host, {}).setdefault(w.host, w.ref)
    waves: dict[str, int] = {}

    def wave(host: str, path: tuple[str, ...]) -> int:
        if host in path:
            ring = path[path.index(host):]
            needs = ", ".join(f"{r} needs {after[r][ring[(n + 1) % len(ring)]]} of "
                              f"{ring[(n + 1) % len(ring)]}" for n, r in enumerate(ring))
            line = (f"hosts {', '.join(sorted(ring))}: each needs at converge a value only "
                    f"another of them writes ({needs})")
            if not any(p.startswith(f"hosts {', '.join(sorted(ring))}:") for p in problems):
                problems.append(line)
            return 0
        if host not in waves:
            waves[host] = max((wave(before, (*path, host)) + 1
                               for before in sorted(after.get(host, ()))), default=0)
        return waves[host]

    for host in sorted(after):
        wave(host, ())
    return {h: n for h, n in waves.items() if n}, problems
