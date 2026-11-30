"""The people section's checks: delivery contracts, person profiles, persons against
them, retired ids, VPN identities and the realm's HBAC fact (`people/deliveries.md`
2.1-2.3, decisions 38, 39)."""

from __future__ import annotations

from ._check import Check
from .entities import ACCESS_ALL, Site
from .load_identity import product_accounts
from .params import bind, check_value, lookup_problem
from .people import active_deliveries, delivery_blocks, realm_member, recovery_group
from .query import classes_of
from .system_accounts import system_accounts


def _deliveries(site: Site) -> list[str]:
    """Names and orders unique among the active contracts; `needs` name earlier ones."""
    problems = []
    names: dict[str, str] = {}
    orders: dict[int, str] = {}
    for entry, block in delivery_blocks(site):
        for d in block.values():
            other = names.setdefault(d.name, entry)
            if other != entry:
                problems.append(f"delivery {d.name}: declared by {entry} and {other}")
            other = orders.setdefault(d.order, d.name)
            if other != d.name:
                problems.append(f"delivery {d.name}: order {d.order} is delivery {other}'s")
    active = active_deliveries(site)
    for d in active.values():
        for need in d.needs:
            if need not in active:
                problems.append(f"delivery {d.name}: needs {need}, which no active type "
                                "declares")
            elif active[need].order >= d.order:
                problems.append(f"delivery {d.name}: needs {need}, which runs later "
                                f"(order {active[need].order})")
    return problems


def _profiles(site: Site) -> list[str]:
    problems = []
    groups = site.identity.groups
    declared = {n for st in site.catalogue.service_types.values() for n in st.deliveries}
    active = active_deliveries(site)
    recovery = recovery_group(site)
    for profile in site.people.profiles.values():
        where = f"person profile {profile.name}"
        tiers = [groups[g].tier for g in profile.groups if g in groups]
        for group in profile.groups:
            if group not in groups:
                problems.append(f"{where}: no identity group {group}")
            elif groups[group].tier == "builtin":
                problems.append(f"{where}: {group} is a builtin group; a profile seeds a role "
                                "and entitlements")
            if group == recovery:
                problems.append(f"{where}: {group} is the IdP's recovery group; membership "
                                "there is a recovery window, never a profile's")
        if tiers.count("role") != 1:
            problems.append(f"{where}: groups hold exactly one role group "
                            f"({tiers.count('role')} given)")
        for d, on in profile.deliveries.items():
            if d not in declared:
                problems.append(f"{where}: no type declares delivery {d}")
            elif on and d not in active:
                problems.append(f"{where}: delivery {d} is on, but no provider of its type "
                                "runs on the site")
        for d in active:
            if d not in profile.deliveries:
                problems.append(f"{where}: delivery {d} is active; switch it on or off "
                                "(no default)")
        c = Check()
        for d, params in profile.params.items():
            if d not in active:
                c.add(f"{where} params: no active delivery {d}")
                continue
            if not isinstance(params, dict):
                c.add(f"{where} params {d}: a mapping of name to value")
                continue
            # A profile sets some values; a required one may come from each person.
            for key, value in params.items():
                spec = active[d].params.get(key)
                if spec is None:
                    c.add(f"{where} params {d}: unknown param {key}")
                elif not lookup_problem(c, value, f"{where} params {d} {key}"):
                    check_value(c, spec, value, f"{where} params {d} {key}")
        problems += c.problems
    return problems


