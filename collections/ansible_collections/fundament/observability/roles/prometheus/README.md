# prometheus

The metrics server, its scrape config and the active rule packs.

Inputs: `meta/argument_specs.yml`. Bound from the model: `prometheus_retention`, `prometheus_retention_size`, `prometheus_alertmanager_target`, `prometheus_scrape_jobs`, `prometheus_rule_packs`, `prometheus_expected_up`, `prometheus_on_demand`, `prometheus_hypervisors`, `prometheus_nfs_clients`, `prometheus_watched_units`, `prometheus_jobs`, `prometheus_backups`, `prometheus_runbook_base`.

Traps:

- A reload's exit status lies (ExecReload is a HUP), and `prometheus_config_last_reload_successful` still says 1 until the reload has ended: the handler waits for the same process to move `prometheus_config_last_reload_success_timestamp_seconds`.
- A restart's exit status lies too (the unit is Type=simple and comes back by itself): the handler waits until the process the restart started holds the port and `/-/ready` answers, with no restart of systemd's own in between.
- A pack with no template in this role is reported, not rendered: its owner has not shipped it yet.
- absent() takes no regex: a guard pins one instance, so a pack names one host.
- A backup's run is aged by its ledger, its prune, check and verify by their unit's job series: `BackupJobMetricsMissing` fires for a unit that has not run yet. `BackupJobNoRecentSuccess` reads the last success from the server's history, as far back as the job's `stale_after`: a shorter retention makes it fire sooner, never later. That read is costly, so it has a group of its own with a 4m interval.
- NfsClientMountstatsMissing fires per scraped NFS client that is up and reports no successful mountstats collector (`node_scrape_collector_success`), never on a client that is off or mounts nothing at the moment; not rendered where the model scrapes no NFS client.
