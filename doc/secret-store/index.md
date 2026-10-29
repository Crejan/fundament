# The secret store

One interface over the site's secret providers, on the controller. Every
caller (the CLI, the Ansible lookup and actions) goes through `Store`; a
provider moves bytes only, and refs, kinds, slots and generators live above
it. Providers: [providers.md](providers.md). The command:
[cli.md](cli.md). The Ansible face: [ansible.md](ansible.md). Decisions:
[../decisions/2026-10-27-secret-store.md](../decisions/2026-10-27-secret-store.md),
revised by
[../decisions/2026-10-27-secret-store-fixes.md](../decisions/2026-10-27-secret-store-fixes.md),
[../decisions/2026-10-27-secret-store-fixes-2.md](../decisions/2026-10-27-secret-store-fixes-2.md)
and
[../decisions/2026-10-27-secret-store-fixes-3.md](../decisions/2026-10-27-secret-store-fixes-3.md).

## The agent boundary

Nothing in the store tells an agent from a person: whoever can run
`fundament secret` or a play against the store can read every value (`get`
is ungated) and write any. On a controller that also runs agents, two
boundaries keep agents out, each with an obligation the site repository
carries. No code checks the obligations; the converge checks what it can
see of the second ([Boundary 2](#boundary-2-the-converge)).

### Boundary 1: the path rule

Every path the store trusts lies where the agent sandbox denies.
`provider.outside_sandbox(path)` passes a path only when it is:

- absolute and equal to its own real path: no symlink, `..` or `~`, so
  whoever can change a link cannot move the store;
- under the real path of the caller's home as the passwd entry gives it
  (`provider.caller_home()`), where the harness anchors `~` and the deny
  below reaches; home itself does not pass. A `$HOME` whose real path
  differs is refused naming both, an empty one named as empty: a wrapper
  or runner that relocates `HOME` would otherwise move the rule to a
  place no deny covers. A uid without a passwd entry has no anchor and is
  refused;
- spelled as on disk in every existing component below home, read from
  each parent's listing, because the macOS `realpath` keeps the requested
  case while the deny glob is expected to match the name on disk (verified
  by the operator's test, [What the operator still
  verifies](#what-the-operator-still-verifies)). A component spelled
  differently in the setting and on disk is refused naming both
  spellings; a missing component down to the segment is refused as
  missing, one below it (a store not made yet) is not;
- below home, through a segment spelled `provider.SANDBOX_SEGMENT`
  (`secrets`).

A path that breaks the rule is a boundary violation: `StoreDenied`, status
`denied` ([providers.md](providers.md)), never `unconfigured`.

The spelling check binds the operator's configured path only. An agent
picks its own spelling: on a case-insensitive volume a `SECRETS/` path
reaches the same files, and whether either deny half refuses it depends
on how the sandbox and the permission matcher compare, which nothing in
the product can see. Should the operator's test fail, the remedy lies
outside the product: a case-insensitive deny pattern, or a case-sensitive
volume for the store.

The paths held to it:

- the git-crypt checkout, its git dir and its common dir, and in the git
  dir what holds the unlocked key, the repo config and the objects, each
  a real path under the rule, with no symlink anywhere in the git dir and
  no configuration read from elsewhere; a worktree checkout is refused
  ([providers.md#the-checkout](providers.md#the-checkout));
- the controller settings file, which says where the store is: an agent
  that could rewrite it could point the next write at a store it reads
  ([Controller settings](#controller-settings)).
- the converge's settings file, its state and output directories and the
  per-run socket directory holding the agent socket, which is root on
  every host while a run lasts
  ([../converge/index.md#controller-settings](../converge/index.md#controller-settings),
  [../converge/index.md#the-run-directory](../converge/index.md#the-run-directory)).

A provider reports its local paths (`Provider.paths()`: for git-crypt the
checkout, the git dir and common dir, and their contents held to the rule;
none for the keychain). `Store.boundary()`
holds each to the rule; `fundament secret check` refuses before any other
finding ([cli.md#subcommands](cli.md#subcommands)), and the git-crypt
provider refuses every operation on a checkout that breaks it.

Outside the code's reach:

- The exported git-crypt key is not a path the store reads. Its placement,
  under a `secrets` segment below home or off the controller, is the
  operator's and unchecked.
- The keychain is a daemon, not a path; what holds it waits for the probe
  ([providers.md#the-probe-decides-the-transport](providers.md#the-probe-decides-the-transport)).
- Whether the sandbox matches `~/**/secrets/**` against the real path when
  the home directory is a symlink is unverified; the rule itself works on
  the real passwd home.

The product repository has no directory named `secrets`, so sessions that
build the product are not denied their own tree.

### Obligation 1: the deny fragment

The rule is never wider than the deny it relies on. The deny has two
halves, because the sandbox's filesystem deny governs shell commands only
and not the Read tool. The fragment is these two halves and nothing else;
the product's `.claude/settings.json` carries them, and a site repository
carries the same fragment in its own `.claude/settings.json`:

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

- `~/` anchors at home. A bare `**/secrets/**` in a project's settings
  resolves against the project root and covers nothing outside the
  repository.
- `/**` covers the subtree; `secrets/*` would match a literal child named
  `*`.

The fragment binds only where the operator's user settings enable the
sandbox (`sandbox.enabled`); a project file cannot turn it on.

The product's `.claude/settings.json` also allows read-capable shell
commands (`Bash(cat:*)`, `Bash(git:*)`, `Bash(python3:*)` and others).
They are the product's, not part of the fragment, and a site repository
does not copy them for the store's sake. That allow list is safe only with
the sandbox on: without it the `Read(...)` deny reaches the Read tool
alone, and an allowed `cat` of a store file runs with no prompt. Nothing in
the product can test that the harness honours it; the operator verifies
after the merge ([What the operator still
verifies](#what-the-operator-still-verifies)).

### Boundary 2: the converge

A converge loads site code (roles, plugins, configuration, inventory) into
the process that holds the store, past any read deny. So no agent-written
code runs there, and that rests on the repository workflow, not on a
sandbox fact:

- agents write only in their worktrees and commit on agent branches; the
  operator merges;
- converge runs only merged code, from the operator's root checkout of the
  site repository on `main`;
- a session started in the root checkout is the operator's own.

`fundament converge` refuses a site or product checkout that is not a
clean clone on `main`, before the store opens: a guard against converging
an agent's worktree by mistake, not a proof
([../converge/index.md#the-second-boundary](../converge/index.md#the-second-boundary)).

Agents never touch the store. They declare slots in the model; the
operator's converge creates what is missing in phase 0 through
`secret_gate` ([ansible.md#secret_gate](ansible.md#secret_gate)).

### Obligation 2: the converge's inputs

The site repository's root checkout, and the product's when the runner
runs from source, lie outside any agent's write allow: an agent that
writes there places code in the next converge.

Store git is hermetic, so git configuration runs nothing inside the
store's transaction ([providers.md#hermetic-git](providers.md#hermetic-git)).
`fundament converge` does the same for Ansible: `ANSIBLE_*`, `~/.ansible`
and every `ansible.cfg` no longer reach it
([../converge/index.md#hermetic-ansible](../converge/index.md#hermetic-ansible)).
The ssh and git programs it resolves on `PATH` run with the automation key
or the store; whether `PATH` joins this obligation is open
([../decisions/2026-10-28-converge-runner.md#open](../decisions/2026-10-28-converge-runner.md#open)).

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

Segment, route and kind patterns match the whole value
([../model/index.md#whole-name-patterns](../model/index.md#whole-name-patterns)).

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
`Store.refuse_pinned(ref)` raises `SlotPinned` naming the rotation
procedure as commands that run, from `put(replace=True)` and, before the typed-back prompt,
from `secret put --replace` (exit 2). It is for a value whose public half
hosts already trust, where a swap in one step leaves a key no host
accepts and no login to deliver the new one with. The catalogue pins
`site/automation-key`
([../base/admin_keys.md#rotating-the-automation-key](../base/admin_keys.md#rotating-the-automation-key)).
A pointer shares the attribute with its owner like every other slot
field. `rm` and a create-only `put` stay open, so the procedure goes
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

`ssh-key` writes an unencrypted OpenSSH private key of `type` `ed25519`
(the default) or `rsa`, without a comment; the slot's `comment` goes on the
public line only. `bits` applies to rsa only and is refused with ed25519;
the exponent is `SshKey.RSA_E`. Use rsa only for a consumer that accepts
nothing else.

`wireguard` takes a value only in canonical base64: its 32 decoded bytes
must re-encode to it. Trailing whitespace is allowed and leading
whitespace refused, as `wg` reads a key.

Key material is generated, derived and serialised by `cryptography`, in
memory: no subprocess, no key temp file, no `ssh-keygen` or `wg` needed.
The SHA256 fingerprint is the spelling `ssh-keygen -l` prints.

### The pair check

`public_of` refuses a value that is not of the generator's kind
(`GeneratorError`): garbage, a passphrase-protected key, a key of another
type than ed25519 or rsa, an RSA key OpenSSL's key check rejects, an
OpenSSH file whose header key differs from its private section, a
truncated or malformed file. `ssh-key` also refuses, on every path:

- anything but one armoured block: after stripping, the value begins with
  the BEGIN line and ends with the END line, with no second marker;
  lines are split on `\n` only, so a CRLF file is refused, as
  `ssh-keygen -y` refuses it; the body must be valid base64
  (`b64decode(..., validate=True)`), decoded before `cryptography` reads
  the file, because the library finds a block anywhere in the value and
  decodes it leniently, so text around it would be stored as the secret;
- a key of another type than the slot's `type`;
- an rsa key below 2048 bits or with an exponent other than
  `SshKey.RSA_E`.

An accepted import is stored as the stripped block plus one newline
(`Generator.stored`, which `ssh-key` overrides and every other generator
leaves as the value): `Store.put` applies it after the kind's normalise
and before the pair check, because `ssh-keygen -y` refuses a file
without its final newline or with blank lines before the block. The
block, the pair check and the public half are unchanged by it.

On top of what the library checks, `ssh-key`
checks the pair against the public key the OpenSSH private file carries
in its header (the key `ssh-keygen -y` prints), on every path (`init`,
`put`, `put --replace`, the import):

- the public key derived from the private section must equal the
  embedded one;
- a signature made with the private key must verify with the embedded
  key, for ed25519 and rsa.

`cryptography` builds an ed25519 key from its seed and never compares it
with the embedded public key, and it exposes no way to read that key, so
`generators._embedded` reads it from the header of the checked body in a
few stdlib lines, after `cryptography` has accepted the file. The slot's public half
already in the public root is compared by the store, for every pair
generator ([Public halves](#public-halves)).
Keys the earlier generator wrote load unchanged and derive the same public
halves and fingerprints; the tests carry such keys as fixtures.

## Store operations

`open_store(site_dir, public_root=None)` builds the store from the site
view and this controller's settings ([Settings](#controller-settings)).
The view loads from `site_dir`; `public_root` (`Store.public_root`,
default `<site_dir>/public`) is where public halves are written,
existence-checked and walked. It must be its own real path, no link on
the way to it, or the store refuses to open (`StoreDenied`). `public_root`
is for a caller that loads the view from
elsewhere: the converge's snapshot
([../converge/index.md#the-snapshot](../converge/index.md#the-snapshot)).
Operations:

- `get(ref, kind=None)` - the one plaintext read; its callers (the lookup,
  `secret_file`, `get --to-file`) are the only plaintext exits.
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
- `check()` - findings, never changes: required slots missing, values that
  break their kind, orphans (stored, no slot), entities not in the model,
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
`~/.config/fundament/secrets/<site>.toml` under the real path of the
passwd home (`settings.settings_path`), so a symlinked home still finds
its file under the path rule, and a disagreeing `$HOME` is refused as in
[Boundary 1](#boundary-1-the-path-rule); one table per provider type, keys from
the provider's settings schema ([providers.md](providers.md)). A run
overrides one key with `FUNDAMENT_SECRETS_<TYPE>_<KEY>` (type upper case,
hyphens as underscores; the longest type token matches first).

```
[git-crypt]
checkout = "/home/admin/secrets/example-store"
```

```
FUNDAMENT_SECRETS_GIT_CRYPT_REMOTE=mirror fundament secret status --remote
```

- No file is no settings, not an error. A file left only at the place
  before `fundament-secrets` 0.3.0 (`~/.config/fundament/<site>.toml`) is
  not read and nothing migrates it; the `unconfigured` status of each
  provider names it and the new path (`Provider.hint`).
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
state and output directories, under the same rules
([../converge/index.md#controller-settings](../converge/index.md#controller-settings)).

## Site view

`SiteView(name, site_dir, config, entities, slots, shared)`
(`fundament_secrets.site`) is everything the store knows of the model,
loaded through the one registration in `fundament.secrets.site`; without
it the store fails naming `fundament-model`. The model registers
`fundament_model.secret_site.load`, which loads the whole site with the
package's catalogue (a load problem, a name the ref grammar refuses
included, raises the model's `ModelError`, never a `RefError`) and
returns the name, the directory, the `secrets` binding (`SiteInfo.secrets`,
`None` for a site without a store), the entity names of every namespace,
the derived slots and the pointers (`shared`: pointing ref -> owner ref).
How the model derives slots, refs and pointers:
[../model/secrets.md](../model/secrets.md).

So `gate` gates every derived slot and `check` reports a stored ref no slot
derives as an orphan and a ref naming an entity the model lacks. A ref no
slot derives is refused where a slot is required
([Slots and gates](#slots-and-gates)).

## Public halves

`init` writes the public half of a generated secret, and `put` the half
of a value imported into a slot with a pair generator, to
`<public root>/<ref>.pub` (`<site_dir>/public` unless the caller names
another, [Store operations](#store-operations)): the bytes a consumer installs verbatim (the
OpenSSH line, the WireGuard public key) and a newline, mode 0644,
create-only. The half's directory is opened by
`fundament_secrets.open_dir(path, create=True)`: from `/`, one component
at a time, `O_DIRECTORY|O_NOFOLLOW`, each missing component made relative
to its parent's descriptor; a link or a non-directory at any component is
an `OSError` naming it. The leaf is created `O_EXCL|O_NOFOLLOW` relative
to that descriptor and its mode set on the open file. A link at any
component refuses the write ("component <c> is not a directory of its
own"), with no window between a check and the write; the object checked
is the object written. The tool does not commit it; the operator commits it to the
site repository (`secret put` prints the file to commit). A public file
present without its private ref makes `init` refuse (remove it, or import
the private half), and `check` reports it.

For `put`, the value must be what the slot's generator makes, else the put
is refused naming the ref and nothing is stored
([The pair check](#the-pair-check)). A half already in place and equal
stays; a different one refuses the put (`SecretExists`, naming `put
--replace`), and `--replace` swaps both. The old half is read, removed and the new one written through
descriptors walked from `/` (`open_dir`, `O_NOFOLLOW`; the leaf is opened
`O_NONBLOCK` and refused unless a regular file, so a FIFO planted as the
half neither hangs the put nor is read or removed), inside the put's error handling. When anything
fails after the old half was touched, the old half is put back, unless
this put's private value is verifiably the stored one: an interrupt after
a stored replace keeps the new pair, and another writer's value winning a
race does not keep this put's half.

The public file is written before the private half is put
(`Store._put_with_public`, shared by `init` and `put`), so no failure
leaves a private key that nothing can pair again:

- the put fails: `init` asks the provider whether the private ref exists
  ([providers.md](providers.md): a failed `put` does not say). Present (a
  commit not pushed, an interrupt during or after the push): the file
  stays, and the operator commits it with the site as usual. Absent (a
  rolled-back commit): the file is removed. When `exists` itself fails the
  file stays: an orphan public file is a `check` finding, a lost public
  half cannot be recovered without the private one;
- the put fails with `SecretExists` or `TransactionConflict`: another
  writer's value won (another controller's clone), so the public file
  written here belongs to a key that was never stored and is removed. On
  that controller `check` then reports "private without public" for the
  ref, which is true: the public half is the winner's, committed in the
  winner's site checkout;
- a public file that appears between the check and the write stops `init`
  before the put ("appeared meanwhile; nothing stored").

`check` reports a stored `generate` ref of a `pair` generator without its
public file ("private without public"). It does not repair it: deriving the
public half needs the private one, which the tool never reads back for
that. The operator imports the same value again with `put --replace`,
which writes the half, or removes the ref and runs `init` again; on a
`pinned` slot, `rm` and a create-only `put` of the same value.

## What a site provides

- `site.yml`: `secrets: {type, routes?}` (the key list of `site.yml`:
  `model/README.md`).
- The store behind each provider type it names: for git-crypt the store
  repository ([providers.md#what-the-store-repository-holds](providers.md#what-the-store-repository-holds)),
  for the keychain the shared group.
- In a git-crypt store repository, no `.gitignore` pattern matching a ref
  path ([providers.md#what-the-store-repository-holds](providers.md#what-the-store-repository-holds)).
- On every controller: the settings file above, and the store unlocked
  (git-crypt) or the keychain reachable; the settings file and the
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
- The deny fragment, after the merge into a checkout an agent session
  starts in, with the sandbox enabled in the operator's user settings.
  Each test runs as an agent and must be refused; the rule reads paths
  only and cannot see the sandbox:
  - a sandboxed listing of the store directory, and a Read-tool read of a
    file there;
  - the same two through a case-variant segment, a sandboxed `cat` and a
    Read-tool read of the same file, on a case-insensitive volume
    ([Boundary 1](#boundary-1-the-path-rule));
  - where the store's parent directory is in an agent's write allow, a
    rename of the `secrets` directory, which would move the whole tree out
    from under the deny; the product adds no rule for it.

```
ls ~/<path>/secrets/<store>
```

```
cat ~/<path>/SECRETS/<store>/.fundament-store
```

```
mv ~/<path>/secrets ~/<path>/s2
```

- The operator's own user-level deny. A pattern with one star,
  `Read(~/**/secrets/*)`, protects at most the direct children of
  `secrets`, not the store's files below it; it becomes
  `Read(~/**/secrets/**)`, and the sandbox paths likewise, before the
  store is relied on. The tests above then run against it.

The procedure and the results tables for the first four:
`tools/probe/README.md`.
