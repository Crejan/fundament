---
id: delivered-appliance-root-password-comes-from-the-store
title: A converge sets a delivered appliance's root password from the secret store
date: 2026-12-03
status: proposed
---

# A converge sets a delivered appliance's root password from the secret store

## Context

The class `firewall` derived the slot `host/<fw>/root-password-hash` with the stop gate on a
required slot before a run. Only `opnsense_bootstrap` read it, which builds a router VM (an
appliance with a `placement`) and seeds the hash into its first configuration. On a delivered
appliance nothing read it.

OPNsense's user API takes a password in clear text and hashes it itself; it takes no hash and
returns neither (`Auth/Api/UserController.php` and `Auth/User.xml`, `stable/26.1`, read and not
run). The box's configuration holds the hash, and the converge downloads that configuration for
its snapshot: bcrypt (`$2y$`), or SHA-512 crypt (`$6$`) under password-policy compliance
(`Auth/User.php` and `etc/inc/auth.inc`, same branch, read and not run).

## Decision

### The operator's

Asked whether a run sets the root password of a delivered firewall box from the
slot (A) or the slot is not asked of such a box (B):

> A, on every run. A run sets the root password of a delivered firewall box from the secret store
> on each converge, so a hand change on the box is reset. The store may hold the password in plain
> text; that is what it is for. I enter the value; no agent generates it. How a run avoids locking
> root out with a wrong value is for the builder to state in the ADR.

Later the same day, on a run that wrote every time, so that each added a snapshot commit:

> Root password: every run checks the password in the store against the hash on the box and
> writes only where they differ. A hand change on the box is still reset, and a converge that
> changes nothing writes no snapshot commit.

### The slot

A delivered appliance derives `host/<fw>/root-password`, kind `text`, stop gate: the password
itself. A router VM keeps `host/<fw>/root-password-hash`, kind `hash`, for its seed, and its
converge sets no password. The name is a new one so that a stored hash is never sent to a box as
the password. A site that stored a hash for a delivered box puts the password into the new slot;
the old value is derived by nothing.

### How a run compares (the builder's)

The run downloads the configuration anew (`GET /api/core/backup/download/this`), takes the
password field of the one account `root` with user id 0 and verifies the slot's value against it
on the controller, with passlib over bcrypt. It verifies `$2a$`, `$2b$` and `$2y$` (bcrypt, which
reads 72 bytes of a password, as the box does) and `$6$` (SHA-512 crypt). Only a verified match
skips the write. A value it cannot verify (another scheme, a cut hash, an empty field, no crypt
hash at all) is written over: the run says so, with the scheme's prefix and never the value, and
does so on every run while the box holds such a value. A download that is no whole configuration
with that one account fails the run and writes nothing.

### How a run avoids locking root out (the builder's)

Before the write, in `--check` too; a refusal leaves root as it is and fails the run:

- The slot holds a value.
- The value is one line of printable ASCII, neither begins nor ends with a space and does not
  start like a crypt hash (`$id$`). There is no rule of length or strength: that is the
  operator's.
- The appliance reports OPNsense 26.1 or later, which dates a password change.
- The API user reads the users, and exactly one is named `root`, with user id 0.

The write carries root's name and the password, nothing else. Fields a request does not name
stay, group memberships included, and the name is what makes the box sync the system account
(read in the source, not run).

After a write the run reads root's account again. It fails, naming what it found, unless the
password change is newly dated and name, user id, disabled, expiry, shell, groups, privileges and
authorized keys read as before.

A run cannot tell whether the value is the one the operator meant, and it tries no login: the API
returns no password and offers no login test for another account.

The ways back in:

- The API pair is not touched and does not depend on root's password: the right value goes into
  the slot and the next run writes it. A run that reaches the box over SSH does so by key.
- The store holds exactly what was written; the operator reads it at their own terminal
  (`fundament secret --site <site dir> get host/<fw>/root-password --print`).
- The keys of root's account are not changed. The sync a write sets off rewrites root's
  `authorized_keys` file from the account, as a boot does: a key put into the file by hand is
  removed, so every key root is to log in with stands in the account before the first run (read
  in the source, not run).
- The console's own password reset (single user mode) is OPNsense's, not the product's, and was
  not tried.

A failed check after the write undoes nothing and retries nothing: the product never held the
old password.

## Consequences

- A converge of a delivered box whose root hash is the slot's writes nothing for it: no change
  reported and, where nothing else is written and the store holds the box's configuration, no
  snapshot commit.
- A hash that verifies is left as it is. A password policy of the box that a write would satisfy
  anew (a maximum age, SHA-512 compliance switched on after the last write) is not satisfied by
  the run: the web interface may ask root to change the password.
- The comparison reads root's account in the configuration. A password put into the system's own
  password database alone (`passwd`, `pw`) is not seen; the box's next sync of root, at a write
  or a boot, replaces it (read in the source, not run).
- A run narrowed with `opnsense_converge_owner` leaves the password alone.
- The API user needs the privilege "System: Access: Users". It lets the API pair create and change
  every account: the pair is then as good as the box's administrator. The comparison takes no
  privilege beyond the snapshot's.
- Whoever reads the site's store reads the password of the box's root.
- The user API applies no password policy of the box. With one switched on, the web interface may
  ask to change a value that breaks it; the next run writes the slot's again.
- A release before 26.1 is refused at this step; what the run wrote before it stays written.
- A disabled root stays disabled.
- Nothing here was run against an appliance.
- Rejected, not asking the slot of a delivered box: the operator decided for A.
- Rejected, the old slot name with another kind: a site's stored hash would have become the
  password.
- Rejected, a hash in the store: it takes an editor of the box's `config.xml` of our own on a
  firewall in service.
- Rejected, a login test after the write: through the box's own PAM helper it works only where
  the calls run on the box. Whether the hash a write left verifies is the next run's comparison.
