# Restore

*Runbook.*

What the product offers to restore, per kind of backup it makes, and what it leaves to the site.
Where no restore step exists, the page says so and names the tool's own restore command; the
site writes its procedure into its `<site>/doc/by-hand.md` ([site-pages.md](site-pages.md)).

## A host's own state

A host's configuration is the model's: reinstall the host and converge it
([replace-host.md](replace-host.md)). What a reinstall does not bring back is data: a pool, a
dataset, a service's database. Those come from the backups below.

## Per kind of backup

| Backup | Made by | Restore in the product |
|---|---|---|
| `backups.yml` entry, source `{zfs: [roots]}`, target a restic repository (an `offsite-backup` provider, kind `zfs-host` or `sftp-box`) | `fundament.storage.backup`: `fundament-backup run <entry>` from the dataset's snapshot | `fundament-backup restore <entry> <snapshot> [<path>] --into <dir>` on the host; `fundament-backup mount <entry> [--at <dir>] [--hours N]` to browse |
| the same, target a pool class (the local replica's rotating pools, engine `zfs_send`) | `fundament.storage.backup` | `fundament-backup restore <entry> <snapshot> [<path>] --into <dir>`, or `--as-dataset <new>` for the whole dataset as a new one |
| entry, source `{tree: [paths]}` | `fundament.storage.backup`, read live | `fundament-backup restore <entry> <snapshot> [<path>] --into <dir>` |
| entry, source `{service: <name>}` (a type with a `restore` block: the chat server) | the type's `dump` program, by `fundament.storage.backup` | automatic: the converge of a fresh instance runs `fundament-backup reprovision <entry>`, which restores the latest snapshot through the type's `guard` and `load`, or proves the repository empty. The chat server's snapshot holds the dump as files, which its `load` packs into the tar.gz Zulip's `restore-backup` takes ([../storage.md#backup](../storage.md#backup), also for the room it needs) |
| the IdP's entry (type `idp`, source `{service: <name>}`) | the type's `dump` program, `fundament-idp-dump`, by `fundament.storage.backup` | automatic: the converge of a fresh instance runs `fundament-backup reprovision <entry>`, which restores the latest snapshot through `fundament-idp-stop` and `fundament-idp-load` ([../identity.md#keycloak](../identity.md#keycloak)) |
| the directory's archives (`fundament-ipa-backup data\|full`, scheduled in `jobs.yml`) | `fundament.identity.freeipa_server` | `fundament play identity.restore_directory -e host=<server> -e archive=<ipa-full-...> [-e resolv=<text>]`, for a full archive already on that server's backup storage |
| ZFS snapshots (sanoid, from `storage.yml snapshots`) | `fundament.storage.backup` | none. Restoring is by hand: ZFS's own `zfs rollback`, `zfs clone` or a copy out of `.zfs/snapshot` |
| guest backups (`virt.yml guest_backups`, vzdump) | `fundament.virt.proxmox_backup_job` | none. Restoring is by hand: Proxmox's own `qmrestore` and `pct restore` |
| the appliance's configuration (`host/<fw>/config-snapshot` in the secret store) | `fundament.network.opnsense_converge`, before and after each run's writes | none. Restoring is by hand: [below](#the-appliances-configuration) |
| the secret store | the git-crypt store's remote: every write is a commit pushed there | a new checkout: clone, unlock with the exported key ([new-controller.md](new-controller.md#a-second-controller)) |

An entry on `engine: preserve` is restored by hand with preserve's own verbs, and its fresh service
by the converge, which runs `preserve reprovision`
([../storage.md#preserve](../storage.md#preserve)); the commands in the rows above are those of the
entries without that word.

`fundament-backup` runs on the host that holds the entry (`/usr/local/sbin/fundament-backup`);
`snapshots <entry> [--pool <pool>]` lists the ids `restore` takes. A restore takes the target's
lock for its deadline (`--hours`, a day unless given; exit 75 when the lock is not had).

## The appliance's configuration

The operator, on the controller in the site directory: the store holds the box's `config.xml` as the last converge saw
it, and the git history of the store clone holds every earlier one
([../network.md#the-configuration-snapshot](../network.md#the-configuration-snapshot)). FILE
carries the box's private keys: write it outside any checkout and remove it afterwards. CLONE is
the store's checkout, which `fundament secret status` names.

| Command | Expect |
|---|---|
| `fundament secret get host/<fw>/config-snapshot --to-file FILE` | the newest snapshot in FILE |
| for an earlier one: `git -C CLONE log --format='%h %ad %s' --date=iso -- host/<fw>/config-snapshot` | a line per change, newest first |
| then `(umask 077; git -C CLONE cat-file --filters <commit>:host/<fw>/config-snapshot > FILE)` | the file as that commit holds it, decrypted by the checkout's git-crypt filter |

FILE goes into the box through OPNsense's own configuration restore (System, Configuration,
Backups). The two git commands were run against a throwaway git-crypt 0.7.0 store; no restore
into an appliance was.

## The rules of a restore

- **Never into a live dataset.** `--into` is a new or empty directory; `--as-dataset` a new
  dataset outside every dataset the entry backs up. Moving what arrives into place is by hand
  (`fundament_host.backup_engines`).
- **A service restores only on a fresh instance**, and only its latest snapshot. `reprovision`
  (`fundament-backup`'s or preserve's) bootstraps empty only on a repository proven empty: an
  unreachable host, a failed login, a wrong password or a lock stops a fresh instance
  ([../storage.md#backup](../storage.md#backup)), and so does a repository that holds snapshots
  but none of the entry's own: only the entry's own snapshots are restored, from whichever host
  wrote them. An older snapshot of a service has no product step.
- **One writer per repository.** A rehearsal instance sets `backup_writer: false`; its `run` and
  `prune` are refused.
- **Keys.** An encrypted pool's replica opens with the source pool's key; a repository needs its
  key and password slots (`site/backup/<repo>/key`, `password`). After a lost controller these come
  from the store's remote.
- **The directory.** `restore_directory` needs the archive and its `.versions` file on the
  server; selecting the archive and moving it there are the site's
  ([../identity.md#what-a-site-does-by-hand](../identity.md#what-a-site-does-by-hand)), and for a
  part of a site the pack's ([pack-part.md](pack-part.md)). A restored copy of a realm is marked
  with `params.restored_copy` on its service.

## A repository from a host that owns nothing of it

For an entry that names a host in `cold_restore` ([../storage.md#cold-restore](../storage.md#cold-restore)),
that host proves on a schedule that the repository opens and gives a file back with only the
store's secrets. By hand, on that host, as root: `fundament-backup cold-restore <entry>`; it
ends 0 and appends an `ok` line to `/var/lib/fundament/cold-restore.log`, or ends 1 with the
reason in the line. A restore after a real loss on that host is restic's own: the repository, the
sftp command and the password file are in `/etc/fundament/cold-restore.json`, the key and password
under `/etc/fundament/cold-restore`.

## What the product does not offer

- A restore step for ZFS snapshots, guest backups or the appliance's configuration.
- The IdP's dump and load programs.
- A restore of a whole lost pool: `setup_zfs_pool` creates a pool, and datasets come back one by
  one with `--as-dataset` and a swap by hand.
- Moving a directory archive to its server, but for a part of a site
  ([pack-part.md](pack-part.md)), and the provider side of an offsite repository (accounts, keys).
- A backup of the controller's state (the carried `known_hosts`, the run outputs).

## What the site writes in `by-hand.md`

Per backup the site has: where the restore runs, the tool's command it uses, where a restored
tree is moved and by whom, the order of services that depend on each other, and when the last
restore test ran.

## Who does what

- **Operator:** every restore, on the host or the controller.
- **Agent:** a service's `restored_copy`, a model change a restore needs, and the operator's list
  of commands; never a restore.

## Concept page

[../model/storage.md#backups](../model/storage.md#backups), [../storage.md#backup](../storage.md#backup).
