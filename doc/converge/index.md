# The converge runner

`fundament converge` runs the product's `converge.yml` against a site, in
an `ansible-playbook` process that holds the secret store and into which
nothing loads from outside the installed release and the site checkout.
Code: `python/cli/src/fundament_cli/converge/` (the package docstrings
hold the contracts), the plugins of `fundament.core`
(`collections/ansible_collections/fundament/core/README.md`). Decisions:
[../decisions/2026-10-28-converge-runner.md](../decisions/2026-10-28-converge-runner.md).

## The command

```
fundament converge SITE_DIR [--limit NAME]... [--tags T[,T]] [--check] [--no-hubs]
```

The parser is closed: any other argument (`-e`, `-i`, a vault or
connection flag, an abbreviation) is a usage error. `-e` outranks every
projected variable, so a passthrough would let the caller rewrite the
model. `--tags` takes comma-separated phase or role tag names only
(grammar: `cli.py`), refused before the store opens and passed to the child
as one word, so a value is never read as an option
([converge.yml](#convergeyml)); `--limit` and `--no-hubs`:
[Targets and hubs](#targets-and-hubs).

In order, each step refusing before the next:

1. `SITE_DIR` absolute, without `..`, an existing directory and its own
   real path: a relative path follows the working directory. It, the
   state and output settings, the socket directory and the resolved ssh
   programs must not hold `%` (an ssh token), `"` or a control character
   (`settings.path_refusal`): what quoting cannot carry is refused, a
   space is quoted.
2. The installed `ansible-core` at least `release.ANSIBLE_MIN`, read once
   through `importlib.metadata`: the version the fixed configuration was
   enumerated against.
3. [The second boundary](#the-second-boundary) on the site checkout and,
   when the runner runs from a source checkout, on the product checkout;
   the site's HEAD commit is recorded.
4. `load_site`; targets, tier role orders and the tier plan; nothing to
   converge is refused.
5. [Settings](#controller-settings), the ssh programs, the run lock,
   stale runs cleared, the [run directory](#the-run-directory).
6. The [configuration](#hermetic-ansible), the run files, the store, the
   [SSH files](#ssh), the agent, then the scan of play targets without a
   host key.
7. `ansible-playbook`, then first contacts merged back, `play.json` read,
   the [report](#the-report) written.

`finally` stops `ansible-playbook` (TERM, then KILL after
`cli.CHILD_STOP_SEC`), stops the agent and removes the run directory.
SIGTERM, SIGINT and SIGHUP raise into the run, so they take the same path;
teardown ignores them from its first line, so a second signal cannot leave
the agent holding the key. Any unexpected exception becomes a report line
`error: <type>: <message>` and exit 1, never a traceback. A runner killed
with SIGKILL leaves `ansible-playbook` running without the lock; the next
run treats its run directory as stale, and the key lifetime bounds the
agent.

### Exit codes

The store CLI's ([../secret-store/cli.md](../secret-store/cli.md)):

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | a host failed or was unreachable, the play failed, the model does not load, the agent holds a key other than the automation key, a signal ended the run, or an unexpected error |
| 2 | usage, or refused: a path, the second boundary, the settings, the pre-flight |
| 3 | missing: the automation key, a `stop` slot, a play target's host key |
| 4 | the store is locked, denied or unreachable, or another run holds the site's run lock |

The code comes first from phase 0 (the pre-flight's or a secret action's
`fundament_exit`, carried in `play.json`), else from `ansible-playbook`
(`report.exit_code`). The secret actions set it
([../secret-store/ansible.md#exit-codes-for-the-converge](../secret-store/ansible.md#exit-codes-for-the-converge)).

## The second boundary

No agent-written code may run in the process that holds the store, and
that rests on the workflow
([../secret-store/index.md#boundary-2-the-converge](../secret-store/index.md#boundary-2-the-converge)).
`boundary.checkout_refusal(path, role)` checks the visible half of it
before the store opens, with no override, and refuses naming the rule:

- the path is not its real path (symlink, `..`) or has a
  `.claude/worktrees` segment;
- no git toplevel, or a git dir that differs from the common dir: a
  worktree, whatever its branch is called;
- HEAD is not the symbolic ref `refs/heads/main`, or not its commit;
- any changed or untracked file. The site directory may be a subdirectory
  of its checkout; the whole checkout must be clean.

Git runs with the store's hermetic environment
([../secret-store/providers.md#hermetic-git](../secret-store/providers.md#hermetic-git)),
so a checkout's fsmonitor or hook never runs. The message says it is a
guard, not a proof: a clone of an agent's branch named `main` elsewhere
passes. The pre-flight refuses a run whose site HEAD moved after this
check ([converge.yml](#convergeyml)).

`git status` does not list ignored files, and the run loads some: in the
product checkout the built role catalogue, the host kit wheels (shipped
to every host) and any `__pycache__`; in a site checkout its built role
catalogue. A tampered ignored file passes the check
([../decisions/2026-10-28-converge-runner.md#open](../decisions/2026-10-28-converge-runner.md#open)).

A consequence: public halves the gate writes into `public/` dirty the
site checkout, and the next run is refused until the operator commits
them; the report lists them.

## Controller settings

`~/.config/fundament/secrets/converge/<site>.toml`, optional, held to the
same path rule, owner and mode as the store's settings file
([../secret-store/index.md#controller-settings](../secret-store/index.md#controller-settings)):
it decides where the agent socket lives, and that socket is root on every
host. Keys and defaults: `settings.load_run_settings`; unknown keys and
wrong types are refused.

- `state` - the run lock, the carried `known_hosts`, the run directories.
- `output` - the kept outputs of each run.
- `agent_key_lifetime` - how long the agent holds the key
  ([SSH](#ssh)).

Both directories are absolute, without `..`, outside the site and product
checkouts (checked before they are created), created 0700 and then held
to the store's path rule.

## The run directory

`<state>/run/<run-id>`, mode 0700, removed on every exit; `run-id` is UTC
time and four hex digits (`settings.run_id`). It holds the generated
configuration, the plugin filter file, the inventory source, `run.yml`,
`limit`, `ssh_config` and the run's `known_hosts` files.

The agent socket and the ssh and persistent control paths live apart, in
`settings.socket_dir(run)`: a directory under
`~/.local/state/fundament/secrets/.s/` named by a hash of the run
directory, anchored at the passwd home whatever `state` says, held to the
store's path rule, 0700, created and removed with the run directory. The
socket paths must fit the platform's `sun_path` with ssh's bind suffix
counted, which a run directory under the default state does not on a
typical home; only a home still too long is refused, naming the length.
The leading dot keeps `.s` apart from any site's state directory.

`settings.RunLock` is a non-blocking flock on `<state>/lock`: one run per
site and controller, since runs share the carried `known_hosts`. With the
lock held, every other run directory is a dead runner's: its agent's keys
are dropped through its socket, and its run and socket directories are
removed. No pid file decides staleness; the pid file's process is sent
TERM only when its command line reads as an `ssh-agent` on that run's
socket, so a reused pid is never signalled. Without `ps` or `/proc` that
cannot be read, and the agent lives, keyless, until its lifetime.

Outputs go to `<output>/<run-id>/` and are kept: `ansible.log`,
`play.json`, `report.json`, `report.txt`. Nothing removes them.

## Hermetic Ansible

The analogue of the store's hermetic git: every setting that can load
code or decide what runs is fixed in an `ansible.cfg` the runner
generates into the run directory. The list, each setting with its reason,
is `ansible_cfg.settings`; the generated file carries the reasons as
comments. The classes and why each is fixed:

- **Paths.** Ansible's home and local temp in the run directory, the
  collection path the release's own collection root (package data of
  the `fundament-cli` wheel, which carries the core collection, else the
  source checkout's `collections/`; `release.collection_root`), collection scanning of `sys.path`
  off, a collection that requires another `ansible-core` an error. Every
  role, library, module_utils and plugin-type path points at a directory
  that never exists, so only the release's collections load. `HOME`
  itself stays: the store refuses a `HOME` other than the passwd home.
- **Inputs.** The plugin filter file from the package, the one
  [inventory source](#the-inventory-plugin) with only `fundament.core.site`
  enabled, an unparsed source a failure, a pattern that matches nothing an
  error, vars plugins off, so no `host_vars/` or `group_vars/` is read.
- **Output.** The default stdout callback and the report callback, the
  log under the output directory, retry files off.
- **Safety.** Debug and the task debugger off, remote files not kept,
  cows off (a `cowsay` on `PATH` would run), host key checking on, force
  handlers.
- **Connection.** Ansible's own ssh-agent off (the key would pass through
  a variable), pipelining on (`secret_file` requires it), the ssh
  executable absolute, transfer through ssh only, ssh arguments naming
  the run's `ssh_config` (shell-quoted), control paths in the socket
  directory.

No setting is written empty except the vars plugin list: in
`ansible-core` an empty list is a list of one empty name and an empty path
is the configuration file's directory. Unknown keys are ignored silently,
so the tests count the settings `ansible-config dump` reports.

The child is `sys.executable -I -m ansible playbook fundament.core.converge
-e @<run>/run.yml --limit @<run>/limit`, plus `--check` and `--tags`, in
the run directory (`ansible_cfg.child_argv`). `-I` keeps the working
directory and user site off `sys.path`. Its environment
(`ansible_cfg.child_env`):

- dropped: `ANSIBLE_*`, `_ANSIBLE_*`, `PYTHON*`, `SSH_AUTH_SOCK`,
  `SSH_AGENT_PID`, `SSH_ASKPASS*`, `EDITOR`, `PAGER`. The allow list is
  empty; `EDITOR` and `PAGER` are the two unprefixed variables
  `ansible-core` runs as programs. `NO_COLOR`, the third unprefixed
  setting, runs nothing and stays;
- set: `ANSIBLE_CONFIG` and `SSH_AUTH_SOCK` (the run's agent socket);
- kept: `HOME`, `PATH`.

The collection declares `requires_ansible` in `meta/runtime.yml`, the
same floor as the runner's check.

## The inventory plugin

`fundament.core.site` is the run's one inventory: a thin wrapper over
`inventory(site)` ([../model/inventory.md#the-projection](../model/inventory.md#the-projection)).
The runner writes its source, `<run>/site.fundament.yml` (`plugin`,
`site`); `verify_file` accepts only `*.fundament.yml`. Refused before any
host is added:

- a relative site, `..`, a site that is not its real path;
- `host_vars/` or `group_vars/` beside the source;
- a second source in the same process (keyed on the source path, so a
  `refresh_inventory` of the same source passes).

A `ModelError` becomes a parser error listing every problem. Output: the
projection's hosts, groups (empty ones kept) and host variables, the
projection's `all_vars` and `fundament_site_dir` on `all`. Nothing else:
SSH options are the run's `ssh_config`, never inventory variables, so the
plugin stays `inventory(site)`.

`ansible-core` treats inventory values as untrusted data. Every value
stays data except one form, a whole value
`{{ lookup('fundament.core.secret', '<ref>') }}`: the projection's lazy
become password, which is trusted as a template, else it would reach the
connection as its literal text (`site.trusted`).

## SSH

`ssh`, `ssh-agent`, `ssh-add` and `ssh-keygen` are resolved on `PATH`
once; the absolute paths are used and reported, a missing one refused.

### The agent

`ssh-agent -D -a <socket dir>/a`, a child of the runner in its own
session. The
automation key (`site/automation-key`) is read from the store in the
runner's memory and piped into `ssh-add -t <agent_key_lifetime> -`, never
written; missing is exit 3. The agent must then hold exactly the public
half `public/site/automation-key.pub`, else exit 1. On every exit the
keys are dropped and the agent gets TERM, then KILL. The lifetime is the
backstop for a runner killed with SIGKILL; the next run clears what is
left ([The run directory](#the-run-directory)).

### ssh_config

Passed with `-F`, so neither the operator's nor the system file applies
(`ssh.ssh_config`). An ssh host is one with `ansible_host` and no other
connection plugin; a `pct` guest rides its node.

- One block per ssh host, keyed by address, `HostKeyAlias` the model
  name; two ssh hosts on one address are refused.
- A `fundament_jump` becomes a `ProxyCommand` running the same ssh with
  the same file, so the hop gets the same options and its own alias; it
  forwards to `[%h]:%p`, the one form ssh parses for an IPv6 target as
  well as an IPv4 one or a name.
- Paths are quoted, and the ProxyCommand's and `ssh_args`' words
  shell-quoted, so a space in the site, run or home path stays one
  argument.
- `Host *`: only the automation key (`IdentitiesOnly`, the public half as
  `IdentityFile`, the run's agent, no forwarding), batch mode, no
  password or keyboard-interactive, the run's known-hosts file and no
  global one, no host key updates, hashing, IP check or canonicalisation.

### Host keys

Two files, chosen per host block:

- **Managed hosts: trust on first use.** The carried `<state>/known_hosts`
  is copied into the run and used with `accept-new`; afterwards the model
  hosts' lines are merged back atomically (0600, other aliases kept). Each
  alias seen for the first time is reported with its fingerprint and
  whether it matches the public file of the host's `ssh-host-key` slot
  ([../model/inventory.md#host-keys](../model/inventory.md#host-keys)).
  `HostKey.public` decides where a key is read: the public file for a
  generated key, the store slot for imported key lines; whether a value
  exists is the runner's `store.exists`.
  The match is reported, never enforced: the gate writes that public half
  before enrolment installs the private one, so a host presents its old
  key until then. The carried file is never a source of truth and nothing
  is written into the site or the store.
- **Play targets: strict, never `accept-new`.** The block sets strict
  checking and `<run>/known_hosts.strict`, built from the value of the
  target's host-key slot (`stop`, public key lines the operator imports).
  A target whose slot is empty is scanned once the agent holds and has
  verified the key, since the hop to its carrier authenticates through
  the run's agent: a key exchange through its own block, the run's agent
  named explicitly, public-key authentication off towards the target (the
  key is never offered to it), into a scratch file that is deleted and
  never trusted. The report names the fingerprint and the import, and the
  run stops with exit 3 through the usual teardown.

A changed key fails the run in both cases. After a reinstall of a managed
host:

```
ssh-keygen -R <host> -f <state>/known_hosts
```

For a play target, after checking the scanned fingerprint out of band:

```
fundament secret put <host-key ref> --from-file <file>
```

## converge.yml

`fundament.core.converge`, run only by the runner, which writes
`fundament_run` (`run.yml`) and the limit. Phase 0 runs on every host of
the run, without facts, `any_errors_fatal`, tagged `always`:

1. `fundament.core.preflight`, `run_once`: a thin action over
   `fundament_cli.converge.preflight.check`, the one module of the runner
   the collection imports. It loads the site and the projection, opens
   the store, and refuses, naming host and rule:
   - a host outside the model, or a play host that is no run target;
   - more or fewer than one site directory among the play's hosts;
   - a site HEAD other than the one the second boundary checked;
   - a host whose inventory `fundament_tier` differs from its tier in
     `fundament_run.tiers`;
   - a target or `hub_only` host the model's `unreachable_targets` names
     (decision 43), printing its finding's line
     ([../model/inventory.md#unreachable-hosts](../model/inventory.md#unreachable-hosts));
   - as a backstop, any other target or hub without an `ansible_host`, so
     no host reaches a play without an `ssh_config` block;
   - a `pct` target: that transport is not shipped;
   - a play target whose host-key slot is empty.

   It warns with the store's walk warnings
   ([The walk bound](#the-walk-bound)). A refusal or a model error sets
   `fundament_exit` 2, an unavailable store 4.
2. `fundament.core.secret_gate`, `run_once`: every slot of the site,
   whatever the limit
   ([../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate)).

Then one play per tier, in the model's `TIERS` order, with
`hosts: "{{ fundament_run.tiers.<tier> }}"`, facts gathered and
`force_handlers`. The include loop runs over
`fundament_run.tier_roles[<tier>]` for the roles in the host's
`fundament_roles`, tagged with the row's tags and its phase through
`apply`. The host lists come from the runner, not from groups made at run
time: under the fixed `host_pattern_mismatch=error`, a play on a group
that never formed (no host of that tier in the run) fails the run, while
an empty list matches nothing. The pre-flight's tier check keeps
Ansible's view the deciding one.

A `hub_only` host runs phase 0 and its tier play but no role until roles
carry a hub marker; the hub refresh is those roles in their tiers, never a
separate play. The chassis play comes with the virt role.

## Targets and hubs

`targets.targets(site, inv, limits, no_hubs)`:

- No `--limit`: every managed host.
- `--limit NAME`, repeatable: a model host or a class (its `class_<c>`
  group), never a pattern. A name that is both or neither, a parked host
  and an empty class are refused.
- Every limit adds the managed hosts `hubs_of` names for what it names
  ([../model/inventory.md#hubs](../model/inventory.md#hubs)) as
  `hub_only`, with merged reasons and the hosts each serves, unless
  `--no-hubs`. A hub that is itself a target stays a full target. A hub
  the product does not manage (an appliance) is dropped
  (`Targets.dropped`) and reported with its reasons: its refresh is not
  this run's, and it never reaches the limit, the tier plan or a play.
  A managed hub without a connection is refused by the pre-flight like
  any target.

`targets.tier_roles(site, inv)` gives per tier one role order that every
managed host's role list is a subsequence of, computed over the whole
site so a limited run has the same order; ties break by phase, then name,
and contradicting orders are refused. `targets.tiers` maps every tier to
its run hosts, empty lists included. `run.yml` holds only `fundament_run`
(keys: `targets.run_vars`), which is no projected variable; `limit` holds
targets and hubs. Both are JSON, which Ansible reads as YAML.

## The walk bound

The git-crypt provider refuses a store whose git dir outgrows its walk
bound ([../secret-store/providers.md#the-checkout](../secret-store/providers.md#the-checkout)).
The pre-flight repeats `fundament secret check`'s warning at half the
bound through the same `Store.walk_warnings()`; the run goes on, and the
report carries the warning once.

## The report

The callback `fundament.core.report` keeps, from phase 0, the
pre-flight's refusals and warnings, the gate's generated public fields,
`to_mint`, `disabled` and `missing` (refs and public fields only, nothing
else of a result), the first `fundament_exit`, and the recap per host,
and writes `play.json` (0600, atomic) at the end.

The runner adds site, commit, product versions, executables, targets,
hubs with their reasons, dropped hubs, first contacts with fingerprints and match,
host-key scans with the import to make, the public files to commit and
the log path, and writes `report.json` and `report.txt` into the output
directory and the text to stderr. A failure before the output directory
exists goes to stderr only. The gate's public key line stays in
`report.json` and is left out of the text.

## What a site provides

- The site checkout as a clean clone on `main`, run from by the operator
  ([The second boundary](#the-second-boundary)).
- `site/automation-key` in the store and its public half in `public/`.
- Every play target's host key imported into its slot.
- On the controller: `ssh`, `ssh-agent`, `ssh-add`, `ssh-keygen`, `git`
  (and `git-crypt` for the store) resolving on `PATH`; optionally the
  settings file; a passwd home short enough for the socket directory.
- The refresh of hubs the product does not manage, elsewhere.

## What the operator still verifies

Nothing has run against a host, and nothing that starts `ansible-playbook`
ran inside the agent sandbox, whose RPC manager binds a local port. The
skipped live test runs outside it:

```
make test
```

- A converge of a real site: phase 0 once under several forks, no planted
  plugin running, a missing `stop` slot stopping the run first.
- Live SSH: a changed key failing the run, a managed first contact
  reported, a play target without a key scanned and refused.
- Retention of `<output>/*` and the agent key lifetime, both the
  operator's call.
- An install of the `fundament-cli` wheel into a fresh environment; the
  tests extract it and import from there.
- On a controller without `ps` or `/proc`, a stale agent keeps running
  keyless until its lifetime.
