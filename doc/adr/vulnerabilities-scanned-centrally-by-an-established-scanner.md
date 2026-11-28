---
id: vulnerabilities-scanned-centrally-by-an-established-scanner
title: Known vulnerabilities are found by one pinned established scanner beside the metrics server
date: 2026-11-27
status: accepted
---

# Known vulnerabilities are found by one pinned established scanner beside the metrics server

Extends [established-tools-over-own-code](established-tools-over-own-code.md): matching versions
against advisory feeds is a hard job a widely used tool does; and
[role-reads-only-its-inputs](role-reads-only-its-inputs.md): the scanner learns the pins from
its binding, so the five pins that were role vars became params.

## Context

Nothing watched the releases the product pins (the identity provider, the OAuth proxy, the
exporters with the Go standard library compiled in), and the distribution's own update state
says neither which CVE nor how severe. Per-host scanners would need a feed and a database on
every host, and an internet path not every host has. Home text: `doc/observability.md`,
"vuln_scan"; the design is on the tracker.

## Decision

One scanner, Grype, pinned by version and sha256 like every other release, runs on the host of
the metrics server (`fundament.observability.vuln_scan`, predicate `metrics_server`). It fetches
each active product pin with its digest checked (`release_archive` for a `.tar.gz`) and scans the
files: Go build information, jars, lockfiles. A kit program runs it per target and writes
textfile metrics; it matches nothing itself. A failed scan publishes `scan_success 0` and no
counts. The rule pack `vulnerabilities` alerts on fixable high or critical findings (3 days),
on known-exploited ones (1 day), on a stale database and on a failed scan, routed by severity.

## Consequences

- One new egress: the scanner host to Grype's database host, and to the pins' release hosts.
- A site can set a pin at a level (a patched release ahead of the product), and the scanner
  scans what the level sets.
- Not covered in this step: the hosts' distribution packages (step two, through the package
  inventories), the appliance (step three), the hypervisor vendor's packages, CPython, the
  chat server, acme.sh and the NVIDIA driver.
- Sites without a metrics server get no scan and no alert.
- Implemented in `fundament_model.vulns`, `bindings.bind_vuln_scan`,
  `fundament_host.vulns` and the `vulnerabilities` pack of the `prometheus` role.
