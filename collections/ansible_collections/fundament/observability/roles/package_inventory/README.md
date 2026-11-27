# package_inventory

Publishes the host's package database as plain files for the vulnerability scanner beside the
metrics server, only at a site that has one. The kit program `fundament-package-inventory` runs in
the slow collector tier and copies `os-release` and dpkg's `status` (or rpm's `rpmdb.sqlite`,
through SQLite's backup) under `package_inventory_dir`, laid out as on the host (`etc/os-release`,
`var/lib/dpkg/status`, `var/lib/rpm/rpmdb.sqlite`). No format of ours: Grype reads the tree as it
reads a root file system. `pull_source` serves the directory read-only to `inventory-pull`.

Inputs: `meta/argument_specs.yml`. Bound from the model: `package_inventory_kit_prefix`.

Traps:

- Every run sets the files' times to now, so the scanner reads their age as the inventory's: a
  collector that stopped reads as stale, never as clean.
- The slow tier is node_exporter's: a host that provides no `node-exporter` publishes only at
  converge, and its inventory turns stale.
- Exactly one of dpkg and rpm must be installed, as for the updates collector.
