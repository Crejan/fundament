"""google-sso: the hosted workspace directory through Google's own client, on the controller.

The model (`fundament_model.hosted`) says what to ask and what to write; this module only
talks to the Admin SDK Directory API with a service account acting as the site's admin
(domain-wide delegation). Every write is planned first, so a dry run lists the same steps.
"""

from __future__ import annotations

import json
from typing import Any

# The delegation the admin key needs (doc/identity.md#people-on-a-hosted-directory).
READ_SCOPES = (
    "https://www.googleapis.com/auth/admin.directory.user.readonly",
    "https://www.googleapis.com/auth/admin.directory.group.member.readonly",
)
WRITE_SCOPES = (
    "https://www.googleapis.com/auth/admin.directory.user",
    "https://www.googleapis.com/auth/admin.directory.group.member",
    "https://www.googleapis.com/auth/admin.directory.user.security",
)
_PAGE = 200


def directory(key_json: str, admin_email: str, scopes: tuple[str, ...]) -> Any:
    """The Directory API as the admin, from the service account key's JSON."""
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    creds = service_account.Credentials.from_service_account_info(
        json.loads(key_json), scopes=list(scopes), subject=admin_email)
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


def posix(record: dict[str, Any]) -> dict[str, Any] | None:
    """The user's primary POSIX account, else its first."""
    accounts = record.get("posixAccounts") or []
    return next((a for a in accounts if a.get("primary")), accounts[0] if accounts else None)


def group_members(svc: Any, group: str) -> list[dict[str, Any]]:
    """Every user in the group, nested groups resolved, each with its POSIX account and keys:
    {login, uid, gecos, mail, keys}; a member without a POSIX account is left out."""
    members = _pages(svc.members().list, "members", groupKey=group,
                     includeDerivedMembership=True, maxResults=_PAGE)
    out = []
    for m in members:
        if m.get("type") != "USER" or m.get("status", "ACTIVE") != "ACTIVE":
            continue
        record = user(svc, m["email"])
        account = posix(record or {})
        if record is None or record.get("suspended") or account is None:
            continue
        out.append({"login": account.get("username"), "uid": int(account["uid"]),
                    "gecos": account.get("gecos") or record.get("name", {}).get("fullName", ""),
                    "mail": record.get("primaryEmail"),
                    "keys": [k["key"] for k in record.get("sshPublicKeys") or [] if k.get("key")]})
    return out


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


def onboard_plan(svc: Any, inputs: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """(the steps, what apply needs): create or update the user, its POSIX account and keys,
    its groups."""
    email = inputs["primary_email"]
    record = user(svc, email)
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
        try:
            member = svc.members().hasMember(groupKey=group, memberKey=email).execute()
            if member.get("isMember"):
                continue
        except Exception as exc:  # a user that does not exist yet is no member
            if not _missing(exc) and record is not None:
                raise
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


def offboard_plan(svc: Any, inputs: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    email = inputs["primary_email"]
    record = user(svc, email)
    if record is None:
        raise ValueError(f"no user {email} at the provider")
    groups = [g["email"] for g in _pages(svc.groups().list, "groups", userKey=email,
                                         maxResults=_PAGE)]
    steps = [] if record.get("suspended") else [f"suspend {email}"]
    steps += [f"remove {email} from {g}" for g in groups]
    steps.append(f"sign {email} out of every session")
    return steps, {"suspend": not record.get("suspended"), "groups": groups}


def offboard_apply(svc: Any, inputs: dict[str, Any], plan: dict[str, Any]) -> None:
    email = inputs["primary_email"]
    if plan["suspend"]:
        svc.users().update(userKey=email, body={"suspended": True}).execute()
    for group in plan["groups"]:
        svc.members().delete(groupKey=group, memberKey=email).execute()
    svc.users().signOut(userKey=email).execute()
