# backup

Every backup declared for the host: the pinned restic, the repository key and password from the
store, the settings of the kit's `fundament-backup` (`fundament_model.backup_plan` renders them
and the jobs), a `preserve` file per entry on that engine, one monitored job per unit, sanoid and
the status collector for ZFS sources, the restore-test register, the quota probe of a ZFS
provider, the stale sweep.

Inputs: bound, see `meta/fundament.yml`; `backup_writer` (per host), the restic pin, the probe's
key path and schedule.

Traps: a lock not had is exit 75, never a skip. A fresh service restores or aborts, and
bootstraps empty only on a proven-empty repository: `fundament-backup reprovision`. A scheduled
run never initialises a repository. `backup-*` units and `fundament_backup_*` metric files are
this role's namespace: the sweep removes what no entry accounts for. A repository without
`known_hosts` fails: BatchMode refuses an unknown host. Sanoid prunes a destination by name: a
new rotation drive goes into the pool class's numbers. An entry on `engine: preserve` gets no
preserve installed and no reprovision yet (`doc/storage.md#preserve`).
