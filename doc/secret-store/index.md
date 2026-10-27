# The secret store

One interface over the site's secret providers, on the controller. Every
caller (the CLI, the Ansible lookup and actions) goes through `Store`; a
provider moves bytes only, and refs, kinds, slots and generators live above
it. Providers: [providers.md](providers.md). The command:
[cli.md](cli.md). The Ansible face: [ansible.md](ansible.md). Decisions:
[../decisions/2026-10-27-secret-store.md](../decisions/2026-10-27-secret-store.md).

## The package

`python/secret_store` is the distribution `fundament-secrets`, import name
`fundament_secrets`, standard library only; the one optional dependency is
the `import` extra (PyYAML), loaded inside the migration command only. The
export table is the package docstring; names resolve lazily, so importing
the package loads no provider.

The package never imports the model. The model depends on it (the ref
grammar, the slot contract, the store binding are the store's), and the
store reaches the model only through one entry point
([Site view](#site-view)). Every extension point is an entry-point group,
and the built-ins register the same way, so a site's own provider or
generator is a package, never a patch:

| Group | Registers |
|---|---|
| `fundament.secrets.site` | the model's `load(site_dir) -> SiteView`; exactly one |
| `fundament.secrets.providers` | provider types (`git-crypt`, `keychain`) |
| `fundament.secrets.generators` | generators (`password`, `token`, `wireguard`, `ssh-key`) |
| `fundament.commands` | the `secret` command of `fundament` ([cli.md](cli.md)) |

Errors form one hierarchy under `SecretError` (`fundament_secrets.errors`);
the CLI maps the classes to exit codes. A message names the ref and the
rule, never a value.

## Refs

A ref is the one name of a secret: `site/<key>(/<key>)*` or
`<namespace>/<entity>/<key>(/<key>)*` with the namespace one of
`refs.NAMESPACES` (`host`, `service`, `account`, `person`). Every segment is
the model's slug with a length bound (`refs.MAX_SEGMENT`), so a ref cannot
spell `..`, a hidden file or an extension, and it maps onto a file path or a
keychain account unchanged. Examples: `host/web1/ssh-host-key`,
`service/idp/admin-password`, `site/licence`.

Prefixes (for routes and `list`) match on whole segments: `host/web1` holds
`host/web1/ssh-host-key`, not `host/web10/...`.

A ref cannot be a prefix of another: `site/a` and `site/a/b` cannot both
exist, because a file store holds the first as a file and the second under
a directory of the same name. The grammar cannot see other refs, so `put`
and `init` refuse such a ref at write time with a `RefError` naming the
other, for every provider type. Only the provider the ref is routed to is
asked, so a routed provider that is unconfigured on this controller never
blocks a write elsewhere. A shared prefix inside a segment (`site/a`,
`site/ab`) is no collision.

The entity of a namespaced ref must be an entity of the model
(`refs.entity_check`). A namespace the model does not model yet is
accepted unchecked, and `check` says so. Until the model's revision 3 every
namespace is in that state ([Site view](#site-view)).

## Kinds

The kind is the contract of a slot, checked on every read and write and
never stored with the value. Table and rules: the `fundament_secrets.kinds`
docstring. In short: `text` is one line; `record` a mapping of string to
string stored as JSON with sorted keys, so it is byte-stable and a value can
never be typed as a number or a boolean; `hash` a modular crypt string of a
current scheme (the accepted schemes are `kinds._HASHES`; MD5, DES and bare
strings are refused); `blob` bytes. Empty is refused for every kind.

`put` normalises (decode, then encode), so an imported value lands in the
same bytes the store would have written.

## Slots and gates

A slot is what a catalogue entry declares and the model derives refs from:
`Slot(key, kind, gate, required, generator, params)`
(`fundament_secrets.slots`). `parse_slot` collects every problem in the
model's collect-all style. The gate says what an absent slot does in phase 0
of a run ([ansible.md#secret_gate](ansible.md#secret_gate)):

- `stop` - the run stops; the operator imports the value.
- `generate` - the store creates it through the slot's generator, which
  must exist, take the slot's `params` and store the slot's kind.
- `mint` - the target creates it and the play writes it back with
  `secret_put`; a mint slot names no generator.

`required: false` makes an absent slot disable its feature visibly instead
of stopping the run.

The kind of a ref is its slot's; a call naming a different kind is refused,
and a ref no slot derives needs its kind named.

## Generators

An agent creates a secret only through a generator: the store writes the
bytes and the caller sees the public half. A slotted ref is filled only when
its gate is `generate`, and only by the slot's own generator
([Store operations](#store-operations)). `Generator(name, kind, params)`
with `generate(params) -> (bytes, Public(fields, public_half))`; parameters
are checked (an unknown one refused, bounds enforced), the parameter table
and defaults of each are its `params` in
`fundament_secrets.generators`.

| Generator | Kind | Public part |
|---|---|---|
| `password` | text | none; alphabets `alnum`, `hex`, `grouped` (groups without lookalikes, for a value a person types) |
| `token` | text | none; random bytes as base64url or hex |
| `wireguard` | text | the public key |
| `ssh-key` | blob | the OpenSSH public line, type, bits (rsa), SHA256 fingerprint |

`ssh-key` writes an unencrypted `openssh-key-v1` private key of `type`
`ed25519` (the default) or `rsa`; `bits` applies to rsa only and is refused
with ed25519. Use rsa only for a consumer that accepts nothing else.

All key material is computed in Python: X25519 (RFC 7748), the ed25519
public key (RFC 8032), RSA primes by a small-prime sieve and Miller-Rabin,
`e = 65537`, `d` modulo `lcm(p-1, q-1)`. No subprocess, no key temp file.
The arithmetic is not constant time: it runs once per key on the operator's
controller, where an rsa key takes seconds, not milliseconds. The tests hold the output against the RFC vectors and against `ssh-keygen`
where it is installed.

## Store operations

`open_store(site_dir)` builds the store from the site view and this
controller's settings ([Settings](#controller-settings)). Operations:

- `get(ref, kind=None)` - the one plaintext read; its callers (the lookup,
  `secret_file`, `get --to-file`) are the only plaintext exits.
- `exists`, `list(prefix)` (the union over every provider), `status(remote=)`
  (per provider type).
- `init(ref, generator=None, params=None)` - create-only. A slot whose
  gate is not `generate` is refused: a `stop` slot is the operator's import
  and a `mint` slot the target's, and a random value there would satisfy
  its gate with a wrong secret. A slotted ref takes its slot's generator
  and its slot's `params` only; naming another generator or passing
  `params` is refused and nothing is written, so a caller cannot weaken a
  slot's value. A ref no slot derives needs the generator named, takes the
  caller's `params`, and the generator decides its kind. The secret is
  written, the public half goes to the site
  ([Public halves](#public-halves)), and only `Public` is returned.
- `put(ref, data, kind, replace=False) -> bool` - a value from outside (an
  import, a minted credential), kind-checked and normalised; create-only
  unless `replace`. `False` when `replace` met the identical value and
  nothing changed.
- `delete(ref)` - removes the ref and its public file: a stale public half
  is worse than none.
- `check()` - findings, never changes: required slots missing, values that
  break their kind, orphans (stored, no slot), entities not in the model,
  namespaces not modelled yet, public files without their private ref,
  refs stored in another provider than their route names, pointers to refs
  no slot derives.
- `gate(slots)` - phase 0 ([ansible.md#secret_gate](ansible.md#secret_gate)).

## Routes and limits

`site.yml` names the primary provider type and optional routes, a mapping of
ref prefix to provider type (`StoreConfig`, `routes.parse_config`). A ref's
provider is the route with the longest whole-segment prefix, else the
primary: a function of the ref alone, so there is no search and no ref in
two places. A route to the primary type is refused.

A provider declares `Limits(max_bytes, refused_kinds)`. A value past them is
`LimitExceeded`, never truncated and never sent to another provider; the
site routes the prefix instead. Example: `site.yml` with the keychain
primary and large blobs in git-crypt:

```
secrets:
  type: keychain
  routes:
    site/licences: git-crypt
```

## Controller settings

The site says which provider; only the controller knows where its checkout
or keychain group is. Per controller and site:
`~/.config/fundament/<site>.toml`, one table per provider type, keys from
the provider's settings schema ([providers.md](providers.md)). A run
overrides one key with `FUNDAMENT_SECRETS_<TYPE>_<KEY>` (type upper case,
hyphens as underscores; the longest type token matches first).

```
[git-crypt]
checkout = "/home/admin/stores/example"
```

```
FUNDAMENT_SECRETS_GIT_CRYPT_REMOTE=mirror fundament secret status --remote
```

- No file is no settings, not an error.
- A table that is no provider type, an unknown key, a wrong type, or an
  environment name that names no provider type fails at once.
- A missing required key leaves the provider `unconfigured`: the store
  opens, `status` reports it, and every operation on it fails.

## Site view

`SiteView(name, site_dir, config, entities, slots, shared)`
(`fundament_secrets.site`) is everything the store knows of the model,
loaded through the one registration in `fundament.secrets.site`; without
it the store fails naming `fundament-model`. The model registers
`fundament_model.secret_site.load`, built on the public
`fundament_model.load_site_info(site_dir)`, which reads and validates
`site.yml` alone: the name, the directory, the `secrets` binding
(`SiteInfo.secrets`, `None` for a site without a store; problems raise the
model's `ModelError`). It derives no
slots yet and leaves every namespace unmodelled.

Revision 3 of the model fills the rest: slots on catalogue entries through
`parse_slot`, derived refs through `slot_ref`, entity names per namespace,
and `secret: <ref>` pointers onto owning slots (`shared`). Until then
`gate` has nothing to gate and `check` reports every stored ref as an
orphan.

## Public halves

`init` writes the public half of a generated secret to
`<site_dir>/public/<ref>.pub`: the bytes a consumer installs verbatim (the
OpenSSH line, the WireGuard public key) and a newline, mode 0644,
create-only. The tool does not commit it; the operator commits it to the
site repository. A public file present without its private ref makes
`init` refuse (remove it, or import the private half), and `check` reports
it.

## What a site provides

- `site.yml`: `secrets: {type, routes?}` (the key list of `site.yml`:
  `model/README.md`).
- The store behind each provider type it names: for git-crypt the store
  repository ([providers.md#what-the-store-repository-holds](providers.md#what-the-store-repository-holds)),
  for the keychain the shared group.
- On every controller: the settings file above, and the store unlocked
  (git-crypt) or the keychain reachable.
- The git-crypt key in human custody; no tool here writes or moves it.
- `public/` committed after each `init`.

## What the operator still verifies

Nothing of this has run outside the agent sandbox and a local bare remote:

- The keychain probe on a real Mac outside any sandbox, and its reading:
  [providers.md#the-probe-decides-the-transport](providers.md#the-probe-decides-the-transport).
- `max_bytes` of the keychain, measured by the probe's size step; until
  set, the keychain provider is `unconfigured`.
- Sync to the second admin's Mac: the item, written on one Mac into the
  shared group, read byte-identical on the other.
- The git-crypt transaction cases a, b and d on the real remote with two
  controllers.

The procedure and the results tables for all four: `tools/probe/README.md`.
