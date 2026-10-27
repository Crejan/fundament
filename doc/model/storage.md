# Storage, shares and backups

ZFS pools and datasets, snapshot policies, LUKS volumes, NFS and SMB
shares, and the backup plan. Fields:
[model/README.md#storageyml](../../model/README.md#storageyml),
[model/README.md#backupsyml](../../model/README.md#backupsyml). Parsing and
checks are `load_storage.py`; queries `datasets.py`.

## Pools and datasets

A pool states its `key` with no product default: `file` (the key is a
secret slot, [secrets.md#entity-slots](secrets.md#entity-slots)),
`prompt` (a person types it after every boot; its guests are held back,
[virt.md#placement](virt.md#placement)) or `none`. Drives are by-id paths
only.

Properties are split by owner. The site sets the root's tunable keys; the
cipher and the creation-only keys are the product's and refused in a
site's file. `dataset_properties(site, dataset)` merges
the product defaults with the dataset's own and derives the quota kind: a
dataset marked `parent` caps its children one by one, so its `quota` is a
ZFS `quota`, anywhere else a `refquota`.

A `received` dataset is created by its first `zfs receive`, never by the
converge. `homes` marks the parent of the per-person homes, one per pool
host.

## Snapshots

`snapshot_policy(site, dataset)` is the dataset's own policy, else its
nearest ancestor's, else its pool's: one policy per subtree, written once.
A `received` dataset inherits nothing and takes only a policy it states
itself: local snapshots on a receive destination come after the base and
branch the dataset on every sync.

## Volumes

A LUKS volume belongs to a host, and a host with one carries the
encrypted-volume marker (`volumes_on`); nothing declares the marker itself.
Its passphrase is a slot
([secrets.md#entity-slots](secrets.md#entity-slots)).

## Shares

A share's protocol is derived, never stored: it is the `exports` of its
service type (`share_protocol`, `shares_on(site, host, protocol)`). The
protocol decides the admissible fields: NFS shares take `sec` and export
options; SMB shares take the SMB row and neither `sec`, export options nor
`binds`. A share keeps only the options it declares
(`Share.export_options`); `export_options(site, share)` lays them over the
product defaults for an NFS share and gives none for an SMB share, so the
defaults are derived, never stored. Both take the export directory's owner,
group and mode, which have no model default (the renderer's). A share's
mount on the guest's parent is a mount row
([virt.md#mount-rows](virt.md#mount-rows)). SMB credentials are the persons'
([people.md](people.md)).

## Backups

`backups.yml` holds the plan: shared `defaults` the host program and the
monitor read alike, `repositories` on `offsite-backup` providers,
`pool_classes` for the local replica's rotating pools, and `entries`.

A pool of `storage.yml` named `<prefix><n>` of a class an entry targets is
a replica of that entry's one source pool (`datasets.replicas`). It
receives the source's encrypted datasets, so both state `key: file` and
the replica opens with the source's key: its key slot points at the
source pool's ([secrets.md#entity-slots](secrets.md#entity-slots)). A
replica or source with another key, and an entry whose zfs roots span
several pools, are refused.

An
entry's source is one of:

- `{zfs: [roots]}` on the host's pools;
- `{service: <name>}`: the service's type must declare a `restore` block
  (dump, guard, load), so a service is backed up only where the product
  knows how to restore it; the service names its entry with `backup:`;
- `{tree: [paths]}`.

Coverage is checked: every dataset with `backup: true` sits under an
entry's zfs roots, so a dataset cannot be marked and silently missed.
An `offsite-backup` provider states its `kind` (`zfs-host` or `sftp-box`)
and that kind's fields.

`backups_on(site, host)` and `restorable(site, service)` are the queries.
No query crosses sites.
