# Catalogue and typed parameters

*Explanation.*

The catalogue is what a site's entities are typed by: service types,
host classes, hardware profiles, operating systems. Field lists:
[model/README.md#catalogue](../../model/README.md#catalogue).

## Two layers

The product catalogue ships inside the package
(`fundament_model/catalogue/`, package data, read through
`importlib.resources`). It has to: the secret store's entry point
`fundament.secrets.site` receives only a site directory
([secrets.md](secrets.md)), so the catalogue cannot be a path a caller
passes. `model/` keeps the schema only.

A site's own rows live in `<site>/catalogue/` with the same layout, every
file optional; a site layer holds types, classes, hardware, its profile table, CPU rows
and operating systems only, so any other file there (a `slots.yml`) is refused by the layout check
([index.md#loading](index.md#loading)). `catalogue.extend` merges the product first and the site on
top:

- A site row named like a product row is refused. A site adds rows under
  its own names and never redefines a product type or class, so a product
  upgrade cannot be silently shadowed.
- A site class may imply product classes; the reverse cannot occur.
- The same holds for roles (the product's generated `roles.yml`, a site's read
  from its `collections/`, [site-roles.md](site-roles.md)) and the profile
  table (`profiles.yml`): a site adds roles and profiles under its own names,
  and gives values for any class ([roles.md](roles.md)). The merge sets
  `RoleSpec.site` from the layer.

`product_catalogue()` is the product alone; `load_catalogue(*site_dirs)`
always starts from it and merges the given site directories in order;
`load_site` does the same for its own site.

## Hardware profiles are site rows

The product ships the structure of a hardware profile (board facts,
interface naming, BMC, firmware, TPM, memory and its reserve, cores, consoles, the BIOS
keys a profile may require) and no profile. Customers run different
hardware; a board two sites share is copied between their repositories,
never hoisted into the product. The same split holds for every
catalogue-like table: guest images and Proxmox storages (`virt.yml`) and
providers (`site.yml`) are entity and fields in the product, rows in the
site. The fixture sites carry their own boards; the second carries other
vendors' rows under the same profile names, which proves no code reads a
row by vendor. How a host's BIOS policy meets its profile:
[hosts.md#hardware-profiles-and-bios-policy](hosts.md#hardware-profiles-and-bios-policy).

## Operating systems

`catalogue/os.yml` exists in both layers and answers one question: what may a
host and an image name as their OS? Fields:
[model/README.md#operating-systems](../../model/README.md#operating-systems).
`catalogue._os` parses a layer, `_merge` joins them and sets `site` on what the
site stated, `_validate_os` checks the merged table. An OS in neither table is
refused at load. What reads the fact: a host's `os`
([hosts.md#the-operating-system](hosts.md#the-operating-system)), an image's
([virt.md#virtyml](virt.md#virtyml)), the class and row selection
([roles.md#selection-by-os-family](roles.md#selection-by-os-family)), the gate
([../converge/index.md#the-os-gate](../converge/index.md#the-os-gate)).

Two tables. `definitions` holds an OS by the key a host writes: family, release,
optional variant. `families` holds the distributions a host of the family may
report and, in the product layer, the shipped collection that supports it.

A definition holds no medium. One OS has many (a template, a cloud image, one per
architecture, each with its own source and checksum), and a new build of an OS
moves no fact, so URL and checksum stay on `Image`, which references the key. A
host with no medium (a machine, an appliance, a cloud VM) states the same key.

`release` is a string, at the precision the distribution promises, and is what
the gate compares; a bare number is refused, since `22.10` would read as `22.1`.
`variant` has one reader today, the check that two keys do not state one family,
release and variant; the gate cannot see it, since facts do not tell a server from
a desktop, and no row selects by it.

### The product's table

What the product stands behind, not a closed list. The rows:
`python/model/src/fundament_model/catalogue/os.yml`. Product keys read
`<family>-<release>[-<variant>]`; a site's are free within `_check.OS_KEY`.

| Family | Collection | Status |
|---|---|---|
| `debian`, `ubuntu` | `fundament.linux` | supported; Ubuntu's rows are the `server` variant, another variant is a site's row |
| `rhel` | `fundament.linux` | **untested**: kept, and its rebuilds come through `distributions`, but its paths have not run on a host |
| `freebsd` | none | known, nothing shipped |

A family without a collection is a fact and no role. A host without `managed`
(a firewall appliance) may state it: checked against the table, no gate, no roles,
nothing confirms it against the host. A managed host on it runs only what the
site's classes name, and the gate runs. `like: freebsd` is refused: there are no
rows to behave like. A product role a site names there fails by name where it
fails, `host_kit`'s Linux guard first.

### What a site adds

The same file in `<site>/catalogue/`, as the fixture site's
(`tests/model/fixtures/sites/example/catalogue/os.yml`) shows:

```yaml
families:
  sundial: {like: ubuntu, distributions: [Sundial Linux]}
  duskos:
    like: rhel
    distributions: [DuskOS]
    also_runs: [fundament.linux.identity_client, fundament.linux.login_gate,
                fundament.linux.ticket_sync]
  nimbus: {distributions: [NimbusBSD]}
definitions:
  sundial-22: {family: sundial, release: "22"}
  duskos-41: {family: duskos, release: "41"}
  nimbus-7.6: {family: nimbus, release: "7.6"}
  ubuntu-26.04-server: {family: ubuntu, release: "26.04", variant: server}
```

| A site wants | It writes | What follows |
|---|---|---|
| A family that behaves like a product family | a family with `like` and `distributions` | it takes that family's class mappings and rows |
| A family unlike any | a family without `like` | it gets only what the site's classes name; a managed host on it that would run no role is refused |
| A release or variant of a product family | a definition naming the product's family | every row and mapping of the family applies unchanged |
| A product row whose `os` excludes the family | `also_runs: [<role>]` on the family | the row runs with its own `when`, `bind`, `after` and phase |

`like` names a product family with a collection: no chain, no site family. It
decides which rows and mappings apply and nothing at run time. A role never sees
it: `ansible_facts['os_family']` stays the host's truth for every table inside a
role, so a wrong `like` picks rows, never a branch.

`also_runs` lifts a row's `os` and nothing else, so it adds no role to a host. A
role it names must exist and have a row that excludes the family; a stale entry is
refused rather than kept.

Under a product family's name a site's `families` entry holds `also_runs` only;
`like` and `distributions` would redefine the product's statement, so a rebuild
the product does not list is its own family. A definition repeating a product
row's key, or its family, release and variant, is refused. So a product upgrade
that ships a site's release stops the load with one row to delete, and the hosts
rename if the keys differ.

**What the product promises for a site's entry:** loading it, the gate against the
site's `distributions`, and running what the site named. Nothing about whether a
role works there. The guards in `host_kit`, `base`, `unattended_updates`,
`disk_encryption` and `ca_trust` stay and fail by name; a role without one fails
on the missing table key with Ansible's own error. Nothing in a run marks such a
host; the file in the site's catalogue is the record.

**Load patterns.** A site's `distributions`, `release` and key reach
`fundament_os`, which the gate's message renders on the controller, so each carries
a pattern without brace, percent or hash, hence no Jinja whatever a later reader
does: `catalogue.OS_DISTRIBUTION`, `catalogue.OS_RELEASE`, `_check.OS_KEY`; family
and variant `_check.NAME`.

Refused at load, each by name, besides the above: a site's new family without
`distributions`; `collection` in a site's entry; a definition whose family is in
neither table; a value outside its pattern; a product family with a collection and
no key in `managed`'s mapping; one family or definition in two site layers, the
message naming the current layer and "another site layer".

## Blocks and the active rule

A type or class carries blocks; each block is the contract between the
entry that owns a mechanism and the consumer that renders it:

| Block | On | Consumed by |
|---|---|---|
| `params` | type | [Typed parameters](#typed-parameters) |
| `secrets` | type, class | [secrets.md](secrets.md) |
| `grants`, `command_accounts`, `accounts` | type, class | [people.md](people.md) |
| `deliveries` | type | [people.md#deliveries](people.md#deliveries) |
| `directory` | type | [people.md#the-backend-is-derived](people.md#the-backend-is-derived), [idp.md#queries](idp.md#queries) |
| `sso`, `publish_defaults` | type | [idp.md](idp.md) |
| `observability` | type, class | [operations.md#observability](operations.md#observability) |
| `restore` | type | [storage.md#backups](storage.md#backups) |

Flags and fields: `own_auth`, `trusts_proxy`, `persons`
([people.md#local-users](people.md#local-users)), `tier`
([roles.md#tiers](roles.md#tiers)), `realm_ca: {restart: [unit]}` (its
providers outside the realm trust the realm CA and restart these units
when the trust changes; unit names checked at load, since a site
catalogue may declare types, and each must be one of the type's own
`units`, since `ca_trust` restarts by name;
[../identity/ca_trust.md](../linux.md#ca_trust)) and
`certificate: {key, chain, reload}` (where a provider's server reads a
delivered certificate and the units reloaded when it changes, unit names
checked at load; `fundament.edge.cert_receive`,
[../edge.md#cert_receive](../edge.md#cert_receive)),
`infopipe_readers: [login]` (the service's logins that read user
attributes over SSSD's InfoPipe;
[../identity/identity_client.md#what-the-binding-emits](../linux.md#identity_client))
on a type; `presence`, `encrypted`,
`realm` ([inventory.md#realm-members](inventory.md#realm-members)) and
`profiles` ([roles.md#the-profile-table](roles.md#the-profile-table)) on a
class. The `directory` block (the directory's user and group containers): the IdP's federation needs
the containers.

A block is **active** while its type has a provider or its class a host,
implied classes counting (`active_types`, `active_classes`). Every
consumer reads active blocks only. A site therefore switches a mechanism on
by binding the service or assigning the class, never by a flag; a catalogue
entry nobody uses contributes no slot, grant, account, rule pack or unit.

## Typed parameters

One declaration form and one validator for every parameter of the model
(`params.py`, K2): name -> `{type, choices?, default?, fields?}`. Binding
returns every declared parameter with defaults filled in; an unknown name,
a wrong type or a value outside `choices` is refused, and a parameter
without a default is required. A service type's required parameter that the
model never reads, only the role it is handed to, is marked `role_only:
true`: a binding may leave it out, the site loads, and every host providing
the service carries a finding and is refused as a converge target
([inventory.md#refused-inputs](inventory.md#refused-inputs)). A value that
is stated is checked as any other. A parameter the model reads (a view, a
slot, a flow or a check derives from it) carries no marker and stays a load
refusal when left out. `map` joins the scalar types because some
parameters are tables (a proxy's redirects, a static site's sites);
`record` because some are structures with named fields (the IdP's WebAuthn
and session settings), each field declared in the same form and defaulted
on binding. `str` admits the empty string, as Ansible does. A `map` holds
strings, ints, floats, booleans, nulls, lists and mappings, at every depth and
in nested keys: YAML's sets, binaries, ordered maps and dates are no data a role
can be given, and a set hides its members from every value check. The type
vocabulary: [model/README.md#catalogue](../../model/README.md#catalogue).

Who declares, and where the values are:

| Declared by | Values |
|---|---|
| a service type | the service's `params` in `services.yml`, by bare name |
| a rule pack | `observability.yml` ([operations.md#observability](operations.md#observability)) |
| a delivery | person profiles and persons, under the delivery's name ([people.md#deliveries](people.md#deliveries)) |
| a role, in its argument specs | profile-table class values, hardware and CPU rows, hosts, keyed `<role>.<option>` ([roles.md](roles.md)) |

A class declares no parameter: a parameter is declared once, at the unit
that reads it, and a class only gives values
([roles.md#a-parameter-is-declared-once-at-its-role](roles.md#a-parameter-is-declared-once-at-its-role)).
