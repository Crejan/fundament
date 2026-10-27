# Providers

A provider type is a class registered in `fundament.secrets.providers`
(`fundament_secrets.provider`). It moves bytes and nothing else: `status`,
`get`, `exists`, `put(replace=) -> bool` (`False` when a replace met
identical bytes and nothing changed), `list`, `delete`, and its `limits`.
A `put` that raises did not complete; that does not say whether the value
was stored (an interrupt after the push leaves it on the remote,
`NotPushed(committed=True)` leaves it committed locally). A caller that
must know asks `exists`, as `Store.init` does before it removes a public
half ([index.md#public-halves](index.md#public-halves)). Its
`settings_schema` is the contract with the controller settings file
([index.md#controller-settings](index.md#controller-settings)); the keys,
types and defaults below are cited from there, not copied.

`status` answers one of `provider.STATES`:

| State | Meaning |
|---|---|
| `usable` | operations will run |
| `locked` | the store holds ciphertext only (git-crypt checkout without its key) |
| `unreachable` | the remote or the keychain daemon did not answer |
| `denied` | the platform refused, the store is another site's or not a store, or the git-crypt checkout is not private |
| `unconfigured` | a required setting is missing, or a setting names nothing usable (a git-crypt checkout that does not exist or lies outside a `secrets` segment) |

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

### The checkout

Before every operation, reads and `status` included, in this order:

1. The real path of `checkout` has a `secrets` segment
   ([index.md#the-agent-boundary](index.md#the-agent-boundary)); otherwise
   `SettingsError`, status `unconfigured`, before any git call.
2. It is the top of a git checkout on a branch.
3. [The sentinel](#the-sentinel): a keyless clone is `locked` whatever its
   mode.
4. The root is mode 0700 and owned by the calling user; otherwise
   `StoreDenied`, status `denied`. Git checks files out at the umask's mode
   (0644 on pull and unlock), so only the root keeps them from other local
   users; one check on the root has no window and nothing to forget on a
   new code path, where a chmod after each pull would.

```
chmod 700 /home/admin/secrets/example-store
```

A ref is read and written only as a regular file whose real parent is the
directory it names inside the checkout. A symlink at the ref, a symlinked
directory on the way, or a parent resolving elsewhere is refused
(`StoreDenied`) on `get`, `exists`, `put` and `delete`; a write checks
before it creates directories and again after. Reads open with
`O_NOFOLLOW` and check the open file is regular; the temporary file of a
write is `O_NOFOLLOW` and set to 0600 on its descriptor.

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
   refused before any commit. The check runs again after the pull, which
   may have changed `.gitattributes`.
3. After the commit, `git cat-file blob HEAD:<ref>` must start with the
   git-crypt header; otherwise the commit is rolled back and expunged
   ([The transaction](#the-transaction), step 7) and the write fails before
   any push.

Expunging a caught plaintext commit: `ORIG_HEAD` is deleted, the reflogs of
HEAD and the local branch, the only ones that held the commit, are expired,
and `git gc --prune=now` runs, so the plaintext blob leaves this clone's
object store. `gc` rather than `prune`: an object an automatic gc already
packed survives a prune. Every other ref and reflog (an operator's
stashes) keeps its objects reachable and survives the gc.

Before pending commits are pushed ([The transaction](#the-transaction),
step 3), check 3 runs over every regular-file ref each of them adds or
changes; symlinks are skipped, since git-crypt never filters one and reads
refuse them. A process killed between its commit and its check leaves
exactly such an unverified commit:

- plaintext commits at the tip (no sound commit after them): dropped and
  expunged, nothing pushed, and the write fails naming the refs ("committed
  in plaintext and never pushed"); the values named are created again;
- plaintext under a sound later commit: nothing is pushed and nothing
  changed, and every write fails ("under later unpushed commits"), because
  dropping it would drop the later value too. The error names each
  plaintext commit, its blob ids and the steps; a person runs them in that
  checkout, dropping each named commit newest first (dropping an older one
  first would rewrite the newer one's id):

```
git rebase --onto <commit>^ <commit>
git reflog expire --expire=now HEAD <branch>
git gc --prune=now
git cat-file -e <blob>
```

The `rebase` runs once per named commit; the `cat-file` check must fail
for every named blob. The next write then pushes the sound commits.

`get` also refuses a file that is still ciphertext in the checkout.

### The transaction

Every `put`, `replace` and `delete`, in order. A write first checks
coverage (check 2) and that the store's `.gitignore` does not match the ref
path (`git check-ignore`): git refuses to add an ignored path, and no reset
or clean removes an ignored file, so the plaintext would stay in the
checkout, served by `get` and blocking every later `put`. The refusal comes
before any write rather than a rollback that cleans ignored files, which
could remove an operator's own.

1. Lock: `flock` exclusive on `<git-dir>/fundament-store.lock` (per clone,
   untracked, left in place), waiting up to `lock_wait_sec`; the holder
   (pid, host, operation, ref) is written in, and `LockBusy` names it.
   `get` and `exists` take the same lock shared, so a read never sees a
   file a pull or reset is rewriting in place, and may raise `LockBusy`
   after the same wait.
2. The tree must be clean, else `TransactionConflict`, nothing changed.
3. Commits left from an earlier call that could not push are blob-checked
   ([Three checks](#three-checks-keep-plaintext-off-the-remote)) and pushed
   first. When the remote is unreachable, `NotPushed`, nothing changed. When a
   pending commit conflicts with the remote, see
   [A conflicting pending commit](#a-conflicting-pending-commit).
4. `pull --rebase`; unreachable or failing, nothing changed.
5. The sentinel again, for a write the coverage and ignore checks again
   (the pull may have brought `.gitattributes` or `.gitignore`), then the
   create-only test (`put` on a present ref is `SecretExists`; `delete` of
   an absent ref `SecretMissing`) and, for a write, the prefix collision
   test ([index.md#refs](index.md#refs)).
6. Write. A replace with identical bytes stages nothing (git-crypt encrypts
   deterministically): no commit, and `put` returns `False`.
7. Commit `secret: <put|replace|delete> <ref>`, verify (check 3). Any
   failure or interrupt from the write up to the verified commit (no git
   identity, a failing `git add`, a failing `cat-file`, a plaintext blob,
   an interrupt) resets to the start commit, cleans the ref's path and
   removes this process's temporary file, and expunges once a commit was
   made: only a verified commit is ever left behind, and the next write
   finds a clean checkout.
8. Push, never forced. A rejected push is rebased and retried, bounded by
   `gitcrypt.PUSH_ATTEMPTS`; a rebase that fails is always aborted, so the
   checkout never stays mid-rebase.

Outcomes:

- Two writers on different refs both land; the remote only moves forward.
- Parallel writers on one clone queue on the lock; past `lock_wait_sec`
  they fail with `LockBusy`. Many refs are created in one controller task
  ([ansible.md#secret_gate](ansible.md#secret_gate)), not one per host.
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
than ask for a password, a passphrase or a host key. Every git call of the
store runs with `core.hooksPath=/dev/null` and `commit.gpgsign=false`: a
user's hook could print a diff (plaintext, under the git-crypt diff driver)
into an error message, and a signing prompt hangs an unattended gate; hooks
and commit signing configured globally do not apply to store commits.
`status(remote=True)`
adds `git ls-remote` and reports `unreachable` when it fails; the gate uses
that before it creates anything.

### What the store repository holds

- `.gitattributes` putting `**` under the git-crypt filter, except
  `.gitattributes` itself. A ref path outside coverage is refused by
  check 2.
- The sentinel `.fundament-store`, encrypted, naming the site.
- No `.gitignore` pattern that matches a ref path; such a ref is refused
  ([The transaction](#the-transaction)).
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
calling Python process. Every CoreFoundation result and Security constant
is checked: a NULL fails with `SecretError` instead of crashing in
`CFDictionarySetValue`, and everything created so far is released. A signed helper, if it is needed, implements the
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
