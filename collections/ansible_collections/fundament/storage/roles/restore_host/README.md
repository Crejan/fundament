# restore_host

A host that proves a restic repository it does not own: the entries of `backups.yml` whose
`cold_restore` names this host. The pinned restic (the backup role's pin), the key, the password
and the pinned host keys of each such repository from the store, under `/etc/fundament/cold-restore`
beside none of the backup role's files, the settings of `fundament-backup cold-restore`
(`fundament_model.backup_plan` renders them and the jobs) and one monitored job per entry,
`cold-restore-<entry>`. Any Linux host of the site will do: not a VM, no cloud driver.

A run lists the repository with the store's secrets alone, refuses a newest snapshot older than
the entry's `stale_after`, restores one small file per chosen source (or the dump) with restic's
own hash check, and appends one line to the host's log. It proves the repository, not the
source: with nothing to compare against, `verify` on the entry's own host keeps that job.
A failed run is a failed unit and an outcome of 0 in the job's metric; one that never happens is
the job's stale alert.

Inputs: bound, see `meta/fundament.yml`.

Traps: the key is the writer's key (the provider's account is one chroot per source), so this
host could write to the repository; the program runs read verbs only. A read-only key is the
provider's side. The key and password reach this host and the entry's own host, no other. A dump
entry's `verify.list_command` runs here too: the tool it names (`pg_restore`, say) has to be on
the host. A host that runs a backup entry of any other engine than restic is refused at load: the
backup role would remove the restic and the program this role needs. Scratch is the root
filesystem: a dump comes out whole, so the room is its size. A prune on the writer's host holds
the repository; the run waits for it (`lock_wait`, by default the site's `prune_lock_wait`).
A cold restore taken off the model leaves its units behind.
