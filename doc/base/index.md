# The base profile

What every `managed` host gets: the product profile `base` in
`python/model/src/fundament_model/catalogue/profiles.yml`, seven roles of
`fundament.linux` beside the host kit ([../host/kit.md](../host/kit.md)).
The rows, their phases, predicates, bindings and `after` reasons live in
that file and nowhere else; the mechanism of rows, predicates and bindings
is [../model/roles.md#the-profile-table](../model/roles.md#the-profile-table).

| Role | Page | Runs where |
|---|---|---|
| `fundament.linux.base` | [base.md](base.md) | every managed host, first |
| `fundament.linux.host_kit` | [../host/kit.md](../host/kit.md) | every managed host |
| `fundament.linux.admin_keys` | [admin_keys.md](admin_keys.md) | every managed host |
| `fundament.linux.unattended_updates` | [unattended_updates.md](unattended_updates.md) | every managed host |
| `fundament.linux.fail2ban` | [fail2ban.md](fail2ban.md) | predicate `ssh_beyond_segment` |
| `fundament.linux.auditd` | [auditd.md](auditd.md) | predicate `kernel_audit` |
| `fundament.linux.disk_encryption` | [disk_encryption.md](disk_encryption.md) | predicate `encrypted_layout` |
| `fundament.linux.ca_trust` | [../identity/ca_trust.md](../identity/ca_trust.md) | predicate `realm_ca_consumer`, phase `identity` |

Every role runs in its host's tier play under the runner's include loop
([../converge/index.md#convergeyml](../converge/index.md#convergeyml));
none is a hub role. Phase 0's gate mints a host's `disk-passphrase` slot,
when the slot's gate generates, before any host task.

## Order and why

- `base` is the first row: everything after it may need the package tools,
  the host's name and the time.
- `admin_keys` runs in `access`, before anything that could lock the
  operator out of a half-converged host.
- `fail2ban` runs in `harden`: a jail installed before the management path
  is final can ban the operator.
- `disk_encryption` is the last row, in `harden`: a failed passphrase
  probe stops a host that is otherwise converged, and its one initramfs
  rebuild follows every earlier kernel or hook change.
- `unattended_updates`, `fail2ban` and `auditd` are free among
  themselves.

A container gets `base`, `admin_keys`, `unattended_updates` and, where its
sshd is reached from beyond its segments, `fail2ban`; no `auditd` (by
kind), no console or GRUB (`base_machine`), no disk encryption (no install
layout).

## Bindings and what a role still owns

Six rows name a binding (`bind_base`, `bind_admin_keys`, `bind_fail2ban`,
`bind_unattended_updates`, `bind_disk_encryption`, `bind_ca_trust`); each role's page lists
what its binding emits. Every option a binding emits is `bound` in the
role's `meta/fundament.yml`: no class, hardware row or host can set it
([../model/roles.md#bound-options](../model/roles.md#bound-options)).
Options that are site choices without a model entity (the journal cap,
extra packages, the audit lock, the update switch, the restart stack) are
plain options with a mechanism default, set by class values. Product
constants (package lists, purge list, origins, kernel meta packages, the
PCR pin, `makestep`) are role vars, not inputs: role vars outrank host
vars, so no site value replaces them.

The product's own class values: `hypervisor` sets `base_journal_cap`,
`base_set_hostname: false` and `base_hosts_loopback: false`
([base.md#name-and-hosts-line](base.md#name-and-hosts-line)). The
`managed` class contributes the updates collector (slow tier) and the
rule ids `updates` and `disk-unseal`
(`catalogue/classes.yml`); the rule packs are observability's.

Every role guards its own inputs at start, asserting the same grammar the
model checks, for a caller that does not go through the model; each
page's order starts there. No role reads `fundament_*`, the model or
another host's variables, and none adds a role-surface exception.

### Refusals

Three bindings refuse an input rather than render a wrong one
([../model/roles.md#bindings](../model/roles.md#bindings)); the site
loads, the line is a finding, and the runner refuses the host as a target
([../model/inventory.md#refused-inputs](../model/inventory.md#refused-inputs)):

- `admin_keys_automation_key`, when the site holds no automation key public
  half ([../model/index.md#the-automation-keys-public-half](../model/index.md#the-automation-keys-public-half)):
  a converge never writes root's key file without the key it logs in
  with.
- `base_hosts_address`, on a host whose class keeps no loopback line and
  that holds no attachment the rule names
  ([base.md#name-and-hosts-line](base.md#name-and-hosts-line)): never a
  fallback to `127.0.1.1`.
- `ca_trust_certificates`, when the site holds no realm CA file
  ([../identity/ca_trust.md](../identity/ca_trust.md)).

## The kit and its consumers

`unattended_updates` and `disk_encryption` install units that run kit
programs ([../host/programs.md](../host/programs.md)). Their rows carry
`after: [fundament.linux.host_kit]` with the reason; no role has a meta
dependency on the kit
([../host/kit.md#for-a-consumer-role](../host/kit.md#for-a-consumer-role)).
Both bind the kit's prefix from the host's resolved `host_kit_prefix`,
and `disk_encryption` also `host_kit_textfile_dir`: one home for each
path. No task starts a kit entry point directly (that would be a
templated argv program); the roles start units whose `ExecStart=` is
rendered from the bound prefix.

## What a site provides

- The automation key's public half, `public/site/automation-key.pub`,
  committed: `fundament secret init site/automation-key` on a fresh site,
  or the import of the key the hosts already trust (below), writes it.
  Without it every target is refused.
- `site.yml`: `timezone` and `locale` (loader defaults otherwise),
  `mirrors` per OS family. A Debian-family mirror may be http or https; a
  RedHat-family mirror fails the host in this release
  ([base.md#mirror-and-sources](base.md#mirror-and-sources)). With a
  mirror: class values for `base_apt_components_*` and
  `base_apt_pockets_*` where the distribution's defaults are too wide (a
  pocket the host already used stays,
  [base.md#mirror-and-sources](base.md#mirror-and-sources)), and any
  foreign archive moved out of the distribution's vendor deb822 file into
  its own file, else the role stops naming the file and URI.
- An `ntp` service the hosts reach, with `upstream` on its providers;
  without one, the distribution's time sources stay.
- `maintenance.yml` windows (`refresh`, `install`, `jitter`; `apply` is
  checked and read by the later reboot actions); the role defaults apply
  where the site has none.
- `kernel_hold` on a host whose board needs it (apt family only).
- The `admin-sources` group in `policy.yml`: never banned by the jail.
  The controller's reach counts as beyond the segment, so most hosts get
  the jail; include the controller's source in `admin-sources` to keep it
  off the ban list.
- Persons with `root` and their keys: root's break-glass keys.
- Hardware rows: `consoles` for a machine's serial consoles, `tpm` where
  the board has one enabled.
- A class with `encrypted`, with its `disk-passphrase` slot
  ([../model/secrets.md#the-disk-passphrase](../model/secrets.md#the-disk-passphrase));
  `shared_slots` to point every host at one fleet value.
- On a class whose value `base_hosts_loopback` is false (the product sets
  it on `hypervisor`): each host's attachment on its cluster's link
  segment, or, outside a cluster, an attachment on a zoned segment.
- Class values where the defaults do not fit: `base_journal_cap`,
  `base_packages_extra`, `auditd_immutable`, `unattended_updates_enabled`,
  `unattended_updates_stack_patterns` with
  `unattended_updates_stack_command`.
- On the RedHat family, EPEL enabled before `fail2ban` runs.
- `unattended_updates_origins` as a class value on a Debian-family distribution
  outside the role's table
  ([unattended_updates.md#security-origins](unattended_updates.md#security-origins)).

### Hosts the site already manages

The secrets these roles use already exist on such hosts: the key root
trusts and the passphrase the disks open with. Import both before the
first converge; the gate generates only for a missing slot, and a
generated value opens nothing on an existing host (decision record entry
C2). The import is the migration path; there is no other product
mechanism:

```
fundament secret put site/automation-key --from-file KEYFILE
fundament secret put site/disk-passphrase --from-file PASSFILE
```

`site/disk-passphrase` is the ref a `shared_slots` entry points at; a
per-host value goes to the host's own ref `host/<host>/disk-passphrase`.
The key's import writes `public/site/automation-key.pub` and names it
([../secret-store/index.md#public-halves](../secret-store/index.md#public-halves));
commit it to the site before the converge. The key must be an
unencrypted OpenSSH private key; a passphrase-protected one is refused.

A wrong imported passphrase stops `disk_encryption` at its probe and
changes nothing.

## What the operator still verifies

No play of these roles has run against a host: the agent sandbox refuses
the local port `ansible-playbook` binds. The live run, in order, from a
clean `main` checkout of the site:

```
fundament secret check
fundament secret put site/automation-key --from-file KEYFILE
fundament secret put site/disk-passphrase --from-file PASSFILE
```

Commit the public file the first `put` names to the site, then, from the
clean `main` checkout:

```
fundament converge SITE_DIR --limit HOST
fundament converge SITE_DIR --limit HOST
fundament converge SITE_DIR --limit HOST --check
```

First a plain-layout VM. Shows:

- phase 0 and the gate pass; the recap changes on run one and is
  `changed=0` on run two; `--check` reports no change;
- the runner still logs in after `admin_keys` wrote root's key file;
- `hostname -f` is the FQDN; `chronyc sources` lists the model's servers;
- `sshd -T` names `admin_keys_source` as the key source (the role
  checks this itself; confirm it on a host, Ubuntu's socket-activated ssh
  included);
- `fail2ban-client status sshd` is up; `auditctl -s` shows enabled 1;
- `systemctl list-timers` shows the site's windows;
- the collector run by hand writes four gauges;
- no reboot happened.

Then an encrypted machine with a console at hand: the slot is bound, the
unseal gauge reads `unsealing`, a reboot by the operator boots unattended.
Then `disk_encryption_force: true` on that host for one run: a new slot
bound, the old unbound, the PCR values reported, an unattended boot again;
then remove the value.

Then, on a hypervisor node of a cluster: the hosts line maps the FQDN and
the short name to the node's cluster link address, and the cluster stack
resolves its own name: no other line of `/etc/hosts` names the node
(`getent hosts` on the FQDN answers the link address).

Live-only behaviour no test reaches: Ubuntu's socket-activated ssh under a
reload; fail2ban's nftables action inside an unprivileged container (if it
lacks the netlink rights, the container case needs an off switch no
option offers yet); the RHEL chrony `confdir` line; dnf5's
`automatic.conf` path; `fundament.linux.apt_sources` on a real Debian,
Ubuntu and Proxmox node's sources and `apt update` reading the converted
result (a node's own vendor repositories stay in their files), with the
release's own python3-apt `SourceEntry` (the one-line tests skip on a
controller without python3-apt) and python3-debian round-trip parser
(checked off-host on the floor version only);
`sshd -T` with a probe login that does not exist; clevis exit codes on a
LUKS1 header. Locales other than `C.UTF-8` are written, not generated. The record's Open list:
[../decisions/2026-10-28-base-roles.md#open](../decisions/2026-10-28-base-roles.md#open).
