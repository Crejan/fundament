# Catalogue, classes and typed parameters

*Explanation.*

The catalogue is what a site's entities are typed by: service types,
host classes, the profile table, hardware profiles, CPU rows, operating systems.
This page says what exists and where to look, what a class is, how the two
layers merge, and the typed parameters every entry declares. Field lists:
[model/README.md#catalogue](../../model/README.md#catalogue). Service types and
bindings: [services.md](services.md); profiles and roles: [roles.md](roles.md).
Decisions: `product-catalogue-ships-in-the-package`, `site-adds-rows-never-redefines`,
`os-is-a-declared-model-fact`, `missing-required-type-param-is-a-host-finding`
(under `doc/adr/`).

## What exists, and where to look

Before a site writes a class, a profile, a type or a role, it looks up what the
product ships ([../operate/build-site.md](../operate/build-site.md)). The generated
catalogue reference lists every class, service type, profile, predicate, binding, implicit
flow kind, slot, entitlement, grant and account with what it is for, and each role page
names the profiles and classes that run the role. `make docs` in a product checkout writes
it to `doc/generated/reference/catalogue/index.md`; `fundament doc` writes the same
pages under `reference/catalogue/` of its output, from the installed release.
`fundament doc --reference-only --out DIR` writes them without a site, for a site that does
not load. A thing not found there is a question to the operator.

| What | Source of the generated page |
|---|---|
| Classes | `classes.yml` of the product catalogue |
| Service types | `service-types.yml` |
| Profiles with their rows, the phases, the product's class values | `profiles.yml` |
| Operating systems | `os.yml` (not in the reference) |
| Slots of entities no type or class owns | `slots.yml` ([secrets.md](secrets.md)) |
| Kernels, system accounts | `kernels.yml`, `system-accounts.yml` (not in the reference) |
| Roles, one page each with its inputs | each role's `meta/argument_specs.yml` |
| Predicates | `profile_table.PREDICATES` ([roles.md#predicates](roles.md#predicates)) |
| Bindings | the `bind_<name>` functions of `fundament_model.bindings`, with their docstrings |
| Implicit flow kinds | `derived.ADMITS` ([policy.md#policy-modes](policy.md#policy-modes)) |

The product catalogue's files lie in `python/model/src/fundament_model/catalogue/` of a
source checkout. An installed release carries them as package data of `fundament_model`:
`fundament_model/catalogue/` in the `site-packages` of the `fundament-cli` tool
environment, under the directory `uv tool dir` prints. A site's own rows are its
`catalogue/` ([Two layers](#two-layers)).

The reference lists the product's rows; a site's own rows stay in its `catalogue/`. In
Python, `fundament_model.catalogue.product_catalogue()` returns the product's catalogue and
`load_catalogue(<site>/catalogue)` the merged one; their `classes`, `service_types` and
`profiles` are mappings by name. For one site, `fundament doc` also shows each host's
classes and roles in converge order.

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
([loading.md#the-stages](loading.md#the-stages), stage 2). `catalogue.extend` merges the product first and the site on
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

A part of a site has no layer of its own: its catalogue is its site's, and the class values
its file states (`values`) are the level `part-class` above the site's
([part.md#what-follows-from-the-site](part.md#what-follows-from-the-site)).

## Classes

A host class is a named catalogue row in `classes.yml`, product or site layer, that a
host lists in `classes` ([hosts.md#what-a-host-is](hosts.md#what-a-host-is)). A class
says what a host is for; the host's classes and every class they imply,
transitively (`query.expand_classes`, `query.classes_of`), are what the model derives
the host's roles, values and blocks from. A class declares no parameter
([roles.md#a-parameter-is-declared-once-at-its-role](roles.md#a-parameter-is-declared-once-at-its-role)).

```mermaid
flowchart LR
  host[host] -->|classes| cls[class]
  cls -->|implies| imp[implied class]
  cls -->|profiles| prof[profile]
  imp -->|profiles| prof
  prof -->|rows| role[role]
  cls -->|class values| role
  cls -->|blocks| blk[slots, grants, accounts, observability, entitlements]
  svc[service] -->|"provided_by: {class}"| cls
```

### The keys

`description` is required; everything else is optional (`catalogue.CLASS_KEYS`):

| Key | What it does |
|---|---|
| `implies` | classes the host gets too, transitively; each must be a class of the merged catalogue. Every converged host implies `managed`, the class the product converges ([hosts.md#the-states](hosts.md#the-states)) |
| `kinds` | the host kinds the class applies to; a host whose kind is outside the `kinds` of any of its classes, implied ones included, is refused at load |
| `profiles` | the profile-table entries the class runs, a list, or a mapping of OS family to list ([roles.md#selection-by-os-family](roles.md#selection-by-os-family)); a profile in no `profiles.yml` is refused, and a mapping on a class that does not imply `managed` too |
| `guests` | a host of the class carries containers and VMs: it may be a guest's parent ([virt.md#placement](virt.md#placement)), its tier is `hypervisor`, and it is in no derived reboot tier ([roles.md#tiers](roles.md#tiers)) |
| `realm` | the class carries the directory client: on a directory site its hosts are realm members, whose `realm_member` rows run and who get a `join-password` slot ([inventory.md#realm-members](inventory.md#realm-members)) |
| `directory_client` | `none`: a host of the class runs without the directory client, whatever another of its classes implies; not on a local site ([people.md#a-host-without-the-directory-client](people.md#a-host-without-the-directory-client)) |
| `shared_slots` | slot key to `site/` ref: the hosts of the class take that one value in place of the site's `shared_slots`, as a module signing key of their own ([secrets.md#pointers](secrets.md#pointers)) |
| `encrypted` | a host of the class installs onto an encrypted layout (`operations.install_layout`, [operations.md#install-layout](operations.md#install-layout)); the class must declare the host slot `disk-passphrase` with generator `password` |
| `presence` | `always`, `on-demand` or `ephemeral` ([operations.md#presence](operations.md#presence)); the host's own wins, then its listed classes, then the implied ones |
| `outbound` | `fenced`: its hosts' outbound default is drop, and they may open what a flow from them states ([policy.md#outbound](policy.md#outbound)); a host with the word itself is the same, absent is open |
| `resolver` | the `dns` service or mesh provider its hosts use, under the host's own ([services.md#several-dns-services-one-choice](services.md#several-dns-services-one-choice)) |
| `kernel` | `{flavour, cmdline}`, a level of the host's kernel block, product classes below site classes ([../linux.md#the-kernel-block](../linux.md#the-kernel-block)) |
| `secrets` | slots in namespace `host` (one per host of the class) or `site` (one while the class has a host) ([secrets.md](secrets.md)) |
| `grants`, `command_accounts`, `accounts` | sudo rules on the class's hosts unless a grant names its own `hosts`; command accounts on its hosts that run sshd; accounts of the site ([people.md#grants](people.md#grants), [people.md#command-accounts](people.md#command-accounts), [people.md#accounts](people.md#accounts)) |
| `observability` | collectors, rule packs, dashboards, verbs, units the hubs render ([operations.md#observability](operations.md#observability)) |
| `entitlements` | entitlements whose effects the class's converged hosts deliver ([groups.md#entitlements](groups.md#entitlements)) |

Every block is active only while the class has a host
([Blocks and the active rule](#blocks-and-the-active-rule)).

### What a class selects

- **Profiles, and so roles.** The host's profiles are the union over its classes,
  implied ones included, in table order; their rows whose predicate holds give the
  role list ([roles.md#the-role-list](roles.md#the-role-list)).
- **Class values.** `profiles.yml` `classes: <class>: {params: {<role>.<option>: value}}`.
  The product layer gives values for product classes (level `product-class`), a site
  layer for any class (level `site-class`, above it), and a part's file for any class (level
  `part-class`, above both, in the part's load). Two classes of one host giving
  different values at one level with nothing above them are refused at load
  ([roles.md#parameter-values](roles.md#parameter-values)).
- **Blocks.** The class's slots, grants, command accounts, accounts, observability and
  entitlements, on its hosts.
- **Its name elsewhere in the model.** Every place below follows implied classes and
  leaves parked hosts out (`query.hosts_with_class`):
  - a service `provided_by: {class: <name>}`: every host of the class provides it, and
    the class needs at least one ([services.md#types-and-bindings](services.md#types-and-bindings));
  - `identity.yml` access rules and grants by class
    ([groups.md#how-a-group-reaches-a-host](groups.md#how-a-group-reaches-a-host));
  - a site entitlement's `hosts`; a share's `mount` `classes`
    ([storage.md#shares](storage.md#shares));
  - a run's `--limit <class>`, the inventory group of the class
    ([../converge/index.md#targets-and-hubs](../converge/index.md#targets-and-hubs)).
- **A few product class names the code reads.** `firewall` (the intake's next
  steps name the appliance's own play), `bastion` (the jump addresses sshd
  pins), `tls-host` (the host's TLS certificate), `incus-host` (an Incus guest's
  connection), `cloud-hub` (no ufw). `firewall` and `incus-host` are read on the host's
  own `classes` list, the others through implied classes as well.

### Product classes and site classes

A product class ships in the product's `classes.yml`; its `implies` names product
classes only, since the product layer loads on its own. A site class is a row of
`<site>/catalogue/classes.yml` under a name of its own; it may imply product classes and
name product profiles, and the site may give values for product classes. A site never
redefines a product class (its profiles, flags or blocks): a row under a product name is
refused. To change what a kind of host runs, a site writes a class of its own.

The usual site class extends a product class:

```yaml
# <site>/catalogue/classes.yml
lab-desk:
  description: A shared desk in the lab, with a seat.
  kinds: [machine]
  implies: [desktop]
  profiles: [lab-desk]   # a site profile in <site>/catalogue/profiles.yml
```

A `lab-desk` host gets everything a `desktop` host gets (its implied `workstation`,
`directory-client` and `managed`, their profiles, values and blocks) plus the rows of
`lab-desk`.

A site class may also name a product profile without implying the class that ships it:

```yaml
kiosk:
  description: A seat that runs the desktop and nothing of a workstation.
  implies: [managed]
  profiles: [desktop]
```

Such a host gets `managed` (its `base` and the other profiles of its OS family) and the
rows of the `desktop` profile whose predicates hold on it. It does not get, from
`desktop`, `workstation` and `directory-client`:

- their other profiles (`workstation`, `network-endpoint`, `directory-client`);
- their class values: a role of the `desktop` profile takes the role default where a
  product class value would have set it, and a required option no other level sets is
  a refused input ([findings.md#finding-refused-input](findings.md#finding-refused-input));
- their blocks: `workstation`'s MOK slots, its `on-demand` presence, its dashboards;
- the `realm` flag, so the host is no realm member;
- every place their names select: an access rule, a grant, a share mount or a service
  `provided_by` naming `desktop` or `workstation`, and `--limit desktop`.

The load checks the table, not whether a profile's roles work without the rows of the
profiles they ship beside: a row's `after` orders roles, it does not require one.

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
refused at load. What reads the fact: a host's `os`, or the site's `default_os` it takes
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
`ike_ml_kem` (optional, default false) states that the OS's strongSwan provides ML-KEM, so an
IKEv2 responder on it may offer the hybrid key exchange ([../network.md](../network.md#the-ikev2-responder-of-a-linux-host));
state it where the OS's own package does, never from a release number. `variant` has two readers: the check that two keys do not state one family, release
and variant, and the hypervisor installer's medium (netboot, the one iso image of an OS
of variant `proxmox`); the gate cannot see it, since facts do not tell a server from a
desktop, and no profile row selects by it.

### The product's table

What the product stands behind, not a closed list. The rows:
`python/model/src/fundament_model/catalogue/os.yml`. Product keys read
`<family>-<release>[-<variant>]`; a site's are free within `_check.OS_KEY`.

| Family | Collection | Status |
|---|---|---|
| `debian`, `ubuntu` | `fundament.linux` | supported; Ubuntu's rows are the `server` variant, Debian has `debian-13-proxmox` for the hypervisor installer; another variant is a site's row |
| `rhel` | `fundament.linux` | **untested**: kept, and its rebuilds come through `distributions`, but its paths have not run on a host |
| `freebsd` | none | known, nothing shipped |

A family without a collection is a fact and no role. A host without `managed`
(a firewall appliance) may state it: checked against the table, no gate, no roles,
nothing confirms it against the host. A managed host on it runs only what the
site's classes name, and the gate runs. `like: freebsd` is refused: there are no
rows to behave like. A product role a site names there fails by name where it
fails, `host_kit`'s Linux guard first.

### A site's own operating systems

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
  ubuntu-26.10-server: {family: ubuntu, release: "26.10", variant: server}
```

| A site wants | It writes | What follows |
|---|---|---|
| A family that behaves like a product family | a family with `like` and `distributions` | it takes that family's class mappings and rows |
| A family unlike any | a family without `like` | it gets only what the site's classes name; a managed host on it that would run no role is refused, and so is a container of it on a node that creates containers (`lxc_container` and `incus_container` have no row for it) |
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
| `entitlements` | type, class | [groups.md#entitlements](groups.md#entitlements) |
| `deliveries` | type | [people.md#deliveries](people.md#deliveries) |
| `directory` | type | [people.md#the-backend-is-derived](people.md#the-backend-is-derived), [idp.md#queries](idp.md#queries) |
| `sso`, `publish_defaults` | type | [idp.md](idp.md) |
| `leaver` | type | [`fundament person status`](#the-leaver-block) |
| `observability` | type, class | [operations.md#observability](operations.md#observability) |
| `restore` | type | [storage.md#backups](storage.md#backups) |

Flags and fields: `own_auth`, `trusts_proxy`, `persons`
([people.md#local-users](people.md#local-users)), `tier`
([roles.md#tiers](roles.md#tiers)), `realm_ca: {restart: [unit]}` (its
providers outside the realm trust the realm CA and restart these units
when the trust changes; unit names checked at load, since a site
catalogue may declare types, and each must be one of the type's own
`units`, since `ca_trust` restarts by name;
[../linux.md#ca_trust](../linux.md#ca_trust)) and
`certificate: {key, chain, reload}` (where a provider's server reads a
delivered certificate and the units reloaded when it changes, unit names
checked at load; `fundament.edge.cert_receive`,
[../edge.md#cert_receive](../edge.md#cert_receive)),
`infopipe_readers: [login]` (the service's logins that read user
attributes over SSSD's InfoPipe;
[../linux.md#identity_client](../linux.md#identity_client))
on a type, with the rest of a type's keys in
[services.md#what-a-type-carries](services.md#what-a-type-carries); on a class the keys of
[Classes](#the-keys). The `directory` block (the directory's user and group containers): the IdP's federation needs
the containers.

### The leaver block

A type that keeps users of its own (`sso`, `own_auth`, `persons` or `directory`) says how a
leaver's access there is found and ended, in one of two forms, and the load refuses the type
without one:

- `leaver: {by: login|mail, ask: <task file>}`: a task file of the identity collection
  (`playbooks/tasks/leaver/`, the names `account`, `approval_broker`, `ca`, `dashboards`,
  `directory`, `directory_certificate`, `hosted_directory`, `idp`, `key_files`, `scratch`, `vpn`) asks the
  provider read-only, by the person's login or mail address.
- `leaver: {do: <the step a hand does>}`: nobody can ask the provider; the step is printed as
  the row's `do`.

`fundament person status LOGIN` reads the block of each service the site binds, on each of
its providers, and names every holder in a row `{holder, host, state, detail, do}`
([../operate/offboard-person.md#what-a-person-still-holds](../operate/offboard-person.md#what-a-person-still-holds)).
The holders that are no type (accounts and key files, the store's slots, VPN, a gate's cookie,
shared passwords) are listed in `fundament_model.leaver`. A site's own type adds one line.

A block is **active** while its type has a provider or its class a host,
implied classes counting (`active_types`, `active_classes`). Every
consumer reads active blocks only. A site therefore switches a mechanism on
by binding the service or assigning the class, never by a flag; a catalogue
entry nobody uses contributes no slot, grant, account, rule pack or unit.

## Typed parameters

One declaration form and one validator for every parameter of the model
(`params.py`): name -> `{type, choices?, default?, fields?}`. Binding
returns every declared parameter with defaults filled in; an unknown name,
a wrong type or a value outside `choices` is refused, and a parameter
without a default is required. A service type's required parameter that the
model never reads, only the role it is handed to, is marked `role_only:
true`: a binding may leave it out, the site loads, and every host providing
the service carries a refused-input finding, so the pre-flight refuses a run that
targets it ([findings.md#finding-refused-input](findings.md#finding-refused-input)). A value that
is stated is checked as any other. A parameter the model reads (a view, a
slot, a flow or a check derives from it) carries no marker and stays a load
problem when left out. `map` joins the scalar types because some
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

A class declares no parameter: a parameter is declared once, at the role or
entry that reads it, and a class only gives values
([roles.md#a-parameter-is-declared-once-at-its-role](roles.md#a-parameter-is-declared-once-at-its-role)).
