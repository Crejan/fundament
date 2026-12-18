---
id: a-persons-mac-backup-at-an-sftp-box-has-an-account-the-provider-named-in-the-persons-row
title: A person's Mac backup at an sftp-box provider has an account the provider named, stated in the person's row
date: 2026-12-18
status: accepted
---

# A person's Mac backup at an sftp-box provider has an account the provider named, stated in the person's row

Accepted on 2026-12-18 by the mayor, as working out the operator's direction of that day (a person's Mac backs up to a site's hosted storage box).

## Context

A site's people's Macs are backed up to the site's own off-site target
([A person's Mac backup](../model/storage.md#a-persons-mac-backup)). Today only a provider of
kind `zfs-host` may state `person_backups`, and it states the account as a function of the login
(`mac-{login}`), because the provider's administrator makes the account, its dataset and its
quota there. A site whose target is a provider of kind `sftp-box` (a hosted storage box, reached
over SFTP, with no ZFS host the site administers) is refused: "only a zfs-host provider holds an
account per person". The bundle's `backup` object does not need ZFS: host, port, user, path,
host key and the two freshness limits, which `pledge` reads as it is
([approvals.md#a-persons-machine](../model/approvals.md#a-persons-machine)). That object and its
formats stay as they are; this ADR changes only what the model accepts and derives for it.

What the documentation of one such provider says (Hetzner's Storage Box, read on 2026-12-18;
where it is silent, the line says "not stated"):

- Sub-accounts: "Via Hetzner Console, you can add additional users which will be sub-accounts",
  at most 100 per box, named `uXXXXX-subX` in the documentation; whether the number or the name can
  be chosen is not stated. ([General](https://docs.hetzner.com/storage/storage-box/general/),
  [Access overview](https://docs.hetzner.com/storage/storage-box/access/access-overview/))
- Confinement: "The main user has complete access to all directories, including all sub-account
  directories. Sub-accounts have access to their own sub-directory only." A sub-account's directory
  can be set read-only: it can then download and not upload or delete. Which protocols a single
  sub-account has on is not stated; the documentation switches a protocol on for the box.
  (General)
- Keys: port 23 takes the standard OpenSSH key format and the types "RSA, ECDSA, ED25519,
  ED25519-sk, ECDSA-sk"; "Each sub-account requires its own `authorized_keys` file in the
  sub-account's directory" (`.ssh/authorized_keys`). That ECDSA means P-256, that a main account
  may write a sub-account's file, and that `ssh -s sftp` works on port 23 are not stated: the
  documentation says port 22 is "only SCP and SFTP" and lists SFTP on port 23. Port 23 has "no
  full shell", with a list of commands (`ls`, `df`, `du`, `rm`, `mv` and a few more), and only
  `/home/` is writable. (General,
  [Add SSH keys](https://docs.hetzner.com/storage/storage-box/backup-space-ssh-keys/),
  [SSH, rsync, Borg](https://docs.hetzner.com/storage/storage-box/access/access-ssh-rsync-borg/))
- Quota: none per sub-account is stated: "all sub accounts use the storage space of your Storage
  Box". The only control per sub-account is the read-only directory.
- Snapshots: per box, in `/.zfs/snapshot` (`/home/.zfs/snapshot` on port 23), taken by a plan
  the box's owner sets in the Console ("daily, weekly or monthly, at a specific time") or by hand;
  at the slot limit "the oldest snapshot will automatically be deleted"; manual ones are never
  deleted by the box. "It is not possible to write to the `/.zfs` directory or its subfolder", so
  nothing over SSH or SFTP deletes a snapshot. The Console can hide the directory. Whether a
  sub-account sees snapshots of its own directory, and the number of slots of the automatic plan,
  are not stated. ([Snapshots](https://docs.hetzner.com/storage/storage-box/snapshots/))
- Host keys: the box presents one key of a set of four types, the fingerprints of which are
  published (SHA256 of the ED25519, RSA, DSA and ECDSA keys); the key lines are not. (General)
- An API for the box's sub-accounts is named in the documentation (the Console's, and the
  Robot web service's, which "no longer supports stand-alone Storage Boxes" since 2025-07-29); its
  endpoints were not readable. The product holds no credential for the provider in any case
  ([storage.md](../model/storage.md#a-persons-mac-backup)), so the provider's side is a hand step
  here as for `zfs-host`.

## Decision

A provider of kind `sftp-box` may state `person_backups`. The block keeps its keys that do not
depend on the kind and drops those that do:

| Key | `zfs-host` | `sftp-box` |
|---|---|---|
| `account` | a template of the login | refused: the provider names its accounts, so the account is the person's, stated in their row |
| `path` | as before, relative to the account's home | as before; at a box the sub-account's directory is its home, so `restic` or `restic-{login}` stands in it |
| `host_key`, `fresh_within_hours`, `stale_after_hours` | as before | as before |
| `port` | as before | refused: the provider's own `port` is the target's, 22 where it states none (a value is written once) |
| `quota` | the default of an account's quota | refused: a box has no quota per account, so a value would be one nothing enforces |

### How the account is stated

In the person's row, `mac_backup: {account, key}`: `account` is the name the provider gave the
person's sub-account (a name of the off-site login rule, `u12345-sub1` is one). The block would
need a map from logins to names to hold it in `site.yml` instead, which writes each person's
fact twice (the row says there is a backup, the map says where) and puts per-person data into
the file of the provider; the row is where the person's `key` lives already, and a row that goes
takes its account with it. At a `zfs-host` provider `account` in a row is refused: it derives
from the login there, and a second statement would drift.

A row without an `account` at an `sftp-box` is no refusal at load, because the name exists only
after the provider made the account, which is a step after the row: `fundament check` lists the
person as it does for a missing `key`, and `fundament person invite` refuses the invitation whole,
as it does for a placeholder host, never writing a bundle without the target. Two persons with
one account, and a person's account that is the provider's own `account`, are refused at load.

### What quota means

The product states no quota for an account at a box and refuses to hold one: the block's `quota`
and a person's `quotas.offsite` (their row's or their profile's) are refused for a person at an
`sftp-box`. The quota probe (`offsite_account_*`) reads ZFS refquotas through a forced command
and does not exist for a box; no probe is added here. What watches the use of a box is the
provider's Console: the box's use is the sum of every sub-account's and of the site's own
repositories on it. One Mac that fills its repository fills the box for the others, and the
product cannot stop it. The consequence is stated, not hidden, in the page of the site's operator
(below), and a box large enough for the lot is the site's to buy.

### What the history rests on

For a box the sentence "the Mac prunes its own repository, and the history rests on the
provider's snapshots" stays true where, and only where, the box's owner has set at the provider:

1. an automatic snapshot plan, its slot count and interval long enough for the history the site
   wants (the oldest goes first when the slots are full; the number of slots of an automatic plan
   is not stated);
2. no sub-account's key, and no key of the main account, on a Mac: a Mac holds the bound key of its
   own sub-account only, and that account cannot write `/.zfs`, so a Mac that deletes its whole
   repository leaves the box's snapshots as they are.

The snapshots are the whole box's. A restore of a person's repository is a hand step of the
main account (copy `/.zfs/snapshot/<name>/<the person's directory>` back); whether a sub-account
sees the snapshot directory is not stated, and nothing here depends on it. The product cannot
read the plan: its store holds no credential for the provider, so the site's operator states and
checks the plan at the provider, and the page says so.

### The hand step at the provider, per person

In the order of [add-person.md](../operate/add-person.md#the-account-at-the-provider), with the
provider's Console and the main account's SFTP:

1. In the Console, add a sub-account with its own directory (`/home/<directory>`, named by the
   site, not by a pattern the model checks). The Console shows the name it gave: that is the row's
   `account`, written into `persons.yml` before `person invite`.
2. SSH access of the sub-account on, as the Console offers it.
3. After `person enrol` wrote `mac_backup.key`: as the main account over SFTP on port 23, the
   line of `key` as the only line of `<the sub-account's directory>/.ssh/authorized_keys`, in
   OpenSSH format, which is the format of `key`.
4. Check: a login of the bound key lists nothing outside the sub-account's directory, and the
   first backup of the Mac arrives. Whether port 23 takes the bound key's type (ECDSA P-256) and the
   SFTP subsystem is not stated by the provider, and is first shown by that login.

### What a leaver's cleanup says

The holder's line for `off-site account <provider>` names the account from the person's row,
and says: remove the line of the bound key from the sub-account's `authorized_keys`, as the main
account, first; then set the sub-account's directory read-only, so that a copy of the key that is
still about deletes nothing; the sub-account and its directory close with the person's data once
the retention allows (whether deleting a sub-account in the Console deletes its directory is not
stated; the directory is removed first, by hand, as the main account). Where the person's row is
gone, the line says that the account name is in the history of `persons.yml` and in the Console's
list, since at this kind the login does not derive it.

### What stays unchanged

The bundle's `backup` object and its formats, `pledge`'s reading of them, `zfs-host` sites' form
and behaviour, the Mac's own password and bound key, the host key's types (Ed25519 or ECDSA
P-256, pinned, never scanned), the limits' rules, "one provider states the block", and "a row
without a provider that states it is refused".

## Consequences

- A site with a storage box states `person_backups` on it (path, host key, limits) and, per
  person, the sub-account's name. `target` reads the provider's `host` and `port`.
- The provider's side is by hand for each person: a sub-account, a key line in a file.
- No quota per person, and no probe of the box's use: the site's box is its own risk, and the
  documentation says so.
- Two sites' persons' accounts cannot clash, since a name belongs to one row.
- A box that presents an RSA host key (the provider's documentation lists four types and says a
  box has one) cannot be pinned for the Mac's backup: the host-key check admits Ed25519 and ECDSA
  P-256 only, as for the zfs-host form. The site finds out with one `ssh-keyscan` of port 23
  against the published fingerprint; where the box's key is of the other types, the target is
  refused at load with the message of that check.

### Left to the operator

Questions the draft cannot settle, with a recommendation each:

1. The automatic snapshot plan of the box and its length (the history the site wants for a
   person's Mac). Recommendation: daily, as many slots as the box's tier allows.
2. Whether a probe of the box's use is wanted (port 23 offers `df` and `du`, so one is possible
   with a key of the controller's). Recommendation: no, until a Mac's repository has grown beyond
   what the Console's own view shows.
3. Whether the person's repository sits beside the site's own repository on one box (the draft
   assumes it does, as the box is the site's one target). Recommendation: yes, one box.

## Corrections

- 2026-12-18: The acceptance line named a site. It no longer does; the decision stands.
