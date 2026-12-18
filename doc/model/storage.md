# Storage, shares and backups

*Explanation.*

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

A pool's key in `storage.yml` is site-unique and datasets are written under
it; its `name` is what the pool is called on its host (default the key),
unique per host, in ZFS's grammar (a letter, then letters, digits, `_`, `-`,
`.`, `:`; no reserved vdev word), so a drive's existing pool loads under
its real name while the key stays a slug. Two nodes may therefore each carry a pool of one name
under two keys, which is what a Proxmox `zfspool` storage spanning nodes
needs ([virt.md#virtyml](virt.md#virtyml)). Keying pools by host instead
was rejected: every dataset key would change with it.

A dataset keeps its site key (`<pool key>/<path>`) in the model;
`zfs_dataset(site, dataset)` gives it as its host knows it: the host, the
on-host name `<pool name>/<path>`, and the mountpoint (its own property,
else `/<on-host name>`). Everything that touches the host reads that form:
`dataset_properties` sets that mountpoint, `datasets_on` orders parents
before children by it, and a guest mount's source is it. Where a pool's
name is its key, both forms agree. A pool key with no path answers too: its
host, its on-host name and the ZFS default mountpoint `/<pool name>`,
because backups and replicas name a pool root by its site key, and a
replication renderer translates every root through this one query. A key
that is neither a dataset nor a pool is refused.

Properties are split by owner. The site sets the root's tunable keys; the
cipher and the creation-only keys are the product's and refused in a
site's file. `dataset_properties(site, dataset)` merges
the product defaults with the dataset's own and derives the quota kind: a
dataset marked `parent` caps its children one by one, so its `quota` is a
ZFS `quota`, anywhere else a `refquota`.

A `received` dataset is created by its first `zfs receive`, never by the
converge, and a guest that mounts one is built only once it has arrived
([../virt.md#lxc_container](../virt.md#lxc_container)). A dataset without a
`mountpoint` of its own mounts below its nearest ancestor's, as ZFS inherits it.

## Homes

`homes: {quota}` marks the parent of the homes, one per pool host. Under it
every home is a dataset of its own, `<parent>/<login>`, and no row states it:
`homes.homes(site)` derives one for every enabled person row, on every kind of
site, and for every service or shared account whose `home` lies directly under
the path a share of the parent is mounted at, named as that path's last element
and owned by the account
([../adr/each-home-is-a-dataset-of-the-homes-parent.md](../adr/each-home-is-a-dataset-of-the-homes-parent.md)).

- Its `refquota` is the person's `quotas.home`, else their profile's, else
  `homes.quota`; an account's is `homes.quota`. A size such as `50G`. The
  converge raises a live refquota and never lowers one.
- A share mounted at `/home` names a dataset with a `homes` block. Where its
  server is a container, the site writes the parent's mount row at the export,
  of the whole dataset:

```
datasets:
  tank/homes:
    parent: true
    homes: {quota: 50G}
    mounts: [{host: files, path: /home}]
shares:
  homes: {service: files, dataset: tank/homes, export: /home, clients: staff, sec: krb5p,
          mount: {path: /home, classes: [workstation]}}
```

- Every container the parent is mounted into gets, below each whole mount of
  it, a mount row per home (`homes.derived_mounts`): a bind of the parent
  carries no dataset below it. `lxc_container` numbers a path above before the
  paths under it, as `pct` mounts in number order.
- The share's NFS export carries `crossmnt` (a stated `false` is refused) and
  its export root defaults to `root:root 0755`.
- Its server serves persons (`people.serves_persons`), and on a local site it
  carries the accounts that own a home too.
- A home is found by its name; an existing dataset is used as it lies. A row
  `<parent>/<login>` is written only for what a home has of its own: a
  `mountpoint` other than the one below the parent, further mounts, a snapshot
  policy, `received`. It states no `quota`.
- A `received` row is never created, sized, owned or written. In a part, the
  logins of the part's `homes` are received homes without a row; one that has no
  home there is refused.
- A person who is `enabled: false` has no home in the model: its dataset stays
  as it is, and nothing removes it.

`homes.homes_on_pools` and `served_homes` are the queries, `bindings.bind_homes`
the binding ([../storage.md#homes](../storage.md#homes)).

## Scratch

A dataset with a `scratch` block is the users' scratch area on the NAS: large, rebuildable tool
state (package caches, environments) that follows a person across hosts and is never kept. Its
share is an NFS share like the homes', with the site's transport security (`sec: krb5*`, or
`sys` inside `xprtsec: mtls`), and its mount row puts it at `/scratch` on the classes that mount
the homes. Whether a site has one is the site's: the block is the switch.

- `quota` is per person, a ZFS `userquota@<uid>`, not a child dataset per person as a home is:
  one dataset keeps one export and one mount, and `zfs userspace` gives usage per person without
  a walk.
- `compression` (default `zstd`) is a dataset property (`dataset_properties`); `dedup` is set
  by the scratch role after its version check, on this dataset only, never the pool. Dedup
  takes `dedup_table_quota`, which caps the pool's table and is the pool's.
- No snapshots, no backup: `backup`, `snapshots` and `snapshot_root` are refused, so is a
  dataset under a zfs backup root (its restic run would fail on a dataset without a snapshot,
  a zfs_send replica would copy it). In a tree snapshotted whole (`snapshot_root` above it),
  the backup derivation lists it in sanoid's `excluded`. Status counts it as ignored.
- A scratch share is NFS only; its export root defaults to `root:root 0755`, so only the server
  makes entries there.
- Its servers serve persons (`people.serves_persons`): on a local site every enabled person has
  an account there, which the server needs to own their directory.

`datasets.scratch_datasets_on(site, host)` and `scratch_shares_on(site, host)` are the queries,
`bindings.bind_nfs_scratch` the binding ([../storage.md#nfs_scratch](../storage.md#nfs_scratch)).

## Snapshots

`snapshot_policy(site, dataset)` is the dataset's own policy, else its
nearest ancestor's, else its pool's: one policy per subtree, written once.
A `received` dataset inherits nothing and takes only a policy it states
itself: local snapshots on a receive destination come after the base and
branch the dataset on every sync. Under a backup root or a `snapshot_root`, whose
sanoid section is recursive, one that states no policy is listed in sanoid's `excluded`
and takes no snapshots; one that states a policy gets a section of its own.

The policy says how, not what: sanoid takes the roots of the host's ZFS
backups, recursively, and nothing else. A site that snapshots more than it
backs up, an operating system pool or a dump target, marks that tree
`snapshot_root: true`; a host with no ZFS backup then runs sanoid for those
trees alone, through the backup role without the status collectors. The two ways stay explicit because the sites differ:
one keeps container root filesystems out of its snapshots under a pool-wide
policy, the other snapshots every pool whole. A tree left out of sanoid keeps
the snapshots it has; nothing prunes them any more. `backup_plan.sanoid_counts(site,
dataset)` reads what sanoid keeps of a dataset from the sections it renders; the
"Kept" of the handbook and the user guide states that, and no snapshots elsewhere.

## Volumes

A LUKS volume belongs to a host, and a host with one carries the
encrypted-volume marker (`volumes_on`); nothing declares the marker itself.
The model names no disk of it: the host finds it by the volume's name, its
LUKS2 label, and sets it up on the one blank disk of `size`; `device` is the
override ([../linux.md#luks_volume](../linux.md#luks_volume)).
Its `mounts` are mount rows handing directories of it to guests of that host.
Its passphrase is a slot
([secrets.md#entity-slots](secrets.md#entity-slots)). A volume row with
the provider's volume `type` is a cloud host's data volume, admitted on
cloud hosts only: one row shape for both, the placement keeping only the OS
volume ([cloud.md#cloud-vm-placement](cloud.md#cloud-vm-placement)).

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
([virt.md#mount-rows](virt.md#mount-rows)). A share whose dataset lies on
the serving host's own pool needs no mount row: the dataset is native there
and the export is its mountpoint, checked at load; a mount row of a dataset
onto the pool's own host is refused. `bindings.share_rows(site, host)` is
every share the host serves as a file service renders it, protocol,
clients' prefixes, owner, options and SMB block included: `nfs_server`'s
exports and the `site_shares` binding read it. `query.home_mounts(site,
host)` gives the shares a class of the host mounts at `/home` or under
it, each once: homes that are not local, read by `admin_keys` (no home key
fallback), the identity client (no `mkhomedir`; a shared ticket where
`sec` is `krb5*`) and the LDAP client (no `mkhomedir`). SMB credentials
are the persons' ([people.md](people.md)).

## Transport security

An NFS share states `xprtsec`: `none` (the default), `tls` (the channel is encrypted, the
server proves its name) or `mtls` (the client proves itself too, by its certificate). Both
take the site CA, which signs every host's certificate
([secrets.md#the-site-ca](secrets.md#the-site-ca)); the export carries `xprtsec=tls:mtls` or
`xprtsec=mtls`, the mount `xprtsec=<mode>` and an ordering on `tlshd`.

On a site without a directory there is no Kerberos. `sec: sys` inside `mtls` is the safe
form there: the server trusts the uid a client sends only because the client is an enrolled
host, and a person on that host cannot become another uid. A plain `xprtsec: none` share
loads on every such site, so a site can move its shares to `mtls` one at a time; each plain
one stays a finding (below). Two load rules hold the rest:

- `sec: sys` with `xprtsec: tls` is refused where `backend(site)` is not `directory`: the
  channel is encrypted but no client is admitted;
- an `mtls` share is refused while a host that mounts it (`share_clients`) carries a grant
  that gives a person full root (`root_grants`: a group's grant of `commands: [ALL]` as
  `root` or `any`). A grant of fixed absolute commands (a seat helper, a package manager)
  does not count: it lets nobody act as another uid on the share, and `fundament check`
  shows it as it is. The model cannot tell a shell or an editor among fixed commands, so
  only `ALL` counts. The break-glass keys of `root` persons are the operators' on every host
  and do not count either. Nor does the `ALL` grant of a role group that has full root on
  the share's server too (an operators' grant on `infrastructure`,
  [people.md#grants](people.md#grants)): what it could reach through a client's AUTH_SYS it
  holds on the export already. An entitlement group's still refuses: an entitlement is held
  person by person.

A plain `sec: sys` share on a site without Kerberos (a home network's media clients) loads,
and `fundament check` lists each as a finding, `load_storage.open_nfs_shares`:
unauthenticated, unencrypted NFS, any host on the client set may mount as any uid; the
finding adds that `xprtsec: mtls` closes it.

`bindings.tls_shares(site, host)` gives the xprtsec shares a host serves and mounts;
`bind_host_tls` the names of its one certificate, a server's with every name its clients mount
it by (`share_server`), since tlshd on the client checks the server's certificate against that
name; `bind_nfs_tls` the host certificates the site has revoked (`public/site/ca/revoked.txt`),
which the role has the site CA sign into the CRL a server checks its clients by; of the supported
distributions only Ubuntu 26.04's tlshd reads it ([../storage.md#nfs_tls](../storage.md#nfs_tls)).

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
  (dump, guard, load; [../storage.md#backup](../storage.md#backup)), so a
  service is backed up only where the product knows how to restore it; the
  service names its entry with `backup:`;
- `{tree: [paths]}`: directories read live, same repository, no snapshot
  (a cluster's configuration, a guest's root filesystem directories);
  absolute, and never the mountpoint of a modelled dataset on the host,
  which is backed up from its snapshot instead (refused at load).

An entry states `timeout` and `stale_after`, each scheduled `prune`, `check` and
`verify` block both too; the binding refuses a timeout that a lock wait would outlast and an
engine that does not fit ([../storage.md#backup](../storage.md#backup)). `engine: preserve` hands a
`zfs`, `service` or `tree` entry to procession's `preserve` ([../storage.md#preserve](../storage.md#preserve));
without the word a restic target is the kit's. A repository has one program that writes and prunes
it: every entry of it, on every host, states `engine: preserve`, or none does (refused at load).
An entry's `prune` takes `keep` (a count above 0 or `unlimited` for `last`, `hourly`, `daily`,
`weekly`, `monthly`, `yearly`; `within` as restic writes a duration, `7d` or `1y6m`) and `max_repack`
(digits with an optional `k`, `m`, `g` or `t`). A repository takes
`account`, its login at the provider ([people.md#login-fields](people.md#login-fields)),
unless its provider states one.

An entry on the kit's restic engine may carry `cold_restore: {host, schedule, timeout, stale_after,
sources, lock_wait}`: another host of the site proves its repository from the store's secrets alone
([../storage.md#cold-restore](../storage.md#cold-restore)). `host` is a host that does not own the
entry and runs no entry of another engine than restic; `schedule`, `timeout` and `stale_after` are
required and read as those of `prune` and `check`; `sources` (default 1) is how many of the entry's
sources one run restores, rotating by quarter; `lock_wait` (default the site's `prune_lock_wait`)
is how long a run waits for a prune or a check on the writer's host. A site that states none has
nothing new on any host. `cold_restores_on(site, host)` is the query.

`preserve_release` pins the program such entries run: per architecture (`x86_64`, `aarch64`)
procession's Linux archive as `{path, sha256}` or `{url, sha256}`, its file named as procession
names it ([../storage.md#preserve](../storage.md#preserve)). It is checked in shape at load; a
host with such an entry and no `preserve_release` has a refused input.

Coverage is checked: every dataset with `backup: true` sits under an
entry's zfs roots, so a dataset cannot be marked and silently missed.
An `offsite-backup` provider states its `kind` (`zfs-host` or `sftp-box`)
and that kind's fields.

`backups_on(site, host)` and `restorable(site, service)` are the queries.
Their outputs keep site keys; the host-facing form is `zfs_dataset`'s
([Pools and datasets](#pools-and-datasets)).
No query crosses sites.

### A person's Mac backup

A site whose people's Macs back up to the off-site provider says so once, in the block
`person_backups` of that provider in `site.yml` (kind `zfs-host` or `sftp-box`; one provider
states it), and per person in `persons.yml`
([people.md#a-persons-mac-backup](people.md#a-persons-mac-backup)).
One account and one repository per person: the account can write and delete, the Mac prunes its
own repository, and the history rests on the provider's snapshots. At a `zfs-host` the account is
a function of the login and the snapshots are the account's (`snapshot_ttl`); at an `sftp-box` the
provider names the account, so the person's row states it
([At an sftp-box](#at-an-sftp-box)), and the snapshots are the box's.

| Key | Meaning |
|---|---|
| `account` | `zfs-host` only: the account as a function of the login, with `{login}` in it (`mac-{login}`); filled in, an off-site login ([people.md#login-fields](people.md#login-fields)) |
| `path` | the repository's path in the account: relative, `/`-separated, no empty segment, no `.` or `..`; `{login}` may stand in it |
| `host_key` | the provider's host key, pinned and never scanned: one key line of type Ed25519 or ECDSA P-256 (a known_hosts line serves, its host field is dropped). Never one of the site's anchors' keys |
| `fresh_within_hours`, `stale_after_hours` | the hours within which a Mac's last backup counts as fresh and after which it is stale, 1 to 8760, the second above the first. A laptop is closed for days: the numbers are the site's, the product has none |
| `port` | `zfs-host` only: the SSH port, 22 where left out. At an `sftp-box` the provider's own `port` is the target's |
| `quota` | `zfs-host` only: the quota of one account, the default of a person's `quotas.offsite`, which a person's row or profile overrides |

No repository row is made for a person, so the store holds nothing for it: the repository's
password is made on the Mac and the bound key by its `pledge`, and neither is in the model or the
bundle. `fundament person invite` writes the object `backup` into the bundle of each person whose
row has `mac_backup`: `host`, `port`, `user` (the account), `path`, `host_key` as one line, and the
two limits, left out for everyone else
([approvals.md#a-persons-machine](approvals.md#a-persons-machine)). `mac_backup.target(site,
person)` is the query. A person's row with `mac_backup` on a site whose provider states no block,
two providers that each state one, an account that is no login name for some login and a stale
limit not above the fresh one are refused at load.

### At an sftp-box

A hosted storage box has no ZFS host the site administers and names its own accounts (a
sub-account per person, `u12345-sub1`), so the block drops what depends on that:

- `account` is the person's, stated in their row (`mac_backup: {account: u12345-sub1}`) once the
  provider made the account; the block states none, and a row with an account at a `zfs-host` is
  refused. A row without it is listed by `fundament check`, and `fundament person invite` refuses
  until it is there, never writing a bundle without the target. An account that is the provider's
  own `account` or another person's is refused.
- `port` is the provider's own `port` (22 where it states none); the block states none.
- `quota` is refused in the block and as a person's or a profile's `quotas.offsite`: a box has
  no quota per account, so a value would be one nothing enforces, and no probe reads a box's use.
  The box's use is the provider's own view; one Mac that fills its repository fills the box for
  the site's other repositories on it.
- `path` is relative to the sub-account's own directory, its home.
- The history rests on the box's snapshots, and so only where the box's owner set an automatic
  snapshot plan at the provider that keeps what the site wants: nothing over SFTP can delete a
  snapshot, the product cannot read the plan, and the site checks it at the provider. A restore
  of a person's repository is the main account's hand step.

The reasons, and what the provider's documentation does not state, are in
[the ADR](../adr/a-persons-mac-backup-at-an-sftp-box-has-an-account-the-provider-named-in-the-persons-row.md).

The provider's side is no converge: the controller's store holds no admin key for the provider
(its only key there is the quota probe's, under a forced command, at a `zfs-host`), so the
account, its quota where the provider has one and the line of the bound key in its authorized
keys are a hand step, per person, from the facts the model gives
([../operate/add-person.md#a-macs-backup](../operate/add-person.md#a-macs-backup),
[../operate/offboard-person.md](../operate/offboard-person.md)). The quota
probe lists every account a `zfs-host` provider lists, so each person's account shows with its
quota and use among the `offsite_account_*` metrics; at an `sftp-box` there is no probe.
