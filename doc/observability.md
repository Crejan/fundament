# fundament.observability

*Explanation.*

Metrics, alerts, dashboards, logs and the wiring of the diag package. Every service here is
optional per site: a role runs where the model declares its service, and a site that declares
none has no monitoring stack and loses nothing else. Rows, phases, predicates and `after`
reasons live in `python/model/src/fundament_model/catalogue/profiles.yml` under the profile
`observability`, which every `managed` host carries. Options of each role:
`meta/argument_specs.yml`, release pins (`<role>_release`) included; bound options:
`meta/fundament.yml`; fixed paths: `vars/main.yml`.

| Role | Runs where (predicate) | Phase | OS |
|---|---|---|---|
| `prometheus` | provider of `prometheus` (`metrics_server`) | `service` | debian, ubuntu |
| `vuln_scan` | provider of `prometheus` (`metrics_server`) | `service` | debian, ubuntu |
| `topology_exporter` | provider of `topology-exporter` | `service` | debian, ubuntu |
| `grafana` | provider of `dashboards` | `service` | debian, ubuntu |
| `alertmanager` | provider of `alerting` | `service` | debian, ubuntu |
| `loki` | provider of `log-store` | `service` | debian, ubuntu |
| `log_aggregator` | provider of `syslog` (`log_sink`) | `service` | debian, ubuntu |
| `log_pull` | a sink on a site with a `log-source` (`log_puller`) | `service` | debian, ubuntu |
| `promtail` | a sink on a site with a `log-store` (`log_shipper`) | `service` | debian, ubuntu |
| `package_inventory` | a managed host with an `ssh` endpoint at a site with a `prometheus` provider (`inventory_source`) | `observe` | all |
| `pull_source` | a host carrying a read-only pull account: `log-pull` as a `log-source` provider, `inventory-pull` as above (`pull_source`) | `observe` | all |
| `syslog_client` | any host but the sink, when the sink is not `pull` (`log_forwarder`) | `observe` | all |
| `node_exporter` | provider of `node-exporter` | `observe` | all |
| `smart_exporter` | a host of kind `machine` (`physical_disks`) | `observe` | all |
| `psu_exporter` | a board with BMC sensors (`hardware_psu_sensors`) | `observe` | all |
| `nut` | provider of `ups` | `observe` | debian, ubuntu |
| `nvidia_gpu_exporter` | provider of `gpu-exporter` | `observe` | debian, ubuntu |
| `diag` | a host with an ssh service (`diag_host`) | `observe` | all |

## The hub mechanism

The hub roles know no domain. A catalogue entry (service type or class) declares its
contributions under `observability`: `collectors`, `rules`, `dashboards`, `verbs`, `units`, `probes`. A
contribution is active when the site has a provider of the type or a host of the class;
`observability_contributions` returns the active set and the bindings hand it to the hubs.

- **Scrape targets** are never written: a service with a `monitoring` block derives its targets
  through `scrape_targets`. One job per exporter kind. Every target carries `instance` (the host
  name), `service`, `class`, `placement` (its parent hypervisor, else itself), and `guests` on a
  host that may carry guests.
- **Rule packs** are templates in `prometheus/templates/rules/<id>.yml.j2`, one per producer.
  `prometheus` renders exactly the active packs and removes the rest, each validated by
  `promtool`. A pack id with no template is reported and not rendered. A pack may expose typed
  parameters in its catalogue entry; a site sets them in `observability.yml` under `packs`.
