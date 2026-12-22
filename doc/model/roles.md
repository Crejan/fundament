# Roles, the profile table and tiers

*Explanation.*

Which roles a host runs, in which order, with which parameter values, and
in which tier it converges and reboots. Schema:
[model/README.md#catalogue](../../model/README.md#catalogue) (`roles.yml`,
`cpus.yml`, hardware rows),
[model/README.md#the-profile-table](../../model/README.md#the-profile-table).
The table is `profile_table.py`; the role catalogue `rolespecs.py`; tiers
`operations.py`. What exists: [catalogue.md#what-exists-and-where-to-look](catalogue.md#what-exists-and-where-to-look).
Decisions: `parameter-declared-once-at-its-role`, `role-reads-only-its-inputs`,
`missing-required-option-is-a-host-finding`, `tiers-derive-from-provided-services`
(under `doc/adr/`).

## How a host gets its roles and their inputs

A **role** is an Ansible role of a collection; it declares its **options** in its
argument specs and reads only those and the host's facts. A host's classes, implied ones
included, name **profiles** ([catalogue.md#classes](catalogue.md#classes)). A profile is a
list of **rows** in `profiles.yml`; a row puts one role in a **phase**, optionally gated by
a **predicate** (`when`), a model fact about the host. The rows whose predicate holds,
sorted by phase and table position, each role once, are the host's role list. Each
option then gets its value: from the row's **binding** (`bind`), a function that reads the
model, for the options the role declares `bound`; for every other option from the first
**level** that sets it: host, hardware row, CPU row, site class, product class, the role's
default. A required option nothing sets is a refused input, a finding on the host
([findings.md#finding-refused-input](findings.md#finding-refused-input)). The services
the host provides place it in a **tier**, the order hosts converge in.

```mermaid
flowchart LR
  host[host] -->|classes, implied ones| cls[class]
  cls -->|profiles| prof[profile]
  prof -->|rows| row["row: role, phase, when, bind"]
  row -->|predicate holds| list[role list, by phase and table order]
  list --> role[role]
  row -->|binding reads the model| bound[bound options]
  lv["levels: host, hardware, cpu, site class, product class, default"] --> opts[other options]
  bound --> inputs[the role's inputs]
  opts --> inputs
  inputs --> role
```

## The profile table

`catalogue/profiles.yml` exists in both layers. The product owns the phase
vocabulary and its order and ships the `base` profile; a site adds
profiles under new names and class values for any class, never a phase or a
product profile. A class names the profiles it runs (`profiles` in
`classes.yml`, [Selection by OS family](#selection-by-os-family)); a class naming a profile no layer's
`profiles.yml` has is refused at load.

A profile is `{description, rows}`: the description says what the profile is for and is
required on a product profile; a site's profile may leave it out or be its rows alone.

A row is a role in a phase, optionally gated by a predicate (`when`),
ordered after other roles with a reason (`after` with `why`, each requiring
the other), fed by a binding function (`bind`), and optionally bound to OS
families (`os`). Every name a row uses is checked at load: the role in
`roles.yml` and its shape ([Role names](#role-names)), the phase, the
predicate, the binding, the families.

### Action rows

`action: true` makes a row an action's: its role is on no host's role list, so the converge never
runs it, while its binding and levels project the inputs as for any row. The role's playbook
includes it. `bmc_setup` is the first: a host's Redfish setup runs before the host has an OS.

A row's `tags` are names (`_check.NAME`), never a template, and never one
of Ansible's special tags (`profile_table.ANSIBLE_TAGS`), which change what
a run selects; either is refused at load by name. The converge tags each
role with its row tags, its phase and its name, and `--tags` selects by
those ([../converge/index.md#the-command](../converge/index.md#the-command)).

### The role list

`role_list(site, host)`:

1. The host's classes, implied included, give its profiles
   (`profiles(site, host)`, in table order).
2. Their rows whose predicate holds on the host.
3. Sorted by phase, then by table position: product rows in file order,
   then the site's.
4. Each role once, at its earliest row.

No row of any layer names a role of `entities.RUNNER_ROLES`, today
`fundament.linux.site_role`: the load refuses it. That role takes a controller
path the runner writes, and a row of its own would hand it an empty source
([../linux.md#site_role](../linux.md#site_role)).
A class value for it without a row reaches no host.

`after` is checked table-wide, not per host: every row of the earlier role
must sort ahead of every row of the later one. A per-host check would pass a
table that one future host's combination of profiles breaks; the table-wide
rule means no host's deduplication can.

### Predicates

A predicate is a model fact, never a probe of the host: `hardware_gpu`,
`hardware_module` and `hardware_psu_sensors` read the host's hardware row,
`backups` whether it runs backup entries or states a `snapshot_root`, `diag` whether its blocks carry
diag verbs (`diag_nouns(site, host)`), `realm_member` whether it joins the
directory ([inventory.md#realm-members](inventory.md#realm-members)), and:

- `cert_receiver`: a host whose certificate arrives by `push` or is
  signed by the site CA (`tls: internal-ca`), where a type it provides
  declares `certificate`.
- `realm_ca_consumer`: on a directory site, a host that is no realm
  member and provides a service whose type declares `realm_ca`
  ([catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule)):
  it talks TLS to the directory from outside the realm. Structural only;
  whether the CA file exists is the binding's to refuse
  ([../linux.md#ca_trust](../linux.md#ca_trust)).

- `cluster_member`, `qnetd_provider`, `guest_backup_jobs`, `mesh_peer`:
  a member of a `virt.yml` cluster; a provider of a `qnetd`
  service; the host that holds a `guest_backups` job; a provider of a
  `mesh-peer` service whose provider names a `driver`.
- `dns_zone_provider`, `zone_resolver`: a provider of a
  `dns-zone` service; a converged host, no appliance, that provides a
  `dns` service on a site with zones.
- `split_dns`: a converged cloud VM that reaches a Linux resolver of the
  site, its own or the one it is handed, is no Proxmox node (its resolver file lists the
  same servers first) and no image builder of a node estate ([../network.md#which-resolver-the-hosts-of-a-cloud-part-ask](../network.md#which-resolver-the-hosts-of-a-cloud-part-ask)).
- `network_homes`: a converged host whose classes mount a share at `/home`
  or below it (`home_mounts`) that another host serves; the homes there
  are not local disk ([../linux.md#user_scratch](../linux.md#user_scratch)).
- `site_ca`: the load is a site's, which has a CA; a part's has none
  ([part.md#no-ca](part.md#no-ca)).
- `encrypted_layout`: `install_layout(site, host)` is `encrypted`
  ([operations.md#install-layout](operations.md#install-layout)).
- `kernel_audit`: the host's kind is in `operations.INSTALLED_KINDS`, so
  it owns its kernel's audit subsystem; never a container or an
  appliance. By kind, not by class: a class flag would lie on a container
  of an audited class.
- `ssh_beyond_segment`: the host provides an ssh service
  (`query.ssh_service`) and `policy.flows_to(site, host)` holds an
  `allow` rule reaching that service's ssh port (by the service, or a
  segment or interface target whose protocol is tcp or any and whose
  ports cover it) from a source prefix inside no prefix of a segment the
  host has an attachment on, in the same family. Flows, not segment
  roles, because the flows say who reaches sshd. The controller's own
  reach flow counts as beyond, so most hosts hold it
  ([../linux.md#fail2ban](../linux.md#fail2ban)). The
vocabulary is `profile_table.PREDICATES`, the functions themselves; the
load check reads their names there, so a row the load admits is one
`role_list` can evaluate. A new predicate is a product change.

The hardware selection facts (`cpu`, `gpu`, `modules`, `bmc.sensors`) are
board facts on the hardware row; a CPU's values live on a `cpus.yml` row
the boards carrying that CPU share, because they follow the CPU, not the
board. A board's `memory` and `memory_reserve` are no selection fact and
no parameter level: the profile table never reads them, only the
hypervisor's memory budget does ([virt.md#queries](virt.md#queries)). Both
row kinds are site rows
([catalogue.md#hardware-profiles-are-site-rows](catalogue.md#hardware-profiles-are-site-rows)).

### Bindings

A row's `bind` names `bind_<name>(site, host)` in `fundament_model.bindings`,
one name or a list of names: the values a role takes from other model
entities rather than from a level below, under the role's own option
names. A binding is pure and raises `ModelError` on a site value it cannot
emit; it comes with the role that needs it. Every row of one role names
the same bind list or none, else the load refuses the table; a name listed
twice and a key two listed bindings return are refused too (one key, one
writer). A binding name may hold `_`. A product row names one binding; a
site role's row lists the entity-set bindings it reads
([site-roles.md#values-from-the-model](site-roles.md#values-from-the-model)).

A value is one of:

- a plain value, checked like a level's (`check_value` against the
  option's spec, so a bound `url` or `path` passes the same check as a
  site one, then `lookup_problem`);
- `Lookup(ref)`: a secret input, never a string. The ref must be in
  `host_slots(site, host)`
  ([secrets.md#the-slots-of-a-host](secrets.md#the-slots-of-a-host)),
  else the load refuses it naming host and ref;
- `Refusal(why)`: the binding will not render this input for this host.
  The site loads, the line is a finding
  ([findings.md#finding-refused-input](findings.md#finding-refused-input)), the
  projection writes no value, and the pre-flight refuses a run that targets
  the host or adds it as a hub. Never a load problem: one host's missing fact must not
  block every other reader of the site.

`profile_table.bound_values(site, host)` runs, for every role in the
host's role list, the bindings of its earliest row, merged, and returns
each value as `Param(value, "binding")`. It refuses a key set other than the role's
`bound` set, a value that fails its option, a `Lookup` outside the host's
slots, and any string at any depth, keys included, that holds a control
character: no bound value spans a line of a configuration file. A PEM
certificate is the one exception, as a full match: certificate blocks whose
lines are each a marker or base64 characters alone, each ended by a
newline. No line of it can carry a directive, a separator or template
syntax, and the roles that take one write it whole, as a file or an API
field. A binding
never reads another bound option, only resolved level values
(`profile_table.level_values`): an order among bindings would be a second
table. `profile_table.input_refusals(site, host)` lists the refusals, a
binding's and a required option's no level sets, as `<role>.<option>` -> why. The load runs `bound_values` for every host, so
a malformed site value a binding reads (a window, an upstream name) is a
load problem, and runs it again once the public halves are read, so a value
a binding takes from a half (a certificate) is checked the same way. A
bound input reaches the inventory whole or the load names its host, role
and option: `params_for` raises a problem rather than leave the option out.

The bindings, their outputs and sources: the docstrings in
`bindings.py`, and per role the pages under
[../linux.md](../linux.md) and
[../linux.md#identity_client](../linux.md#identity_client).

### Selection by OS family

A class's `profiles` is a list, for any OS, or a mapping of OS family to list.
`profiles(site, host)` takes the host's family's key, else its `like`'s
([catalogue.md#a-sites-own-operating-systems](catalogue.md#a-sites-own-operating-systems)). `managed` holds
the mapping, with a key for every product family that has a collection; a family
with neither a collection nor `like` has no key there and gets only what the
site's classes name. Refused at load: a host of any other family on a class whose
mapping lacks both keys; a mapping on a class that does not imply `managed`, which
could never apply; a managed host, not parked, that would run no role on such a
family, since a converge that does nothing reads as converged. A site does not
extend `managed`'s mapping, since it may not redefine a product class: it writes a
class of its own that implies `managed`.

A row's `os` lists the families it runs on. On any other family a row whose
predicate holds is **refused, not skipped** (`profile_table._os_problems`, in
`check_table`): a silently absent login path is the failure this exists to stop. A
row that should be skipped elsewhere belongs in another profile, which is what the
mapping is for. The family's name, its `like` or the role in its `also_runs` admits
a row. A row whose predicate does not hold needs no admission: a local site's bastion
on `rhel` loads, without the identity rows.

The family selects rows and nothing inside a role; the facts choose there
([../converge/index.md#the-os-gate](../converge/index.md#the-os-gate)).

## Parameter values

`params_for(site, host)` gives every option of every role in the host's
role list as `Param(value, level)`. A bound option has level `binding`
([Bindings](#bindings)) and nothing else sets it; every other option takes
the first level that sets it (`profile_table.LEVELS`):

1. `host`: the host's `params`, any option of a role the host runs;
2. `hardware`: the host's hardware row;
3. `cpu`: that row's CPU row;
4. `part-class`: in a part's load, the class values its file states
   ([part.md#what-follows-from-the-site](part.md#what-follows-from-the-site));
5. `site-class`: the site layer's class values;
6. `product-class`: the product layer's class values;
7. `derived`: the value the model derives for an option where none of the levels above states
   one (`domain.DERIVED_INPUTS`; the proxy's logout link from the captive portal,
   [names.md#one-domain](names.md#one-domain)); a stated value equal to it is a
   [redundant](findings.md#finding-redundant-value) finding;
8. `default`: the role's.

Values are keyed `<role>.<option>` on every level. The hardware levels sit
above the classes because a board's need (a driver, a console) is a fact a
class cannot know. A host may set any option of its roles (the
`per_host` list of `meta/fundament.yml` is gone): a host value is the
deviation from its classes and its board, and it outranks both. The kernel
command line merges its levels in another order, hardware lowest
([hosts.md#the-operating-system](hosts.md#the-operating-system)), since it
is a merge and not a choice.

At load every host is resolved once. Refused: two of a host's classes
giving different values at one level with nothing above to decide, and a
lookup-shaped value
([Lookup-shaped values](#lookup-shaped-values)). That check runs where
every level passes: on each host's resolved value, the role default and
a record's filled-in field defaults included (`profile_table.resolve`);
on each level's values after their record fields are filled
(`role_values`); and on every default of an option in a site layer's
`roles.yml`, record field defaults included (`params.spec_defaults`), at
catalogue merge, since a default lands as a host variable too. A required
option no level sets is no load problem but a `Refusal` at level `default`,
a finding like a binding's
([findings.md#finding-refused-input](findings.md#finding-refused-input)): the site
loads and the pre-flight refuses a run that targets that host. The same holds for
a service type's required param the model does not read, marked
`role_only` ([catalogue.md#typed-parameters](catalogue.md#typed-parameters)).

### Lookup-shaped values

`params.lookup_shaped` refuses at load a string, or one inside a list or mapping, keys included, that
names the secret plugin, carries a `#jinja2:` header, holds a `lookup`, `query` or `q` name token as
Jinja's own lexer reads it, or cannot be tokenized. Only a binding emits a secret lookup, and the
projection records it, so nothing else renders on the controller.

## Tiers

One vocabulary orders hosts for converge and, reversed, for reboots
(`entities.TIERS`). `tier_of(site, host)`:

1. `appliance` by kind;
2. `hypervisor` by a class with `guests` or guests placed on it;
3. else the earliest tier other than `client` among the services the host
   provides;
4. else `client`.

A service type carries its tier (`tier`); without it the type defaults by
what it is (the README lists the rule). The product marks a host's own
agents (ssh, the node exporter, the log source) `client` and the hubs
(metrics, logs, alerting, dashboards) `hub`. Without that marking every
managed host would land in `shared`, since every one provides the agents its
`managed` class implies; and because `client` ranks ahead of `hub` in
`TIERS`, the agents count only on a host that provides nothing else, or no
host could land in `hub`. A parked host has no tier.

The services a host provides say what it is to the others, which
the derivation could only guess from flows and mounts. How reboots use the
tiers: [operations.md#maintenance](operations.md#maintenance).

## A parameter is declared once, at its role

A role declares its options in `meta/argument_specs.yml` (the `main` entry
point), as every Ansible role does, and in `meta/fundament.yml` which of
them are URLs (`url`, with `signed`), which its binding alone sets
(`bound`) and which a secret of the host's class fills (`secrets`). There is no second declaration in
the model: `make catalogue/roles` translates the specs into the model's
declaration form
([catalogue.md#typed-parameters](catalogue.md#typed-parameters)) and
writes the package file `catalogue/roles.yml`:

```
make catalogue/roles
```

The file is generated and untracked, and it is for installs only:

- A package running from a source checkout (`catalogue.source_checkout()`:
  the package beside `collections/ansible_collections`) never reads the
  file. It generates the product's role catalogue in memory from
  `collections/` on every load, so an argument spec edited without
  `make catalogue/roles` is never loaded stale.
- An installed package reads only its file; without one the loader refuses,
  naming the wheel `make wheels` builds.
- `make wheels` depends on `catalogue/roles` and builds the model wheel
  into `dist/`. The hatch build hook (`python/model/hatch_build.py`)
  refuses a wheel or sdist whose file is missing, does not parse or is not
  a mapping, and, where the repository's `collections/` is beside the
  package, one whose file differs from a regeneration from it. The
  comparison imports `fundament_model.rolespecs` from the build
  environment, so a comparing build runs without isolation, as
  `make wheels` does; an isolated build with `collections/` present is
  refused with that reason. A build from an sdist has no `collections/`
  and checks the parse only. Editable installs are exempt, so `uv sync`
  still bootstraps a fresh checkout.

A source checkout needs no generated file for the tests: the package builds the product's role
catalogue in memory; `make test` builds `roles.yml` first for the installed-package paths.

Generating it
keeps `load_site(site_dir)` the one entry with one argument
([loading.md](loading.md), stage 1, settings and catalogue): the alternative, role specs passed
to the loader, would hand every caller (the store's view entry point among
them) a second path to find. Which Ansible types translate and which are
refused is the README's; a refused type stops the build, so a role whose
specs the model cannot check never reaches a site.

A site's own roles are read at load from `<site>/collections/` by
`rolespecs.read_roles`, the same form without the surface check; nothing is
generated, and a site's `catalogue/roles.yml` is refused by name
([site-roles.md#the-load](site-roles.md#the-load)). A site role named like a
product role is refused, the layer rule of
[catalogue.md#two-layers](catalogue.md#two-layers).

The resolved value of every option becomes a host variable under the
option's own name ([inventory.md#the-projection](inventory.md#the-projection)),
written after the connection and `fundament_*` variables. Two rules keep it
from overwriting anything, checked by the build and again at load for every
role, product or site:

- every option starts with `<role>_`, the role's short name (the last
  segment of its qualified name), so two roles never share an option;
- no option is an `ansible_*` or `fundament_*` name, an Ansible magic
  variable, or a name in `inventory.PROJECTED`, which would silently
  replace the connection or the product's variables.

`PROJECTED` is the one list of every variable the projection and its
plugin write, including the names outside the two prefixes (the guest id
the `pct` connection reads). It is a literal, not derived from the
projection code; a test holds every key the fixtures project, role options
aside, inside it, so a new projected variable without an entry fails.
`rolespecs.option_problem` is the one test the build program, the build
hook (which regenerates through it) and the load check share.

Classes declare no parameters. A
class gives values, in the profile table; the declaration is the role's.

### Path options

An option of Ansible type `path` is a model `path` (`rolespecs.SCALARS`,
`entities.PARAM_TYPES`), written as `{type: path}` into `roles.yml`. At
load `params.path_problem` admits only a canonical absolute path: `/`
followed by segments of letters, digits and `. _ + -`, no empty, `.` or
`..` segment, no trailing `/`. Why: a path option reaches argv and file
paths, where a word starting with `-` is an option and `..` or `//`
names another file or a second spelling of one. A role that passes a path
into argv may still assert the same on its own inputs for a direct
caller; the model does not rely on it.

### Integer options

The model admits an `int` option only as an integer, never a bool or a
string (`params._value`), so a value the runner projects is one. A
direct caller passes Ansible's own check, which takes `6_00`, a trailing
newline and non-ASCII digits as a string `| int` reads. A role that
writes an integer option into a file or a slice therefore guards it with
`(x | string) is match('^[0-9]+\Z')` (and its bound) and renders it
through `| int`, so the file gets the number the guard checked, never
the raw text. The roles that do: `fail2ban`, `auditd`, `boot`
(`boot_grub_timeout`), `unattended_updates` (the timeouts), `host_kit`
(`host_kit_keep_builds`).

### URL options

Ansible has no URL type, so an option that is a URL stays `type: str` in
`meta/argument_specs.yml` and is named under `url` in `meta/fundament.yml`.
The build refuses a `url` entry that is not a declared
`str` option, and a default that fails the check, and writes the option
as `{type: url}` into `roles.yml` (`entities.PARAM_TYPES`). At load
`params.url_problem` admits `""` (unset) or an https URL whose host is a
lowercase DNS name (`_check.DOTTED`), not `localhost` and not a legacy
IPv4 form (a name `inet_aton` reads although it is no dotted quad, or
whose last label is numeric or `0x`), or an IP literal that is no
loopback, unspecified, link-local, multicast or reserved address, an IPv4
address embedded in IPv6 (mapped, compatible, `64:ff9b::/96`, 6to4
`2002::/16`) judged as well, with a port in
1..65535 if any, no user info, no query, no fragment, and a path of
`/`-separated segments of unreserved characters with no `.` or `..`
segment and no trailing `/`. So a URL value carries no `%`, brace, quote
or control character, and with them no template language; a role does not
repeat the check. The value is checked as printable ASCII before
`urllib.parse.urlsplit` reads it, because `urlsplit` drops tabs and line
breaks without a word. A refusal names the reason.

`signed: [option]` in `meta/fundament.yml`, beside `url`, admits `http`
as well for that option (`ParamSpec.signed`, `url_problem(value,
signed)`); every other check stays. It is for a URL whose role verifies a
signature over what it fetches, so the transport adds nothing the
signature does not already prove: today `base_mirror_debian`, whose
sources carry `Signed-By`
([../linux.md#mirror-and-sources](../linux.md#mirror-and-sources)).
The build refuses a `signed` entry that `url` does not list, and the
loader a `signed` on any type but `url`. What keeps the signature check
on is the role surface's `apt-insecure` rule
([The role surface](#the-role-surface)) and the role's own guard; a URL
option without `signed` stays https only.

### Bound options

A site role also takes `secrets`, and its `bound` names `<role>_<binding's key>`:
[site-roles.md#values-from-the-model](site-roles.md#values-from-the-model).

`bound: [option]` in `meta/fundament.yml` names the options the role's
profile row's binding alone sets ([Bindings](#bindings)). Each is declared
in `meta/argument_specs.yml` like any other, `required: true` or with a
default, so a direct caller still meets Ansible's check. Rules, checked by
the build and at load:

- `bound` names declared options only: the binding is its one writer.
- No level sets a bound option ([Parameter values](#parameter-values)): a
  value for one on a host, a hardware or CPU row or a class of either
  layer is a load problem naming the role. Without the rule a class value
  and a binding could both set it, and the winner would be an accident of
  merge order.
- The binding returns exactly the role's `bound` set, no key more or
  fewer.

`roles.yml` carries the set as `bound` per role.

### Unstated options

A required option that only the site can state, and that a bare "required and no level sets it" does
not explain, gets the line its refusal adds: `unstated: {option: line}` in `meta/fundament.yml`.
The option is declared in `meta/argument_specs.yml` as `required: true`, without a default, and the
line is one line of text. The host's refused-input finding and the pre-flight's refusal then read
`<role>.<option> is required and no level sets it: <line>`. The first user is
`fundament.edge.zulip.zulip_enable_push_and_agree_to_terms`, whose line names the vendor's terms.
`roles.yml` carries the mapping as `unstated` per role.

## Role names

A role name is a collection role name, `<namespace>.<collection>.<role>`:
exactly three segments, each a lowercase letter followed by lowercase
letters, digits or underscores (`profile_table.ROLE`). Checked at load
for every role of every catalogue layer, every profile row's `role`,
every `after` entry, and every role directory `fundament-catalogue-roles`
reads; a name that fails is a load refusal naming it, never a silent
skip. No path, bare name, `..` or `-` passes, so nothing a row names can
reach `include_role` as a path.

A site role takes the site's own namespace
([site-roles.md#the-load](site-roles.md#the-load)). Whether a role may run is
the converge's: a product role must resolve in the release's collections, a
site role runs on its host and never loads in the child
([../converge/index.md#roles-from-the-release](../converge/index.md#roles-from-the-release)).
The model checks the shape only, since sites load for more than the
converge.

## The role surface

`fundament_model.rolesurface` is a lexical check over a role's own files and every collection
playbook, for what lets a site value reach a second template language, a shell, the controller or
another host's variables. `rolespecs.collect` runs `surface_problems` over every role it builds and
writes no `roles.yml` while a problem stands, so `make catalogue/roles` and `make check` fail. A
site's roles pass the same check with no exception, in the runner and in `fundament-catalogue-roles
--site`, not in the load, so the secret CLI still reads such a site; for them it is no boundary
([site-roles.md#the-tree-check](site-roles.md#the-tree-check)). Lexical means a name computed at run
time and handed to a construct no rule names is beyond it. The rules, each with its reason:
`rolesurface.RULES`:

- Python internals through Jinja: `.format`, the `format` filter, `%`, names starting `__`, `attr`,
  a call of a computed subscript;
- `lookup`/`query` not named by a plain literal, and `vars`;
- `delegate_to`, `local_action`, `delegate_facts`, connection keywords and any `ansible_*` set by
  role code;
- `hostvars` other than `hostvars[inventory_hostname]`, and a magic name assigned;
- `shell`, `raw`, `script`, `command` without a literal argv, an argv that starts a shell or an
  interpreter on an inline program (behind wrappers too), the `pipe` and `lines` lookups;
- an include whose path is templated or leaves the role; include_vars, vars_files, vars_from,
  vars_prompt and a public role include;
- a `validate:` that is templated; an `environment:` that is not a literal mapping or names a
  variable a loader or interpreter reads code from (`ENV_REFUSED`);
- module arguments or `vars:` given as a template, a templated key, `module_defaults`;
- a pattern ending in `$` (use `\\Z`); an option that turns apt's signature check off or apt text
  built by templating (`apt-insecure`), including a template written to a computed path.

An exception (`rolesurface.EXCEPTIONS`) names role, file, rule, task and a digest of the exempted
form, carries its reason, and is a problem once it matches nothing. A rule that blocks a mechanical
port is relaxed in the commit that hits it and named in the builder's report; the role is not
rewritten around it.

## What a site provides

- Its own profiles and class values in `catalogue/profiles.yml`. Every key and
  `after` entry naming a product role, there and on hardware, CPU and host
  `params`, by its current name: the host-side roles are `fundament.linux`'s, and
  a stale name is refused at load.
- Its CPU rows in `catalogue/cpus.yml` and role values that follow a board
  or a CPU on those rows.
- Host `params` for any option of a role the host runs that no binding writes.
- Where it ships its own roles, the tree of
  [site-roles.md#what-a-site-provides](site-roles.md#what-a-site-provides);
  options named with the role's prefix, never like a projected variable; role
  names in the site's own namespace.
- Row tags that are names and not Ansible's special tags.
- Site roles that pass [The role surface](#the-role-surface): no
  formatting, delegation, connection keyword, shell form, computed
  lookup, `vars` or other host's `hostvars`, no assigned magic name, no
  include outside the role.
- URL values that pass [URL options](#url-options), path values that
  pass [Path options](#path-options).
- No value at any level for an option a role declares `bound`.
- Site roles free of the `apt-insecure` switches and calls, `files/`
  included, apt text that templates values only, mapping arguments to
  every module, no `module_defaults`, and no `include_vars`,
  `vars_files`, `vars_from`, `vars_prompt` or public role include. A
  template written to a computed path is apt text: plain values only, or
  a literal destination.
