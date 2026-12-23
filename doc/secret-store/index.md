# The secret store

*Explanation.*

One interface over the site's secret providers, on the controller. Every caller
(the CLI, the Ansible lookup and actions) goes through `Store`; a provider moves
bytes only, and refs, kinds, slots and generators live above it. Providers:
[providers.md](providers.md). The command: [cli.md](cli.md). The Ansible face:
[ansible.md](ansible.md).

A ref is the one name of a secret ([Refs](#refs)). A slot is what a catalogue
entry declares, the contract (kind, gate, generator) every ref derived from it
holds ([Slots and gates](#slots-and-gates)). The gate says what phase 0 of a run
does when the slot's ref has no value: `stop`, `generate` or `mint`. How the
model derives slots and refs, per gate who makes the value and how it is
rotated: [../model/secrets.md](../model/secrets.md).

## The agent boundary

Nothing in the store tells an agent from a person: whoever can run `fundament
secret` or a play against the store can read every value and write any. `get
--print` refuses an agent session, a guard against a capture by mistake
([cli.md#rules](cli.md#rules)), not a boundary. On a controller that also runs
agents, two boundaries keep agents out.

### Boundary 1: the path rule

Every path the store trusts lies where the agent sandbox denies.
`provider.outside_sandbox(path)` passes a path only when it is absolute and its own
real path; under the real passwd home, with `$HOME` unset or equal to it; spelled as
on disk in every existing component below home; and below home through a segment
named `secrets`. A path that breaks the rule is `StoreDenied`, status `denied`.

Held to it: the git-crypt checkout, its git dir and what that holds; the controller
settings file; the converge's settings file and its socket directory (the agent's
socket is root on every host), and the socket directory of each `fundament ssh` or
`fundament cp` session, whose agent holds the same key
([../converge/index.md#agents-and-fundament-ssh](../converge/index.md#agents-and-fundament-ssh)).
`fundament secret check` refuses before any other finding.
The converge's state and output directories hold no secret (logs, snapshots, the carried
`known_hosts`) and lie outside the segment, so a tool that reads a run's log can
([../converge/index.md#controller-settings](../converge/index.md#controller-settings)).

Outside the code's reach: the exported git-crypt key's placement; the keychain, a
daemon; whether the sandbox matches case-variant spellings on a case-insensitive
volume. The product repository has no directory named `secrets`.

### Obligation 1: the deny fragment

The sandbox's filesystem deny governs shell commands only, not the Read tool, so the
deny has two halves. A site repository carries this fragment in its
`.claude/settings.json`:

```
{
  "permissions": {
    "deny": ["Read(~/**/secrets/**)"]
  },
  "sandbox": {
    "filesystem": {
      "denyRead": ["~/**/secrets/**"],
      "denyWrite": ["~/**/secrets/**"]
    }
  }
}
```

`~/` anchors at home; a bare `**/secrets/**` resolves against the project root. `/**`
covers the subtree. The product ships no settings file: a site, or a person in their own
settings, adopts the fragment. It keeps shell commands out of the store only where the
user settings of whoever runs the agents enable the sandbox, and an allow list of
read-capable shell commands (`cat`, `grep`, `find`) beside it is safe only with the
sandbox on.

### Boundary 2: the converge

A converge loads site code into the process that holds the store, past any read deny.
So no agent-written code runs there: agents write in worktrees and commit on agent
branches, the operator merges, and converge runs only merged code from the operator's
root checkout of the site repository on `main`.
[../converge/index.md#the-boundary](../converge/index.md#the-boundary) refuses anything
else, a guard against a mistake rather than a proof. Agents never touch the store: they
declare slots in the model, and the operator's converge creates what is missing in
phase 0.

### Obligation 2: the converge's inputs

The site's root checkout, and the product's when the runner runs from source, lie outside
any agent's write allow. Store git and the converge's Ansible are hermetic, so neither
configuration runs anything in the process.

## The store's remote

The remote of a git-crypt store holds ciphertext: whoever reads it reads no
value. Whoever may push to it needs no key to commit something in a value's
place, so a value is read only from a blob that was encrypted in the commit;
anything else is refused, exit 4, by the read and by the refresh before a run
([providers.md#what-a-read-checks](providers.md#what-a-read-checks), which also
says what that leaves: an older value brought back, a value at another ref, a
removed one). The keychain has no remote of that kind and no such check. Push
access to the remote is kept to those who may write the store.

## The package

`python/secret_store` is the distribution `fundament-secrets`, import name
`fundament_secrets`. Its one dependency is `cryptography`, for the key
generators ([Generators](#generators)); the one optional dependency is the
`import` extra (PyYAML), loaded inside the migration command only. The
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
| `fundament.secrets.generators` | generators (`password`, `token`, `wireguard`, `ssh-key`, `ssh-ca`, `x509-ca`) |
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

Segment, route and kind patterns match the whole value
([../model/loading.md#whole-name-patterns](../model/loading.md#whole-name-patterns)).

Prefixes (for routes and `list`) match on whole segments: `host/web1` holds
`host/web1/ssh-host-key`, not `host/web10/...`.

A ref cannot be a prefix of another: `site/a` and `site/a/b` cannot both
exist, because a file store holds the first as a file and the second under
a directory of the same name. The grammar cannot see other refs, so `put`
and `init` refuse such a ref at write time with a `RefError` naming the
other, for every provider type. Only the provider the ref is routed to is
asked, so a routed provider that is unconfigured on this controller never
blocks a write elsewhere. A shared prefix inside a segment (`site/a`,
`site/ab`) is no collision. The model's own view never holds such a pair:
it refuses one among its derived refs at load
([../model/secrets.md#derived-refs](../model/secrets.md#derived-refs)), so
the write-time check guards refs from elsewhere only.

The entity of a namespaced ref must be an entity of the model
(`refs.entity_check`). A namespace the view leaves unmodelled (`None`) is
accepted unchecked, and `check` says so; the model fills all four
([Site view](#site-view)), so with it every namespaced ref is checked.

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
`Slot(key, kind, gate, required, generator, params, replace, pinned)`
(`fundament_secrets.slots`). `parse_slot` collects every problem in the
model's collect-all style. The gate says what an absent slot does in phase 0
of a run ([ansible.md#secret_gate](ansible.md#secret_gate)):

- `stop` - the run stops; the operator imports the value.
- `generate` - the store creates it through the slot's generator, which
  must exist, take the slot's `params` and store the slot's kind.
- `mint` - the target creates it and the play writes it back with
  `secret_put`; a mint slot names no generator.

`required: false` makes an absent slot disable its feature visibly instead
of stopping the run. `replace: true`, valid on a `mint` slot only, lets a
play overwrite a present value: for a target that re-mints and has already
voided the old one.

`pinned: true` (a boolean, any gate) refuses the operator's replace:
`Store.refuse_pinned(ref)` raises `SlotPinned`, from `put(replace=True)` and, before the
typed-back prompt, from `secret put --replace` (exit 2). It is for a value whose public half
others already trust, where a swap in one step leaves a key they do not accept. The
catalogue pins `site/automation-key` and the approvals CA `site/ca/approvals`. The message
says the slot is pinned and names the rotation procedure as commands that run where the
product has one, which is the automation key's alone
([../linux.md#rotating-the-automation-key](../linux.md#rotating-the-automation-key));
for any other pinned slot it says the product has none.
A pointer shares the attribute with its owner like every other slot
field. A read through a pointing ref (the lookup, `secret_file`, `site_params`) is
served from the owner's value; a write (`put`, `init`) names the owner. `rm` and a create-only `put` stay open, so a procedure goes
through them; without its first step they are the same lockout, which
the message says.

The kind of a ref is its slot's; a call naming a different kind is refused.
A ref no slot derives is refused by `init`, `secret_init`, `secret_put`,
`secret_file`, `secret_gate` and the lookup's value read (`Store.derived`,
"no slot derives this ref"), with no escape hatch: nothing fills a slot
before the model declares it, a value made too early never satisfies that
slot's gate later, and a value put before its slot leaves by no play. The
store's `exists` answers for any ref, since existence is no value; the
lookup's `exists=true` only within its host's scope
([ansible.md#lookup-secret](ansible.md#lookup-secret)).
Only the operator's `put --from-file` and `import`, the migration path,
take such a ref, with its kind named.

## Generators

A generator is the only way a value is created inside the store: the store
writes the bytes and the caller sees the public half. A ref is filled this
way only when its slot's gate is `generate`, and only by the slot's own
generator and parameters ([Store operations](#store-operations)).
`Generator(name, kind, params, pair)`
with `generate(params) -> (bytes, Public(fields, public_half))` and
`public_of(value, params) -> Public`; parameters
are checked (an unknown one refused, bounds enforced), the parameter table
and defaults of each are its `params` in
`fundament_secrets.generators`. `pair` marks a key pair, whose public half
is a site file `check` expects beside the ref ([Public halves](#public-halves)).
A pair generator's `generate` returns `public_of` of what it made, so a
generated and an imported value derive their half the same way.

| Generator | Kind | Public part |
|---|---|---|
| `password` | text | none; alphabets `alnum`, `hex`, `grouped` (groups without lookalikes, for a value a person types) |
| `token` | text | none; random bytes as base64url or hex |
| `wireguard` | text | the public key |
| `ssh-key` | blob | the OpenSSH public line, type, bits (rsa), SHA256 fingerprint |
| `ssh-ca` | blob | as `ssh-key`, ed25519 only; the half is `@cert-authority * <key>` |
| `x509-ca` | record | a CA's `key` and `certificate` (PEM, EC P-256, `name`, `days`); the half is the certificate |

`ssh-key` writes an unencrypted OpenSSH private key of `type` `ed25519`
(the default) or `rsa`, without a comment; the slot's `comment` goes on the
public line only. `bits` applies to rsa only and is refused with ed25519;
the exponent is `SshKey.RSA_E`. Use rsa only for a consumer that accepts
nothing else (the cluster key a hypervisor's own tool makes as rsa,
[virt.md](../virt.md#proxmox_cluster)). An import is checked for the slot's
`type`, not its `bits`: an rsa slot of `bits: 4096` takes a 2048-bit key.

`wireguard` takes a value only in canonical base64: its 32 decoded bytes
must re-encode to it. Trailing whitespace is allowed and leading
whitespace refused, as `wg` reads a key.

Key material is generated, derived and serialised by `cryptography`, in
memory: no subprocess, no key temp file, no `ssh-keygen` or `wg` needed.
The SHA256 fingerprint is the spelling `ssh-keygen -l` prints.

### The pair check

`public_of` refuses a value that is not of the generator's kind: garbage, a
passphrase-protected key, another type than ed25519 or rsa, an RSA key OpenSSL rejects, a
truncated file. `ssh-key` also refuses anything but one armoured block (the library would
find a block anywhere, so text around it would be stored as the secret), a key of another
type than the slot's, an rsa key below 2048 bits or with another exponent, and a private
section that does not match or sign for the public key in the file's header, since
`cryptography` builds an ed25519 key from its seed and never compares the two. An accepted
import is stored as the stripped block plus one newline, as `ssh-keygen -y` needs.

## Store operations

`open_store(site_dir, public_root=None)` builds the store from the site
view and this controller's settings ([Settings](#controller-settings)).
The view loads from `site_dir`; `public_root` (`Store.public_root`,
default `<site_dir>/public`) is where public halves are written,
existence-checked and walked. It must be its own real path, no link on
the way to it, or the store refuses to open (`StoreDenied`). `public_root`
is for a caller that loads the view from
elsewhere: the converge's snapshot
([../converge/index.md#the-snapshot](../converge/index.md#the-snapshot)),
which also names `checkout`, the site directory the snapshot was taken
from, since the store opens for one repository
([Whose store it is](#whose-store-it-is)). Operations:

- `get(ref, kind=None)` - the one plaintext read; its callers (the lookup,
  `secret_file`, `get --to-file`, `get --print` to a terminal) are the only
  plaintext exits. `fundament person enrol` reads the open setup codes in its
  own process and lets none out; `fundament person invite` shows the code it
  has just made and stored, under `get --print`'s rules
  ([../model/approvals.md#a-persons-machine](../model/approvals.md#a-persons-machine)).
- `exists`, `list(prefix)` (the union over every provider), `status(remote=)`
  (per provider type).
- `derived(ref) -> Slot` - the ref's slot, or `RefError` "no slot derives
  this ref".
- `init(ref)` - create-only, for a `generate` slot only, with the slot's
  generator and `params`; the caller passes nothing else, so it cannot
  weaken a slot's value. A `stop` slot is the operator's import and a
  `mint` slot the target's: a random value there would satisfy its gate
  with a wrong secret. A ref no slot derives is refused. The public half
  goes to the site first, then the secret is written
  ([Public halves](#public-halves)); only `Public` is returned.
- `put(ref, data, kind, replace=False) -> bool` - the operator's import,
  kind-checked and normalised; create-only unless `replace`. `False` when
  `replace` met the identical value and nothing changed; a replace of a
  `pinned` slot raises `SlotPinned`. For a slot with a
  pair generator it writes the public half as `init` does
  ([Public halves](#public-halves)); `public_half(ref, data)` is that
  derivation, `None` for a slot without a pair.
- `mintable(ref, replace=False) -> Slot` and `put_minted(ref, data,
  replace=False) -> bool` - a play's write-back (`secret_put`): only into a
  `mint` slot, and a replace only where the slot declares `replace`;
  anything else is refused naming the rule.
- `delete(ref)` - removes the ref and its public file: a stale public half
  is worse than none.
- `unpushed()`, `push(type)` - the writes a provider's copy holds and its
  remote lacks, and sending them
  ([providers.md#unpushed-commits-at-a-runs-end](providers.md#unpushed-commits-at-a-runs-end)).
- `check()` - findings, never changes: required slots missing, values that
  break their kind, refs not encrypted in the store's commit
  ([providers.md#what-a-read-checks](providers.md#what-a-read-checks)),
  orphans (stored, no slot), entities not in the model,
  namespaces not modelled yet, public files without their private ref,
  any link under the public root (the walk is `os.walk` without following
  links, never a glob that would follow one), private keys of a `pair` generator without their public file, refs
  stored in another provider than their route names, pointers to refs no
  slot derives.
- `boundary()` - findings of [the agent boundary](#the-agent-boundary),
  one per local store path outside it.
- `gate(slots)` - phase 0 ([ansible.md#secret_gate](ansible.md#secret_gate)).
- `walk_warnings()` - one warning per provider near a bound of its own
  (`Provider.walk_warning`, none by default); for git-crypt the git-dir
  walk ([providers.md#the-checkout](providers.md#the-checkout)).
  `check` and the converge pre-flight print them.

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
`~/.config/fundament/secrets/<site>.<base domain>.toml` (`SiteView.key`,
`site.yml` `name` and `base_domain`) under the real path of the
passwd home (`settings.settings_path`), so a symlinked home still finds
its file under the path rule, and a disagreeing `$HOME` is refused as in
[Boundary 1](#boundary-1-the-path-rule); one table per provider type, keys from
the provider's settings schema ([providers.md](providers.md)), and `[site]`
([Whose store it is](#whose-store-it-is)). A run
overrides one key of a provider with `FUNDAMENT_SECRETS_<TYPE>_<KEY>` (type
upper case, hyphens as underscores; the longest type token matches first).

```
[git-crypt]
checkout = "/home/admin/secrets/example-store"

[site]
repository = "<root commit of the site's repository>"
```

```
FUNDAMENT_SECRETS_GIT_CRYPT_REMOTE=mirror fundament secret status --remote
```

- No file is no settings, not an error. `[git-crypt]` without `checkout`
  takes the default beside this file, `~/.config/fundament/secrets/<site>.<base domain>`,
  which `fundament secret init-store` creates
  ([providers.md#creating-a-store](providers.md#creating-a-store)); a
  dotfile sync or backup of `~/.config` must leave it out, since the
  unlocked checkout holds the key and the plaintext.
- `unlock`, `unlock_fallback` and `unlock_timeout_sec` of `[git-crypt]` close the store between
  runs: each run unlocks the checkout for itself and the last to end locks it
  ([providers.md#closed-between-runs](providers.md#closed-between-runs)).
- The file read, the default or one passed to `open_store`, must pass the
  path rule ([Boundary 1](#boundary-1-the-path-rule)), be owned by the
  calling user and not be group or other writable; otherwise
  `StoreDenied`, a boundary violation and not a setting to fix, before it
  is parsed.
- A table that is no provider type, an unknown key, a wrong type, or an
  environment name that names no provider type fails at once.
- A missing required key leaves the provider `unconfigured`: the store
  opens, `status` reports it, and every operation on it fails.

The converge keeps its own controller-local file beside this one, for its
state and output directories, under the same name and rules
([../converge/index.md#controller-settings](../converge/index.md#controller-settings)).

## Whose store it is

A controller names a site's store by the site's name and base domain,
`<site>.<base domain>` (`site.site_key`): the settings file, the default
checkout, the keychain service. The converge's settings and the run state go by
the same key and ask the same record (`owner.belongs`). Every site has both (`site.yml` requires them), and a name holds no dot. A part of a site goes by the site's key with its
own name, `<site>.<base domain>+<part>`, for its converge settings and run state; its store
is the site's. The exported
key is the operator's and the product reads it nowhere; where it lies beside
them it is `<site>.<base domain>.key`.

Two repositories can still hold a site of one name and one base domain. So the
settings file records the repository the store belongs to, by its root commit
(`owner.root_commit`: the first commit of `HEAD`'s first-parent line, the same
in every clone and worktree, unchanged by a history merged in later):

```
[site]
repository = "<root commit>"
```

`init-store` records it before it makes the store. For a store made otherwise
(a clone on a second controller, a keychain group) the operator appends it, by
the command the refusal prints. `open_store` compares it on every open
(`owner.require`), before any provider is read, and refuses with `StoreDenied`:

| Found | The refusal names |
|---|---|
| another root commit recorded | the store's name, both root commits, the settings file and the site directory; next step: a name or base domain of the site's own |
| a store here and no repository recorded | the command that records this one |
| no repository recorded, and a settings file or a default checkout under the bare site name, of a release before | the old paths and, in order, the `mv` of each and the command that records the repository |
| no store under the key, and one of this repository under the same site name and another base domain | the base domain changed: `fundament controller rename-site --from-domain OLD`, which moves it (below) |
| the site directory in no repository, without a commit, or in a shallow clone | what git said, `fetch --unshallow` for the last |

Nothing is moved or removed by a refusal. The recording command comes last,
so a move broken off in the middle is refused again with what is left of it. A
checkout that the settings or the environment name stays where they say, the
bare name included. A store not made yet (no checkout, nothing under the bare
name) belongs to no repository, and every command opens it as before.

The domain stays in the key: it is the one name of a site that nobody on the operator's side keeps
unique. A change of the base domain moves the names on each controller and nothing in the store
(its sentinel names the site alone), by one product command,
`fundament controller rename-site` (`fundament_secrets.rename` is its store's part): the old key is
found by the root commit the old settings file records, the settings, checkout or keychain service
are copied, the copy is opened as the new key's store and its refs compared with the old store's,
and only then renamed into place, the settings file last. The old items are put aside as
`<name>.moved` and never deleted; a keychain service's items stay readable to an older commit.
[../operate/change-base-domain.md](../operate/change-base-domain.md).

It is a guard against a mix-up, not a boundary: whoever writes the settings
file writes the line. A fork shares its repository's root commit and counts as
that repository, and so do two sites of one name and one base domain in one
repository, which are not told apart.

## Site view

`SiteView(name, site_dir, config, base_domain, entities, slots, shared, part)`
(`fundament_secrets.site`) is everything the store knows of the model,
loaded through the one registration in `fundament.secrets.site`; without
it the store fails naming `fundament-model`. The model registers
`fundament_model.secret_site.load`, which loads the whole site with the
package's catalogue (a load problem, a name the ref grammar refuses
included, raises the model's `ModelError`, never a `RefError`) and
returns the name, the directory, the `secrets` binding (`SiteInfo.secrets`,
`None` for a site without a store), the base domain, the entity names of every namespace,
the derived slots and the pointers (`shared`: pointing ref -> owner ref); `part` is the part's
name where the view is a part's, else none.
How the model derives slots, refs and pointers:
[../model/secrets.md](../model/secrets.md).

So `gate` gates every derived slot and `check` reports a stored ref no slot
derives as an orphan and a ref naming an entity the model lacks. A ref no
slot derives is refused where a slot is required
([Slots and gates](#slots-and-gates)).

## A part of a site

A part of a site ([../model/part.md](../model/part.md)) has no store. Its slots lie in its
site's store behind `parts/<part>/`, its public halves under `public/parts/<part>/`, and its
refs are the bare ones a site has: `fundament secret <op> --site SITE/<part> <ref>` works under the
prefix. The store opened for a part hands out each provider scoped to the part
(`provider.Scoped`): `at` puts the prefix before a ref, a ref is slugs, so nothing a part
names leaves `parts/<part>/`, and a name outside it is neither listed nor resolved. A site's
store lists, checks and reads none of its parts' names: `parts` is no namespace of a ref, and
its walk of `public/` stops at `parts/`. A provider recognises both forms of a stored name
(`refs.parse_stored`), so a value planted in the clear under a part's prefix is found as one
of the site's is. The settings file, the checkout and the record of whose store it is are the
site's; `init-store` on a part's path is refused.

## Public halves

`init` writes the public half of a generated secret, and `put` the half of a value imported
into a slot with a pair generator, to `<public root>/<ref>.pub`: the bytes a consumer installs
verbatim and a newline, mode 0644, create-only, opened by descriptor from `/` so no link can
redirect it. The operator commits it to the site (`secret put` prints the file). A public file
without its private ref makes `init` refuse, and `check` reports it.

For `put`, the value must be what the slot's generator makes, else nothing is stored. A half
already in place and equal stays; a different one refuses the put, and `--replace` swaps both,
restoring the old half if anything fails before the new value is stored.

The public file is written before the private half is put, so no failure leaves a private key
nothing can pair again. A failed put: present in the provider (a commit not pushed), the file
stays; absent, it goes; when `exists` itself fails it stays, since an orphan is a `check` finding
while a lost half is unrecoverable. `SecretExists` or `TransactionConflict`: another writer won,
the file goes.

`check` reports a stored `generate` ref of a `pair` generator without its public file; it does not
repair it. The operator imports the same value again with `put --replace`, or removes the ref and
runs `init`; on a `pinned` slot, `rm` and a create-only `put`.

## What a site provides

- `site.yml`: `secrets: {type, routes?}` (the key list of `site.yml`:
  `model/README.md`).
- The store behind each provider type it names: for git-crypt the store
  repository ([providers.md#what-the-store-repository-holds](providers.md#what-the-store-repository-holds)),
  for the keychain the shared group.
- In a git-crypt store repository, no `.gitignore` pattern matching a ref
  path ([providers.md#what-the-store-repository-holds](providers.md#what-the-store-repository-holds)).
- On every controller: the settings file above, and the store unlocked
  (git-crypt; a store closed between runs unlocks itself for each run) or the keychain
  reachable; the settings file and the
  git-crypt clone (not a worktree, its git dir inside it, no symlink
  anywhere in the git dir, no `include` or `includeIf` in its repo
  config) at real paths under the passwd home below a `secrets`
  directory, spelled as on disk, run by a user with a passwd entry and
  with `$HOME` unset or equal to the passwd home
  ([Boundary 1](#boundary-1-the-path-rule)); git at least
  `gitcrypt.MIN_GIT`, checked
  ([providers.md#the-checkout](providers.md#the-checkout)); the checkout root 0700 and
  owned by the user who runs the store
  ([providers.md#the-checkout](providers.md#the-checkout)).
- On a controller that also runs agents: the exported key under a
  `secrets` directory or off the controller; the deny fragment in the site
  repository's `.claude/settings.json`
  ([Obligation 1](#obligation-1-the-deny-fragment)); agents in worktrees,
  converge from the root checkout on `main`
  ([Boundary 2](#boundary-2-the-converge)); the root checkouts outside
  any agent's write allow
  ([Obligation 2](#obligation-2-the-converges-inputs)).
- The git-crypt key in human custody; no tool here writes or moves it.
- `public/` committed after each `init` and each `put` into a pair slot.
