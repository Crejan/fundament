"""A role says what every holder of it has: the groups of tier `entitlement` its row lists
under `holds` (doc/model/groups.md#what-a-role-holds). The checks on a hold, the memberships
a local site derives from it and, on a directory or hosted directory site, where nobody is
made a member and a reader names the role beside the group (`people.standing_groups`), the
readers that take one name."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from .bindings import DCV_SEAT_GROUP, SEAT_MANAGER_TYPE, Refusal
from .entities import Site
from .entitlements import (
    GROUP_PREFIX,
    SIGN_IN_RIGHTS,
    TIER,
    catalogue_blocks,
    entitlement_effects,
    entitlement_holders,
    entitlement_hosts,
    entitlements,
)
from .people import active_accounts, backend, converged, holding_roles, recovery_group
from .profile_table import level_values, role_list
from .query import providers

DCV_SERVER = "fundament.workstation.dcv_server"


def role_holds(site: Site) -> dict[str, tuple[str, ...]]:
    """Each role that holds a group, with the groups its row lists."""
    return {g.name: g.holds for g in site.identity.groups.values() if g.holds}


def holds_said(site: Site) -> dict[str, str]:
    """Role -> one sentence on what every holder of it has, for a report about a person."""
    return {role: f"role {role} holds {', '.join(held)}"
            for role, held in sorted(role_holds(site).items())}


def check_holds(site: Site) -> list[str]:
    """`holds` is a role group's, and lists identity groups of tier entitlement, never the
    IdP's recovery group; a profile never lists what its role holds; on a local site a held
    group a user is put into has a gid."""
    groups = site.identity.groups
    recovery = recovery_group(site)
    problems: list[str] = []
    for role in sorted(role_holds(site)):
        row = groups[role]
        where = f"identity group {role}"
        if row.tier != "role":
            problems.append(f"{where}: holds is a role group's; this one is of tier {row.tier}")
            continue
        for name in row.holds:
            here = f"{where}: holds {name}"
            held = groups.get(name)
            if name == role:
                problems.append(f"{here}: a role never holds itself")
            elif held is None:
                problems.append(f"{here}: {_no_group(site, name)}")
            elif held.tier != TIER:
                problems.append(f"{here}: a group of tier {held.tier}; a role holds groups of "
                                f"tier {TIER} alone")
            elif name == recovery:
                problems.append(f"{here}: the IdP's recovery group; membership there is a "
                                "time window, never a role's")
    for profile in site.people.profiles.values():
        roles = [g for g in profile.groups if g in groups and groups[g].tier == "role"]
        for role in roles:
            for name in sorted(set(groups[role].holds) & set(profile.groups)):
                problems.append(f"person profile {profile.name}: {name} is held by its role "
                                f"{role}; at onboarding the profile would add a membership of "
                                "the person's own, which stays when the person changes role: "
                                "drop it from the profile")
    if not problems and backend(site) == "local":
        problems += _gids(site)
    return problems


def _no_group(site: Site, name: str) -> str:
    """Why `name` is no identity group, with both ways there are to make it one."""
    entitlement = name.removeprefix(GROUP_PREFIX)
    inactive = name.startswith(GROUP_PREFIX) and any(
        entitlement in block for _, block in catalogue_blocks(site, active=False))
    why = (f"it is the derived group of the entitlement {entitlement}, which is not in force "
           "on this site, so the group does not exist" if inactive else
           "it is neither a row of identity.yml groups nor the derived group of an "
           "entitlement in force")
    return f"no identity group; {why}"


def _users(site: Site) -> Iterable[tuple[str, ...]]:
    """The memberships of every local user: persons, service and shared accounts."""
    yield from (p.groups or () for p in site.persons.values())
    yield from (a.groups for a in active_accounts(site).values()
                if a.kind in ("service", "shared"))


def _gids(site: Site) -> list[str]:
    holds, groups = role_holds(site), site.identity.groups
    needed = {name: role for of_user in _users(site) for role in of_user
              for name in holds.get(role, ())}
    return [f"identity group {name}: needs a gid for local users; the role {role} holds it and "
            "a user is in that role (a derived group takes a row of its own to state one: "
            f"{name}: {{tier: {TIER}, gid: <n>}})"
            for name, role in sorted(needed.items()) if groups[name].gid is None]


def with_held_memberships(site: Site) -> Site:
    """On a local site, where the person and account rows are the memberships, every user in a
    role is also in the groups the role holds, after its own: derived into the model, so every
    reader sees it, programs of others included. A directory's memberships are its own."""
    holds = role_holds(site)
    if not holds or backend(site) != "local":
        return site

    def held(own: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(dict.fromkeys([*own, *(h for g in own for h in holds.get(g, ()))]))

    persons = {k: p if p.groups is None else replace(p, groups=held(p.groups))
               for k, p in site.persons.items()}
    accounts = {k: replace(a, groups=held(a.groups)) for k, a in site.identity.accounts.items()}
    return replace(site, persons=persons, identity=replace(site.identity, accounts=accounts))


# The rights whose role takes the one name of the group: right -> who cannot be told of a role.
_ONE_NAME_RIGHTS = {
    "thread-scheduling": "the thread-scheduling daemon (fundament.workstation.player, "
                         "user_group)",
    "approval-broker-administration": "the approval broker (fundament.identity.approval_broker, "
                                      "its administrators' group)",
}


def _one_name_readers(site: Site) -> Iterable[tuple[str, str]]:
    """Every reader that takes one group name, with the group it reads."""
    for host in sorted(site.hosts):
        for e in entitlement_effects(site, host):
            if e.effect.kind == "right" and e.effect.value in _ONE_NAME_RIGHTS:
                yield e.group, f"{_ONE_NAME_RIGHTS[e.effect.value]} on {host}"
    for svc in sorted(site.services.values(), key=lambda s: s.name):
        if svc.type == SEAT_MANAGER_TYPE and providers(site, svc.name):
            yield (str(svc.params.get("entitled_group")),
                   f"the seat manager (service {svc.name}, param entitled_group)")
    for name, estate in sorted(site.cloud.estates.items()):
        yield estate.group, f"the booking service and its nodes (estate {name}, group)"
    for host in sorted(site.hosts):
        if converged(site, host) and any(r.role == DCV_SERVER for r in role_list(site, host)):
            seat = level_values(site, host)[0].get(DCV_SEAT_GROUP)
            if seat is not None and not isinstance(seat.value, Refusal):
                yield str(seat.value), f"the desktop seat helpers on {host} ({DCV_SEAT_GROUP})"
    for share in sorted(site.storage.shares.values(), key=lambda s: s.name):
        if share.group is not None:
            yield share.group, f"the export directory of share {share.name} (its group)"


def check_held_readers(site: Site) -> list[str]:
    """On a directory or hosted directory site a reader that takes one group name cannot be
    told of a role: a hold of the group it reads is refused, never dropped in silence. A local
    site derived the memberships, which every reader sees."""
    holds = role_holds(site)
    if not holds or backend(site) == "local":
        return []
    where = "directory" if backend(site) == "directory" else "provider"
    return [f"identity group {role}: holds {group}, which {reader} reads as one group name and "
            f"cannot be told of a role; drop it from holds and give those persons the "
            f"membership at the {where}"
            for group, reader in _one_name_readers(site)
            for role in sorted(holds) if group in holds[role]]


def unheld_entitlements(site: Site) -> list[str]:
    """Loads; reported by `fundament check`, so that a new entitlement does not arrive
    unnoticed: each entitlement in force whose effect lands on a converged host, whose group no
    role holds and of which the model knows no holder (an account that lists the group, on a
    local site a person too). A profile that lists the group counts for nothing: it acts once.
    On a local site the finding that a right admits nobody says the same of every effect that
    needs a user on the host, so only a right read from a sign-in's groups shows here."""
    local = backend(site) == "local"
    one_name = {group for group, _ in _one_name_readers(site)}
    out = []
    for name, ent in sorted(entitlements(site).items()):
        group, hosts = ent.group or "", entitlement_hosts(site, ent)
        if not hosts or holding_roles(site, group) or entitlement_holders(site, name):
            continue
        if local and not all(e.effect.value in SIGN_IN_RIGHTS for h in hosts
                             for e in entitlement_effects(site, h) if e.entitlement == name):
            continue
        what = f"entitlement {name}: no role holds its group {group}, and the model knows nobody "
        if local:
            out.append(what + "who does; name the group under holds on a role's row in "
                       "identity.yml, give it to a person in persons.yml, or acknowledge this "
                       "line with who is given it at the external issuer")
            continue
        made = "directory" if backend(site) == "directory" else "provider"
        out.append(what + f"who does (memberships are made at the {made}); " + (
            "a program takes its group as one name, so no role can hold it: acknowledge this "
            "line with who is given it person by person" if group in one_name else
            "name the group under holds on a role's row in identity.yml, or acknowledge this "
            "line with who is given it person by person"))
    return out
