"""google-sso: the hosted workspace directory through Google's own client, on the controller.

The model (`fundament_model.hosted`) says what to ask and what to write; this module only
talks to the Admin SDK Directory API with a service account acting as the site's admin
(domain-wide delegation). Every write is planned first, so a dry run lists the same steps.
"""

from __future__ import annotations

import json
from typing import Any

_SCOPE = "https://www.googleapis.com/auth/admin.directory."
_USER, _MEMBER, _GROUPS = _SCOPE + "user", _SCOPE + "group.member", _SCOPE + "group.readonly"
# What each action asks for, all of it part of the admin key's delegation
# (doc/identity.md#people-on-a-hosted-directory). Google refuses a token request as a whole
# when one scope in it is not delegated, so an action asks for no scope only another needs.
SCOPES = {
    "onboard": (_USER, _MEMBER, _GROUPS),
    "offboard": (_USER, _MEMBER, _GROUPS, _SCOPE + "user.security"),
    "status": (_USER, _GROUPS),
    "vpn_groups": (_USER, _MEMBER),
}
_PAGE = 200
# Secure LDAP serves a POSIX account by name and number only where the API call that set it
# also set systemId (its schema page, 2026-12-17); the page names no value. The empty string is
# the default of the field in Google's OS Login reference and what a working recipe writes.
SYSTEM_ID = ""
_OS_TYPE = "linux"


def directory(key_json: str, admin_email: str, action: str) -> Any:
    """The Directory API as the admin, from the service account key's JSON, with the scopes
    of `action`."""
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_info(
        json.loads(key_json), scopes=list(SCOPES[action]), subject=admin_email)
    return build("admin", "directory_v1", credentials=creds, cache_discovery=False)


