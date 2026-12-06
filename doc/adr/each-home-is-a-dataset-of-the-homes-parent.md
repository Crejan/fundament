---
id: each-home-is-a-dataset-of-the-homes-parent
title: Each home is a ZFS dataset of the homes parent with its own refquota, made from the person rows
date: 2026-12-06
status: accepted
---

# Each home is a ZFS dataset of the homes parent with its own refquota, made from the person rows

## Context

A site marks one dataset per pool host as the parent of the homes (`homes: {quota}`) and mounts
the homes share at `/home` on the classes people work on. As the product read on 2026-12-04,
before anything of this record was built:

| Piece | Before |
|---|---|
| a person's home | no step made one, neither converge nor onboarding |
| the homes quota | shown in the user guide, applied nowhere |
| the homes share | could name no dataset; the load asked for no mount of the parent |
| the export root | `nobody:nogroup` 0755 unless the share stated an owner |
| the user guide's "Kept" for `/home` | for a share without a dataset, that of the one homes parent its server could mount, mounted or not |
| the snapshot primer | walked the snapshots below the export, and failed where it found none |
| a person's directory on a server | made for scratch only, from the model's persons |

Measured on a scratch copy of a hosted-directory site whose file server is a container, modelled
with a homes parent and a homes share without a dataset, at commit `5fe3beed`: it loaded, the
server got no mount of the parent, `/home` there was a directory of the container's root
filesystem, and the user guide stated the parent's snapshots and off-site backup for every home.

So a site built from scratch could not give a person a writable home that is capped, snapshotted
and backed up, and its guide said it had one.

## Decision

The operator decided on 2026-12-06. Their words, with the names and values of sites replaced in
brackets:

> Q2 a, in the form of [the first site]: [the site on a hosted directory] keeps persons.yml
> exactly as [the first site] does (given, family, mail, profile, keys per person);
> doc/model/people.md already allows such rows on a hosted-ldap site, and identity.onboard
> writes them to the provider. Homes, scratch and everything else derive from those rows as at
> [the first site]. [...] hosts still read accounts live from Google Secure LDAP, but the site
> keeps its people in the model

> The homes themselves as at [the first site], not as the draft says: one ZFS dataset per person
> under the homes parent (`[homes parent]/<login>`) with its own refquota, quotas only grow, the
> parent mounted into [the file server], [the file server] exports /home ([the source lab's pages
> on storage and on a person joining]; there the onboarding makes the dataset on the pool host
> and chowns it once SSSD resolves the user). Not a directory with defaultuserquota. Change the
> draft to that before it is built; the line for [that site]'s own datasets then goes, every
> person has one. The rest of its list stands (no converge changes or removes a leaver's home,
> the share names the parent, the site writes the mount line).

What that decides:

- **A home is a dataset**, `<homes parent>/<login>`, with a `refquota` of its own. No directory
  in the parent, no `defaultuserquota`, no `userquota` for homes.
- **Quota.** `homes.quota` is the refquota a new home gets; a person's `quotas.home`, or their
  profile's, is that person's. The product raises a live refquota to what the model states and
  never lowers one.
- **The list** is the person rows of `persons.yml`, on every kind of site, a hosted directory
  included. A site on a hosted directory keeps a row for everyone who gets a home; scratch
  directories come from the same rows.
- **The parent reaches the server** because the homes share names it and the site writes the
  parent's mount row:

```yaml
# storage.yml
datasets:
  tank/homes:
    parent: true
    homes: {quota: 50G}
    backup: true
    mounts: [{host: files, path: /home}]    # none where files is the pool's host
shares:
  homes:
    service: files
    dataset: tank/homes
    export: /home
    # clients, sec, options as before
    mount: {path: /home, classes: [workstation]}
```

- **Offboarding ends access, never data.** No converge changes or removes a leaver's home;
  removing it is a hand's, when the site's retention allows
  ([../operate/offboard-person.md](../operate/offboard-person.md)).

### What the build chose

The operator's words leave these open. They are the build's choices, not the operator's.

#### Who makes a home, and when

The converge of the pool's host makes each missing home (role `storage.homes`), and
`identity.onboard` ends with the play `storage.make_homes`, which runs the same tasks: datasets, the
containers' mounts, the owner on the server. The converge covers a rebuilt server, a local site
and a person who never went through the play; the play spares a new person the wait. The pool's
host and a container's node converge before their guests, so one converge makes, mounts and
gives a home where the account already resolves on the server.

#### How a home reaches a file server that is a container

