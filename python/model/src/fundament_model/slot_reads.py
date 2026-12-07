"""Who reads a secret slot on a site, and the slots nothing reads.

A slot is read where a role's input holds its ref: a binding's `Lookup` or ref of a product
role, the `secrets` of a site role (`meta/fundament.yml`), a ref a level sets. What no input
shows is stated once, as the catalogue row's `read_by`: a role, which counts while a host of
the site runs it, or the runner, a play, a program or a caller by hand. The provider slots the
controller plays read are `controller_refs`.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

from fundament_secrets.refs import parse_ref

from .bindings import Lookup
from .controller_reads import controller_refs
from .entities import Site
from .profile_table import input_roles, params_for
from .query import providers
from .secret_slots import derived_from, host_slots, row_keys

# The inputs that name refs a role writes: naming one there reads nothing.
_WRITTEN = frozenset({"fundament.edge.zulip.zulip_bots"})


def _refs(value: Any) -> Iterator[str]:
    if isinstance(value, Lookup):
        yield value.ref
    elif isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for part in value.values():
            yield from _refs(part)
    elif isinstance(value, list | tuple):
        for part in value:
            yield from _refs(part)


def _stated(site: Site) -> list[tuple[str, re.Pattern[str], str]]:
    """(namespace, key pattern, reader) of every row that states one, whoever derives the ref:
    a class of the site may declare a slot of the product's key."""
    cat = site.catalogue
    out = [(row.ns, pattern, row.read_by) for _, row, pattern in row_keys() if row.read_by]
    out += [(cs.ns, re.compile(re.escape(cs.slot.key)), cs.read_by)
            for entry in (*cat.service_types.values(), *cat.classes.values())
            for cs in entry.secrets if cs.read_by]
    return out


def _idle(site: Site, ns: str, entity: str | None) -> bool:
    """A slot of a parked host, or of a service parked hosts alone provide: nothing runs there."""
    if ns == "host":
        return site.hosts[str(entity)].parked
    return ns == "service" and all(site.hosts[h].parked for h in providers(site, str(entity)))


_CONVERGE = "fundament.network.opnsense_converge.opnsense_converge"


def unkeyed_appliances(site: Site) -> list[str]:
    """The check findings of the delivered appliances whose site states no business mirror.
    `check` reads no store, so the stated mirror is what says that a box takes a key."""
    out = []
    mirror = f"{_CONVERGE}_firmware_mirror"
    for host in sorted(site.hosts):
        if not site.hosts[host].reached or site.hosts[host].kind != "appliance":
            continue
        params = params_for(site, host)
        slot = params.get(f"{_CONVERGE}_subscription_slot")
        if slot is None or not slot.value or (mirror in params and params[mirror].value):
            continue
        out.append(f"slot {slot.value} (class firewall): without a business key this "
                   f"delivered appliance runs the community firmware, and the site states no "
                   f"{mirror}: put the key into the slot and set the vendor's business mirror "
                   "on the host, or acknowledge the line where the community firmware is "
                   "accepted for good")
    return out


def unread_slots(site: Site) -> list[str]:
    """The check findings of the slots nothing on the site reads: no input of a role a host
    runs, no controller play and no reader the slot's row states. A pointer reads its owner.
    It reads what `derive_all` derives, never the part-filtered `derive`."""
    if site.part is not None:  # a part holds some hosts; the site's own check judges the slots
        return []
    found, shared, _ = derived_from(site)
    running = [h for h in sorted(site.hosts)
               if not site.hosts[h].parked and site.hosts[h].kind != "device"]
    read = {ref for h in running for key, param in params_for(site, h).items()
            if key not in _WRITTEN for ref in _refs(param.value)}
    read |= {ref for refs in controller_refs(site).values() for ref in refs}
    roles = {entry.role for h in running for entry in input_roles(site, h)}
    stated = [(ns, pattern) for ns, pattern, reader in _stated(site)
              if reader not in site.catalogue.roles or reader in roles]

    def taken(ref: str) -> bool:
        parsed = parse_ref(ref)
        return (ref in read or _idle(site, parsed.namespace, parsed.entity)
                or any(ns == parsed.namespace and p.fullmatch(parsed.key) for ns, p in stated))

    # The gate asks for a `stop` value in a run with a host whose scope holds the ref, which is
    # wider than what a role's input reads.
    held = {ref for h in running for ref in host_slots(site, h)}
    out = []
    for ref, (derived, source) in sorted(found.items()):
        pointing = [p for p, owner in shared.items() if owner == ref]
        if ref in shared or any(map(taken, (ref, *pointing))):
            continue
        gate = derived.slot.gate
        asked = gate == "stop" and derived.slot.required and held & {ref, *pointing}
        ask = ("the gate stops a run that has no value for it" if asked
               else "the gate makes a value for it" if gate == "generate"
               else "no run asks for a value")
        out.append(f"slot {ref} ({source}): nothing on this site reads it, and {ask}; bind a "
                   f"role that reads it (a site role: `secrets` in its meta/fundament.yml), drop "
                   f"what derives it, or acknowledge it")
    return out
