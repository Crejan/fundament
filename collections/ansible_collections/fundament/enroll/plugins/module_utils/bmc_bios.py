"""Converge BIOS attributes and the power restore policy over a BMC's Redfish API (the
bmc_bios module).

The write path is the one AMI firmware offers: the Bios object
answers PATCH with 405 and has no Bios/Settings, so the attributes go to
Bios/SD. On a fresh BMC SD does not exist yet (GET 404) and the first PATCH
must carry If-None-Match with the Bios ETag (If-Match is answered with 412);
afterwards SD has its own ETag, sent as If-Match. The values apply at the next
host reboot.

Not idempotent before that reboot: the Bios object keeps reporting the old
values and SD's body carries no Attributes on this firmware, so a second run
sends the same values again. That is harmless and reported as a change.

The BIOS administrator password cannot be read back. It is set through the
Bios.ChangePassword action with an empty OldPassword first; when that is
refused, OldPassword = NewPassword = the secret succeeding means it is already
set (no change); both refused is an error. Check mode cannot tell and only says
it would attempt.

The client is passed in (bmc_redfish.Redfish, or a test fake): it
offers system(), get(), post(), read() -> (body, etag) with (None, None) on
404, and patch(path, body, if_match=, if_none_match=).
"""

import json
import urllib.error

POWER_RESTORE_POLICIES = ("AlwaysOn", "AlwaysOff", "LastState")


class BiosError(Exception):
    pass


def registry_entries(client, name):
    """The AttributeRegistry's RegistryEntries.Attributes, keyed by AttributeName."""
    uri = None
    for member in client.get("/redfish/v1/Registries").get("Members", []):
        ref = member["@odata.id"]
        if ref.rstrip("/").rsplit("/", 1)[-1].split(".")[0] == name.split(".")[0]:
            locations = client.get(ref).get("Location") or []
            uri = next((loc["Uri"] for loc in locations if loc.get("Uri")), None)
            break
    if uri is None:
        raise BiosError(f"/redfish/v1/Registries lists no Location for {name}")
    body = client.get(uri)
    return {e["AttributeName"]: e for e in (body.get("RegistryEntries") or {}).get("Attributes") or []}


def check_value(name, value, entry):
    """Why `value` is not acceptable for registry `entry`, or None."""
    if entry is None:
        return f"{name} is not in the BIOS attribute registry"
    if entry.get("ReadOnly"):
        return "{} ({}) is read-only".format(name, entry.get("DisplayName"))
    kind = entry.get("Type")
    if kind == "Enumeration":
        allowed = [v.get("ValueName") for v in entry.get("Value") or []]
        if value not in allowed:
            return "{} ({}) = {!r} is not one of {}".format(name, entry.get("DisplayName"), value, allowed)
    elif kind == "Boolean":
        if not isinstance(value, bool):
            return "{} ({}) is Boolean, got {!r}".format(name, entry.get("DisplayName"), value)
    elif kind == "Integer":
        if isinstance(value, bool) or not isinstance(value, int):
            return "{} ({}) is Integer, got {!r}".format(name, entry.get("DisplayName"), value)
        low, high = entry.get("LowerBound"), entry.get("UpperBound")
        if (low is not None and value < low) or (high is not None and value > high):
            return "%s (%s) = %d is outside %s..%s" % (name, entry.get("DisplayName"), value, low, high)
    elif kind == "String":
        if not isinstance(value, str):
            return "{} ({}) is String, got {!r}".format(name, entry.get("DisplayName"), value)
    return None


def _checked_password_name(client, action, name):
    info_path = action.get("@Redfish.ActionInfo")
    if not info_path:
        raise BiosError("Bios.ChangePassword carries no @Redfish.ActionInfo to read PasswordName from")
    params = {p.get("Name"): p for p in client.get(info_path).get("Parameters") or []}
    allowed = (params.get("PasswordName") or {}).get("AllowableValues")
    if allowed and name not in allowed:
        raise BiosError(f"{info_path} offers PasswordName {allowed}, not {name}")
    return name  # no AllowableValues listed: the BMC's answer to the POST decides


