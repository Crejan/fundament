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
| `params` | type, class | [Typed parameters](#typed-parameters) |
| `secrets` | type, class | [secrets.md](secrets.md) |
| `grants`, `command_accounts` | type, class | [people.md](people.md) |
| `observability` | type, class | [operations.md#observability](operations.md#observability) |
| `restore` | type | [storage.md#backups](storage.md#backups) |

Flags: `directory`, `own_auth`, `trusts_proxy` on a type; `presence`,
`encrypted` on a class.

A block is **active** while its type has a provider or its class a host,
implied classes counting (`active_types`, `active_classes`). Every
consumer reads active blocks only. A site therefore switches a mechanism on
by binding the service or assigning the class, never by a flag; a catalogue
entry nobody uses contributes no slot, grant, account, rule pack or unit.

## Typed parameters

One mechanism for every parameter of the model (`params.py`): a type, a
class or a rule pack declares name -> `{type, choices?, default?}`; a
binding sets values under `params:`. Binding returns every declared
parameter with defaults filled in; an unknown name, a wrong type or a value
outside `choices` is refused, and a parameter without a default is
required. `map` joins the scalar types because some parameters are tables
(a proxy's redirects, a static site's sites). The type vocabulary:
[model/README.md#catalogue](../../model/README.md#catalogue).

Where bound:

- a service type's parameters by the service in `services.yml`;
- a rule pack's parameters in `observability.yml`
  ([operations.md#observability](operations.md#observability));
- a class's parameters by the profile table, which is not built: they are
  declared and checked but bound nowhere yet.
