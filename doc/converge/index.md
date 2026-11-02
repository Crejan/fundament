# The converge runner

`fundament converge` runs the product's `converge.yml` against a site, in
an `ansible-playbook` process that holds the secret store and into which
nothing loads from outside the installed release and the site checkout.
Code: `python/cli/src/fundament_cli/converge/` (the package docstrings
hold the contracts), the plugins of `fundament.core`
(`collections/ansible_collections/fundament/core/README.md`). Decisions:
[../decisions/2026-10-28-converge-runner.md](../decisions/2026-10-28-converge-runner.md),
revised by
[../decisions/2026-10-28-converge-runner-fixes.md](../decisions/2026-10-28-converge-runner-fixes.md)
and
[../decisions/2026-10-28-converge-runner-fixes-2.md](../decisions/2026-10-28-converge-runner-fixes-2.md);
site roles:
[../decisions/2026-10-30-site-roles.md](../decisions/2026-10-30-site-roles.md);
the OS gate and the second collection:
[../decisions/2026-11-02-os-fact.md](../decisions/2026-11-02-os-fact.md).
One further page: [site_role.md](site_role.md).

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
   programs must not hold `%` (an ssh token), `$` (ssh expands `${ENV}`
   in path options), `"`, `;` (an inline comment in `ansible.cfg`) or a
   control character (`settings.path_refusal`): what quoting cannot
   carry is refused, a space is quoted.
2. The installed `ansible-core` at least `release.ANSIBLE_MIN`, read once
   through `importlib.metadata` and compared through `packaging.version`:
   the version the fixed configuration was enumerated against.