def _error_code(err):
    """The Redfish `error.code` of a failed request, '' when the body carries none."""
    try:
        return ((json.loads(err.read() or b"{}").get("error") or {}).get("code")) or ""
    except (ValueError, OSError, AttributeError):
        return ""


def set_admin_password(client, bios, password, check_mode, password_name):
    """'set', 'already set' or, in check mode, 'cannot verify, would attempt'."""
    action = (bios.get("Actions") or {}).get("#Bios.ChangePassword")
    if not action or not action.get("target"):
        raise BiosError("the Bios object offers no #Bios.ChangePassword action")
    name = _checked_password_name(client, action, password_name)
    if check_mode:
        return "cannot verify, would attempt"
    try:
        client.post(action["target"], {"PasswordName": name, "OldPassword": "", "NewPassword": password})
        return "set"
    except urllib.error.HTTPError as fresh:
        if "ActionParameterUnknown" in _error_code(fresh):
            raise BiosError(f"the BMC does not know PasswordName {name} (HTTP {fresh.code})")
        try:
            client.post(action["target"], {"PasswordName": name, "OldPassword": password, "NewPassword": password})
            return "already set"
        except urllib.error.HTTPError as again:
            raise BiosError(f"the BIOS refused the administrator password both as new (HTTP {fresh.code}) and as the current one"
                            f" (HTTP {again.code}): another password is set")


def converge(client, attributes, power_restore_policy=None, check_mode=False, admin_password=None,
             admin_password_name="SETUP001"):
    attributes = attributes or {}
    system_path, system, _ = client.system()
    result = {"changed": False, "pending": {}, "reboot_required": False,
              "admin_password": "not managed", "diff": {"before": {}, "after": {}}}

    if attributes or admin_password:
        bios_path = system["Bios"]["@odata.id"]
        bios, bios_etag = client.read(bios_path)
    if attributes:
        # Every value is checked before the password or anything else is written.
        registry = registry_entries(client, bios.get("AttributeRegistry") or "BiosAttributeRegistry")
        errors = [e for e in (check_value(k, v, registry.get(k)) for k, v in sorted(attributes.items())) if e]
        if errors:
            raise BiosError("; ".join(errors))
    if admin_password:
        result["admin_password"] = set_admin_password(client, bios, admin_password, check_mode,
                                                      admin_password_name)
        result["changed"] = result["admin_password"] == "set"
        if result["changed"]:
            bios, bios_etag = client.read(bios_path)  # the SD precondition wants the ETag after the change

    if attributes:
        current = bios.get("Attributes") or {}
        wanted = {k: v for k, v in attributes.items() if current.get(k) != v}
        sd_path = ((bios.get("@Redfish.Settings") or {}).get("SettingsObject") or {}).get("@odata.id") \
            or bios_path + "/SD"
        sd, sd_etag = client.read(sd_path)
        result["diff"]["before"].update({k: current.get(k) for k in wanted})
        result["diff"]["after"].update(wanted)
        result["reboot_required"] = bool(wanted)
        if wanted:
            result["pending"] = wanted
            result["changed"] = True
            if not check_mode:
                if sd is None:
                    client.patch(sd_path, {"Attributes": wanted}, if_none_match=bios_etag)
                else:
                    client.patch(sd_path, {"Attributes": wanted}, if_match=sd_etag)

    before = system.get("PowerRestorePolicy")
    after = power_restore_policy or before
    result["power_restore_policy"] = {"before": before, "after": after}
    if after != before:
        result["diff"]["before"]["PowerRestorePolicy"] = before
        result["diff"]["after"]["PowerRestorePolicy"] = after
        result["changed"] = True
        if not check_mode:
            # The PATCH carries the system ETag as it is after the writes above.
            _, fresh_etag = client.read(system_path)
            client.patch(system_path, {"PowerRestorePolicy": after}, if_match=fresh_etag)
    return result
