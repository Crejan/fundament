# CLAUDE.md

Guidance for Claude Code agents working in this repository.

## What this is

fundament is model-driven provisioning for a site, generalised from one
working lab's provisioning repository: the same mechanisms, the site's names
and values out. Not a redesign. A mechanism is ported as it is and changed
only where a site name has to become an input or two sites need it
differently. A site is a separate repository: the model data, the secrets
binding and its documentation, pinned to a fundament release.

What stays as the base: the model package (site layout, loader, catalogue with
classes and the profile table, queries, bindings, the inventory projection), the
converge CLI and runner, the secret store, the host kit, and the collections
`fundament.core` (controller) and `fundament.linux` (host roles). The schema
follows the sites' data: an entity or field is added when a ported role or a
site's inventory needs it, never designed ahead.

## Layout

- `model/README.md` - the schema of the site model. No site data.
- `python/` - packages: `model` (loader, catalogue, queries; the product catalogue
  ships in it), `cli` (the converge runner, all collections in its wheel),
  `host` (the host core library and programs), `secret_store`. Each has its own
  `pyproject.toml`; the workspace root pins the dev environment.
- `collections/ansible_collections/fundament/<collection>/` - one namespace, one
  monorepo: `core`, `linux`, then one per domain. Every role has
  `meta/argument_specs.yml` and a README of a dozen lines (what it does, its
  inputs, its traps).
- `doc/` - `model/` the site file reference, `converge/` the operator's guide,
  `secret-store/`, one page per collection (`core.md`, `linux.md`, `network.md`).
- `doc/operate/` - the tasks of a site's administrator and of an agent working in a
  site; `index.md` is the task map, `build-site.md` the guide to which existing thing
  to use. A site task starts there, not at `doc/model/index.md`.
- `doc/generated/reference/catalogue/` (`make docs`) - every class, service type,
  profile, predicate, binding and flow kind with what it is for. Look there before
  designing. A new one that works out a decision of the operator is decided by the
  mayor and named in the mayor's report (a builder names it to the mayor at the
  hand-over, as a choice); one that sets direction is a question to the operator. Take
  care with a new word: choose a name that can be searched for, so that in doubt it
  can still be found and replaced later.
- `tests/` - contract tests, with fixture sites that name nobody.
- `tools/` - stdlib-only programs make and the hooks run: `guard.py`, `worktree.py`.
- `.claude/` - tracked: `skills/fundament/` the repository plugin (the builder, the
  guard hook), `rules/`, `settings.json`. `worktrees/`, `agent-memory/` and
  `settings.local.json` are per-clone state.

## The rules that remain

- **A role reads its inputs and the host's facts**, never the model, `hostvars` or a
  site value. Every site token in a source becomes an input or a model-derived
  binding. `.claude/rules/model-first.md`.
- **Site neutral.** No customer name, host, person, domain or address, anywhere.
  `.claude/rules/site-neutral.md`.
- **Established tools over own code**, and simple code: delete what is unused first;
  small own code stays where a library would add weight.
- Style: `.claude/rules/house-style.md`. Programs on a host:
  `.claude/rules/host-runtime.md`.

## How the work runs

- One integration branch, `agent/main`, checked out in the root checkout; `main`
  follows when the operator takes `agent/main` into it. Builders work in parallel
  worktrees on `agent/<slug>`, one per theme. The orchestrator lands them from the root
  checkout with `make integrate/<slug>` (rebase, fast-forward; no check per branch).
- The gates are `make check` and the token check. `make check` runs in the root checkout
  once several branches have landed, and before the operator takes `agent/main` into
  `main`. No design note, no numbered decision, no review per unit. Review, hardening
  and the first release happen once, before the cutover.
- Versions stay 0.x and are not bumped per change.
- A check that blocks a mechanical port (a surface digest, a load refusal written for
  a case no site has) is relaxed or removed in the same commit and named in the report;
  the role is not rewritten around it. The token check is never relaxed.
- Verification is the acceptance site: it loads, then it converges; what breaks is
  fixed where it breaks. Tests a port brings along move with it; none are written new
  unless a defect is found.
- The operator is asked only about site facts, money and hardware. Design points are
  taken by the orchestrator.

The builder's report: what moved, what was relaxed, the inputs created, the model facts
needed.

## Working here

- **Everything runs through `make`.** The Makefile redirects the uv, Python-download and
  Ansible caches into `.cache/` of the checkout, the one place a sandboxed shell may
  write besides `$TMPDIR`. `make help` is the ground truth.
- **`$TMPDIR` is shared** between sessions. What you read back goes under the checkout's
  `.cache/` or the session scratchpad.
- **Shell.** `cd <path> && ...` per command, or `git -C <path>`; shell state does not
  persist.
- **Worktrees.** A sandboxed session runs neither `git worktree add` nor `remove` (it
  cannot write `.git/worktrees`). A builder's worktree comes from the harness isolation
  when the orchestrator spawns it; the builder switches with
  `git switch -c agent/<slug> <commit the brief names>`. The operator removes worktrees
  with the workspace's `./cleanup --apply` (clean worktrees on `agent/main`, their
  `agent/*` and harness branches); `make worktree/<slug>/add` is for the operator only.
  Teardown is not optional: the sandbox grows a deny rule per worktree and the shell
  stops starting past a dozen.
- **The root checkout** is on `agent/main`, and the sandbox protects its `.claude/`: a
  change to the plugin, rules or settings is made on an agent branch in a worktree.
- **The guard hook** (`tools/guard.py`) refuses `git push`, `--no-verify`, direct
  `git worktree` changes, any write to `main`, and every history move in the root
  checkout but the landing `git merge --ff-only agent/<slug>` on `agent/main`. A refusal
  is not a thing to work around. A Gas City session (`GC_SESSION_ID` set) may push and
  change worktrees, which its landing needs; the rest holds there too. A hook that
  cannot run reports a non-blocking error: read it.
- **Docs check.** `make docs/check` builds `doc/generated` and lints the docs with docslint.
- **Tracker comment.** `bd comments add <id> -f <file>`; the handover and reports go there.
- **Tracker entry.** `bd create '<title>' -l proj:fundament --body-file <file>`; the
  workspace rules say who may create one.

## Setting up a clone

Accept the workspace trust dialog in this directory (the repository plugin loads only
after it), then `make sync` and `make check`.
