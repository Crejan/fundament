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

The file is generated and untracked; it ships or the build fails:

- `make wheels` depends on `catalogue/roles` and builds the model wheel
  into `dist/model`; the hatch build hook (`python/model/hatch_build.py`)
  refuses a wheel or sdist without the file, so no git or sdist build can
  ship a model that cannot load. Editable installs are exempt, so `uv sync`
  still bootstraps a fresh checkout.
- A package running from a source checkout (`catalogue.source_checkout()`:
  the package beside `collections/ansible_collections`) that finds no file
  generates the product's role catalogue in memory from `collections/`.
- Anywhere else the loader refuses, naming the two ways out: install the
  wheel `make wheels` builds (or a release), or run `make catalogue/roles`
  in the checkout.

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
[catalogue.md#two-layers](catalogue.md#two-layers).

The resolved value of every option becomes a host variable under the
option's own name ([inventory.md#the-projection](inventory.md#the-projection)),
written after the connection and `fundament_*` variables. Two rules keep it
from overwriting anything, checked by the build and again at load for every
`roles.yml`, product or site:

- every option starts with `<role>_`, the role's short name (the last
  segment of its qualified name), so two roles never share an option;
- no option is an `ansible_*` or `fundament_*` name or an Ansible magic
  variable, which would silently replace the connection or the product's
  variables.

Classes declare no parameters: revision 3's class `params` are withdrawn. A
class gives values, in the profile table; the declaration is the role's.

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
is checked at load: the role in `roles.yml`, the phase, the predicate, the
binding.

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
giving different values at one level with nothing above to decide, and a
required option no level sets. A value for a role the host does not run is
inert. `params_redundant(site)` reports values equal to the role default,
a report, not a refusal.

## Tiers

One vocabulary orders hosts for converge and, reversed, for reboots
(`entities.TIERS`). `tier_of(site, host)`:

1. `appliance` by kind;
2. `hypervisor` by a class with `guests` or guests placed on it;
3. else the earliest tier among the services the host provides;
4. else `client`.

A service type carries its tier (`tier`); without it the type defaults by
what it is (the README lists the rule). The product marks a host's own
agents (ssh, the node exporter, the log source) `client` and the hubs
(metrics, logs, alerting, dashboards) `hub`. Without that marking every
managed host would land in `shared`, since every one provides the agents its
`managed` class implies. A parked host has no tier.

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
  argument specs.

Not built: no converge playbook reads `role_list` or `params_for` yet; no
`bind_*` function ships.