- **Dashboards** are vendored in `grafana/files/dashboards/<id>.json`, treated the same way.
- **Sign-in.** The `dashboards` type is an `sso` client of the site's issuer: Keycloak's realm
  through Grafana's generic provider, or under an external issuer with `groups_api: google`
  Grafana's own google provider, which reads groups itself
  ([model/idp.md#an-external-issuer](model/idp.md#an-external-issuer)). `identity.offboard`
  ends a user's dashboard sessions through the admin API and disables a local user; a user who
  signed in through the provider Grafana refuses to disable, and the play reports the account as
  the IdP's (on a hosted directory it is suspended there before). Other applications with a
  session of their own are ended by hand ([operate/offboard-person.md](operate/offboard-person.md#applications-with-a-session-of-their-own)).
- **Collectors**: `node_exporter` writes `/etc/node_exporter/collectors/<tier>/<name>`, a wrapper
  running the contributed kit program with `--out <textfile_dir>/<name>.prom`. A role that ships
  its own script links it into a tier directory instead, under a name no contribution uses.
- **Routing exceptions** are the `delivery` label a pack sets, never alert names: `immediate`
  posts at critical timing, `announce` at root timing, `person` mails the person in the `user`
  label and never reaches chat.

Rule packs: `node`, `watchdog`, `jobs`, `backup` (the last two generated from `jobs.yml` and
`backups.yml`), `updates`, `disk-unseal`, `network`, `fallback-ssh`, `smart`, `psu`, `ups`,
`hypervisors`, `zfs-backup`, `nfs-server`, `directory-access`, `log-pull`, `certificates`,
`vulnerabilities`, `approval-directory`
([model/approvals.md](model/approvals.md#on-a-site-with-a-directory)).

## Contracts with other roles

- The `directory-access` pack reads job `ipa-access`: the exporter's service type names that as
  its `monitoring.exporter`.
- The job a type's catalogue entry names (`node`, `prometheus`, `ipa-access`, `nvidia`) is the
  product's: the packs, the scrape configuration and the dashboards match it, so the load refuses a
  service of that type that sets another `monitoring.exporter`.
- `nut`'s halt decision reads `psu_ac_ok`, `psu_present`, `psu_collector_success` and
  `psu_collector_last_run_seconds` from `psu_exporter`'s `psu.prom`; renaming one changes when a
  hypervisor halts. `nut` also checks the live cadence of `node_exporter`'s fast timer.
- A role that registers a script in a phase before `observe` cannot assert that the runner exists
  on a first converge: it creates its tier directory.
- The textfile directory and the kit prefix are `host_kit`'s, bound. The bridges, `topology_exporter`,
  `nut` and `log_pull` run on the kit's interpreter; a rebuilt kit changes the daemons' unit files
  through the build id they carry, and the handler restarts them.

## Agreed with fundament.storage

- **Metric names are the producer's.** Off-site quota: `offsite_account_present`,
  `offsite_account_quota_bytes`, `offsite_account_used_bytes`, `offsite_quota_last_run`,
  `offsite_quota_last_success`, `offsite_total_available_bytes`, `offsite_total_used_bytes`.
  Restore test: `fundament_restore_test_*`. The `zfs-backup` pack and dashboard read exactly
  these; the probe's unit is `fundament-offsite-quota.service`.
- **Backup pairs.** The `backup` pack selects `target="<kind>:<name>"`, the storage program's
  label, and reads `settings.stale_after` and `settings.runbook`. It has rules only for an entry
  whose host installs its units: none on a host with `backup_writer: false`, none while the entry
  waits for planned hosts.
- **Backup jobs.** A scheduled `prune`, `check` and `verify` writes no ledger: the `backup` pack
  reads its unit's `fundament_job_last_run` and `fundament_job_last_success`, on either engine.
  One fault raises one of three: `BackupJobMetricsMissing` where the unit never published a run,
  `BackupJobStale` where the last run is older than the block's own `stale_after`,
  `BackupJobNoRecentSuccess` where it still runs, the last run failed and none succeeded within
  `stale_after` (a job that never succeeded: from an hour after its first failed run). A failed
  run is also `SystemdServiceFailed`, until a reboot or `systemctl reset-failed`. The last success
  is read from the metric server's history, `stale_after` back. Where the server holds less than
  that (a `stale_after` longer than `retention.metrics_days`, a history `metrics_size` cut short,
  a new server), it errs to the alert: a job that has failed for longer than the history reaches
  alerts, however recent its last success. Reading that history is costly, so this one rule is
  evaluated every 4 minutes, not every scrape interval: it fires and clears up to that much later.
- **Off-site on a dashboard.** A backup entry whose target is a repository labels its run's
  `fundament_job_*` series `offsite_provider=<provider>`; the dashboards select by it, never by
  an entry's name, and show an entry from its first run on.
- **Rotation pools.** A rotation pool's `zfs_pool_last_scrub_*` series carry
  `target="zpool_class:<class>"`; every other pool's carry no `target`. By that label
  `ZfsUsbScrubOverdue` and `ZfsScrubOverdue` divide the pools, and the data pools' scrub age
  leaves the rotation pools out. No param names them.
- **No verdict on a dashboard** where a schedule or a pack's param decides it: an age, a quota's
  use, the capacity left and a certificate's time left have no threshold colour. Each alert
  judges with the entry's `stale_after` or the param as the site set it; the grafana role copies
  its dashboards and knows neither. A failed run and a panel without data stay red.
- **Runner paths.** `/etc/node_exporter/collectors/{fast,slow}`,
  `/usr/local/bin/node-exporter-run-collectors`, `node-exporter-collectors@.service`,
  `node-exporter-collectors-{fast,slow}.timer`. The textfile directory is the kit's.
- **Registration.** The `nfs` type declares the collector `nfsd`, a kit program taking `--out`, so
  `node_exporter` writes the wrapper at `slow/nfsd`. The backup role registers `slow/zfs-status`
  and `slow/restore-test` as its own scripts; it runs in phase `storage`, so it creates the tier
  directory and asserts nothing about the runner.
- **Failed units.** Backup units reach the alert through `operations.monitored_units`, which both
  `prometheus_watched_units` and `node_exporter_systemd_units` read.

## Installation

- **Release binaries.** Version, URL and sha256 per role in the param `<role>_release` (`vuln_scan_grype_release` for the scan), amd64,
  which the vulnerability scan's binding reads ([vuln_scan](#vuln_scan)); installed when
  the installed version differs. The Grafana and Loki apt packages stay unpinned.
- **ansible-core only.** `grafana.ini` is rendered whole, modules load through `modprobe` and
  `modules-load.d`, firewalld rules through `firewall-cmd`, reconcile durations are integer
  seconds. The collection needs no controller collection beyond ansible-core.

## Validation record

*Reference.*

Run on 2026-12-17 in the agent guest, at `agent/main` b0269771 with the fix that this record
found (the `certificates` pack was missing from `prometheus_shipped_packs`). Valid until a
template or a rule pack of the collection, or a binding that feeds one, changes. Two templates
have been added since (`known_hosts.j2` of `vuln_scan`, `smtp-password.j2` of `alertmanager`),
and `alertmanager.yml.j2`, `grafana.ini.j2` and the `backup` pack changed: this record rendered
none of them as they are now, so it stands for the other templates and packs only. The counts
below (77 template files, 19 rule packs, 141 rules, 5 receivers, 3 inhibit rules) are those of
the run on 2026-12-17; they were not measured again.

**What ran.** A copy of the fixture site `example` with every service the roles key on declared
(`alerting`, `dashboards`, `log-store`, `log-source`, `ups`, `approval-broker`, `gpu-exporter`,
`topology-exporter`, besides the fixture's `prometheus` and `syslog`). Per host, the model's
resolved inputs of each observability role (secrets as a placeholder) went to ansible-core
2.21.5's `template` module against the role's own templates, a pass with the distribution fact
`Debian` and a pass with `Ubuntu`. All 77 template files of the 18 roles that the tree held then
rendered, none under `ignore_errors`. Of those, the 19 rule packs, `prometheus.yml` and `alertmanager.yml` went to
the vendors' tools; the rest was parsed or syntax checked as below.

| Checked by | What | Result |
|---|---|---|
| `promtool` 3.2.1 (the role's pin; sha256 of the release archive equal to `prometheus_release`) `check rules` | the 19 rule packs, 141 rules | pass; `backup` and `jobs` carry duplicate-rule lint warnings, see below |
| `promtool` 2.53.3 (Debian 13) `check rules` | the same 19 | the same result |
| `promtool` 3.2.1 `check config` | `prometheus.yml` with the 19 rendered packs as its rule files | pass |
| `amtool` 0.28.1 (Debian 13 package, equal to `alertmanager_release`) `check-config` | `alertmanager.yml` with the mail template in its template directory: 5 receivers, 3 inhibit rules, 1 template parsed | pass |
| YAML and JSON parse | the other `.yml` and `.json` templates (loki, promtail, grafana provisioning, the JSON settings) | pass |
| `bash -n` | the collectors and the shell wrappers | pass |
| `systemd-analyze verify` 257.13, syntax only | the units and timers; a missing executable is not judged, the guest has none of them | no syntax finding |
| rendered only | `grafana.ini`, `ups.conf` and the other NUT files, sshd and rsyslog drop-ins, `tmpfiles.conf`, `authorized_keys`, the mail template as text | no check by a tool |

Both versions of `promtool` flag duplicate rules in `backup` and `jobs` (6 and 3): the packs
write one alert per entry with the same name and labels and tell them apart in the expression.
The lint is a warning (exit 0 without `--lint-fatal`), which is what the role's `validate`
runs, so the deployment passes; the packs stay as they are.

**Found and fixed.** The `certificates` pack had a template and was active on the fixture, but
`prometheus_shipped_packs` did not name it, so the role reported nothing and rendered nothing:
no expiry alert reached a server. The list names it now, and a test holds that every template
of the role is on the list.

**What has run on a host.** The earlier sentence that no play has run no longer holds. The
trial host (a Debian 13 machine of the guest) ran the whole hub play of one site from a fresh
machine to its end, the real run exit 0 with `failed=0`, a check run and a second real run
after it. Their recaps name two roles of this collection: the `node_exporter` collector
priming (reports `changed` on every run) and `package_inventory`. They do not say which other
roles of the collection the hub's model selects, so what ran of the rest is not recorded here.
No site has been converged with the metrics, alerting, dashboard or log hubs on it, as far as
the closed trial host beads record.

**Not verified anywhere.** Nothing of this was run on a host unless named above:

- every task and handler of the hub roles (`prometheus`, `alertmanager`, `grafana`, `loki`,
  `log_aggregator`, `log_pull`, `promtail`, `vuln_scan`, `topology_exporter`), including the
  installation of the release binaries and the reload and restart waits;
- the chat and issue bridges (`alert-zulip-webhook`, `alert-github-webhook`): their units and
  settings are rendered and the units syntax checked, the programs have not run against a chat
  server or an issue tracker;
- the UPS programs and `nut`'s decision timer: no UPS, no SNMP agent, no halt;
- the `diag` install and its forced command on a host;
- `loki` and `promtail` configurations, `grafana.ini`: no tool of theirs read them;
- the rule packs against live series: a few packs have `promtool test rules` cases in the
  tests, most have none; `promtool check rules` reads syntax and expressions, not behaviour.

## Traps

- **Reload and restart lie.** `ExecReload` is a HUP and `Restart=always` hides a rejected config:
  after a HUP the handler waits for `prometheus_config_last_reload_success_timestamp_seconds` to
  move past what it read before the signal, in the same process. After a restart of prometheus it
  waits for `/-/ready` from the process the restart started: that one holds the port, and systemd
  has restarted nothing since. After a restart of alertmanager, which loads its configuration
  before it listens, it polls `/-/healthy`.
- **`absent()` takes no regex.** With a regex matcher it yields no `instance`, and
  `and on(instance) up` then never fires. A guard pins one host, so a pack names one: the first
  provider. Several providers of one pack are not covered.
- **The group key has no `instance`.** One outage over ten hosts is one chat thread.
- **The watchdog is the only proof of the chat path.** Its receiver never resolves; closing that
  topic would paint an outage green.
- **The API paths.** The server serves under `/prometheus`, alerting under `/alertmanager`; the
  datasources, the diag policy and the metrics path of the `prometheus` type all assume them.
- **No authentication on the APIs.** Reachability is the control: neither is published.
- **Mountstats cardinality.** The `node` job drops the families no dashboard reads at scrape time.
- **Syslog files lines under the sender-claimed name.** The archive trusts the segment.
- **Transport `tls`** has no rendering: the type does not offer it, so the load refuses it.
- **A wrong SNMPv3 identity** fails the driver, not the play; it reads like an unreachable card.
- **A chat driver other than `zulip`** is a refusal: the bridge has no driver interface.

## SMART warnings

*Explanation.*

A drive's warning leaves a host by one of two ways. The packaged daemon, smartd, watches the
drive and mails what it finds. `smart_exporter` publishes the drive's metrics to the node
exporter's textfile directory and runs the self-test timers; the `smart` pack alerts on what it
publishes, and the SMART dashboard shows it. The role switches smartd off only where both hold:
something reads that file, and the pack's alerts reach someone.

| Host | smartd | A SMART warning leaves the host by |
|---|---|---|
| a metrics server of the site scrapes it (the site has a `prometheus` provider that is not parked, and the host provides `node-exporter`), and the pack's alerts reach a receiver (below) | stopped and disabled | the `smart` pack ([alerts](#what-the-smart-pack-alerts-on)) |
| a metrics server scrapes it, and no receiver would get the alerts | enabled and started, as the package sets it up | smartd's mail |
| any other host of kind `machine` | enabled and started, as the package sets it up | smartd's mail |

The alerts reach a receiver where the site has an `alerting` service whose host is not parked
and observability.yml gives a chat receiver with a stream (the `zulip` driver), or a digest
receiver with a person who has a mail address and the site has a mail relay (an `smtp-relay` provider). The alertmanager role sends every
`warning` and `critical` alert to those and to nothing else; a site without either has the
alerts fall to the receiver that sends nothing, which is why smartd then stays.

A host an earlier converge switched off gets smartd back at the next converge where its
warnings do not reach a receiver. Where a release ships both `smartmontools.service` and
`smartd.service` (Ubuntu 24.04), the first is enabled, which makes the second its alias. The
play says that smartd stays (`Say that smartd stays`), and the host's page carries a `SMART
warnings` row that says which of the two holds: no metrics server scrapes the host, or the
alerts reach no receiver. It is no finding ([model/findings.md](model/findings.md)): a site
without a metrics server or an alerting receiver is a state it may choose. The self-test timers
run either way; smartd's default configuration reports a failed self-test.

The check `a_host_keeps_a_smart_warning_someone_reads` reads the route off the alertmanager
role's own template: for every host that runs the role, smartd stays, or every alert of the
pack leaves the routing tree for a receiver other than the discarding one.

### What the smart pack alerts on

What smartd's default configuration (`-a`) reports, as far as the exporter exposes it:

| Alert | Fires when | Severity | smartd's check |
|---|---|---|---|
| `SmartSelfTestFailed` | `smartmon_selftest_last_failed == 1` for 30m | warning | self-test log |
| `SmartSelfTestOverdue` | no self-test for `smart_selftest_max_power_on_hours` | warning | none; the timers' health |
| `SmartHealthFailed` | `smartmon_device_smart_healthy == 0` for 5m | critical | `-H` |
| `SmartPendingSectors` | `smartmon_current_pending_sector > 0` for 1h | warning | `-C 197` |
| `SmartOfflineUncorrectable` | `smartmon_offline_uncorrectable > 0` for 1h | warning | `-U 198` |
| `SmartErrorLogGrowing` | `delta(smartmon_error_log_count[1d]) > 0` | warning | `-l error` |
| `SmartNvmeCriticalWarning` | `smartmon_nvme_critical_warning > 0` for 5m | critical | NVMe critical warning |
| `SmartNvmeMediaErrors` | `increase(smartmon_nvme_media_errors[1d]) > 0` | warning | NVMe media errors |
| `SmartNvmeWearHigh` | `smartmon_nvme_percentage_used >= smart_nvme_percentage_used_warn` for 1h | warning | none; wear, near its end |

`smartmon_error_log_count` is the ATA error count from `smartctl -l error`, or the NVMe error
information log's entry count from the health log. A day's window on the growth alerts keeps them
up past the slow tier's period; they end when the count stops moving. The alerts of severity
`critical` also open an issue where the site has an issues receiver.

What the exporter cannot give, and so no alert stands on: smartd's usage-attribute failure
(`-f`, an attribute at or under its threshold now), and the changes of attribute values it logs
(`-t`). Reallocated sectors and UDMA CRC errors are exposed and shown on the
SMART dashboard; smartd's default does not alert on them either.

### Where smartd's mail goes

Read from the packages, as shipped on Debian 13 (smartmontools 7.4-3), Ubuntu 24.04 (7.4-2build1),
Ubuntu 26.04 (7.5-2) and Proxmox VE 9 (7.4-pve1, 7.5-pve2); none of it ran on a host:

- All four ship the one default line `DEVICESCAN -d removable -n standby -m root -M exec
  /usr/share/smartmontools/smartd-runner`: every drive, every check of the `-a` default, mail to
  `root`. The runner calls `/etc/smartmontools/run.d/10mail`, which needs `/usr/bin/mail`. The
  package only suggests `mailx | mailutils`: on a host without `/usr/bin/mail` the script fails
  and the warning stays in the journal of smartd's unit.
- With `/usr/bin/mail` the mail goes to the local `root`, and from there where the host's mail
  system sends it; the product configures none for a host, and a site that wants the warning
  must have it. Check on the host: `command -v mail`, then
  `echo test | mail -s smartd-test root` and where it arrives.
- Proxmox VE: `pve-manager` depends on a mail transport agent and on `proxmox-mail-forward`,
  which forwards root's mail to the address of `root@pam`. `/usr/bin/mail` comes with
  `zfs-zed`, which recommends `bsd-mailx | mailutils`: a node installed without recommends has
  none.
- smartd with no drive to monitor exits (`-q nodev`, the default), and the unit then fails to
  start; the role fails that host rather than leave it with neither warning.
- Not read: the packages of the RedHat family.

## diag

The role implements the installer contract of the package's README ("For a provisioning
product"): the sshd checks first, `sudo`, the wheel into `/opt/diag-tools/venv` on the kit's
interpreter, `diag-arm` linked, the locked account with a root-owned home, the policy and
`nouns.d`, runtime state through `tmpfiles.d`, the sudoers file through `visudo -cf`, the
generated `diag dispatch-wrapper` as `/usr/local/sbin/diag-dispatch`, then the one key line in
`/etc/ssh/admin_keys/diag-agent`. It reinstalls when the wheel's hash differs from the recorded
one; a `diag_wheel_sha256` that is no sha256 is refused, and without one the package installs
unchecked with a warning and a check finding. The sudoers file and the entrance are derived on
every run. The key line expires on 31 December of the year after the converge (`diag_expiry_days`
of 365; one more year for each further 365 days), so a converge within a year changes nothing. The
sudo rule for people (step 9) is the site's. The catalogue's `verbs` are the package's nouns, spelled as its verb table spells them
(`nfs-server`, not `nfs`); `diag sudoers` refuses a policy naming any other.

## Certificate expiry

Every managed host runs the slow-tier collector `fundament-cert-expiry` (class `managed`). It reads
`/etc/fundament/certs.d/*.paths`, one path per line, which every role that installs a certificate or a
CRL drops (`ssh_host_cert`, `host_tls`, `nfs_tls` its CRL, `step_ca`, `cert_receive` and `acme_cert` for
the delivered service certificates, `approval_broker` for its own and the persons' certificates and its list of revoked host certificates,
`ikev2_responder` its CRL), and writes
`fundament_cert_not_after_seconds{path, kind, source}` (kind `x509` or `ssh`),
`fundament_crl_next_update_seconds{path, source}` and `fundament_cert_unreadable` for a listed file it
cannot read. The dates are openssl's and ssh-keygen's. The rule pack `certificates` alerts
`CertificateExpiring` (warning, under 21 days), `CertificateExpiringSoon` (critical, under 7),
`CrlExpiring` (warning: a list of the controller's, the NFS servers' or the approval broker's, with under
`cert_warn_days` left), `CrlStale` (a CRL past its nextUpdate: no converge has signed a new one,
[storage.md#nfs_tls](storage.md#nfs_tls)) and `CertificateUnreadable`.

Why a kit collector and not an established exporter: the leaves are X.509 files, OpenSSH
certificates and CRLs. `x509-certificate-exporter` reads only the first, the blackbox exporter's TLS
probe only listeners (NFS-over-TLS and SSH are none); the collector runs in the node_exporter's
existing tiers and adds no binary per host. What it does not see: an appliance responder's IKEv2 server
certificate (a Linux responder's is `host_tls`'s, watched; the appliance's is signed again only by a
converge inside the last 30 days of its 365) and its CRL (imported at converge; no host-side timer), the
CA roots, the persons' VPN certificates the controller signs, the people's certificates on their
devices, and a certificate a service obtains itself or a provider serves.

## vuln_scan

The vulnerability scan on the metrics server's host, only at a site that has one: the releases
the product pins (step one of the design) and every Linux host's distribution packages (step
two); the appliance's firmware is step three, a line of the appliance's play, not an alert
([the appliance's firmware](#the-appliances-firmware)). Grype
([established tools](adr/established-tools-over-own-code.md)) matches; the kit program
`fundament-vuln-scan` pulls, runs it and writes the metrics
([adr/vulnerabilities-scanned-centrally-by-an-established-scanner.md](adr/vulnerabilities-scanned-centrally-by-an-established-scanner.md)).

- **The scanner.** `vuln_scan_grype_release` pins Grype 0.122.1 for amd64 by version, URL and the
  sha256 of the release's own `grype_0.122.1_checksums.txt`. It is unpacked under
  `/usr/local/lib/fundament-vuln-scan/grype-<version>`; a raised pin prunes the old tree.
- **The database.** `fundament-vuln-db-update.timer` (03:00, up to 30 minutes later) runs
  `grype db update` into `/var/lib/fundament-vuln-scan/db`; the scan never updates it itself
  (`GRYPE_DB_AUTO_UPDATE=false`). Egress: the scanner host reaches Grype's database host and the
  release hosts of the pins.
- **The pins.** The binding reads every pin of a role some host of the site runs, from the
  role's resolved params (`<role>_release`, the host kit's `host_kit_uv_*`, `keycloak_version`
  and `keycloak_sha256`, `docs_portal_oauth2_*`, `backup_restic_*`), so a level that sets a pin
  is what is scanned; restic's only of the hosts that have it (an entry on the kit's restic
  engine). A `.tar.gz` goes through `release_archive` (fetched, its digest checked,
  unpacked) under `/var/lib/fundament-vuln-scan/artifacts`; restic's `.bz2` is decompressed and
  the GPU exporter's `.deb` unpacked beside it; whatever no pin names is pruned. The target label
  is the artifact's name (`prometheus`, `alertmanager`, `node_exporter`, `nvidia_gpu_exporter`,
  `uv`, `keycloak`, `oauth2-proxy`, `restic`), with its version where two pins of one artifact
  are active. Not scanned: CPython (the kit pins its version, not a digest), the chat server,
  acme.sh, the NVIDIA driver and the appliance (no digest or no feed).
- **The hosts' inventories.** Every managed host with an `ssh` endpoint runs `package_inventory`:
  the kit program `fundament-package-inventory`, in the slow collector tier, copies `os-release`
  and the package database (dpkg's `status`, or rpm's `rpmdb.sqlite` through SQLite's backup)
  under `/var/lib/fundament-package-inventory`, laid out as on the host, and stamps their times
  on every run. No format of ours: Grype reads the tree as a root file system. `pull_source`
  serves the directory to the command account `inventory-pull` (class `managed`, `from: {type:
  prometheus}`): `rrsync -ro` in that one directory, with `from=` what the scanner's pull arrives
  as there, after its gateway host's masquerade and the appliance's tunnel NAT. At a site
  without a metrics server the account is inactive, so nothing lands there
  ([model/operations.md#vulnerabilities](model/operations.md#vulnerabilities)).
- **The path.** `vulns.pull_path` takes the host's address on a segment the scanner holds first,
  then one it reaches through routes or through its own gateway host's masquerade, the FQDN's
  first in each; the caller flow from the scanner is derived on that one segment. A guest on a
  segment nothing routes to (behind its parent's masquerade) is pulled through its parent, as
  the controller reaches it: the parent, pulled itself, carries `port-forwarding` and
  `permitopen="<guest>:22"` on its own `inventory-pull` line, so its key opens that one forward
  beside `rrsync` and no shell; the flow to the guest comes from the parent's address there,
  and the guest's `from=` names that address. On every host `pull_source` matches the pull
  accounts in sshd to local forwards alone (`AllowTcpForwarding local`, no Unix socket, tunnel
  or gateway port), in a drop-in read before the hardening's forwarding-open block, since
  among Match blocks sshd applies a keyword's first instance. A host with neither path is
  left out, its account, flow and scan included, and named by a finding; so is a host without a
  committed host key half, which the account and flow keep but the pull and scan leave out
  ([model/findings.md#finding-inventory-unpulled](model/findings.md#finding-inventory-unpulled)).
- **The pull.** `fundament-vuln-pull.timer` (hourly, up to 5 minutes later) runs
  `fundament-vuln-scan --pull`: per host one rsync over ssh with the account's key
  (`/root/.ssh/id_inventory_pull`, placed by `fundament.core.secret_file`) into
  `/var/lib/fundament-vuln-scan/inventories/<host>`, written beside and renamed, never in place.
  It is the log mirror's pull (`fundament_host.pull`, which `log_pull` uses), strict on the
  host's committed host key half (`HostKeyAlias` is the model name; the file is rendered from the
  model and replaced on every converge, no first use); through a hop, an `ssh -W` ProxyCommand
  with the same key and options and the hop's own half. Hourly, so a host that is up only now and then is pulled while it is; a host
  that is off fails its pull and keeps its last tree.
- **The scan.** `fundament-vuln-scan.timer` (05:00) runs `fundament-vuln-scan --settings
  /etc/fundament/vuln-scan.json`, one `grype dir:<path>` per pin and per host with its own ignore
  rules and a time limit, and writes `fundament_vuln.prom` into the textfile directory and
  `/var/lib/fundament-vuln-scan/findings/<target>.tsv`, one line per finding (`vuln_id`,
  `vuln_severity`, `package`, `installed`, `fix`, `fixed_in`, `acknowledged`). A host's
  inventory is matched against its distribution's own tracker (Debian's security tracker,
  Ubuntu's CVE tracker, Red Hat's security data), whose fixed versions are the distribution's,
  backports included. A converge on a host without a database starts the first update, pull and
  scan without waiting for them.
- **Ubuntu without Pro.** An Ubuntu inventory is scanned twice, Grype's `fix-channel.ubuntu-esm`
  set to `never` (what the archive offers the host) and to `always` (what Ubuntu Pro's ESM would
  offer). A finding the first run has no fix for and the second has is `fix="esm"`: counted,
  listed, never an alert.
- **Acknowledgements.** The entries of `vulnerabilities.yml` and, per host with a `kernel_hold`,
  the fixable findings of its kernel packages (on that host's target) are Grype ignore rules
  (`vulnerability` with `include-aliases`, `package.name`, `fix-state`; every criterion must hold).
  The program drops an entry past its `until` on every run
  ([adr/vulnerability-acknowledgement-expires.md](adr/vulnerability-acknowledgement-expires.md)).

| Metric | Labels | What it says |
|---|---|---|
| `fundament_vuln_open` | `target` (a pin or a host), `kind` (Grype's package type: `deb`, `rpm` for a host), `vuln_severity`, `fix` (`available`, `esm`, `none`), `acknowledged` | a count of findings, one per vulnerability and package version |
| `fundament_vuln_fixable_info` | `target`, `package`, `installed`, `fixed_in`, `vuln_id`, `vuln_severity`, `kev` | 1 per finding with a fix the target can install (`available`), high or critical, not acknowledged; `kev` is CISA's catalogue on the id or an alias |
| `fundament_vuln_db_built_timestamp_seconds` | | when the database was built; -1 when it cannot be read |
| `fundament_vuln_scan_success` | `target` | 0 when the target's scan failed, a host expected up and never pulled included: then it has no counts, never zero; none for a host not expected up until its first pull |
| `fundament_vuln_inventory_timestamp_seconds` | `target`, `presence` (a host's) | a pin: when its last successful scan read it; a host: when its collector last stamped the inventory that scan read |

The rule pack `vulnerabilities` (on the `prometheus` type) alerts `VulnerabilityFixAvailable`
(warning, high or critical with a fix, for 3d), `VulnerabilityExploitedFixAvailable` (critical,
`kev="true"`, for 1d), `VulnerabilityDatabaseStale` (warning, older than 3 days) and
`VulnerabilityScanFailed` (warning, a failed scan, an inventory older than 2 days or no metrics
file, for 6h). Severity alone routes them; no `delivery` label. `fix="esm"` and `fix="none"` raise
no alert: the generated host page names the scanner's findings file, which lists them, and
`fundament_vuln_open` counts them. A host whose presence is not `always` raises no
`VulnerabilityScanFailed` for a missing or a stale inventory: it is pulled when it is up, and its
inventory's age is `fundament_vuln_inventory_timestamp_seconds` with its `presence`; a scan of
an inventory it has that fails does alert.
`SecurityUpdatesPending` stays the floor for distribution packages. Acknowledging:
[operate/accept-vulnerability.md](operate/accept-vulnerability.md).

Traps:

- A stale database reads as "nothing new": its age has its own alert, and past five days Grype
  refuses it, so the scans fail rather than read clean.
- A stale inventory reads as "nothing new" too: its time is the host's collector's stamp, so a
  pull, a host's collector or the slow tier that stopped is an inventory older than two days.
- Grype reports a Go module's finding under its GHSA id; an acknowledgement by the CVE it
  aliases holds (`include-aliases`), and KEV is read on the aliases too.
- The URLs of the Keycloak, OAuth proxy and restic pins are built as their roles build them
  (`fundament_model.vulns`); a role that changes its URL changes it there too, or the fetch fails
  and the target's scan with it.
- Not covered by any tracker: the hypervisor vendor's own packages (`pve-*`, `proxmox-kernel-*`),
  which stay visible only as pending updates.
- A host on a segment no other routes to is pulled by nobody: its scan fails until it has a path.
- A re-created host presents a new key: its pull fails until its converge has installed the
  slot key, whose half the pull trusts; a controller's first contact with it still takes
  `converge --rekey` ([converge/index.md](converge/index.md)).
- Debian's fixes that arrive by a point release, not the security archive, are `available` and
  alert after 3 days although unattended updates take only security origins.

## The appliance's firmware

Step three of the vulnerability design: the routing appliance reports its firmware status at
its play, in one line of every `fundament.network.opnsense_converge` run, `--check` included
([network.md#the-appliance](network.md#the-appliance)). There is no metric and no alert. The
firmware status, not `pkg audit`: the audit flags packages OPNsense has already patched, and
OPNsense says a hit does not mean an update is due
([docs.opnsense.org/security.html](https://docs.opnsense.org/security.html)).

Why not an alert: a metrics server would need a key of its own on the appliance, and OPNsense
offers none that only reads. The one ACL entry covering `api/core/firmware/*` is `System:
Firmware` (`page-system-firmware-manualupdate` in opnsense/core
`src/opnsense/mvc/app/models/OPNsense/Core/ACL/ACL.xml`), marked `unrestricted`: it updates,
upgrades, installs, reboots and powers off as well. The dashboard's privilege reads only a
translated sentence that is the same for a failed check and for no update. SSH with a forced
command needs an admin account on the box: a user without `page-all` gets `/usr/sbin/nologin`
(`src/etc/inc/auth.inc`, `local_user_set`) and sshd admits group `wheel` only
(`src/etc/inc/plugins.inc.d/openssh.inc`). The appliance cannot publish the status itself
without files outside its configuration. So the controller reads it, with the key the play
holds anyway.

- **The read.** `GET /api/core/firmware/status`
  ([docs.opnsense.org/development/api/core/firmware.html](https://docs.opnsense.org/development/api/core/firmware.html)),
  where the play's other calls run. A GET starts no check: it returns what the appliance's last
  check found, which its own cron job "Firmware update check" runs once a day, set by hand
  ([operate/appliance-firmware.md](operate/appliance-firmware.md)).
- **The line.** `firmware: current`, `firmware: update pending: <n> package(s): <name> <old> ->
  <new>, ...`, `firmware: upgrade to <release> pending`, each with the installed version and the
  check's time; or `firmware: unknown: <why>`. Unknown is no answer or a refused key, a check that
  failed, no check since the appliance started (the API answers `none` then too, without a
  check time), a mirror or repository not ok, a check dated in another zone than the site's
  `timezone`, or one older than `opnsense_converge_firmware_max_age` (2 days). A failed or stale
  read never reads as current.
- **Who acts.** The operator updates by hand under System, Firmware, Status; the product only
  reports. `opnsense_bootstrap_release` stays the pin of a build.

## What a site provides

A service left out leaves its role out. "Default" is what applies when the row is left unset.

### Services and files

| What | Where | What it is | Default |
|---|---|---|---|
| `node-exporter` service, `monitoring.via` | `services.yml` | which hosts are scraped, on which segments | no host exporter |
| `prometheus` service | `services.yml` | the metrics server | none |
| `alerting` service | `services.yml` | routing; needs a receiver to deliver | none |
| `dashboards` service, `publish` | `services.yml` | the dashboard server; its first publication gives the alert link; the type is `own_auth`, so a publication at a path behind the proxy (`auth: none`) needs no second gate | none, no link |
| `log-store` service | `services.yml` | the log store; adds `promtail` on the sink | none |
| `syslog` service, `transport` | `services.yml` | the sink: `plain-tcp` or `pull`; the load refuses another | required by the type |
| `log-source` service, `directory`, `include` | `services.yml` | a host whose log directory the sink mirrors | none |
| `ups` service | `services.yml` | see below | none |
| `gpu-exporter`, `topology-exporter` services | `services.yml` | the live exporters | none |
| `presence` | host or class | `always`, `on-demand` (informational when down), `ephemeral` | `always` |
| `command_callers` for `diag-agent` | `policy.yml` | who may call the agent key | account inactive, no key |
| `public/account/<name>/ssh-key.pub` | site, committed | the public half for `diag-agent`, `log-pull` and `inventory-pull` | no key line |
| `account/log-pull/ssh-key` | store | the puller's private half | generated |
| `account/inventory-pull/ssh-key` | store | the scanner's private half for the inventory pull | generated |
| `runbook` on a job, `runbook` in backup settings | `jobs.yml`, `backups.yml` | the alert's link | `runbook_base` |
| `bmc.sensors` | hardware row | the board has supply sensors, so `psu_exporter` runs | off |
| `vulnerabilities.yml` | site, committed | known vulnerabilities the site accepts, each with a reason and an until ([operate/accept-vulnerability.md](operate/accept-vulnerability.md)) | none |

### `observability.yml`

| Key | What it is | Default |
|---|---|---|
| `alerting.receivers.<name>` kind `chat`, driver `zulip`, `settings.stream`, `group` or `persons` | the chat bridge; subscribers are the persons' mail, seeded once | no chat |
| `alerting.receivers.<name>.server` | the chat server that holds the receiver's bot: a `zulip` service of the site, a host name outside it, or `none` ([model/secrets.md](model/secrets.md#a-slot-a-converge-writes)) | the site's one `zulip` service |
| kind `mail`, `persons`, `settings.from` | digest recipients and sender | no digest; sender `alerts@<base domain>` |
| kind `issues`, `settings.repo` | the issue bridge | off |
| `alerting.digest.receiver` | which mail receiver gets the digest | none |
| `alerting.digest.schedule` | accepted by the load; nothing in the model or the alert manager role reads it | none |
| `smtp-relay` provider of `site.yml` | the mail relay of the alert manager and the chat server (`{host, port, tls, user?}`, [model/operations.md](model/operations.md#the-mail-relay)); `alerting.relay` is refused | no mail |
| `alerting.runbook_base` | the base of every pack's runbook link | `doc` |
| `retention.metrics_days`, `metrics_size` | TSDB retention | 90 days, 20GB |
| `retention.logs_days` | log store | 30 days |
| `retention.archive_days` | raw archive generations | 90 |
| `dashboard_roles.admin`, `editor` | identity groups mapped to dashboard roles; on a directory site the roles that [hold](model/groups.md#what-a-role-holds) one too | everyone a viewer |
| `dashboard_roles.viewer` | accepted and checked against the identity groups; the sign-in rule reads only `admin` and `editor` | everyone a viewer |
| `diag.identities.<login>.nouns` | narrows one identity | every noun of the host |
| `packs.<id>.params` | the pack parameters below | the defaults below |

### Pack parameters

| Pack | Parameter | Default | Why that default |
|---|---|---|---|
| `node` | `disk_free_percent` | 10 | the disk alert's threshold |
| `node` | `home_mount_regex` | empty: no home rules | a site path at the source |
| `updates` | `overdue_seconds` | 2592000 | 30 days |
| `certificates` | `cert_warn_days`, `cert_critical_days` | 21, 7 | a converge-time leaf renews 30 days out, a short-lived one at two thirds: 21 left is a renewal that did not run, 7 an outage within the week |
| `smart` | `smart_selftest_max_power_on_hours` | 336 | several weekly tests, in power-on hours |
| `smart` | `smart_nvme_percentage_used_warn` | 90 | the vendor's endurance estimate; the replacement is planned before 100 |
| `psu` | `psu_redundancy_for`, `psu_multiple_feeds_for`, `psu_failure_for`, `psu_collector_failing_for` | 5m, 2m, 5m, 1h | rides out a reseat; several feeds are a circuit |
| `ups` | `ups_onbattery_for`, `ups_onbattery_critical_for` | 2m, 5m | a missed sample; past that a cut |
| `ups` | `ups_fault_flag_regex` | `ALARM\|OFF\|BYPASS\|CAL` | no protection, or the UPS says so |
| `ups` | `ups_stale_seconds`, `ups_decider_stale_seconds`, `ups_protection_exhausted_for` | 300, 600, 2m | shorter than the decider's own bound |
| `ups` | `ups_input_voltage_min`, `ups_input_voltage_max` | 207, 253 | 230 V +/- 10%: **another supply sets its own band** |
| `zfs-backup` | `zfs_dataset_quota_warn_ratio`, `zfs_scrub_max_age_seconds`, `zfs_usb_scrub_max_age_seconds` | 0.9, 3456000, 6048000 | the disk alert; 40 and 70 days |
| `zfs-backup` | `home_dataset_regex` | empty: none | a site path at the source |
| `zfs-backup` | `restore_test_max_age_seconds`, `restore_test_log_path` | 8640000, `/var/lib/fundament/restore-tests.log` | a quarter plus slack |
| `zfs-backup` | `offsite_quota_warn_ratio`, `offsite_free_warn_bytes`, `offsite_free_critical_bytes`, `offsite_forecast_days`, `offsite_quota_stale_seconds` | 0.8, 1 TiB, 300 GiB, 30, 21600 | a month of growth; one restic run |
| `directory-access` | `ipa_privileged_group_regex` | `admins` | **a site's privileged groups page instead of riding the digest** |
| `directory-access` | `ipa_drift_lookback`, `ipa_drift_window`, `ipa_drift_settle` | 1d, 6h, 30m | next digest, longest outage, a missed scrape |
| `directory-access` | `ipa_cert_warn_seconds`, `ipa_cert_critical_seconds`, `ipa_ca_cert_warn_seconds` | 30, 14, 365 days | time to schedule a rotation |
| `directory-access` | `ipa_ca_down_for`, `ipa_crl_expired_for`, `ipa_exporter_degraded_for` | 10m, 1h, 6h | a restart behind an update |
| `nfs-server` | `scratch_quota_warn_ratio` | 0.9 | the alert at nine tenths of a person's scratch quota ([storage.md](storage.md)) |
| `log-pull` | `log_pull_stale_seconds` | 10800 | two skipped hourly runs |
| `vulnerabilities` | `vuln_fix_for`, `vuln_exploited_for` | 3d, 1d | unattended updates patch within a day: three days means something holds the fix; an exploited one goes out after a day |
| `vulnerabilities` | `vuln_db_stale_seconds`, `vuln_inventory_stale_seconds`, `vuln_scan_failed_for` | 259200, 172800, 6h | three missed database updates; two missed scans, or a host's pull or collector stopped for two days; a scan that fails through a working day |

### The `ups` service and role options

| Input | Type | What it is | Default |
|---|---|---|---|
| `ups` param `snmp_host` | str | the management card's address | required |
| `ups` param `snmp_sec_name` | str | the read-only SNMPv3 account | `nut` |
| `ups` param `snmp_priv` | bool | false with `authNoPriv` | true |
| `ups` param `mains_psu` | str | the supply on mains, from the cord-pull test | empty: cannot tell, which leans to halting |
| `ups` param `halt_command` | str | the arm switch, such as `/sbin/shutdown -h +0` | empty: logs and stays up |
| slot `service/<name>/snmp-auth-password` | secret | stop gate | required |
| slot `service/<name>/snmp-priv-password` | secret | needed while `snmp_priv` is true | none |
| `nut_ups_desc`, `nut_battery_charge_low`, `nut_battery_runtime_low` | role options | the description; when `LB` asserts | `UPS`, 60, 300 |
| `diag_wheel`, `diag_wheel_sha256` | role options, str | the package release, a controller path or https URL | empty: no dispatcher on the host |
| `diag_policy` | role option, map, per host | the site's keys of the package's policy (its README, "What the site supplies") | none |
| `syslog_client_forward_mode` | role option | `all` or `security`; class `workstation` sets `security` | `all` |
| `node_exporter_extra_args` | role option, per host | such as excludes on a pool host whose guests report those paths; never `--collector.mountstats`, which the binding gives a scraped host that mounts NFS (the load refuses it) | none |
| `node_exporter_after`, `node_exporter_wants` | role options, per host | the tunnel unit a cloud VM's listener starts after | `network-online.target` |
| `pull_source_read_groups` | role option, per host, account -> groups | what a pull account joins to read its directory | none |
| `topology_exporter_iface_prefixes` | role option | managed interface name prefixes | `lan,sfp,qsfp` |
| `smart_exporter_selftest_short_schedule`, `_long_schedule` | role options | self-test timers | weekly, monthly |

### Secrets of the receivers and the dashboards

| Slot | When | Gate |
|---|---|---|
| `site/alerting/<receiver>/bot` | a chat receiver: the bot's zuliprc with `[api]`, `email`, `key`, `site` | mint where a chat service of the site [writes it](model/secrets.md#a-slot-a-converge-writes), else stop |
| `site/alerting/<receiver>/token` | an issues receiver | stop |
| `service/<dashboards service>/admin-password` | the server's admin; only its first value takes effect | generated |

Single sign-on on the dashboards needs no input beyond an `idp` service and a type declaring
`sso`: the binding finds the client and its secret slot. Without one, OIDC stays off.
