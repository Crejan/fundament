# backup

Every backup declared for the host: the pinned restic for the kit's restic entries, procession's
`preserve` from its pinned archive for entries on that engine (zfs, service or tree sources), the
repository key and password from the store, the settings of the kit's `fundament-backup`
(`fundament_model.backup_plan` renders them and the jobs), a `preserve` file per entry on that engine, one monitored job per unit, sanoid for
ZFS sources and for trees the host snapshots whole (`snapshot_root`, backed up or not), the status
collector for ZFS sources, the restore-test register, the quota probe of a ZFS
provider, the stale sweep.

Inputs: bound, see `meta/fundament.yml` (`backup_preserve_release`: `backups.yml`
`preserve_release`); `backup_writer` (per host), the restic pin, the probe's key path and
schedule.

Traps: a lock not had is exit 75, never a skip. A fresh service restores or aborts, and
bootstraps empty only on a proven-empty repository: `fundament-backup reprovision`, or
`preserve reprovision`, which the converge runs for every preserve entry. An entry of a service type with a restore point (the chat server's) is the service's own role's: it includes `tasks_from: restore_point` once its software is installed, and this role does not reprovision the entry. A scheduled run never
initialises a repository; one the kit writes for `tree` or `zfs` entries alone is made by hand.
`backup-*` units and `fundament_backup_*` metric files are this role's namespace: the sweep removes
what no entry accounts for. A repository without `known_hosts` fails: BatchMode refuses an unknown
host. Sanoid prunes a destination by name: a new rotation drive goes into the pool class's numbers.
A converge passes an established preserve repository it cannot look at, with a `WARNING:`.
One repository has one program that writes and prunes it: all its entries are preserve's, or none
(refused at load). preserve's run of a zfs entry fails, naming it, for a dataset the model does not
hold beneath a root, until the next converge.
A repository restic wrote is switched by the converge: before the kit's restic, program or settings
are touched, the kit's timers and runs of an entry that is preserve's now are stopped, its ledger
moved to `backup_kit_ledger_dir` and its units removed; a rerun finds none and ends switched.
preserve's archive is built on Debian 13: an older glibc fails the converge. restic goes from a host no entry needs it on, the kit's link and
`backup.json` where every entry is preserve's.
