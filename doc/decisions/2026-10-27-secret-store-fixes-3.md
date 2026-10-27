# Secret store fixes 3

Branch `agent/secret-store-fixes-3`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-27-secret-store-fixes-2.md](2026-10-27-secret-store-fixes-2.md).

## Change

The third review of the secret store closes robustness findings; the agent
boundary held. The deny's case and rename behaviour and the operator's own
deny become operator tests; the fragment a site copies is the two deny
halves. The rebase marker is bound to its rebase, home comes from the
passwd entry, the git dir holds no link and its git reads no foreign
configuration, every component's spelling is checked, git has a checked
minimum, the pending check follows the attributes, and a boundary
violation is `denied`. `fundament-secrets` 0.3.1,
`fundament.core` unchanged.

## Decisions

1. **Whether the deny matches a case-variant path is the operator's test,
   not a product fact.** The index says the deny glob is expected to match
   the name on disk, verified by the operator's test: a sandboxed `cat` and
   a Read-tool read through a case-variant `SECRETS/` segment, run as an
   agent, both refused. Reason: the spelling check binds the operator's
   configured path only; an agent picks its own spelling, and on a
   case-insensitive volume the store is readable unless both deny halves
   compare the on-disk name, which the product cannot observe. Revises the
   reason given in `2026-10-27-secret-store-fixes-2.md#2`. Home:
   [../secret-store/index.md#boundary-1-the-path-rule](../secret-store/index.md#boundary-1-the-path-rule),
   [../secret-store/index.md#what-the-operator-still-verifies](../secret-store/index.md#what-the-operator-still-verifies).
2. **The fragment a site repository copies is the two deny halves only**:
   sandbox `denyRead` and `denyWrite` on `~/**/secrets/**` and
   `Read(~/**/secrets/**)`. The product's own `Bash(...)` allows are not
   part of it, and the allow list is safe only with the sandbox on.
   Reason: without the sandbox the `Read(...)` deny reaches the Read tool
   only, and an allowed `cat` reads the store with no prompt. Revises
   `2026-10-27-secret-store-fixes-2.md#5`. Home:
   [../secret-store/index.md#obligation-1-the-deny-fragment](../secret-store/index.md#obligation-1-the-deny-fragment).
3. **The operator's deny tests also cover the operator's own user-level
   deny and a rename of the `secrets` directory; the product adds no rule
   for either.** A one-star pattern `Read(~/**/secrets/*)` becomes
   `secrets/**`; an agent's `mv` of a `secrets` directory whose parent it
   may write must be refused. Reason: both are properties of the
   operator's harness, which no product code can read. Extends the deny
   test in `2026-10-27-secret-store-fixes-2.md#consequences`. Home:
   [../secret-store/index.md#what-the-operator-still-verifies](../secret-store/index.md#what-the-operator-still-verifies).
4. **The rebase marker holds a nonce, and a rebase is the store's only
   when its state directory holds that nonce.** The store rebases
   interactively with its own sequence editor, which changes nothing in
   the list and copies the nonce into `rebase-merge/` once the rebase has
   started; `--empty=drop --no-autosquash --no-update-refs` keep the list
   a plain rebase's. A rebase without the nonce while the marker is
   present is unbound (a store run killed before its editor ran, or an
   operator's rebase after a hand abort): never aborted, never named for
   `git rebase --continue`, denied naming `git rebase --abort` and the
   marker's removal, or the removal alone for an operator who started it.
   The denial for the store's own dead rebase names the marker's removal
   too. Reason: after the instructed hand abort the marker stayed with
   HEAD at its commit and branch, so the operator's next rebase matched it
   and the next write aborted it; the two unbound cases cannot be told
   apart, and `--continue` would replay a store's half-started rebase.
   Revises `2026-10-27-secret-store-fixes-2.md#9` and closes its "Open"
   item "accepted residual of entry 9", which understated the case. Home:
   [../secret-store/providers.md#interrupted-runs](../secret-store/providers.md#interrupted-runs).
5. **Home is the passwd entry's directory (`pw_dir`, real path)**, for the
   path rule and the settings file's place; a `$HOME` whose real path
   differs is refused naming both, an empty one named as empty, and a uid
   without a passwd entry is refused. Reason: the harness anchors `~` at
   the passwd home; a run with a relocated `HOME` accepted a store and
   settings no deny covers, and without a passwd entry the rule has no
   anchor. Revises the home anchor of
   `2026-10-27-secret-store-fixes-2.md#2` and `#4`. Home:
   [../secret-store/index.md#boundary-1-the-path-rule](../secret-store/index.md#boundary-1-the-path-rule).
6. **The git dir holds no link and the store's git reads no configuration
   but its own.** Before each operation:
   - one walk over the git dir refuses any symlink, links never followed,
     and refuses past `gitcrypt.WALK_LIMIT` entries naming `git gc`
     rather than check part of it;
   - `config`, `info/`, `git-crypt/` and everything under it, `objects/`,
     `objects/info/`, `objects/info/alternates` and every object store an
     alternates file names are real paths under the rule, and
     `GitCrypt.paths()` lists them, so `check` reports them;
   - `git config --list --show-origin` under the hermetic environment
     admits only the store's own `-c` pairs and the git dir's `config`;
     any `include.*` or `includeIf.*` key is refused, active or not;
   - push passes `--receive-pack=git-receive-pack`, fetch and `ls-remote`
     `--upload-pack=git-upload-pack`; the probe does the same.

   Reason: the rule checked the git dir's path, not what lies under it,
   so the key, the refs, the objects or a config naming programs could be
   links to an agent-writable place; an include pulled a file from
   outside the segment whose clean filter saw every plaintext value, and
   an inactive conditional include turns active on another branch or
   path; the repo config's `receivepack` and `uploadpack` ran inside a
   `put`, and a `-c` default loses to it because git keeps the first
   value of either key. `info/` holds per-repo attributes, which route
   the filter; auto-gc is off, so loose objects grow until a `gc`.
   Revises `2026-10-27-secret-store-fixes-2.md#3` and `#7`. Home:
   [../secret-store/providers.md#the-checkout](../secret-store/providers.md#the-checkout),
   [../secret-store/providers.md#hermetic-git](../secret-store/providers.md#hermetic-git).
7. **A git older than `gitcrypt.MIN_GIT` (2.38, for `--no-update-refs`)
   makes the provider `unconfigured`, naming the minimum and the version
   found; the probe refuses it too.** Reason: an older git failed every
   write as a conflict; an old git is a controller fact to fix, not a
   boundary violation. Home:
   [../secret-store/providers.md#the-checkout](../secret-store/providers.md#the-checkout).
8. **The pending check tests every new blob whose path `check-attr
   filter` routes to a git-crypt key, plus every ref-shaped path**; a
   plaintext blob at either stops the push. The attributes are those at
   HEAD, so a pending commit that changes `.gitattributes` is judged by
   the new ones. Reason: an upper-case or editor-copy path under the
   filter reached the remote in plaintext; a ref under an unfiltered
   pattern is still a secret. Revises
   `2026-10-27-secret-store-fixes-2.md#8`. Home:
   [../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote](../secret-store/providers.md#three-checks-keep-plaintext-off-the-remote).
9. **A boundary violation is `StoreDenied`, status `denied`**: the
   checkout, its git dirs and their contents, a link in the git dir, a
   foreign configuration, the settings file (rule, owner and mode), a
   disagreeing `$HOME` and a uid without a passwd entry. The CLI gives
   such a refusal the "store unavailable" exit code. The rule compares
   every existing component below home with its parent's listing and
   refuses a case variant naming both spellings; a missing component down
   to the segment is named as missing. A missing checkout, a worktree or
   an old git stays `unconfigured`. Reason: a boundary violation is not a
   setting to fill in, and a mis-cased intermediate component passed the
   rule and failed later as "not the top of a checkout", which sent the
   operator the wrong way. Revises `2026-10-27-secret-store-fixes-2.md#2`
   (its spelling check covered the segment only) and `#4`
   (`SettingsError`). Home:
   [../secret-store/index.md#boundary-1-the-path-rule](../secret-store/index.md#boundary-1-the-path-rule),
   [../secret-store/cli.md#subcommands](../secret-store/cli.md#subcommands).

## Consequences

- After the merge, the operator's deny test adds the case-variant `cat`
  and Read-tool read and the agent `mv` of the `secrets` directory; a
  failure is fixed outside the product (a case-insensitive pattern, a
  case-sensitive volume, a parent no agent may write).
- A one-star `secrets/*` deny in the operator's user settings becomes
  `secrets/**` before the store is relied on.
- A site repository copies the two deny halves, not the product's allow
  list; a session without the sandbox enabled has no shell-side deny.
- Store runs need `$HOME` unset or equal to the passwd home; a wrapper
  that relocates it is refused.
- A store whose git dir holds a symlink anywhere (`packed-refs`, refs,
  index, hooks and logs included), an alternates file pointing outside
  the rule, or a repo config with an `include` or `includeIf`, is
  `denied` until fixed; a git dir past the walk limit is denied until
  `git gc` packs it; a configured remote `receivepack` or
  `uploadpack` is ignored by the store and the probe.
- A mis-cased component in the configured checkout is refused naming both
  spellings; fix the setting.
- After a hand `git rebase --abort` of the store's dead rebase, remove the
  marker too, or let the next write do both. A denial naming the marker
  with a rebase in progress is repaired by `git rebase --abort` and
  removing the marker, or by removing only the marker if the operator
  started that rebase.
- Controllers need git 2.38 or later (some current LTS distributions ship
  older); an older git leaves the provider `unconfigured`.
- Store commands run as a user with a passwd entry.
- `status` and gates report `denied`, not `unconfigured`, for every
  boundary violation; the CLI exits "store unavailable" for them.

## Open

- Not verified: every test in decision 3 and decision 1 (no agent session
  runs under the deny yet).
- Not verified: a Linux controller and its git version; a real git older
  than 2.38 (a wrapper reporting an older version stands in); a real kill
  inside the store's rebase (stood in by a stopped rebase); an
  NSS-backed home (only a missing entry was simulated); the walk's cost
  on a store with many loose objects; the case-variant tests ran on a
  case-insensitive volume only.
- The review's ruling asked for `-c remote.<r>.receivepack=` and
  `uploadpack=` defaults; the code names the programs on the command line
  instead (decision 6), verified by the builder on git 2.50 only.
