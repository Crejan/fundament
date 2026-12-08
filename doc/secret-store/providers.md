# Providers

*Explanation.*

A provider type is a class registered in `fundament.secrets.providers`
(`fundament_secrets.provider`). It moves bytes and nothing else: `status`,
`get`, `exists`, `put(replace=) -> bool` (`False` when a replace met
identical bytes and nothing changed), `list`, `delete`, and its `limits`.
`prepare_write` (a no-op unless the provider overrides it) repairs what
an interrupted write left, as its `put` would: `Store.put`, `init` and
`put_minted` call it before the reads they run ahead of the write, so
those reads see the repaired store; `Store.gate` calls it only when a read
is refused on a provider that one of its `generate` slots routes to (a gate
with none stays a read).
`refresh`, `unpushed` and `push` (none, none and `0` unless the provider overrides them) are for
a provider with a copy of its own on the controller
([The refresh before a run](#the-refresh-before-a-run),
[Unpushed commits at a run's end](#unpushed-commits-at-a-runs-end)).
`planted` (none unless the provider overrides it) is the refs whose value
took no key to put there, for `check`
([What a read checks](#what-a-read-checks)).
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
| `denied` | the platform refused, a local store path breaks the path rule ([index.md#boundary-1-the-path-rule](index.md#boundary-1-the-path-rule)), the git-crypt git dir holds a symlink or its git reads configuration other than its own ([The checkout](#the-checkout)), the store is another site's or not a store, the git-crypt checkout is not private, it is mid-rebase, mid-merge or detached ([Interrupted runs](#interrupted-runs)), a failed expunge left plaintext objects ([Three checks](#three-checks-keep-plaintext-off-the-remote)), or the checkout's commit holds a ref that is not encrypted ([What a read checks](#what-a-read-checks)) |
| `unconfigured` | a required setting is missing, or a setting names nothing usable (a git-crypt checkout that does not exist or is a worktree), or the controller's git is older than `gitcrypt.MIN_GIT` |

## git-crypt

`fundament_secrets.gitcrypt.GitCrypt`, type `git-crypt`: one file per ref in
an unlocked checkout of the store repository, one transaction per write.

Settings (`GitCrypt.settings_schema`): `checkout` (absolute; the top of a
checkout whose branch tracks a branch of `remote`; when the settings file
names none, `gitcrypt.default_checkout`: `~/.config/fundament/secrets/<site>.<base domain>`
([index.md#whose-store-it-is](index.md#whose-store-it-is)) under the real
passwd home, beside the settings file, under the path rule as any; a named one wins; a missing directory or a worktree is `unconfigured`,
and every operation raises `SettingsError`; a path outside the rule is
`denied`), `remote`, `lock_wait_sec`, `key_name` (empty for the default key,
else the name given to `git-crypt init -k`), and `unlock`, `unlock_fallback`, `unlock_timeout_sec`
(the store [closed between runs](#closed-between-runs)). Ref `a/b/c` is the file `<checkout>/a/b/c`, mode
0600, written atomically.

### The checkout

Before every operation, reads and `status` included, in this order:

1. `checkout` exists (nothing there is no store, `unconfigured`, naming
   `init-store`, and no git runs for it; the rule's on-disk reading of a
   not yet created default's parents would otherwise name a missing
   `~/.config`) and passes the path rule
   ([index.md#boundary-1-the-path-rule](index.md#boundary-1-the-path-rule))
   before any git call; git is at least `gitcrypt.MIN_GIT` (`git
   --version`, read once per process), since the store's rebase needs
   `--no-update-refs` ([Interrupted runs](#interrupted-runs)); the
   checkout is a directory.
2. Its git dir and common dir, as git reports them
   (`rev-parse --path-format=absolute`, symlinks resolved by git), pass
   the rule too: they hold the unlocked key and the repo config. A git dir
   that differs from the common dir is a worktree and is refused, since
   worktrees take separate locks while sharing the objects an expunge
   rewrites; the store is a clone. A clone made with
   `--separate-git-dir` outside the segment is refused by the rule.
3. Nothing anywhere under the git dir is a symlink: one walk, links never
   followed (`gitcrypt._linked`), so whoever can change a link target
   cannot move the key, the config, the refs or the objects. The walk
   stops past `gitcrypt.WALK_LIMIT` entries and refuses rather than check
   half, naming `git gc` (auto-gc is off, so loose objects accumulate).
   From half the bound on, `GitCrypt.walk_warning` names the count and
   the bound; `fundament secret check` and the converge pre-flight print
   it, and the store stays usable. The gc is the operator's, by hand, in
   the store checkout:

   ```
   git -C <checkout> gc
   ```

   What holds the key, the configuration and the objects is also held to
   the rule by path and listed by `paths()` (`gitcrypt._contents`):
   `config` (it names git-crypt's filter programs), `info/` (per-repo
   attributes, which route the filter, and excludes), `git-crypt/` and
   everything under it (the unlocked key), `objects/`, `objects/info/`,
   `objects/info/alternates`, and every object store an alternates file
   names, followed through their own alternates.
4. The store's git reads only its own `-c` pairs and the git dir's
   `config` (`git config --list --show-origin` under the hermetic
   environment): a value from any other origin is refused, and so is any
   `include.*` or `includeIf.*` key, active or not, since an include pulls
   a file the rule does not hold, whose filter program would see every
   value, and an inactive `includeIf` turns active on another branch or
   path.

   A path or link that breaks the rule in steps 1 to 4, and a foreign
   configuration, is `StoreDenied`, status `denied`; an old git, a
   missing directory or a worktree is `SettingsError`, status
   `unconfigured`.
5. No interrupted run is left in it ([Interrupted runs](#interrupted-runs)).
6. It is exactly the top of a git checkout on a branch.
7. [The sentinel](#the-sentinel): a keyless clone is `locked` whatever its
   mode.
8. The root is mode 0700 and owned by the calling user; otherwise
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

### Creating a store

```
fundament secret init-store [--remote URL]
```

A store is usable only once it has a remote: without `--remote` the store is made, and `status`
prints `unconfigured` (`the branch tracks nothing, not a branch of origin`) until the remote is
added and the branch pushed (`gitcrypt.py`, `init_store` and `_branch`).

The command first records the site's repository in the settings file, made
where there is none (`owner.record`,
[index.md#whose-store-it-is](index.md#whose-store-it-is)), so no store is made
without one; then `GitCrypt.init_store` makes the store at `checkout` (the
default when the settings file names none, its parents created beside the
settings file):

1. The path passes the rule; `git-crypt` is on `PATH` (else the refusal
   names the package); git is at least `MIN_GIT`.
2. The directory does not exist, or exists empty: a directory in use is
   refused, since an existing store is opened as it is and a second
   controller clones the remote with git. Created or kept at mode 0700.
3. `git init -b main`, `git-crypt init` (with `-k key_name` where set),
   `.gitattributes` putting `**` under the filter except itself, the
   [sentinel](#the-sentinel) naming the site, one commit `store: init
   <site>`, whose sentinel blob is verified to be ciphertext (check 3
   [below](#three-checks-keep-plaintext-off-the-remote)). A failure in this
   step removes the directory again.
4. With `--remote`, the URL is added as `remote` and the branch pushed with
   `-u`, so every operation's upstream exists; a failed push leaves the
   store with its remote and names the push to make by hand. Without it,
   the outcome names the `remote add` and `push -u` to run: nothing works
   on the store before its branch tracks one.

The refusals of 1 and 2 are `SettingsError`, exit 2 of the command.

**An unlocked checkout holds the key and the plaintext.** `.git/git-crypt/`
holds the unlocked key, and every ref in the tree is plaintext while the
checkout is unlocked, which it is on a working controller, or, where the store is
[closed between runs](#closed-between-runs), for the length of a run. The default
lies under `~/.config`: a dotfile synchroniser, a cloud-synced home or a
backup of `~/.config` must leave `~/.config/fundament/secrets/` out, or it
copies every value and the key wherever it goes. The same holds for any
named `checkout`. The exported key (`git-crypt export-key`) stays in human
custody, outside any synced or backed-up directory, and is what unlocks a
new controller's clone.

### Closed between runs

A store with `unlock` or `unlock_fallback` set, or whose clone holds `key.passphrase.age` at its
root, is locked between runs. A store with none of the three is left open as it was, and `status`
says `left open between runs`. Each command that opens the store (every operation does: reads and
`status` included) first unlocks the clone for its run, and the last run to end locks it again:
`git-crypt lock`, which leaves ciphertext in the checkout and no key in the git dir.

Settings:

| Setting | Meaning |
|---|---|
| `unlock` | An argv, run without a shell, whose standard output is the exported key. Its terminal is the operator's; its standard input is the run's where that is a terminal, else closed, so nothing a run is given on a pipe or from a file reaches it; its standard error is shown. The product does not know which tool it is: for example `["age", "-d", "-i", "<identity>", "<wrapped key>"]` with an identity bound to the Secure Enclave (a touch per run). |
| `unlock_fallback` | The same, tried when `unlock` fails (a refused touch, a missing tool, no answer in `unlock_timeout_sec`). Empty and the clone holds `key.passphrase.age`: `age -d` of that file, whose passphrase prompt is age's own on the terminal: on `/dev/tty`, else on its standard input (`age` 1.3.2, `internal/term`). |
| `unlock_timeout_sec` | How long one command may take, default 120. |

A fallback after a failed `unlock` prints one line first (`the unlock command failed; the
passphrase opens the store instead, or press Ctrl-C`) and runs only where there is a terminal
(`/dev/tty` opens, or standard input is one: an account a run reaches by `sudo -u` may not open the
caller's terminal by name); a
run from a script fails at a refused touch and opens nothing. The key goes from the command's
output to `git-crypt unlock -` in memory: it is never in an argument, a message or a file, and
the product does not read, keep or log a passphrase. An unlock that fails names the reason and
leaves the store closed; a key that is not the store's is refused by git-crypt.
`key.passphrase.age` is the store's key wrapped under a passphrase with `age -p`, kept in the
store's remote at the root and outside git-crypt's coverage (`key.passphrase.age !filter !diff`
in `.gitattributes`), so that a new machine needs the clone and the passphrase and a dead Mac
never closes the store. The wrapping is the operator's, in a Terminal of their own
([../operate/new-controller.md](../operate/new-controller.md#close-the-store-between-runs)); an
agent session never opens the store (`CLAUDECODE=1`: refused as locked).

How it holds (`fundament_secrets.custody`): two lock files in the clone's git dir beside the
store's own lock. `fundament-store.open` is held shared by every process that has the store open,
so the kernel drops a process's claim however it ends. `fundament-store.opening` is exclusive
while one process unlocks, so two runs never unlock at once and two runs on one site do not lock
the store under each other: the first to open unlocks, the last to end locks. A process ends by
dropping its claim and trying the exclusive lock without waiting: got it, nobody else holds the
store and it is locked; not got, whoever holds it locks later. A failure to lock (a dirty tree, a
missing `git-crypt`) is one line, `the store stays open: <why>`, and the command's exit code is
what it would have been.

For a failure, a `TERM` or `HUP`, and `SIGKILL`, a watcher: a small process started with the
opening, in a session of its own, that waits for the end of a pipe only the run holds and then
does the same close. It holds no key and no lock. An ansible-playbook the converge starts, and
its workers, find the store held by their parent (`FUNDAMENT_STORE_HELD` names the clone) and
open nothing.

What each command holds the store open for: `converge` and `play` the whole run; `ssh` and `cp`
until the agent has the key and the pins are read (a session that stays for hours keeps no store
open); `secret`, `person`, `controller check`, intake and iso for the command; `check`, `flows`
and `doc` open none. `secret hold` holds it for as long as the command it is given runs, and what
that command runs finds it held: a held script is one run, with one opening
([cli.md#one-opening-for-a-script](cli.md#one-opening-for-a-script)).

What it does not cover:

- While a run has the store open, all of it is readable to the account's session; whoever holds
  that session can wait for the next opening. A program that changes the unlock command or the
  `fundament` binary gets what they open. It shortens always to a run.
- A watcher that is killed too, or the machine switched off in a run, leaves the store open. The
  next command that opens finds it open with nobody holding it, says so in one line, uses it and
  closes it at its end.
- A converge killed with `SIGKILL` while ansible-playbook goes on: the watcher locks the store
  under the playbook's reads, which then fail as ciphertext. The run was killed. The same holds
  for what a `secret hold` ran when the hold is killed, and for what its command left running.
- A tree that is not clean cannot be locked (git-crypt refuses): the store stays open and says so.

The operator's trial of `age` with `age-plugin-se` on a Mac (a throwaway key): it asks for a touch
at every call, works with standard input closed and the output piped, and exits 1 on a refused
touch. Not verified: that trial through Python's `subprocess`, the typed passphrase of
`key.passphrase.age` on a Mac, the touch from another account's process
([../operate/new-controller.md](../operate/new-controller.md#hand-check-the-controller-account-and-the-closed-store)),
the watcher after a sleep of the Mac, a lock after a converge that wrote and pushed. The tests run
the real `git-crypt` with a command that prints the key.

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
3. After the commit, `git cat-file blob HEAD:<ref>` must be ciphertext,
   git-crypt's header and its 12-byte nonce in full; otherwise the commit is
   rolled back and expunged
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
tree entry is in no parent's tree) as a regular file gets check 3 when its
path is one `git check-attr filter` routes to a git-crypt key or is
ref-shaped: an editor's copy or a mistyped ref under the filter is as
secret as a ref, and a ref under an unfiltered pattern is still a ref.
The attributes are those of the clean checkout at HEAD, so a pending
commit that changes `.gitattributes` is judged by the new ones. Merge
commits and type changes (a symlink turned file) are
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

### What a read checks

Whoever may push to the remote (its host's administrator, a taken push
credential) can commit any blob over any ref, without the key. git-crypt
passes a file that is not encrypted through to the unlocked checkout with a
warning and exit 0, so `git pull` brings it in as a value (git-crypt 0.7.0 on
Debian checks one of up to 22 bytes out empty instead). They cannot read a
value that way, they would choose one. So `get` returns a value only when it
was encrypted in the commit, under the shared lock:

1. the ref is a regular file in the checkout (else `SecretMissing`), and no
   longer ciphertext (else `StoreLocked`);
2. the checkout's commit (`HEAD`) holds a blob at the ref: a file that is
   untracked or only staged is refused;
3. that blob is ciphertext, header and nonce in full: git-crypt 0.7.0 makes
   an empty file of a shorter one and exits 0, which check 4 would take;
4. `git-crypt smudge`, with the store's key, makes of that blob exactly what
   the file holds.

Check 3 alone would not do. A `.gitattributes` in the commit that sets
`working-tree-encoding` recodes a blob before the filter, so one that starts
with the header arrives as text without it, which git-crypt passes through;
and on a file system that folds case (macOS), a path of the commit that
differs from the ref in case, or in a letter that folds to the same one, is
written to the ref's file while the ref's blob stays as it was. Neither takes
the key. Check 4 also refuses a file edited by hand, and a ciphertext that was
tampered with. It needs `git-crypt` on `PATH`, and `key_name` where the store
has a named key (`SettingsError` otherwise).

A refusal is `SecretPlanted`, a `StoreDenied` (exit 4), naming the ref, the
commit that last changed it and where to look. Nothing is changed or removed:
what is at the ref is evidence, and the repair is the operator's
([../operate/failed-converge.md#a-value-that-is-not-encrypted-in-the-commit](../operate/failed-converge.md#a-value-that-is-not-encrypted-in-the-commit)).
`exists` and `list` do not ask, so a gate counts a planted ref as filled: it
generates and mints nothing there, and an optional feature with one counts as
enabled; the value is refused where it is read. A run's
[refresh](#the-refresh-before-a-run) refuses before the gate. `status` is
`denied` and `fundament secret check` has a finding per ref while the commit
holds one that check 3 refuses, read with one `git ls-tree` and one `git
cat-file --batch`; what check 4 alone refuses is found by the read, which
`check` does for every slot.

What no read can tell: an older value of the ref brought back, and one ref's
ciphertext put at another ref. Both were encrypted with the key, and git-crypt
binds a ciphertext to no path and no time. A ref removed is missing. A value
that was planted and read by a release without these checks is in use.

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

### The refresh before a run

Reads never fetch; a converge, a play, `ca list` and `ca revoke` call `refresh` before anything of the run
reads the store ([../converge/index.md#the-store-refresh](../converge/index.md#the-store-refresh)).
It is steps 1, 2 and 4 of the transaction: the lock (operation `refresh`), the clean tree, the
fetch, then the rebase under the marker, which on a clone without commits of its own is a
fast-forward. Before the clean tree, every ref of the clone's commit must be encrypted there, and
between the fetch and the rebase every ref that the remote's tip changes, else `SecretPlanted`
naming the refs and the commit of each, with nothing of the checkout changed
([What a read checks](#what-a-read-checks)).
A fetch that fails is `StoreUnreachable` naming the remote and its URL. A clone only
ahead of its remote holds all the remote has and passes; its commits stay for the next write's
step 3 to push. A clone that diverged is refused with `TransactionConflict`, naming both commits;
nothing is pushed, merged or reset, since a pending commit may hold a minted value
([A conflicting pending commit](#a-conflicting-pending-commit)).

### Unpushed commits at a run's end

`unpushed` answers the commits of `@{upstream}..HEAD`, oldest first, each as its short id and
subject (`secret: <op> <ref>`, no value), with the checkout and the remote's name; None for none.
It takes the shared lock and fetches nothing. `push` is the transaction's step 3 alone: the
lock (operation `push`), the clean tree, the check that every pending blob is ciphertext, the
push with its rebase; it answers how many commits it sent and raises `NotPushed` where they
stay. A run asks for it at its end
([../converge/index.md#the-end-of-run-check](../converge/index.md#the-end-of-run-check)).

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
killed in the network leaves none. The marker holds a fresh random nonce;
it is removed after a success or the store's own abort.

The nonce binds the marker to the one rebase it guards. The store's
rebase is interactive only to run the store's own sequence editor, which
leaves the todo list untouched and copies the nonce into
`rebase-merge/fundament-store.nonce`: the one hook that runs after git
has created the state directory and before the first pick.
`--empty=drop --no-autosquash --no-update-refs` keep the list what a
plain rebase replays whatever the repo config says; `--no-update-refs`
needs the git `gitcrypt.MIN_GIT` names, checked in step 1 of [The
checkout](#the-checkout). A rebase is the store's only when its state
directory (`rebase-merge` or `rebase-apply`) holds the marker's nonce.

A rebase without the nonce while the marker is present is unbound: a
store run killed as its rebase began, before its editor ran, or an
operator's rebase started after a hand abort left the marker. Nothing
tells the two apart, so it is never aborted and never named for `git
rebase --continue`, which would replay a store's half-started rebase.
Without a marker (or with a partial one, which matches nothing), a rebase
is the operator's. A `MERGE_HEAD` is the operator's too, since the store
never merges.

A marker with no rebase in progress is a run's that died before its
rebase began, or one a hand abort left: the next read or write removes it
under the store's lock, where no rebase of the store's runs.

In step 5 of [The checkout](#the-checkout), before the branch check, the
provider looks for `rebase-merge`, `rebase-apply` and `MERGE_HEAD` in the
git dir and for a detached HEAD, and when one is there it takes the lock.
A live transaction rebases only under the exclusive lock, so a state still
seen under the lock is no live run's:

- the store's own dead rebase: a write (`put`, `rm`, `init`, a minted
  value, each through `prepare_write` or the transaction) takes the lock
  exclusive, aborts it, removes the marker and goes on, and so does a
  converge's secret gate that has a `generate` slot (check mode included);
  a read is denied naming `git rebase --abort` and the marker's removal, or
  the next write, which does both;
- an unbound rebase: never aborted; reads and writes are denied naming
  `git rebase --abort` and the marker's removal, or, for an operator who
  started that rebase, the marker's removal alone;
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
rm <git-dir>/fundament-store.rebasing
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
  `GIT_CONFIG_GLOBAL` set to the null device); the repo config, which
  still names git-crypt's filter programs, is a real file under the path
  rule and the only configuration file read, with no include
  ([The checkout](#the-checkout), steps 3 and 4);
- names the remote's programs on the command line
  (`gitcrypt.RECEIVE_PACK` on push, `gitcrypt.UPLOAD_PACK` on fetch and
  `ls-remote`), so a `remote.<name>.receivepack` or `uploadpack` in the
  repo config, which git runs locally for a path remote, is ignored. A
  `-c` default would not do: git keeps the first value of either key, so
  the repo config's wins;
- inherits no `GIT_*` variable from the caller (`GIT_DIR`,
  `GIT_CONFIG_COUNT`, `GIT_CONFIG_PARAMETERS` and the rest), except the
  ssh command and `GIT_SSH_VARIANT` ([Unattended git](#unattended-git));
- sets `GIT_NO_REPLACE_OBJECTS` (`gitcrypt.GIT_ENV`), which outranks any
  config: git reads the objects a commit holds, never a `refs/replace/`
  substitute. The converge's boundary check runs under the same
  environment
  ([../converge/index.md#the-boundary](../converge/index.md#the-boundary));
- runs with hooks, commit signing, fsmonitor and auto-gc off, and with
  `core.excludesFile` and `core.attributesFile` set to the null device:
  the user's global ignore and attributes files are no config, so
  dropping the global config does not turn them off (a global ignore
  pattern would refuse refs as ignored);
- commits as `fundament-secrets <secrets@<hostname>>`, so a store commit
  needs no identity from the operator's configuration.

One thing of the account's own system and global configuration does apply,
to the calls that contact a remote or name its URL (`gitcrypt.remote_env`):
how the remote is reached. `url.<base>.insteadOf` and `pushInsteadOf`,
`core.sshCommand` and `ssh.variant` are read as the account's git reads them
(includes too) and handed to those calls, so a deploy key behind a host
alias works for the store as it does for `git fetch` in the clone. They are
the account's own files, as `~/.ssh/config` is, which ssh reads anyway.

Identity, signing and credential helpers in the account's configuration do
not apply to the store: an https remote that needs a helper is not reached. The git-crypt probe's `--clone`
runs with a copy of the same environment and `-c` set and names the
remote's programs the same way, and refuses a git older than the store's
minimum (`tools/probe/gitcrypt.py`,
`hermetic_env`, `hermetic_config`, `REMOTE_PROGRAMS`).

### Unattended git

`GIT_TERMINAL_PROMPT=0`, and `GIT_SSH_COMMAND` is always set: the caller's
`GIT_SSH_COMMAND`, else, on a call that contacts a remote, the account's
`core.sshCommand` ([Hermetic git](#hermetic-git)), else the caller's
`GIT_SSH` quoted as a command, else `ssh -o BatchMode=yes`. `GIT_SSH_VARIANT` passes through: it tells git the
option syntax of a caller's ssh wrapper and runs nothing. A gate runs
unattended, so git and ssh fail rather than ask for a password, a
passphrase or a host key. Git ranks
`GIT_SSH_COMMAND` above `core.sshCommand`, so a `core.sshCommand` in the
store's repo config has no effect. An ssh setting for the store goes into
`GIT_SSH_COMMAND` or `~/.ssh/config`.

Inside a converge's play (the gate, a value a task writes) `SSH_AUTH_SOCK`
names the run's own agent
([../converge/index.md#hermetic-ansible](../converge/index.md#hermetic-ansible)). A key that
only the caller's agent holds reaches the store for the refresh before the play and not from
inside it: give the store a key file that `~/.ssh/config` names, or an `IdentityAgent` there.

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
admin's Mac receives it by sync. Service `fundament/<site>.<base domain>`
([index.md#whose-store-it-is](index.md#whose-store-it-is)), account the ref, always in the data-protection keychain and synchronisable, in the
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
