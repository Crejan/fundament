"""Entitlements: a right held person by person, declared once with the group that stands for
it and what it brings; every host derives what its holders get there, as every firewall
derives its rules from a flow declared once (doc/model/groups.md)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from ._check import NAME, Check
from ._parse import named, table
from .entities import Effect, Entitlement, Group, Site
from .errors import ModelError
from .people import active_accounts, backend, converged, entry_hosts, local_users, persons
from .query import active_classes, active_types, hosts_with_class

# The group of a product entitlement, unless the site maps it to one of its own.
GROUP_PREFIX = "ent-"
TIER = "entitlement"

# The rights a product role delivers: right -> the role that delivers it.
RIGHTS = {
    # The root daemon changes the scheduling of a holder's own threads (`user_group`).
    "thread-scheduling": "fundament.workstation.player",
    # CAP_NET_RAW through the wrappers, and the link and ethtool setters on the fieldbus ports.
    "fieldbus-ports": "fundament.workstation.ethercat_cap",
}


def _right(c: Check, value: Any, where: str) -> str | None:
    if value not in RIGHTS:
        c.add(f"{where}: right {value!r} is not one of {', '.join(sorted(RIGHTS))}")
        return None
    return str(value)


@dataclass(frozen=True)
class EffectKind:
    parse: Callable[[Check, Any, str], Any]  # the value, or None after a problem
    role: Callable[[Any], str]  # the role that delivers an effect of this kind and value


# The product's vocabulary of what an entitlement brings: a `brings` entry is a one-key
# mapping {<kind>: <value>}; any other key is refused.
EFFECTS: dict[str, EffectKind] = {
    "right": EffectKind(_right, RIGHTS.__getitem__),
}


def brings_of(c: Check, raw: Any, where: str) -> tuple[Effect, ...]:
    """`brings`: a non-empty list of effects, each {<kind>: <value>} of `EFFECTS`."""
    here = f"{where} brings"
    if not isinstance(raw, list) or not raw:
        c.add(f"{here}: a non-empty list of effects, each one of "
              f"{', '.join(f'{{{k}: ...}}' for k in EFFECTS)}")
        return ()
    out = []
    for n, entry in enumerate(raw):
        at = f"{here} {n}"
        if not isinstance(entry, dict) or len(entry) != 1:
            c.add(f"{at}: one effect, {{<kind>: <value>}}")
            continue
        (kind, value), = entry.items()
        if kind not in EFFECTS:
            c.add(f"{at}: {kind!r} is no effect; one of {', '.join(sorted(EFFECTS))}")
            continue
        parsed = EFFECTS[kind].parse(c, value, at)
        if parsed is not None:
            out.append(Effect(str(kind), parsed))
    if len(set(out)) != len(out):
        c.add(f"{here}: an effect appears twice")
    return tuple(out)


def catalogue_entitlements_of(c: Check, raw: Any, where: str, origin: str
                              ) -> dict[str, Entitlement]:
    """A type's or class's `entitlements` block: name -> {description, brings}. The group is
    the product's, `ent-<name>`; a catalogue entry never states one."""
    out: dict[str, Entitlement] = {}
    for name, spec in table(c, {"entitlements": raw}, "entitlements", where):
        here = f"{where} entitlement {name}"
        if named(c, name, here) and c.mapping(spec, here, ("description", "brings")):
            out[name] = Entitlement(name, c.text(spec, "description", here) or "",
                                    brings_of(c, spec["brings"], here), origin=origin)
    return out


def site_entitlements_of(c: Check, data: dict) -> tuple[dict[str, Entitlement], dict[str, str]]:
    """identity.yml `entitlements`: a row `{group}` alone maps a catalogue entitlement to a
    group of the site's; any other row is the site's own entitlement, `{description, brings,
    hosts, group?}`. (site entitlements, mappings)"""
    own: dict[str, Entitlement] = {}
    maps: dict[str, str] = {}
    for name, spec in table(c, data, "entitlements", "identity.yml"):
        here = f"identity entitlement {name}"
        if not named(c, name, here):
            continue
        if isinstance(spec, dict) and set(spec) == {"group"}:
            group = c.text(spec, "group", here, pattern=NAME)
            if group:
                maps[name] = group
        elif c.mapping(spec, here, ("description", "brings", "hosts"), ("group",)):
            own[name] = Entitlement(
                name, c.text(spec, "description", here) or "", brings_of(c, spec["brings"], here),
                group=c.text(spec, "group", here, default=None, pattern=NAME),
                hosts=c.names(spec, "hosts", here, pattern=NAME))
    return own, maps


