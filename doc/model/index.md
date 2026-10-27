# The site model

One model per site and the query layer over it, the package
`fundament-model` (`python/model`, import name `fundament_model`). A module
never stores a site fact; it asks a query. The rule is
`.claude/rules/model-first.md`; the schema, every file and field with its
default, is [model/README.md](../../model/README.md). These pages are the
mechanism: what the loader checks in which order, what each query derives
from which entities, which assumption is load-bearing. Decisions:
[../decisions/2026-10-27-model-revision-3.md](../decisions/2026-10-27-model-revision-3.md),
revised by
[../decisions/2026-10-27-model-revision-3-fixes.md](../decisions/2026-10-27-model-revision-3-fixes.md)
and
[../decisions/2026-10-27-model-revision-3-fixes-2.md](../decisions/2026-10-27-model-revision-3-fixes-2.md).

| Theme | Page |
|---|---|
| product and site catalogue, typed parameters, the active rule | [catalogue.md](catalogue.md) |
| interfaces, host network attributes, hardware profiles | [hosts.md](hosts.md) |
| service types and bindings, names, DHCP | [services.md](services.md) |
| flows, egress, masquerade, derived flows, Aerleon | [policy.md](policy.md) |
| guests, `virt.yml`, mount rows, clusters, connection | [virt.md](virt.md) |
| pools, datasets, snapshots, volumes, shares, `backups.yml` | [storage.md](storage.md) |
| persons, the derived backend, grants, accounts, command accounts | [people.md](people.md) |
| presence, install layout, maintenance, observability, jobs | [operations.md](operations.md) |
| publications, TLS delivery, edge providers, public records | [edge.md](edge.md) |
| the secret store's site view: slots, refs, pointers | [secrets.md](secrets.md) |

## Loading

`load_site(site_dir, *, product=None)` is the one entry; a site that loads
is a site every query can answer. In order:

1. The catalogue: the product's from the package, the site's
   `catalogue/` merged on top ([catalogue.md](catalogue.md)). `product`
   replaces the package's for tests only.
2. `site.yml`, then the layout check: the site layout is closed, so a
   misspelt path is refused by name, never ignored. `loader.LAYOUT` lists
   every directory the loader reads (the top level, `hosts/`,
   `attachments/`, `catalogue/`, `catalogue/hardware/`) with the files
   and subdirectories each names; the top level's files are
   `loader.SITE_FILES`, the catalogue's `catalogue.CATALOGUE_FILES`, and
   the others hold one file per entity. In each, a YAML suffix other than
   `.yml` in any case, a `.yml` a fixed directory does not name, and a
   directory the layout does not name (nested ones included) are
   refused. Dot files (editor swap files, a desktop's metadata) are
   skipped, being no typo of a model file, and a file without a YAML
   suffix (a README) is left alone. The top level also names the secret
   store's `public/` (`fundament_secrets.store.PUBLIC_DIR`, imported, one
   home), the one directory the product writes into a site directory: the
   public halves `init` writes
   ([../secret-store/index.md#public-halves](../secret-store/index.md#public-halves)).
   The loader never descends into it, so nothing under it is read or
   checked.
3. Every file is parsed into entities, each by its own `load_*` module.
   Parsing refuses shapes and vocabulary; it resolves nothing.
4. Addresses and names resolve, then the network, guest, mount, service,
   DHCP and policy checks run against them.
5. Staged checks, each only when everything before it passed: identity
   (derived flows read services and groups validated above), edge, rules
   and operations, then the secret slot derivation
   ([secrets.md](secrets.md)). A later stage on a broken earlier one would
   report consequences instead of causes.
6. Storage checks.

Every problem is collected and raised together as one `ModelError`, each
line naming its file and entity. `load_site_info(site_dir)` reads and
validates `site.yml` alone, for a reader that needs the site's settings and
not its model.

Queries take `(site, ...)` and are pure functions of the loaded `Site`.
An unknown name raises `ModelError` through the public accessors
`query.require_host`, `require_segment` and `require_service`; no module
imports another's private name.
Derived values are never stored back and never exported as declared
([model/README.md#declared-and-derived](../../model/README.md#declared-and-derived)).
A query states the model whole; where a renderer needs less, it has its
own query (`all_flows` for what reaches what, `rendered_flows` for the
firewall rules, [policy.md#duplicates-and-coverage](policy.md#duplicates-and-coverage)).

## What a site provides

A site repository is one directory per site
([model/README.md#a-site-directory-sitessite](../../model/README.md#a-site-directory-sitessite)).
Only `site.yml` and `segments.yml` are required; every other file is read
when present.

| File | Holds | Mechanism |
|---|---|---|
| `site.yml` | name, base domain, realm, locale, contact, mirrors, providers, secrets binding, `shared_slots`, `controller` | [edge.md#providers](edge.md#providers), [secrets.md](secrets.md), [../secret-store/index.md](../secret-store/index.md), [policy.md#the-controller](policy.md#the-controller) |
| `catalogue/` | the site's own types and classes, every hardware profile it uses | [catalogue.md](catalogue.md) |
| `segments.yml`, `attachments/` | the address plan, egress and NAT per segment | [hosts.md](hosts.md), [policy.md](policy.md) |
| `hosts/` | one file per host: interfaces, routes, placement, BIOS policy | [hosts.md](hosts.md), [virt.md](virt.md) |
| `services.yml` | bindings with params, forwards, publications, TLS | [services.md](services.md), [edge.md](edge.md) |
| `policy.yml` | source groups (with `admin-sources`), declared flows, command callers | [policy.md](policy.md) |
| `identity.yml`, `persons.yml` | realm, groups, access, grants, accounts; persons | [people.md](people.md) |
| `storage.yml`, `backups.yml` | pools, datasets, snapshots, volumes, shares; backups | [storage.md](storage.md) |
| `virt.yml` | Proxmox storages, guest images, clusters, cloud templates | [virt.md](virt.md) |
| `jobs.yml`, `maintenance.yml`, `observability.yml` | jobs, update policy, alert routing and pack parameters | [operations.md](operations.md) |
| `dns-records.yml` | declared and withdrawn public records | [edge.md#public-records](edge.md#public-records) |

## What revision 3 leaves open

- The profile table: class parameters are declared in the catalogue but
  bound by the profile table, which is not built
  ([catalogue.md#typed-parameters](catalogue.md#typed-parameters)).
- The inventory plugin and the projection of model attributes into groups.
- Per-class guest images (an image is named per guest only).
- The NT-hash scheme: a local person's SMB hash derives from the stored
  password at converge
  ([secrets.md#person-and-account-slots](secrets.md#person-and-account-slots)),
  but no converge computes it yet.
- Rotation archives against the orphan check: a rotated value kept beside
  its successor is an orphan to `fundament secret check`.
- The Aerleon terms for `internet` (`destination-exclude`), interface
  targets (`source-interface`) and narrowed ICMP types are exported but were
  never rendered with `aclgen` ([policy.md#aerleon](policy.md#aerleon)).
- No renderer consumes any revision 3 attribute yet; every query is proven
  by the unit tests under `tests/model/` only.
