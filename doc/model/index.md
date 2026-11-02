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
[../decisions/2026-10-27-model-revision-3-fixes.md](../decisions/2026-10-27-model-revision-3-fixes.md),
[../decisions/2026-10-27-model-revision-3-fixes-2.md](../decisions/2026-10-27-model-revision-3-fixes-2.md)
and
[../decisions/2026-10-27-model-revision-4.md](../decisions/2026-10-27-model-revision-4.md);
the OS fact:
[../decisions/2026-11-02-os-fact.md](../decisions/2026-11-02-os-fact.md).

| Theme | Page |
|---|---|
| product and site catalogue, the OS table, typed parameters, the active rule | [catalogue.md](catalogue.md) |
| role parameters, the profile table, role lists, parameter values, tiers | [roles.md](roles.md) |
| a site's own roles: layout, load rules, the tree check, what a site role is | [site-roles.md](site-roles.md) |
| interfaces, host network attributes, hardware profiles, a host's OS | [hosts.md](hosts.md) |
| play targets, parked hosts, host keys, hubs, the inventory projection | [inventory.md](inventory.md) |
| service types and bindings, names, DHCP | [services.md](services.md) |
| flows, egress, masquerade, derived flows, Aerleon | [policy.md](policy.md) |
| guests, `virt.yml`, mount rows, clusters, connection | [virt.md](virt.md) |
| cloud providers, cloud VMs, the template registry, booking estates, the node tunnel | [cloud.md](cloud.md) |
| pools, datasets, snapshots, volumes, shares, `backups.yml` | [storage.md](storage.md) |
| persons, person profiles, deliveries, the derived backend, grants, accounts, local users | [people.md](people.md) |
| the `idp` type, `sso` blocks, relying parties, derived clients | [idp.md](idp.md) |
| presence, install layout, maintenance, observability, jobs | [operations.md](operations.md) |
| publications, TLS delivery, edge providers, public records | [edge.md](edge.md) |
| the secret store's site view: slots, refs, pointers | [secrets.md](secrets.md) |

## Loading

`load_site(site_dir, *, product=None)` is the one entry; a site that loads
is a site every query can answer. In order:

0. Links: any link among the layout's directories (`loader.LAYOUT`) and
   their entries, and anywhere under `collections/`, is refused, each by
   path, before anything is read. A
   committed link passes a clean-tree check, git tracking only its text,
   and would let a reader read a file no commit holds; a site holds no
   links. `load_site_info` refuses them the same way.
1. The catalogue: the product's from the package, the site's
   `catalogue/` merged on top ([catalogue.md](catalogue.md)). `product`
   replaces the package's for tests only.
