"""UPS state for the node_exporter textfile collector: one `upsc` query per
run of the collector runner. Names and labels are the alert rules' contract.
The decider's markers and state file are read back from disk, not trusted
from the variable that wrote them. Settings: the JSON roles/nut renders."""

import os
import sys
import time

from fundament_host import CommandFailed, env, journal, load_settings, metric, tool, write_metrics

DEFAULTS = {
    "upsc_command": "/usr/bin/upsc",
    "ups_name": "battery",
    "textfile_dir": "/var/lib/node_exporter",
    "halt_command": "",
    "shutdown_hook": "/usr/lib/systemd/system-shutdown/nutshutdown",
    "state_file": "/run/nut-decide.state",
    "declined_marker": "/var/lib/nut/shutdown-declined",
    "dryrun_marker": "/var/lib/nut/shutdown-dryrun",
    "upsc_timeout": 10,
}
# Every flag NUT publishes, emitted 0 or 1 so an alert always has a series to resolve on.
FLAGS = "OL OB LB HB RB CHRG DISCHRG BYPASS CAL OFF OVER TRIM BOOST FSD ALARM".split()
NUMBERS = [  # metric, help, upsc variable
    ("nut_battery_charge_percent", "Battery charge, percent.", "battery.charge"),
    ("nut_battery_charge_low_percent", "Charge at which the UPS asserts LB, percent.", "battery.charge.low"),
    ("nut_battery_runtime_seconds", "Estimated runtime left on battery.", "battery.runtime"),
    ("nut_battery_voltage_volts", "Battery voltage.", "battery.voltage"),
    ("nut_input_voltage_volts", "Mains input voltage.", "input.voltage"),
    ("nut_input_frequency_hertz", "Mains input frequency.", "input.frequency"),
    ("nut_output_voltage_volts", "Output voltage delivered to the load.", "output.voltage"),
    ("nut_ups_load_percent", "Load drawn from the UPS, percent of capacity.", "ups.load"),
]
EXHAUSTED = {"declined", "exhausted"}  # decider outcomes: carried by a feed with nothing behind it


def marker(path):
    """(seen, mtime) of an operator-cleared marker file."""
    try:
        return 1, int(os.stat(path).st_mtime)
    except OSError:
        return 0, 0


def decider_state(path):
    """(exhausted, last run) from the decider's state file; unreadable is 0, 0."""
    try:
        outcome, stamp = open(path, encoding="utf-8").read().split()[:2]
        return int(outcome in EXHAUSTED), int(stamp)
    except (OSError, ValueError):
        return 0, 0


log = journal("nut-exporter")
s = load_settings(env("NUT_SETTINGS", "/etc/nut/fundament-nut.json"), DEFAULTS)
if not os.access(s["upsc_command"], os.X_OK):
    sys.exit(0)  # no NUT here: the file stays absent and UpsMetricsMissing says so
ups = s["ups_name"]
try:
    values = tool(s["upsc_command"], timeout=s["upsc_timeout"]).key_values(f"{ups}@localhost", sep=":")
    ok = 1
except CommandFailed as unanswered:
    log.warning("%s", unanswered)
    values, ok = {}, 0  # a timeout and a driver that will not answer are the same: nothing read
flags = values.get("ups.status", "").split()
dryrun, dryrun_at = marker(s["dryrun_marker"])
declined, declined_at = marker(s["declined_marker"])
exhausted, decide_at = decider_state(s["state_file"])

out = [metric("nut_ups_status_flag", "One series per ups.status flag, set (1) or clear (0).",
              int(f in flags), {"ups": ups, "flag": f}) for f in FLAGS]
for name, help_text, key in NUMBERS:
    try:
        value = float(values[key])
    except (KeyError, ValueError):
        value = None  # family declared, no sample: the series is absent, not 0
    out.append(metric(name, help_text, value, {"ups": ups}))
for name, help_text, value in [
    ("nut_upsc_success", "Whether the last upsc query to the UPS succeeded.", ok),
    ("nut_collector_last_run_seconds", "Unix time this collector last ran.", int(time.time())),
    ("nut_shutdown_armed", "Whether the decider halts the host (1) or only logs (0).",
     int(bool(str(s["halt_command"]).strip()))),
    ("nut_powerdown_hook_active", "Whether the distro hook that commands the UPS off is still in place.",
     int(os.access(s["shutdown_hook"], os.X_OK))),
    ("nut_shutdown_dryrun_triggered", "Whether the decider reached a halt while disarmed.", dryrun),
    ("nut_shutdown_dryrun_timestamp_seconds", "Unix time of the newest dry run (0 = never).", dryrun_at),
    ("nut_shutdown_declined_triggered", "Whether a halt was declined because the mains supply still had AC.",
     declined),
    ("nut_shutdown_declined_timestamp_seconds", "Unix time of the newest declined halt (0 = never).", declined_at),
    ("nut_power_protection_exhausted", "Whether the host is carried by a feed with no reserve behind it.",
     exhausted),
    ("nut_decide_last_run_seconds", "Unix time the decider last evaluated the halt condition (0 = never).",
     decide_at),
]:
    out.append(metric(name, help_text, value, {"ups": ups}))
write_metrics(os.path.join(s["textfile_dir"], "nut.prom"), out)
