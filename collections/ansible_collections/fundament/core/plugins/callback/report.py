from __future__ import annotations

DOCUMENTATION = r"""
name: report
author: fundament
type: notification
short_description: The converge's play report
description:
  - Writes one JSON file at the end of the play run, for the converge runner to read; the
    run's report is the runner's.
  - Holds the recap per host and the phase 0 results, the pre-flight's refusals and
    warnings and the secret gate's generated public fields, to_mint, disabled and missing,
    refs and public fields only, and the exit code a phase 0 failure sets.
  - Holds what a play states for itself with C(set_stats), by host (C(stated)), so a play's
    answer travels in the run's report and no play writes a file for it.
  - Holds the hosts a role's task came to (C(reached)) and by host the names of the tasks
    that changed or failed (C(tasks)), names only, never a result.
  - Holds the hosts that came to the mark after their tier's roles and handlers
    (C(completed)), names only.
requirements:
  - enabled in the configuration the converge runner writes
options:
  path:
    description: Where the JSON file is written.
    required: true
    type: str
    ini:
      - section: callback_fundament_report
        key: path
"""

import json  # noqa: E402
import os  # noqa: E402

from ansible.plugins.callback import CallbackBase  # noqa: E402

PHASE_0 = {"fundament.core.preflight": "preflight", "fundament.core.secret_gate": "gate"}
# The fact converge.yml sets on a host after its tier's roles.
ENDED = "fundament_roles_ended"
# What of each phase 0 result the report keeps: refs, public fields and lines, no value.
KEPT = {"preflight": ("refusals", "warnings"),
        "gate": ("generated", "to_mint", "disabled", "missing", "absent")}


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = "notification"
    CALLBACK_NAME = "fundament.core.report"
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.report: dict = {"preflight": None, "gate": None, "exit": None, "recap": {},
                             "stated": {}, "reached": [], "tasks": {}, "completed": []}
        self._reached: set[str] = set()
        self._completed: set[str] = set()

    def _phase_0(self, result, failed: bool) -> None:
        phase = PHASE_0.get(result._task.resolved_action or result._task.action)
        if phase is None:
            return
        data = result._result
        entry = {k: data[k] for k in KEPT[phase] if k in data}
        entry["failed"] = failed
        if failed:
            entry["msg"] = str(data.get("msg", ""))
            if self.report["exit"] is None and isinstance(data.get("fundament_exit"), int):
                self.report["exit"] = data["fundament_exit"]
        self.report[phase] = entry

    def _seen(self, result, outcome: str | None) -> None:
        # A recap alone cannot tell a host with nothing to change from one no role came to
        # (left out by the play, or nothing selected by --tags).
        if (result._task.resolved_action or result._task.action) in PHASE_0:
            return
        role = getattr(result._task, "_role", None)
        # The package lists' refresh precedes every host's roles and is none of them.
        if role is not None and role.get_name() == "fundament.linux.package_lists":
            role = None
        if role is None and outcome is None:
            return
        host = result._host.get_name()
        if role is not None:
            self._reached.add(host)
        if outcome is not None:
            names = self.report["tasks"].setdefault(host, {}).setdefault(outcome, [])
            if (name := result._task.get_name()) not in names:
                names.append(name)

    def v2_runner_on_ok(self, result):
        if ENDED in (result._result.get("ansible_facts") or {}):
            self._completed.add(result._host.get_name())
        self._phase_0(result, False)
        self._seen(result, "changed" if result._result.get("changed") else None)

    def v2_runner_on_failed(self, result, ignore_errors=False):
        self._phase_0(result, True)
        ignored = "changed" if result._result.get("changed") else None
        self._seen(result, ignored if ignore_errors else "failed")

    def v2_runner_on_skipped(self, result):
        self._seen(result, None)

    def v2_playbook_on_stats(self, stats):
        for host in sorted(stats.processed):
            self.report["recap"][host] = stats.summarize(host)
        self.report["stated"] = stats.custom
        self.report["reached"] = sorted(self._reached)
        self.report["completed"] = sorted(self._completed)
        path = self.get_option("path")
        tmp = f"{path}.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(self.report, handle, indent=1, sort_keys=True, default=str)
        os.replace(tmp, path)
