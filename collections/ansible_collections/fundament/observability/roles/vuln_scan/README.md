# vuln_scan

Scans the product's pinned releases and the hosts' distribution packages for known
vulnerabilities with Grype, on the metrics server's host. Grype matches; the kit program
`fundament-vuln-scan` pulls each host's package inventory hourly (`--pull`, rsync over ssh into
the host's read-only `inventory-pull` account, `pull_source`), runs Grype per target daily and
writes `fundament_vuln.prom`, which the rule pack `vulnerabilities` reads, and
`findings/<target>.tsv` under the state directory, one line per finding.

Inputs: `meta/argument_specs.yml`. Bound from the model: `vuln_scan_kit_prefix`,
`vuln_scan_textfile_dir`, `vuln_scan_targets` (every active pin), `vuln_scan_hosts` (every host
that publishes an inventory, `package_inventory`), `vuln_scan_inventory_key_ref`,
`vuln_scan_acknowledgements` (`vulnerabilities.yml` and the kernel holds). The Grype pin is
`vuln_scan_grype_release`.

Traps:

- A .tar.gz pin goes through `release_archive` under the role's own artifact directory, which
  the role prunes to the active pins; restic's .bz2 and the GPU exporter's .deb are unpacked
  beside it.
- An acknowledgement past its `until` is dropped by the program on every run, not by a converge.
- A failed scan writes `fundament_vuln_scan_success 0` and no counts: never zero findings. A host
  expected up (`presence` always) never pulled fails its scan; one up only now and then has no
  success line until its first pull. A host's inventory time is the age its collector stamped,
  labelled with its presence, so a stopped pull or collector reads as stale, and the rule pack
  alerts on that age for the hosts expected up only.
- A guest no route reaches is pulled through its parent: an `ssh -W` ProxyCommand with the same
  key, since ProxyJump would hand the hop neither `-i` nor `-o`.
- An Ubuntu inventory is scanned twice, Grype's ESM channel off and on: a fix only the second
  run has is `fix="esm"` (no Ubuntu Pro), counted and listed, never an alert.
- The pull is strict on the committed host key half of each host (and hop), rendered from the
  model into `/root/.ssh/known_hosts_inventory_pull` under the model name (`HostKeyAlias`), never
  trusted on first use. The pull's ssh reads no configuration (`-F none`, no global known hosts):
  a key from `/etc/ssh/ssh_known_hosts` or a realm member's `ssh_config.d` is not trusted beside the
  committed half. Only `ssh-ed25519` halves are pinned, the type the product installs. A
  re-created host at the same address pulls again once its converge has installed the slot key; a
  host with no committed half is not pulled and the model names it.
- Grype's own age check refuses a database older than five days: the scan fails, not reads clean.
