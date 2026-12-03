---
id: appliance-configuration-is-snapshotted-into-the-store
title: The converge keeps the appliance's configuration in the secret store, and a run ends with the unpushed commits
date: 2026-12-03
status: proposed
---

# The converge keeps the appliance's configuration in the secret store, and a run ends with the unpushed commits

## Context

The export receiver, a bare repository an appliance's os-git-backup plugin pushed to, needed a
host, a dataset, a key and a hand step on the box. The operator ruled on 2026-12-03 that it
goes: each converge of the firewall snapshots its configuration into the secret store before and
after, only when it changed, writes nothing to the box without the snapshot before, and the git
history of the store is the history. The private keys in the file stay in the store with the
other secrets. Every run ends with a check for commits the store's remote lacks, which asks to
push with a terminal and only reports without one. This record holds what that ruling left to
design.

## Decision

- The run downloads the configuration through the API with its own key pair
  (`GET /api/core/backup/download/this`), the newest file of `/conf/backup`.
- It is the slot `host/<fw>/config-snapshot` of the class `firewall`: a blob, written by the run
  (gate `mint`, `replace`, not required).
- "Changed" is a difference in bytes from the stored value, compared before any write.
- A value committed in the controller's store and not pushed counts as written.
- The second snapshot is taken also where the writes between the two fail. Its own failure fails
  the run; the box stays written.
- The check at a run's end fetches nothing, never changes the run's exit code, and a push it is
  told to make goes through the store's checks of a write.

## Consequences

- No second credential and no SSH to a box whose calls are delegated. The API user needs
  "Diagnostics: Configuration History" unless it holds every privilege.
- OPNsense stamps its revision into the file at every save, so a save without an edit is a new
  snapshot. git-crypt stores each whole.
- A router VM that did not change converges while the store's remote is out of reach; a changed
  one does not, except where the commit was made and only the push failed.
- A delivered box's converge writes root's password only where the store's password and root's
  hash on the box differ
  ([delivered-appliance-root-password-comes-from-the-store.md](delivered-appliance-root-password-comes-from-the-store.md)):
  a run that writes nothing to a box whose configuration the store holds makes no snapshot
  commit. While the box holds a hash the run cannot verify, every run writes over it and adds
  one.
- Rejected, reading `/conf/config.xml` over SSH as the intake does: it needs a shell on the box
  also where the calls run on another host.
- Rejected, a slot per snapshot or a file of the site: the store's history holds every version,
  and the site's repository holds no secret.
- The reading of OPNsense's behaviour rests on its source (`Core/Config.php`,
  `Core/Api/BackupController.php`, branch `stable/26.1`, read and not run). Not verified on an
  appliance.
- Implemented in `fundament.network.opnsense_converge` (`tasks/snapshot.yml`),
  `fundament.core.secret_put` (`content`) and `fundament_cli.converge.cli.run_verb`.
