# Providers

A provider type is a class registered in `fundament.secrets.providers`
(`fundament_secrets.provider`). It moves bytes and nothing else: `status`,
`get`, `exists`, `put(replace=) -> bool` (`False` when a replace met
identical bytes and nothing changed), `list`, `delete`, and its `limits`. Its
`settings_schema` is the contract with the controller settings file
([index.md#controller-settings](index.md#controller-settings)); the keys,
types and defaults below are cited from there, not copied.

`status` answers one of `provider.STATES`:

| State | Meaning |
|---|---|
| `usable` | operations will run |
| `locked` | the store holds ciphertext only (git-crypt checkout without its key) |
| `unreachable` | the remote or the keychain daemon did not answer |
| `denied` | the platform refused, or the store is another site's or not a store |
| `unconfigured` | a required setting is missing, or a setting names nothing usable (a git-crypt checkout that does not exist) |

## git-crypt

`fundament_secrets.gitcrypt.GitCrypt`, type `git-crypt`: one file per ref in
an unlocked checkout of the store repository, one transaction per write.

Settings (`GitCrypt.settings_schema`): `checkout` (required, absolute; the
top of a checkout whose branch tracks a branch of `remote`; a missing
directory or any other checkout is `unconfigured`, and every operation
raises `SettingsError`), `remote`,
`lock_wait_sec`, `key_name` (empty for the default key, else the name given
to `git-crypt init -k`). Ref `a/b/c` is the file `<checkout>/a/b/c`, mode
0600, written atomically.

### The sentinel

`.fundament-store` at the top of the store repository, committed and
encrypted, `{"format": 1, "site": "<site>"}` once decrypted. Before every
operation, reads included, the provider reads it:

- it starts with the git-crypt header: `locked`;
- it is missing, unreadable, of another format, or names another site:
  `denied` (a checkout of another site's store is refused).

Why before every operation and not in `status` only: a clone without the
key still reports `filter: git-crypt` from `git check-attr`, because the
attribute comes from `.gitattributes` and the missing filter configuration
is invisible to it. A write from such a clone commits plaintext. The probe
did exactly that before it had the check.

### Three checks keep plaintext off the remote

Together, because each one alone has a gap:

1. The sentinel header, above.
2. Before a write, `git check-attr filter` on the path must say
   `git-crypt` (or `git-crypt-<key_name>`); a path outside coverage is
   refused before any commit.
3. After the commit, `git cat-file blob HEAD:<ref>` must start with the
   git-crypt header; otherwise the checkout is reset to the start commit and
   the write fails before any push.

`get` also refuses a file that is still ciphertext in the checkout.

### The transaction

Every `put`, `replace` and `delete`, in order:

1. Lock: `flock` on `<git-dir>/fundament-store.lock` (per clone, untracked),
   waiting up to `lock_wait_sec`; the holder (pid, host, operation, ref) is
   written in, and `LockBusy` names it.
2. The tree must be clean, else `TransactionConflict`, nothing changed.
3. Commits left from an earlier call that could not push are pushed first.
   When the remote is unreachable, `NotPushed`, nothing changed. When a
   pending commit conflicts with the remote, see
   [A conflicting pending commit](#a-conflicting-pending-commit).
4. `pull --rebase`; unreachable or failing, nothing changed.
5. The sentinel again, then the create-only test (`put` on a present ref is
   `SecretExists`; `delete` of an absent ref `SecretMissing`) and, for a
   write, the prefix collision test ([index.md#refs](index.md#refs)).
6. Write. A replace with identical bytes stages nothing (git-crypt encrypts
   deterministically): no commit, and `put` returns `False`.
7. Commit `secret: <put|replace|delete> <ref>`, verify (check 3).
8. Push, never forced. A rejected push is rebased and retried, bounded by
   `gitcrypt.PUSH_ATTEMPTS`; a rebase that fails is always aborted, so the
   checkout never stays mid-rebase.

Outcomes:

- Two writers on different refs both land; the remote only moves forward.
- Two writers on the same ref: one wins. The loser aborts its rebase, resets
  to its start commit (dropping only its own commit, since earlier pending
  commits were pushed in step 3), pulls, and stands clean at the remote's
  tip: `TransactionConflict`.
- The push fails after the commit (remote down, a server-side refusal that
  survives the rebase): the commit is kept, `NotPushed` "committed, not
  pushed", and the next write pushes it first.

`NotPushed.committed` tells a caller which case it met: `True` when this
call's value is committed in the checkout and only the push is owed,
`False` when nothing of this call changed. `secret_put` decides on it
([ansible.md#secret_put](ansible.md#secret_put)).

### A conflicting pending commit

A commit left unpushed by an earlier call may conflict with the remote (the
same ref written elsewhere meanwhile). It is never dropped or rebased away:
it may hold a minted value whose predecessor the target has already voided.
The rebase is aborted, the commit stays on the branch, and the call fails
with `NotPushed` naming the conflicting ref(s). From then on every write
through that checkout fails with the same message; `get`, `exists`, `list`
and `status` keep working on the clean, attached checkout. A person
resolves it in that checkout:

```
git pull --rebase
# resolve, keeping the minted value
git push
```

### Unattended git

`GIT_TERMINAL_PROMPT=0`, and `GIT_SSH_COMMAND` is `ssh -o BatchMode=yes`
unless the environment sets `GIT_SSH_COMMAND` or `GIT_SSH` or the checkout
sets `core.sshCommand`: a gate runs unattended, so git and ssh fail rather
than ask for a password, a passphrase or a host key. `status(remote=True)`
adds `git ls-remote` and reports `unreachable` when it fails; the gate uses
that before it creates anything.

### What the store repository holds

- `.gitattributes` putting `**` under the git-crypt filter, except
  `.gitattributes` itself. A ref path outside coverage is refused by
  check 2.
- The sentinel `.fundament-store`, encrypted, naming the site.
- One file per ref. `list` skips every path that is not a ref.
- A branch on the remote that the controllers' checkouts track.

Each controller holds an unlocked clone and names it in its settings file.

## keychain

`fundament_secrets.keychain.Keychain`, type `keychain`, macOS only: one
generic-password item per ref in a shared Apple Passwords group, so a second
admin's Mac receives it by sync. Service `fundament/<site>`, account the
ref, always in the data-protection keychain and synchronisable, in the
access group when one is set.

Settings (`Keychain.settings_schema`): `access_group` (optional) and
`max_bytes` (required). `max_bytes` has no default because the item size
limit is not measured yet; until the operator's probe run sets it, the
provider is `unconfigured`. It is the provider's `Limits.max_bytes`, so a
larger value is refused and the site routes that prefix to git-crypt
([index.md#routes-and-limits](index.md#routes-and-limits)).

Behaviour:

- `put` is create-only (a duplicate item is `SecretExists`); `replace`
  reads the item first and changes nothing when the bytes are identical,
  else updates, or adds when the item is absent.
- `list` converts account names of any length; a name that cannot be
  converted fails the call rather than dropping its ref from `list` and
  `check`.
- `status` reads an account no ref can be and expects "not found": that
  proves the daemon answers without touching an item.
- OSStatus mapping (`keychain.DENIED`, `keychain.UNAVAILABLE`): a missing
  entitlement and "interaction not allowed" (no UI session, a background
  run) are `denied`, with an error naming `tools/probe/README.md`; "not
  available" is `unreachable`; any other code is a `SecretError` carrying
  the code and its name.

### The transport seam

The operations above sit on `keychain_transport.Transport`, a protocol of
five raw calls (add, update, copy, delete, accounts) returning the OSStatus.
`SecItem` implements it with `ctypes` against Security.framework, from the
calling Python process. A signed helper, if it is needed, implements the
same protocol and nothing above it changes.

### The probe decides the transport

Whether an unsigned process may write a synchronisable data-protection item
into a shared group is not known yet: inside the agent sandbox every such
add was refused with the missing-entitlement code, which cannot be told
from the sandbox's own refusal. The reading of the operator's unsandboxed
run (`tools/probe/README.md`, variant `dp-sync`):

- add succeeds and the read-back is byte-identical: the direct transport
  stays;
- add fails with missing entitlement, auth failed, not available or a
  parameter error: the signed helper is built;
- "interaction not allowed" in a background run is `denied` either way:
  a run without a UI session cannot use the keychain;
- the item is absent from the shared group on the second admin's Mac: the
  SecItem API cannot reach the shared group at all, on either transport;
  the operator decides what replaces the keychain.
