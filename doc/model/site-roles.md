# Site roles

*Explanation.*

What a site may put in a role of its own and what it may not. A site role
runs on the host it configures, through the product role
`fundament.linux.site_role` ([../linux.md#site_role](../linux.md#site_role)),
or for a play target on its carrier, against the target over ssh
([On a play target](#on-a-play-target)); the controller child never loads it
([../converge/index.md#roles-from-the-release](../converge/index.md#roles-from-the-release)).
Code: `fundament_model.site_roles` (the tree check, the shared directory),
`catalogue._site_rules` (the load rules), `rolespecs.read_roles` (the read
path), `loader.site_roles_root` (which directory a site's roles come from).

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
role catalogue is derived from the roles directory at load, since the run reads
only the checked commit and a generated file would be the same facts twice.

### Shared between the sites of one repository

Two sites of one repository that run the same roles name one directory in
`site.yml`:

```
site_roles: ../collections
```

A path relative to the site, the same layout under it as `collections/` has.
`loader.site_roles_root(site_dir)` resolves it, and
`site_roles.shared_root` refuses:

- an absolute path, or a component that is not plain
  (`site_roles.COMPONENT`) or `..`;
- a link anywhere on the way down from the site (the site's own path is its
  real one), and, as under `collections/`, a link anywhere under the
  directory;
- a directory outside the site's repository: the nearest directory, the site
  itself included, holding a `.git` entry (`site_roles.repository_of`; a
  plain directory or a worktree's file both count). A site in no repository
  has no shared roles;
- a directory that holds the site (`..`), or lies inside it (that is
  `collections/`), or is no directory;
- `site_roles` and `collections/` both: a site has one roles directory.

A site may not share by a link: the loader refuses every link under a site.
Otherwise nothing differs: the same catalogue derivation, tree check, surface
check, snapshot and staging, over the resolved directory. The converge checks
the shared directory as it checks the site (no ignored file a reader reads, no
link, no converting attribute; `boundary.checkout_refusal(..., shared=)`) and
its snapshot carries it beside the site
([../converge/index.md#the-snapshot](../converge/index.md#the-snapshot)).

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
([index.md#loading](index.md#loading)); a shared directory the same, by the
load and the converge's check.

## The tree check

`fundament_model.site_role_problems(site_dir, roles)` runs in the runner, over
the whole of the snapshot's roles directory (`site_roles_root`: `collections/`
or the shared one), whatever the limit and whichever role a profile names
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

The converge refuses what this check refuses, so a site runs it first, as part of
[`fundament check`](../converge/index.md#fundament-check):

```
fundament check [--roles-out .cache/roles.yml]
```

It resolves the site's roles directory as the load does (`collections/`, or
`site_roles`), runs the tree check, then the declaration and surface check,
and lists each problem as a `role:` finding (exit 1). `--roles-out` writes the
roles' catalogue when they pass; the file is not a site file: `.cache/` is a
path the site's git ignores, and no reader takes the result. The same pass is
`fundament-catalogue-roles --site --out <file> <site>`, the program the
product's own checks run over `collections/` (without `--site` the roots are
collection trees, which hold plugins).

Stated limits: the clock covers the tree check, not the surface pass after a
tree that passed, and without `--site` the program has no deadline, being for
the product's own tree. Problems go to stdout and stderr raw: the escaping of
[the report](../converge/index.md#the-report) does not apply.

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
  ([../linux.md#unattended_updates](../linux.md#unattended_updates)). On a dnf host nothing reads the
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

## On a play target

A play target (a host with `login`, outside the converge,
[../../model/README.md](../../model/README.md)) takes site rows the way a managed
host does: a site class the target carries names a profile with the rows, and the
same rows, `bind`, `bound` and `secrets` apply. A class that only the target carries
is the per-host form. Its rows run on its carrier (`reach: {via: <host>}`), a managed
host, from `fundament play linux.site_roles -e host=<target>`, never from a converge.

The load refuses (`profile_table._site_row_problems`, in `check_table`):

- a site row whose selection reaches a host that is neither managed nor a play
  target;
- a play target with site rows that names no carrier, a carrier that is not
  managed, or one that holds no segment in common with it (the hop
  `guests.reach_hop` derives, the same the controller's jump uses).

A play target's product rows (an appliance's) are its own playbooks', unchanged, and
never its carrier's: a target with product rows only is not carried, so its carrier gets
no carrier key, no finding and none of its slots, and the play runs only the target's site
rows (`profile_table.site_role_list`).
Phase and tier mean nothing for the converge here: `targets.tier_roles` reads managed
hosts only, and the projection leaves a play target's site rows out of its
`fundament_roles`, so `converge.yml`'s row loop never meets one, a `--limit` naming
the target included. The phase still orders the target's rows in the play, as on a
managed host. The carrier's own converge does not run them either: they are not its
rows.

**A target whose sudo sets `requiretty`.** `login: {user, become, requiretty: true}`
(`hosts/<target>.yml`, default `false`) makes the inner run not pipeline for that target: with
pipelining on, a sudo that needs a terminal fails. Ansible then allocates one for ssh. It costs
speed, since every task is several ssh round trips instead of one, and files: each task puts its
module and arguments into a temporary directory of the login user on the target (and, to let
`become` read them, a permission on it), removed by Ansible after the task. A role whose option
takes a secret hands it to its module in those arguments, so the secret rests in that directory
for the length of the task; set the option only where the target's sudo asks for it.

**The play.** `fundament play linux.site_roles -e host=<target>` writes
`fundament_play` (`play.site_role_plan`): the carrier, the target's address on the
segment both hold, its login user, `become` and `requiretty`, the carrier's key ref, and the site
rows with their snapshot directories; the target's params as for a converge
(`targets.write_site_params`). The play's hosts are the carrier; it includes
`fundament.linux.site_role` once per row with `site_role_target` set: the inner
`ansible-playbook` connects `-c ssh` to the target, with the stage's own
`ssh_config` ([../linux.md#site_role](../linux.md#site_role)). The tree check runs
first, as for a converge. The play runs no secret gate: the target's host-key slot
must hold its lines (an empty one is scanned through the carrier and refused, exit 3,
as for any play target), and a site role secret of the target holds a value already.

**The carrier key.** `host/<carrier>/carrier-key`, a `generate` ssh-key slot, derives
only for a managed host that a play target with site rows names as its carrier
(`profile_table.carried_targets`). The store writes its public half
`public/host/<carrier>/carrier-key.pub` on `fundament secret init
host/<carrier>/carrier-key`, or the carrier's converge gate does; the site commits
it. Without the file the load reports a finding and the play refuses, naming it.

**The one hand step.** Append the line of `public/host/<carrier>/carrier-key.pub` to
`~<user>/.ssh/authorized_keys` on the target, `<user>` being the target's
`login.user` (directory 0700, file 0600, owned by that user). The product never
writes to the target's account. After a rotation of the slot, replace the line.

**Trust, as built.**

- The carrier's root holds the target's credentials for the time of one row's run:
  the carrier key at `<stage>/key` (0600 root, in the 0700 root stage), the target's
  host-key lines at `<stage>/known_hosts`, and, where `login.become` is
  `sudo-password`, the target's become password in `<stage>/connection.yml` (0600),
  written by `fundament.core.site_params` over pipelining like a site role's secret,
  never on a command line or in the log. The stage goes at the end of the row; a
  killed run leaves it until the next run's first step.
- The carrier's scope (`secret_slots.host_slots`) holds the target's become password
  and its site roles' secret slots (`profile_table.carried_refs`), so the lookup
  renders them for the carrier. Its converge gates none of them
  (`secret_slots.run_slots`), and no site role of the carrier reaches them by slot
  key (`profile_table._secret_ref`). The carrier key itself is the carrier's own
  slot: a site role of the carrier could name it, being root there anyway.
- No agent. The inner ssh offers the one key (`IdentitiesOnly`, `IdentityAgent
  none`), `ForwardAgent no` on the hop, strict on the staged lines
  (`StrictHostKeyChecking yes`, `UpdateHostKeys no`). The controller's agent never
  reaches the carrier: the outer run's `ForwardAgent no` stays.
- No line a site wrote runs on the controller: the site role runs on the carrier,
  as a site role of the carrier would, and its tasks act on the target.

## Values from the model

A site role reads no model, so two rows of `meta/fundament.yml` hand it what its
site need not restate. Both are written by nothing else: no level sets them.

- **`bound: [<role>_<key>]`, with `bind: <binding>` or `bind: [<binding>, ...]`
  on its profile row.** The option takes `<key>` of one of those bindings, on
  each host of the row; only the keys it declares. `verify_realm`, say, with
  `bind: identity_client` declares `verify_realm_identity_client_realm`. A key
  no listed binding has, a key two of them return and a binding listed twice
  are load problems; an input a binding refuses for a host refuses that host,
  as for a product role. The binding's keys are the bindings' contract
  (`fundament_model.bindings`), so a product rename fails at load.
- **The entity-set bindings.** Five bindings exist for site roles alone, each
  over the query the product's own role of that job reads, so a site role and
  a product role never see two tables:

  | Binding | Keys | The query, and the product role on it |
  |---|---|---|
  | `site_names` | `names` (map FQDN -> `owner`, `segment`, `address`, `address6`, `suffix`), `retired_names` (list), `name_suffixes` (list) | `query.live_names`: the appliance's Unbound overrides and `unbound_resolver`'s names on a Linux host ([services.md#names](services.md#names)) |
  | `site_shares` | `shares` (map name -> `protocol`, `service`, `export`, `dataset`, `clients` prefixes, `owner`, `group`, `mode`, `sec`, `options` (the NFS exports words), `smb` (the SMB block)) | `bindings.share_rows`: `nfs_server`'s exports ([storage.md#shares](storage.md#shares)) |
  | `site_persons` | `persons` (map login -> `kind`, `uid`, `groups`, `keys`, `shell`, `home`), `accounts` (the service and shared accounts, same shape), `groups` (map group -> gid) | `people.local_users`: the local accounts; empty on a directory site ([people.md](people.md)) |
  | `site_publications` | `publications` (map canonical FQDN -> `proxy`, `service`, `names`, `aliases`, `path`, `upstreams`, `tls`, `auth`, `auth_groups`, `auth_allow` (the prefixes a `network` auth admits, segments and foreign rows, as the product's proxy allows them), `listen`, `hidden`, `default`, `port` (the publication's own, else the proxy's `https` endpoint's), `trusts_proxy`, `locations`, `rate_limit`, `root_redirect`) | `edge.publications` over every proxy service the host provides: what `nginx_reverse_proxy` renders ([edge.md#publications](edge.md#publications)) |
  | `site_zone_forwards` | `zone_forwards` (list of `zone`, `addresses`, `private`) | `dns_zone.forwards` on the host: what `unbound_stub_zones` renders; empty on a host that provides no resolver ([network.md#dynamic-zones](../network.md#dynamic-zones)) |

  A site resolver (a service of a type flagged `resolver`) binds `[site_names, site_zone_forwards]`, a site file server `[site_shares,
  site_persons]`, a site proxy `[site_publications]`; the role restates no
  name, share, person or route in `catalogue/profiles.yml`.
- **The name bindings.** Three more name what a site role takes in the key itself, one key per
  entity, so that the role's `bound` list is the statement of which entity it reads and the
  model's value reaches it on a managed host and on a play target alike (none reads a role the
  host runs):

  | Binding | Keys (a name's hyphens are written `_`) | Value |
  |---|---|---|
  | `site_services` | `service_<service>_address`, `service_<service>_address6` | the address at which this host reaches the service (`servers.service_reached`: a provider's address on a segment the host holds, else the first the flows admit), `""` for no IPv6 address; a service the host reaches at none is a finding on the host, as a binding's refusal is |
  | `site_segments` | `segment_<segment>_prefix`, `segment_<segment>_prefix6` | the segment's prefix, `""` where it has none |
  | `site_hosts` | `host_<host>__<segment>_address`, `host_<host>__<segment>_address6` | the host's first address on the segment (two underscores between the names), `""` for no IPv6 address |

  An option is `<role>_<key>`: the service `site-time` of a role `robot` is
  `bound: [robot_service_site_time_address]`. A name that is no service, segment or host of the
  site, or a host with no address on the segment, is `the binding has no such key`, a load
  problem naming the option. A change of the segment's prefix or of the service's host reaches
  the option at the next load; the class holds no copy of it.

- **`secrets: {<option>: <target>}`.** The option takes a secret, set by no
  level, one of three targets:
  - a slot key: the slot of that key in its host's scope
    (`secret_slots.host_slots`): a slot a class of the host or a service it
    provides declares, the host's own first. None, or several of which none
    is its own, is a load problem. The site declares the slot in
    `catalogue/classes.yml` as any class's; a binding's `Lookup` reaches a
    site role the same way;
  - `provider:<name>/<key>`: a provider's slot (`site/provider/<name>/<key>`),
    the token of a public-dns or the setup key of a mesh provider; a slot no
    provider derives is a load problem. No `shared_slots` pointer and no
    class slot for it;
  - `persons:<key>`: a map login -> value over the persons the row's
    `site_persons` binding lists (the row must bind it), each the person's
    slot of that key (`person/<login>/<key>`); a person without the slot is
    a load problem. The SMB passdb's `smb-password/<service>` is the one such
    slot today ([secrets.md#person-and-account-slots](secrets.md#person-and-account-slots)).

  What a site role declares this way joins its host's lookup scope by that
  declaration (`profile_table.site_role_refs`), a relation the model states,
  never a widening of the scope at large.

A secret stays out of the run directory, the snapshot and the inventory: the
projection carries only its ref under `fundament_params` (flat, or login -> ref),
the runner writes the same refs beside the params (`<role>.refs.json`), since the
gate has not run yet, and
`fundament.core.site_params`, product code in the child, resolves it after the gate and
writes the whole file over pipelining, every string `!unsafe`. On the host it lies
in the stage, 0600 under a root 0700 directory, for the time of the run; a killed
run leaves it until the next run's first step. A site role is root on its host
and the secret is the host's, so nothing here is a boundary but C2: no site-written
line runs on the controller. Mark a task `no_log` that would print one, a difference
included: the inner log is on the host, and a converge shows the inner run's
differences and `debug` messages, but for a role that takes a secret
([../linux.md#site_role](../linux.md#site_role)). A `blob` arrives as text and fails
if it is not UTF-8.

A rule for site roles: `no_log` does not keep the error text of a failed task out of the
host's log, the controller's terminal and `ansible.log`, so a task of a site role that handles
a secret must not be able to quote it in an error. Measured with an inner run under
ansible-core 2.19.11 below a 2.21.5 command task, not with the role on a host; upstream
2.12.0, 2.14.18 and 2.16.3 kept no such text. What that means for the controller's file:
[../converge/index.md#the-output](../converge/index.md#the-output).

## What a site provides

- Its roles under `collections/` per [Layout](#layout), or `site_roles:` in
  `site.yml` naming the directory the sites of its repository share
  ([Shared between the sites of one repository](#shared-between-the-sites-of-one-repository)),
  passing [The tree check](#the-tree-check); no `catalogue/roles.yml`.
- Rows in `catalogue/profiles.yml`, none naming `fundament.linux.site_role`;
  `bind:` with the product binding or the entity-set bindings a role's
  `bound` options come from.
- In `meta/fundament.yml`: `bound` as `<role>_<key>`; `secrets` as a slot key
  of the host's scope, `provider:<name>/<key>` or `persons:<key>`.
- A runner's registration token, a value minted outside the model and good
  for an hour, is a `record` slot of the class with gate `stop`, put right
  before the converge that registers; accepted, nothing in the product mints
  it. A `record` secret on a local account loads and
  reaches a role; no product role has consumed one on a host yet. `pubkeys_from_group` is
  resolved to the account's keys, which `local_accounts` writes into the account's key file.
- Task includes that stay inside `tasks/` and `handlers/`; YAML files within
  the reader's limits and the load's budget
  ([index.md#loading](index.md#loading)); text under `templates/` and `files/`
  within the `size` ceiling.
- For a play target with site rows: a site class on it naming their profile, its
  `reach` carrier, `public/host/<carrier>/carrier-key.pub` committed and its line in
  the target login's `authorized_keys` ([On a play target](#on-a-play-target)),
  Python on the target, and its host-key slot imported.
- `ansible-core` reachable from each such host's package sources: `universe`
  on Ubuntu, which `base_apt_components_ubuntu` includes by default. The host
  keeps the package after it drops its site roles: a stated limit, no cleanup
  without a consumer.
