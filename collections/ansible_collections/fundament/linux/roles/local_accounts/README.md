# local_accounts

On a site without a directory: the host's local users (uid, private group at gid = uid,
groups, shell, an account's declared home), the identity groups they need at their gids,
each user's keys exactly in `/etc/ssh/admin_keys/<user>`, each admitted person's password
from the store, the other persons' password field locked (`!`), and the host's sudo grants as
one drop-in validated by `visudo -cf`. A leaver's account, whoever created it, and a user it
created that the model no longer holds are locked (expired, key file removed, out of the role's
groups), a group left; `/var/lib/fundament/local-accounts.json` records what it created and
locked.

Inputs, all bound by `bind_local_accounts`: `local_accounts_users`, `local_accounts_groups`,
`local_accounts_grants`, `local_accounts_passwords` (login -> lazy lookup, `no_log`),
`local_accounts_locked` (the password field), `local_accounts_leavers` (who left the site,
`{name, uid}`, the same list on every host), `local_accounts_identity_groups` (every identity
group of the site, the same list on every host).

The plaintext stays on the controller: the lookup reads it and the filter
`fundament.core.sha512_crypt` (passlib, SHA-512 crypt, salt from the login's digest, rounds
5000 implicit) hashes it in the controller process, as the lookup runs, while the user task's
arguments are templated there, so the host's module gets the hash only. The spec's `no_log` and the
task's `no_log: true` keep value and hash out of output and logs. Removing either `no_log`,
or hashing in a task that runs on the host (`openssl passwd`, `mkpasswd`), would break that.

Traps: a user of the model is in exactly the groups the model gives it and every group that
is no identity group (another role's, never touched): a membership in an identity group the
model does not give is taken away even where the host had the group before the role, and the
run, the dry run too, names it with host, user and group. A model id held live by another name, or a model name at another id, is refused
before any change (`usermod -u` re-owns files), and so is an account with a leaver's login or
uid but not both: it is named, never touched. The user module reports no change for an account
without a shadow line, so the role reads the expiry after the lock (logins and expiries, no
hash) and fails the host where it is not there, after the record is written. An existing home
or mount is never re-owned;
a person gets no home from the role. Keys are not in the home: a share may squash root.
A grant's options apply to its command alias, not its rule; `commands: [ALL]` is sudo's
own every command, carried by the alias as such. A source checkout without passlib stops at
the probe; a `passwd` on the host is overwritten by the next converge.
