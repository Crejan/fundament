"""Entitlements: a right held person by person, declared once with the group that stands for
it and what it brings; every host derives what its holders get there, as every firewall
derives its rules from a flow declared once (doc/model/groups.md)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from typing import Any

from ._check import NAME, ROLE, Check
from ._parse import named, table
from .entities import LIMIT_KEYS, Effect, Entitlement, Group, Limits, Site
from .errors import ModelError
from .people import (
    active_accounts,
    backend,
    converged,
    entry_hosts,
    local_users,
    persons,
    standing_groups,
)
from .query import active_classes, active_types, hosts_with_class

# The role that writes the resource limits of the groups (`limits` effects).
LIMITS_ROLE = "fundament.linux.group_limits"

# The group of a product entitlement, unless the site maps it to one of its own.
GROUP_PREFIX = "ent-"
TIER = "entitlement"

# The rights a product role delivers: right -> the role that delivers it.
RIGHTS = {
    # The root daemon changes the scheduling of a holder's own threads (`user_group`).
    "thread-scheduling": "fundament.workstation.player",
    # CAP_NET_RAW through the wrappers, and the link and ethtool setters on the fieldbus ports.
    "fieldbus-ports": "fundament.workstation.ethercat_cap",
    # Every NetworkManager polkit action without authentication.
    "network-connections": "fundament.network.workstation_network",
    # A product service's administration: its role is given the group.
    "place-administration": "fundament.workstation.place",
    "remote-console-administration": "fundament.enroll.meshcentral",
    "approval-broker-administration": "fundament.identity.approval_broker",
}

# The rights a service reads from the groups of a sign-in: no group on its host holds them.
SIGN_IN_RIGHTS = frozenset({"place-administration", "remote-console-administration"})

# Keys the product gave up, each with its name now; a site's row under an old one is refused.
RENAMED = {"fieldbus": "fieldbus-use", "realtime": "realtime-use",
           "rt-tuning": "thread-scheduling-use", "netdev": "network-admin"}

# Service params an entitlement of the type replaced: (type, param) -> entitlement.
REPLACED_PARAMS = {("place", "admin_groups"): "place-admin",
                   ("remote-console", "admin_groups"): "remote-console-admin",
                   ("approval-broker", "administrators_group"): "approval-broker-admin"}


def replaced_params(c: Check, type_name: str, given: Any, where: str) -> Any:
    """A service's `params` without those an entitlement replaced, each stated one a problem
    that says what to do instead."""
    if not isinstance(given, dict):
        return given
    kept = {}
    for key, value in given.items():
        ent = REPLACED_PARAMS.get((type_name, str(key)))
        if ent is None:
            kept[key] = value
            continue
        c.add(f"{where}: param {key} is gone: who administers it holds the entitlement {ent}. "
              f"Remove the param and give those persons the group {GROUP_PREFIX}{ent}, or map "
              f"the entitlement in identity.yml to a group of tier {TIER}, never a role group: "
              f"entitlements: {{{ent}: {{group: <that group>}}}}")
    return kept


def _right(c: Check, value: Any, where: str) -> str | None:
    if value not in RIGHTS:
        c.add(f"{where}: right {value!r} is not one of {', '.join(sorted(RIGHTS))}")
        return None
    return str(value)


# limits.conf(5): rtprio 0 to 99, nice -20 to 19; memlock in KiB.
_LIMIT_RANGES = {"rtprio": (0, 99), "nice": (-20, 19)}


def limits_of(c: Check, value: Any, where: str) -> Limits | None:
    """{rtprio?, nice?, memlock?}, at least one: rtprio 0 to 99, nice -20 to 19, memlock a
    non-negative integer of KiB or `unlimited`."""
    here = f"{where} limits"
    if not isinstance(value, dict) or not value:
        c.add(f"{here}: a mapping of one or more of {', '.join(LIMIT_KEYS)}")
        return None
    if not c.mapping(value, here, (), LIMIT_KEYS):
        return None
    before = len(c.problems)
    out: dict[str, Any] = {}
    for key, (low, high) in _LIMIT_RANGES.items():
        if key in value:
            out[key] = c.integer(value, key, here, low=low, high=high)
    if "memlock" in value:
        mem = value["memlock"]
        if mem == "unlimited" or (isinstance(mem, int) and not isinstance(mem, bool)
                                  and mem >= 0):
            out["memlock"] = mem
        else:
            c.add(f"{here}: memlock {mem!r} is a non-negative integer of KiB or unlimited")
    return Limits(**out) if len(c.problems) == before else None


@dataclass(frozen=True)
class EffectKind:
    parse: Callable[[Check, Any, str], Any]  # the value, or None after a problem
    role: Callable[[Any], str]  # the role that delivers an effect of this kind and value
    # The role takes one group per value: two entitlements bringing it to a host are refused.
    one_group: bool = True


# The product's vocabulary of what an entitlement brings: a `brings` entry is a one-key
# mapping {<kind>: <value>}; any other key is refused.
EFFECTS: dict[str, EffectKind] = {
    "right": EffectKind(_right, RIGHTS.__getitem__),
    # One line set per group: several entitlements may raise limits on one host.
    "limits": EffectKind(limits_of, lambda _: LIMITS_ROLE, one_group=False),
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
    if sum(e.kind == "limits" for e in out) > 1:
        c.add(f"{here}: limits appears twice; one entry states every limit of the group")
    return tuple(out)


def catalogue_entitlements_of(c: Check, raw: Any, where: str, origin: str
                              ) -> dict[str, Entitlement]:
    """A type's or class's `entitlements` block: name -> {description, brings, at?,
    user_text?}. The group is the product's, `ent-<name>`; a catalogue entry never states one.
    `at` names the role its limits follow: they land on every host that runs it, whatever
    class took its row. `user_text` is what a holder gets, in the user guide's words."""
    out: dict[str, Entitlement] = {}
    for name, spec in table(c, {"entitlements": raw}, "entitlements", where):
        here = f"{where} entitlement {name}"
        if named(c, name, here) and c.mapping(spec, here, ("description", "brings"),
                                              ("at", "user_text")):
            out[name] = Entitlement(name, c.text(spec, "description", here) or "",
                                    brings_of(c, spec["brings"], here), origin=origin,
                                    at=c.text(spec, "at", here, default=None, pattern=ROLE),
                                    user_text=c.text(spec, "user_text", here, default=None))
    return out


