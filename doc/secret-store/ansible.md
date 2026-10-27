# The secret plugins of `fundament.core`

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

An error names the ref, what failed and the state of the provider holding
it (`locked`, `denied`, ...), so a run that stops says whether the fix is an
unlock, a setting or a missing value.

## lookup `secret`

Returns the value of each ref decoded by its kind: `text` and `hash` as a
string, `record` as a dict of strings, all wrapped unsafe, so a value is
never templated. `exists=true` returns booleans instead. A `blob` is never
returned; `secret_file` delivers it.

**Lazy binding.** A secret role input is bound to a string that is
templated only where a task uses it:

```
idp_admin_password: "{{ lookup('fundament.core.secret', 'service/idp/admin-password') }}"
```

The value is read only when a task that uses it runs; it never enters
every host's variables, and a host whose tasks never use it never causes a
read. For the same reason there is no vars plugin. The profile layer
that writes these bindings is not built yet.

## secret_file

Delivers a ref as a file on the target (`ref`, `dest`, `owner`, `group`,
`mode`, `on_differ`). The value is read on the controller into memory and
never written to the controller's disk:

- **Pipelining is required**, and the action refuses before any module
  call without it. Without pipelining Ansible writes the module, and with
  it the bytes, to a temporary file; core's `copy` and `template` write a
  controller temporary file in any case.
- **The bytes travel only when needed.** The action's module runs at most
  twice: first with the sha256 only. Equal: attributes are fixed and the
  task ends. Absent, or differing with `on_differ: replace`: the second run
  carries the content (`no_log`) in the pipelined payload, and the module
  writes a 0600 temporary file beside `dest` and renames it over `dest`.
  The temporary file is `.fundament-<name>.<random>`: unique, so a run
  killed before the rename cannot block the next, and carrying the
  product's temp prefix ([../host/index.md#product-names](../host/index.md#product-names)),
  which the leftover sweep looks for. It is removed on any failure.
- **`on_differ: fail`** (the default) keeps a present file with other
  content and fails: a key a target already uses (a pool key) is never
  overwritten by accident.
- Check mode sends no bytes.
- A ref no slot derives is delivered as a blob, byte for byte.
- The result carries no value and is always `no_log` ([no_log](#no_log)).

## secret_put

Writes back a credential a target minted (`ref`, `src`, `remove_src`,
`replace`). The action slurps `src` from the target into memory and puts it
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
public fields; a slot whose gate is not `generate` is refused
([index.md#store-operations](index.md#store-operations)). A present ref is
unchanged.

## secret_gate

Phase 0 of the profile table, once on the controller before any host
changes (`slots`: refs to gate, default every slot the site derives; a ref
no slot derives is refused).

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

Check mode lists the absent refs and changes nothing.

## no_log

`secret_file` and `secret_put` hold a value: before any module call they
set the task's `no_log`, because core derives a module invocation's
`no_log` from the task, and a task without it would let the target log
the invocation (the checksum, the slurp). Their results are `no_log` too.
`secret_gate` and `secret_init` results are not: missing refs and public
fields are what the operator needs to see.

With the model's revision 3 not built, a site derives no slots yet
([index.md#site-view](index.md#site-view)).
