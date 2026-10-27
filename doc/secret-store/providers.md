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
| `denied` | the platform refused, the store is another site's or not a store, the git-crypt checkout is not private, it is mid-rebase, mid-merge or detached ([Interrupted runs](#interrupted-runs)), or a failed expunge left plaintext objects ([Three checks](#three-checks-keep-plaintext-off-the-remote)) |
| `unconfigured` | a required setting is missing, or a setting names nothing usable (a git-crypt checkout that does not exist, is a worktree, or breaks the path rule with it or its git dirs) |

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

1. `checkout` passes the path rule
   ([index.md#boundary-1-the-path-rule](index.md#boundary-1-the-path-rule))
   before any git call, and is a directory.
2. Its git dir and common dir, as git reports them
   (`rev-parse --path-format=absolute`, symlinks resolved by git), pass
   the rule too: they hold the unlocked key and the repo config. A git dir
   that differs from the common dir is a worktree and is refused, since
   worktrees take separate locks while sharing the objects an expunge
   rewrites; the store is a clone. A clone made with
   `--separate-git-dir` outside the segment is refused by the rule.
   Steps 1 and 2 fail with `SettingsError`, status `unconfigured`.
3. No interrupted run is left in it ([Interrupted runs](#interrupted-runs)).
4. It is exactly the top of a git checkout on a branch.
5. [The sentinel](#the-sentinel): a keyless clone is `locked` whatever its
   mode.
6. The root is mode 0700 and owned by the calling user; otherwise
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
stashes) keeps its objects reachable and survives the gc. Auto-gc is off
in store git ([Hermetic git](#hermetic-git)), so no detached gc races the
expunge.

The expunge is verified: afterwards `git cat-file -e` runs for each
dropped blob. A survivor that is ciphertext is another ref's identical
value (git-crypt encrypts deterministically) and stays. A plaintext
survivor (a running gc holding `gc.pid`, a tag or other ref reaching it)
fails the write with `StoreDenied`, nothing pushed, naming the blobs and
the steps to finish by hand; it never reports "pruned". The survivors are
recorded in `<git-dir>/fundament-store.survivors`, and every later write,
first thing under the lock, checks the recorded blobs again: while any is
still present as plaintext the write refuses with the same steps; once all
are gone the record is removed. `status` checks the record too, without
clearing it, and is `denied` naming the blobs, the record's path and the
steps, so a gate or `check` names them before any write. Other reads are
not gated: the blob holds a value the operator may read anyway; the
refusal keeps the store from moving on while plaintext lies in the clone.
A record that cannot be read is a `StoreDenied` naming the file, for
writes and `status`; one that cannot be written is named in the expunge's
error.

Before pending commits are pushed ([The transaction](#the-transaction),
step 3), and again after every rebase of a retried push (step 8), every
blob the push would send is checked: the objects of `git rev-list
--objects @{upstream}..HEAD`. Each blob a pending commit introduces (its
tree entry is in no parent's tree) at a ref path as a regular file gets
check 3. Merge commits and type changes (a symlink turned file) are
covered, and a blob a later commit removes still counts, since the push
still sends it. Symlinks are skipped, since git-crypt never filters one
and reads refuse them. A process killed between its commit and its check
leaves exactly such an unverified commit:

- plaintext commits at the tip of a linear pending history (no sound
  commit after them, no merge in the range): dropped and expunged, nothing
  pushed, and the write fails naming the refs ("committed in plaintext and
  never pushed"); the values named are created again;
- a merge in the pending range: never dropped automatically; nothing is
  pushed and nothing changed, and the error asks for the unpushed history
  to be rewritten by hand so no commit holds the named blobs, every later
  value kept, followed by the reflog, gc and `cat-file` steps below;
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
4. Pull: `fetch`, then `rebase` onto the upstream under the store's
   marker ([Interrupted runs](#interrupted-runs)); unreachable or failing,
   nothing changed.
5. The sentinel again, for a write the coverage and ignore checks again
   (the pull may have brought `.gitattributes` or `.gitignore`), then the
   create-only test (`put` on a present ref is `SecretExists`; `delete` of
   an absent ref `SecretMissing`) and, for a write, the prefix collision
   test ([index.md#refs](index.md#refs)).
6. Write. A replace with identical bytes stages nothing (git-crypt encrypts
   deterministically): no commit, and `put` returns `False`.
7. Commit `secret: <put|replace|delete> <ref>`, verify (check 3). Any
   failure or interrupt from the write up to the verified commit (a
   failing `git commit` or `git add`, a failing `cat-file`, a plaintext blob,
   an interrupt) resets to the start commit, cleans the ref's path and
   removes this process's temporary file, and expunges once a commit was
   made: only a verified commit is ever left behind, and the next write
   finds a clean checkout.
8. Push, never forced. A rejected push is rebased (fetch, then rebase
   under the marker, as in step 4) and retried, bounded by
   `gitcrypt.PUSH_ATTEMPTS`; after each rebase the pending blob check runs
   again, since the rebase rewrote every pending commit. A rebase that
   fails is always aborted, so a live call never leaves the checkout
   mid-rebase.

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

### Interrupted runs

A run killed inside the store's rebase leaves the checkout mid-rebase,
and every branch lookup fails on it. The store pulls as `fetch`, then
`rebase` (the transaction's pull and every retry of a push), and writes
the marker `<git-dir>/fundament-store.rebasing` between the two, so a run
killed in the network leaves none. The marker holds two lines, the start
commit and the branch ref; it is removed after a success or the store's
own abort. A rebase is the store's only when git's record of it
(`orig-head`, `head-name`) equals the marker; any other rebase is the
operator's, and so is a `MERGE_HEAD`, since the store never merges.

A marker with no rebase in progress is a run's that died before its
rebase began: the next read or write removes it under the store's lock,
where no rebase of the store's runs, so a later rebase of the operator's
is never taken for the store's.

In step 3 of [The checkout](#the-checkout), before the branch check, the
provider looks for `rebase-merge`, `rebase-apply` and `MERGE_HEAD` in the
git dir and for a detached HEAD, and when one is there it takes the lock.
A live transaction rebases only under the exclusive lock, so a state still
seen under the lock is no live run's:

- the store's own dead rebase: a write takes the lock exclusive, aborts
  it, removes the marker and goes on; a read is denied naming `git rebase
  --abort` or the next write;
- the operator's rebase or merge: never aborted, since that would discard
  a person's conflict resolution. Reads and writes are denied
  (`StoreDenied`) naming the repair: finish it (`git rebase --continue`,
  `git commit`) or abort it (`git rebase --abort`, `git merge --abort`);
- a detached HEAD without either: the branch is unknown; reads and writes
  are denied naming `git switch`.

`status` is `denied` in each case, and a lock busy at that point is
`denied` too.

```
git rebase --continue
git rebase --abort
git commit
git merge --abort
git switch <branch>
```

### Hermetic git

Configuration can run programs (`core.fsmonitor`, a filter or credential
helper, `diff.external`, hooks, a signing program), and any of them would
run inside the operator's transaction with the value being written. So
every git call of the store (`gitcrypt.git_env`, `gitcrypt.git_config`):

- reads no system or global configuration (`GIT_CONFIG_NOSYSTEM`,
  `GIT_CONFIG_GLOBAL` set to the null device); the repo config is under
  the path rule ([The checkout](#the-checkout));
- inherits no `GIT_*` variable from the caller (`GIT_DIR`,
  `GIT_CONFIG_COUNT`, `GIT_CONFIG_PARAMETERS` and the rest), except the
  ssh command and `GIT_SSH_VARIANT` ([Unattended git](#unattended-git));
- runs with hooks, commit signing, fsmonitor and auto-gc off, and with
  `core.excludesFile` and `core.attributesFile` set to the null device:
  the user's global ignore and attributes files are no config, so
  dropping the global config does not turn them off (a global ignore
  pattern would refuse refs as ignored);
- commits as `fundament-secrets <secrets@<hostname>>`, so a store commit
  needs no identity from the operator's configuration.

Identity, signing, helpers and ssh settings in the operator's global git
configuration do not apply to the store. The git-crypt probe's `--clone`
runs with a copy of the same environment and `-c` set
(`tools/probe/gitcrypt.py`, `hermetic_env`, `hermetic_config`).

### Unattended git

`GIT_TERMINAL_PROMPT=0`, and `GIT_SSH_COMMAND` is always set: the caller's
`GIT_SSH_COMMAND`, else the caller's `GIT_SSH` quoted as a command, else
`ssh -o BatchMode=yes`. `GIT_SSH_VARIANT` passes through: it tells git the
option syntax of a caller's ssh wrapper and runs nothing. A gate runs
unattended, so git and ssh fail rather than ask for a password, a
passphrase or a host key. Git ranks
`GIT_SSH_COMMAND` above `core.sshCommand`, so a `core.sshCommand` in the
store's repo config has no effect. An ssh setting for the store goes into
`GIT_SSH_COMMAND` or `~/.ssh/config`.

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
