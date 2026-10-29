# Host programs

The programs of `fundament-host` (`python/host/pyproject.toml`,
`[project.scripts]` for the entry points), in domain namespaces exported
whole like `zfs` and `restic`
([index.md#what-the-library-is](index.md#what-the-library-is)): the base
roles' `fundament_host.updates` (`collect`, `restart`) and
`fundament_host.disks`, and the identity client's
`fundament_host.identity` ([The identity domain](#the-identity-domain)).
They use the primitives only. They reach a host with the kit's wheel
([kit.md](kit.md)); a unit program runs from
`<prefix>/current/venv/bin/<entry>`, an entered one as
`<prefix>/current/venv/bin/python -I -m <module>`
([index.md#how-a-program-uses-the-library](index.md#how-a-program-uses-the-library)).
The roles that start them:
[../base/index.md#the-kit-and-its-consumers](../base/index.md#the-kit-and-its-consumers),
[../identity/index.md](../identity/index.md). Arguments: each program's
`--help`; behaviour and reasons: the module docstrings.
## fundament-updates-collect

The pending-update collector, one program for both families
(`fundament_host.updates.collect`). The family is `--family apt|dnf` or
detected from the package tools (`collect.FAMILY_MARKS`); both or neither
is exit 2 naming them. It writes four gauges atomically to `--out`, mode
0644:

| Metric | Meaning |
|---|---|
| `fundament_updates_pending` | upgradable packages |
| `fundament_security_updates_pending` | of those, from a security origin |
| `fundament_reboot_required` | apt: the distribution's reboot flag, or a newest installed kernel that is not the running one ([below](#the-newest-kernel)); dnf: `needs-restarting -r` |
| `fundament_last_package_transaction_timestamp` | the last package transaction |

Rules:

- **Cache-only and lock-free.** It runs on the collector schedule beside
  the updater, so it never takes the package lock or refreshes metadata.
- **`-1` is undetermined**, never `0`: a parse miss, an exit other than
  the tool's documented ones (dnf 0 and 100) and a missing source all
  read as `-1` (`collect.UNKNOWN`), so a broken read never reads as "no
  updates".
- **Security by origin field only.** An apt `Inst` line counts as security
  when its origin field names a security archive, never because a package
  name contains the word.

### The newest kernel

`collect.newer_kernel` lists the kernels under `/boot` (`vmlinuz-*`): none
means none newer, so a host without kernels of its own (a container)
reads `0` (updates trap 21). The listed versions are ordered by
`linux-version sort` from `linux-base`, which every Debian and Ubuntu
kernel package depends on, and the last is compared with the running
release. When the tool is missing or its answer is not the listed set,
the gauge is `-1` and stderr names `linux-base`. `needrestart` is not
asked: base does not guarantee it on every family.

The last line is `wrote|unchanged pending=<n> security=<n> reboot=<n>`.
No unit runs it yet: it is the `managed` class's collector contribution
for the slow tier, which observability schedules
([../model/operations.md#observability](../model/operations.md#observability));
until then the operator runs it by hand.

## fundament-restart-pass

Restarts what still runs on replaced binaries after an unattended
transaction (`fundament_host.updates.restart`). Settings are one JSON
file (`--settings`, the schema `restart.SCHEMA`, read through
`load_settings`): `source`, `exclude`, `stack`, `stack_command`,
`stack_timeout_sec`, `unit_timeout_sec`. The role renders it
([../base/unattended_updates.md](../base/unattended_updates.md)).

1. Ask the source: `needs-restarting -s` on dnf, needrestart's batch mode
   on apt (`NEEDRESTART-SVC:` lines). Its exit code alone is no signal; a
   source that answered nothing parseable and failed is exit 1.
2. Skip a unit matching `restart.EXCLUDE_FLOOR` or `exclude` (fnmatch)
   and a unit that is not active: a restart would start it.
3. Restart the units matching `stack` as one, through `stack_command` (an
   argv whose first word is absolute, required when `stack` is set),
   bounded by `stack_timeout_sec`; every other unit singly with
   `systemctl restart`, bounded by `unit_timeout_sec`.
4. Exit 1 when any restart failed: the unit's failure is the alert.

Why it exists: a security erratum can break a running service without
stopping it. Why the floor: restarting dbus, systemd's own units, auditd
or the updater takes the host or the run with it, so the program never
does, whatever the settings say; `exclude` only adds. The role writes the
same floor into the settings
([../base/unattended_updates.md#what-the-binding-emits](../base/unattended_updates.md#what-the-binding-emits)).

## fundament-disk-unseal

The unseal check of LUKS tpm2 slots (`fundament_host.disks`), arguments
`--report PATH [--metric PATH] --pcr-bank B --pcr-ids I`. For every
`crypto_LUKS` device (`blkid`) and, on a host with a TPM, every clevis
tpm2 slot: `clevis luks pass` decrypts the slot's key into the process,
and `cryptsetup open --test-passphrase --key-file=-` proves from that
buffer that the key opens the slot, without a mapping. A zero exit of
`pass` alone proves nothing.

The key never leaves the process: it reaches `cryptsetup` on stdin only
and is never printed, logged, written or returned. That is why this is a
program and not a task: `clevis luks pass` prints a disk key to stdout,
which as an Ansible task would travel to the controller and sit in a
registered result, `no_log` or not (decision 51, D7). It takes no
passphrase: probing and binding with the passphrase are the role's tasks
([../base/disk_encryption.md](../base/disk_encryption.md)).

Outputs, both written atomically, mode 0644:

- the report: `{devices: [{device, uuid, root, slots: [{slot, state}],
  state}], tpm, pcrs}`; a slot is `unsealing` or `stale`, `pcrs` the
  current values of the pin's bank and PCRs;
- the gauge, `fundament_disk_unseal_state{device,state}` one-hot per
  device over `disks.STATES` (`unsealing`, `stale`, `unbound`, `no_tpm`),
  `device` the LUKS UUID (the path where none reads), plus
  `fundament_disk_unseal_checked_timestamp_seconds`, unlabelled. The
  timestamp lets a rule tell a stale reading from a stale binding: the
  gauge is written at converge only. A host with no LUKS device declares
  the state family without a sample.

A slot list that fails is not "no slot": clevis exits non-zero both
without a binding and on a failure, so only a LUKS2 header with no clevis
token (`cryptsetup luksDump --dump-json-metadata`) reads as unbound.
Anything else (a failure, a LUKS1 header) is a failure: the report holds
`{error}` and the program exits 1, and the role stops naming the device.
Read as "no slot", it would bind one more keyslot on every converge.

stdout is one line of `<device>=<state>` pairs, or `no-luks`. `--pcr-bank`
and `--pcr-ids` out of grammar are exit 2; a failing `blkid` or slot list
exit 1.

## The identity domain

`fundament_host.identity`, the identity client's programs: the login
gate, the ticket sync with its user step, and the session hook, over two
pure libraries, `ccache` (the FILE ccache v4 reader) and `tickets` (the
names of a ccache, one read, the decisions over two tickets). No module
imports TLS or HTTP: the gate and the hook run inside sshd's PAM stack. A
test per entered program runs it under `-I` against a planted path.

| Module | Started as | By |
|---|---|---|
| `gate` | entered, root, under `pam_exec` | `/etc/pam.d/sshd` ([../identity/login_gate.md](../identity/login_gate.md)) |
| `sync` | entry point `fundament-krb-sync`, root | `fundament-krb-sync.service` ([../identity/ticket_sync.md](../identity/ticket_sync.md)) |
| `step` | entered, as the user, through `setpriv` | the sync's root pass |
| `kick` | entered, root, under `pam_exec` | `/etc/pam.d/common-session`, through the ticket sync's `pam-auth-update` profile |

Settings live at fixed paths under `/etc/fundament/`, never in the
environment, which an entered program takes nothing from (decision 1):
`login-gate.json` (`gate.SCHEMA`) and `krb-sync.json` (`tickets.SCHEMA`,
shared by the sync, the step and the hook). Each default is harmless: a
missing gate file declines everything; a missing sync file renews, shares
and sweeps nothing.

Why read the ccache: `klist` prints the start time, which a renewal
moves, and the renew-until time, never `authtime`, the time of the login
behind a ticket, which renewal leaves alone and which decides which of two
tickets is the fresher login. The reader is the product's own, a recorded exception to decision 60:
no Linux wheel of the MIT bindings exists for the kit, and no tool prints
`authtime`
([../decisions/2026-10-29-established-tools.md#decisions](../decisions/2026-10-29-established-tools.md#decisions)).
It refuses a link, a foreign owner,
an oversized file and anything but version 4, and, read for a given
uid, a file another uid owns or that is group- or world-writable: `/tmp`
is world-writable, and a cache someone else planted at a predictable
name is no ticket of the user's. One open that follows no link, checked
on the descriptor; the caller parses and copies the same bytes.

### The login gate

`PAM_USER` must be a `LOGIN`, else decline. The gate reads the user's
canonical ccache itself (the path the client's `10-ccache-path` names)
through the owned-file read above: no child, no `klist`, no stamp
parsing. A cache the user does not own or another user may write
declines, and costs a password prompt. So does a cache whose content the
share record holds, every cache of the uid while the record has its
pending line, and every cache of the uid while the record cannot be
trusted ([The share record](#the-share-record)).

The login time of the realm's ticket is the earlier of its `authtime` and,
for a renewable ticket, `renew_till - renewable_lifetime` (the model's
window): a KDC that grants a longer renewable life than the model's never
makes an old authentication look recent. Exit 0 only for a login time
younger than `max_authtime_age`; a stamp in the future, any error and a
missing or broken settings file decline. `pam_exec` discards stderr, so
what goes wrong is logged to syslog under `gate.IDENT`.

### The ticket sync

One tick per timer fire, the root pass (`sync`):

0. A `krb5cc_<uid>` name (canonical or delegated) in sticky `ccache_dir`
   that the uid does not own, of any type (a FIFO or a link blocks the
   name as well as a file), is unlinked by root and logged: SSSD writes
   the canonical name as the user, who can neither replace nor remove
   another owner's file in sticky `/tmp`. The owner is read again just
   before the unlink, so a name the uid took over meanwhile stays. A name
   that will not go (a directory) is logged, at most hourly.
1. For every uid at or above `min_uid` owning a ccache in `ccache_dir`
   (the canonical `krb5cc_<uid>` and sshd's delegated
   `krb5cc_<uid>_<ten characters>`, no other name: a name a user chose is
   theirs), renew each ticket of the user's own principal in place
   (`kinit -R` as the user) once less than `renew_before` of its life is
   left; at most `sync.MAX_RENEW_PER_UID` paths per uid and tick, the
   canonical first. Each costs a read and up to `sync.KINIT_TIMEOUT`, and
   one user's many delegated ccaches must not push the tick past its
   start timeout for every user after; the rest is logged, at most
   hourly, and the user step copies the freshest ticket into them.
2. Run the user step once per uid, as that user, with `--share` when
   sharing is on. The first step that times out is taken as the home
   server hanging, and the rest of the tick runs without `--share`. While
   sharing is configured, every step runs inside the share record, the
   steps after a hang included
   ([The share record](#the-share-record)).
3. Sweep: a delegated ccache no live process names in `KRB5CCNAME` (read
   in a bounded child), older than `tickets.SWEEP_MIN_AGE` and expired, and
   the sync's own stale temporary files.

Every child runs through `process.run`: a child stuck on a hung NFS home
is killed, reaped for a bounded grace and abandoned (host-core entry 14),
which is why the sync runs on the kit. A child run as the user (`kinit
-R`, the user step) keeps at most `sync.USER_OUTPUT_LIMIT` bytes of each
stream (`run(limit=)`; the rest is read and dropped), so output the user
steers costs root no memory. The root pass never reads, writes
or stats anything under a home: root is squashed there and every name in
it is the user's. Logging is one line per state change; an unchanged
failure repeats at most hourly, its markers under
`/run/fundament/krb-sync`.

The user step (`step`), with `PATH`, `LC_ALL=C` and `HOME=/`: picks the
freshest ticket of the user's principal among the local ccaches and writes
it into the canonical ccache and into every local ccache holding an older
one; with `--share`, again with the shared copy
`.fundament-krb-sync/tgt` in the passwd home taking part, publishing the
winner there when it is fresher. Local first, so a hung home cannot keep
two local ccaches apart. The rules (`tickets`): freshest is the highest
`(authtime, renew_till, endtime)`; a write replaces a live ticket only
with one that ranks higher, renews at least as far and lives past the
next tick plus `margin`, and never crosses principals. Every write copies
the whole file (authtime and renew window travel unchanged), create
exclusive under a temporary name in the destination's directory, then a
rename, so every `KRB5CCNAME` naming the path stays valid. Its stderr is
read by root: one line `<tag>: <reason>` with an allow-listed tag.

The shared copy is used only in a home directory on NFS
(`step.home_refusal`): a local home is shared with no other host. The
step stats the home first, which triggers an automount, then asks
`findmnt -n -o FSTYPE -T <home>` through `process.run` with a deadline
(`step.FINDMNT_SEC`; resolving the path blocks on a hung server).
`findmnt` answers the topmost of stacked mounts, so a triggered automount
reads as `nfs4`, not `autofs`; no answer, or more than one word, is an
unknown filesystem and refused.

### The share record

Whoever can write the home as the user (the file server's root, a
restore, a writer on the path) can choose the bytes of the shared copy
`.fundament-krb-sync/tgt`, and a user step with `--share` copies a
fresher copy into `/tmp/krb5cc_<uid>`. The login gate must never take
such a ticket for the user's own authentication, so the root pass
records what the steps wrote, and the gate refuses it.

- **Where**: one file per uid under `tickets.SHARE_RECORD_DIR`, in the
  unit's state directory `/var/lib/fundament/krb-sync` (root, 0700; each
  record 0600, replaced whole). State, not the runtime directory: `/tmp`
  may outlive a reboot, and its copies with it, so the record must too.
- **What**: a `pending` line while a step runs, and the sha256 of each
  canonical ccache content a step wrote (`tickets.read_record`,
  `tickets.write_record`). Only the canonical is tracked: it is the one
  cache the gate reads, and every write into it is a step's, a renewal's
  or the user's own login's.
- **A step**: the pending line goes down, the step runs, and the digest
  of the canonical it left, when the step changed it, joins the record;
  a digest stays only while it is the current canonical's. A record that
  cannot be written means the step does not run: an unrecorded copy is
  the one thing the gate must never see.
- **A leftover pending line** (a pass that died during a step): the
  canonical's provenance is unknown, so the next pass records its current
  digest as share-sourced, logged, before it clears the line.
- **A renewal** of a recorded canonical carries the record to the
  renewed bytes: renewal keeps `authtime`, so the ticket is still the
  share's.
- **Pruning**: a readable record is removed only when no `krb5cc_<uid>`
  of any type exists; never because a name did not resolve this tick.
  Otherwise a record shrinks only at a step, once a login replaced the
  recorded canonical.
- **Trust**: a record that is a link, not root's, readable by another,
  larger than `tickets.MAX_RECORD` or malformed is kept untouched and
  logged hourly (`KRB-SYNC-RECORD-UNREADABLE`); the gate refuses every
  cache of the uid and the user step does not run until an operator has
  checked and removed it.

Fail closed: a password login that lands while a share step runs is
recorded as share-sourced too, which costs that login's next SSH login a
password prompt.

### The session hook

`kick` starts the sync at a login instead of at its next tick: a password
login mints a ticket into the canonical ccache, an `ssh -K` hop drops a
delegated one, and either would wait up to an interval before it is
renewed, copied and published. It skips the sessions that bring no ticket
of their own (`kick.SKIPPED_SERVICES`: cron, su, sudo, runuser, systemd's
user manager), a uid below `min_uid` and a uid with no ccache by name
(canonical or delegated; nothing in `/tmp` is opened). It leaves a flag
for a tick already running, which then runs once more (systemd merges the
start into the running job; the reruns are bounded), and runs `systemctl
start --no-block` with a pinned environment (`PATH`, `LC_ALL`; nothing of
the session `pam_exec` hands it), so the sync runs off the login path. It exits 0
always: a bug here must never refuse or delay a login.