def _pages(method: Any, key: str, **kwargs: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    token = None
    while True:
        page = method(pageToken=token, **kwargs).execute()
        out += page.get(key) or []
        token = page.get("nextPageToken")
        if not token:
            return out


def _missing(exc: Exception) -> bool:
    from googleapiclient.errors import HttpError

    return isinstance(exc, HttpError) and exc.resp.status == 404


def user(svc: Any, email: str) -> dict[str, Any] | None:
    try:
        return svc.users().get(userKey=email, projection="full").execute()
    except Exception as exc:
        if _missing(exc):
            return None
        raise


def absent_groups(svc: Any, addresses: list[str]) -> list[str]:
    """The addresses of `addresses` the provider has no group for. `members.hasMember` cannot
    tell a missing group from a missing user, so each group is asked for itself.

    Google's reference for groups.get (developers.google.com/workspace/admin/directory/
    reference/rest/v1/groups/get, read 2026-12-14) names the scopes of `groups.get` but not what
    it answers for a group that does not exist. 404 is taken as that answer, as `users.get` is
    above; any other status fails with the address and the status instead of a guess.
    This is not verified against Google."""
    from googleapiclient.errors import HttpError

    absent = []
    for address in addresses:
        try:
            svc.groups().get(groupKey=address).execute()
        except HttpError as exc:
            if not _missing(exc):
                raise ValueError(f"cannot tell whether the group {address} exists: the provider "
                                 f"answered status {exc.resp.status}") from exc
            absent.append(address)
    return absent


def group_holder(svc: Any, address: str) -> str | None:
    """The address of the group that has `address` at the provider, None where no group has it.
    `groups.get` takes an alias as the key. The reference of groups.get (read 2026-12-18) does
    not say what is answered for an address a user has; 404 is taken as "no group", and any other
    status fails with the address and the status instead of a guess. Not verified against
    Google."""
    from googleapiclient.errors import HttpError

    try:
        found = svc.groups().get(groupKey=address).execute()
    except HttpError as exc:
        if _missing(exc):
            return None
        raise ValueError(f"cannot tell whether the address {address} is a group's: the provider "
                         f"answered status {exc.resp.status}") from exc
    return str(found.get("email") or address)


def _current(record: dict[str, Any], inputs: dict[str, Any]) -> str:
    """The primary address the provider has the user under now."""
    return str(record.get("primaryEmail") or inputs["primary_email"])


def find_person(svc: Any, inputs: dict[str, Any]) -> dict[str, Any] | None:
    """The person's user at the provider, by their address, else by `<login>@<base domain>`,
    the address an earlier version gave every person and the onboarding removes: an account not
    renamed yet answers to it alone, and a leaver whose account is not renamed must not be taken
    for no one. Whatever answers must be the person's own: a user that has the address as an
    alias of another account fails with both."""
    email, legacy = inputs["primary_email"], inputs["legacy_address"]
    for key in (email, legacy):
        record = user(svc, key)
        if record is None:
            continue
        primary = _current(record, inputs)
        if primary.lower() not in (email.lower(), legacy.lower()):
            raise ValueError(f"the address {key} is an alias of the user {primary} at the "
                             f"provider, who is not {inputs['login']}'s account: free the address "
                             "at the provider, then run again")
        return record
    return None


def posix(record: dict[str, Any]) -> dict[str, Any] | None:
    """The user's primary POSIX account, else its first."""
    accounts = record.get("posixAccounts") or []
    return next((a for a in accounts if a.get("primary")), accounts[0] if accounts else None)


def serves(account: dict[str, Any]) -> bool:
    """Whether the directory serves the account to a client by name and number: it carries a
    systemId, even an empty one. Read from the key, not its value, since the empty string is
    what the onboarding writes. Whether the API returns an empty systemId at all is not
    verified: if it drops it, the plan names the account at every run."""
    return "systemId" in account


def member_of(svc: Any, inputs: dict[str, Any]) -> list[str]:
    """The groups of `inputs` (name -> address) the person is a member of now. Every question
    is answered or the whole read fails: part of an answer admits to part of a certificate.

    `members.hasMember` answers 404 for a missing group as for a missing user, and the one
    that tells them apart is `groups.get`, a scope this action does not ask for. The user was
    read above, so a 404 here is taken as the group, as `absent_groups` does for `groups.get`.
    Google's reference for members.hasMember (developers.google.com/workspace/admin/directory/
    reference/rest/v1/members/hasMember) was not read for that answer. Not verified against
    Google."""
    from googleapiclient.errors import HttpError

    record = find_person(svc, inputs)
    if record is None:
        raise ValueError(f"no user {inputs['primary_email']} at the provider")
    email = _current(record, inputs)
    member = []
    for group, address in inputs["groups"].items():
        try:
            if svc.members().hasMember(groupKey=address, memberKey=email).execute()["isMember"]:
                member.append(group)
        except HttpError as exc:
            if _missing(exc):
                raise ValueError(f"the provider has no group {address} (or no member {email} "
                                 "of it): create the group at the provider, then run again"
                                 ) from exc
            raise ValueError(f"cannot tell whether {email} is a member of the group {address}: "
                             f"the provider answered status {exc.resp.status}") from exc
    return member


def used_uids(svc: Any) -> set[int]:
    users = _pages(svc.users().list, "users", customer="my_customer", projection="full",
                   maxResults=_PAGE, fields="users(posixAccounts(uid)),nextPageToken")
    return {int(a["uid"]) for u in users for a in u.get("posixAccounts") or [] if a.get("uid")}


def next_uid(used: set[int], first: int, last: int, retired: list[int]) -> int:
    """The next uid after the highest in the range, never a retired one."""
    taken = {u for u in used if first <= u <= last} | set(retired)
    uid = max(taken, default=first - 1) + 1
    while uid in taken:
        uid += 1
    if uid > last:
        raise ValueError(f"the id range {first}-{last} is full")
    return uid


def _held(record: dict[str, Any]) -> set[str]:
    return {a.lower() for a in (record.get("aliases") or []) + (record.get("nonEditableAliases")
                                                                 or [])}


def onboard_plan(svc: Any, inputs: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """(the steps, what apply needs): create the user at the person's one address, its POSIX
    account and keys, its groups.

    The onboarding never writes an address of an existing account and never removes an alias:
    an account that is still under `<login>@<base domain>`, or holds it as an alias, is renamed
    at the provider by hand, and the plan stops here, before any write, and says so (the record
    doc/adr/hosted-directory-person-has-one-address.md)."""
    email, legacy = inputs["primary_email"], inputs["legacy_address"]
    if absent := absent_groups(svc, list(inputs["groups"])):
        raise ValueError("the provider has no group " + ", ".join(absent)
                         + ": create each at the provider, then run again")
    record = find_person(svc, inputs)
    if record and record.get("suspended"):
        # Memberships and keys alone give a host login back (access ends by membership and
        # key, not by suspension), so a leaver is never half-returned: same rule as the
        # directory's entry.
        raise ValueError(f"{_current(record, inputs)} is suspended at the provider; re-enabling a "
                         "leaver is a decision taken by hand: unsuspend the user in the admin "
                         "console, then run again")
    if record is not None:
        current = _current(record, inputs)
        if current.lower() != email.lower():
            raise ValueError(f"the account of {inputs['login']} is still {current} at the "
                             f"provider: rename it to {email} there by hand (Admin console, the "
                             f"user, rename), remove the alias {current} the rename leaves, then "
                             "run again. The onboarding writes no address of an existing "
                             "account and creates no second user for the person")
        if legacy.lower() in _held(record):
            raise ValueError(f"{email} still holds the alias {legacy} at the provider: remove it "
                             "there by hand (Admin console, the user, alternate email "
                             "addresses), then run again. The onboarding removes no alias")
    elif (group := group_holder(svc, email)) is not None:
        raise ValueError(f"the address {email} is the group {group}'s at the provider: state "
                         f"another for {inputs['login']} with mail: in persons.yml, or free "
                         "this one at the provider, then run again")
    steps: list[str] = []
    account = posix(record or {})
    first, last = inputs["id_range"]
    if account is not None and first <= int(account["uid"]) <= last:
        uid = int(account["uid"])
    elif inputs.get("uid") is not None:
        uid = int(inputs["uid"])
        if uid in used_uids(svc):
            raise ValueError(f"uid {uid} (the person's pin) is another user's at the provider")
    else:
        uid = next_uid(used_uids(svc), first, last, inputs["retired_uids"])
    posix_row = {"username": inputs["login"], "uid": str(uid), "gid": str(uid),
                 "homeDirectory": inputs["home"], "shell": inputs["shell"], "primary": True,
                 "gecos": f"{inputs['given']} {inputs['family']}", "systemId": SYSTEM_ID,
                 "operatingSystemType": _OS_TYPE}
    keys = [{"key": k} for k in inputs["keys"]]
    if record is None:
        steps.append(f"create user {email} with uid {uid}")
    else:
        if account is None or str(account.get("uid")) != str(uid) or \
                account.get("username") != inputs["login"] or not serves(account):
            steps.append(f"set the POSIX account of {email}: {inputs['login']} uid {uid}")
        have = sorted(k.get("key") for k in record.get("sshPublicKeys") or [])
        if have != sorted(inputs["keys"]):
            steps.append(f"set the SSH keys of {email} ({len(keys)})")
    groups = []
    for group in inputs["groups"]:
        # A user that does not exist yet is no member of anything.
        if record is not None and svc.members().hasMember(
                groupKey=group, memberKey=email).execute().get("isMember"):
            continue
        groups.append(group)
        steps.append(f"add {email} to {group}")
    return steps, {"create": record is None, "uid": uid, "posix": posix_row, "keys": keys,
                   "groups": groups, "update": bool(steps) and record is not None}


def onboard_apply(svc: Any, inputs: dict[str, Any], plan: dict[str, Any],
                  password: str | None) -> None:
    email = inputs["primary_email"]
    body = {"posixAccounts": [plan["posix"]], "sshPublicKeys": plan["keys"]}
    if plan["create"]:
        svc.users().insert(body={
            "primaryEmail": email,
            "name": {"givenName": inputs["given"], "familyName": inputs["family"]},
            "password": password, "changePasswordAtNextLogin": True, **body}).execute()
    elif plan["update"]:
        svc.users().update(userKey=email, body=body).execute()
    for group in plan["groups"]:
        svc.members().insert(groupKey=group, body={"email": email, "role": "MEMBER"}).execute()


def acts_as(record: dict[str, Any], admin_email: str) -> bool:
    """Whether the user `record` is the account the service account acts as: `admin_email` is
    its primary address or one of its aliases. `users.get` answers for an alias with the one
    record, so the person's own address needs no separate test.

    The last super administrator is not told here: that needs a count over all users, which the
    record does not carry, so only the account the play acts as is refused. Not verified against
    Google's real API: that `aliases` and `nonEditableAliases` of a `projection=full` record list
    every address of the account, and whether Google itself refuses to suspend a super admin."""
    mine = admin_email.lower()
    names = [record.get("primaryEmail"), *(record.get("aliases") or []),
             *(record.get("nonEditableAliases") or [])]
    return mine in {n.lower() for n in names if n}


def offboard_plan(svc: Any, inputs: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """What ends access, in the order that holds: the memberships and the keys first (they carry
    the rights, and a run that stops after them has taken the most), then the suspension, then
    the sign-out. A person the provider does not know has nothing to end. The
    sign-out is no read of the API, so it is always planned for a known user and never counts as
    a change."""
    record = find_person(svc, inputs)
    if record is None:
        return [], {"known": False, "groups": [], "keys": False, "suspend": False,
                    "changed": False}
    email = _current(record, inputs)
    if acts_as(record, inputs["admin_email"]):
        raise ValueError(
            f"{email} is the account the provider is administered as (admin_email "
            f"{inputs['admin_email']}): suspending it would cut off the access this run and every "
            "later one uses, and only the provider's console brings it back. Give another account "
            "the super admin role and point admin_email at it, then run again")
    groups = [g["email"] for g in _pages(svc.groups().list, "groups", userKey=email,
                                         maxResults=_PAGE)]
    keys = bool(record.get("sshPublicKeys"))
    suspend = not record.get("suspended")
    steps = [f"remove {email} from {g}" for g in groups]
    steps += [f"remove the SSH keys of {email}"] if keys else []
    steps += [f"suspend {email}"] if suspend else []
    changed = bool(steps)
    steps.append(f"sign {email} out of every session")
    return steps, {"known": True, "email": email, "groups": groups, "keys": keys,
                   "suspend": suspend, "changed": changed}


def status_answer(svc: Any, inputs: dict[str, Any]) -> dict[str, list[str]]:
    """What the person still holds at the provider, from reads alone. A sign-in session is no
    read of the Directory API, so it is said and not counted."""
    record = find_person(svc, inputs)
    if record is None:
        return {"held": [], "notes": [f"no user {inputs['primary_email']} at the provider"],
                "groups": []}
    email = _current(record, inputs)
    groups = sorted(g["email"] for g in _pages(svc.groups().list, "groups", userKey=email,
                                               maxResults=_PAGE))
    keys = record.get("sshPublicKeys") or []
    held = [] if record.get("suspended") else [f"an active user {email}"]
    if groups:
        held.append("member of " + ", ".join(groups))
    through = [inputs["holds"][g] for g in groups if g in inputs.get("holds", {})]
    if through:
        held.append("; ".join(through))
    if keys:
        held.append(f"{len(keys)} SSH key(s) at the provider")
    notes = ["suspended"] if record.get("suspended") else []
    return {"held": held, "notes": [*notes, "sign-in sessions are not readable"],
            "groups": groups}


def offboard_apply(svc: Any, inputs: dict[str, Any], plan: dict[str, Any]) -> None:
    if not plan["known"]:
        return
    email = plan["email"]
    for group in plan["groups"]:
        svc.members().delete(groupKey=group, memberKey=email).execute()
    if plan["keys"]:
        svc.users().update(userKey=email, body={"sshPublicKeys": []}).execute()
    if plan["suspend"]:
        svc.users().update(userKey=email, body={"suspended": True}).execute()
    svc.users().signOut(userKey=email).execute()