Every container the parent is mounted into gets, below each such mount, a derived mount row per
home (`<mount path>/<login>`, read-only as the parent's). The site writes the parent's row only.

- A mount of the parent alone would not do: Proxmox binds a mount's source without what is
  mounted below it, so the parent's bind carries no home.
- Proxmox mounts a guest's `mpN` in number order, so a home needs a higher number than the
  parent's mount, or the parent hides it at the next start. A new mount takes the lowest free
  number between those above and below its path; a held or pinned number on the wrong side is
  refused, with the `pct set -delete` that frees it.
- Proxmox adds a new mount point to a running container, so a new home needs no restart. A
  parent mount added above homes a container already holds hides them until its next start,
  and the run says so.
- A guest holds at most 256 mounts, which caps the homes of a container server.
- A home mount keeps its number as every mount does; no site pins a slot to keep homes low.

The node refuses a home that exists and is not mounted where the model has it: a bind of that
path would give the guest the parent's directory.

#### Who owns a new home

The file server sets it, through its mount, with the account looked up by name: the pool's host
need not resolve a directory's accounts, and a hosted directory's rows state no uid. A home root
still owns is filled from the server's `/etc/skel` while it is empty, then given to the account,
its primary group, mode 0700. Left and named: an account the server cannot resolve yet (the next
run gives it), a home another uid owns (never changed), and a directory on the export's own
filesystem (the home's mount is missing; nothing is written there). The server's root must own
the dataset's root: a privileged container or the pool's own host. An unprivileged container sees
another uid there and names it.

#### The list also holds accounts with a home under the share

Beside the enabled persons, every service or shared account whose `home` lies directly under the
path a share of the parent is mounted at has a home, named as that path's last element and owned
by the account, with the parent's `homes.quota`. The draft's list, which the operator chose as
Q2 a, said so. A local site's file server gets those accounts.

#### Quotas

A home's quota is a size such as `50G`; the load refuses another. A live refquota above the
model's stays, and so does an absent one, since setting any would lower it; both are named, the
second with the command for a hand. A stated dataset row of a home states no `quota`: it has one
home, the person's or the parent's.

#### Datasets that exist, and stated rows

A home is found by its name, `<homes parent>/<login>`: an existing one is used as it lies, its
properties and content untouched. A site writes a row of that name only for what the home has of
its own: properties (a mountpoint other than the one below the parent), further mounts, its
snapshot policy, `received`. The role `storage.homes` creates such a row's dataset, with its refquota; the
node's dataset role does not.

#### Received homes and parts

A `received` row is never created, sized, owned or written. In a part, each login of the part's
`homes` is a received home, with or without a row; a login that has no home there (not an enabled
person or such an account) is refused. A part may list the homes share under `shares`: it brings
the share, and neither the pack nor the build takes the parent's content as a share's.

#### The export

The load refuses a share mounted at `/home` that names no dataset with a `homes` block, and a
container server whose mount of the parent at the export is missing or only of a subdirectory.
An NFS export of a homes parent carries `crossmnt`, and a share stating `crossmnt: false` is
refused: without it a client sees, and writes into, the empty directory beneath each home. The
export root defaults to `root:root` 0755, as a scratch export's.

#### "Kept", snapshots and the primer

The parent's snapshot policy and backup cover its homes, children of it: sanoid takes the backup
source with what lies below, and the backup reads each dataset of it. A received home in a tree
snapshotted whole is left alone, with a row or without; below a backup source it is snapshotted
with the rest, as any received row there is. The user guide's "Kept" for `/home` is
that of the share's dataset; its guess for a share naming none is deleted. The snapshot primer
walks the parent's snapshots and each home's, and passes over a dataset with none.

#### A site whose homes exist as datasets

At its repin it names the parent in the homes share and writes the parent's mount row
([../operate/repin.md](../operate/repin.md)). Homes below the parent with the model's names and
mountpoints need nothing more. A container that already mounts homes at numbers too low for the
parent's new mount is refused with the commands that free them; mounts at other paths than
`<mount path>/<login>` are named and left.

## Consequences

- A site's homes share names its parent, and a container server gets the parent by a row. A site
  that has neither no longer loads until it writes both.
- Every enabled person gets a dataset on every homes parent of the site, and a mount into every
  container a parent is mounted into.
- A person gets a home at the converge, or `storage.make_homes`, that follows their row; its owner once
  their account resolves on the server. Until then it is root's, 0755, and they cannot write it.
- On a hosted directory a person only at the provider logs in and has no home.
- A leaver's home stays mounted and exported, owned by a uid no one else is given. Its mount in a
  container is then named as not in the model, and left.

What this does not solve:

- **Retention.** Nothing says when a leaver's home is due.
- **A home's content and mode** are the person's once given; the product repairs neither.

### Not verified

Nothing was run on a host. Read in Proxmox's source and not run: that a bind carries nothing
below it, the order of mounting, and the addition of a mount to a running container. Not tried:
the lookup of a directory's accounts on a server, `crossmnt` over home datasets through a
container, and the snapshots of a home seen through its mount and through NFS. NFS reaching into
a child dataset's visible `.zfs` has once deadlocked ZFS on one installation; a site that shows
`snapdir` on its homes should watch its first week.
