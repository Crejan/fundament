# fundament.observability

The hub roles render what the domains contribute (the catalogue's `observability` blocks, through `observability_contributions`); they know no domain. Every service here is optional per site: a role runs where the model declares its service.

| Role | What it does |
|---|---|
| `node_exporter` | The host exporter and the two-tier textfile collector runner |
| `prometheus` | The metrics server, its scrape config and the active rule packs |
| `vuln_scan` | Scans the product's pinned releases and the hosts' packages for known vulnerabilities with Grype |
| `package_inventory` | Publishes the host's package database as plain files for the scanner's pull |
| `alertmanager` | Alert routing, inhibits, receivers and the chat and issue bridges |
| `grafana` | The dashboard server; dashboards arrive as contributions |
| `loki` | The log store, single tenant on the filesystem |
| `promtail` | Ships the log archive's tree to the log store |
| `smart_exporter` | SMART health as a slow-tier collector, and self-test timers |
| `psu_exporter` | Power-supply state in band, from the BMC or a PMBus bridge |
| `nvidia_gpu_exporter` | The GPU exporter, a live scrape target |
| `topology_exporter` | Shapes LLDP and bond metrics into a node graph for the dashboards |
| `nut` | The UPS over SNMP, its textfile metrics and the dual-supply halt decision |
| `syslog_client` | Forwards the host's logs to the site's log sink |
| `log_aggregator` | Receives remote syslog and files it per host |
| `log_pull` | Mirrors the logs of hosts that cannot forward, into the archive |
| `pull_source` | The serving half of the read-only pulls: one forced-command key per directory |
| `diag` | Installs the released diag package and wires its dispatcher |

This collection ships no playbook.
