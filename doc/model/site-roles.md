# Site roles

What a site may put in a role of its own and what it may not. A site role
runs on the host it configures, through the product role
`fundament.linux.site_role` ([../linux.md#site_role](../linux.md#site_role));
the controller child never loads it
([../converge/index.md#roles-from-the-release](../converge/index.md#roles-from-the-release)).
Code: `fundament_model.site_roles` (the tree check), `catalogue._site_rules`
(the load rules), `rolespecs.read_roles` (the read path).

## Layout

```
<site>/collections/ansible_collections/<namespace>/<collection>/roles/<role>/
```

The shape of the product's collections, read from the
[snapshot](../converge/index.md#the-snapshot) like all site data. `galaxy.yml`
is allowed and not required: nothing reads it. A role is named in
`catalogue/profiles.yml` by its row, as any role is
([roles.md#the-role-list](roles.md#the-role-list)); it keeps the phase and
table order of its row, and `after:` is the one way to order it.

A site holds no `catalogue/roles.yml`: one is refused by name, at load. The
role catalogue is derived from `collections/` at load, since the run reads
only the checked commit and a generated file would be the same facts twice.

## The load

`load_site` reads a site role's `meta/argument_specs.yml` and
`meta/fundament.yml` and nothing else of the tree, through
`rolespecs.read_roles`: data only, since the load also runs in the child's
inventory plugin, the process that holds the store. `catalogue._merge` sets
`RoleSpec.site` from the layer the role came from; the runner asks that field
and never guesses from a namespace. Both files go through the bounded reader
([index.md#loading](index.md#loading)). A file in a shape the declaration's
reader cannot take is a load problem naming the role's `meta/`, never a foreign
exception; a file that does not parse or passes a limit is one naming the file.

`catalogue._site_rules` refuses at load:

- a namespace of a product role or in `catalogue.RESERVED_NAMESPACES`
  (Ansible's own and what a release may ship), since the role would pass for
  product content wherever a namespace decides;
- a short name equal to a product role's;
- an option in a product role's prefix (`<product role short name>_`). Params
  land as host variables under their own name, so such an option would
  override an undeclared internal default of that role; the rule also keeps a
  site off `site_role_source`. A later product role that collides fails at
  load, naming both, and the site renames;
- a `secrets` entry on a product role: its slot reaches it through its binding.

The rest of a site role's declaration falls under the rules of every role:
[roles.md#a-parameter-is-declared-once-at-its-role](roles.md#a-parameter-is-declared-once-at-its-role),
[roles.md#role-names](roles.md#role-names). A row names a site role or a product
role, never the runner of site roles
([roles.md#the-role-list](roles.md#the-role-list)).

`loader._links` walks `collections/` too, and every file there counts for
`loader.layout_reads`, so a link or an ignored file under it is refused
([index.md#loading](index.md#loading)).

## The tree check

`fundament_model.site_role_problems(site_dir)` runs in the runner, over the
whole of the snapshot's `collections/`, whatever the limit and whichever role
a profile names
([../converge/index.md#roles-from-the-release](../converge/index.md#roles-from-the-release)).
It does not run at load: a stray `library/` must not stop the secret CLI or
the state report.

An allow-list on paths, read before any file is opened, so a new plugin type
or a case variant is refused unread:

| Path | Allowed |
|---|---|
| Collection top | `galaxy.yml`, `README.md`, `roles/` |
| Role top | `tasks/`, `handlers/`, `defaults/`, `vars/`, `templates/`, `files/`, `meta/`, `README.md` |
| `tasks/`, `handlers/`, `defaults/`, `vars/` | files ending `.yml`, `.yaml` or `.json`, subdirectories allowed |
| `templates/`, `files/` | any plain file, subdirectories allowed |
| `meta/` | exactly `main.yml`, `argument_specs.yml`, `fundament.yml`; `argument_specs.yml` required |
| Every path component | `site_roles.COMPONENT`: letters, digits, `.`, `_`, `-`, no leading dot, so no `{{` reaches a controller-side path |

Everything else is refused by path: `library/`, `module_utils/`, every
`*_plugins/`, collection `plugins/`, `playbooks/`, `meta/runtime.yml`,
`tests/`, a link. A file without a suffix under `tasks/` is refused although
Ansible would load it.

Then the content, in the files of `tasks/`, `handlers/`, `defaults/`, `vars/`
and `meta/`:

- a document the bounded reader refuses
  ([index.md#loading](index.md#loading));
- a key of `meta/main.yml` other than `galaxy_info`, `dependencies` and
  `allow_duplicates` among them;
- in `tasks/` and `handlers/`: `include_role`, `import_role` (an `action:`
  naming one too), a task-level `roles:` or `collections:`, through blocks;
- in `tasks/` and `handlers/`: a task include (its own key or `action:`) of an
  existing file that may resolve outside those two directories. Ansible also
  looks beside the role's own directories, so `files/x.yml` counts. Such a file
  would escape the rules above, which read these two only.

Then, when all of that passed,
[the role surface](roles.md#the-role-surface) with no exception table: no
`shell`, no `%`, no `pipe` lookup, no `ansible_*` set by a variable, and the
rest of that list.

None of this is the boundary. The boundary is that the child never loads the
role; a lexical check of site-written code never was one, and a role is root
on its host anyway. The check is kept because it costs one table, nothing
needs a plugin, and it still holds if a defect ever let the child load a site
role.

### The deadline

`site_roles.tree_problems` runs under one wall clock,
`site_roles.DEADLINE_SECONDS`. A real role takes milliseconds, no list of slow
inputs can be complete, and a site commit must not stall every converge. The
`find -exec` reading of an argv stays exponential, and the regexes run over text
up to the `size` ceiling ([roles.md#the-role-surface](roles.md#the-role-surface));
the clock holds both. Past it the check returns one problem, naming the file it
was in (or the walk of the tree, outside any file), and the converge refuses with
the others.

It is the main thread's `SIGALRM`, which interrupts a regex mid-scan, so the
function runs on the main thread and with no other alarm; the runner and
`fundament-catalogue-roles --site` do. `rolesurface.Deadline` is a
`BaseException`, so no handler on the way takes it for a failure of the file in
hand. The clock does not reach the load: there the reader's limits and the load's
budget hold alone ([index.md#loading](index.md#loading)).

## Check before merging

The converge refuses what this check refuses, so a site runs it first:

```
fundament-catalogue-roles --site --out .cache/roles.yml <site>/collections
```

`--site` adds the tree check to the program's surface check; without it the
program reads a product tree, which holds plugins. `--out` is required and the
file is not a site file: `.cache/` is a path the site's git ignores, and no
reader takes the result.

Stated limits: without `--site` the program has no deadline, being for the
product's own tree, and with it the clock covers the tree check, not the
program's own surface pass after a tree that passed. Its problems go to stderr
raw: the escaping of [the report](../converge/index.md#the-report) does not apply.

## What a site role is

- **Root on its host, a jump host included.** It reaches that host's files,
  processes, facts and network, and its own params. It can read what a jump
  host holds and sits in front of first-use targets behind it
  ([../converge/index.md#host-keys](../converge/index.md#host-keys)). A site
  that minds gives its jump hosts no site class.
- **Out of reach:** the store, the run directory, the agent, the snapshot, the
  model and any other host's variables.
- **`ansible.builtin` only.** The inner run's collection path never exists, so
  a role naming another collection's module fails on the host with Ansible's
  own error. No load check, since no boundary depends on it. A sysctl is a
  `copy` of a drop-in and `command: {argv: [sysctl, --system]}`. Written for
  the host's `ansible-core`, not the controller's: the version is whatever its
  package sources carry, across the 2.19 templating change.
- **No lookup.** A lookup-shaped value stays refused
  ([roles.md#lookup-shaped-values](roles.md#lookup-shaped-values)); a secret
  arrives by [its class](#values-from-the-model).
- **Not on an appliance.** A `firewall` host runs no site role: it is not
  `managed`, and FreeBSD on OPNsense has no path for `ansible-core`. The
  controller configures it through the product's appliance roles, and a site's
  appliance specifics are data
  ([../network.md#the-appliance](../network.md#the-appliance)).
- **No dependency.** One role, one stage. Shared code between two site roles
  is copied, or the roles are merged.
- **No reboot.** `reboot` refuses a local connection. The role writes the
  distribution's flag (`fundament_host.updates.collect.REBOOT_FLAG`), which
  `fundament_reboot_required` reports on an apt host
  ([../host/programs.md](../linux.md#ticket_sync)). On a dnf host nothing reads the
  flag a site role writes.
  Nothing checks for the module; it fails on the host.
- **Every mode stated.** The snapshot keeps no mode and the stage holds 0600
  files, so a `copy` or `template` that states none gets no intended mode.
  Nothing checks this.
- **Values through params.** One top-level variable per option, on a param
  level like any role's ([roles.md#parameter-values](roles.md#parameter-values)),
  strings never rendered
  ([../linux.md#site_role](../linux.md#site_role)). Beyond
  that: the host's own facts, `ansible_facts[...]` included.

## Values from the model

A site role reads no model, so two rows of `meta/fundament.yml` hand it what its
site need not restate. Both are written by nothing else: no level sets them.

- **`bound: [<role>_<key>]`, with `bind: <binding>` on its profile row.** The
  option takes `<key>` of that product binding, on each host of the row; only the
  keys it declares. `verify_realm`, say, with `bind: identity_client` declares
  `verify_realm_identity_client_realm`. A key the binding lacks is a load
  problem; an input the binding refuses for a host refuses that host, as for a
  product role. The binding's keys are the bindings' contract
  (`fundament_model.bindings`), so a product rename fails at load.
- **`secrets: {<option>: <slot key>}`.** The option takes the slot of that key
  in its host's scope (`secret_slots.host_slots`): a slot a class of the host or
  a service it provides declares, the host's own first. None, or several of
  which none is its own, is a load problem. The site declares the slot in
  `catalogue/classes.yml` as any class's; a binding's `Lookup` reaches a site role
  the same way.

A secret stays out of the run directory and the snapshot: the runner writes its
ref beside the params (`<role>.refs.json`), since the gate has not run yet, and
`fundament.core.site_params`, product code in the child, resolves it after the gate and
writes the whole file over pipelining, every string `!unsafe`. On the host it lies
in the stage, 0600 under a root 0700 directory, for the time of the run; a killed
run leaves it until the next run's first step. A site role is root on its host
and the secret is the host's, so nothing here is a boundary but C2: no site-written
line runs on the controller. Mark a task `no_log` that would print one: the inner
log is on the host. A `blob` arrives as text and fails if it is not UTF-8.

## What a site provides

- Its roles under `collections/` per [Layout](#layout), passing
  [The tree check](#the-tree-check); no `catalogue/roles.yml`.
- Rows in `catalogue/profiles.yml`, none naming `fundament.linux.site_role`.
- Task includes that stay inside `tasks/` and `handlers/`; YAML files within
  the reader's limits and the load's budget
  ([index.md#loading](index.md#loading)); text under `templates/` and `files/`
  within the `size` ceiling.
- `ansible-core` reachable from each such host's package sources: `universe`
  on Ubuntu, which `base_apt_components_ubuntu` includes by default. The host
  keeps the package after it drops its site roles: a stated limit, no cleanup
  without a consumer.
