# Secret slots and the site view

What the model tells the secret store: which secrets exist (slots), under
which ref each lives, which entities exist, and which refs point at others.
The store side (refs, kinds, gates, generators) is
[../secret-store/index.md](../secret-store/index.md); the schema of the
slot rows is [model/README.md#secret-slots](../../model/README.md#secret-slots).
Derivation is `secret_slots.py`; the view `secret_site.py`.

## Slots are catalogue data

No slot key is written in Python. A slot has two homes, both catalogue
data read by the store's `parse_slot` plus a namespace `ns`:

- a type's or class's `secrets` block, for slots a mechanism owns;
- the product's `catalogue/slots.yml`, keyed by entity, for the entities no
  catalogue entry owns: pool, volume, WireGuard interface, backup
  repository, provider (per provider type), person, account (per kind),
  command account.

In a `slots.yml` key `{name}` stands for the entity's name. `when` is the
one condition mechanism: it narrows a row to a backend, an active
catalogue entry or an entity attribute (a pool keyed by `file`, a bind
account authenticating by password). Which rows exist, with kind, gate and
generator, is `slots.yml` itself.

## Derived refs

`slot_ref` derives one ref per entity a slot applies to:

| Slot on | Namespace | One ref per |
|---|---|---|
| type, `ns: host` | `host/<host>/<key>` | provider host of an active service of the type |
| type, `ns: service` | `service/<service>/<key>` | service of the type |
| class, `ns: host` | `host/<host>/<key>` | host of the class |
| type or class, `ns: site` | `site/<key>` | site, once while the entry is active |
| `slots.yml` entity row | the row's `ns` | entity the row applies to |

Only active entries derive slots
([catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule)):
binding a service or assigning a class is what makes its secrets required.

A ref two entries derive differently (another kind, gate or generator) is
refused at load: one ref, one contract.

## Entity slots

The per-entity rows of `slots.yml` cover what a renderer delivers for a
model entity: a file-keyed pool's raw key on its host, a LUKS volume's
passphrase, a WireGuard interface's private key (its public half goes to the
site's `public/`,
[../secret-store/index.md#public-halves](../secret-store/index.md#public-halves)),
a backup repository's password and key, and a credential per provider of
each provider type.

## Person and account slots

- A person on a local site has one slot, `password`, generated (the person
  must be told it): the password itself. The crypt hash and the SMB NT hash
  derive from it at converge and are never stored, so no stored value can
  disagree with another. The NT-hash scheme is open (no converge computes it
  yet).
- A person on a directory site derives no slot from the model: the
  directory's per-person secrets are the people unit's.
- An account's slots depend on its kind and `auth` (a password for a bind
  account that authenticates by password, a minted keytab for a service
  account using one).
- Every mint slot keeps `replace` false: no row of `slots.yml` sets it. A
  minted value is rotated by deleting the ref and re-running the play
  that mints it, never by a play overwriting it
  ([../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates)).
- A command account has the caller's SSH key, generated; the account host
  installs its public half with `from=` and the expiry
  ([people.md#command-accounts](people.md#command-accounts)).

## The disk passphrase

A class flagged `encrypted` must declare the host slot `disk-passphrase`
with the generator `password`; the catalogue load refuses it otherwise. The
default is therefore one passphrase per host: one leaked value must not open
every disk. The operator's break-glass read is `fundament secret get
--to-file` ([../secret-store/cli.md](../secret-store/cli.md)).

## Pointers

A pointer makes an entity's slot resolve to another ref instead of its
own:

- `site.yml` `shared_slots` maps a slot key to one `site/...` ref; every
  entity's slot of that key points at it. A fleet-wide disk passphrase is
  `shared_slots: {disk-passphrase: site/disk-passphrase}`.
- An entity's own `secrets: {<key>: <ref>}` (on a host, service, person or
  account) points that entity's slot; it wins over `shared_slots`.

The pointing ref leaves the slot list: the owner is the slot, and a shared
owner joins the list once, with the kind of the slots pointing at it.
Refused at load: a shared ref of another kind than the slots it serves, a
pointer key no slot of the entity has, and a `shared_slots` key no
catalogue entry declares at all. A shared key a declared but not yet active
entry owns is admitted, so a site may set it before its first encrypted
host.

## The view

`fundament_model.secret_site.load(site_dir)`, registered under the store's
entry-point group `fundament.secrets.site`, loads the site with the
package's catalogue and returns `SiteView` with:

- `entities`: the names of every namespace, `host`, `service`, `person`
  and `account` (identity accounts and command accounts); none is left
  unmodelled, so the store checks every namespaced ref against the model;
- `slots`: every derived slot, pointing refs excluded;
- `shared`: pointing ref -> owner ref.

The loader runs the derivation as its last check, so a site that loads has
a consistent view. What the store does with it (`check`, `gate`, `init`):
[../secret-store/index.md#site-view](../secret-store/index.md#site-view).

## What a site provides

- The values of its `stop` slots before the gate passes: provider tokens
  and keys the operator imports. A local site's person passwords are
  generated, never imported.
- `shared_slots` where it wants one value for many entities.
- A `secrets:` pointer on an entity that shares a value the catalogue
  derives per entity.
