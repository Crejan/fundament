# CLAUDE.md

Guidance for Claude Code agents working in this repository.

## What this is

fundament is model-driven provisioning for a site: one model of the site
(segments, hosts, services, identity, storage, policy) and modules that
derive their configuration from it. The product is customer-neutral. A
customer site is a separate repository that pins a fundament release and
holds the model data, the secrets binding and the site documentation.

## Principles

- **Model first.** A fact about a site lives in the model and nowhere else.
  A role carries mechanism defaults only: never a domain, realm, address,
  host name, pool or dataset name. Everything derivable is derived, never
  stored twice. Rules: `.claude/rules/model-first.md`.
- **Customer-neutral.** Nothing here is specific to one site. Examples in
  documentation, fixtures and tests use the documentation ranges and an
  invented fixture site.
- **Designed, not accumulated.** Every unit is built from a specification
  or a design note that says what it does, what it reads, what it produces
  and why it exists. A unit without a reason is not built.
- **Values are not in this file.** This file holds rules and pointers.
  Code owns values, documentation owns mechanisms, comments own the
  non-obvious; every fact has exactly one home.
- **Plain configuration.** No feature flags for compatibility, no gating of
  old behaviour, no migration shims. A change that replaces something
  deletes it.
- **Mechanical before prose.** A rule that a hook or a check can enforce is
  enforced there, and the prose only says why. Prose rules are the ones no
  check can see.

## Layout

Present now:

- `CLAUDE.md`, `README.md`, `Makefile`, `pyproject.toml` (the dev
  environment; `uv sync`).
- `.claude/` - tracked. `skills/fundament/` is the repository plugin the
  harness loads in place at session start (agents, the `prepare-merge`
  skill, the guard hook); `rules/` the path-scoped rules; `settings.json`
  the permissions. `worktrees/`, `agent-memory/` and `settings.local.json`
  are per-clone state and ignored.
- `tools/` - stdlib-only programs that make and the hooks run:
  `guard.py` (git operations no agent may run), `worktree.py`. Tested as
  programs under `tests/`.

Intended, built unit by unit:

- `model/` - the schema of the site model (`model/README.md`); the
  product catalogue (service types, host classes, slots) ships in the
  model package, `python/model/src/fundament_model/catalogue/`; hardware
  profiles are site rows. No site data.
- `python/` - packages: the model and its query layer (controller), the
  host core library and host programs (fleet), the diag toolkit, the ops
  CLI, the image builder. Each is a real package with its own
  `pyproject.toml`; the workspace root pins the dev environment.
- `collections/ansible_collections/fundament/<collection>/` - `core` (what
  runs on the controller and what any OS would use), `linux` (the host-side
  roles and modules for Linux hosts) and one per domain (network, enroll,
  virt, storage, identity, workstation, observability, cloud, apps). Every
  role has `meta/argument_specs.yml`; plugins are thin wrappers over the
  Python model package.
- `playbooks/` - the profile table and the lifecycle actions. The generic
  converge playbook is the core collection's (`fundament.core.converge`).
  No playbook names a host.
- `doc/` - mechanism documentation for the product; written only by the
  `fundament:docs` agent.
- `tests/` - unit tests, with fixture sites that name nobody.

## Working here

- **Everything runs through `make`.** The Makefile redirects the uv,
  Python-download and Ansible caches into `.cache/` of the checkout, which
  is the one place a sandboxed shell may write besides `$TMPDIR`; a bare
  `uv` or `ansible-*` call fails on the home-directory cache instead.
  `make help` lists every target; the Makefile is the ground truth.
- **`$TMPDIR` is shared** between concurrent sessions. Anything read back
  later (a commit message, an intermediate result) goes under the
  checkout's `.cache/` or the session scratchpad, never under a generic
  name in `$TMPDIR`.
- **Shell discipline.** `cd` into the worktree once per command
  (`cd <path> && ...`) or use absolute paths and `git -C <path>`; never
  leave the shell in a subdirectory. Shell state does not persist between
  tool calls.
- **The sandbox protects `.claude/`** in the root checkout: no shell
  command may write the plugin, the rules or the settings there, so no
  session can change what it runs under. A change to them is made on an
  agent branch in a worktree, where the checkout is writable, and becomes
  live when the operator merges it.
- **The guard hook** (`.claude/skills/fundament/hooks/hooks.json`,
  `tools/guard.py`) refuses `git push`, `--no-verify`, direct
  `git worktree` changes, any git write in the root checkout (pinned to
  `main`) and any commit, merge, rebase, reset, cherry-pick or branch
  switch in a checkout of `main` wherever it lives. A hook that
  cannot run reports a non-blocking error: read it, it means the check you
  rely on is off.

## Agent workflow

The session that talks to the operator orchestrates: it makes small edits
itself and delegates the rest. It creates the worktree
(`make worktree/<slug>/add`), briefs the agent with that path and routes:

- design questions, entity and boundary decisions to `fundament:architect`
  (read-only, writes a design note to the path the brief names);
- code to `fundament:builder` (works and commits in its worktree, ends
  with a doc handoff);
- every change under `doc/` and the root `README.md` to `fundament:docs`
  (the only agent that writes documentation);
- a finished branch to `fundament:reviewer`; once the reviewer passed and
  `make check` is green, the orchestrator integrates it with
  `make integrate/<slug>`.

Agents run in the background by default; the orchestrator names the model
it picked when it reports a delegation. One theme, one worktree: a
follow-up on the same theme continues in the same worktree and branch.
Ground rules for every agent: `.claude/rules/agents.md`. The operator
tests on `develop` and merges `develop` into `main` manually. Nobody
pushes; nobody commits on `main`; the guard hook enforces both.

### Branches and worktrees

`develop` is the integration branch and the base of every agent branch.
`main` moves only when the operator merges `develop` into it.
The repository root is pinned to `main` and nobody commits there. Every
task runs in `.claude/worktrees/<slug>` on branch `agent/<slug>`, created by
the orchestrator or the operator with `make worktree/<slug>/add` (from
`develop`; `BASE=<branch>` to stack on another agent branch).
`make integrate/<slug>` rebases the branch onto `develop` and fast-forwards
it into the long-lived worktree `.claude/worktrees/develop`, so `develop`
stays linear, one commit per theme, and a theme can be bisected or
cherry-picked. The branch and worktree are removed once it is on `develop`
with `make worktree/<slug>/rm`. Teardown is not optional: the
sandbox grows a deny rule per registered worktree and the shell stops
starting past a dozen. An agent never creates a worktree and works nowhere
but the one its brief names.

### Doc handoff

An agent that changes code ends its report and its final commit body with
a doc handoff, in bullets:

```
Doc handoff
- Change: <one line: what the branch does>
- Decisions: <one line per decision: what and why>
- Files: <path - what changed, one line each>
- Contracts: <role inputs, model entities, package APIs added or changed>
- Admin impact: <what an operator of a site now does differently, or "none">
- Not verified: <what did not run>
```

The orchestrator passes it to `fundament:docs`, which decides where the
information lands and commits on the same branch. A branch is ready for
review only after that commit.

## Setting up a clone

Accept the workspace trust dialog in this directory (the repository
plugin loads only after it), then `make sync` and `make check`.