def catalogue_blocks(site: Site, active: bool = True) -> list[tuple[str, dict[str, Entitlement]]]:
    """The entitlements blocks of the catalogue entries, each with its entry: the active ones,
    or with `active` false every entry's."""
    cat = site.catalogue
    types = active_types(site) if active else cat.service_types
    classes = active_classes(site) if active else cat.classes
    out = [(f"service type {t}", cat.service_types[t].entitlements)
           for t in sorted(types) if t in cat.service_types]
    out += [(f"class {k}", cat.classes[k].entitlements)
            for k in sorted(classes) if k in cat.classes]
    return out


def group_of(site: Site, ent: Entitlement) -> str:
    """The group that stands for the entitlement: the site's mapping, else the stated one,
    else the product's `ent-<name>`."""
    return (site.identity.entitlement_groups.get(ent.name) or ent.group
            or f"{GROUP_PREFIX}{ent.name}")


def entitlements(site: Site) -> dict[str, Entitlement]:
    """The site's entitlements in force, each with its group resolved: those of the active
    catalogue entries and the site's own. A name in both is refused at load."""
    out = {}
    for _, block in catalogue_blocks(site):
        for name, ent in block.items():
            out.setdefault(name, ent)
    for name, ent in site.identity.entitlements.items():
        out.setdefault(name, ent)
    return {name: Entitlement(ent.name, ent.description, ent.brings, group_of(site, ent),
                              ent.hosts, ent.origin)
            for name, ent in sorted(out.items())}


def entitlement_groups(site: Site) -> dict[str, Group]:
    """The group rows the entitlements in force bring into the site's groups: an entitlement's
    product group the site does not declare itself, tier entitlement, no gid. A site states a
    gid by declaring the row."""
    declared = site.identity.groups
    return {ent.group: Group(ent.group, TIER, ent.description)
            for ent in entitlements(site).values()
            if ent.group == f"{GROUP_PREFIX}{ent.name}" and ent.group not in declared}


def entitlement_hosts(site: Site, ent: Entitlement) -> list[str]:
    """The converged hosts the entitlement's effects are delivered on: a catalogue entry's
    hosts (a type's providers, a class's hosts), or the hosts of the site entitlement's
    classes."""
    if ent.origin is not None:
        hosts = entry_hosts(site, ent.origin)
    else:
        hosts = sorted({h for cls in ent.hosts or () for h in hosts_with_class(site, cls)})
    return [h for h in hosts if converged(site, h)]


@dataclass(frozen=True)
class EntitlementEffect:
    """One effect a host delivers to an entitlement's holders."""
    entitlement: str
    group: str
    effect: Effect


def _runs(site: Site, host: str, role: str) -> bool:
    """Whether the host's role list holds the role; the lists are computed once per site."""
    from .profile_table import role_list  # the profile table reads the bindings, they read us

    if "role_lists" not in site.cache:
        site.cache["role_lists"] = {h: {r.role for r in role_list(site, h)} for h in site.hosts}
    return role in site.cache["role_lists"][host]


def _lands(site: Site, ent: Entitlement, effect: Effect, host: str) -> bool:
    """A product entitlement's right lands wherever its delivering role runs, as an implicit
    flow follows where its service runs; every other effect on the entitlement's hosts."""
    if ent.origin is not None and effect.kind == "right":
        return converged(site, host) and _runs(site, host, RIGHTS[effect.value])
    return host in entitlement_hosts(site, ent)


def entitlement_effects(site: Site, host: str) -> list[EntitlementEffect]:
    """What the host must deliver: per entitlement in force, its group and each effect that
    lands on the host, by entitlement then declaration order."""
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    return [EntitlementEffect(ent.name, ent.group or "", effect)
            for ent in entitlements(site).values() for effect in ent.brings
            if _lands(site, ent, effect, host)]


def right_group(site: Site, host: str, right: str) -> str | None:
    """The group whose entitlement brings `right` on the host; None where none does. The load
    refuses two on one host."""
    return next((e.group for e in entitlement_effects(site, host)
                 if e.effect == Effect("right", right)), None)