2. `site.yml`, then the layout check: the site layout is closed, so a
   misspelt path is refused by name, never ignored. `loader.LAYOUT` lists
   every directory the loader reads (the top level, `hosts/`,
   `attachments/`, `catalogue/`, `catalogue/hardware/`) with the files
   and subdirectories each names; the top level's files are
   `loader.SITE_FILES`, the catalogue's `catalogue.CATALOGUE_FILES`, and
   the others hold one file per entity (revision 4's `cloud.yml` and
   `people.yml` at the top, `profiles.yml` and `cpus.yml` in
   `catalogue/`, among them; a site's `catalogue/roles.yml` is refused by
   name, [site-roles.md](site-roles.md)). In each, a YAML suffix other than
   `.yml` in any case, a `.yml` a fixed directory does not name, and a
   directory the layout does not name (nested ones included) are
   refused. Dot files (editor swap files, a desktop's metadata) are
   skipped, being no typo of a model file, and a file without a YAML
   suffix (a README) is left alone. The top level also names the secret
   store's `public/` (`fundament_secrets.store.PUBLIC_DIR`, imported, one
   home), the one directory the product writes into a site directory: the
   public halves `init` writes
   ([../secret-store/index.md#public-halves](../secret-store/index.md#public-halves)).
   The loader reads one file there, the automation key's public half
   ([step 7](#the-automation-keys-public-half)); nothing else under it is
   read or checked. It also names `collections/`, which has its own check, run
   by the converge and not here
   ([site-roles.md#the-tree-check](site-roles.md#the-tree-check)).
   `loader.layout_reads(rel)` names the files some reader of
   the site reads (a named model file, a `*.yml` of a table or hardware
   directory, a public half, any file under `collections/`), for the
   converge's check of ignored files
   ([../converge/index.md#the-second-boundary](../converge/index.md#the-second-boundary)).
3. Every file is parsed into entities, each by its own `load_*` module.
   Parsing refuses shapes and vocabulary; it resolves nothing. Every
   pattern check matches the whole value
   ([Whole-name patterns](#whole-name-patterns)). `yamlio.load_bounded` is the
   one reader of a site's YAML: the load (`read_yaml`), the tree check, the
   surface check and `fundament-catalogue-roles`, with and without `--site`. It
   refuses, naming the file:
   - before anything is parsed, a file past its ceiling (`yamlio.MAX_BYTES`, for
     a role's two declaration files `yamlio.MAX_META_BYTES`: they are read at
     every load whether a row names the role or not);
   - before anything is parsed, within one `load_site`, the file that takes the
     load past `yamlio.MAX_LOAD_BYTES` (`yamlio.load_budget`). It counts the
     files under the site directory only, and each load apart: the runner's and
     the child's;
   - a composed document past `yamlio.MAX_NODES` nodes or `yamlio.MAX_CHARS`
     scalar characters, an alias counted at every use;
   - a document nested past `yamlio.MAX_DEPTH`, naming the first keys down to the
     deepest level, since every later walker recurses (`yaml.dump` of a site
     role's params among them);
   - a mapping key holding a newline or a NUL, since a key lands in problems and
     report lines as it stands.

   The load also runs in the child's inventory plugin, the process that holds
   the store, so no commit may stop it for long. A test holds every other parser
   in `python/` and `collections/` to a short list, by `ast`: the build hook, the
   secret CLI's operator input and a plugin's own documentation, none of them a
   site file. Stated limits: the test reads import forms and `yaml.<name>`
   attributes, so `importlib`, `__import__`, `sys.modules`, `getattr`,
   ansible-core's own readers and `tools/` are beyond it, and nothing uses them
   for this today; `load_bounded` opens what it is given, so a FIFO at a file's
   path blocks a load of the operator's own working tree. A converge reads the
   snapshot, and git holds no FIFO.
4. Addresses and names resolve, then the network, guest, mount, cloud,
   service, DHCP and policy checks run against them.
5. Staged checks, each only when everything before it passed: identity
   and people (derived flows read services and groups validated above),
   edge and the IdP, rules and operations, then the secret slot derivation
   ([secrets.md](secrets.md)), the profile table with every host's role
   list and parameter values ([roles.md](roles.md)), the inventory's
   group and host names
   ([inventory.md#the-projection](inventory.md#the-projection)) and the
   play targets' carriers
   ([inventory.md#play-targets-outside-the-converge](inventory.md#play-targets-outside-the-converge)).
   A later stage on a broken earlier one would report consequences instead
   of causes.
6. Storage checks.
7. The automation key's public half
   ([below](#the-automation-keys-public-half)).
8. The loaded site's `findings`: what loads but a converge refuses: the
   hosts no connection derives for
   ([inventory.md#unreachable-hosts](inventory.md#unreachable-hosts)) and
   the inputs a binding refuses
   ([inventory.md#refused-inputs](inventory.md#refused-inputs)). A finding
   is no problem: the load succeeds and carries it.

Every problem is collected and raised together as one `ModelError`, each
line naming its file and entity. `load_site_info(site_dir)` reads and
validates `site.yml` alone, for a reader that needs the site's settings and
not its model.

### The automation key's public half

`Site.automation_public` holds the public half of the managed class's
slot `loader.AUTOMATION_KEY`, read from `<site>/public/<slot>.pub`
(the store's `PUBLIC_DIR`, one home). A link or a non-directory at any
component below the site (`public/`, `public/site`) is a load problem, as
it would hand the loader a file from elsewhere; the leaf is `lstat`ed: a
link or anything but a regular file is a load problem, and so is a file past
`yamlio.MAX_BYTES`, refused by name before it is read, since `SSH_KEY` has no
length (its own ceiling, outside the load's budget), and content that is
not one whole SSH public key line (`load_identity.SSH_KEY`, full match,
one trailing newline allowed). An absent file is `None`, never a problem:
the secret CLI loads the site before `init` writes the half.

It is model data, not a role-side read: `bind_admin_keys` emits it into
root's key file ([../base/admin_keys.md](../base/admin_keys.md)), and it
is the same snapshot file the runner checks its agent against
([../converge/index.md#the-agent](../converge/index.md#the-agent)), so the
key a run logs in with is the key the file installs. Without it the
binding refuses the input
([roles.md#bindings](roles.md#bindings)).

### The realm CA's public file

`Site.realm_ca` holds the realm CA's certificates from
`<site>/public/realm-ca.pem` (`bindings.REALM_CA`), each its DER as
read, one canonical base64 string; `people.realm_ca(site)` is the
query. `.pem`, not `.pub`, so the store's walk of public halves never
takes it for an orphan; top-level under `public/`, so it collides with no
namespace directory of the store. The read follows the automation key's
rules (no link on any component, a regular file, the ceiling, ASCII). The file
is checked whole:

- certificate blocks and whitespace only, as a full match of the text:
  the reader skips text outside blocks, so this policy is the model's;
- every block a certificate `cryptography.x509.load_pem_x509_certificates`
  reads;
- no certificate twice, compared on the DER.

A failure is a load problem naming the file; a repeated certificate names
both blocks. Not checked: expiry, the CA flag, the signature; a load does
not read the clock, and trust is the operator's commit. The model takes
`cryptography` for this and depends on no host package.

Absent is `None`, never a problem. The bindings that need it
(`bind_identity_client`, `bind_ca_trust`) refuse the input naming the file
and where the certificate comes from, and the pre-flight refuses every
realm member and every realm CA consumer as a target
([../identity/index.md](../identity/index.md)). `layout_reads` admits the
path, so a git-ignored file is refused by the converge's ignored-file
check rather than loading as missing. Why one string per certificate: no
bound value may hold a control character
([roles.md#bindings](roles.md#bindings)); the consumers wrap it at 64
columns.

### Whole-name patterns

Every pattern that checks a value (`_check.NAME`, `DOTTED`, `LOGIN`, the
slot and catalogue row patterns, the hash patterns, the store's ref
segment, route and kind patterns, `tools/worktree.py`'s slug) is applied
with `re.fullmatch` and written without `^` and `$`. `$` matches before a
trailing newline, so a `match` against `^...$` admitted `name\n`, which
reached a ref, a path or a config line. A capture that reads a prefix on
purpose (the hash scheme in `fundament_secrets.kinds`) stays a prefix
match; the line beside it refuses a line break. Patterns that parse
rather than check (metric text, version scans) are not checks and are
unchanged. Role code is held to the same rule by the role-surface check's
`regex-anchor` rule ([roles.md#the-role-surface](roles.md#the-role-surface)).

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
| `site.yml` | name, base domain, realm, time zone, locale, contact, mirrors, providers, secrets binding, `shared_slots`, `controller` | [edge.md#providers](edge.md#providers), [secrets.md](secrets.md), [../secret-store/index.md](../secret-store/index.md), [policy.md#the-controller](policy.md#the-controller), [../base/base.md](../base/base.md) |
| `public/` | the store's public halves, the loader reads the automation key's; the realm CA's file | [The automation key's public half](#the-automation-keys-public-half), [The realm CA's public file](#the-realm-cas-public-file) |
| `catalogue/` | the site's own types and classes, every hardware profile it uses | [catalogue.md](catalogue.md) |
| `catalogue/profiles.yml`, `cpus.yml` | the site's profiles and class values; CPU rows | [roles.md](roles.md) |
| `catalogue/os.yml` | the site's own operating systems, optional | [catalogue.md#what-a-site-adds](catalogue.md#what-a-site-adds) |
| `collections/` | the site's own roles | [site-roles.md](site-roles.md) |
| `segments.yml`, `attachments/` | the address plan, egress and NAT per segment, VPN members | [hosts.md](hosts.md), [policy.md](policy.md), [people.md#vpn-identities](people.md#vpn-identities) |
| `hosts/` | one file per host: `os` (required with `managed`), interfaces, routes, placement, BIOS policy, role values, login and reach, parked | [hosts.md](hosts.md), [virt.md](virt.md), [inventory.md](inventory.md), [cloud.md](cloud.md) |
| `services.yml` | bindings with params, forwards, publications, TLS | [services.md](services.md), [edge.md](edge.md), [idp.md](idp.md) |
| `policy.yml` | source groups (with `admin-sources`), declared flows, command callers | [policy.md](policy.md) |
| `identity.yml`, `persons.yml` | realm with `hbac`, groups, access, grants, accounts, relying parties; persons | [people.md](people.md), [idp.md#relying-parties](idp.md#relying-parties) |
| `people.yml` | person profiles, retention, recovery window, retired ids | [people.md#person-profiles](people.md#person-profiles) |
| `storage.yml`, `backups.yml` | pools, datasets, snapshots, volumes, shares; backups | [storage.md](storage.md) |
| `virt.yml` | Proxmox storages, guest images (with their `os`), clusters | [virt.md](virt.md) |
| `cloud.yml` | the template registry, booking estates | [cloud.md](cloud.md) |
| `jobs.yml`, `maintenance.yml`, `observability.yml` | jobs, update policy, alert routing and pack parameters | [operations.md](operations.md) |
| `dns-records.yml` | declared and withdrawn public records | [edge.md#public-records](edge.md#public-records) |

## What is open

- The inventory plugin around `inventory(site)`
  ([inventory.md](inventory.md)).
- `bind_*` functions beyond the base and directory-client profiles', the product's
  delivery, profile and observability rows for units not yet built: each
  comes with its unit.
- Who writes the dynamic anchor record (the provider driver is named, not
  built; [cloud.md#booking-estates](cloud.md#booking-estates)).
- The NT-hash scheme: a local person's SMB hash derives from the stored
  password at converge
  ([secrets.md#person-and-account-slots](secrets.md#person-and-account-slots)),
  but no converge computes it yet.
- Rotation archives against the orphan check: a rotated value kept beside
  its successor is an orphan to `fundament secret check`.
- The Aerleon terms for `internet` (`destination-exclude`), interface
  targets (`source-interface`) and narrowed ICMP types are exported but were
  never rendered with `aclgen` ([policy.md#aerleon](policy.md#aerleon)).
- Entitlements nothing reads and mutually exclusive entitlements are not
  checked: they need report or delivery metadata the model does not carry.
- Beyond the base and directory-client profiles' bindings
  ([../base/index.md](../base/index.md),
  [../identity/index.md](../identity/index.md)), no renderer, converge or driver
  consumes a revision 3 or 4 attribute yet; those queries are proven by
  the unit tests under `tests/model/` only.
