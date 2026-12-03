# The secret plugins of `fundament.core`

*Explanation.*

A lookup and four actions, all running on the controller over
`fundament_secrets`. The options of each plugin are its `DOCUMENTATION`,
read by `ansible-doc` and, through `plugin_utils.secret_store.argument_spec`,
by the action's argument validation: one options dict, two readers.

```
ansible-doc -t lookup fundament.core.secret
ansible-doc fundament.core.secret_file
```

## What a play provides

- The play variable `fundament_site_dir`: the site directory the store is
  opened from. Every plugin fails without it, naming it.
- Pipelining for every host that receives a secret file
  ([secret_file](#secret_file)).
- The controller's settings file and an unlocked or reachable store
  ([index.md#what-a-site-provides](index.md#what-a-site-provides)).
- No Ansible debug mode ([Debug mode](#debug-mode)).

An error names the ref, what failed and the state of the provider holding
it (`locked`, `denied`, ...), so a run that stops says whether the fix is an
unlock, a setting or a missing value.

## lookup `secret`

Returns the value of each ref decoded by its kind: `text` and `hash` as a
string, `record` as a dict of strings, all wrapped unsafe, so a value is
never templated. `exists=true` returns booleans instead. A `blob` is never
returned; `secret_file` delivers it. A value is read only for a ref a slot
derives; any other is refused whatever `kind` says, and `kind` only asserts
the slot's kind.

**Host scope.** A ref is read or tested, `exists=true` included, only
for the task's host: it must be in
`host_slots(site, inventory_hostname)`
([../model/secrets.md#the-slots-of-a-host](../model/secrets.md#the-slots-of-a-host)),
its own slots, its services' and its command accounts'. Every ref of the
call is checked before the store is opened
(`plugin_utils.secret_store.scope_refusal`), and the refusal fails the
task naming host and ref; no `inventory_hostname`, or a host outside the
model, is refused too. So a site-wide slot or another host's slot is
never looked up. The one exception is a controller play: a task on the
implicit localhost reads, for the provider's API, the `site/provider/...`
slots its run declares in `fundament_play.controller_refs`
(`fundament_model.controller_refs`, written by `fundament play`,
[../converge/index.md#fundament-play](../converge/index.md#fundament-play))
and nothing else; a converge declares none, so no task of a converge reads
a provider slot on the controller ([../cloud.md](../cloud.md#controller-plays)). A delegated task looks up for the task's host, not the
delegate: a delegated become password is refused. Every action that
resolves a ref and hands its value to a host is bound by the same check
and refusal, for the host the bytes land on: [secret_file](#secret_file)
and `site_params` ([../core.md](../core.md)). A `run_once` task sees
the first host's name, so a lookup belongs in a per-host task. The site
loads once per process (`plugin_utils.secret_store._site`); in a converge
it is the run's read-only snapshot
([../converge/index.md#the-snapshot](../converge/index.md#the-snapshot)),
which cannot change under that cache.

**Lazy binding.** A secret role input is bound to a string that is
templated only where a task uses it:

```
idp_admin_password: "{{ lookup('fundament.core.secret', 'service/idp/admin-password') }}"
```

The value is read only when a task that uses it runs; it never enters
every host's variables, and a host whose tasks never use it never causes a
read. For the same reason there is no vars plugin. The binding is the
model's, never a param's: a lookup-shaped param is refused at load
([../model/roles.md#lookup-shaped-values](../model/roles.md#lookup-shaped-values)),
and the example renders only on a host that provides the service. The model's
bindings layer writes these lookups.

## secret_file

Delivers a ref as a file on the target (`ref`, `dest`, `owner`, `group`,
`mode`, `on_differ`). The value is read on the controller into memory and
never written to the controller's disk:

- **Host scope.** The ref must be in the scope of the host the file
  lands on, the lookup's check and refusal
  ([lookup secret](#lookup-secret)), applied first, before the store is
  read: `inventory_hostname`, or the delegate where the task has one. A
  node writes the host keys of the containers it creates
  ([../model/secrets.md#the-slots-of-a-host](../model/secrets.md#the-slots-of-a-host)).
- **Pipelining is required**, and the action refuses before any module
  call without it. Without pipelining Ansible writes the module, and with
  it the bytes, to a temporary file; core's `copy` and `template` write a
  controller temporary file in any case.
- **The bytes travel only when needed; the target never sees a digest
  of the value.** The module has three steps (`step`). `digest` carries
  only a nonce the action draws per call and returns whether `dest` is
  present and the HMAC-SHA256 of its own bytes under that nonce. The
  action computes the HMAC of the store's value itself and compares in
  constant time. Equal: `keep` sets the attributes and the task ends, so
  an unchanged file costs two content-free calls. Absent, or differing
  with `on_differ: replace`: `write` carries the content (`no_log`) in the
  pipelined payload, and the module writes a 0600 temporary file beside
  `dest` and renames it over `dest`. Any digest of the value sent to the
  target, plain or keyed, would let the target test guesses of a
  low-entropy value offline; the nonce makes every answer of the target
  unique. The module's digest is never passed on in the result.
  The temporary file is `.fundament-<name>.<random>`: unique, so a run
  killed before the rename cannot block the next, and carrying the
  product's temp prefix ([../host/index.md#product-names](../linux.md#the-library)),
  which the leftover sweep looks for. It is removed on any failure.
- **`on_differ: fail`** (the default) keeps a present file with other
  content and fails: a key a target already uses (a pool key) is never
  overwritten by accident.
- **`mode` follows the rule of `get --mode`**
  ([cli.md#rules](cli.md#rules)), applied first, before the store is read
  and before any module call: group or other write, setuid, setgid, sticky
  and symbolic modes fail the task; a world-readable mode is delivered with
  a warning in the result. An integer (YAML's unquoted `0400`) is taken as
  is, a string must be octal digits; the module receives the mode as octal
  text.
- Check mode sends no bytes.
- A ref no slot derives is refused, as by the lookup
  ([index.md#slots-and-gates](index.md#slots-and-gates)).
- The result carries no value and is always `no_log` ([no_log](#no_log)).

## secret_put

Writes back a credential a target minted (`ref`, `src` or `content`,
`remove_src`, `replace`) into a `mint` slot only: a `stop` slot is the
operator's import and a `generate` slot its generator's, and a ref no slot
derives is refused. `replace` is refused unless the slot declares it
([index.md#slots-and-gates](index.md#slots-and-gates)). The rule is checked
(`Store.mintable`) before `src` is read. Exactly one of `src` and `content`
is given.

`content` is a value the run already holds, a copy of something the target
keeps (an appliance's configuration,
[../network.md#the-configuration-snapshot](../network.md#the-configuration-snapshot)):
its UTF-8 bytes are compared with the stored value first, and where the ref
holds them already nothing is written, `changed: false`, without a remote.
Check mode compares too. A value committed but not pushed is stored
(`push_pending: true`); any other failure fails the task.

With `src` the action slurps it from the target into memory and puts it
create-only and kind-checked; a minted value is never lost:

- Stored: `src` is removed. A removal that fails fails the task, saying the
  value is stored and `src` must be removed by hand.
- Stored in the controller's checkout but not pushed (`NotPushed` with
  `committed`): the value counts as stored, `src` is removed, and the
  result is changed with `push_pending: true` and a warning. The next write
  through that checkout pushes it
  ([providers.md#the-transaction](providers.md#the-transaction)).
- Any other failure, including `NotPushed` without `committed`: `src`
  stays on the target.
- A ref that appeared meanwhile fails loudly: the target's old credential
  is already void, and the operator decides which value holds.
- An identical `replace` is `changed: false`.

The result is always `no_log` ([no_log](#no_log)).

## secret_init

Creates a ref through its slot's generator (`ref`) and returns only the
public fields; a slot whose gate is not `generate` and a ref no slot
derives are refused
([index.md#store-operations](index.md#store-operations)). A present ref is
unchanged. Each call is one store transaction under the store's lock; for
more than one ref, [secret_gate](#secret_gate) is the path.

## secret_gate

Phase 0 of the profile table, once on the controller before any host
changes. This is where missing values are created, in bulk, in one task
with `run_once`, by the operator's converge
([index.md#boundary-2-the-converge](index.md#boundary-2-the-converge)): per-host tasks against the store run as
parallel forks that queue on the store's lock
([providers.md#the-transaction](providers.md#the-transaction)).

`slots`, the refs to gate, has no default:

- absent: every slot the site derives, for a caller outside the
  converge;
- a list, the empty list included: exactly that list. The converge
  passes the slots of its run
  ([../model/secrets.md#the-slots-of-a-run](../model/secrets.md#the-slots-of-a-run)),
  so a limited run gates its own hosts only.

A ref no slot derives is refused.

`awaited`, refs of `slots` that a host the run does not converge writes, each to that host
([../model/secrets.md#a-slot-a-converge-writes](../model/secrets.md#a-slot-a-converge-writes)):
an absent one fails the run as a `stop` slot does, and the message names the host to converge.

`public_dir`, where the generated public halves are written,
existence-checked and walked: absent, the site directory's `public/`; set,
an absolute path that is its own real path and whose parent is a
directory, else the gate refuses. The converge loads the site from its
read-only snapshot and passes the operator's checkout
([../converge/index.md#the-snapshot](../converge/index.md#the-snapshot)),
so the halves land where they are committed.

```
- name: Secret gates of the run
  fundament.core.secret_gate:
    slots: "{{ fundament_run.slots }}"
    public_dir: "{{ fundament_run.checkout }}/public"
  run_once: true
```

0. A gate with a `generate` slot may write: a lookup refused for the store's own
   interrupted write is repaired and retried once ([providers.md#interrupted-runs](providers.md#interrupted-runs)).
1. Every absent required `stop` slot is collected first; if there is any,
   the gate fails once naming all of them, with no remote check and no
   change, so a down remote never hides what is missing.
2. Before the first `generate` or `mint`, the provider of each such absent
   slot (optional `generate` slots included) is checked with
   `status(remote=True)`, once per provider type. Not usable: the gate
   stops before any change.
3. Each absent `generate` slot is created through its generator
   (`generated`, its public fields), each absent required `mint` slot is
   listed in `to_mint` for the play, and each absent optional slot of the
   other gates in `disabled`, so its feature goes off visibly.

Check mode does the same. A `generate` slot is the product's own and the
same whenever it is created, and a dry run without it would fail at its first lookup:
the gate creates it, the run's summary names it on a `generated:` line, and its public
half lands in `public/` to commit. A missing `stop` slot fails the dry run with exit 3,
named, as it fails a real one; nothing prompts.

## Exit codes for the converge

A failed secret action's result carries `fundament_exit`, the code
`fundament converge` returns for it, the store CLI's
([cli.md](cli.md)): 4 when the store is locked, denied or unreachable, 3
when a value is missing (`plugin_utils.secret_store.exit_code`);
`secret_gate` sets 3 on missing `stop` slots. The converge's report
callback carries the first one of phase 0 to the runner
([../converge/index.md#exit-codes](../converge/index.md#exit-codes)).

## no_log

`secret_file` and `secret_put` hold a value: before any module call they
set the task's `no_log`, because core derives a module invocation's
`no_log` from the task, and a task without it would let the target log
the invocation (the content, the slurp). Their results are `no_log` too.
`secret_gate` and `secret_init` results are not: missing refs and public
fields are what the operator needs to see.

The slots a site derives: [../model/secrets.md](../model/secrets.md). Every
plugin refuses a ref no slot derives; the lookup's `exists=true` answers
for any derived ref in its host's scope
([index.md#slots-and-gates](index.md#slots-and-gates),
[lookup `secret`](#lookup-secret)).

## Debug mode

Ansible's debug mode (`ANSIBLE_DEBUG`) prints module arguments and module
output on the controller and into `log_path`, whatever `no_log` says. Every
secret action refuses under it before any module call, and the lookup
refuses too, since a looked-up value lands in a task's arguments the same
way (`plugin_utils.secret_store.debug_refusal`). A play is debugged without
its secret tasks.