def _persons(site: Site, directory: bool) -> list[str]:
    problems = []
    people = site.people
    active = active_deliveries(site)
    if site.persons:
        for key in ("retention_days", "recovery_max_hours"):
            if getattr(people, key) is None:
                problems.append(f"people.yml: {key} is required once a person exists")
    if people.default_profile is not None and people.default_profile not in people.profiles:
        problems.append(f"people.yml: default_profile {people.default_profile} is no profile")
    retired_uids = {r.uid: r.login for r in people.retired_uids}
    retired_logins = {r.login for r in people.retired_uids}
    for person in site.persons.values():
        where = f"person {person.login}"
        if person.login in retired_logins:
            problems.append(f"{where}: the login is retired; it is never handed out again")
        if person.uid in retired_uids:
            problems.append(f"{where}: uid {person.uid} is retired ({retired_uids[person.uid]})")
        name = person.profile or people.default_profile
        if name is None:
            problems.append(f"{where}: states its profile (people.yml has no default_profile)")
            continue
        profile = people.profiles.get(name)
        if profile is None:
            problems.append(f"{where}: profile {name} is no person profile")
            continue
        c = Check()
        for d in person.deliveries:
            if d not in active:
                c.add(f"{where} deliveries: no active delivery {d}")
        for d, delivery in active.items():
            # The profile's values join before the check: a required one may sit there.
            given = {**profile.params.get(d, {}), **(person.deliveries.get(d) or {})}
            if profile.deliveries.get(d):
                bind(c, delivery.params, given, f"{where} deliveries {d}")
        problems += c.problems
        for d, on in profile.deliveries.items():
            if on and d in active and active[d].needs_mail and person.mail is None:
                problems.append(f"{where}: delivery {d} addresses a person by mail; state "
                                "mail")
        if not directory and person.groups is not None:
            missing = [g for g in profile.groups if g not in person.groups]
            if missing:
                problems.append(f"{where}: profile {name} seeds {', '.join(missing)}; without "
                                "a directory the person's groups list them")
    # A local site locks a retired login on every host that has it, so it is a person's: no
    # account any entry declares, active on this site or not, and no system login.
    cat, system = site.catalogue, system_accounts()
    accounts = [*site.identity.accounts.values(), *(
        a for entry in (*cat.service_types.values(), *cat.classes.values())
        for a in entry.accounts.values())]
    not_persons = {*product_accounts(site), *system.product}
    for login in sorted(retired_logins - {a.name for a in accounts}):
        if system.login(login) or login in not_persons:
            problems.append(f"people.yml retired_uids: {login} is a system login or a "
                            "product's account, never a person's")
    for acct in accounts:
        if acct.name in retired_logins:
            problems.append(f"account {acct.name}: the login is retired; it is never handed "
                            "out again")
        if acct.uid in retired_uids:
            problems.append(f"account {acct.name}: uid {acct.uid} is retired "
                            f"({retired_uids[acct.uid]})")
    return problems


def check_people(site: Site, backend: str) -> list[str]:
    """The person rows against profiles and deliveries; on a directory site the HBAC rules.
    A hosted directory (hosted-dir) holds memberships as a directory does, without HBAC."""
    directory = backend == "directory"
    problems = _deliveries(site) + _profiles(site) + _persons(site, backend != "local")
    groups = site.identity.groups
    for seg in site.segments.values():
        if seg.members is not None and seg.members not in groups:
            problems.append(f"segment {seg.name}: members {seg.members} is no identity group")
    realm = site.identity.realm
    if directory and (realm is None or realm.hbac is None):
        problems.append("identity.yml realm: hbac is enforced or allow-all on a directory "
                        "site; the identity converge sets the built-in rule to match (no "
                        "default)")
    if directory and realm is not None and realm.hbac == "enforced":
        # With the built-in rule off, a member no rule names admits nobody (decision 41);
        # the converge preflight checks the live rules, this the model's.
        access = {cls for cls, gs in site.identity.access.items() if gs}
        bare = [h for h in sorted(site.hosts) if not site.hosts[h].parked
                and realm_member(site, h) and ACCESS_ALL not in access
                and not access & set(classes_of(site, h))]
        if bare:
            problems.append(f"identity.yml access: with hbac enforced no rule names "
                            f"{', '.join(bare)}, realm members nobody could log in on")
    if directory and realm is not None and realm.hbac == "allow-all":
        named = {g for gs in site.identity.access.values() for g in gs}
        for profile in site.people.profiles.values():
            for group in profile.groups:
                if group in groups and groups[group].tier == "role" and group not in named:
                    problems.append(
                        f"person profile {profile.name}: role group {group} is in no access "
                        "rule; with hbac allow-all its members log in everywhere")
    return problems