def entitlement_holders(site: Site, name: str) -> tuple[str, ...]:
    """The logins the model knows to hold the entitlement: the active accounts whose `groups`
    list its group, and on a local site the enabled persons whose row lists it. On a directory
    or hosted directory site a person's memberships are made at the directory or the provider
    and are no model data: the answer there holds the accounts alone."""
    found = entitlements(site).get(name)
    if found is None:
        raise ModelError([f"no entitlement {name} in force in site {site.info.name}"])
    out = [a.name for a in active_accounts(site).values() if found.group in a.groups]
    if backend(site) == "local":
        out += [p.login for p in persons(site) if found.group in (p.groups or ())]
    return tuple(sorted(out))


def check_entitlements(site: Site) -> list[str]:
    """Mappings name active catalogue entitlements, site entitlements never redefine one,
    every entitlement's group is an identity group of tier entitlement standing for it alone,
    a site entitlement's classes exist, and every effect on a host has its role there, once."""
    from .profile_table import role_list  # the profile table reads the bindings, they read us

    problems: list[str] = []
    groups = site.identity.groups
    every = {name: entry for entry, block in catalogue_blocks(site, active=False)
             for name in block}
    active = {name for _, block in catalogue_blocks(site) for name in block}
    for name in sorted(site.identity.entitlement_groups):
        where = f"identity entitlement {name}"
        if name not in every:
            problems.append(f"{where}: {{group}} alone maps a catalogue entitlement, and there "
                            "is none of that name; a site entitlement states description, "
                            "brings and hosts")
        elif name not in active:
            problems.append(f"{where}: maps the entitlement of {every[name]}, which is not "
                            "active on this site; drop the mapping")
    for name in sorted(site.identity.entitlements):
        if name in every:
            problems.append(f"identity entitlement {name}: an entitlement of {every[name]}; a "
                            "site maps it to a group of its own with {group} alone and never "
                            "redefines what it brings")
        for cls in site.identity.entitlements[name].hosts or ():
            if cls not in site.catalogue.classes:
                problems.append(f"identity entitlement {name}: class {cls} is not in the "
                                "catalogue")
    held: dict[str, str] = {}
    for ent in entitlements(site).values():
        where = f"entitlement {ent.name}"
        group = groups.get(ent.group or "")
        if group is None:
            problems.append(f"{where}: no identity group {ent.group}")
        elif group.tier != TIER:
            problems.append(f"{where}: group {ent.group} is a {group.tier} group; the group "
                            f"of an entitlement has tier {TIER}")
        other = held.setdefault(ent.group or "", ent.name)
        if other != ent.name:
            problems.append(f"{where}: group {ent.group} stands for entitlement {other} "
                            "already; one group, one entitlement")
    for host in sorted(site.hosts):
        effects = entitlement_effects(site, host)
        if not effects:
            continue
        runs = {r.role for r in role_list(site, host)}
        given: dict[Effect, str] = {}
        for e in effects:
            role = EFFECTS[e.effect.kind].role(e.effect.value)
            what = f"{e.effect.kind} {e.effect.value}"
            if role not in runs:
                problems.append(f"host {host}: entitlement {e.entitlement} brings {what}, "
                                f"which {role} delivers, and the host does not run it")
            other = given.setdefault(e.effect, e.entitlement)
            if other != e.entitlement:
                problems.append(f"host {host}: entitlements {other} and {e.entitlement} both "
                                f"bring {what}; its role takes one group")
    return problems


def entitlement_findings(site: Site) -> list[str]:
    """On a local site, a right in force on a host where no local user is in its group: the
    host has no such group and the right admits nobody. Loads; reported by `fundament check`."""
    if backend(site) != "local":
        return []
    out = []
    for host in sorted(site.hosts):
        effects = [e for e in entitlement_effects(site, host) if e.effect.kind == "right"]
        if not effects:
            continue
        users = local_users(site, host)
        for e in effects:
            if not any(g == e.group for u in users for g, _ in u.groups):
                out.append(f"host {host}: entitlement {e.entitlement} brings right "
                           f"{e.effect.value}, and no local user there is in its group "
                           f"{e.group}, so it admits nobody; give a person with an account on "
                           f"{host} the group in persons.yml")
    return out
