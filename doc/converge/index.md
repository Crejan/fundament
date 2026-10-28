# The converge runner

`fundament converge` runs the product's `converge.yml` against a site, in
an `ansible-playbook` process that holds the secret store and into which
nothing loads from outside the installed release and the site checkout.
Code: `python/cli/src/fundament_cli/converge/` (the package docstrings
hold the contracts), the plugins of `fundament.core`
(`collections/ansible_collections/fundament/core/README.md`). Decisions:
[../decisions/2026-10-28-converge-runner.md](../decisions/2026-10-28-converge-runner.md),
revised by
[../decisions/2026-10-28-converge-runner-fixes.md](../decisions/2026-10-28-converge-runner-fixes.md).

## The command

```
fundament converge SITE_DIR [--limit NAME]... [--tags T[,T]] [--check] [--no-hubs]
```

The parser is closed: any other argument (`-e`, `-i`, a vault or
connection flag, an abbreviation) is a usage error. `-e` outranks every
projected variable, so a passthrough would let the caller rewrite the
model. `-h` or `--help` prints the usage only as the sole first argument;
anywhere else it is an unknown argument. Every way out of the parser,
its own exit included, is a refusal with exit 2 and a report, so no run
ends with 0 and no report. `--limit` and `--no-hubs`:
[Targets and hubs](#targets-and-hubs).

`--tags` is checked twice. Its shape (comma-separated words, grammar
`cli.TAG`) before anything loads, so it is passed to the child as one
word and never read as an option. Once the site has loaded
(`cli.tag_refusal`), every tag must name a phase (`entities.PHASES`), a
profile row's tag or a role of the site's tier role orders, the three
things `apply` tags each role with ([converge.yml](#convergeyml)).
Ansible's special tags (`profile_table.ANSIBLE_TAGS`) are refused by
name: `always` runs a role under any `--tags` and `never` skips it, so
they would change what a selection means.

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
5. Every role of every tier resolved in the release
   ([Roles from the release](#roles-from-the-release)), then `--tags`
   against the site; the run's slots
   ([../model/secrets.md#the-slots-of-a-run](../model/secrets.md#the-slots-of-a-run)).
6. [Settings](#controller-settings), the ssh programs, the run lock,
   stale runs cleared, the [run directory](#the-run-directory).
7. The [configuration](#hermetic-ansible), the run files, the store, the
   seed and carried [host-key files](#host-keys) and the `ssh_config`,
   the agent, then the scan of play targets without a host key and the
   probe of contacted hosts with a public half or a carried line.
8. `ansible-playbook`, then `play.json` read, the
   [report](#the-report) written.

`finally` stops `ansible-playbook` (TERM, then KILL after
`cli.CHILD_STOP_SEC`), merges first contacts back into the carried
known-hosts file once it was prepared, stops the agent and removes the
run directory. The merge-back runs on every exit path, an interrupt or an
exception included, so first-contact evidence is never dropped. Its own
failure is the report line `known_hosts merge-back failed, first-contact
evidence of this run is lost: ...`; it turns an otherwise ok run into
exit 1 and never replaces another error's code. `cli.SIGNALS`
(TERM, INT, HUP, QUIT: everything a terminal or a supervisor sends to
stop a run) raise into the run, so they take the same path; teardown
ignores them from its first line, so a second signal cannot leave the
agent holding the key. Any unexpected exception becomes a report line
`error: <type>: <message>` and exit 1, never a traceback. A runner killed
with SIGKILL leaves `ansible-playbook` running without the lock; the next
run treats its run directory as stale, and the key lifetime bounds the
agent.

### Exit codes

The store CLI's ([../secret-store/cli.md](../secret-store/cli.md)):

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | a host failed or was unreachable, the play failed, the model does not load, the agent holds a key other than the automation key, a signal ended the run, the merge-back failed on an otherwise ok run, or an unexpected error |
| 2 | usage, or refused: a path, the second boundary, the settings, a role outside the release, a tag, an unreadable public half, the pre-flight |
| 3 | missing: the automation key, a `stop` slot, a play target's host key; or a host key the probe refused ([Host keys](#host-keys)) |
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

- the path is not its real path (symlink, `..`), not a directory, or has
  a `.claude/worktrees` segment;
- no git toplevel, or a toplevel that is not its real path or does not
  hold the path (a `core.worktree` setting moving the checkout);
- a git dir that differs from the common dir: a worktree, whatever its
  branch is called;
- a `.git` that is not a real directory (a gitfile or a link puts the
  repository's state outside the checkout), or a git dir other than that
  `.git`;
- HEAD is not the symbolic ref `refs/heads/main`;
- any index entry whose `git ls-files -v` tag is not `H`: an
  assume-unchanged or skip-worktree flag, or any other state, hides an
  edit from `git status`;
- any gitlink: a submodule's content is not this check's to vouch for,
  and no site or product carries one;
- a pattern in `<common dir>/info/exclude` or `<common dir>/info/attributes`
  (comment and blank lines aside, so a fresh clone passes): it hides
  untracked files outside the tracked `.gitignore`, or changes how files
  compare outside the tracked `.gitattributes`;
- any changed or untracked file, every untracked file listed and no
  submodule ignored.

No local configuration narrows what the check sees: every git call of
the check pins, on the command line, which outranks the checkout's own
config, the settings a local config could use to hide an edit or a file
(stat trust, file mode, symlinks, the untracked cache, line endings,
untracked listing; `boundary.CHECK_CONFIG`, each key with its reason),
on top of the store's hermetic git, which already pins the ignore and
attributes files and the fsmonitor. Settings that change only how names
compare are left alone; the code says which and why.

The site directory may be a subdirectory of its checkout; the whole
checkout is checked.

Git runs with the store's hermetic environment
([../secret-store/providers.md#hermetic-git](../secret-store/providers.md#hermetic-git)),
so a checkout's fsmonitor or hook never runs. A filter driver cannot be
switched off that way: a tracked `.gitattributes` naming a filter whose
driver the checkout's config defines makes `git status` run that program
and accept an edited file. So, before any `ls-files` or status, the check
reads the effective config its git sees, every scope and include, and
refuses any `filter.*` key, naming key and origin
(`boundary.PROGRAM_KEYS`; the comment there names the other
program-running keys and why none of them runs here). Every git call of
the check runs in its own process group under a deadline
(`boundary.GIT_TIMEOUT_SEC`). Past it the group is killed, the wait for
git's output is bounded by `boundary.GIT_GRACE_SEC`, and the check
refuses naming the call: a call returns or is refused within the
deadline plus the grace, whatever it left behind. A program that left
git's process group is cut off from the check, not killed. Nothing
configured can hold the runner or the pre-flight. The message says it is a guard,
not a proof. HEAD is checked by name, with no upstream to compare
against: a branch named `main` without upstream passes, so a clone of an
agent's branch renamed `main` elsewhere passes too. The pre-flight
re-runs this check on both checkouts from the child and refuses a run
whose site HEAD moved or whose checkouts changed after it
([converge.yml](#convergeyml)).

`git status` does not list ignored files, and the run loads some: in the
product checkout the built role catalogue, the host kit wheels (shipped
to every host) and any `__pycache__`; in a site checkout its built role
catalogue. A tampered ignored file passes the check
([../decisions/2026-10-28-converge-runner.md#open](../decisions/2026-10-28-converge-runner.md#open)).

A consequence: public halves the gate writes into `public/` for the
run's hosts dirty the site checkout, and the next run is refused until
the operator commits them; the report lists them.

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
  ([SSH](#ssh)); the default, `settings.AGENT_KEY_LIFETIME`, is a run's
  bound, not a working day.

Both directories are absolute, without `..`, outside the site and product
checkouts, and their own real path with no link anywhere on them, the
not yet existing part included; all of it is checked before they are
created and again after, so a refused path leaves nothing behind and a
link swapped in meanwhile is caught. Created 0700, then held to the
store's path rule.

## The run directory

`<state>/run/<run-id>`, mode 0700, removed on every exit; `run-id` is UTC
time and four hex digits (`settings.run_id`). It holds the generated
configuration, the plugin filter file, the inventory source, `run.yml`,
`limit`, `ssh_config` and the run's `known_hosts` files. The run
directory and the socket directory below are held to the same real-path
rule as the settings' directories, before and after they are made.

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
  `SSH_AGENT_PID`, `SSH_ASKPASS*`, `EDITOR`, `PAGER`, and a shell's
  startup inputs `BASH_ENV`, `ENV`, `ZDOTDIR`, `SHELLOPTS`, `BASHOPTS`,
  `CDPATH`, `BASH_FUNC_*` (`ansible_cfg.DROPPED`,
  `ansible_cfg.DROPPED_PREFIXES`). The allow list is empty; `EDITOR` and
  `PAGER` are the two unprefixed variables `ansible-core` runs as
  programs. `NO_COLOR`, the third unprefixed setting, runs nothing and
  stays;
- set: `ANSIBLE_CONFIG`, `SSH_AUTH_SOCK` (the run's agent socket) and
  `SHELL` (`ansible_cfg.SHELL`, POSIX `sh`);
- kept: `HOME`, `PATH`.

ssh runs a `ProxyCommand` as `$SHELL -c`, with the run's agent socket in
reach. The operator's login shell would read its startup files first,
and a `sh` that is bash in POSIX mode (as on macOS) still reads
`BASH_ENV`, `ENV`, `SHELLOPTS` and exported functions; so the shell is
fixed and its startup inputs go. The same scrubbed environment
(`ansible_cfg.tool_env`, with the agent it talks to) is the environment
of every `ssh`, `ssh-agent` and `ssh-add` the runner starts itself: the
scans and probes, the agent, the key add, the stale-run cleanup. The
child's is that environment plus `ANSIBLE_CONFIG`.

The collection declares `requires_ansible` in `meta/runtime.yml`, the
same floor as the runner's check.

### Run variables are data

`run.yml` reaches the child as `-e @<run>/run.yml`, and `ansible-core`
loads an `@file` trusted as a template, so every string in it would
render, and it carries site data (row tags, role names). The runner
writes it with one function, `targets.unsafe_yaml`: a YAML dumper puts
the `!unsafe` tag on the one `fundament_run` mapping, which makes the
whole subtree data and leaves only the top key trusted. The play reads
the values and never renders them; `hosts:` still takes the tier lists.
The file stays `-e` rather than an inventory variable: a play's `hosts:`
is templated without a host, so it cannot see inventory variables, and
an inventory variable is outranked by role variables and `set_fact`. A
YAML dumper, not JSON under the tag: JSON writes a character outside the
basic plane as a surrogate pair, which the YAML loader refuses.

The inventory source, which the plugin reads trusted as well, carries
only the site path, and the plugin sets `fundament_site_dir` from it as
plain data ([The inventory plugin](#the-inventory-plugin)).

### Roles from the release

`include_role` resolves a name it cannot resolve as a collection role as
a path, and a path would load site Ansible content with its own plugins
into the process that holds the store. So before any run file is written,
the store opened or the agent started, `release.role_refusals` checks
every role of every tier role order (the whole site's, not only the
targets'), against the release's collection root
(`release.collection_root`):

1. the name is a collection role name
   ([../model/roles.md#role-names](../model/roles.md#role-names));
2. its namespace is a release namespace: a directory under
   `ansible_collections/` holding at least one collection with a
   `galaxy.yml` or `MANIFEST.json`;
3. its own collection carries a `galaxy.yml` or `MANIFEST.json`;
4. the role directory exists in that collection;
5. its real path lies inside the collection root's.

Every refusal is listed with the profiles that name the role, and the run
stops with exit 2. A site whose profile names a site role therefore does
not converge, under any limit, until that role ships in a collection of
the release: site Ansible content is not loaded. The shape is the
model's at load; the namespace and resolution are the runner's, since
the model is loaded by more than the converge.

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
projection's `all_vars` and `fundament_site_dir` on `all`, the latter a
plain string whoever wrote the source, since the source loads trusted as
a template. Nothing else:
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

The trust of every host is decided before the play, per host, from what
the site holds and what the controller carried from earlier runs
(`ssh.trust`). Every contacted host's trust word is reported
([The report](#the-report)): the run's hosts and every jump their blocks
hop through, transitively (`cli.contacted`), so a jump outside the limit
is in the trust list, the first-use list and the probe too. Two files:

- **The seed file** `<run>/known_hosts.seed`, 0600, written before the
  agent starts: one line `<alias> <type> <key>` per key the site holds,
  the alias the model host name (`HostKeyAlias`). Its sources, over every
  host of `host_keys`
  ([../model/inventory.md#host-keys](../model/inventory.md#host-keys)),
  not only the run's, since jumps and carriers connect through the same
  `ssh_config`: a managed host's public half `public/<ref>.pub` in the
  site checkout (`HostKey.public`), and a play target's imported slot
  value from the store. A half that is a link or not a regular file, or
  that holds no key, is refused with exit 2: a strict host's key comes
  only from the checkout the boundary checked.
- **The carried file** `<state>/known_hosts`, copied into the run. It
  lives under the runner's state directory only, never in the site or
  the store, and a line in it counts only for its own alias. Afterwards
  the model hosts' lines are merged back atomically (0600, other aliases
  kept), on every exit path. It is never a source of truth.

  The runner writes the carried file; ssh honours a hand-added pattern,
  host list or `@cert-authority` line in it for any alias, so edit it
  only with `ssh-keygen -R <host> -f <state>/known_hosts`.

| Host | Block | Accepted | Trust word |
|---|---|---|---|
| Play target with a slot value | strict, seed file only | its imported slot value | `slot` |
| Managed host with a public half | strict, seed file then carried file | its half, or the line carried for its alias | `half`, `carried-pre-delivery`, `unprobed`, or `refused` |
| Managed host without a half, a line carried | `accept-new`, carried file first | the carried line; a changed key is refused by the probe | `carried`, `unprobed`, or `refused` |
| Managed host without a half, nothing carried | `accept-new`, carried file first | the first key it presents | `first-use` |
| Play target without a slot value | scanned, refused with exit 3 | nothing | - |

The carried file comes first where `accept-new` applies because ssh
writes a new key to the first file. The words are `ssh.SLOT` to
`ssh.MISMATCH`, their report text `report.ACCEPTED`.

A host with a half accepts the carried line too because an adopted host
keeps its own key until host-key delivery installs the generated one:
the gate writes the half on its first run, before anything installs it.
Its first run is therefore first use, and from the second it has the half
and the carried line, and is strict on both. A host the product enrolled
presents its half from first boot. Trust on first use remains only where
the site holds no half and the controller carries no line.

**The probe.** After the agent holds and has verified the key (a jump's
hop authenticates through it), each contacted host with a half or a
carried line is probed before the child starts (`ssh.scan`): a key exchange through its own
block, public-key authentication off so the key is never offered, into a
scratch file that is deleted and never trusted. `ssh.accepted` compares
what it presents with its half and with the line carried for its own
alias, never another's, so a line carried for one host never accepts
the same key for another:

- the half: `half`;
- the carried line: `carried-pre-delivery` for a host with a half, so
  delivery shows as pending; `carried` for a host without one;
- neither: `refused`; the run stops with exit 3 (`errors.HostKeyRefused`)
  before the child starts, naming each refused host with the fingerprint
  it presented and the fingerprints of the half and the carried line it
  failed (`none` where nothing is carried);
- no key seen, or a host without an ssh connection: `unprobed`; ssh
  still refuses a key that differs from what its files hold for the
  alias.

Without the probe ssh fails an impostor or a changed key only at the
host's first task, after the play started.

**Play targets.** A target whose slot is empty is scanned the same way
once the agent holds the key, since the hop to its carrier
authenticates through it. The report names the fingerprint and the
import, and the run stops with exit 3 through the usual teardown.

A changed key fails the run in every mode. After a reinstall of a
managed host, check its new key out of band, then drop the carried line:

```
ssh-keygen -R <host> -f <state>/known_hosts
```

and commit its new public half where the gate wrote one, so the next run
pins the key the host now has.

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
   - a site HEAD other than the one the second boundary checked, or a
     site or product checkout the boundary's own check
     (`preflight.checkout_refusals`) now refuses: an edit after the
     runner's check, committed or not;
   - a host whose inventory `fundament_tier` differs from its tier in
     `fundament_run.tiers`;
   - a target or `hub_only` host the model's `unreachable_targets` names
     (decision 43), printing its finding's line
     ([../model/inventory.md#unreachable-hosts](../model/inventory.md#unreachable-hosts));
   - as a backstop, any other target or hub without an `ansible_host`, so
     no host reaches a play without an `ssh_config` block;
   - a `pct` target: that transport is not shipped;
   - a `fundament_run.slots` other than `run_slots` over the run's
     targets and `hub_only` hosts, recomputed from the model it loaded
     ([../model/secrets.md#the-slots-of-a-run](../model/secrets.md#the-slots-of-a-run));
   - a play target whose host-key slot is in the run's slots and empty.

   It warns with the store's walk warnings
   ([The walk bound](#the-walk-bound)). A refusal or a model error sets
   `fundament_exit` 2, an unavailable store 4.
2. `fundament.core.secret_gate`, `run_once`, with
   `slots: "{{ fundament_run.slots }}"`: the run's slots, so a limited
   run creates values and writes public halves for its own hosts only, and
   a `stop` slot of a host outside the run does not stop it
   ([../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate)).
   One function, two calls, compared: the gate needs no model, and a set
   passed alone could be stale.

Then one play per tier, in the model's `TIERS` order, with
`hosts: "{{ fundament_run.tiers.<tier> }}"`, facts gathered and
`force_handlers`. The include loop runs over
`fundament_run.tier_roles[<tier>]` for the roles in the host's
`fundament_roles`, tagged through `apply` with the row's tags, its phase
and its role name, the three things `--tags` may select
([The command](#the-command)). The host lists come from the runner, not from groups made at run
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
(keys: `targets.run_vars`, the run's slots among them), which is no
projected variable, as data ([Run variables are data](#run-variables-are-data));
`limit` holds targets and hubs, one per line.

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
hubs with their reasons, dropped hubs, refusals (each role outside the
release with its profiles, a failed merge-back), per contacted host the
key its connections accept (`host_trust`, [Host keys](#host-keys)), the probes
with their fingerprints and outcome (`probes`), first contacts with
fingerprints and match, host-key scans with the import to make, the
public files to commit, the log path, and the hosts trusted on first use
(`first_use`), and writes `report.json` and `report.txt` into the output
directory and the text to stderr. In the text, one line per contacted
host names the accepted key (`report.ACCEPTED`), one line per probed host says
what its probe saw (`probes[].line`, the refusal's wording for a refused
host), and the first-use list is the last line, where an operator reads
first. A
failure before the output directory exists goes to stderr only. The
gate's public key line stays in `report.json` and is left out of the
text.

## What a site provides

- The site checkout as a clean clone on `main`, run from by the operator
  ([The second boundary](#the-second-boundary)).
- `site/automation-key` in the store and its public half in `public/`.
- Every play target's host key imported into its slot; every managed
  host's public half committed, which pins that host from the next run.
- Every role its profiles name shipped in a collection of the release,
  site roles under the site's own namespace
  ([Roles from the release](#roles-from-the-release),
  [../model/roles.md#role-names](../model/roles.md#role-names)).
- No git filter in its checkout's config, git LFS included: a site
  checkout with one is refused by the converge
  ([The second boundary](#the-second-boundary)).
- No index flag, submodule, `info/exclude` or `info/attributes` pattern
  or gitfile `.git` in
  its checkout ([The second boundary](#the-second-boundary)).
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
  reported, a play target without a key scanned and refused, and an
  impostor on a host with a public half refused by the probe before any
  task (the skip-listed live probe needs a local sshd), and a
  `ProxyCommand` under a hostile `$SHELL`.
- A live play with the `--tags` selection by row tag, phase and role
  name.
- Retention of `<output>/*`, the operator's call.
- An install of the `fundament-cli` wheel into a fresh environment; the
  tests extract it and import from there.
- On a controller without `ps` or `/proc`, a stale agent keeps running
  keyless until its lifetime.