def site_entitlements_of(c: Check, data: dict) -> tuple[
        dict[str, Entitlement], dict[str, str], dict[str, Limits]]:
    """identity.yml `entitlements`: a row of `group` and `limits` alone, either or both, maps a
    catalogue entitlement to a group of the site's and states the site's limits values over
    the product's; any other row is the site's own entitlement, `{description, brings, hosts,
    group?}`. (site entitlements, mappings, limits values)"""
    own: dict[str, Entitlement] = {}
    maps: dict[str, str] = {}
    limits: dict[str, Limits] = {}
    for name, spec in table(c, data, "entitlements", "identity.yml"):
        here = f"identity entitlement {name}"
        if not named(c, name, here):
            continue
        if name in RENAMED:
            c.add(f"{here}: the product's entitlement is {RENAMED[name]} now; name the row "
                  f"{RENAMED[name]}, with {{group: <the site's group>}} to keep that group")
            continue
        if isinstance(spec, dict) and spec and set(spec) <= {"group", "limits"}:
            group = c.text(spec, "group", here, default=None, pattern=NAME)
            if group:
                maps[name] = group
            if "limits" in spec and (values := limits_of(c, spec["limits"], here)):
                limits[name] = values
        elif c.mapping(spec, here, ("description", "brings", "hosts"), ("group",)):
            own[name] = Entitlement(
                name, c.text(spec, "description", here) or "", brings_of(c, spec["brings"], here),
                group=c.text(spec, "group", here, default=None, pattern=NAME),
                hosts=c.names(spec, "hosts", here, pattern=NAME))
    return own, maps, limits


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
    return {name: replace(ent, brings=_site_values(site, ent), group=group_of(site, ent))
            for name, ent in sorted(out.items())}


def _site_values(site: Site, ent: Entitlement) -> tuple[Effect, ...]:
    """What a catalogue entitlement brings, with the site's limits values over the product's
    key by key; the load refuses values for one that brings no limits."""
    values = site.identity.entitlement_limits.get(ent.name)
    if values is None or ent.origin is None:
        return ent.brings
    return tuple(Effect(e.kind, replace(e.value, **values.stated())) if e.kind == "limits"
                 else e for e in ent.brings)


def entitlement_groups(site: Site) -> dict[str, Group]:
    """The group rows the entitlements in force bring into the site's groups: an entitlement's
    product group the site does not declare itself, tier entitlement, no gid. A site states a
    gid by declaring the row."""
    declared = site.identity.groups
    return {ent.group: Group(ent.group, TIER, ent.description)
            for ent in entitlements(site).values()
            if ent.group == f"{GROUP_PREFIX}{ent.name}" and ent.group not in declared}


def entitlement_hosts(site: Site, ent: Entitlement) -> list[str]:
    """The hosts where some effect of the entitlement in force lands (`_lands`): its right where
    the delivering role runs, its limits where the anchor role runs, whatever class put the
    role there. The one answer to "where does it land"."""
    return [h for h in sorted(site.hosts) if any(_lands(site, ent, e, h) for e in ent.brings)]


