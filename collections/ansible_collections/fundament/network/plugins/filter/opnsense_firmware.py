"""The appliance's firmware status as one line of the converge's run.

The run asks `GET /api/core/firmware/status` (opnsense/core,
src/opnsense/mvc/app/controllers/OPNsense/Core/Api/FirmwareController.php, statusAction). A GET
starts no check: it returns what the appliance's own last check found, which its cron job
"Firmware update check" (configd `firmware poll`) runs; only a POST would run one first.

Pending is the status `update` (packages of the installed series) or `upgrade` (a major release).
Everything else is unknown, with the reason: no answer, a refused key, an answer without a
status, a check that failed (`error`), no check since the appliance started (the API answers
`none` then too, without `last_check`), a mirror or repository not ok, a check dated in another
zone than the site's, or one older than the age allowed. A failed or stale read never reads as
current.
"""

import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

PENDING = ("update", "upgrade")
KNOWN = (*PENDING, "none")
LISTED = 5  # packages named in the line; the rest are counted


def check_time(text, zone_name):
    """The appliance's `last_check`, FreeBSD `date`'s default output
    (`Fri Nov 27 23:09:00 CET 2026`), as Unix time. Its zone abbreviation must be one the site's
    zone has at that time; any other text dates nothing."""
    parts = str(text).split()
    if len(parts) != 6:
        return None
    _, month, day, clock, abbreviation, year = parts
    try:
        naive = datetime.strptime(f"{month} {day} {clock} {year}", "%b %d %H:%M:%S %Y")
    except ValueError:
        return None
    if abbreviation in ("UTC", "GMT"):
        return naive.replace(tzinfo=UTC).timestamp()
    try:
        zone = ZoneInfo(zone_name)
    except (ZoneInfoNotFoundError, ValueError):
        return None
    for fold in (0, 1):  # the hour a clock goes back twice: its abbreviation tells which
        local = naive.replace(tzinfo=zone, fold=fold)
        if local.tzname() == abbreviation:
            return local.timestamp()
    return None


def _changes(doc):
    """What is pending, from the controller's sorted lists: packages, or the new release."""
    if doc.get("status") == "upgrade":
        release = doc.get("upgrade_major_version") or "a new release"
        return f"upgrade to {release} pending"
    rows = doc.get("all_packages") or {}
    rows = rows.values() if isinstance(rows, dict) else rows
    named = [f"{r.get('name')} {r.get('old')} -> {r.get('new')}" for r in rows
             if isinstance(r, dict)]
    more = f" and {len(named) - LISTED} more" if len(named) > LISTED else ""
    listed = ", ".join(named[:LISTED]) + more
    return f"update pending: {len(named)} package(s)" + (f": {listed}" if listed else "")


def firmware_reading(answer, zone_name, now=None, max_age=172800):
    """{state, line} of one registered `uri` result: state is current, pending or unknown."""
    now = time.time() if now is None else now

    def unknown(why):
        return {"state": "unknown", "line": f"firmware: unknown: {why}"}

    if not isinstance(answer, dict):
        return unknown("no read")
    if answer.get("status") != 200:
        status, detail = answer.get("status"), answer.get("msg", "")
        reached = isinstance(status, int) and status > 0
        return unknown((f"HTTP {status}" if reached else "no answer") + f": {detail}")
    doc = answer.get("json")
    if not isinstance(doc, dict):
        return unknown("the answer carries no status")
    status = doc.get("status")
    if status == "error":
        return unknown(f"the last check failed: {doc.get('status_msg', '')}")
    if status not in KNOWN:
        return unknown(f"status {status!r}")
    if "last_check" not in doc:
        return unknown("no check since the appliance started; System, Firmware, Status, "
                       "Check for updates, or its cron job")
    connection, repository = doc.get("connection"), doc.get("repository")
    if connection != "ok" or repository != "ok":
        return unknown(f"the last check found connection {connection!r}, repository "
                       f"{repository!r}")
    checked = check_time(doc["last_check"], zone_name)
    if checked is None:
        return unknown(f"the last check {doc['last_check']!r} is not dated in {zone_name}")
    if now - checked > max_age:
        days = (now - checked) / 86400
        return unknown(f"the last check is {days:.1f} days old ({doc['last_check']}); its cron "
                       "job \"Firmware update check\" does not run")
    version = (doc.get("product") or {}).get("product_version") or doc.get("product_version")
    since = f"checked {doc['last_check']}"
    if status in PENDING:
        reboot = ", needs a reboot" if str(doc.get("status_reboot", "0")) == "1" else ""
        return {"state": "pending",
                "line": f"firmware: {_changes(doc)} (installed {version}, {since}{reboot})"}
    return {"state": "current", "line": f"firmware: current (installed {version}, {since})"}


class FilterModule:
    def filters(self):
        return {"opnsense_firmware_reading": firmware_reading}
