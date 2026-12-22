---
id: a-fresh-service-is-restored-at-its-roles-restore-point-after-its-software-is-installed
title: A fresh service is restored at its role's restore point, after its software is installed and before it makes any state of its own
date: 2026-12-22
status: accepted
---

# A fresh service is restored at its role's restore point, after its software is installed and before it makes any state of its own

Accepted by the operator on 2026-12-22.

## Context

`doc/storage.md` said that `reprovision` "restores a fresh service, or aborts", and the profile
table ran it in the backup role, in phase storage, before the service phase: "backup stays before
them so that a fresh service restores first". That holds for a service whose load needs nothing of
its own installed. It holds for no service whose load runs the service's own software:

- On a fresh host the guard file `/var/lib/fundament/restore/<entry>.initialized` is absent, so
  `reprovision` treats the instance as fresh. With the entry's snapshots in the repository it
  restores into staging, runs the type's guard as the stop step, then the load. The chat server's
  guard stops Zulip and its load is Zulip's `restore-backup`, which needs Zulip installed, the same
  base OS, the same Postgres major and the same Zulip version. Phase storage runs before the service
  role installs any of it: the programs are not on the host, and moving their copy earlier would not
  install Zulip.
- On an empty repository `reprovision` never calls the stop or load step, which is why a first
  install passed and the defect showed only in the restore direction of a trial: a lost chat host
  could not be rebuilt from its backup by a converge.
- Zulip's installer makes no organisation, but the role's `accounts.yml` does, and the bots. A restore
  that came after them would find an organisation and bots of the empty install over the dump's.

The catalogue has two types with a `restore` block, `idp` (keycloak) and `zulip`. The idp's load
(`pg_restore` into the role's database as the role's user, then its unit started) needs the role's
PostgreSQL, database, user and unit, so it has the same shape.

## Decision

1. A service type whose load needs its software (the type states `restore: {restore_point: true}`;
   today the chat server) is restored inside its own role, at one named restore point: after the
   install, the data volume and the uploads bind, before it makes any state of its own (the settings
   it holds, the IdP login, the organisation, the bots) and before its first start against empty
   data.
2. The role includes the backup role's task file `restore_point.yml` there
   (`ansible.builtin.include_role`, `tasks_from: restore_point`, the precedent of
   `fundament.linux.monitored_job`), for the entries whose source is the service, bound to the role as
   inputs (`zulip_restore_kit`, `zulip_restore_preserve`, `zulip_restore_lock_wait`). The backup role
   no longer reprovisions those entries in phase storage; it tells them by the type's word, bound as
   `backup_at_restore_point`. The engine code stays in `fundament.storage.backup`.
3. The guard file stays the one gate: no backup runs and no seed is made before it exists, and it is
   made only after a load or a proven-empty bootstrap. The backup unit scheduled in phase storage
   fires before the restore point and fails, naming the guard file: a failed unit until the restore
   point passed is the intended signal, and no snapshot of the empty install is ever written.
4. A rerun tells the states apart by the installer-ended marker (M), the guard file (G) and the
   staging directory (S), and every load is rerunnable over its own half-done state: restore-backup
   drops and recreates the database and overwrites the settings and the uploads, so a load killed
   half-way is done again, not repaired.
5. After a restore the role writes only what the store or model owns: the IdP block and its secret,
   the two push service lines, and the public name and the administrator's address. Everything else
   comes from the dump, and a bot key in the store that the restored server lacks fails the run,
   named.

The property the order protects is an invariant of the product, decided by the operator on
2026-12-22 with this ADR, its check one run on the trial machine
([the file](../../invariants/a_fresh_service_makes_no_state_of_its_own_before_its_newest_dump_is_loaded.md)):
`a_fresh_service_makes_no_state_of_its_own_before_its_newest_dump_is_loaded`. A service
whose repository holds snapshots of its entry is installed, then loaded from the newest snapshot,
before it makes an organisation, an account, a realm or a backup of its own. It replaces "a restored
dump is in place when it first comes up", which held for no type whose load needs its software.

### Worked out by the mayor

The designer's answer left these to the mayor; each follows the answer or the pinned release 12.1.

- **After a restore the model wins where it states the value (point 5).** `EXTERNAL_HOST` and
  `ZULIP_ADMINISTRATOR` are the model's (`zulip_hostname`, `zulip_admin_email`) after every run: the
  role writes both lines on every run, as it already did the two push lines. `restore-backup
  --keep-settings` would keep the installer's whole `settings.py` and drop every other line of the
  dump's; the two lines also apply a changed name to a host that was never restored. The
  organisation's name and owner stay the dump's: the role makes an organisation only where none
  exists.