def _entry_hosts(site: Site, ent: Entitlement) -> list[str]:
    """The converged hosts of the entry that contributes the entitlement: a catalogue entry's
    hosts (a type's providers, a class's hosts), or the hosts of the site entitlement's
    classes; where an effect with no role of its own lands."""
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
    flow follows where its service runs, and its limits wherever its anchor role (`at`) runs;
    every other effect on the entitlement's hosts. The anchor is read from its profile rows,
    not the role list, whose group_limits row reads the limits."""
    if ent.origin is not None and effect.kind == "right":
        return converged(site, host) and _runs(site, host, RIGHTS[effect.value])
    if ent.origin is not None and effect.kind == "limits" and ent.at is not None:
        from .profile_table import runs_row  # the profile table reads the bindings, they read us

        return converged(site, host) and runs_row(site, host, ent.at)
    return host in _entry_hosts(site, ent)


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


def group_limits(site: Site, host: str) -> list[tuple[str, Limits]]:
    """The groups whose entitlements raise resource limits on the host, with the limits, by
    group. One per group: one group stands for one entitlement, which brings limits once."""
    if host not in site.hosts:
        raise ModelError([f"no host {host} in site {site.info.name}"])
    # Limits only: a right lands by the role list, whose group_limits row reads this.
    return sorted(((ent.group or "", effect.value) for ent in entitlements(site).values()
                   for effect in ent.brings
                   if effect.kind == "limits" and _lands(site, ent, effect, host)),
                  key=lambda row: row[0])


def entitlement_holders(site: Site, name: str) -> tuple[str, ...]:
    """The logins the model knows to hold the entitlement: the active accounts whose `groups`
    list its group or a role that holds it, and on a local site the enabled persons whose row
    does. On a directory or hosted directory site a person's memberships are made at the
    directory or the provider and are no model data: the answer there holds the accounts
    alone."""
    found = entitlements(site).get(name)
    if found is None:
        raise ModelError([f"no entitlement {name} in force in site {site.info.name}"])
    standing = set(standing_groups(site, found.group or ""))
    out = [a.name for a in active_accounts(site).values() if standing & set(a.groups)]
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
    stated = site.identity.entitlement_limits
    for name in sorted({*site.identity.entitlement_groups, *stated}):
        where = f"identity entitlement {name}"
        if name not in every:
            problems.append(f"{where}: group and limits alone map a catalogue entitlement, and "
                            "there is none of that name; a site entitlement states "
                            "description, brings and hosts")
        elif name not in active:
            # The site's mapping is inert in a part none of its hosts is in; the site keeps it.
            if site.part is None:
                problems.append(f"{where}: maps the entitlement of {every[name]}, which is not "
                                "active on this site; drop the mapping")
        elif name in stated and not any(e.kind == "limits"
                                        for e in _catalogue_brings(site, name)):
            problems.append(f"{where}: limits values for the entitlement of {every[name]}, "
                            "which brings no limits; a site never adds to what it brings")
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
            if EFFECTS[e.effect.kind].one_group and other != e.entitlement:
                problems.append(f"host {host}: entitlements {other} and {e.entitlement} both "
                                f"bring {what}; its role takes one group")
    return problems


def _catalogue_brings(site: Site, name: str) -> tuple[Effect, ...]:
    return next((block[name].brings for _, block in catalogue_blocks(site, active=False)
                 if name in block), ())


def _unprivileged_container(site: Site, host: str) -> bool:
    from .guests import guest  # the guests read what this module's imports read

    h = site.hosts[host]
    return h.kind == "container" and h.placement is not None \
        and bool(guest(site, host).options.get("unprivileged"))


def gate_groups(site: Site, service: str, named: Iterable[str]) -> list[str]:
    """The groups the gate of a service's `auth: oidc` publication admits: those the
    publication names, and those of the entitlements of the service's type, whose holders no
    site has to name there."""
    own = site.catalogue.service_types[site.services[service].type].entitlements
    found = entitlements(site)
    return list(dict.fromkeys([*named, *(found[n].group or "" for n in sorted(own)
                                         if n in found)]))


def held_on(site: Site, host: str, group: str) -> bool:
    """On a local site, whether a user of the host is in the group; else the host has none."""
    return any(g == group for u in local_users(site, host) for g, _ in u.groups)


def entitlement_findings(site: Site) -> list[str]:
    """Loads; reported by `fundament check`. On a local site, a right or limits in force on a
    host where no local user is in its group: the host has no such group and the effect
    admits nobody; a right read from a sign-in's groups needs no user there. On any site,
    limits on an unprivileged container: setrlimit raises a hard limit only with
    CAP_SYS_RESOURCE in the initial user namespace, which nothing in the container holds, so
    pam_limits cannot raise one over the container's own."""
    out = []
    local = backend(site) == "local"
    for host in sorted(site.hosts):
        for e in entitlement_effects(site, host):
            what = f"{e.effect.kind} {e.effect.value}"
            signed_in = e.effect.kind == "right" and e.effect.value in SIGN_IN_RIGHTS
            if local and not signed_in and not held_on(site, host, e.group):
                out.append(f"host {host}: entitlement {e.entitlement} brings {what}, and no "
                           f"local user there is in its group {e.group}, so it admits nobody; "
                           f"give a person with an account on {host} the group in "
                           "persons.yml")
            if e.effect.kind == "limits" and _unprivileged_container(site, host):
                out.append(f"host {host}: entitlement {e.entitlement} brings limits to an "
                           "unprivileged container, where no process may raise a hard limit "
                           "over the container's own; the limits grant nothing there")
    return out
