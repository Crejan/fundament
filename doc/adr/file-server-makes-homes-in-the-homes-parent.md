---
id: file-server-makes-homes-in-the-homes-parent
title: The file server makes each person's home as a directory of the homes parent, from the site's person rows
date: 2026-12-04
status: proposed
---

# The file server makes each person's home as a directory of the homes parent, from the site's person rows

## Context

A site marks one dataset per pool host as the parent of the homes (`homes: {quota}`) and mounts
the homes share at `/home` on the classes people work on. The context describes the product as
read on 2026-12-04, before anything of this record was built; "today" means that state.

### What the product has today

| Piece | Today | Where |
|---|---|---|
| a person's home | no step makes one, neither converge nor onboarding | [../model/storage.md#pools-and-datasets](../model/storage.md#pools-and-datasets), [../operate/add-person.md](../operate/add-person.md) |
| the homes quota | shown in the user guide, applied nowhere | `profile_quotas` in `python/model/src/fundament_model/people.py` |
| the homes share | may name no dataset; the load asks for no mount of the parent | `check_storage` in `python/model/src/fundament_model/load_storage.py` |
| the export root | `nobody:nogroup` 0755 unless the share states an owner | `share_rows` in `python/model/src/fundament_model/bindings.py` |
| the user guide's "Kept" for `/home` | for a share without a dataset, that of the one homes parent its server could mount, mounted or not | `share_dataset` in `python/cli/src/fundament_cli/doc/users.py` |
| the snapshot primer | walks `<export>/*/.zfs/snapshot/*/`, so child datasets only | the unit `fundament-home-snapshot-primer` of `nfs_server` |
| a person's directory on a server | made for scratch only, from the model's persons | [../storage.md#nfs_scratch](../storage.md#nfs_scratch) |

Measured on a scratch copy of a hosted-directory site whose file server is a container, modelled
with a homes parent and a homes share without a dataset: it loads, the server gets no mount of
the parent, `/home` there is a directory of the container's root filesystem, and the user guide
states the parent's snapshots and off-site backup for every person's home. What is written under
`/home` lies in neither. The site has no person row, so no scratch directory is made either.

`nfs_scratch` reads the whole password database (`getent passwd` without a key) and treats a
login it does not find there as unknown to the host. `ldap_client` writes `enumerate = false`,
and the client of the site's own directory leaves SSSD's default, which is the same: no
directory account is listed. Read in the role, the template and Ansible's `getent` module; not
run on a host.

### The problem

The model has the parent, the quota and the share, and makes no home. A site built from scratch
cannot give a person a writable home that is capped, snapshotted and backed up, and its guide
says it has one.

## Decision

Proposed, not decided. Nothing is built.

### The shape of a home

| | A: a directory in the parent, a user quota | B: a child dataset per person |
|---|---|---|
| Quota | per uid, over everything the uid owns in the parent; enforcement may lag by seconds | `refquota` per home |
| Snapshots | of the parent: one person's files are copied out of `/home/.zfs/snapshot/<name>/<login>`; no rollback of one home | per home |
| A new person | a directory | a dataset on the node, its owner set there or on the server, and a mount row into a container server |
| A container server | one mount, one export | one mount number per person; a child created later does not reach a running container's bind mount ([../model/storage.md#scratch](../model/storage.md#scratch)) |
| Sent to a part | only a home that is a dataset of its own | every home |
| Renders | the server gets a list of homes to make; the node a quota on the parent | the node gets a derived dataset per person, the container a derived mount per person |

**Recommended: A**, the shape of the scratch, one for a server that is a container, a VM or the
pool's own host. A site that needs one person's home as a dataset states it
([below](#a-home-with-a-dataset-of-its-own)).

### The quota

| | A: the parent's `defaultuserquota` | B: `userquota@<uid>` per directory, set by the scratch's quota program |
|---|---|---|
| When a new home is capped | from its first byte | at the node's next converge after the server made the directory; a node converges before its guests ([../model/roles.md#tiers](../model/roles.md#tiers)), so not in the run that makes it |
| Needs | OpenZFS 2.4 or later on the pool host | any supported version |
| Renders | one more property of the homes parent | settings and a program run on the node |

**Recommended: A**: a ZFS property in place of a walk. `homes.quota` becomes the parent's
`defaultuserquota`; an older OpenZFS is refused at converge, naming the running version. A quota
a profile or a person row states (`quotas.home`) is set as `userquota@<uid>` by the quota program
for the owner of the directory of that name, and one the model no longer states is cleared; until
the node's next converge the default holds. The parent's own `quota` still caps the sum.
[OpenZFS's page for 2.4.0](https://raw.githubusercontent.com/openzfs/zfs/zfs-2.4.0/man/man7/zfsprops.7)
says the default applies to each user for whom no quota of their own is set; its entry says
nothing on root or on child datasets. Not tried.

### Who makes it, and when

| | A: the file server, at its converge | B: onboarding | C: the first login on a client |
|---|---|---|---|
| Covers | every entry of the list, a rebuilt server and a hand-removed directory included | only persons who go through the play; a local site has none | everyone who logs in |
| Needs | the account resolvable on the server | a task of the play on the server | a client's root that may write the export root: no `root_squash`, so root on any client owns every home |
| Renders | a role input on the server | a new step in `identity.onboard`, and a second way for a local site | `pam_mkhomedir` on the clients and a changed export |

**Recommended: A**, as the scratch. Onboarding stays unchanged; a home follows at the next
converge of the server.

- The server makes `<export>/<login>` where it is missing: owner the person, group their primary
  group, mode 0700, filled from the server's `/etc/skel`. It never makes one from a client.
- An existing directory is never changed: not its mode, not its content, not its owner. One that
  another uid owns is named by the run.
- Each login is looked up by name. A login the server cannot resolve yet is named and made at a
  later converge. The scratch directories are looked up the same way.
- The export root of a share of a homes parent defaults to `root:root` 0755, as a scratch
  export's does, so only the server makes entries there.
- The server's root must own the dataset root as the guest sees it: a privileged container, a VM,
  the pool's own host, or a mount row with `shift`.

### Where the list comes from

| | A: the person rows of `persons.yml` | B: the server asks its directory for the members of the groups admitted where the share is mounted | C: the controller reads the provider at converge |
|---|---|---|---|
| Directory and local sites | the rows they have | a second rule beside the rows | the same |
| Hosted directory | a row for everyone who gets a home; memberships stay at the provider | no rows | no rows, a provider credential in every converge |
| A person made at the provider only | no home until a row exists | a home at the server's next converge | the same |
| A leaver | `enabled: false`; the scratch directory goes | absence from an answer cannot be told from a failed read, so no scratch directory is removed without a row | the same |
| A quota of one person, the generated pages, `check` | in the model | not in the model | not in the model |
| Costs | rows to keep; the secret slots a row derives (the initial password, and what the profile's deliveries add) | a program that reads group members on a host | the credential, the failure rules |

**Recommended: A**, for homes and scratch alike. It is the list the scratch reads today, the row
already carries `enabled`, `left` and the quota, and a person made at a provider without a row
has no account the product derives ([person-name-is-the-login](person-name-is-the-login.md)).
On a hosted directory a row stays optional: it is what gives a person a home and a scratch
directory.

On the list: every enabled person, and every active account whose `home` lies directly under
the path the share is mounted at, the directory named as that path's last element. On a local
site the server holds those accounts too.

### How the parent reaches the server

| | A: the homes share names the parent, and the site writes the mount row | B: the product derives the mount from the share | C: as today, with a finding |
|---|---|---|---|
| The site states | `dataset` on the share, `mounts` on the dataset | `dataset` on the share | nothing |
| Rule | every share with a dataset: mounted at the export by a row, or native on the pool's own host | a mount row no site writes, for this one dataset | none |
| A homes share whose server has no such path | refused at load | cannot be written | listed by `check` |

**Recommended: A.** A share mounted at `/home` names a dataset with a `homes` block; the load
refuses one that does not. The existing rule then refuses a container server without the mount:
tried on the scratch copy, a homes share that names the parent without the row is refused with
"dataset ... is not mounted at /home on ...", and with the row it loads and the server gets the
mount. The load admits a share without a dataset only where it
is not mounted at `/home`. A server whose homes lie on no ZFS pool cannot be modelled; none is
known. Shares mounted below `/home` are not touched by the rule. A part of a site states the
same for its own server.

```yaml
# storage.yml
datasets:
  tank/data/homes:
    parent: true
    homes: {quota: 50G}
    backup: true
    mounts: [{host: files, path: /home}]    # none where files is the pool's host
shares:
  homes:
    service: files
    dataset: tank/data/homes
    export: /home
    # clients, sec, options as before
    mount: {path: /home, classes: [workstation]}
```

### A home with a dataset of its own

A dataset `<homes parent>/<login>` for a login of the list: a home received from another site, one
that is to travel to a part, one a site wants rolled back by itself.

| | A: the row is the home; the server only gives a new dataset to its person | B: the row is left alone entirely | C: refused, every home is a directory |
|---|---|---|---|
| A received home | untouched | untouched | cannot be modelled |
| A new dataset the node creates | owned by the person after the server's converge | stays root's until a hand changes it | cannot be modelled |
| Renders | the login leaves the list of directories to make | the same | no part receives or sends a home |

**Recommended: A.**

- Its quota, snapshots, backup and mount are its row's. The product makes no directory in the
  parent for that login.
- Where the server is a container, the load requires the mount row at `<export>/<login>`.
- A `received` home is never created, chowned or written: a write there would count as one since
  the last receive.
- For a dataset that is not `received`, the server gives its root to the person (owner, group,
  0700) while root still owns it, and refuses where the path is no mount on the server: the
  directory under a missing mount is the parent's.
- A directory in the parent that root owns and no row explains is left and named: it may be the
  mount point of a child the model does not state. The product discovers none.
- A part's `homes` entry for a login whose home is no dataset of its own in the site is refused:
  the pack sends datasets.

### Offboarding

| | A: the home stays; removing it is a hand's | B: a play removes one leaver's home when the operator runs it | C: the converge removes it after `retention_days` |
|---|---|---|---|
| Deletes data without a person deciding | never | never | yes |
| Renders | the leaver leaves the list of homes to make | a playbook | a removal list in the server's binding |

**Recommended: A.** Offboarding ends access, never data
([../operate/offboard-person.md](../operate/offboard-person.md)). No converge changes or removes a
leaver's home, unlike their scratch directory, which holds rebuildable state only. The offboard
page names the directory, and a home dataset's row, as what the operator removes by hand when the
site's retention allows. `retention_days` stays a number no step reads. A retired uid is never
handed out again, so a home left behind passes to nobody.

### "Kept" and the snapshot primer

| | A: from the share's dataset alone | B: keep the guess for a share without a dataset, only where a row mounts the parent or a child | C: "not stated" for every home |
|---|---|---|---|
| Guide and host page | the parent's words, since the load holds the share to a mounted or native parent | words for a share that names nothing | a site that backs its homes up cannot say so |
| Renders | the fallback in `share_dataset` is deleted | the fallback grows a condition | the line changes everywhere |

**Recommended: A.** A share that names no dataset says "not stated". A home with a dataset of its
own under a backed-up parent got the parent's words on the scratch copy; one whose row states
another keeping is not named in a profile's page, which names no login.

The primer walks the snapshots of the parent, `<export>/.zfs/snapshot/*/`, where the homes that
are directories lie, and those of each home dataset the model mounts under it. A dataset with no
snapshot yet is no failure. Today's pattern finds nothing under plain directories, and the unit
would fail.

### A site whose homes already exist as datasets

An adopting site keeps them by stating, before the first converge of this form:

```yaml
datasets:
  tank/data/homes:
    parent: true
    homes: {quota: 50G}
    backup: true
    mounts: [{host: files, path: /home}]
  tank/data/homes/ada:                       # one row per existing home dataset
    quota: 50G                               # its live refquota
    mounts: [{host: files, path: /home/ada}]
```

- The rows come from the node's list of datasets; the product reads none.
- Not `received`: that marks a home that arrives by `zfs send`. An adopted home is the site's
  own, and the converge keeps its properties.
- A row states `properties.mountpoint` where the live dataset's differs from the one below the
  parent, or the converge moves it.
- A mount the container holds today keeps its number.
- The parent's mount is new on that server and the children's lie below it. Whether the
  hypervisor mounts the parent first whatever the numbers are, and what a running container shows
  until its restart, is not verified: it is a hand check on that site before the converge.
- New persons get directories in the parent; nothing is converted.

### What the product builds

The load rules (a share mounted at `/home` names a homes parent; a home dataset's mount row on a
container server; a part's `homes` entry that is no dataset); the list of homes as a bound input
of the server, with the logins that have their own dataset; the role that makes them, beside or
as one with the scratch's server half; both looking accounts up by name; `defaultuserquota` on
the homes parent with its version refusal, and the per-person quotas in the quota program; the
export root's default owner; the accounts on a local site's server; the primer's paths; the
guide's fallback removed; the pages [../storage.md](../storage.md),
[../model/storage.md](../model/storage.md), [../model/people.md](../model/people.md) and the add
and offboard tasks.

## Consequences

- A site's homes share names its parent, and a container server gets the parent by a row. A site
  that has neither no longer loads until it writes both.
- A person gets a home at the converge of the file server that follows their row and their
  account. Until then they have none; with `pam_mkhomedir` off where `/home` is a share, no
  client makes one.
- On a hosted directory the site keeps a person row for everyone who gets a home. A person only
  at the provider logs in and has no home.
- On a hosted directory a row needs no key and no uid to give a home; what else it needs comes
  with its profile, a mail for a delivery that addresses persons by mail.

What this does not solve:

- **The userquota is per uid.** Files a person owns anywhere in the parent count, a directory
  shared with others included. A client's `df` is not expected to show a user quota.
- **A single home cannot be rolled back.** Files are copied out of the parent's snapshots.
- **A home's content and mode** are the person's once made; the product repairs neither.
- **Retention.** Nothing says when a leaver's home is due.

Not verified: nothing was run on a host. Not tried: `defaultuserquota` and its behaviour for
root and child datasets, a user quota through NFS, a parent's snapshots seen through the
container's mount and through NFS, nested home mounts in a running container, and the lookup of
a hosted directory's accounts on a server. Measured on scratch copies of a site's model with the
product at commit `5fe3beed`: today's bindings, the refusal without the mount row, the load with
it, one person row on a hosted directory, and home datasets below a mounted parent. The rest is
read from the code and the pages.