- **The bots' keys.** The role checks each filled bot slot against the server on every run (the bot
  of that address must accept that key) and a mismatch fails the run naming the slot and the
  procedure of `chat-server-writes-its-bots-credentials`: the operator removes the value, the next
  run mints one. The role removes no store value. The check prints no key and keeps the stored
  value out of the run's record. It runs on every converge, not only after the run that loaded: a
  run that stopped between the load and `accounts.yml` leaves the next one without a mark that the
  dump was loaded.
- **A dump of another release.** The vendor requires the same Zulip version, base OS and Postgres
  major. `restore-backup` of 12.1 checks none of them (`scripts/setup/restore-backup`: no read of
  `zulip-version`, `os-version` or `postgres-version`). `fundament-zulip-load` reads the three files
  of the dump and refuses before it changes the data, naming the three values of the dump and of the
  host; a converge onto another Ubuntu release stops there, which
  `ubuntu-26-04-server-joins-the-catalogue-beside-24-04` already calls a hand step.

### Alternatives

- **Split each role into an install role and a configure role**, with a restore row between them in
  the profile table. The order is visible in the table, but it means four roles instead of two, with
  their inputs and bindings moved, for the two types. Rejected for its cost.
- **Call the verb inline in each service role.** The call of both engines (the kit's and
  preserve's), their output tests and the dry-run lines are copied into every service role, and a
  change of the verb reaches each copy. Rejected; the include keeps the engine code in one place.

## Consequences

- A chat host whose repository holds dumps is rebuilt by one converge; a converge of such a host is
  slower by the restore and needs the room `doc/storage.md#backup` names on the root filesystem.
- The backup unit of a fresh chat host is failed until its restore point passed.
- A type gains a word, `restore_point`; the identity provider's has none and keeps the order of
  phase storage until a run shows its own.
- `fundament-zulip-load` can stop a converge for a dump of another release; the server stays stopped
  until the next run starts it (the guard's stop step ran).
- A converge that finds a filled bot slot the server does not know fails, where it was silent
  before.
- A repository of a service with a restore point is initialised at the restore point, on a
  proven-empty one, no longer in phase storage.

### What was shown on a machine

The trial tool's Ubuntu 26.04 chat host (QEMU, the stand-in sftp account inside the machine), the
product at the commit of this change, a throwaway store, the vendor's push service closed in the
trial's proxy (no attempt reached it in any run). A chat host that states neither push value.

- **A fresh install on an empty repository** reaches its end in one converge (failed 0): the restore
  point proves the repository empty and makes the guard, the organisation and the two bots are made,
  `backup_seed` seeds. A second converge changes only an unrelated report, and its bot check passes
  with filled slots. Both push settings were `False` and the machine up without a restore for 72
  minutes of this state.
- **Restore into a fresh machine, one converge** (failed 0): a stream made on the first machine, a
  backup run, the repository carried into the stand-in of a machine with Zulip installed and nothing
  of its own made. The marker stream is there, the role made no organisation and no bot, the guard
  file exists, the IdP block and the client secret are the model's and the store's, `backup_seed`
  printed no `seed`.
- **No backup before the restore:** on that machine before the restore point (the stand-in
  unreachable, so the converge stopped at it), starting the backup unit fails naming the guard file.
  The same after a load killed half-way.
- **Reruns:** after `restore-backup` was killed during its puppet apply (the database dropped and
  empty, the marker present, the guard absent) the next converge restores again and passes, with the
  marker stream there and no organisation made. After a converge killed between the load and the IdP
  block the next one restores nothing and makes no organisation.
- **The first backup after the restore** succeeds; the repository lists three snapshots, and the
  newest, restored into a scratch directory, holds the marker.
- **The bot check:** a filled slot holding a key the server does not know fails the converge, naming
  the slot and the procedure, with no key in the run's record; after the operator removes the value
  the next converge writes the server's key.

### What is not shown

- The idp (keycloak). No trial state with an idp host exists, and its order is not changed without a
  run: it follows with its own evidence. Its restore point is read from its code only.
- A real provider (latency, locks, its host key), a real dump's size and the time and room it needs on
  the root filesystem, a real public name and CA certificate after the restore, persons signing in
  through the site's IdP into the restored organisation, the bots against a restored server beyond
  the check above, the vendor's push service accepting a restored registration.
- A dump of an older Zulip, Postgres or OS release: the refusal is read from the program, and shown
  only on a dump made on another release if a run states it.
