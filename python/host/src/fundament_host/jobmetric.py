"""ExecStopPost of every monitored job: its outcome as textfile metrics.

systemd sets $SERVICE_RESULT, the unit's verdict, and $EXIT_STATUS; only the verdict counts,
because a timeout kills a main process that already exited 0. The unit names itself and the
directory in FUNDAMENT_UNIT and FUNDAMENT_METRICS_DIR. Names, help text and the `unit` label
are the alert rules' contract. FUNDAMENT_OFFSITE_PROVIDER, set on the run of an off-site backup
only, becomes the label `offsite_provider` the dashboards select by. The unit line carries the
`-` prefix, so nothing here can fail the job.
"""

from __future__ import annotations

import os
import time

from .log import journal
from .metrics import metric, write_metrics
from .settings import env


def main() -> int:
    unit = env("FUNDAMENT_UNIT")
    metrics_dir = env("FUNDAMENT_METRICS_DIR")
    result = env("SERVICE_RESULT", "")
    provider = env("FUNDAMENT_OFFSITE_PROVIDER", "")
    labels = {"unit": unit, **({"offsite_provider": provider} if provider else {})}
    log = journal("fundament-job-metric")
    stem = unit.removesuffix(".service").replace("/", "_")
    path = os.path.join(metrics_dir, f"fundament_job_{stem}.prom")
    try:
        write_metrics(path, [
            metric("fundament_job_last_run",
                   "Unix time of the last run of a scheduled job, whatever its outcome",
                   int(time.time()), labels),
            metric("fundament_job_last_success",
                   "Whether the last run of a scheduled job succeeded (1=ok, 0=fail)",
                   int(result == "success"), labels),
        ])
    except (OSError, ValueError) as unwritten:
        # Caught for the priority: a traceback reaches stderr without a marker, journald
        # files it at info, and journalctl -p warning would not show it.
        log.error("%s: cannot write %s: %s", unit, path, unwritten)
    if result != "success":
        log.warning("%s: %s (exit status %s)", unit, result or "unknown",
                    env("EXIT_STATUS", "n/a"))
    return 0
