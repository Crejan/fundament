# fundament.storage

*Explanation.*

Pools, shares and backups. Rows, phases, predicates, bindings and `after` reasons live in
`python/model/src/fundament_model/catalogue/profiles.yml` and nowhere else; the mechanism of
rows is [model/roles.md](model/roles.md); the site file is
[model/storage.md](model/storage.md). Options of each role: `meta/argument_specs.yml`; bound
options: `meta/fundament.yml`. Every role is debian and ubuntu only: on another family a
matching row is refused, not skipped, until the site's `also_runs` takes it on.

The profile `storage` belongs to `managed`, so every converged host has it; the predicates decide,
because which host holds a pool or serves a share is a fact of the model and not of a class: one
site's file server is a container, another's the pool host.

| Role | Predicate, phase | Section |
|---|---|---|
| `zfs_pool` | `zfs_pools` (a file-keyed pool, or a `key: none` pool with a layout), `storage` | [zfs_pool](#zfs_pool) |
| `nfs_server` | `nfs_server` (the host serves an NFS share), `storage` | [nfs_server](#nfs_server) |
| `nfs_client` | `nfs_client` (a class of the host mounts an NFS share), `storage` | [nfs_client](#nfs_client) |
| `nfs_tls` | `nfs_tls` (the host serves or mounts an `xprtsec` share), `storage`, before both, after `host_tls` | [nfs_tls](#nfs_tls) |
| `restore_host` | `cold_restore` (the host an entry names as its cold-restore host), `storage` | [Cold restore](#cold-restore) |
| `backup` | `backups` (an entry names the host, or it states a `snapshot_root`), `storage` | [backup](#backup) |
| `backup_seed` | `backups`, `observe`, after the service roles whose dumps it reads | [backup](#backup) |
| `nfs_scratch` | `nfs_scratch` (the pool's host of a scratch dataset, or its share's server), `service` | [nfs_scratch](#nfs_scratch) |
| `homes` | `homes` (the pool's host of a home dataset, or its share's server), `service`, before the containers | [homes](#homes) |
| `pack` | no row: run by the playbook `pack_part.yml` alone | [pack](#pack) |

| Playbook | Variables | What |
|---|---|---|
| `setup_zfs_pool.yml` | `host`, `pool` | Creates one declared pool; never part of a converge; [`fundament play`](converge/index.md#fundament-play) |
| `empty_scratch.yml` | `person` | Empties one person's scratch directory on every scratch server, keeping it; `--check` lists what goes |
| `make_homes.yml` | | Makes the missing homes, mounts them into the containers and gives them, without a converge; `identity.onboard` ends with it |
| `nfs_crl.yml` | | Signs the site CA's CRL of the revoked host certificates anew and installs it on every NFS-over-TLS host, without a converge; `fundament ca revoke --host` ends with it ([nfs_tls](#nfs_tls)) |
| `pack_part.yml` | `snapshot`, `result`, `overwrite`, given by `fundament part pack --site SITE/<part>` | Sends a part of a site its directory archive, homes and shares; the operator's alone |

Except `homes` (which calls `community.general.zfs`), these roles use builtin modules only (`nfs.conf.d`,
`lineinfile` on `fstab`, `sysctl.d` and commands): they were ported before the release vendored `community.general` and `ansible.posix`, and need neither.

## zfs_pool

Places each file-keyed pool's key with `fundament.core.secret_file` (0400, `on_differ: fail`) under
`zfs_pool_key_dir` as `<pool>.key`, before anything can abort: the key lives on the boot pool, which
does not travel with the data drives, so a recovery run deploys it and creates nothing. A deployed
key that differs fails: overwriting it would lose the ability to unlock the pool.

A converge then only checks. A boot pool that is importable stops with the hand command, one that
does not exist stops naming the playbook. A rotation pool (a pool named by a pool class an entry
targets) is exported between runs, so its absence is normal and it loads no key at boot. The
`zfs-load-key` drop-in names each boot pool (`DefaultDependencies=no` breaks the cycle with
`zfs-mount`).

The playbook sets `zfs_pool_create` to one pool. It refuses a pool that exists or is importable, a
drive with partitions and a missing drive, then runs `zpool create` with `-o` from `options` and
`-O` from `zfs_pool_default_properties`, the site's `properties` and the product's cipher.

Traps:

- `zpool list` sees imported pools only, the import scan sees importable ones, `lsblk` a label too
  damaged to name; the last is scoped to the pool's own drives because the boot pool is partitioned
  too. A whole-disk ext4 or LUKS passes it, and `zpool create` without `-f` is the backstop.
- A `prompt` pool is never touched: it is created by hand at the console and no key of it leaves the
  store from here. The create verb refuses it.
- One key may open a pool and its rotation pools (a pointer slot): losing it loses every leg.

Not here: `zfs change-key` rotation, which needs a store action to archive the old key; dataset
convergence (`fundament.virt.container_state_datasets`); ARC and snapshot expiry (the hypervisor).

## nfs_server

NFSv4 only: `nfs-kernel-server`, `/etc/default/nfs-kernel-server` and `/etc/nfs.conf.d/fundament.conf`
(`vers3 = n`, `threads`; both carry the thread count because releases differ in which they read),
export directories with their owner, group and mode, `/etc/exports`, the sunrpc slot table. With a
homes share (a share whose dataset declares `homes`) the snapshot primer timer, which mounts the
snapshots of the parent and of every home. With a share whose
`sec` is `krb5*` the Kerberos block: `gssproxy` replaces `rpc-svcgssd`, the idmap domain, the nfsd
drop-in, the `nfs/<fqdn>` principal.

Traps:

- Restart gssproxy, then nfsd, always both: nfsd's upcall reconnects only when nfsd starts after
  gssproxy, and a lone gssproxy restart denies every krb5 mount with `server localhost not
  responding` in the hypervisor's kernel log, not the container's.
- `ipa-getkeytab -r` retrieves without rotating: a rebuilt container must not bump the kvno. The
  key-generating fetch runs only when no key exists.
- The first `nfs/` principal takes the directory's admin: a hand places a ticket at
  `nfs_server_admin_ccache` (`kinit -c`) and the role refuses without one.
- `gssproxy` `debug_level` above 0 dumps full GSS tokens per request.
- A snapshot automount nfsd triggers inside a container fails silently; one the primer triggers is
  mounted on the host and propagates back.
- The default owner `nobody:nogroup` would chown a dataset root: a read-only software share declares
  `owner: root`, `group: root`.

Not here: masking the hypervisor's `nfs-server`, `fs.leases-enable=0` and the `id_resolver` rule,
which are the hypervisor role's.

## nfs_client

Each NFS share a class of the host mounts: an `fstab` line and a systemd automount. The options are
`sec`, `nfs_client_base_opts`, the GSS ordering for krb5, the idmapd ordering in a container, the
share's own `options` and on a read-write share `nfs_client_extra_opts`. The server's name is
resolved at apply time. A krb5 mount gets a self-healing `rpc-gssd`; a container runs its own
`rpc.idmapd` (the host kind decides).

Traps:

- `hard`, never `soft`, on read-write data: `soft` corrupts silently. A share's own `soft` drops the
  base's `hard`, for a small read-only share with an idle timeout.
- `vers=4.1` in the base: on 4.2 a copy becomes a server-side COPY whose completion can stay out for
  good.
- No idle timeout on homes: the last unmount drops the client ID and starts a revoked-state storm.
- A remount does not apply `hard` or `nconnect`, which are fixed at the first mount to the server:
  converge, then reboot, one host at a time.
- A server is never a client of itself: the self-mount deadlocks, so its own share is left out.
- A client makes no home: `root_squash` is on, never `pam_mkhomedir`. The homes are
  [homes](#homes)'s.
- A container also needs `/dev/autofs`, the `mount=nfs;autofs` feature and a silent hypervisor
  `id_resolver`: virt's.

## nfs_tls

RPC-with-TLS for an `xprtsec` share, on its server and every client: `tlshd` from ktls-utils and
its configuration (`/etc/tlshd/config` on Ubuntu 26.04, `/etc/tlshd.conf` before), on the host's
key, certificate and site CA certificate under
`/etc/fundament/tls/`, which [`fundament.linux.host_tls`](linux.md#host_tls) installs and renews
before this role (an end of an xprtsec share is a `host_tls` host). One certificate per host,
server and client usage, both ends of tlshd; host_tls restarts tlshd when it changes. The export
carries `xprtsec=mtls` (`tls:mtls` for a `tls` share), the mount `xprtsec=<mode>` with
`x-systemd.requires=tlshd.service`; the model's rules are
[model/storage.md#transport-security](model/storage.md#transport-security).

The site CA signs a CRL of the host certificates the site has revoked, and the role writes it
as `/etc/fundament/tls/crl.pem`, named by `x509.crl` in tlshd's server section. The revoked serials
lie in the site, in `public/site/ca/revoked.txt`, which `fundament ca revoke --host <serial>` writes
and nothing else does; the controller signs the list from it at each run of the role (a converge of
the host), and `ca revoke --host` ends with the play `storage.nfs_crl`, which signs and installs it
on every NFS-over-TLS host at once (and on the approval broker's host where its pinned release reads it, [operate/revoke-host-certificate.md](operate/revoke-host-certificate.md)), so a revocation does not wait for a full converge. The list
covers every certificate the site CA signed for a host, the controller's own included (the online
signer, under the VPN CA, signs persons' certificates alone). It is signed with 90 days of validity
(`nfs_tls_crl_days`) and signed anew at a run with fewer than 30 left; a list past its end
alerts (`CrlExpiring` before, `CrlStale` after, [observability.md](observability.md#certificate-expiry)). The controller keeps
no ledger of the host certificates it signed: the serial to revoke is read off the host
(`openssl x509 -in /etc/fundament/tls/host.pem -noout -serial`, in hex; the command takes it in
decimal). A revocation stays in the file: an entry whose certificate has expired is harmless.
Persons' VPN certificates are under the VPN CA, which tlshd does not trust.

| OS | ktls-utils | `x509.truststore` | `x509.crl` |
|---|---|---|---|
| `ubuntu-26.04-server` | 1.3.0 (universe) | read | read, in the server's section ([hand check](#hand-check-a-2604-nfs-server-refuses-a-revoked-client-certificate)) |
| `debian-13`, `debian-13-proxmox` | 1.0.0 | read | not read |
| `ubuntu-24.04-server` | 0.9 | not read: the system trust store, at both ends, which its unit hides | not read |
| `debian-12`, `ubuntu-22.04-server` | no package | | |

Read in the source of the distributions' packages (1.3.0-2, 1.0.0-1, 0.9-2build2); tlshd itself
was not run. ktls-utils reads `x509.crl` from 1.2.0 on. **Of the operating systems the catalogue
defines, only the tlshd of `ubuntu-26.04-server` reads that key: a server on any other refuses no
revoked certificate**, the list is written there all the same and tlshd ignores it without a word.
There a certificate that should no longer be trusted stays good until it expires, `host_tls_days`
(default 365) after its signature. What else holds it off is the export's client list, by address
alone: a host that `clients` names by itself, through a group or through a class can be taken out of
it and the server converged; one inside a segment's prefix cannot. A client checks no revocation of
its server on any release: the role writes the list in the server's section only.

What the list's state does at a 26.04 server (ktls-utils 1.3.0 with GnuTLS 3.8.12, read in their
sources):

| The file | tlshd |
|---|---|
| current | a client whose certificate it names is refused |
| past its `nextUpdate` | still enforced as it stands: GnuTLS reads a CRL's end only when it verifies the CRL, which tlshd does not ask for. Neither everyone is refused nor everyone accepted; revocations made since are missing, and a host that has not converged does not have them |
| missing | skipped without a word: a revoked certificate is accepted. The unit asserts the file and refuses a start or restart without it, a running tlshd whose file goes is not stopped |
| not a CRL | every handshake of the server fails |

Traps:

- Linux 6.5 or later on both ends (the handshake upcall), asserted with the kernel named.
- A client checks the server's certificate against the name it mounts: the server's names carry
  every `share_server` name, an address where the segment has no names.
- tlshd takes the system trust store, which a certificate of any public CA passes, when the file
  of `x509.truststore` is missing (ktls-utils 1.0.0 of Debian 13, 1.3.0 of Ubuntu 26.04, and
  1.4.0). A drop-in of `tlshd.service` closes that: `InaccessiblePaths=/etc/ssl/certs` leaves tlshd
  no system trust store
  ([adr/tlshd-sees-no-system-trust-store.md](adr/tlshd-sees-no-system-trust-store.md)), so a
  handshake without `/etc/fundament/tls/ca.pem` fails, also in a tlshd already running when the
  file goes; `AssertPathExists=` refuses a start or restart without the file, and the unit is then
  inactive, not failed.
- On Ubuntu 24.04, whose tlshd ignores the `x509.truststore` of `/etc/tlshd.conf` and takes the
  system trust store, the drop-in leaves it no root at all, so every handshake there fails, at
  both ends, whatever somebody added to that store by hand. A 26.04 server therefore serves no
  24.04 client over TLS.
- 26.04's tlshd still takes `/etc/tlshd.conf` where that exists, over `/etc/tlshd/config`; the role
  writes only the latter there, so a file of that name made by hand replaces the role's.
- Revocation is judged at a handshake: a connection already up stays until it ends.

### Hand check: a 26.04 NFS server refuses a revoked client certificate

Property `a_revoked_client_certificate_is_refused`; nothing of this runs in CI. It holds for the
commit it was run at. Needed: a site with an NFS share that asks for `xprtsec: mtls`; `S`, an
`ubuntu-26.04-server` host that serves it; `C`, a client of it on Debian 13 or Ubuntu 26.04 (24.04
has no handshake with a 26.04 server), whose certificate may be revoked and made anew; `M`, the
share's mount point on `C`. The site needs no `ca` service. Commands on `S` and `C` as root, the
controller's in the site checkout, whose `public/site/ca/revoked.txt` the check changes.

1. On the controller: `fundament converge --site <site> --limit S --limit C`. See: no failed task.
2. On `S`: `ls /etc/tlshd.conf`: no such file. `grep x509.crl /etc/tlshd/config` names
   `/etc/fundament/tls/crl.pem`. `openssl crl -in /etc/fundament/tls/crl.pem -CAfile /etc/fundament/tls/ca.pem -noout -verify -issuer -nextupdate`:
   `verify OK`, the issuer is the site CA, `nextUpdate` is about 90 days away.
3. On `C`: `openssl x509 -in /etc/fundament/tls/host.pem -noout -issuer -serial`: the issuer is
   the site CA. Note the serial, `<hex>`; `<decimal>` is `python3 -c 'print(int("<hex>", 16))'`.
4. On `C`: `umount` every mount from `S`, then `mount M`. See: it mounts, and
   `grep ' M ' /proc/mounts` shows `xprtsec=mtls`. `umount M` again.
5. On the controller: `fundament ca revoke --host --site <site> <decimal>`. See: `revoked
   <decimal>: written to public/site/ca/revoked.txt`, then the play `storage.nfs_crl` with
   `changed` on `S` and on every other NFS-over-TLS host, no failed host.
6. On `S`: `openssl crl -in /etc/fundament/tls/crl.pem -noout -text | grep -i <hex>`. See: the
   serial. `systemctl is-active tlshd.service`: `active`.
7. On `C`: `mount M`. See: it does not mount (interrupt it after two minutes if it hangs), and on
   `S` `journalctl -u tlshd.service --since -5min` shows the refused handshake. A mount that comes
   up is the property broken.
8. Make `C` whole: a revocation is not undone, so `C` gets a certificate of another serial. On `C`
   `rm /etc/fundament/tls/host.pem`; on the controller
   `fundament converge --site <site> --limit C`; on `C` `openssl x509 -in /etc/fundament/tls/host.pem -noout -serial`
   (another serial), then `mount M`. See: it mounts again, which also shows that step 7 failed for
   the certificate alone. Commit `public/site/ca/revoked.txt` or restore it with
   `git checkout -- public/site/ca/revoked.txt` as the site wants.

The row of the table above for a list past its end is read in the sources, not run: where a
list has really lapsed on a server (`CrlStale` firing), step 7 repeated with a client revoked
before then shows whether it is still refused.

Where an NFS server of the site is a privileged container, run it with that one as `S`. Record:
the property, the date, the commit, the OS of `S` and of `C`, whether `S` is a container, the
result.

## backup

Every entry of `backups.yml` for the host. `fundament_model.backup_plan` is the one renderer: the
settings file `/etc/fundament/backup.json` (paths and policy, no secret), preserve's file per entry
on that engine ([below](#preserve)), the monitored jobs, the sanoid sections and the collector's lists, so the host and the monitor cannot expand an entry
differently. The role installs the pinned restic for the kit's restic entries and
[preserve](#preserve) for its own, delivers each repository's key and password with
`secret_file`, pins the providers' host keys in `/etc/fundament/backup/known_hosts`, links the kit's
`fundament-backup` to `/usr/local/sbin`, [reprovisions](#preserve) every entry of preserve's and the
kit's service entries (except those of a type with a [restore point](#the-restore-point)), sets up sanoid and the status collector for ZFS sources, the restore-test register and the quota probe of a `zfs-host` provider
with a `telemetry_command`, sweeps what no entry accounts for, and hands the jobs to
`fundament.linux.monitored_job`. The units are in `operations.monitored_units`, so the failed-unit
alert sees them.

An entry whose repository holds nothing of it gets its first backup from the role `backup_seed`, not
from `backup`: it runs in phase `observe`, after every role of the service phase, because the dump of a
service entry runs the service. `backup` stays before them: it delivers the program, the settings and
the units, and for a service without a restore point it restores a fresh service, makes the repository
and the guard, and a converge that stopped before the service was installed leaves both behind. A
type with a [restore point](#the-restore-point) restores inside its own role instead. `backup_seed` asks the entry again with `fundament-backup reprovision` (or
`preserve reprovision`), which prints `seed` for an initialised instance on an empty repository and changes
nothing, so a first converge seeds, and so does a rerun after a stop. A dry run asks nothing.

A host has only what its entries need. restic is for an entry of the kit's restic engine:
zfs_send and preserve run without it, and where none is left the role removes
`/usr/local/bin/restic` and the downloads it made (a restic it did not download stays).
`fundament-backup` and `/etc/fundament/backup.json` are for any entry of the kit's, zfs_send
included, and go where every entry is preserve's.

`fundament-backup` verbs: `run`, `prune`, `check`, `verify`, `snapshots`, `restore`, `mount`,
`unmount`, `unlock`, `reprovision`, `cold-restore` ([below](#cold-restore)). The engine follows the target (restic for a repository,
zfs_send for a pool class); `engine: preserve` is stated ([below](#preserve)), and a declared one
that does not fit is refused.

An entry with a `service` source takes its dump from the service type's `restore` block: `dump` is a
command writing to stdout, or with `directory: true` one that fills the directory it is given,
`guard` a command run before the load, `load` a command given the directory the snapshot was restored
into. The sentinel and the paths are the product's, under `/var/lib/fundament`.

What lies on the host in clear text holds the service's whole data, on the root filesystem, in
directories only root enters:

| Place | Holds | Removed |
|---|---|---|
| `/var/lib/fundament/dumps/<entry>.dump` | the dump, a file or a directory | once it is in the repository, or at once when the dump command fails; a failed or killed upload leaves it until the next run |
| `/var/lib/fundament/scratch/verify-<entry>` | the newest snapshot, restored by `verify` | when the verb ends |
| `/var/lib/fundament/restore/<entry>.staging` | the snapshot a `reprovision` restores, and what `load` writes there | after the load; a failed one leaves it until the next `reprovision` clears it |

The chat server (type `zulip`, a `directory` dump): Zulip's backup writes a tar.gz of its settings,
its local uploads and a `pg_dump --format=directory`, whose data files are gzip again. restic
deduplicates next to nothing of either layer, so `fundament-zulip-dump` unpacks both and the
snapshot holds `zulip-backup/` as files (restic compresses them itself); `fundament-zulip-load`
compresses the database files again, packs the tar.gz and hands it to Zulip's `restore-backup`.
Uploads stay as users sent them: a file compressed by its format does not change between runs. A
`verify` of the entry lists the database dump:
`list_command: "pg_restore --list {path}/zulip-backup/database"`.

Room on the root filesystem: a run needs Zulip's archive beside the unpacked uploads and database,
then the database uncompressed, which is several times its size in the archive; `verify` needs the
tree once more, a restore the tree, the archive packed from it and `restore-backup`'s own unpacking
under `/tmp`. While the dump is made, Zulip also holds its work directory under `/tmp` and the
archive in `/var/lib/zulip-dump` (the zulip user's, `0700`, emptied as the dump program ends; a killed
one leaves the archive until the next dump writes over it).

### The restore point

A service type whose load needs its software (`restore: {..., restore_point: true}`: the chat server)
cannot be restored in phase storage, where the software is not installed: Zulip's `restore-backup` runs
Zulip. Its role restores it itself, at one point of its tasks: after the install, the data volume and
the uploads bind, before the first state of its own (the settings it holds, the IdP login, the
organisation, the bots). The role includes the backup role's task file `restore_point.yml`
(`tasks_from: restore_point`) with the entries of the service, kit's and preserve's, which its binding
hands it, and the backup role's own run does not reprovision those entries. The service type without
the word (the identity provider's) keeps the order of phase storage.

The guard file stays the one gate. It is made only after a load or a proven-empty bootstrap, and every
backup run refuses while it is absent, so the backup unit of a fresh chat host fails, naming the guard
file, until its restore point passed: that failed unit is the signal, and no snapshot of the empty
install is ever written. `backup_seed` prints `seed` only for an instance that is not fresh on a
repository holding nothing of the entry. A rerun tells the states apart by three things on the host:
the role's marker of a finished install, the guard file, and the staging directory.

| Stopped at | Marker | Guard | The rerun |
|---|---|---|---|
| the installer | absent | absent | the role's installed test decides ([the chat server's README](../collections/ansible_collections/fundament/edge/roles/zulip/README.md#installed-means-finished)); the restore point is not reached |
| the restore, the stop step or the load | present | absent | restores again: the staging directory is cleared, the newest snapshot restored, the load run again. `restore-backup` drops and recreates the database and overwrites the settings, so a load killed half-way is done again, not repaired |
| the guard touched, the role stopped later | present | present | nothing is restored; the role holds its settings, writes the IdP block and finds the organisation |

`fundament-zulip-load` refuses before it changes the data where the dump's Zulip version, base OS or
Postgres major differs from the host's (Zulip's restore checks none of them), naming the three values of
both; the host's server stays stopped, which the next run starts again. After a restore the model wins
where it states a value: the role writes `EXTERNAL_HOST` and `ZULIP_ADMINISTRATOR` on every run, the IdP
block and its secret, and the two push service lines; the organisation's name and owner, the secret
key, the avatar salt and the other services' passwords stay the dump's. Each filled bot slot is
checked against the restored server on every converge, and a slot whose key the server does not
know fails the run naming it ([the bots' ADR](adr/chat-server-writes-its-bots-credentials.md));
the role removes no store value. The decision:
[adr/a-fresh-service-is-restored-at-its-roles-restore-point-after-its-software-is-installed.md](adr/a-fresh-service-is-restored-at-its-roles-restore-point-after-its-software-is-installed.md).

Traps:

- A lock not had is exit 75 naming the holder, never a skip. `timeout` must exceed `lock_wait` plus
  600 s, and whatever may hold the target must hold it for less than `lock_wait`: refused at load.
- `reprovision` restores a fresh service, or aborts. It bootstraps empty only on a proven-empty
  repository: an unreachable host, a failed login, a wrong password or a lock is fatal, and a missing
  config beside surviving files is no fresh account. It restores the newest snapshot under the
  entry's own name as its tag, never another entry's, and a repository that holds snapshots but none
  of the entry's is refused, not bootstrapped. A scheduled run never initialises a repository.
- A repository without `known_hosts` fails: BatchMode refuses an unknown host. The product pins, it
  does not keyscan. `fundament check` names such a repository, and a provider still under an example
  name, before the host is provisioned
  ([model/findings.md#finding-offsite-repository](model/findings.md#finding-offsite-repository)).
- A provider's `port` (either kind, 22 where left out) is the one port of every connection the
  product makes to it: restic's and the sftp listing's ssh, preserve's `[target.sftp]`, the quota
  probe's ssh and a person's bundle. The pinned line is the one `ssh-keyscan -p <port> <host>` prints,
  `[host]:port` for another port; the product writes no line of its own.
- `backup-*` units and `fundament_backup_*`, `fundament_job_backup-*` metric files are this role's
  namespace: the sweep removes what no entry accounts for. Keep `jobs.yml` names off `backup-*`.
- `backup_writer: false` on a rehearsal or an old instance: no unit, `run` and `prune` refused. A
  repository has one writer.
- Sanoid prunes a destination by name: a new rotation drive goes into the pool class's `numbers`, and
  its pool name must be prefix plus number or it is never imported.
- One sanoid schedule per host, from the first source policy's `offset`.
- A `tree` source is read live from its path, tagged by the path, no snapshot and no group lock;
  a missing directory fails the run. It has no `verify`: nothing fixed to compare a restore with.
  A tree that is a dataset's mountpoint is refused at load; the dataset's snapshot is the source.

Not here: the provider's own setup (accounts, chroots, snapshots, authorizing the probe key); guest
backups (virt).

### Cold restore

`verify` restores where the source, its snapshot and every secret already are. The disaster case
is the other one: the source host is gone, and what is left is the repository and the store. An
entry on the kit's restic engine names a second host in `cold_restore`
([model/storage.md](model/storage.md)), and that host, with the role `fundament.storage.restore_host`,
runs `fundament-backup cold-restore <entry>` on the entry's schedule:

1. the repository opens with the store's key and password and the pinned host key, from this host;
2. the newest snapshot of each chosen source is younger than the entry's `stale_after`;
3. one small file per chosen source (a dump: the whole dump, read by the entry's
   `verify.list_command` where it has one) is restored with `restic restore --verify`, which reads it
   back against restic's stored hashes.

It proves the repository, not the source: with nothing to compare against, the entry's own
`verify` keeps that job. A run appends one line to `/var/lib/fundament/cold-restore.log` in the
restore-test log's format and ends non-zero unless something was verified and nothing failed.
The host holds its own copies of the key, the password and the host keys under
`/etc/fundament/cold-restore`, and its settings are `/etc/fundament/cold-restore.json`: it shares
no file with the backup role, so a host may be both. The job is `cold-restore-<entry>`, outside
the backup role's `backup-*` namespace, and watched by the rule pack `backup`: a failed run is
`BackupColdRestoreFailed` (30 minutes, critical) and a failed unit, one that does not happen is
`BackupJobStale`, and no series `BackupJobMetricsMissing`.

Traps: the key is the writer's (an offsite provider's account is one chroot per source), so the
host could write; the program runs read verbs only, and a read-only key is the provider's side. The
secrets reach the entry's host and this host, no other. A host that runs a backup entry of any
other engine than restic is refused at load: the backup role would remove the restic and the
program this host needs. A restic run may find the repository locked by a prune on the writer's
host and waits for it up to `lock_wait`.

**The prune forgets only its own host's snapshots.** A repository may hold another writer's
snapshots (a person's machine that writes with another program), and restic thins by host and
paths, so a `forget` without a host would thin that writer's snapshots by this host's retention.
The kit's `backup` and `forget` both pass `--host` with one value, the host's node name (what
restic records by default), so a backup and the prune that follows it name the same host. The
repack of `--prune` still covers the whole repository, which is why a repository has one program
that prunes. A dry run lists only the host's own snapshots. `restic unlock` before a prune removes
stale locks only (never `--remove-all`), so a lock another writer holds and refreshes stays.

### preserve

An entry on `engine: preserve` is run by procession's `preserve` command line instead of
`fundament-backup` and restic. It takes a `zfs`, `service` or `tree` source and a restic repository.
The engine is never a default: the word is the switch of the repository's writer
([below](#a-repository-restic-wrote)). Every entry of one repository states it, on every host, or
none does; a mix is refused at load (property `one_program_writes_and_prunes_a_repository`).

The role installs preserve from procession's Linux archive, which the site pins in `backups.yml`
per architecture, `path` (on the controller) or `url`, and the `sha256` of the archive (its
line in the release's `SHA256SUMS`):

```yaml
preserve_release:
  x86_64:
    url: https://example.org/releases/procession-<commit>-x86_64-linux.tar.gz
    sha256: <64 hex digits>
```

The file keeps procession's name (`<commit>`: its 12 characters). The controller fetches an
`url`, only where the host lacks the archive, and the host takes a copy
([linux.md#release_archive](linux.md#release_archive)): no host reaches the release's server. It
is unpacked under `/usr/local/lib/fundament-backup/preserve-<commit>/` and linked as
`/usr/local/bin/preserve` once the unpacked program is the build the archive's `SHA256SUMS`
names and `BUILD-INFO` says it has its engine (`engine-rustic`); then `preserve --version` must
run on the host. procession builds the archive on Debian 13 and for x86_64: a host with an older
glibc fails there, after the link is switched, so pin back the release that ran. Without
`preserve_release` a host with such an entry has a finding
([model/findings.md#finding-refused-input](model/findings.md#finding-refused-input)) and does not
converge.

Per entry the role writes `/etc/fundament/backup/<entry>.toml` (root, 0644, no secret), in
preserve's keys. Each unit names it:

| Unit | Command |
|---|---|
| `backup-<entry>` | `preserve run --config <file> --ledger <textfile dir>/fundament_backup_<entry>.prom --lock-wait <s>` |
| `backup-<entry>-prune` | `preserve prune <repository> --config <file> --lock-wait <s>` |
| `backup-<entry>-check` | `preserve check <repository> --config <file> --metrics <textfile dir>/fundament_backup_check_<entry>.prom --backup <entry> --lock-wait <s>` |
| `backup-<entry>-verify` | `preserve verify --config <file> --register /var/lib/fundament/restore-tests.log --lock-wait <s>`, then the register's exporter, after any outcome |

- The file's source is the entry's name for a service, the path as a plain word for each tree
  (`/var/lib/x` is `var-lib-x`) and the dataset as a plain word for each dataset (`tank/home` is
  `tank-home`); the target is the repository's name. The freshness series carry
  those, so their `target` is `<repository>`, not `restic:<repository>`, and the alert rules follow.
  The lock file is the one `fundament-backup` takes for the repository.
- At converge, before any unit exists, the role runs
  `preserve reprovision <repository> --config <file> --format json` for every such entry, a tree's
  too, waiting `read_lock_wait` for the repository's lock. It makes the repository only where it is
  proven absent. A fresh service (no guard file) restores the latest snapshot of the entry through
  the type's `guard` and `load`, or bootstraps empty on a repository that holds none; neither the
  restore nor the programs have a deadline. A service that has its guard and no snapshot is backed
  up at once, and the converge asserts that `preserve snapshots` then lists one. A dry run only
  names what it would ask.
- A repository that cannot be looked at (the provider is unreachable, a login or a host key is
  refused) fails the converge, unless every pair of the file has backed up before (a service by its
  guard, a tree by a success in its ledger): then nothing changes, and the converge goes on with a
  `WARNING:` that names the entry and the repository. A lock not had is exit 75, naming the holder.
- Unlike under `fundament-backup`, a tree takes a `verify`: one file of the latest snapshot is
  compared with the live tree.
- Refused at load: a `prune.keep` rule preserve cannot say, which would delete what it keeps (a
  count of 0, a `within` that is not restic's duration form, such as `7d` or `1y6m`, or is 0), a
  `max_repack` that is not digits with an optional `k`, `m`, `g` or `t`; a service's `verify`
  without `list_command`; a name outside `[a-z0-9][a-z0-9._-]{0,63}`; two datasets or trees of one
  entry that make one source name; a `lock_group` that is the repository's own lock file.
- What the model states reaches the file: `prune.keep` as `[target.retention]` (counts, `unlimited`
  for a count, `within` as `keep_within`), `prune.max_repack` as `[target.prune]`, the check's
  `read_groups`, the entry's `upload_limit` with the defaults' `upload_limit_hours` as
  `upload_limit_kib` and `upload_limit_hours` of the target, and `backup_writer: false` as
  `writer = false` (the host's `run` and `prune` are then refused, and it has no unit). Without
  `max_repack` a prune keeps preserve's own bound, 10 percent of the repository's size, where
  restic's `forget --prune` under `fundament-backup` repacks without one; there is no way to state
  no bound.
- The units' deadline is the one deadline of a tree and a dump; a dataset has its own,
  `dataset_timeout`, which preserve takes as `deadline` of the dataset's source.
- By hand, on the host as root: `preserve snapshots <repository> --config <file>`, and
  `preserve restore <repository> <snapshot> <path> --to <dir> --config <file>`. There is no `mount`.
- A ledger file `fundament-backup` wrote for the entry is refused by preserve: the converge of the
  switch moves it away ([below](#a-repository-restic-wrote)).

#### A repository restic wrote

The repository format is restic's: preserve opens a repository the kit's restic engine wrote as it
is, and nothing is uploaded again. What changes is the program that writes and prunes it.

- **A repository has one program that prunes.** `restic prune` beside a preserve backup is the
  unsafe direction: restic deletes at once and relies on a lock that preserve never takes. So the
  switch of the writer is one step per repository, not a gradual one: the kit's jobs for the
  repository stop and preserve writes and prunes from then on. A site does not run both on one
  repository to compare them.
- **What the admin states** is `engine: preserve` on every entry of the repository, on every host
  that has one, and `preserve_release` for each architecture of those hosts. Nothing else, and
  the entries keep their names: the converge of a host is the switch of that host.
- **Before the converge**, once per host as root, the two `find` commands of
  [the excludes file](#a-backup_excludes-file) must print nothing, or each line they print be
  put right. With `fundament converge --check` the switch is announced, `switch to preserve: the
  real run stops ...`, and nothing is stopped.
- **What the converge does** on a host, after it has installed preserve and written the entries'
  files and before it touches restic, the kit's program or anything else of the kit: for each
  entry of preserve that still has a unit running the kit's program (`backup-<entry>` and its
  prune, check and verify, found by the command in the unit file, so a rerun finds nothing),
  1. stops and disables the entry's timers, then stops its services: a run in flight gets
     SIGTERM and the unit's stop timeout, and what it had not finished is backed up again by
     preserve's first run;
  2. moves the kit's ledger `fundament_backup_<entry>.prom` of the textfile directory to
     `/var/lib/fundament/kit-ledgers/<entry>.prom` (`backup_kit_ledger_dir`), because preserve
     refuses it; the entry's freshness series are absent until preserve's first run writes its own;
  3. removes the kit's unit files and reloads systemd.

  Only then does the role reprovision, write preserve's units and start their timers, and
  `preserve run` is the first thing that writes the repository. A running unit of an entry that
  has gone from the model is stopped with the stale sweep, so a renamed entry is switched too.
- **A switch that fails** stops the converge at the step that failed. The unit files go last
  because they are what the next converge finds: a failure in step 1 or 2 leaves the kit's units
  in place, its timers already off, so that nothing writes until the next converge, which goes on
  from the same place; a failure after step 3 (in the reprovision, say) leaves neither program
  scheduled, and the next converge finds no unit of the kit, writes preserve's and ends switched.
  A repository is never left with the kit's timers and preserve's together: preserve's units are
  written after the kit's are gone, and a failed switch ends a converge before it.
- **Look at after the switch**: `systemctl list-timers 'backup-*'` lists preserve's timers
  only, `grep -l fundament-backup /etc/systemd/system/backup-*` finds no unit of an entry that is
  preserve's, and after the first scheduled run (or `systemctl start backup-<entry>`) the
  ledger's series are back and `preserve snapshots <repository> --config
  /etc/fundament/backup/<entry>.toml` lists the kit's snapshots with preserve's beside them.
- **During the switch** no job of the repository's entries runs on any host, and nobody runs
  `restic` on the repository by hand. The product does not order hosts: the converge of one host
  switches that host, so converge every host that has an entry of the repository in one go, and stop
  the `backup-<entry>*.timer` units of a host that has to wait. The one lock file of the repository
  is shared (a running kit job holds it, and preserve's run waits or ends with 75), which keeps a
  job that is running from being cut, not the timers from firing beside preserve.
- **The kit stays** for an entry that is not preserve's, and for an entry on a `zpool_class`
  target (`zfs_send`): a host that has both keeps `fundament-backup` for that alone, and preserve
  shares the entry's `lock_group` with it.

#### A zfs source

An entry on `engine: preserve` with `source: {zfs: [roots]}` is read from each dataset's newest
snapshot as the kit reads it: mounted read-only at `/mnt/restic-snap/<dataset>` (the file leaves
`mount_root` out, and preserve's default is the kit's), stored under that path with the host's own
name and the tags `<dataset>` and `snap:<snapshot>`. The path, the host name and the tags are what
restic recorded (read from the kit's code, `restic_engine.py`), so that the first run after a switch
finds the kit's last snapshot as its parent: shown on a trial machine with a real ZFS, where
preserve's first run after the switch uploaded only what had changed and its snapshot named the
kit's as `parent`.

A zfs source needs a release of procession that contains `f21ffbc9` (its fix for reading the output
of a real `zfs`; there is no tag yet). The archive of procession `8569ce705457` fails there: its run
cannot mount the snapshot, the list of snapshots reaches `mount` as one name. Shown on a trial machine
with a real ZFS 2.3.9: preserve built unpatched from `f21ffbc9` read the newest of several snapshots
and of 40 (a listing of 1879 characters), ended an undeclared child dataset with exit 3 after it had
backed up the declared one, and left a repository that `restic check --read-data` found clean.

- **One source per dataset.** The kit listed a root's datasets at each run. preserve is given each
  by name, and the file lists the root and every dataset the model has beneath it (the model
  decides, never the host). A dataset made outside the model has no source: preserve's run backs
  up every declared one, then ends **failed with the dataset named** (exit 3, the freshness
  alerts of the declared ones unchanged), and does so at each run until the converge after the
  dataset is in the model (or has been destroyed).
- A dataset the model holds beneath a root and gives no snapshot policy (a `received` one without
  `snapshots:`) fails its own pair at each run, as it did under the kit.
- The entry's `lock_group` is the sources' `group_lock`, shared with `zfs_send`; the kit's
  `dataset_timeout` is each dataset's `deadline`; the entry's `verify.datasets` is `verify_datasets`
  (datasets tested per run, rotating by quarter).
- A snapshot mount a killed run left is unmounted at the start of the next, below the file's own
  datasets only.

#### A `.backup_excludes` file

Under the kit, restic read `<root>/.backup_excludes` as its exclude file (the root is a tree's path,
a dataset's snapshot mount). preserve reads the same file with its own parser, and the two read some
lines differently:

- A line that starts with `/` was an absolute path of the file system for restic, which never
  matched anything in a backup read from `/mnt/restic-snap/...` or a path; preserve reads it from
  the source's root, so **it starts to leave out what the kit stored**.
- `$VAR` was expanded by restic; preserve expands nothing.
- A line that starts with `!` is refused.
- A file preserve takes must be a regular file owned by root, not writable by group or others,
  at most 64 KiB and UTF-8: otherwise that pair fails with `excludes-refused` and stores nothing.

Before the switch, on each host as root, two commands find them. The first lists every line preserve
reads differently or refuses (it starts with `/` or `!`, or holds a `$`), the second every file it would
not take (not a regular file, not owned by root, writable by group or others, over 64 KiB):

```
find / -name .backup_excludes -not -path '/proc/*' -type f -exec grep -HnE '^[[:space:]]*[/!]|[$]' {} +
find / -name .backup_excludes -not -path '/proc/*' \( ! -type f -o ! -user root -o -perm /022 -o -size +64k \)
```

No output from either means nothing to change. A line they list is rewritten in the file on the host
as preserve reads it (a path from the root, no `$VAR`, no `!`), and a file they list is made root's,
0644 or stricter, before the switch. A file that is not UTF-8 is not found by them: preserve names it
at its first run as `excludes-refused`.

## homes

One dataset per home under each homes parent
([model/storage.md#homes](model/storage.md#homes)). The role runs on two ends:

- On the pool's host it creates each missing home with its `refquota`, raises a live refquota the
  model states higher, and keeps the properties a stated row of the home gives it. It runs after
  the node's datasets and before its containers, whose mounts of the homes are
  `virt.lxc_container`'s.
- On the file server it looks each owner up by name and gives a home that root still owns: filled
  from `/etc/skel` while empty, then the owner, their primary group, mode 0700.

`fundament play storage.make_homes [--check]` runs all three steps between converges, and
`identity.onboard` ends with it.

Traps:

- A refquota only grows. A live one above the model's, and a home with none, stay as they are and
  are named; lowering is a hand's `zfs set`.
- A home that exists and is not mounted where the model has it fails the run: a container's mount
  of that path would hold the parent's directory, and writes there lie beneath the home.
- Named and left on the server: an account it cannot resolve yet, a home another uid owns, a path
  that is no filesystem of its own (a missing mount).
- An unprivileged container without a shifted mount cannot give a home; it names the uid it sees.
- Nothing destroys or rolls back a dataset, and no run removes a leaver's home.

## nfs_scratch

The users' scratch area on the NAS, a dataset with a `scratch` block
([model/storage.md#scratch](model/storage.md#scratch)). Phase `service`, so the export directory
(`nfs_server`, storage) and the node's dataset (`container_state_datasets`, storage, after this
table's storage rows) are in place.

On the share's server: `<export>/<login>` for every enabled person the site knows (directory,
hosted directory or local alike: the model's persons), owner the person, group their primary
group, mode 0700. Only the server makes them, never a client, and the export root is root's
0755. Each login is looked up by name, since SSSD enumerates no directory account. A person
whose account the host cannot resolve yet (a hosted directory's onboard after the row) is named
and made at the next converge. An offboarded person (`enabled: false`) has the directory removed
by the next converge: retirement follows the people lifecycle, never a timer.

On the pool's host: `/etc/fundament/scratch.json` and the kit's `fundament-scratch-quota`
(`--check` in check mode), which sets `dedup` on the dataset, the pool's `dedup_table_quota` with
dedup, and `userquota@<uid>` for the on-disk owner of each top-level directory; a uid with a quota
and no directory left has it cleared. `slow/scratch` links the kit's `fundament-scratch-exporter`,
which publishes `fundament_scratch_used_bytes` and `fundament_scratch_quota_bytes`
(`{dataset, user}`, the user the directory's name). The `nfs-server` pack alerts
`ScratchQuotaHigh` at `scratch_quota_warn_ratio` of a person's quota (default `0.9`,
`observability.yml` `packs`).

No sweep by age: deleting single files breaks a tool cache (a half-deleted package stays
"installed"). A full scratch is the person's to clean, or an operator's
`fundament play storage.empty_scratch -e person=<login>`, which empties the whole directory.

Traps:

- The quota follows the directory's on-disk owner, never a login: a pool host outside the
  directory resolves no login, and an id-shifted server container writes the id ZFS accounts.
- An unmounted dataset shows an empty mountpoint, which would read as no directories and clear
  every quota: the program refuses a dataset not mounted where the model says.
- `dedup=on` before OpenZFS 2.3 is the legacy table, unbounded and in RAM: refused before
  anything changes, naming the running version. 2.3's fast dedup is capped by
  `dedup_table_quota`.
- A scratch dataset under a zfs backup root is refused at load: restic fails on a dataset with no
  snapshot, a replica would copy it.

### What the scratch promises users

- Not backed up and never snapshotted: what is lost is lost.
- Rebuildable state only: caches, environments, build trees, downloaded models. Nothing that is
  work.
- A quota per person; an alert reaches the operators near it, and nothing deletes behind the
  user's back. When it is full, the user cleans up, or asks for the whole directory to be emptied.
- The same path on every host that mounts the homes: `/scratch/<login>`.

### Pointing tools at it

How a tool uses the scratch is the site's configuration, never the product's: a site ships its
own system configuration (a site role, or `user_scratch_environment` for the variables
`fundament.linux.user_scratch` sets, which by default point at the local `/var/tmp/<user>`). An
example only, not shipped: a package manager whose package cache and environments sit in one
dataset, so environments hard-link from the cache instead of copying, in its system-wide
configuration file:

```
pkgs_dirs:
  - /scratch/${USER}/pkgs
envs_dirs:
  - /scratch/${USER}/envs
```

Both under one person's directory: a hard link cannot cross datasets or mounts, so a cache on
local disk and environments on the scratch would copy every file.

## pack

What a part of a site travels with, sent from one host of the site onto one of the part
([operate/pack-part.md](operate/pack-part.md),
[model/part.md#what-the-pack-sends](model/part.md#what-the-pack-sends)).
No profile row: the playbook `pack_part.yml` runs it on the host that is written, and the
runner binds what is sent and both ends from the two loads (`fundament_play.pack`). The host
that is read is reached by delegation; each stream is one pipe on the controller between two
ssh sessions of the run, since the two hosts trust each other with nothing.

`tasks/main.yml` is ordered for safety: every question and every refusal first, then the sends.

- The archive: the newest `<prefix>*` directory of the source dataset with its `<sibling>` file
  (filter `newest_archive`), digested on both hosts by one pipeline over contents and relative
  paths; `tar` into `tar`; a copy whose digest differs is refused, a partial one cleared first.
- A dataset: `zfs send` into `zfs recv`, full where the target has none, else incremental from
  the newest snapshot both hold (filter `zfs_send_plan`), by the snapshot `pack_snapshot` taken
  on the source. Never `-w` and never `-p`: a raw stream would need the sender's key on the
  receiver, and what lands takes the target's properties and its own encryption, read back.
- Refused before anything changes: a target dataset, or a dataset's parent, that is not mounted,
  unlocked, encrypted and backing its path (`tasks/ready.yml`); a dataset the target holds
  without a common snapshot; one written on the target since the base (`written@<base>`, or a
  snapshot taken there), unless `pack_overwrite` names it, which alone adds `-F`.

Inputs: `pack_source`, `pack_ssh`, `pack_from`, `pack_to`, `pack_snapshot` (required),
`pack_datasets`, `pack_archive`, `pack_overwrite`, `pack_result`, `pack_again`,
`pack_source_name`, `pack_target_name`. Programs on the hosts: `zfs`, `findmnt`, `find`, `tar`,
`sha256sum`, all of the base system or the pool's.

Traps:

- With its pool locked a target's path is a plain directory of the root pool; `zfs` says what it
  mounted, `findmnt` what backs the path.
- Without `-F` the receive itself refuses a target written between the plan and the stream.
- Any byte written counts, an access time too: a dataset served with `atime` on reads as newer.
- A dataset's parent on the target is proved, since a first receive creates the dataset: a parent
  that is not mounted itself (a pool root with `canmount=off`) is refused.
- A dataset without a common snapshot is never destroyed here; the refusal names the command.
- `--check` runs every read and announces each snapshot and stream; nothing is sent.
- The run's snapshots stay on both hosts and nothing prunes them: the newest both hold is the
  base of the next increment.

## fundament-nfsd-exporter

No role: a kit program, contributed by the `nfs` service type's collector row
(`{name: nfsd, tier: slow, entry: fundament-nfsd-exporter}`), the model's generic mechanism.
`fundament.observability.node_exporter` writes the wrapper `collectors/slow/nfsd`, which runs it with
`--out <textfile dir>/nfsd.prom`. It publishes `/proc/fs/nfsd/clients/*/{info,states}` and
`pool_stats`. It replaces the source's shell script and role.

Traps: the address carries a churning port, so labels use the bare address. The client name is free
text, so it falls back to the address. The file goes when nfsd is not loaded, so alerts see absence.
Never `echo expire` into a client's `ctl` while its callback is down: the task pins the container's
PID namespace and the hypervisor needs a reset.

## The collector runner

`fundament.observability.node_exporter` owns the runner; these roles register scripts with it. The
paths, agreed with that collection and unchanged from the source:

- `/etc/node_exporter/collectors/{fast,slow}`, one executable or symlink per collector;
- `/usr/local/bin/node-exporter-run-collectors`;
- `/etc/systemd/system/node-exporter-collectors@.service` and
  `node-exporter-collectors-{fast,slow}.timer`.

Registered in `slow` by the role `backup`: `zfs-status` and `restore-test`, each a symlink to a
script under `/usr/local/bin`; by `nfs_scratch`: `scratch`, the kit's `fundament-scratch-exporter`
through `/usr/local/sbin`, in phase `service`. `backup` runs in phase `storage`, before `node_exporter` in `observe`,
so it creates the directory and asserts nothing about the runner. `slow/nfsd` is `node_exporter`'s,
from the `nfs` type's collector row; nothing here writes it. The textfile directory is
`host_kit_textfile_dir`, bound.

## Metric names

Renamed from the source, and what the `zfs-backup` rule pack and dashboard read:

| Source | Here |
|---|---|
| The provider-named `*_account_present`, `*_account_used_bytes`, `*_account_quota_bytes` | `offsite_account_present`, `offsite_account_used_bytes`, `offsite_account_quota_bytes` |
| The provider-named `*_total_used_bytes`, `*_total_available_bytes` | `offsite_total_used_bytes`, `offsite_total_available_bytes` |
| The provider-named `*_quota_last_run`, `*_quota_last_success` | `offsite_quota_last_run`, `offsite_quota_last_success` |
| The product-prefixed backup, check and job families | `fundament_backup_*`, `fundament_backup_check_*`, `fundament_job_*` |
| The product-prefixed restore-test families | `fundament_restore_test_last_success_timestamp`, `_entries`, `_malformed_lines` |

Unchanged: `nfsd_*`, `zfs_dataset_*`, `zfs_pool_*`. New with `nfs_scratch`:
`fundament_scratch_used_bytes`, `fundament_scratch_quota_bytes`,
`fundament_scratch_exporter_run_timestamp_seconds`. A pair's `target` label is `<kind>:<name>`
(`restic:<repository>`, `zpool_class:<class>`). The run of an entry on a repository labels its
`fundament_job_*` series `offsite_provider=<provider>`; the scrub series of a rotation pool carry
its entry's `target`. The quota unit is `fundament-offsite-quota.service`.

## What a site provides

| Where | What | Needed for |
|---|---|---|
| `storage.yml` `pools.<key>` | `host`, `key` (`file`, `prompt`, `none`); optional `name` (the on-host name, ZFS's grammar; the key stays a slug) | Every pool |
| `pools.<key>.layout` | `vdev`, `drives` (`/dev/disk/by-id/` paths) | A pool the product creates |
| `pools.<key>.options`, `properties` | `ashift`; `sync`, `recordsize`, `compression`, ... | Optional, over the role's defaults |
| `storage.yml` `snapshots` | Policies, with a `snapshots:` on the pool or dataset | Required on every zfs backup root |
| `datasets.<path>.backup` | `true` on what is backed up | Sources; the rest counts as ignored |
| `datasets.<path>.homes` | `quota` per home, a size | A homes parent; a share mounted at `/home` names it |
| `datasets.<parent>.mounts` | The parent at the share's export on a container server, whole | The homes' way to the server |
| `datasets.<path>.scratch` | `quota` per person; `compression`, `dedup`, `dedup_table_quota` | A scratch area; a share of it with `mount.path: /scratch` on the homes' classes |
| `observability.yml` `packs.nfs-server` | `scratch_quota_warn_ratio` | Optional, default `0.9` |
| `shares.<name>` | `service`, `export`, `clients`, `sec`; `dataset`, `options`, `owner`, `group`, `mode`, `xprtsec` | Every NFS share |
| `public/site/ca/x509.pub` | The site CA every site has; the gate generates `site/ca/x509`, commit `public/site/ca/` | An `xprtsec` share (`mtls` closes a plain `sec: sys` share on a site without a directory) |
| `shares.<name>.export` | The dataset's mountpoint where the serving host is the pool's own; no mount row onto it | A share served from the pool host |
| `entries.<name>.source` | `{tree: [absolute paths]}`, none a dataset's mountpoint | What is no dataset: read live |
| `shares.<name>.mount` | `path`, `classes`, `options` | A share a class mounts |
| `services.yml` | An `nfs` service with one provider host and a segment | Every NFS share |
| DNS | The provider's name resolves on its clients | `nfs_client`, checked at apply time |
| `identity.yml` | The realm with a server, FQDNs for provider and server | A share with `sec: krb5*` |
| Admin ticket on the server | At `nfs_server_admin_ccache`, by hand, once | The first `nfs/` principal |
| Hosts' classes | A class named by `shares.<name>.mount.classes` | A client mount |
| `backups.yml` `entries.<name>` | `host`, `source`, `target`, `schedule`, `timeout`, `stale_after` | Every backup |
| `entries.<name>.prune`, `check`, `verify` | `schedule`, `timeout`, `stale_after`; `keep`, `read_groups`, `datasets`, `list_command` | A scheduled verb |
| `entries.<name>` | `engine` (`preserve`: [backup](#preserve)), `lock_group`, `upload_limit`, `runbook`, `cold_restore` ([Cold restore](#cold-restore)) | Optional |
| `entries.<name>.prune` | `keep` (counts, `unlimited`, `within` as `7d` or `1y6m`), `max_repack` (`50G`) | Optional; the kit passes both to restic, preserve takes them as its retention and `[target.prune]` |
| `backups.yml` `preserve_release.<architecture>` | `path` or `url`, and `sha256`, of procession's Linux archive ([preserve](#preserve)) | A host with an entry on engine preserve |
| `backups.yml` `defaults` | `lock_wait` and the other waits, `upload_limit_hours` as `<start>-<end>` | Optional, over `backup_plan.DEFAULTS` |
| `repositories.<name>` | `provider`, `path`, `known_hosts` (the box's host key line, `ssh-keyscan -p <port> <host>`, recorded by the operator; the product pins and never scans) | Every restic target |
| `repositories.<name>.account` | The login | Required unless the provider states `account` |
| `pool_classes.<name>` | `prefix`, `numbers`, `retention`; a pool per number to create or load keys | A local replica |
| `site.yml` `providers.<name>` | `type: offsite-backup`, `kind`, `host`; `admin_login`, `dataset`, `accounts`, `snapshot_ttl`, `telemetry_command`, `port` (1 to 65535, 22 where left out, of either kind: the one place every connection to the provider reads), `account`, `person_backups` ([a person's Mac backup](model/storage.md#a-persons-mac-backup)) | The repository's provider, the quota probe |
| Provider side | The repository key's public half authorized; the probe key under its forced command | By hand or the provider's setup: no product step |
| Service type `restore` | `dump` writing to stdout (`directory: true`: filling the directory given), `guard`, `load`, `restore_point: true` where the type's role restores it ([the restore point](#the-restore-point)) | An entry with a `service` source |
| Store | `host/<host>/zfs-key-<pool>`, `site/backup/<repo>/key`, `site/backup/<repo>/password`, `site/provider/<name>/probe-key` | Generated by the gate; import an existing pool key and repository password before the first converge, or the host's differing key fails |
| Typically per host (any level may) | `nfs_server_threads`, `nfs_client_extra_opts`, `backup_writer` | Optional |
