# monitored_job

One oneshot per schedule and one timer each, for every job of `jobs.yml` on this host, with
`fundament-job-metric` (a kit program) as ExecStopPost, and after it the job's `stop_post` where
it has one. The row runs where the host has a
job; a role that ships a job's script only ships the script.

Inputs: bound `monitored_job_jobs`, `monitored_job_kit_prefix`,
`monitored_job_textfile_dir`; `monitored_job_path`.

Contract: `fundament_job_last_run` and `fundament_job_last_success`, label `unit`, are what
the alert rules read; `monitored_units` derives the same unit names for the failed-unit alert.
A job with `offsite_provider` adds that label, which the backup dashboards select by.

Traps: only systemd's verdict counts, a timeout kills a main process that exited 0. A job
removed from the model leaves its units behind. A job with several schedules needs a mode
each (the loader refuses otherwise).
