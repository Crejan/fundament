# Secret store fixes 2

Branch `agent/secret-store-fixes-2`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-27-secret-store.md](2026-10-27-secret-store.md) and
[2026-10-27-secret-store-fixes.md](2026-10-27-secret-store-fixes.md).

## Change

The second review of the secret store: the agent boundary becomes two
boundaries, the path rule exact and covering the git dirs and the settings
file, the deny it relies on shipped in the product's settings; store git
hermetic; the pending check, interrupted runs and the expunge made sound;
`secret_file` under the mode rule and the slot rule; the git-crypt probe's
`--clone` refusing pending commits. `fundament-secrets` 0.3.0,
`fundament.core` 0.4.0.

## Decisions

1. **The store has two boundaries.** The first is the sandbox's path rule
   (entries 2 to 5). The second: no agent-written code runs in the process
   that holds the store. A converge loads site code past any read deny, so
   this rests on the repository workflow: agents write in worktrees and
   commit on agent branches, the operator merges, converge runs only
   merged code from the operator's root checkout of the site repository on
   `main`, and a session started in the root checkout is the operator's
   own. The site repository carries the obligations: agents in worktrees,
   the root checkout and the controller's Ansible search paths
   (`ANSIBLE_*`, `~/.ansible`, `ansible.cfg`) outside any agent's write
   allow. No code checks them; a converge entry point that fixes its
   Ansible configuration and scrubs its environment is decided when that
   entry point is built. Reason: a read deny keeps no agent out of a
   process that runs the agent's code. Revises
   `2026-10-27-secret-store-fixes.md#1` and `#3`. Home:
   [../secret-store/index.md#the-agent-boundary](../secret-store/index.md#the-agent-boundary).
2. **The path rule is exact.** `provider.outside_sandbox` passes only an
   absolute path equal to its real path, under the real path of the
   caller's home, with a segment below home spelled `secrets` on disk
   (read from the parent's listing). Reason: the name match anywhere in
   the real path was wider than the harness's deny (a store in the temp
   directory passed), blind to case on APFS, and satisfied through a
   symlink anyone who can repoint it controls. Revises
   `2026-10-27-secret-store-fixes.md#1`. Home:
   [../secret-store/index.md#boundary-1-the-path-rule](../secret-store/index.md#boundary-1-the-path-rule).
3. **The git-crypt checkout's git dir and common dir pass the rule too; a
   worktree is refused**; `GitCrypt.paths()` returns all three, so `check`
   reports them. Reason: the git dir holds the unlocked key and the repo
   config; a worktree shares the objects an expunge rewrites under a lock
   of its own. Revises `2026-10-27-secret-store-fixes.md#2`. Home:
   [../secret-store/providers.md#the-checkout](../secret-store/providers.md#the-checkout).
4. **The controller settings file is
   `~/.config/fundament/secrets/<site>.toml` under the real path of home,
   held to the rule, owned by the caller and not group or other
   writable**, the default path and an explicit one alike. A file left at
   the old place is not read and nothing migrates it; the `unconfigured`
   status names it and the new path. Reason: the file says where the store
   is, so an agent that could rewrite it could point the next write at a
   store it reads; a default built on a symlinked `HOME` failed the rule
   and left the store unusable; a silently ignored old file reads as a
   missing setting.
   Replaces the path in `2026-10-27-secret-store.md#consequences`. Home:
   [../secret-store/index.md#controller-settings](../secret-store/index.md#controller-settings).
5. **The product ships the deny the rule relies on, home-anchored, in two
   halves**: sandbox `denyRead` and `denyWrite` on `~/**/secrets/**` and
   the permission deny `Read(~/**/secrets/**)` in `.claude/settings.json`;
   a site repository carries the same fragment. It binds only where the
   operator's user settings enable the sandbox; a project file cannot.
   Reason: a bare pattern in a project's settings resolves against the
   project root and covers nothing the product has; the sandbox deny
   governs shell commands, not the Read tool. Home:
   [../secret-store/index.md#obligation-1-the-deny-fragment](../secret-store/index.md#obligation-1-the-deny-fragment).
6. **The exported git-crypt key is the operator's placement, unchecked;
   the keychain waits for the probe.** The key goes under a `secrets`
   segment below home or off the controller. Reason: neither is a path the
   store reads. Settles the first two items of
   `2026-10-27-secret-store-fixes.md#open` that concern them. Home:
   [../secret-store/index.md#boundary-1-the-path-rule](../secret-store/index.md#boundary-1-the-path-rule).
7. **Store git is hermetic**: no system or global configuration, no
   global ignore or attributes file, no inherited `GIT_*` but the ssh
   command and `GIT_SSH_VARIANT`, hooks, signing, fsmonitor and auto-gc
   off, fixed identity `fundament-secrets <secrets@<hostname>>`;
   `GIT_SSH_COMMAND` is always set (the caller's, else `GIT_SSH` quoted,
   else `ssh -o BatchMode=yes`), so `core.sshCommand` never applies.
   Reason: configured programs (fsmonitor, filter and credential helpers,
   `diff.external`) ran inside the operator's transaction with the value
   being written; a detached auto-gc raced the expunge; the global ignore
   and attributes files are no config, and a global ignore pattern refused
   refs; `GIT_SSH_VARIANT` only describes a wrapper's option syntax. Revises
   `2026-10-27-secret-store-fixes.md#13` and
   `2026-10-27-secret-store.md#25`. Home:
   [../secret-store/providers.md#hermetic-git](../secret-store/providers.md#hermetic-git),
   [../secret-store/providers.md#unattended-git](../secret-store/providers.md#unattended-git).
8. **The pending check walks the objects a push sends**
   (`rev-list --objects @{upstream}..HEAD`), checks each blob a pending
   commit introduces at a ref path as a regular file, and runs again after
   every rebase of a retried push; a pending range with a merge is never
   dropped automatically. Reason: `diff-tree` printed nothing for a merge
   and skipped a type change, so both sent plaintext; a rebase rewrites
   every pending commit. Revises `2026-10-27-secret-store-fixes.md#18`.
   Home:
   [../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote](../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote).
9. **The store pulls as `fetch`, then `rebase`, with the marker
   `<git-dir>/fundament-store.rebasing` (start commit, branch ref) written
   between; the next write aborts only a rebase whose `orig-head` and
   `head-name` equal the marker; a marker with no rebase is removed under
   the lock by the next read or write; an operator's rebase or merge is
   refused naming how to finish or abort it; reads are denied in every
   case; a detached HEAD is never repaired automatically.** Reason: a run
   killed inside its rebase left the checkout unusable; the operator's git
   takes no store lock, so aborting every rebase found under the lock
   discarded an operator's conflict resolution; a marker written before
   `pull --rebase` outlived a run killed in the fetch and made the
   operator's later rebase count as the store's; the store never merges;
   without a rebase or merge the branch is unknown. Home:
   [../secret-store/providers.md#interrupted-runs](../secret-store/providers.md#interrupted-runs).
10. **The expunge is verified, and a failure blocks writes until it is
    finished**: `cat-file -e` per dropped blob after the gc; a plaintext
    survivor fails with the manual steps and is recorded in
    `<git-dir>/fundament-store.survivors`, which every later write checks
    first and refuses while any recorded blob is still plaintext;
    `status` is `denied` while it does, without clearing the record; an
    unreadable record is a `StoreDenied` naming it; a ciphertext survivor
    is another ref's identical value and stays. Other reads are not gated.
    Reason: a held `gc.pid` or another ref reaching the object left the
    plaintext in place while the write reported it pruned, and the next
    write went on with nothing looking again; `status` lets a gate or
    `check` name the survivors before any write. Revises
    `2026-10-27-secret-store-fixes.md#12`. Home:
    [../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote](../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote).
11. **`init` removes its public file when the put raises `SecretExists`
    or `TransactionConflict`**; every other failure keeps the `exists`
    rule. Reason: another writer's value won, so the half written here
    belongs to a key never stored. Revises
    `2026-10-27-secret-store-fixes.md#8`. Home:
    [../secret-store/index.md#public-halves](../secret-store/index.md#public-halves).
12. **`secret_file` applies the rule of `get --mode`, one library function
    `fundament_secrets.secret_mode`**, before the store is read; an
    integer mode is taken as is, a symbolic one refused. Reason:
    `secret_file` passed any mode, 0666 and 4755 included. Extends
    `2026-10-27-secret-store-fixes.md#15`. Home:
    [../secret-store/cli.md#rules](../secret-store/cli.md#rules).
13. **`secret_file` refuses a ref no slot derives; the lookup's
    `exists=true` answers for any ref.** Reason: `secret_file` delivered a
    pre-slot value as a blob while the lookup refused it; existence is no
    value. Revises `2026-10-27-secret-store-fixes.md#6` and settles the
    last item of `2026-10-27-secret-store-fixes.md#open`. Home:
    [../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates).
14. **The git-crypt probe's `--clone` refuses a clone ahead of its
    upstream**, checked under the store's lock before the pull, **and runs
    git as hermetic as the store**, with a copy of entry 7's environment
    and `-c` set kept in step by a comment. Reason: it pushed whatever was
    pending with no blob check, the case entry 8 closes in the product,
    and it ran the operator's configured programs against the real store;
    the probe stays stdlib and independent of the product. Revises `2026-10-27-secret-store-fixes.md#17`. Home:
    `tools/probe/README.md`.

## Consequences

- Move `~/.config/fundament/<site>.toml` to
  `~/.config/fundament/secrets/<site>.toml`, owned by the operator and not
  group or other writable; until then `status` names both paths.
- The git-crypt store is a clone, its checkout and git dir real paths
  under home below a directory named exactly `secrets`; a worktree or a
  `--separate-git-dir` outside it is `unconfigured`.
- A site repository adds the deny fragment to its `.claude/settings.json`,
  keeps agents in worktrees and converges only from its root checkout on
  `main`; the controller's Ansible search paths lie outside any agent's
  write allow.
- The operator's user settings enable the sandbox; after merging, the
  operator checks that a sandboxed listing of the store directory and a
  Read-tool read there are refused.
- An ssh setting for the store goes into `GIT_SSH_COMMAND` or
  `~/.ssh/config`; `core.sshCommand` and global git identity, signing and
  helpers no longer apply to it.
- After a killed converge, writes need no hand repair; a read-only run
  names `git rebase --abort`. An operator mid-rebase or mid-merge in the
  store clone finishes or aborts it before the next converge write. A
  pending range with a merge that holds plaintext is finished by hand
  with the steps the error names; after an expunge that leaves
  plaintext, every write refuses until those steps removed it, and
  `status` reports the survivors.
- The probe's commits carry the store's fixed identity; the operator's git
  configuration does not apply to a `--clone` run.
- On the controller that lost an `init` race, `check` reports "private
  without public" for the ref; the public half is the winner's.
- A play delivering a pre-slot value or a symbolic or writable mode
  fails: declare the slot, use an octal mode.
- Before a real-remote probe run the clone has nothing pending; case d
  ends with a product write that pushes the pending commit.

## Open

- Not verified: that the harness honours either half of the deny
  fragment (no session runs under it yet); whether the sandbox matches
  `~/**/secrets/**` against the real path when `HOME` is a symlink; a
  Linux host with a symlinked `/home`; an ssh remote (local file remotes
  only), and a wrapper needing `GIT_SSH_VARIANT`; a real SIGKILL during
  the rebase (stood in by an interrupt after a stopped rebase); a gc
  failing on a held `gc.pid` (stood in by a tag reaching the object); two
  real controllers racing `init` (two clones on one machine); a real
  `ansible-playbook` run of `secret_file`; the probe's `--clone` against
  the real remote.
- Accepted residual of entry 9: the store can still take an operator's
  rebase for its own, only when a run was killed between the marker write
  and the rebase start, the operator then starts a rebase from exactly the
  marker's commit and branch, and no store read or write happens in
  between. Accepted as is; closing it would need a time in the marker and
  a check that the rebase started after it.
- The `fundament_secrets.cli` docstring lists the exported key among the
  paths held to the rule; no code holds it there (entry 6).
