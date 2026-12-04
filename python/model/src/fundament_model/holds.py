"""A role says what every holder of it has: the groups of tier `entitlement` its row lists
under `holds` (doc/model/groups.md#what-a-role-holds). The checks on a hold, and the
memberships a local site derives from it. On a directory or hosted directory site nobody is
made a member: a reader names the role beside the group (`people.standing_groups`)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

from .entities import Site
from .entitlements import GROUP_PREFIX, TIER, catalogue_blocks
from .people import active_accounts, backend, recovery_group


def role_holds(site: Site) -> dict[str, tuple[str, ...]]:
    """Each role that holds a group, with the groups its row lists."""
    return {g.name: g.holds for g in site.identity.groups.values() if g.holds}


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
    elif not problems and (held := role_holds(site)):
        problems += [f"identity group {role}: holds: no reader grants a held group on a "
                     "directory site yet" for role in sorted(held)]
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
