# local_accounts

On a site without a directory: the host's local users (uid, private group at gid = uid,
groups, shell, an account's declared home), the identity groups they need at their gids,
each user's keys exactly in `/etc/ssh/admin_keys/<user>`, and the host's sudo grants as one
drop-in validated by `visudo -cf`. A user it created that the model no longer holds is
locked, a group left; `/var/lib/fundament/local-accounts.json` records what it created.

Inputs, all bound by `bind_local_accounts`: `local_accounts_users`, `local_accounts_groups`,
`local_accounts_grants`.

Traps: a model id held live by another name, or a model name at another id, is refused
before any change (`usermod -u` re-owns files). An existing home or mount is never re-owned;
a person gets no home from the role. Keys are not in the home: a share may squash root.
A grant's options apply to its command alias, not its rule; `commands: [ALL]` is sudo's
own every command, carried by the alias as such. Passwords are not set.
