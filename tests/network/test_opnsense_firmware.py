"""The appliance's firmware line: a failed or stale firmware read never reads as current.

The answers are `uri` results around what OPNsense's FirmwareController::statusAction returns on
a GET (opnsense/core, src/opnsense/mvc/app/controllers/OPNsense/Core/Api/FirmwareController.php):
the last check's fields from scripts/firmware/check.sh with `status` and `status_msg` on top;
with no check since boot only `product`, `status_msg` and `status: none`.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from ansible_collections.fundament.network.plugins.filter import opnsense_firmware as fw

ZONE = "Europe/Berlin"
NOW = datetime(2026, 11, 27, 12, 0, tzinfo=ZoneInfo(ZONE)).timestamp()
CHECK = {"api_version": "2", "connection": "ok", "repository": "ok",
         "last_check": "Fri Nov 27 03:00:00 CET 2026", "needs_reboot": "0",
         "product_version": "26.7", "product": {"product_version": "26.7"},
         "status": "none", "status_msg": "There are no updates available on the selected mirror."}
UPDATE = {**CHECK, "status": "update", "status_msg": "There is 1 update available.",
          "all_packages": {"opnsense": {"name": "opnsense", "old": "26.7", "new": "26.7.1",
                                        "reason": "upgrade", "repository": "OPNsense"}}}


def answer(doc) -> dict:
    return {"status": 200, "json": doc, "msg": "OK (unknown bytes)"}


FAILED = {
    "no answer": {"status": -1, "msg": "Status code was -1 and not [200]: Request failed"},
    "a refused key": {"status": 401, "json": {"status": 401, "message": "Authentication Failed"},
                      "msg": "Status code was 401 and not [200]"},
    "no JSON": {"status": 200, "msg": "OK (2048 bytes)"},
    "a failed check": answer({**CHECK, "connection": "error", "status": "error",
                              "status_msg": "An error occurred while connecting to the selected "
                                            "mirror."}),
    "no check since boot": answer({"product": {"product_version": "26.7"}, "status": "none",
                                   "status_msg": "Firmware status requires to check for update "
                                                 "first to provide more information."}),
    "a repository not ok": answer({**CHECK, "repository": "untrusted"}),
    "a check three days old": answer({**CHECK, "last_check": "Tue Nov 24 03:00:00 CET 2026"}),
    "a check dated in another zone": answer({**CHECK,
                                             "last_check": "Fri Nov 27 03:00:00 EST 2026"}),
}


@pytest.mark.parametrize("why", FAILED)
def test_failed_firmware_read_never_reads_as_current(why):
    found = fw.firmware_reading(FAILED[why], ZONE, now=NOW)
    assert found["state"] == "unknown" and found["line"].startswith("firmware: unknown: ")
    # The control: the same rules say current, and pending, when the appliance said so.
    assert fw.firmware_reading(answer(CHECK), ZONE, now=NOW)["state"] == "current"
    pending = fw.firmware_reading(answer(UPDATE), ZONE, now=NOW)
    assert pending["state"] == "pending" and "opnsense 26.7 -> 26.7.1" in pending["line"]
