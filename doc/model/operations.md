# Presence, maintenance, observability, vulnerabilities and jobs

*Explanation.*

What the base and observability areas read of the model. Fields:
[model/README.md#jobsyml](../../model/README.md#jobsyml),
[model/README.md#maintenanceyml](../../model/README.md#maintenanceyml),
[model/README.md#observabilityyml](../../model/README.md#observabilityyml).
Parsing is `load_ops.py`; queries `operations.py`. The collection side:
[../observability.md](../observability.md).
Decisions: [alerts-route-by-delivery-label](../adr/alerts-route-by-delivery-label.md),
[certificate-expiry-by-a-kit-collector](../adr/certificate-expiry-by-a-kit-collector.md),
[tiers-derive-from-provided-services](../adr/tiers-derive-from-provided-services.md).

## Presence

Whether a missing host is an incident. `presence(site, host)` takes the
host's own `presence`, else its declared classes', else its implied
classes', else `always`. `expected_up(site)` lists the hosts whose absence
is an incident. The product's workstation class is `on-demand`: a missing
scrape there is no incident. On a container guest `on-demand` also hands its
run state to the operator ([virt.md](virt.md)): its node never starts or
stops it after creating it, and a converge leaves it out while it is down.

## Install layout

`install_layout(site, host)` derives `encrypted` or `plain` from the kind
(machines, VMs, cloud VMs; none for the rest) and the `encrypted` flag of
the host's classes. An encrypted class also declares the host's disk
passphrase slot ([secrets.md#the-disk-passphrase](secrets.md#the-disk-passphrase)).

## Maintenance

`maintenance.yml` holds the update windows, scope, exclusions, overdue
threshold and feature-update policy. There is no reboot field: the
product reboots nothing automatically.

`reboot_tiers(site)` is the converge tiers reversed
([roles.md#tiers](roles.md#tiers)) unless the site declares `tiers`, which
then replace the derivation. Derived tiers hold converged hosts only
([hosts.md#the-states](hosts.md#the-states)), grouped by
`tier_of`, hubs and clients first and the appliance last: what everything
else needs goes down last and comes back first. The hypervisor tier never
reboots by the product (`operations.hypervisor`: a host that carries guests
or has a class that may); a parked host has no tier.

`tiers` stays the override for a host the derivation cannot place. A
declared tier naming a hypervisor is refused: the hypervisor tier is
never automatic. Declared tiers otherwise override rather
than being refused where the model could derive: "declare only where the
model cannot derive" is a rule no loader check can run.

## Observability

Two halves, the catalogue's and the site's; the hub roles render both and name no domain
([../observability.md#the-hub-mechanism](../observability.md#the-hub-mechanism)):

- **Contributions** come from the entries that own a mechanism: the
  catalogue block `observability` on a type or class (collectors, rule
  packs with parameters, dashboards, diag verbs, units, probes). Only
  active blocks count. `observability_contributions(site)` merges them,
  each rule pack with the entries that ship it and its bound parameters;
  `diag_nouns(site)` lists the active blocks' verbs, what the dispatcher
  on this site can run, and `diag_nouns(site, host)` the verbs of the
  blocks that apply to the host (the profile table's `diag` predicate,
  [roles.md#predicates](roles.md#predicates)). Neither is the vocabulary a
  diag identity is checked against (below).
- **Site configuration** is `observability.yml`: alert receivers, digest,
  relay, runbook base, retention, dashboard roles, diag identities, and the
  rule packs' parameters. A pack's parameters are bound against its typed
  declaration ([catalogue.md#typed-parameters](catalogue.md#typed-parameters));
  a pack must be shipped by an active entry, and a pack with a required
  parameter must be listed.

A diag identity is `<login> -> {nouns}`. The login, in the login grammar
([people.md#logins](people.md#logins)), names a person of the site or
`entities.DIAG_AGENT`, the product's command account the dispatcher's
agent runs as ([people.md#command-accounts](people.md#command-accounts)),
while that account is active: until `policy.yml` `command_callers` names
its callers no host carries it, so the identity names nothing and is
refused, the message pointing at `command_callers`. Anything else (`root`, a group, a system account, nobody at all) is
refused, since an identity is a caller the dispatcher narrows. Every noun
comes from the one vocabulary `check_ops` uses: the `verbs` of every
catalogue entry's `observability` block, active or not, plus the core
nouns `entities.DIAG_CORE_NOUNS` that no entry owns. An identity narrowed
to a noun outside it, or a row that is no such mapping, is refused. Every
entry's verbs count, so an identity may name a noun before the site binds
the type that brings it; `diag_nouns(site)` is the narrower, active list.

`monitored_units(site, host)` is the units of the services the host
provides, of its jobs and of its types' and classes' blocks. Scrape
targets carry `instance` (the host name), `placement` (a guest's parent)
and `classes` (the host's classes with implication followed, sorted: the
inventory's `fundament_classes`,
[inventory.md#the-projection](inventory.md#the-projection); one `class`
label cannot hold several). The scraper is the provider of the product type
`prometheus`, and its flows derive ([policy.md#implicit-flows](policy.md#implicit-flows)).
Which hosts a host's change must refresh, the scraper among them:
[inventory.md#hubs](inventory.md#hubs).

## Alert routing

- **Receivers.** `observability.yml` `alerting.receivers`, each of kind `chat` (a bridge,
  driver `zulip`), `mail` (persons' addresses) or `issues` (an issue bridge); the site sets
  them, `alerting.digest.receiver` names the mail receiver of the digest, `alerting.relay`
  the mail relay. A site without a receiver of a kind gets no route to it.
- **The `delivery` label.** A rule pack sets it on the alerts that leave the default route:
  `immediate` posts to chat at critical timing, `announce` at the root's timing, `person`
  mails the person in the alert's `user` label and never reaches chat. The product packs
  `node`, `backup` and `ups` set it; a site sets no label.
- **Severity** routes the rest: `watchdog` to chat on its own timing; the digest severities
  (`alertmanager_digest_severities`, by default `warning`, `info`, `notice`) to chat at
  digest timing; `critical` and anything unclassified to chat, and also
  to the issue bridge where one exists. Every alert but the watchdog and `person` ones also
  goes to the mail digest where the digest has recipients. No route names an alert.
- The template: `fundament.observability.alertmanager`
  ([../observability.md#the-hub-mechanism](../observability.md#the-hub-mechanism)).

## Vulnerabilities

The scanner beside the metrics server (`fundament.observability.vuln_scan`, the profile row
predicate `metrics_server`) is bound from three parts; the role and the metrics:
[../observability.md#vuln_scan](../observability.md#vuln_scan).

- **The active pins** (`vulns.active_pins`): for every role of `vulns.PINS` some host runs, the
  pin its resolved params give on that host: `<role>_release` of `prometheus`, `alertmanager`,
  `node_exporter` and `nvidia_gpu_exporter`, `host_kit_uv_version` with
  `host_kit_uv_sha256` (the amd64 triple) and `host_kit_uv_upstream` or its mirror,
  `keycloak_version` with `keycloak_sha256`, `docs_portal_oauth2_version` with its digest,
  `backup_restic_version` with its amd64 digest. Distinct pins of one artifact are two targets.
  A pin that is no https `.tar.gz`, `.bz2` or `.deb` with a 64-digit digest refuses the
  scanner's targets, a finding on the metrics server's host.
- **The hosts** (`vulns.inventory_hosts`): every unparked host that carries the command account
  `inventory-pull` of class `managed` ([people.md](people.md#command-accounts)), so every
  managed host with an `ssh` endpoint, and none at a site without a `prometheus` provider: an
  account `from: {type}` whose type nobody provides is inactive (`people.command_blocks`); of
  those, the hosts a scanner has a path to (`vulns.pull_path`). The path is the host's address
  on a segment the scanner holds, else one it reaches through routes or its gateway host's
  masquerade (the FQDN where that names it, else the address). Through routes, from a segment
  an appliance gateways or through a masquerade whose host's default route is on one, it
  reaches every segment an appliance gateways, what lies behind a WireGuard peer of an
  appliance (a segment, or one address of an entry `{host, segment}`), and the tunnel an
  appliance dials. Else for a guest its parent's
  hop, the parent pulled itself; a host without one is a finding
  (`vulns.unpulled_findings`). The scanner gets each with what it dials, the hop where there is
  one, its presence and the account's private key; such a host runs `package_inventory`
  (predicate `inventory_source`) and serves the inventory through `pull_source` (predicate
  `pull_source`, which also serves `log-pull` on a log-source) with `from=` what the pull
  arrives as (`vulns.pull_arrivals`), and a parent `permitopen` for each guest pulled through it.
  The account derives one caller flow per scanner and host on the path's segment, from the
  parent's address there through a hop. A host named as an active pin refuses the hosts.
- **The acknowledgements** (`vulns.acknowledgement_rows`): each entry of `vulnerabilities.yml`
  ([../../model/README.md#vulnerabilitiesyml](../../model/README.md#vulnerabilitiesyml)) with
  its reason on one line and its `until`, and per host with a `kernel_hold` one rule on that
  host for the fixable findings of its kernel packages (`linux-image-*`, `linux-headers-*`,
  `linux-modules-*`, `proxmox-kernel-*`), without an end: it lasts as long as the model holds
  the kernel. Grype takes the package name as a regex anchored at both ends, so the row matches
  the binary packages of the host's own target; `linux-tools-*` and the meta packages are not
  among them.

`vulns.findings_files(site, host)` names the scanner's list of a host's findings
(`vuln_scan_findings_dir/<host>.tsv` on the scanner); the generated host page shows it, since
the controller holds no findings.

The load reads no clock. An entry past its `until` is the scanner's to drop on every run, and
`fundament check` prints it as `finding: vulnerabilities.yml: <id> for <targets> expired on
<until>` (`vulns.expired_lines`); `fundament doc` lists the entries that hold on the findings
page. The load refuses an entry without `reason` or `until`, an `until` before its `since`, an id
that is no advisory id, and a target that is neither a host of the site nor an artifact of
`vulns.PINS`.

## Jobs

A job is a host's scheduled command (`jobs.yml`). Each schedule becomes one
unit `<job>[-<mode>]`, so two schedules need a mode each. The job's units
join `monitored_units`. Each `dns-zone` service adds its sync job,
`dns-zone-<service>`, on its host, and the approval broker of a site with a directory
its [directory sync](approvals.md#on-a-site-with-a-directory), `approval-directory`; a
declared job of either name does not load.
