# Persons, accounts and the account backend

Who has an account where, on a site with a directory and on one without.
Fields: [model/README.md#identityyml](../../model/README.md#identityyml),
[model/README.md#personsyml](../../model/README.md#personsyml). Parsing and
checks are `load_identity.py`; queries `people.py`.

## The backend is derived

A site never declares its account backend. `backend(site)` is `directory`
while a service of a type with `directory: true` (the product's `identity`)
is active
([catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule)),
else `local`. Binding the directory service is the switch; there is no
second place that could disagree with it.

On a directory site the directory is the one user store and no local
account beyond root exists, except the forced-command accounts below. On a
local site the same person rows render local users and their SMB
credentials; there is no separate share-account entity.

## Converged hosts

A host is converged when it has the product class `managed`
(`entities.MANAGED`; every converged class implies it):
`people.converged(site, host)`. Only converged hosts carry grants and
local users; a switch, a UPS, an appliance or a classless VM gets neither.

## Persons

`persons.yml` holds one row per person for both backends. The backend
decides what a row must and may say:

| | directory site | local site |
|---|---|---|
| `groups` | refused: memberships are the directory's | required |
| `uid` | optional, pins | required, from `entities.FIRST_ID` up |
| group `gid` in `identity.yml` | optional, pins; unique | required for every group a person names; unique; from `entities.FIRST_ID` up |
| `realm` in `identity.yml` | required | optional |

A membership therefore has exactly one home per site. Two groups with one
gid are refused on both backends: on a directory site a gid is a pin, and
two groups pinned to one number are as wrong as two local ones. The floor
`entities.FIRST_ID` holds on a local site only, for uids and gids alike; a
directory site's gid only pins a number in the directory's own range.
`local_users(site, host)` gives the persons a converged host's access
rules admit.
`persons`, `root_keys` (the keys of persons with `root`) and
`watched_groups` (groups whose membership is a security decision) are site
queries. A person's secret slots depend on the backend
([secrets.md#person-and-account-slots](secrets.md#person-and-account-slots)).

## Realm and access

`realm(site)` returns the ticket policy and its defaults; `hbac(site)` one
rule per `access` entry with the class's hosts, `all` standing for every
joined host. `access` names role groups only.

## Grants

Sudo grants come from two homes merged: the site's `grants` and the
`grants` blocks of active catalogue entries, so a product type that needs a
grant ships it and it appears only where the type is bound. A site grant
named like a catalogue grant is refused, and so are two catalogue entries
contributing one grant. A grant without `hosts` applies by origin: a site
grant on every converged host, a type's on the type's providers, a class's
on the class's hosts; `hosts` narrows to classes. `grants_on(site, host)`
gives a converged host's grants.

## Accounts

`accounts` are non-person accounts of kind `bind`, `service` or `shared`.
There is no `local` kind: a local login is a person. A command account is
no `accounts` kind either; it is a catalogue block.

## Logins

One login is one account. Refused at load:

- a person, an identity account or a command account with a reserved
  login (`entities.RESERVED_LOGINS`): the system accounts the product
  itself renders or relies on, `root` (enrollment, automation and
  break-glass, its key file written from the model) and `nobody` (the
  anonymous owner NFS exports and SMB guests map to);
- an identity account or a person named like a command account;
- two catalogue entries declaring one command account;
- a group with a reserved name (`entities.RESERVED_GROUPS`): `root`
  (root's own group), `nobody` and `nogroup` (the anonymous owner of the
  NFS export default).

## Command accounts

A local account that exists only to receive one forced command over SSH
(a log mirror source, a diagnostic dispatcher, a certificate push receiver)
is declared by the catalogue entry whose mechanism needs it: a
`command_accounts` block on a type or class, active by the active rule, on
both backends. Each names the command, who may call (`from`: a source group,
or `{type}` for that type's providers), the key expiry, and where the
account lives (`at`: the type's providers or the class's hosts, or
`push-consumers`, the hosts a certificate is pushed to,
[edge.md#tls-and-certificate-delivery](edge.md#tls-and-certificate-delivery)).

The account's host must provide a service with an `ssh` endpoint (the
product type `ssh`, a host's SSH daemon); the first such service is the
account's target. The model derives the callers' flow to it
([policy.md#derived-flows](policy.md#derived-flows)) and the caller's key
slot ([secrets.md#person-and-account-slots](secrets.md#person-and-account-slots)).
`command_accounts(site, host)` gives each account on a host with its
`from=` prefixes.

A grant's default scope and a command account's hosts both resolve a
catalogue entry to hosts through one function, `people.entry_hosts(site,
entry)`: a type's providers, a class's hosts.
