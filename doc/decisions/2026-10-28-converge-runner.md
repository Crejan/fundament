# Converge runner

Branch `agent/converge-runner`. Layout and format:
`../conventions/index.md`. Revises
[2026-10-27-secret-store-fixes-2.md](2026-10-27-secret-store-fixes-2.md)
and
[2026-10-28-model-revision-4-fixes.md](2026-10-28-model-revision-4-fixes.md).

## Change

`fundament converge`: the product's `converge.yml` in a hermetic
`ansible-playbook`, the model as its one inventory through the plugin
`fundament.core.site`, the automation key in a run-scoped agent, a
run-scoped `ssh_config` and known-hosts files, a pre-flight in phase 0,
targets with their hubs, a report; the second boundary checked before the
store opens; `fundament secret check` warns at half the walk bound.
`fundament-cli` 0.2.0 (on `fundament-model` 0.5.1, its wheel carrying the
core collection), `fundament.core` 0.5.0, `fundament-secrets` 0.3.2.
Closes two open items of `2026-10-28-model-revision-4-fixes.md`: the
runner reads `HostKey.public` in its static meaning (entry 8 here), and
the collection's new dependency ships with this bump.
Mechanism: [../converge/index.md](../converge/index.md).

## Decisions

1. **The second boundary is checked in code before the store opens, with
   no override, as a guard and not a proof.** A site or product checkout
   (the product only when the runner runs from source) is refused unless
   it is a real path outside `.claude/worktrees`, a clone and not a
   worktree, HEAD the symbolic ref `refs/heads/main` at its commit, and
   clean; git runs hermetic. The boundary stays the workflow. Reason: a
   rule an agent can ignore is no boundary, and the check is cheap and
   catches converging an agent's worktree by mistake. Revises
   `2026-10-27-secret-store-fixes-2.md#1` ("no code checks them"). Home:
   [../converge/index.md#the-second-boundary](../converge/index.md#the-second-boundary).
2. **No site Ansible content.** The configuration holds the release's
   collections only; site paths come with the first site that needs them,
   as a model key inside the site checkout. Reason: every path is code in
   the process that holds the store, and the model stays untouched. Home:
   [../converge/index.md#hermetic-ansible](../converge/index.md#hermetic-ansible).
3. **The runner writes nothing into the site checkout or the store for a
   host key.** First contact is reported with host and fingerprint for
   the operator's out-of-band check; the known-hosts file is carried
   under the runner's state directory, outside every checkout, so a
   changed key is noticed, and it is never a source of truth. Reason: a
   site write fails the next run's clean-tree check, and the slot would
   hold a key the host does not have yet. Home:
   [../converge/index.md#host-keys](../converge/index.md#host-keys).
4. **The Ansible configuration is generated and the environment
   scrubbed, with an empty `ANSIBLE_*` allow list.** Every setting that
   can load code or decide what runs is fixed, each with its reason in
   code; `ANSIBLE_*`, `_ANSIBLE_*`, `PYTHON*` and the caller's agent and
   askpass are dropped; the child runs `python -I -m ansible`. Reason:
   decision 40's hermetic git, applied to Ansible: `ansible.cfg`,
   `~/.ansible` and the environment are agent-writable surfaces that would
   place code in the process holding the store. Revises
   `2026-10-27-secret-store-fixes-2.md#1` (the entry point "decided when
   built"). Home:
   [../converge/index.md#hermetic-ansible](../converge/index.md#hermetic-ansible).
5. **`EDITOR` and `PAGER` are dropped; `NO_COLOR` stays.** Reason: they
   are the two unprefixed variables `ansible-core` runs as programs;
   `NO_COLOR` only changes display. Home: same section.
6. **The parser is closed.** No `ansible-playbook` argument passes
   through; abbreviations are off. Reason: `-e` outranks every projected
   variable and `-i` adds a source, so a passthrough lets the caller
   extend a configuration this branch fixes. Home:
   [../converge/index.md#the-command](../converge/index.md#the-command).
7. **Tier plays take their hosts from the run's files**
   (`fundament_run.tiers`), and the pre-flight refuses a host whose
   inventory `fundament_tier` differs from the plan. Reason: under the
   fixed `host_pattern_mismatch=error` a play on a run-time group that
   never formed fails the run; the check keeps Ansible's view deciding.
   Home: [../converge/index.md#convergeyml](../converge/index.md#convergeyml).
8. **Managed hosts are trusted on first use until host-key delivery
   ships.** The public file of `ssh-host-key` is compared and reported,
   never enforced; `HostKey.public` selects where a key is read (public
   file or store slot), never whether one exists. Reason: the gate writes
   that half before enrolment installs the private one, so a host presents
   its old key until then; enforcing would refuse every managed host.
   Revises `2026-10-28-model-revision-4-fixes.md#8` ("no host is accepted
   unchecked") for managed hosts; the model declares the slots, the
   converge does the checking. Home:
   [../converge/index.md#host-keys](../converge/index.md#host-keys).
9. **Play targets are strict from their `stop` slot and never
   `accept-new`.** A target with an empty slot is scanned through its own
   block after the agent holds and has verified the key, reported with its
   fingerprint and the import, and refused with exit 3; public-key
   authentication stays off towards the target and the scan is never
   trusted. Reason: nothing records a key by itself, the product does not
   own these hosts, and the hop to a carrier authenticates through the
   run's agent, so a scan before it could not reach a jumped target. Home:
   same section.
10. **The hub phase is wired but runs no role yet; only managed hubs
    join.** Every limit, a host or a class, adds its managed hubs as
    `hub_only` unless `--no-hubs`; a `hub_only` host runs phase 0 and its
    tier play and no role until roles carry a hub marker. A hub the
    product does not manage is dropped and reported, not refused; a
    managed hub without a connection is refused by the pre-flight. Reason:
    hub data follows every host change (decision 37), the marker is a
    model change that comes with the first hub role, and an unmanaged hub
    has no `ssh_config` block, so it would be reached by bare name with
    `accept-new`; its refresh is a later theme's. Home:
    [../converge/index.md#targets-and-hubs](../converge/index.md#targets-and-hubs).
11. **`tier_roles` is computed in the runner**, one order per tier over
    every managed host of the site, refused on a contradiction. Reason:
    a limited run must run roles in the whole site's order; it moves into
    the model's query layer at its next revision. Home: same section.
12. **The inventory plugin trusts only the projection's secret lookup as
    a template.** Every other value stays data. Reason: `ansible-core`
    marks inventory values untrusted, and the lazy become password would
    otherwise reach the connection as its literal text. Home:
    [../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin).
13. **Exit codes are the store CLI's, carried from the secret actions.**
    Phase 0 actions set `fundament_exit` (refused 2, missing 3, store 4),
    the report callback carries the first into `play.json`, and the
    runner returns it before `ansible-playbook`'s own code. A held run lock
    is 4, a model load error, a wrong agent key and a signal are 1.
    Reason: one table for the operator across `fundament secret` and
    `fundament converge`. Home:
    [../converge/index.md#exit-codes](../converge/index.md#exit-codes),
    [../secret-store/ansible.md#exit-codes-for-the-converge](../secret-store/ansible.md#exit-codes-for-the-converge).
14. **`ansible-core` has a minimum, checked once.** The runner checks
    `release.ANSIBLE_MIN` through `importlib.metadata`, the distribution
    depends on it, and the collection's `requires_ansible` turns an older
    core into an error. Reason: the fixed settings were enumerated against
    that version, and unknown keys are ignored silently. Home:
    [../converge/index.md#the-command](../converge/index.md#the-command).
15. **The converge's settings and directories are controller-local,
    under the store's path rule.** The settings file lies beside the
    store's and is held to the same owner and mode check; state and output
    lie outside both checkouts. The agent socket and control paths live
    in a short per-run directory under the passwd home, keyed by a hash
    of the run directory, under the path rule, whatever `state` says. One
    run per site and controller under a flock; with it held, every other
    run directory is a dead runner's. Reason: the socket is root on every
    host and the carried known-hosts file decides first contact; a socket
    under the default state does not fit `sun_path` on a typical home.
    Home:
    [../converge/index.md#controller-settings](../converge/index.md#controller-settings).
16. **The walk-bound warning is a provider method, and `check`'s exit code
    ignores it.** Reason: a provider without such a bound needs nothing,
    and a warning that failed `check` would be a second bound. Home:
    [../secret-store/providers.md#the-checkout](../secret-store/providers.md#the-checkout).
17. **What quoting cannot carry is refused; tags are names.** Paths in
    `ssh_config` are quoted and command words shell-quoted; `%`, `"` and
    control characters in the site path, the settings, the socket
    directory and the ssh programs are refused with exit 2. `--tags`
    takes comma-separated names only, checked before the store opens and
    passed as one word. Reason: escaping ssh tokens is fragile, and a tag
    value read as an option would fail inside the play after the agent
    held the key. Home:
    [../converge/index.md#the-command](../converge/index.md#the-command).
18. **Teardown is shielded, and nothing ends in a traceback.** Teardown
    ignores further signals; any unexpected exception is a report line and
    exit 1. A stale run's agent is signalled only when its command line is
    an `ssh-agent` on that run's socket; otherwise only its keys and files
    go. A runner killed with SIGKILL leaves its play running unlocked,
    accepted, bounded by the key lifetime. Reason: a second Ctrl-C used
    to leave the agent holding the key, and a reused pid must never be
    signalled. Home:
    [../converge/index.md#the-run-directory](../converge/index.md#the-run-directory).
19. **The pre-flight is the runner's public module**
    (`fundament_cli.converge.preflight`), the collection's only import
    from `fundament_cli`, and it refuses any target or hub without an
    `ansible_host` as a backstop beside decision 43. Reason: a collection
    plugin reaching into the runner's private modules couples two
    releases; no host may reach a play without an `ssh_config` block.
    Home: [../converge/index.md#convergeyml](../converge/index.md#convergeyml).
20. **The `fundament-cli` wheel carries the core collection**, built by
    `make wheels` into `dist/cli` after the host wheel the collection
    ships. Reason: an installed release must find its own collection,
    never one from the environment. Home:
    [../converge/index.md#hermetic-ansible](../converge/index.md#hermetic-ansible),
    [../host/kit.md#what-a-site-provides](../host/kit.md#what-a-site-provides).

## Consequences

- A converge runs only as `fundament converge`, from the operator's clean
  `main` checkouts; public halves the gate writes are committed before the
  next run.
- `ANSIBLE_*`, `ansible.cfg` and `~/.ansible` no longer affect a converge;
  `PATH` decides which ssh and git programs run.
- `--limit` also refreshes managed hubs, listed with reasons; unmanaged
  hubs are listed as dropped; `--no-hubs` opts out.
- A site, state or home path with `%`, `"` or a control character is
  refused; a home too long for the socket directory is refused.
- `make wheels` also builds `dist/cli`.
- A changed host key fails the run; a play target's host key is imported
  before it can be converged.
- Reports and the log land in `<output>/<run-id>/`.

## Open

- Not verified: a live play (`ansible-playbook` binds a port inside the
  agent sandbox, so the live test skips there), live SSH against a host,
  a store near the real walk bound, an install of the `fundament-cli`
  wheel into a fresh environment, a live ssh control master in the socket
  directory, `ps`-based agent identity (the sandbox has no `ps`).
- The second boundary does not see ignored files the run loads: the
  built role catalogue (product and site), the host kit wheels, any
  `__pycache__`. A tampered ignored file passes; rebuilding them from the
  checked tree at run start, or checking them, is a later round.
- Whether `PATH` joins the site's obligation that the converge's inputs
  lie outside any agent's write allow is the operator's call
  ([../secret-store/index.md#obligation-2-the-converges-inputs](../secret-store/index.md#obligation-2-the-converges-inputs)).
- Retention of `<output>/*` and the agent key lifetime are the operator's.
- The gate stays whole-site under `--limit`; the guiding session confirms.
- `pct` targets wait for the virt theme's transport and host-key policy;
  managed hosts move to strict checking with the enrolment theme; hubs the
  product does not manage get their refresh elsewhere.
