# Secret store fixes

Branch `agent/secret-store-fixes`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-27-secret-store.md](2026-10-27-secret-store.md).

## Change

The first review of the secret store: the agent boundary moves from a
terminal check to the sandbox's path rule, writes go only into the slots
that allow them, and the git-crypt provider, the keychain transport, the
secret plugins, `get --mode` and the git-crypt probe are hardened.
`fundament-secrets` 0.2.0, `fundament.core` 0.3.0.

## Decisions

1. **The agent boundary is the sandbox's path rule, not a terminal.**
   Every local store path, the git-crypt checkout and the exported key,
   lies under a `secrets` path segment (`provider.SANDBOX_SEGMENT`), which
   the agent sandbox denies; the real path counts. `check` refuses a store
   path outside it, and the product repository has no directory of that
   name. Reason: any pseudo-terminal passes a typed-back ref, so it keeps
   no agent out; a denied path does. Revises
   `2026-10-27-secret-store.md#5`. Home:
   [../secret-store/index.md#the-agent-boundary](../secret-store/index.md#the-agent-boundary).
2. **The git-crypt provider refuses every operation on a checkout outside
   a `secrets` segment**, `SettingsError` and status `unconfigured`, before
   any git call; `check` reports it through `Store.boundary`. Reason: with
   `check` alone, every other operation ran against a store any agent
   could read; the controller's setting is what is wrong, hence a settings
   error rather than a denial. Home:
   [../secret-store/providers.md#the-checkout](../secret-store/providers.md#the-checkout).
3. **Agents never touch the store; minting is a converge step.** Agents
   declare slots in the model; the operator's converge creates missing
   values in phase 0 through `secret_gate` in one task with `run_once`.
   Reason: with the boundary a path, no agent reaches the store at all, and
   per-host tasks would queue parallel forks on the store's lock. Revises
   `2026-10-27-secret-store.md#5`. Home:
   [../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate).
4. **The typed-back ref is a typo guard for `rm` and `--replace` only;
   `get` is ungated; `put` (create) and `import` no longer ask.** Reason: a
   typo guard matters only where a value is overwritten or removed; a gate
   on reads would only inconvenience the operator, since the path rule
   already decides who reaches the store. Revises
   `2026-10-27-secret-store.md#5`. Home:
   [../secret-store/cli.md#rules](../secret-store/cli.md#rules).
5. **A play writes only a `mint` slot, and replaces only where the slot
   declares `replace`.** `Slot.replace`, slot key `replace`, default false,
   refused on any other gate; `secret_put` checks the rule
   (`Store.mintable`) before it reads the target. Reason: a `stop` slot is
   the operator's import and a `generate` slot its generator's; a replace
   is right only for a target that re-mints and has already voided the old
   value. Home:
   [../secret-store/ansible.md#secret_put](../secret-store/ansible.md#secret_put).
6. **A ref no slot derives is refused by `init`, `secret_init`,
   `secret_put` and the lookup's value read; the lookup's `kind` only
   asserts the slot's kind. The operator's `put --from-file` and `import`
   keep an explicit kind for the migration.** `Store.init(ref)` takes no
   generator and no parameters; the CLI's `--generator` and `--param` are
   gone. Reason: a value created before its slot exists would later
   satisfy that slot's gate whatever the slot asks for; there is no escape
   hatch. Revises `2026-10-27-secret-store.md#22`. Home:
   [../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates).
7. **Every secret plugin refuses under Ansible debug**, the lookup
   included. Reason: debug mode prints module arguments and output past
   `no_log`, and a looked-up value lands in a task's arguments. Home:
   [../secret-store/ansible.md#debug-mode](../secret-store/ansible.md#debug-mode).
8. **`init` writes the public half before the private one**; after a
   failed put it removes the public file only when `exists` shows the
   private ref absent, and keeps it when the state is unknown. `check`
   reports "private without public" for a `pair` generator
   (`Generator.pair`) and does not repair it. Reason: a push failure after
   the commit, an interrupt after the push, or a public file appearing
   meanwhile left a private key no command could pair again; an orphan
   public file is a check finding, a lost public half is not recoverable;
   repair would need the private half read back. Home:
   [../secret-store/index.md#public-halves](../secret-store/index.md#public-halves).
9. **The git-crypt checkout root must be 0700 and owned by the caller**
   (`denied` otherwise, checked after the sentinel). Reason: git checks
   files out at the umask's mode; one check on the root has no window,
   where a chmod after each pull would. Home:
   [../secret-store/providers.md#the-checkout](../secret-store/providers.md#the-checkout).
10. **Refs are never read or written through a symlink**: `O_NOFOLLOW`,
    a regular-file check, the real parent inside the checkout. Reason: a
    symlink in the checkout would read or write outside it. Same home.
11. **Reads take the store's lock shared; any failure from the write up
    to the verified commit rolls back** to the start commit, cleans the
    path, removes the temporary file and expunges once a commit was made,
    an interrupt or a failing `cat-file` included. `Provider.put` states
    the contract: an exception says the call did not complete, not whether
    the value was stored; a caller that must know asks `exists`. Reason: a
    read must never see a file a pull or reset is rewriting; an unverified
    commit left behind was pushed unchecked by the next write; an
    interrupt after the push leaves the value stored although `put`
    raised. Revises `2026-10-27-secret-store.md#12`.
    Home:
    [../secret-store/providers.md#the-transaction](../secret-store/providers.md#the-transaction).
12. **The coverage check runs again after the pull; a caught plaintext
    commit is expunged by expiring the reflogs of HEAD and the local
    branch only, then `git gc --prune=now`.** Reason: the pull may change
    `.gitattributes`; a reset alone leaves the plaintext blob in the
    reflog and the object store; expiring every reflog emptied the stash's
    and the cleanup then deleted the operator's stashes; a plain prune
    leaves an object an automatic gc already packed. Revises
    `2026-10-27-secret-store.md#10`. Home:
    [../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote](../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote).
13. **Store git runs with hooks and commit signing off.** Reason: a hook
    could print plaintext into an error, and a signing prompt hangs an
    unattended gate. Home:
    [../secret-store/providers.md#unattended-git](../secret-store/providers.md#unattended-git).
14. **`secret_file` compares on the controller: the target receives only
    a per-call nonce and returns the HMAC-SHA256 of its own file; the
    action compares in constant time.** Module steps `digest`, `keep`,
    `write` (argument `step`, with `nonce` and `content`) replace the
    `checksum` argument; an unchanged file costs two content-free calls.
    Reason: any digest of the value sent to the target, plain or keyed,
    lets the target test guesses of a low-entropy value offline; one more
    round trip is cheaper. Revises `2026-10-27-secret-store.md#16`. Home:
    [../secret-store/ansible.md#secret_file](../secret-store/ansible.md#secret_file).
15. **`get --mode` refuses setuid, setgid, sticky and any group or other
    write; other-read is a warning.** Reason: a writable secret file lets
    another user swap the value; a world-readable consumer file is the
    operator's call. Home:
    [../secret-store/cli.md#rules](../secret-store/cli.md#rules).
16. **The keychain transport checks every CoreFoundation result** and
    fails with `SecretError`, releasing what it created. Reason: a NULL
    crashed the process instead of failing. Home:
    [../secret-store/providers.md#the-transport-seam](../secret-store/providers.md#the-transport-seam).
17. **The git-crypt probe flocks the product's lock file, checks the
    committed blob (case g), wipes `--work` only strictly inside its own
    checkout's `.cache`, and needs `--commit-random-value` for `--clone`.**
    Reason: a probe and a provider on one clone must exclude each other
    through one lock; the old exclusive-create lock read as held forever
    after any provider write; any other `.cache` (a tool cache) would have
    been removed recursively; `--clone` commits a value into a real store
    and must say so. Home: `tools/probe/README.md`.
18. **Pending commits are blob-checked before any push.** Plaintext
    commits at the tip are dropped and expunged, naming the refs;
    plaintext under a sound later commit stops every write, nothing
    changed, and the error names each commit, its blob ids and the repair
    (`rebase --onto` per commit newest first, reflog expiry, `gc
    --prune=now`, a `cat-file -e` check that must fail). Reason: a process
    killed between its commit and its check leaves its commit at the tip;
    dropping one under a later commit would drop that later value too;
    newest first keeps every named id valid while the steps run. Home:
    [../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote](../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote).
19. **A ref path the store's `.gitignore` matches is refused before the
    write**, before the lock and again after the pull. Reason: git refuses
    to add it and no reset or clean removes an ignored file, so the
    plaintext stayed in the checkout, served by `get` and blocking every
    `put`; cleaning ignored files in the rollback could remove an
    operator's own. Home:
    [../secret-store/providers.md#the-transaction](../secret-store/providers.md#the-transaction).

## Consequences

- On a controller that also runs agents, the store checkout and the
  exported key move under a `secrets/` directory; until then the git-crypt
  provider is `unconfigured` and `check` exits 2.
- The git-crypt checkout root is `chmod 700` on every controller; until
  then the provider is `denied`. Globally configured hooks and commit
  signing no longer apply to store commits.
- Before the model's revision 3 no ref has a slot: `init`, `secret_init`,
  `secret_put` and the lookup's value read refuse every ref, and values
  come in with `put --kind` and `import`.
- `put` and `import` run without a terminal; `rm` and `--replace` still
  ask for the ref typed back.
- `get --mode 0664` and the like fail; 0640 or 0600 work.
- A run with `ANSIBLE_DEBUG` fails at the first secret plugin.
- After "committed, not pushed" from `init` the public file is already in
  the site directory and is committed with the site as usual; a check
  finding "private without public" is repaired by deriving the public half
  or by `rm` and `init`.
- The real-remote probe run adds `--commit-random-value` to every
  `--clone` call; `--work` lies inside the checkout's `.cache`.
- A store repository's `.gitignore` must not match ref paths.
- After a filter misconfiguration a write may report plaintext commits
  dropped; the values it names are created again. One reporting plaintext
  "under later unpushed commits" is resolved by hand with the steps the
  error names:
  [../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote](../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote).
- An unchanged `secret_file` costs one more round trip.

## Open

- Not verified: an agent sandbox actually denying the store path (the
  rule reads paths only); the owner half of the root check with another
  uid; a real interrupt during a transaction (simulated); a real keychain
  add, update, delete or list; the probe's real-remote cases; a real
  `ansible-playbook` run under `ANSIBLE_DEBUG` or against a pipelined
  target; a real SIGKILL between commit and check (simulated by a
  hand-made plaintext commit); a real SIGINT after the push (simulated);
  `gc` time on a store clone with large packs.
- The exported git-crypt key is covered by the path rule only by the
  operator's placement: no provider reports it in `paths()`, so `check`
  cannot see it.
- The design note puts keychain access under the `secrets` segment too;
  the keychain has no local path (`Keychain.paths()` is empty), so nothing
  in the product holds the keychain to the rule. Left for the operator.
- The lookup with `exists=true` answers for a ref no slot derives; the
  refusal covers the value read only. Left for the operator.
