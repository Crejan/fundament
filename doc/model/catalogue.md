# Catalogue and typed parameters

The catalogue is what a site's entities are typed by: service types,
host classes, hardware profiles. Field lists:
[model/README.md#catalogue](../../model/README.md#catalogue).

## Two layers

The product catalogue ships inside the package
(`fundament_model/catalogue/`, package data, read through
`importlib.resources`). It has to: the secret store's entry point
`fundament.secrets.site` receives only a site directory
([secrets.md](secrets.md)), so the catalogue cannot be a path a caller
passes. `model/` keeps the schema only.

A site's own rows live in `<site>/catalogue/` with the same layout, every
file optional; a site layer holds types, classes and hardware only, so any
other file there (a `slots.yml`) is refused by the layout check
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
[../identity/ca_trust.md](../identity/ca_trust.md)) and
`infopipe_readers: [login]` (the service's logins that read user
attributes over SSSD's InfoPipe;
[../identity/identity_client.md#what-the-binding-emits](../identity/identity_client.md#what-the-binding-emits))
on a type; `presence`, `encrypted`,
`realm` ([inventory.md#realm-members](inventory.md#realm-members)) and
`profiles` ([roles.md#the-profile-table](roles.md#the-profile-table)) on a
class. The `directory` block (the directory's user and group containers)
replaces revision 3's `directory: true` flag: the IdP's federation needs
the containers, and a flag beside them would be a second switch.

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
without a default is required. `map` joins the scalar types because some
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
