# pull_source

The serving half of the read-only pulls: one forced-command key per account, each bound to a
read-only rsync (`rrsync -ro`) in one directory. `log-pull` serves a log-source's directory to the
log sink (`log_pull`), `inventory-pull` the published package inventory (`package_inventory`) to
the scanner beside the metrics server (`vuln_scan`).

Inputs: `meta/argument_specs.yml`. Bound from the model: `pull_source_accounts`. Per host, a site
may set `pull_source_read_groups` for an account that must join a group to read its directory.

Traps:

- rrsync is the whole access control: its absence stops the role.
- A `forward` adds `port-forwarding` and one `permitopen` per guest to the same line, after
  `restrict`: sshd takes the first line whose key matches, so a second line for the hop would
  never be read. Remote forwards stay off by sshd's `AllowTcpForwarding local`.
- The homes and the key lines are root's: an account must not edit its own key.
- The read is proved at converge, not found out as a failed pull later.
