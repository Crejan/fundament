# Roles, the profile table and tiers

Which roles a host runs, in which order, with which parameter values, and
in which tier it converges and reboots. Schema:
[model/README.md#catalogue](../../model/README.md#catalogue) (`roles.yml`,
`cpus.yml`, hardware rows),
[model/README.md#the-profile-table](../../model/README.md#the-profile-table).
The table is `profile_table.py`; the role catalogue `rolespecs.py`; tiers
`operations.py`.

## A parameter is declared once, at its role

A role declares its options in `meta/argument_specs.yml` (the `main` entry
point), as every Ansible role does, and the options a host may set on its
own in `meta/fundament.yml` (`per_host`). There is no second declaration in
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
  into `dist/model`. The hatch build hook (`python/model/hatch_build.py`)
  refuses a wheel or sdist whose file is missing, does not parse or is not
  a mapping, and, where the repository's `collections/` is beside the
  package, one whose file differs from a regeneration from it. The
  comparison imports `fundament_model.rolespecs` from the build
  environment, so a comparing build runs without isolation, as
  `make wheels` does; an isolated build with `collections/` present is
  refused with that reason. A build from an sdist has no `collections/`
  and checks the parse only. Editable installs are exempt, so `uv sync`
  still bootstraps a fresh checkout.

The test session generates the fixture sites' `roles.yml` at start
(`tests/conftest.py`), so a bare `pytest` on a fresh checkout loads them.

Generating it
keeps `load_site(site_dir)` the one entry with one argument
([index.md#loading](index.md#loading)): the alternative, role specs passed
to the loader, would hand every caller (the store's view entry point among
them) a second path to find. Which Ansible types translate and which are
refused is the README's; a refused type stops the build, so a role whose
specs the model cannot check never reaches a site.

A site that ships roles of its own builds `<site>/catalogue/roles.yml` with
the same program, `fundament-catalogue-roles`; without it a site profile
could name none of the site's roles. A site role named like a product role
is refused, the layer rule of
[catalogue.md#two-layers](catalogue.md#two-layers). A site layer without
the file whose profile rows or class values name roles the product does
not ship is refused once, naming the command that builds it, before any
per-row check; a layer that sets values for product roles only needs no
file.

The resolved value of every option becomes a host variable under the
option's own name ([inventory.md#the-projection](inventory.md#the-projection)),
written after the connection and `fundament_*` variables. Two rules keep it
from overwriting anything, checked by the build and again at load for every
`roles.yml`, product or site:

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

Classes declare no parameters: revision 3's class `params` are withdrawn. A
class gives values, in the profile table; the declaration is the role's.

## Role names

A role name is a collection role name, `<namespace>.<collection>.<role>`:
exactly three segments, each a lowercase letter followed by lowercase
letters, digits or underscores (`profile_table.ROLE`). Checked at load
for every key of every `roles.yml` layer, every profile row's `role`,
every `after` entry, and every role directory `fundament-catalogue-roles`
reads; a name that fails is a load refusal naming it, never a silent
skip. No path, bare name, `..` or `-` passes, so nothing a row names can
reach `include_role` as a path.

A site role takes the site's own namespace: a site layer role in a
namespace of the product layer's roles is refused at load, since it would
pass for product content wherever the namespace decides. Whether a role
may run is the converge's: it resolves every role in the release's
collections and refuses one that is not there, so a site role converges
only once it ships in a collection of the release
([../converge/index.md#roles-from-the-release](../converge/index.md#roles-from-the-release)).
The model checks the shape only, since sites load for more than the
converge.

## The profile table

`catalogue/profiles.yml` exists in both layers. The product owns the phase
vocabulary and its order and ships the `base` profile; a site adds
profiles under new names and class values for any class, never a phase or a
product profile. A class names the profiles it runs (`profiles` in
`classes.yml`); a product class names only profiles that ship rows, so a
profile no unit has built yet is not a dangling name.

A row is a role in a phase, optionally gated by a predicate (`when`),
ordered after other roles with a reason (`after` with `why`, each requiring
the other), and fed by a binding function (`bind`). Every name a row uses
is checked at load: the role in `roles.yml` and its shape
([Role names](#role-names)), the phase, the predicate, the binding.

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

`after` is checked table-wide, not per host: every row of the earlier role
must sort ahead of every row of the later one. A per-host check would pass a
table that one future host's combination of profiles breaks; the table-wide
rule means no host's deduplication can.

### Predicates

A predicate is a model fact, never a probe of the host: `hardware_gpu`,
`hardware_module` and `hardware_psu_sensors` read the host's hardware row,
`backups` whether it runs backup entries, `diag` whether its blocks carry
diag verbs (`diag_nouns(site, host)`), `realm_member` whether it joins the
directory ([inventory.md#realm-members](inventory.md#realm-members)). The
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

A `bind` row names `bind_<name>(site, host)` in `fundament_model.bindings`:
the values a role takes from other model entities rather than from a
level below. A binding comes with the role that needs it; none ships yet.

## Parameter values

`params_for(site, host)` gives every option of every role in the host's
role list as `Param(value, level)`, the first level that sets it:

1. `host`: the host's `params`, options the role declares per host only;
2. `hardware`: the host's hardware row;
3. `cpu`: that row's CPU row;
4. `site-class`: the site layer's class values;
5. `product-class`: the product layer's class values;
6. `default`: the role's.

Values are keyed `<role>.<option>` on every level. The hardware levels sit
above the classes because a board's need (a driver, a console) is a fact a
class cannot know. A host value on an option not declared per host is
refused: a host is a deviation from its classes, never a second place to
configure a role (decision 36 C4).

At load every host is resolved once. Refused: two of a host's classes
giving different values at one level with nothing above to decide, a
required option no level sets, and a lookup-shaped value
([Lookup-shaped values](#lookup-shaped-values)). That check runs where
every level passes: on each host's resolved value, the role default and
a record's filled-in field defaults included (`profile_table.resolve`);
on each level's values after their record fields are filled
(`role_values`); and on every default of an option in a site layer's
`roles.yml`, record field defaults included (`params.spec_defaults`), at
catalogue merge, since a default lands as a host variable too.

### Lookup-shaped values

`params.lookup_shaped`: a string, or a string inside a list or mapping,
keys included, that

- names the secret plugin (`params.SECRET_PLUGIN`) anywhere;
- carries Ansible's `#jinja2:` override header anywhere: it changes the
  delimiters the lexer assumes;
- holds, as Jinja's own lexer tokenizes it, a name token `lookup`,
  `query` or `q` that is not an attribute (after `.`), whatever the
  call's position or argument: the argument can be concatenated or
  filtered into the plugin's name, so no spelling check of it refuses
  it;
- or cannot be tokenized by Jinja at all (fail closed).

The lexer, not a pattern over the delimiters, decides where a template
region ends, so a `}}` inside a string literal does not end one;
`fundament-model` requires Jinja2 for it (`python/model/pyproject.toml`).
Plain text and Jinja without those names reach the role as data.
Go-template text (alert text with `{{ $labels.x }}` or
`{{ with query "..." }}`) is refused as well, the first as
untokenizable; a role that takes such text needs its own opt-in
([../decisions/2026-10-28-converge-runner-fixes-2.md#open](../decisions/2026-10-28-converge-runner-fixes-2.md#open)).
`params.lookup_problem` is the one refusal message; person-profile
delivery parameters take the same check
([people.md#person-profiles](people.md#person-profiles)).

A secret is bound by the slot model, never by a param: a param lands as
a host variable under its option's name, and a lookup there would let
site data choose which secret a role input renders
([../converge/index.md#the-inventory-plugin](../converge/index.md#the-inventory-plugin)).

A value for a role the host does not run is
inert. `params_redundant(site)` reports values equal to the role default,
a report, not a refusal.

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

Tiers replace revision 3's consumption derivation (`operations.dependents`,
deleted): the services a host provides say what it is to the others, which
the derivation could only guess from flows and mounts. How reboots use the
tiers: [operations.md#maintenance](operations.md#maintenance).

## What a site provides

- Its own profiles and class values in `catalogue/profiles.yml`.
- Its CPU rows in `catalogue/cpus.yml` and role values that follow a board
  or a CPU on those rows.
- Host `params` only for options a role declares per host.
- Where it ships its own roles, `catalogue/roles.yml` built by
  `fundament-catalogue-roles`, regenerated with every change to a role's
  argument specs; options named with the role's prefix, never like a
  projected variable; role names in the site's own namespace, shipped in
  a release collection before a profile that names them can converge.
- Row tags that are names and not Ansible's special tags.

Not built: no `bind_*` function ships.
