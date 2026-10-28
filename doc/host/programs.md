# Host programs of the base roles

Three entry points of `fundament-host` (`python/host/pyproject.toml`,
`[project.scripts]`), in two domain namespaces exported whole like `zfs`
and `restic` ([index.md#what-the-library-is](index.md#what-the-library-is)):
`fundament_host.updates` (`collect`, `restart`) and `fundament_host.disks`.
They use the primitives only. They reach a host with the kit's wheel
([kit.md](kit.md)) and run from `<prefix>/current/venv/bin/<entry>`; the
roles that start them: [../base/index.md#the-kit-and-its-consumers](../base/index.md#the-kit-and-its-consumers).
Arguments: each program's `--help`; behaviour and reasons: the module
docstrings.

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
| `fundament_reboot_required` | apt: the distribution's reboot flag, or a newest installed kernel that is not the running one (none on a host without kernels of its own); dnf: `needs-restarting -r` |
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