3. [The second boundary](#the-second-boundary) on the site checkout,
   which pins the commit the run reads (`boundary.checked_commit`), then,
   when the runner runs from a source checkout, on the
   [product checkout](#the-product-checkout).
4. [Settings](#controller-settings) by the site directory's name (the
   model refuses a site named otherwise), the ssh programs, the run
   lock, stale runs cleared, the [run directory](#the-run-directory).
5. [The snapshot](#the-snapshot) of the pinned commit; from here every
   reader reads it.
6. `load_site`; targets, tier role orders and the tier plan; nothing to
   converge is refused.
7. Every role of every tier resolved in the release and the site's own roles
   checked ([Roles from the release](#roles-from-the-release)), then `--tags`
   against the site; the run's slots
   ([../model/secrets.md#the-slots-of-a-run](../model/secrets.md#the-slots-of-a-run)).
8. The [configuration](#hermetic-ansible), the run files, the store, the
   seed and carried [host-key files](#host-keys) and the `ssh_config`,
   the agent, then the scan of play targets without a host key and the
   probe of contacted hosts with a public half or a carried line.
9. `ansible-playbook`, then `play.json` read, the
   [report](#the-report) written.

Steps 5 to 9 run inside the teardown, so a refusal there still removes
the run directory.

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
| 2 | usage, or refused: a path, the second boundary, the snapshot, the settings, a role outside the release, a tag, a site word the writer refuses, an unreadable public half, the pre-flight |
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
before the store opens, with no override, and refuses naming the rule.
For the site, `boundary.checked_commit` wraps it: HEAD is read before
and after the whole check and must be one commit on `main` both times
(`boundary.pinned`), so a commit made while the check runs is a refusal,
not a race; that commit is what [the snapshot](#the-snapshot) exports.
Both checkouts:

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
  submodule ignored;
- any `refs/replace/` ref or an `info/grafts` file: git would show other
  objects than the commit holds. Every git call of the check also runs
  with replace objects off (`core.useReplaceRefs=false` in
  `boundary.CHECK_CONFIG`, `GIT_NO_REPLACE_OBJECTS` in the store's git
  environment), so a replace ref cannot make an edit compare clean.

The site checkout besides, on the site directory only:

- an ignored file a reader of the site reads (`loader.layout_reads`: a
  named model file, a `*.yml` of a table or hardware directory, a public
  half); an ignored file no reader reads (an editor's) passes. Status
  lists ignored files with `--ignored=traditional`, which names each file
  inside an ignored directory too;
- any link in HEAD's site tree, inside the checkout or not: a site holds
  YAML and public halves, and a link lets two paths hold one content;
- then, on disk (`boundary._site_links`), any link on the way from the
  checkout's top to the site directory, and any link anywhere under it,
  ignored or not, `public/` and every dot directory included (a `.venv`
  link refuses the run); only the top-level `.git` of a checkout whose top
  is the site directory is not walked, being git's own. The walk does not
  follow links. HEAD's tree is checked first, so a committed link keeps
  its message. The refusal names the link relative to the site directory:
  `<rel> is a link; links are not allowed in a site, ignored or not`. Why
  on disk too: the store and the gate read and write the worktree's
  `public/`, and an ignored link there leads outside it. No directory is
  exempt: an exemption would change what a site may hold;
- a `text`, `eol`, `crlf`, `ident`, `working-tree-encoding` or `filter`
  attribute other than unspecified or unset on a site file
  (`boundary.ATTRIBUTES`, read from the index, which equals HEAD after a
  clean status): the worktree's bytes may then differ from the blob
  while status says clean. `-text` and `binary` pass.

The snapshot makes the ignored-file, HEAD-link and attribute checks inert
for the run; they stay so that
the worktree the operator sees is what converges.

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
agent's branch renamed `main` elsewhere passes too.

A consequence: public halves the gate writes into the checkout's
`public/` for the run's hosts dirty the site checkout, and the next run
is refused until the operator commits them; the report lists them.

### The snapshot

`snapshot.export(top, prefix, commit, dest)` writes the site subtree of
the pinned commit into `<run>/site/<site directory name>`
(`snapshot.SNAPSHOT_DIR`; the name keeps the model's site-name check
true), right after the run directory exists:

- from raw blobs: `ls-tree` of `<commit>:<prefix>` and one
  `cat-file --batch`, with replace objects off and no attribute
  consulted. `git archive` is not used: it applies the eol, `ident` and
  `working-tree-encoding` conversions and `export-subst`;
- each blob's bytes hashed and compared with its id, since `cat-file`
  does not verify a loose object;
- each file created exclusively without following a link, mode 0400,
  under directories the export makes itself; at the end every directory
  is 0500;
- refused, naming the path: a link or a gitlink, a path component that
  is empty, `.`, `..` or `.git` in any case, a backslash or a control
  character, two paths that collide on the filesystem (case or Unicode
  normalisation), a hash mismatch, git past the boundary's deadline.

Objects are immutable by id, so the snapshot is the commit: an edit, a
commit or an ignored file in the worktree after the check never reaches
the run. Every reader takes the snapshot: `load_site`, the store's view
(`open_store`), the seed file's and the agent's public halves, the
`ssh_config`'s `IdentityFile`, the inventory source and through it the
plugin, the pre-flight, the gate, every lookup
(`fundament_run.site_dir`) and the copy of a [site role](site_role.md) to its
host. Writes go to the real checkout: the gate's
public halves through its `public_dir`
([../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate)),
`fundament_run.checkout` naming the site directory, and the store opened
with that `public/` as its public root
([../secret-store/index.md#public-halves](../secret-store/index.md#public-halves)).
No reader of this run reads back what the gate wrote: the merge-back
compares a first contact with the snapshot's half or the gate's reported
public key ([Host keys](#host-keys)). The run directory's removal makes
the snapshot writable first ([The run directory](#the-run-directory)).

### The product checkout

The snapshot covers the site only. When the runner runs from a source
checkout, the product's collection and Python packages load from that
checkout during the run. It keeps the boundary check before the run (the
same rules, `.claude/worktrees` and the real path included) and the
pre-flight's recheck from the child ([converge.yml](#convergeyml)).
After the recheck its window is open: a stated limit of decision 40
([../decisions/2026-10-28-converge-runner-fixes-2.md](../decisions/2026-10-28-converge-runner-fixes-2.md),
entry 8). Its ignored files (the built role catalogue, the host kit
wheels, any `__pycache__`) are not checked
([../decisions/2026-10-28-converge-runner-fixes-2.md#open](../decisions/2026-10-28-converge-runner-fixes-2.md#open)).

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
`limit`, `ssh_config`, the run's `known_hosts` files, each host's
[site role params](site_role.md#params) under `site-params/` and
[the snapshot](#the-snapshot) under `site/`. Removal
(`settings.remove_run_dir`, the stale-run cleanup too) makes the
snapshot's directories writable first, so the read-only tree goes with
the run. The run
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
  the `fundament-cli` wheel, which carries `fundament.core` and
  `fundament.linux` (`force-include` in its `pyproject.toml`), else the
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
- **Facts.** `inject_facts_as_vars` off. A
  [site role](site_role.md) is root on its host and can replace the Python
  there, so every later product task on that host returns what it chooses;
  injected, a forged `ansible_facts` key outranks an inventory variable of the
  same name (`host_kit_uv_mirror`, say), and `clean_facts` does not remove it.
  Product roles read `ansible_facts[...]`, `ansible_check_mode` and
  `ansible_failed_result`, never an injected fact.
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

Each collection declares `requires_ansible` in `meta/runtime.yml`, the
same floor as the runner's check: a collection without the file passes the
mismatch setting silently.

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
into the process that holds the store. So the child includes only what the
release holds: each row of `fundament_run.tier_roles` carries `run`, the role
itself for a product role and `fundament.linux.site_role`
(`targets.SITE_ROLE`) for a site role (`RoleSpec.site`), and `converge.yml`
includes `item.run`. The name of a site role never reaches `include_role`.
Before any run file is written, the store opened or the agent started,
`cli.role_refusals` hands `release.role_refusals` the `run` of every role of
every tier role order (the whole site's, not only the targets'), checked
against the release's collection root (`release.collection_root`):

1. the name is a collection role name
   ([../model/roles.md#role-names](../model/roles.md#role-names));
2. its namespace is a release namespace: a directory under
   `ansible_collections/` holding at least one collection with a
   `galaxy.yml` or `MANIFEST.json`;
3. its own collection carries a `galaxy.yml` or `MANIFEST.json`;
4. the role directory exists in that collection;
5. its real path lies inside the collection root's.

A collection root is one with core's `galaxy.yml` (`release.GALAXY`); a release
missing `fundament.linux` fails here, per role, by name.

Every refusal is listed with the profiles that name the role. Then
`site_role_problems` reads the snapshot's `collections/`
([../model/site-roles.md#the-tree-check](../model/site-roles.md#the-tree-check)),
each problem naming its path, whatever the limit and whichever role a profile
names. Any of these stops the run with exit 2. The shape is the model's at
load; the namespace, resolution and the tree check are the runner's, since the
model is loaded by more than the converge.

The boundary is that the child never loads a site role. The site's
`collections/` is on no search path of the child and the configuration below
is the same with or without one: the role's code runs on its host
([site_role.md](site_role.md)). On the controller only product-written
expressions run, over `item.role`, a checked name, and the inner run's stdout,
untrusted data. If a defect marked a site role as product, its name would reach
the checks above and be refused as outside the release.

## The inventory plugin

`fundament.core.site` is the run's one inventory: a thin wrapper over
`inventory(site)` ([../model/inventory.md#the-projection](../model/inventory.md#the-projection)).
The runner writes its source, `<run>/site.fundament.yml` (`plugin`,
`site`, the [snapshot](#the-snapshot)); `verify_file` accepts only `*.fundament.yml`. Refused before any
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
stays data except the secret lookups the projection itself recorded
(`Inventory.lookups`,
[../model/inventory.md#the-projection](../model/inventory.md#the-projection)),
today the lazy become password, which must render or it would reach the
connection as its literal text. `site.host_variables` trusts a value as
a template only where the record names its host and key and the value
equals `lookup_expression(ref)` byte for byte; a recorded lookup with
another value fails the parse as a projection defect. A value of any
other key stays data whatever its shape, so a lookup-shaped param is
data here and refused at load before that
([../model/roles.md#lookup-shaped-values](../model/roles.md#lookup-shaped-values)).

The plugin is the writer of the connection variables, and Ansible's ssh
plugin puts `ansible_user` into its command line unescaped, so
`site.connection_refusal` re-checks each before Ansible sees it,
whatever the load checked: `ansible_user` a login name
([../model/people.md#logins](../model/people.md#logins)),
`ansible_host` an IP address, `ansible_connection` the `pct` plugin
(`inventory.PCT_CONNECTION`), the guest id (`inventory.PCT_VMID`) a
positive integer, `ansible_become` a boolean, `ansible_become_method`
`sudo`, `ansible_become_password` only as the recorded lookup. The backstop is
complete, and every refusal falls before the first host is added; refused:

- a host named in `inventory.RESERVED_HOSTS`
  ([../model/inventory.md#the-controller-is-no-site-host](../model/inventory.md#the-controller-is-no-site-host));
- every key starting `_` (ansible-core honours `_ansible_*` debug and
  coverage variables) and every magic name (`rolespecs.MAGIC`);
- every `ansible_*` key the projection does not write;
- a recorded key whose value is not exactly its lookup expression, and an
  unrecorded `ansible_become_password`;
- an `ansible_host` that `inventory.address_refusal` refuses (loopback,
  unspecified, link-local, multicast, not an address).

That this covers every variable ansible-core reads is a test over the
pinned ansible-core (`tests/core/test_ansible_variable_surface.py`): every
`vars:` name of the connection, become and shell plugins, the doc
fragments and `config/base.yml` starts `ansible_` or `_`, or is
`inventory_hostname`. An upgrade that adds an unprefixed name fails it.
Which refs a lookup may read:
[../secret-store/ansible.md#lookup-secret](../secret-store/ansible.md#lookup-secret).

### No delegation

No product role delegates. ansible-core resolves a delegate by inventory
name, so a site host named like the controller would answer for it, and
it resets `connection: local` on a delegated task to the default
transport unless the delegate's name and address are both in its
`C.LOCALHOST`: stating `connection: local` does not defend. A role that
needs the controller's files uses `fundament.core.controller_files`, which
runs in the controller process with no inventory host and no transport
([../host/kit.md#controller-files](../host/kit.md#controller-files)). The
role-surface check refuses `delegate_to`, `local_action` and
`delegate_facts` in every role and collection playbook
([../model/roles.md#the-role-surface](../model/roles.md#the-role-surface));
`run_once` with delegation is a `delegate_to` and refused with it.

## SSH

`ssh`, `ssh-agent` and `ssh-add` are resolved on `PATH`
once (`ssh.TOOLS`); the absolute paths are used and reported, a missing one refused.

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
- Every site string the runner writes into `ssh_config`, the scan's or
  probe's argv or the seed file goes through the writer's own check,
  whatever the load checked: `ssh.config_word`, a positive charset
  (`ssh.WORD`: no whitespace, control character, `%`, `$`, quote, `@`,
  shell or `Host`-pattern syntax, leading `-` or `.`);
  `ssh.address_word` adds an IP address (`Host`, the jump's address, the
  scan target), `ssh.alias_word` a model host name (`HostKeyAlias`, the
  seed's host field). A refusal names the host and the field, exit 2.
- Inside the `ProxyCommand`, which ssh hands to `sh -c` after expanding
  `%h` and `%p`, every word is shell-quoted, the `-W` target
  single-quoted (unquoted, `[%h]:%p` is a glob), and a line break is
  refused.
- Paths are quoted, and `ssh_args`' words and the scan's `-o` values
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
  `ssh_config`: a managed host's public half `public/<ref>.pub` in
  [the snapshot](#the-snapshot) (`HostKey.public`), and a play target's
  imported slot value from the store. A half that is a link or not a
  regular file, or that holds no key, is refused with exit 2: a strict
  host's key comes only from the commit the boundary checked. Each line is
  rebuilt from the key `cryptography` loads from it (`ssh.strict_lines`
  over `fundament_secrets.generators.ssh_public_key`), so the seed file
  carries the library's spelling of the key and no other text of the
  site; a line that loads no key is dropped, and so is a line whose words
  load as a key of another type than the line names (a certificate or
  `sk-` line, which `cryptography` reads as a plain key).
- **The carried file** `<state>/known_hosts`, copied into the run. It
  lives under the runner's state directory only, never in the site or
  the store, and a line in it counts only for its own alias: a model
  host's carried lines are the lines whose first field is exactly its
  alias, each once, in file order (`ssh._by_alias`); the runner writes
  plain aliases (`HashKnownHosts no`). Afterwards the model hosts' lines
  are merged back atomically (0600), on every exit path: the carried
  file's lines whose first field is a model host are dropped, the run's
  lines of those hosts are appended, and the result replaces the carried
  file; every other line stays as it was, a repeated one included. A first contact is compared
  with the snapshot's half, else with the public key the gate reported
  minting in this run, never with the worktree. It is never a source of
  truth.

  A marker (`@revoked`, `@cert-authority`), pattern or host-list line is
  the operator's: carried untouched and never counted as a host's key,
  so the runner never accepts or revokes through it, while ssh honours it
  for every alias it matches. A hashed line (`|1|` host field) names no
  alias the runner can read, since it computes no hash of its own; while
  the carried file holds one, a host without a half and with nothing
  carried by name gets `hashed-line-present` instead of `first-use`, as
  ssh may pin it through that line. The runner calls no `ssh-keygen`; the
  manual reset after a reinstall (below) does, so it needs `ssh-keygen`
  where the operator runs it, and it removes a host-list line naming the
  host as well.

| Host | Block | Accepted | Trust word |
|---|---|---|---|
| Play target with a slot value | strict, seed file only | its imported slot value | `slot` |
| Managed host with a public half | strict, seed file then carried file | its half, or the line carried for its alias | `half`, `carried-pre-delivery`, `unprobed`, or `refused` |
| Managed host without a half, a line carried | `accept-new`, carried file first | the carried line; a changed key is refused by the probe | `carried`, `unprobed`, or `refused` |
| Managed host without a half, nothing carried | `accept-new`, carried file first | the first key it presents | `first-use`, or `hashed-line-present` while the carried file holds a hashed line |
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
   the collection imports. Before loading anything it refuses a run
   `site_dir` that is not the runner's snapshot
   (`preflight.snapshot_refusal`: under `site/` of the run directory
   `ANSIBLE_CONFIG` names, its own real path, not writable by its
   owner). It loads the site and the projection from the snapshot, opens
   the store with the checkout's `public/` as public root, and refuses,
   naming host and rule:
   - a host outside the model, or a play host that is no run target;
   - more or fewer than one site directory among the play's hosts, or
     one other than the run's snapshot;
   - a product checkout the boundary's own check
     (`preflight.checkout_refusals`) now refuses: an edit after the
     runner's check, committed or not. The site checkout is not
     rechecked: the run reads the snapshot
     ([The product checkout](#the-product-checkout));
   - a host whose inventory `fundament_tier` differs from its tier in
     `fundament_run.tiers`;
   - a target or `hub_only` host the model's `unreachable_targets` names
     (decision 43), printing its finding's line
     ([../model/inventory.md#unreachable-hosts](../model/inventory.md#unreachable-hosts));
   - a target or `hub_only` host with an input a binding refuses
     (`refused_inputs`, decision 51), one line per input
     ([../model/inventory.md#refused-inputs](../model/inventory.md#refused-inputs));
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
   `slots: "{{ fundament_run.slots }}"` and
   `public_dir: "{{ fundament_run.checkout }}/public"`: the halves land in
   the checkout the operator commits, not in the snapshot. The slots are
   the run's, so a limited run creates values and writes public halves
   for its own hosts only, and
   a `stop` slot of a host outside the run does not stop it
   ([../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate)).
   One function, two calls, compared: the gate needs no model, and a set
   passed alone could be stale.

Then one play per tier, in the model's `TIERS` order, with
`hosts: "{{ fundament_run.tiers.<tier> }}"`, facts gathered and
`force_handlers`. The include loop runs over
`fundament_run.tier_roles[<tier>]` for the roles in the host's
`fundament_roles`, including each row's `run`
([Roles from the release](#roles-from-the-release)) with the `site_role_*`
variables a site role's row reads
([site_role.md](site_role.md)), tagged through `apply` with the row's tags, its
phase and its role name, the three things `--tags` may select
([The command](#the-command)). The host lists come from the runner, not from groups made at run
time: under the fixed `host_pattern_mismatch=error`, a play on a group
that never formed (no host of that tier in the run) fails the run, while
an empty list matches nothing. The pre-flight's tier check keeps
Ansible's view the deciding one.

A `hub_only` host runs phase 0 and its tier play but no role until roles
carry a hub marker; the hub refresh is those roles in their tiers, never a
separate play. The chassis play comes with the virt role.

### The OS gate

The first task of every tier play, `tags: always`, an assert over the play's facts
and the host's `fundament_os`
([../model/inventory.md#the-projection](../model/inventory.md#the-projection)):

- `distribution` is in `fundament_os.distributions`;
- `distribution_version` with a dot appended starts with `fundament_os.release`
  with a dot appended. The dot separates 12 from 120 and 24.04 from 24.10, and lets
  a point release 12.5 pass as 12. An unknown version (`NA`) fails.

It sits in the play, not a role: phase 0 gathers no facts, and a row would be
skipped by `--tags`. So a `hub_only` host passes it too. Facts keep choosing `apt`
or `dnf` inside a role: a role fed the model's word would take `apt` on a dnf host
and fail late and obscurely, and without the gate a row chosen for one OS and a
branch taken for another could disagree silently. The gate compares no variant
([../model/catalogue.md#operating-systems](../model/catalogue.md#operating-systems)).
What it holds a site's own entry to is the site's own `distributions`.

The message names the host, the model's key and release, the host's distribution
and version, and ends `correct os on the host`. Nothing but the model's `os` can
correct it, since no image derives the fact. The assert fails that host in its tier
play, whose roles do not run there; the other hosts go on and the run exits 1.

**Around a release upgrade** the gate refuses rather than warns, so the host cannot
converge between the upgrade and the model edit, in whichever order they come. That
holds up this host only; a warning would leave the silent disagreement the gate
exists to end. The upgrade itself is not a product action:

1. Have a definition for the new release, the product's or the site's
   ([../model/catalogue.md#what-a-site-adds](../model/catalogue.md#what-a-site-adds)),
   and, for a managed guest, an image of it
   ([../model/virt.md#virtyml](../model/virt.md#virtyml)): a guest whose `os` has no
   image is a load refusal, which stops every reader of the site.
2. Upgrade the host.
3. Change its `os`, commit, converge.

A point release needs none of this.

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
`limit` holds targets and hubs, one model host name per line; any other
name is refused before the file is written.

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
release with its profiles, a site role's name first where its row's `run`
failed; each problem of the [tree check](../model/site-roles.md#the-tree-check);
a failed merge-back), per contacted host the
key its connections accept (`host_trust`, [Host keys](#host-keys)), the probes
with their fingerprints and outcome (`probes`), first contacts with
fingerprints and match, host-key scans with the import to make, the
public files to commit, the log path, and the hosts trusted on first use
(`first_use`; a `hashed-line-present` host is not in it), and writes `report.json` and `report.txt` into the output
directory and the text to stderr. In the text, one line per contacted
host names the accepted key (`report.ACCEPTED`), one line per probed host says
what its probe saw (`probes[].line`, the refusal's wording for a refused
host), and the first-use list is the last line, where an operator reads
first. A
failure before the output directory exists goes to stderr only. The
gate's public key line stays in `report.json` and is left out of the
text. A refused site role stops the run with the line "N problem(s) with the
site's roles", naming both causes, and "nothing ran". The inner run of a site
role reaches the report only through the recap's `changed`
([site_role.md#traps](site_role.md#traps)); its "not evaluated" line in check
mode stays in the log.

`report.text` escapes control characters in each line, as `\xNN`, and writes the
line ends itself: site text (a value in a refusal) must not drive the operator's
terminal or forge a report line. A newline inside a message shows as `\x0a`, so a
multi-line error message is one line; `report.json` keeps it. Stated limits: a
bidirectional override (U+202E) is no control character here and stays in a line
as it stands; and the warnings path is ansible-core's. A module result's
`warnings`, which a site role can forge on its host after replacing the Python
there, reach the console through Ansible's own display, unescaped; the product
filters nothing there.

## What a site provides

- The site checkout as a clean clone on `main`, run from by the operator
  ([The second boundary](#the-second-boundary)).
- `site/automation-key` in the store and its public half in `public/`.
- Every play target's host key imported into its slot; every managed
  host's public half committed, which pins that host from the next run.
- Every product role its profiles name shipped in a collection of the release
  ([Roles from the release](#roles-from-the-release)); its own roles under
  `collections/`, and `ansible-core` reachable from each host that runs one
  ([../model/site-roles.md#what-a-site-provides](../model/site-roles.md#what-a-site-provides)).
- `os` on every managed host, and an image of that `os` for every managed guest
  ([../model/hosts.md#the-operating-system](../model/hosts.md#the-operating-system),
  [../model/virt.md#virtyml](../model/virt.md#virtyml)); around a release upgrade,
  [The OS gate](#the-os-gate).
- No git filter in its checkout's config, git LFS included: a site
  checkout with one is refused by the converge
  ([The second boundary](#the-second-boundary)).
- No index flag, submodule, `info/exclude` or `info/attributes` pattern,
  gitfile `.git`, replace ref or graft in its checkout; in the site
  directory and on the way to it no link, committed, ignored or in a dot
  directory (a `.venv` included), no ignored file a reader reads, and no `text`,
  `eol`, `crlf`, `ident`, `working-tree-encoding` or `filter` attribute
  on a site file ([The second boundary](#the-second-boundary)).
- No commit while a run checks; commit the gate's public halves after a
  run.
- On the controller: `ssh`, `ssh-agent`, `ssh-add`, `git`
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
- The gate on a real host: `distribution` and `distribution_version` as hosts
  report them (read from Ansible's source so far, the RHEL rebuilds included), a
  site family's version fact (a rolling release's is unread, and the gate may need
  the literal value it reports as the release), interpreter discovery on a managed
  FreeBSD host.
- A `fundament.linux` role calling a `fundament.core` lookup and action in a real
  play.
- A site role on a host
  ([site_role.md#what-the-operator-still-verifies](site_role.md#what-the-operator-still-verifies)).
- The secret lookup and the gate inside a real play: the host scope, the
  gate's halves landing in the checkout; `fundament.core.controller_files`
  inside a play (its role root comes from the task's role path, tested
  through the function only).
- Retention of `<output>/*`, the operator's call.
- An install of the `fundament-cli` wheel into a fresh environment; the
  tests extract it and import from there.
- On a controller without `ps` or `/proc`, a stale agent keeps running
  keyless until its lifetime.
