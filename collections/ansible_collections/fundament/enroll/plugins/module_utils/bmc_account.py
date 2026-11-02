"""Move a BMC's login from its carton-sticker password to the desired one (the bmc_account module).

The desired password is tried first, so a done host costs one login and no BMC change.
Otherwise the record's password must log in; the account whose UserName is the login is
PATCHed (If-Match on its ETag) and the new password must then log in on a fresh connection.
Neither password logging in is an error. The record is the operator's import in the store
and is never rewritten: once the desired password logs in, the record's is not tried again.

`connect(password)` returns a client for the login user (bmc_redfish.Redfish, or a test
fake) offering logs_in(), members(), read() and patch().
"""

ACCOUNTS = "/redfish/v1/AccountService/Accounts"


class AccountError(Exception):
    pass


def own_account(client, user):
    for path in client.members(ACCOUNTS):
        body, etag = client.read(path)
        if body and body.get("UserName") == user:
            return path, etag
    raise AccountError(f"no account named {user} under {ACCOUNTS}")


def converge(connect, user, current_password, desired_password, check_mode=False):
    """`login` in the result names the password that logs in afterwards: desired or current."""
    if not desired_password:
        raise AccountError("the desired BMC password is empty")
    if connect(desired_password).logs_in():
        return {"changed": False, "login": "desired"}
    client = connect(current_password)
    if not client.logs_in():
        raise AccountError(f"neither the desired BMC password nor the login record's logs in as {user}")
    if check_mode:
        return {"changed": True, "login": "current"}
    path, etag = own_account(client, user)
    client.patch(path, {"Password": desired_password}, if_match=etag)
    if not connect(desired_password).logs_in():
        raise AccountError(f"the BMC accepted the new password for {user} but it does not log in")
    return {"changed": True, "login": "desired"}
