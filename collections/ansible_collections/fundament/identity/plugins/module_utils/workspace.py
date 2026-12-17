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


def alias_holder(svc: Any, alias: str) -> tuple[str, str] | None:
    """(kind, address) of the user or group that has `alias` at the provider, None where nobody
    has it. `users.get` and `groups.get` take any alias as the key, and answer with the one
    record.

    Google's reference for users.aliases.insert (developers.google.com/workspace/admin/
    directory/reference/rest/v1/users.aliases/insert) and its guide (developers.google.com/
    workspace/admin/directory/v1/guides/manage-user-aliases), read 2026-12-14, name the scope
    `admin.directory.user` for the insert and a 201 for success, and say nothing of what is
    answered for an alias another user or group has. So the plan asks first, and fails with the
    alias and the status on any answer but a record or a 404. Not verified against Google."""
    from googleapiclient.errors import HttpError

    def ask(call: Any) -> dict[str, Any] | None:
        try:
            return call.execute()
        except HttpError as exc:
            if _missing(exc):
                return None
            raise ValueError(f"cannot tell whether the alias {alias} is taken: the provider "
                             f"answered status {exc.resp.status}") from exc

    if (found := ask(svc.users().get(userKey=alias, projection="full"))) is not None:
        return "user", str(found.get("primaryEmail") or alias)
    if (found := ask(svc.groups().get(groupKey=alias))) is not None:
        return "group", str(found.get("email") or alias)
    return None


def posix(record: dict[str, Any]) -> dict[str, Any] | None:
    """The user's primary POSIX account, else its first."""
    accounts = record.get("posixAccounts") or []
    return next((a for a in accounts if a.get("primary")), accounts[0] if accounts else None)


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

    email = inputs["primary_email"]
    if user(svc, email) is None:
        raise ValueError(f"no user {email} at the provider")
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


def alias_to_set(svc: Any, inputs: dict[str, Any], record: dict[str, Any] | None) -> str | None:
    """The alias the person lacks, None where the record has it or the site states none. It
    never reads the user's other aliases as anything to remove: a site's super admin address can
    be one of them. An alias another user or group has fails the plan, before any write."""
    alias = inputs.get("alias")
    if not alias:
        return None
    mine = record or {}
    have = {a.lower() for a in (mine.get("aliases") or []) + (mine.get("nonEditableAliases") or [])}
    if alias.lower() in have:
        return None
    holder = alias_holder(svc, alias)
    if holder is not None and holder[1].lower() == inputs["primary_email"].lower():
        return None
    if holder is not None:
        raise ValueError(f"the alias {alias} is the {holder[0]} {holder[1]}'s at the provider: "
                         "state another for the person with alias: in persons.yml, or free "
                         "this one at the provider, then run again")
    return str(alias)


def onboard_plan(svc: Any, inputs: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """(the steps, what apply needs): create or update the user, its POSIX account and keys,
    its groups."""
    email = inputs["primary_email"]
    if absent := absent_groups(svc, list(inputs["groups"])):
        raise ValueError("the provider has no group " + ", ".join(absent)
                         + ": create each at the provider, then run again")
    record = user(svc, email)
    if record and record.get("suspended"):
        # Memberships and keys alone give a host login back (access ends by membership and
        # key, not by suspension), so a leaver is never half-returned: same rule as the
        # directory's entry.
        raise ValueError(f"{email} is suspended at the provider; re-enabling a leaver is a "
                         "decision taken by hand: unsuspend the user in the admin console, "
                         "then run again")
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
                 "gecos": f"{inputs['given']} {inputs['family']}"}
    keys = [{"key": k} for k in inputs["keys"]]
    if record is None:
        steps.append(f"create user {email} with uid {uid}")
    else:
        if account is None or str(account.get("uid")) != str(uid) or \
                account.get("username") != inputs["login"]:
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
    update = bool(steps) and record is not None
    alias = alias_to_set(svc, inputs, record)
    if alias:
        steps.append(f"add the alias {alias} to {email}")
    return steps, {"create": record is None, "uid": uid, "posix": posix_row, "keys": keys,
                   "groups": groups, "update": update, "alias": alias}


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
    if plan["alias"]:
        svc.users().aliases().insert(userKey=email, body={"alias": plan["alias"]}).execute()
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
    email = inputs["primary_email"]
    record = user(svc, email)
    if record is None:
        return [], {"known": False, "groups": [], "keys": False, "suspend": False,
                    "changed": False}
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
    return steps, {"known": True, "groups": groups, "keys": keys, "suspend": suspend,
                   "changed": changed}


def status_answer(svc: Any, inputs: dict[str, Any]) -> dict[str, list[str]]:
    """What the person still holds at the provider, from reads alone. A sign-in session is no
    read of the Directory API, so it is said and not counted."""
    email = inputs["primary_email"]
    record = user(svc, email)
    if record is None:
        return {"held": [], "notes": [f"no user {email} at the provider"], "groups": []}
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
    email = inputs["primary_email"]
    for group in plan["groups"]:
        svc.members().delete(groupKey=group, memberKey=email).execute()
    if plan["keys"]:
        svc.users().update(userKey=email, body={"sshPublicKeys": []}).execute()
    if plan["suspend"]:
        svc.users().update(userKey=email, body={"suspended": True}).execute()
    svc.users().signOut(userKey=email).execute()
