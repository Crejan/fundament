# The site model

One model per site holds every fact about it: its address plan, hosts,
services, who may reach what, identity and storage. Modules never store a
site fact; they derive their configuration from the model through the query
layer, the Python package `fundament_model` (`python/model/`). This
directory holds the schema (this file); the product catalogue ships inside
the package; site data lives in the site's own repository, never here. The only sites in the
product are the invented fixtures under `tests/model/fixtures/sites/`.

The model is YAML in git, reviewed through merges; there is no running
source of truth. Terms follow NetBox and Infrahub where that costs nothing
(prefix, interface, vcpus, manufacturer/model), policy follows Aerleon.

## Declared and derived

A site declares the entities below, as pure YAML: no templates, no
expressions, no reference into another tool's variables. Everything else is
derived by the package and never written down:

| Derived | From |
|---|---|
| addresses (IPv4 and IPv6), CIDRs, gateways | segment prefixes + attachment index |
| DNS names | attachment + segment zone + base domain, `plain`, host `names` |
| DHCP reservations, pools, options | segments with a pool, rows with a MAC, `dhcp` and `pxe` services |
| guests of a hypervisor, guest specs, mounts, memory budget, cluster peers, connection | host placement, `virt.yml`, mount rows (`fundament_model.guests`) |
| uplink, default route, RA-accepting interface, unattached ports, WireGuard peers, a roaming uplink's home ports and masquerade sources | interfaces, attachments, `routes`, `default_route`, `roaming_uplink` (`fundament_model.hostnet`) |
| host classes with implied ones, profiles, role list, parameter values, tier | host classes, hardware row + catalogue (`fundament_model.profile_table`) |
| service providers and endpoints | service + catalogue type |
| host firewall rules, appliance rules | flows + source groups + services, and the flows the model derives |
| NAT of a host | `masquerade` segments it gateways, `forwards` that name it |
| Aerleon definitions and policies | the rules above (`fundament_model.aerleon`) |
| scrape targets, with instance, placement and classes | services with a monitoring block |
| observability contributions, monitored units, diag nouns, reboot tiers, install layout | catalogue blocks, jobs, services, classes, tiers |
| NFS exports and client mounts | shares |

The loader validates every reference and runs the derivations once; a site
that loads is a site every query can answer. Problems are collected and
raised together as one `ModelError`, each line naming the file, segment,
owner, service or flow it is about.

## Catalogue

Two layers with one layout. The product catalogue ships in the package
(`python/model/src/fundament_model/catalogue/`, read through
`importlib.resources`) and holds the product's service types and classes;
it carries no hardware. A site's catalogue is `<site>/catalogue/`, every
file optional: the site's own types and classes and every hardware profile
it uses. `load_site` merges the product first and the site on top; a site
row named like a product row is refused (a site adds rows under its own
names, never redefines one), and a site class may imply product classes.
A part of a site has its site's catalogue, the class values its file states
the level `part-class` above the site's ([A part of a site](#a-part-of-a-site)).
`load_catalogue(*dirs)` gives the product with site directories merged;
`load_site(site_dir, product=...)` takes a loaded product catalogue for
tests.

- `service-types.yml` - per type: `description`, `endpoints` (name ->
  `{proto, port}`: `proto` is `tcp`, `udp`, `icmp`, `icmpv6` or `esp`; `port` a
  number or a range `"first-last"`, none for ICMP and ESP), `units`, optional
  `monitoring` (`{exporter, endpoint, path}`), `exports` (`nfs`: a provider
  serves shares), `leases` (a provider is the DHCP server of the segments its
  endpoints are on), `boot_files` (firmware -> file a boot provider hands out
  through DHCP), and the blocks below.
- `classes.yml` - per class: `description`, optional `profiles`
  (profile-table entries: a list, or a mapping of OS family to list on a class
  implying `managed`; a family takes its key, else its `like`'s), `kinds` (host kinds it applies to), `implies`
  (classes it includes), `guests` (a host of the class carries containers and
  VMs) and the blocks below. A class declares no parameters: a parameter is
  declared once, at its role.
- `roles.yml` - every role's parameters, in the declaration form below:
  role (fully qualified) -> `{params, bound?, secrets?}`. Built, never written: `make
  catalogue/roles` reads each role's `meta/argument_specs.yml` (its `main`
  entry point) and its optional `meta/fundament.yml` (`{url?, signed?, bound?,
  secrets?}`: `url` lists `str` options checked as URLs, `signed` those of them that
  admit `http` because the role verifies a signature, `bound` the options the profile
  row's binding alone sets, `secrets` maps a site role's option to the key of the slot
  it reads) through `fundament-catalogue-roles --out <file> <root>...`,
  before the wheel; the file is untracked and for installs only: the wheel
  and the sdist carry it (`make wheels` builds the model wheel into
  `dist/model`), and the package's build hook refuses a wheel or sdist whose
  file is missing, does not parse, or differs from a regeneration from
  `collections/` (where that is beside the package; a wheel built from an
  sdist checks the parse). A package run from a source checkout never reads
  the file: `collections/` is the source and the catalogue is generated in
  memory, so an argument spec edited without a rebuild is never loaded
  stale; an installed package without it is refused. Ansible types map to the model's:
  `str` to `str`, `path` to `path`, `int`, `bool`, a `list` of strings or paths to `list`,
  a `list` of dicts to `rows`, `choices` to `enum`, a `dict` with
  `options` to `record`, one without to `map`; an option needs a `default` or
  `required: true`, and any other type is refused. A site's own roles live
  under `<site>/collections/ansible_collections/<ns>/<collection>/roles/`, or
  under the directory `site.yml site_roles` names relative to the site
  (`../collections`: the sites of one repository share it; inside that
  repository, no link on the way, never both); their declarations are read
  from there at load, and a site's `catalogue/roles.yml` is refused by name.
  An option
  becomes a host variable under its own name, so it starts with its role's
  short name and `_` (`host_kit_prefix`), is never an `ansible_*`, `fundament_*`
  or Ansible magic variable nor any name the projection or its plugin writes
  (`inventory.PROJECTED`, one list: the connection and become variables,
  `proxmox_vmid`, the `fundament_*` host facts, the jump, `all_vars`,
  `fundament_site_dir`), and two roles sharing one are refused, at the build
  and at load.
- `hardware/<profile>.yml` - per profile: `manufacturer`, `model` (unique
  together with `cpu`: a board's CPU variants are rows of their own), `description`, `firmware` (`efi` or `bios`), `tpm`, optional
  `bmc` (`{protocol}`), `memory` (MiB) with `memory_reserve` (MiB the host
  keeps for its OS and the ZFS ARC: below `memory`, refused without it;
  absent, the product's default of 2 GiB plus a tenth of the memory),
  `cores`, `wol` (the board wakes on LAN; `fundament.linux.boot` sets it on
  the default route's port), `consoles` (serial consoles, the preferred
  first) and `bios` (the
  settings the board requires, keys from the BIOS vocabulary below) and
  `params` (role values that follow the board, `<role>.<option>` keys), and
  the facts that select roles: `cpu` (a `cpus.yml` row), `gpu` (`{vendor,
  driver}`), `modules` (out-of-tree NIC driver modules the board needs),
  `bmc.sensors` (false; PSU telemetry worth loading the BMC's sensor modules
  for). For `fundament adopt`: `bmc.serial_field` (`<key>/<field>` under a
  Chassis's `Oem` block, where the vendor reports the board's serial) and
  `onboard_nics` (`[{offset, name, description?, uplink?}]`: each onboard port
  by its MAC minus the BMC's, the one NIC fact a BMC does not report; at most
  one `uplink`, the port the OS leases on, else the first). A host's BIOS policy
  never contradicts its profile's `bios`. Profiles are site rows; the product
  ships none.
- `cpus.yml` - per CPU: `model`, `cores`, `base_mhz`, `params?`: one row the
  boards that carry it share, for values that follow the CPU, not the board.
  Site rows; the product ships none.
- `profiles.yml` - the profile table (below).
- `os.yml` - `families` and `definitions`, below.

### Operating systems

`os.yml`, both layers. `definitions`: key -> `{family, release, variant?}`,
what a host and an image write as `os`; `release` is a string (a bare `22.10`
would read as `22.1`), and two rows may not state one family, release and
variant. `families`, product layer: name -> `{collection?, distributions}`; no
`collection` means known, nothing shipped. `distributions` is what a host may
report as its distribution fact. A site adds a family as `{distributions, like?,
also_runs?}`, where `like` names a product family with a collection and decides
which rows and mappings apply, never a branch inside a role; under a product
family's name it may state `also_runs` only, and definitions beside it. A family
without `collection` and `like` gets what the site's classes name, and a managed
host on it that runs no role is refused. `also_runs` lifts a row's `os` for the
family and nothing else; a name no row excludes is refused. `os_of(site, host)`
is the definition the host declares, `os_like(site, host)` its `like` or family.
The converge's tier plays refuse a host whose facts disagree with its
`fundament_os`, projected on managed hosts.

Blocks on a type or a class. A block is **active** while its type has a
provider or its class a host (implied classes count); what consumes a block
reads only the active ones (`active_types`, `active_classes`).

- `params` (types): name (snake case) -> `{type, choices?, default?,
  fields?}`; `type` is `str`, `int`, `bool`, `list` (of strings), `enum` (with
  `choices`), `map` (a table of name -> value), `url` (an https URL or empty,
  checked at load; a role's `str` option listed under `url` in its
  `meta/fundament.yml`), `path` (a canonical absolute path, checked at load) or
  `record` (with `fields`, each
  declared in the same form; a record value names declared fields only, the
  rest take their defaults). Without a default the parameter is required; a
  service type's required parameter only its role reads is marked
  `role_only: true`, and a binding that leaves it out loads with a finding on
  each provider host ([doc/model/catalogue.md#typed-parameters](../doc/model/catalogue.md#typed-parameters)). A
  binding sets `params:` (a service in `services.yml`, by bare name); every
  declared parameter comes back, defaults filled in, and nothing undeclared
  passes. Role parameters use the same form (`roles.yml`); their values are
  keyed `<role>.<option>` at every level that sets one
  ([../doc/model/roles.md#parameter-values](../doc/model/roles.md#parameter-values)).
- `restore` (types): `{dump, guard?, load?, directory?, restore_point?}`, how a
  provider's state is dumped and loaded back; a `{service}` backup source needs it.
  `restore_point: true`: the type's own role loads it once its software is
  installed, and the backup role leaves the entry alone.
- `secrets`: a list of secret slots, each the secret store's slot
  (`{key, kind, gate, required?, generator?, params?}`,
  `doc/secret-store/index.md`) plus `ns`, the namespace its ref derives in:
  `host` (per provider or member host), `service` (per service, types only),
  `person` (types only: per enabled person and service, the key holding
  `{service}`; in the providers' scope) or `site` (once while the block is
  active).

### The profile table

`profiles.yml`, both layers: `phases` (the product's only, exactly
`os`, `access`, `identity`, `storage`, `service`, `observe`, `harden`),
`profiles: name -> {description, rows: [{role, phase, tags?, when?, after?, why?, bind?, os?}]}`
(`bind` a name or a list of names; a site adds new names only, and its profile may omit
`description` or be the row list alone) and `classes: <class> -> {params}`: in the
product layer the product's class values (product classes), in a site
layer the site's class values (any class), `<role>.<option>` keys. A row's
`role` is in the role catalogue; `when` is a key of `PREDICATES` in
`fundament_model.profile_table` (among them `hardware_gpu`,
`hardware_module`, `hardware_psu_sensors`, `backups`: the host runs backup
entries, `diag`: its blocks carry diag verbs, `realm_member`); `after`
lists roles the row follows on one host and needs `why` (and `why` needs
`after`); `bind` names `bind_<name>(site, host)` in
`fundament_model.bindings`, which comes with its role (a site role's row
lists the entity-set bindings `site_names`, `site_shares`, `site_persons`,
`site_publications` it reads); `os` lists the families
the row runs on and is refused, not skipped, on any other (its `like` and
`also_runs` admit one). Rows sort by phase,
then table position (product rows in file order, then the site's); the
loader refuses an `after` that some host's sort could break (every row of
the earlier role must sort ahead of every row of the later one) and a class
naming a profile no layer has. A site role's row reaches a managed host or
a play target, by a site class the target carries; on a play target it
needs a managed `reach` carrier sharing a segment with it, and runs there
from `fundament play linux.site_roles`, never in a converge
(`doc/model/site-roles.md`).

`role_list(site, host)`: the profiles of the host's classes (implied
included; `profiles(site, host)` in table order), their rows whose
predicate holds, sorted, each role once at its earliest row, as `(role,
phase, tags)`. `params_for(site, host)`: every option of every role the host
runs as `Param(value, level)`. An option the row's binding or a secret slot
writes has level `binding`; every other takes the first match from the top:
`host` (the host's `params`), `hardware` row, its `cpu` row, `part-class` (a part's load),
`site-class`, `product-class`, the role `default`. Two classes giving
different values at one level with nothing above are a load problem. A
required option no level sets is a refused input, as one its binding refuses:
the site loads with a finding on the host, and a converge of that host is
refused ([../doc/model/findings.md](../doc/model/findings.md)). A value for a
role the host does not run is inert; a key no role declares, or one a binding
writes, is a load problem. The loader
resolves every host once. `params_redundant(site)` reports values equal to
the role default.

Tiers: `appliance`, `hypervisor`, `identity`, `storage`, `shared`,
`client`, `hub`, the order hosts converge in. A type may state `tier`
(`identity`, `storage`, `shared`, `client`, `hub`); without it the
directory type is `identity`, a type with `exports` `storage`, every other
`shared` (the product marks the hubs `hub` and a host's own agents `client`).
`tier_of(site, host)`: `appliance` by kind, `hypervisor` by a class with
`guests` or guests placed on it, else the earliest tier of the services it
provides other than `client`, else `client`: the client agents every managed
host runs (ssh, the node exporter) count only when the host provides nothing
else, so a scraper, log store, alerting or dashboards host lands in `hub`. Class flag `realm` (false): the class carries the
directory client; `realm_member(site, host)` is a directory site's host
with such a class (the product's `directory-client`, implied by
`workstation`, `bastion`, `file-server`), derived, never probed. A site class's
`directory_client: none` takes the client from its hosts, whatever else implies it: no realm
member, no hosted directory's client
([../doc/model/people.md](../doc/model/people.md#a-host-without-the-directory-client)).

Vocabularies the code selects on are fixed in the package
(`fundament_model.entities`): segment roles, host kinds, interface types,
protocols, flow actions and order classes, TLS modes, NFS security flavours,
group tiers.

## A site directory: `sites/<site>/`

```
site.yml                   identity of the site
catalogue/                 the site's own types, classes, hardware profiles, operating systems
collections/               the site's own roles, run on their hosts (ansible_collections/<ns>/<collection>/roles/<role>/); or site.yml site_roles: ../collections, shared by the sites of one repository
segments.yml               address plan
attachments/<segment>.yml  who holds which index on a segment
hosts/<host>.yml           one file per host
services.yml               what runs where
policy.yml                 source groups and flows
identity.yml               realm, groups, access rules, grants, accounts
persons.yml                persons, for either account backend
people.yml                 person profiles, people parameters, retired uids
storage.yml                pools, datasets, shares
virt.yml                   Proxmox storages, guest images, clusters
cloud.yml                  the bookable image registry, booking estates
backups.yml                backup entries, repositories, pool classes, defaults
jobs.yml                   scheduled jobs
maintenance.yml            update windows, scope, reboot tiers
observability.yml          alert routing, retention, dashboard roles, rule pack parameters
dns-records.yml            declared public records and the withdrawn ones
names.yml                  the name pools new machines draw from, retired names
policy.lock                the applied rule set, as `fundament flows` writes it (never read)
policy.proposed.yml        rows that would admit what a check or manual kind leaves out (never read)
vulnerabilities.yml        known vulnerabilities the site accepts, each with a reason and an until
parts/<part>.yml           a part of the site that travels, loaded as <site>/<part> (never read by the site's load)
acknowledged.yml           the check lines the site accepts, each with its reason (never read)
public/<ref>.pub           the secret store's public halves, read where present
public/realm-ca.pem        the realm CA's certificates, copied from a directory server
```

A host, a segment, a service, a source group, a flow and a person take an optional `note`:
Markdown for the handbook's reader, linking only pages under the site's `doc/`
([../doc/model/index.md#notes-on-entries](../doc/model/index.md#notes-on-entries)); nothing converges from it.

Only `site.yml` and `segments.yml` are required. The layout is closed, so
a misspelt file is never ignored: in every directory the loader reads (the
top level, `hosts/`, `attachments/`, `catalogue/`, `catalogue/hardware/`)
a file with a YAML suffix other than `.yml` in any case (`.yaml`, `.YML`)
is refused, and so is a `.yml` the directory does not name (any but the
files above at the top level; any but `service-types.yml` and
`classes.yml` in `catalogue/`) and a directory the layout does not name,
nested ones included. `public/` belongs to the layout, and its files are no
model files, so the layout check passes over them: the secret store writes
the public halves there (`doc/secret-store/index.md`) and the operator
`realm-ca.pem`. The load reads the ones it has a use for
([../doc/model/loading.md#the-public-halves](../doc/model/loading.md#the-public-halves)):
a missing one is no load problem, a linked or malformed one is. `policy.lock` belongs to the layout and is never read
either: `fundament flows` writes it, `fundament check` compares it
(`doc/model/policy.md#policylock`). So does `policy.proposed.yml`, which `fundament flows
--apply` writes and `--accept` moves rows out of (`doc/model/policy.md#proposed-rows`), and
`acknowledged.yml`, which an administrator writes and `fundament check` reads
(`doc/model/findings.md#acknowledged-findings`). Dot files are ignored. Every name is a slug (lower
case, digits, hyphens).

### site.yml

`name` (equals the directory name; a lower-case letter, then lower-case letters, digits or
hyphens, the last no hyphen, at most 32 characters: the approval tools' grammar for a site's
name; not `converge`, the directory of every site's converge settings on a controller),
`base_domain` (with the name the site's key on a controller, `SiteInfo.key`: the store, the
converge's settings and the run state go by it), `realm?` (upper case; the domain in upper
case where the site states none, `doc/model/names.md#one-domain`),
`release` (the exact product release the site runs on, three numbers, quoted,
`"0.7.0"`; another shape is refused; `doc/converge/index.md#the-release-pin`),
`release_sha256` and `release_source` (optional, quoted: the sha256 of the published release's
SHA256SUMS, 64 lower-case digits, and the `https` address, without `user:token@`, under which a release tag holds its
files; a controller installs the release from them, `doc/operate/install-release.md`; another
shape is refused),
`timezone` (default `Etc/UTC`), `locale` (default `C.UTF-8`),
`default_os` (an OS definition's key, the product's or the site's: the `os` of every
host with `managed` that states none; `doc/model/hosts.md`),
`contact` (the site's role address: the ACME account, vendor installers that
ask for an administrator), `mirrors` (OS family `debian` or `rhel` -> package
mirror URL; none: the distribution's own), `providers` (name -> `{type,
...}` with the type's fields: `public-dns` `{zone?, driver, deletes?}` (`zone`: the base domain where none is stated)
(deletes false), `acme` `{directory, dns, dns_hook, register_account_and_agree_to_terms?, contact?, key_type?,
challenge?, wildcard?}` (`register_account_and_agree_to_terms`: `true`, the site's agreement to the CA's terms and the account; left out is a finding on the issuer's host, `false` is refused) (`dns` a public-dns provider, `dns_hook` the ACME client's name for its API, `challenge` `dns-01` or
`http-01`), `web-hosting` `{host, account, docroot, transport, keep?}`
(`sftp` or `rsync`; `keep` the subdirectories other publishers own),
`mesh` `{driver?, management?, dns?, api?, prefix?, prefix6?, members?}` (`management`: the URL the clients enrol at, none
for the vendor's cloud (netbird: `https://api.netbird.io:443`, the client's default);
`dns: {domain}`: the client brings a resolver at its own address and that search domain, a DNS
service a peer may choose; `api`: a self-hosted management's https API base where it is not the
`management` URL's origin; the vendor's cloud API (netbird: `https://api.netbird.io`) without
`management` or with one in the vendor's domain, so a cloud site sets no `api`; `prefix`,
`prefix6`: the ranges the mesh's peers are numbered from, what a flow's `{mesh: <name>}` source
stands for (the converge refuses where the account's range differs); `members`: the name of
the management's own group that the policies and nameserver groups the product derives admit,
never one the product owns (no `fundament:` prefix); the slot
`provider/<name>/token`, not required, is the management token the controller's mesh plays
read, in no host's scope and no converge's gate), `offsite-backup` (below, `backups.yml`),
`cloud` `{driver, accounts, image_prefix, api_base?, regions?, ipv4_only?,
ingress?, ssh_key?}`: `api_base` an https URL (http only to a loopback address; the account's token goes there); `ssh_key` the provider's key object new instances authorize; `accounts` name -> `{purpose}` (`service`, `booking`, `image`),
each with its credential slot; `regions` the allow-list; `ipv4_only`
(false) forces IPv4 resolution of the API; `ingress` (false) lets the driver
render the flows to its cloud VMs into the provider's firewall,
`provider_ingress(site, provider)`), `hosted-ldap` `{uri, users?, groups?,
id_range: {first, last}, admin_email?}` (`users`, `groups`: `ou=Users` and `ou=Groups` under the
base domain's `dc` labels where none is stated; `admin_email`: the admin the people playbooks and the
estate lookup act as, `admin@<base domain>` where none is stated, with the slot `provider/<name>/admin-key`; a person's one address there is
`<given>.<family>@<base domain>`, set by `identity.onboard`, and `name_alias` of earlier releases is refused) (a hosted directory: `ldaps://` URI, user and group search
bases, the uids onboarding allocates from 1000 up (a group's number is the provider's); it makes the site's backend
`hosted-ldap`, refused beside a directory service; one per site), `oidc-issuer` `{issuer,
groups_api?, admin_email?, group_domain?}` (an external issuer in place of an `idp`
service, refused beside one; `groups_api: google` with the admin the group lookup acts
as and the groups' mail domain, each the base domain's derivation where none is stated, where the ID token carries no groups;
`doc/model/idp.md#an-external-issuer`), `smtp-relay` `{host, port, tls, user?}` (the site's one mail relay,
at most one; `tls` `starttls`, `implicit` (port 465) or `none`; with `user` the slot
`provider/<name>/password`, and `tls: none` is refused; `doc/model/operations.md#the-mail-relay`), `secrets` (`{type, routes?}`: the provider type
of the site's secret store, and `routes`, ref prefix -> the provider type
that holds the refs under it; `doc/secret-store/providers.md`) and
`shared_slots` (slot key -> one `site/...` ref every entity's slot of that
key points at) and `controller` (where the controller runs: a source group
or `{segment: <name>}`, required while the reserved group `admin-sources`
has members and lying inside them; `connection` checks the rules from it) and
`search` (domains a short name is also tried in, whole names after the segments' zones and
the base domain, for a domain that is no segment's zone) and `site_roles` (a relative path
to the collections directory the sites of one repository share, in place of the site's own
`collections/`; `doc/model/site-roles.md`) and `policy` (`{mode?, kinds?}`: how the
implicit (derived) flows of a kind apply; `mode` `auto`, `check` or `manual`, absent:
each kind's product default, `derived.DEFAULT_MODES`; `kinds` a kind (a derived flow's origin, `derived.KINDS`) -> its mode where it differs;
`dhcp` and `egress` are always auto; an unknown kind or mode is refused;
`doc/model/policy.md#policy-modes`). The site has no name prefix: paths, unit, metric and
environment names are the product's own (`fundament_host.names`)
and class tags live in the site's export namespace.

### segments.yml

Segment name -> `{prefix, role, prefix6?, vlan?, gateway?, zone?,
interface_prefix?, dhcp?, pool?, gateway6?, search?, members?, egress?, masquerade?,
portal?, gateway_access?, slaac?, note?}` (`members`: a `vpn` segment's identity group,
`people.yml`). A segment is an address plan and what holds at its gateway (`egress`,
`masquerade`, `portal`, `gateway_access`, described under [policy.yml](#policyyml)); what
runs on it is a service. `search` lists the zones (of segments) a short name is tried in. `gateway6` is the segment's IPv6 router where the hex-octet
rule does not give it: link-local (reached on the attachment's own interface)
or an address in `prefix6`; it wins over the derived address everywhere an
IPv6 gateway is rendered. A static address without a segment of its own (a host-only
bridge, a transfer link) is a one-row segment of role `backend`.
An address is (segment, index): the index counts from the prefix's network
address, so index 0 (the network address) and the last index (the
broadcast) are refused. `role` is exactly one of `management`, `internal`,
`guest`, `backend`, `vpn`, `public`, `node-tunnel` (`cloud.yml`); code
selects segments by role, never by name. A VPN pool is a segment with role
`vpn`; public addresses are a segment with role `public`. `gateway` is the gateway's index. `zone` is a
label under the base domain; a segment without one carries no names.
`interface_prefix` names a host's default interface on the segment (`lan`
gives `lan0`). `dhcp` says the segment has a pool; who serves it is a
service (below). `pool: {provider, first, last}` says a device of the site
leases that index range instead: no DHCP service, no attachment inside the
range, never together with `dhcp`. `slaac: true` says the segment's router (a
device or an appliance the product does not configure for it) announces prefixes by
router advertisement and hosts on it autoconfigure: their interfaces on it accept the
advertisements (`accept_ra` below); with `prefix6` the static address and the announced
one coexist. IPv6 follows the hex-octet rule: the last IPv4 octet is
written as the hex digits of the interface id (`.66` is `::66`), so a
segment with `prefix6` needs an IPv4 prefix of /24 or longer. Prefixes and
VLANs must not overlap.

### `attachments/<segment>.yml`

Index -> `{owner, interface?, static?, plain?, retired?, ipv6?, mac?}`. A key
written twice is refused (the YAML reader keeps the last silently). `owner`
is a host; `interface` one of its interfaces (the segment's default where
left out; `bmc` is the BMC's own NIC, named `<owner>-bmc`). `static`: the
owner configures the address itself. `plain`: the name also lives on the
base domain. `retired`: the index is kept so it is not handed out again.
`ipv6: false` drops IPv6; `ipv6: "::a"` sets the interface id. `mac` only
for an owner without an interfaces table (a device). One owner:interface
per segment; a row on a segment with a pool needs a MAC unless it is static
or retired. The row at the gateway index is the segment's router; when its
owner is an `appliance`, traffic between segments crosses it.

### `hosts/<host>.yml`

`kind` (`machine`, `container`, `vm`, `appliance`, `device`, `cloud_vm`),
`classes`, `hardware` (a catalogue profile), `interfaces`, `names`, for a
container or VM `placement`, `note` ([notes](../doc/model/index.md#notes-on-entries)), and:

- `routes`: list of `{prefix, gateway}`; the gateway lies on one of the
  host's segments.
- `default_route`: the segment whose gateway carries the default route;
  required when the host holds static attachments on two segments with a
  gateway. Without it the default leaves through the uplink's lease, else
  through the one static attachment behind a gateway.
- `accept_ra` (default true): the interface carrying the management
  attachment and each carrying an attachment on a `slaac` segment accept
  router advertisements and autoconfigure, no other; false turns all off.
- `passthrough`: PCI addresses (`0000:41:00.0`, every function) guests may
  own; machines only.
- `kernel_hold`: `{series, reason}`: the kernel series the host stays on.
- `console`: `{via}`: the site host whose serial port this host's console
  hangs on; recorded, rendered by nothing.
- `resolver`: the DNS service the host uses, a `dns` service or a `mesh`
  provider with `dns` it peers in; also on a class (the host's wins, then its
  declared classes', then its implied ones'). None: every `dns` service it
  reaches. A choice it cannot reach is refused at load
  ([../doc/model/services.md](../doc/model/services.md#resolvers-and-time-servers)).
- `realm`: `{name?, reenrol?}`, on a realm member or a directory server only:
  `name` the host's whole name in the realm where it is not the derived one
  (`../doc/model/people.md#realms-domain`), unique; `reenrol: true` lets base and
  the client rename a host the keytab holds under another principal (unenrol,
  join again) instead of refusing it.
- `kernel`: `{flavour, isolated_cpus, cmdline: {add, remove}}`: what the host boots; also on a class
  (`flavour`, `cmdline`), a CPU row (`isolated_cpus`, `cmdline`) and a hardware row (`cmdline`).
- `network_managed` (default true): false leaves a cold spare's installer
  network alone.
- `subscription` (default false): the host is a Proxmox node that holds a subscription; its key is the
  host's slot `proxmox-subscription`, imported, and the node reads the enterprise repository instead of
  `pve-no-subscription` (`../doc/virt.md#a-subscription`). Refused on a host that runs no
  `fundament.virt.proxmox` row. No site states it until it has bought one.
- `roaming_uplink`: `{wired, wireless, away}`, on a travelling Proxmox node: its egress uplink is
  whatever appears at a venue, taken on site by `fundament.network.roaming_uplink`, never a model
  value per venue. `wired` (false): any USB Ethernet port or tether but the home ports;
  `wireless` (false): any radio, its network joined on site; `away` (false): the one Ethernet port
  beneath the default route's bridge leaves the bridge and is taken like any USB port. Refused on
  a host whose `/etc/network/interfaces` is not `fundament.virt.proxmox`'s (no hypervisor, or
  `network_managed: false`), where the default route's bridge carries a guest port, with neither
  kind, and with `away` where that bridge is over no single Ethernet port of the table.
- `disposable` (default false): rebuilt rather than repaired; converged
  without a confirmation.
- `outbound: fenced` (host or class; absent: open): the host's outbound default is drop and it
  may open what a rendered flow from it states (`policy.flows_from`, `policy.outbound`); a flow
  to `internet` takes `ports`; `egress-<segment>` is not in the set.
- `bios`: the host's BIOS policy, keys `boot_mode`, `secure_boot`,
  `virtualization`, `iommu`, `sriov`, `hyperthreading`, `c_states`,
  `power_on_ac`, `wake_on_lan`, `pxe_boot`, `tpm`; needs `hardware`, and
  never contradicts the profile's required settings.
- `params`: `<role>.<option>` -> value, one host's deviation from its classes
  and hardware: any option of a role that no binding or secret slot writes.
- `login`: `{user, become, requiretty}` (`become`: `none`, `sudo`, `sudo-password`;
  `requiretty`: true, default false, for a target whose sudo needs a terminal, so that its
  site roles' inner run does not pipeline) and `reach`:
  `{via: <host>}`: a play target outside the converge (no `managed` class)
  with a login the product does not own, reached through a carrier host
  (`reach` needs `login`). A carrier that is structurally wrong is refused by
  name: the host itself, a carrier with `reach` of its own (a chain, or a
  cycle), one holding no segment of the target (the hop lands on a shared
  one; no fallback to another address). A carrier reached through its node
  by `pct` (no ssh hop) or without a derivable connection depends on the
  flows: the target is a check finding, unreachable and
  projected without a jump, and the site loads.
  `sudo-password` derives the host slot `become-password` (gate `stop`).
- `serial`, `board_serial`: the vendor's carton serial (the factory login's
  key; a carton with a host is adopted) and the board's, quoted; written by
  `fundament adopt`.
- `parked` (false): kept in the model, reached by no converge. A parked host
  is in the inventory group `parked` only, has no tier, role list or hubs,
  is no provider of a class-provided service and in no derived host set, and
  a declared flow from it is refused.
- `planned` (false): in the model and every derived set, not installed yet. Its services,
  flows, addresses and role list derive as for a managed host, so the rules other hosts render
  for it and `policy.lock` do not change when it is installed; no run reaches it. It is in the
  inventory group `planned` only. A `--limit` naming it is refused. Removing the word installs
  it. Not with `parked`, never a device, and a host reached through a planned one is planned too
  ([../doc/model/inventory.md#planned-hosts](../doc/model/inventory.md#planned-hosts)).
- `part`: the part of the site the host belongs to, a file of `parts/`: the
  site's load leaves the host out, that part's load takes it
  ([A part of a site](#a-part-of-a-site)).

- `interfaces`: list of `{name, type, ...}`. A bridge of a parent may say `carries:
  <segment>`: it bridges the segment for guests, the parent holding no address, name or rule
  there. `type` is `ethernet`, `bond`,
  `bridge`, `vlan`, `wireguard`, `ipsec` or `wireless`. A `wireguard` or `ipsec`
  interface is a tunnel the host dials itself: no NIC, no MAC; on an appliance
  it carries a `key` (an `ipsec` one may take `enc0`, OPNsense's IPsec group) and is a VPN
  segment's gateway row, on a guest its node
  bridges nothing for it. A bond lists its `members`,
  pins its MAC (member 0's; not on an appliance without `placement`, whose interfaces no
  renderer writes) and may set `mode` (`802.3ad`, `active-backup`,
  `balance-xor`, `balance-rr`, `broadcast`, `balance-tlb`, `balance-alb`)
  and `primary` (a member). A vlan names its `parent` and takes its MAC. An
  interface that is a port of a bridge names the `bridge`; the bridge takes
  the MAC of its first port; a bridge no interface names has no port.
  `mac`, or `match` where nobody has read the MAC (`{driver, wireless?}` for
  a radio, `{original_name}` as the last resort; not both). MACs are unique
  across the site; quote them, YAML reads `12:34:56:...` as a number.
  Optional: `description`, `mtu`, `dhcp` (the port leases IPv4 itself,
  optional at boot), `coalesce` (`{rx_usecs, tx_usecs}`), `uplink` (needed
  only on a host that leases on two segments), `role` (`field` or
  `test-pair`, only on an interface no attachment uses), `sealed` (false; on a `field`
  interface with an isolated foreign device behind it: a flow to the class's field
  interfaces passes it by, see doc/model/policy.md), `far_end`
  (`{switch, port, bundle?}`, the switch a `device` or `appliance`), `key`
  (an appliance's `wan`, `lan` or `opt<N>`, unique; NIC order is list
  order) and on a `wireguard` interface `listen_port` and `peers` (`[{host,
  allowed: [segment | {host, segment}], endpoint?: {segment} | {name}, keepalive?}]`: the
  peer host has a wireguard interface, `allowed` segments route to it, and a
  `{host, segment}` entry that host's one address there, `endpoint` is the
  segment it is dialled on, or `{name}`, one of its public names, `<name>.<base domain>`, for a
  peer that is a cloud VM, whose address is the provider's and no model value). `allowed` is a route, never a pass: on an
  appliance it lets flows toward a segment behind the peer cross it, and
  derives nothing back. On a converged host the role `wireguard` renders the interface from
  its attachments and these peers, with the key slot `host/<host>/wireguard-<name>` and the peer's
  public half `public/host/<peer>/wireguard-<name>.pub`; an interface with neither a peer nor a
  `listen_port` is refused ([../doc/network.md](../doc/network.md#tunnels)).
  An interface the site holds no address for needs no row and no field; the host page lists
  it in its Addresses with how it gets one (`fundament_model.address_source`): `dhcp` for a
  port with `dhcp: true` or the one marked `uplink`, `provider-assigned, not known to the
  site` for an `ethernet` port of a `cloud_vm` no attachment uses. A port with a `role` or a
  `static` address, and any other type, is not listed. The converge writes nothing for such a
  port: no model-driven netplan or interfaces writer runs on a `cloud_vm`, so the provider's
  configuration stays as the image brought it.
- `names`: list of `{name, at?, retired?, public?, zoned?}`: extra names under the
  base domain, or under the attachment's zone where `zoned`, at one of the host's
  attachments: the one `at` names, else its only one on a segment with `dhcp`.
  `retired` keeps a name so nobody takes it; nobody answers it. `public` marks a name
  at a `public` segment that is also a public record; on a `cloud_vm` it is the
  provider's address, at no attachment.
- `os`: an OS definition's key; a host with `managed` states it or takes `site.yml`
  `default_os`, and with neither it is refused; optional on any other, where it is
  checked, no gate reads it and the default is not given.
- `placement`: `{parent, vmid, chassis?, storage?, efi_storage?, image?,
  ...}`; the parent is a machine or a cloud VM of a class with `guests` and holds an
  attachment on every segment the guest is on (the bridge); vmids are
  unique per site. `chassis` keys are whole numbers in fixed units:
  `memory` and `swap` in MiB, `disk` in GiB, `vcpus` a count; `onboot` is
  true or false (left out: true); `startup` is `{order, up?, down?}`.
  `storage` and `efi_storage` name storages of `virt.yml` the parent is a
  node of; `image` an image there (a container takes the kind its parent's
  manager boots: a `template` on a Proxmox node, an `incus-image` on an Incus host; a VM
  any other kind), on a managed guest one carrying the guest's `os`; left out, a
  managed guest takes the one image of its `os` and kind, none or several
  refused, and an unmanaged guest has no image. A VM takes `firmware` (`efi`), `secure_boot` (false; the
  image must boot with it), `machine` (`q35` or `i440fx`), `cpu` (`host`),
  `cpu_affinity` (a core set like `0-7,16-23`), `balloon` (true), `agent`
  (true), `serial` (false), `pci` (a subset of the parent's
  `passthrough`), `pci_primary` (one of them) and `usb` (`vendor:product`).
  A container takes `unprivileged` (true), `features`, `devices` (`tun`,
  `autofs`, `fuse`, `kvm`) and `idmap` (`[{type: uid|gid, inside, outside,
  count}]`, only on an unprivileged container, and then the whole map: each of `uid` and `gid`
  covers the ids 0-65535 inside, no two rows of a type overlap inside or on the node, and a row
  ends at 4294967294 at most; see [../doc/virt.md#an-id-map](../doc/virt.md#an-id-map)). A key of
  the other kind is refused.

### names.yml

`pools` (pool -> the ordered names a new machine draws from), `default` (the
pool `fundament names next` and `adopt` draw from; else the first) and
`retired` (`[{name, went_to}]`). A name in two pools, a name retired twice and
a default that is no pool are refused. In use and parked derive from
`hosts/`: a host file is in use, one with `parked: true` parked; neither is
free, nor is a retired name ([../doc/enroll.md#names](../doc/enroll.md#names)).

### services.yml

Service name -> `{type, provided_by, segments?, endpoints?, exposure?, tls?,
monitoring?, units?, params?, forwards?, publish?, backup?, secrets?, note?}`. `params` binds the type's
parameters. `provided_by` is `{host: <name>}` or `{class: <name>}`; a class
must have at least one host. Endpoints come from the type;
`endpoints` overrides one by name (`port`, `proto`, `segments`, `icmp_types`) or adds one.
`segments` are the segments every endpoint is reached on; an endpoint
without segments listens on every address of its provider. `exposure` is
`{segment, index}`: the row on a `public` segment the service is reached at
from outside. `tls` and `publish` are below (Publications and TLS). `backup` names the
entry of [backups.yml](#backupsyml) that takes the service as its source; `secrets`
points a slot of the service at another ref
([../doc/model/secrets.md#pointers](../doc/model/secrets.md#pointers)). `monitoring`
overrides the type's block (`via`: the segments a scraper reaches providers
on, in preference order) or switches it off with `false`.

DHCP and network boot are services, never segment flags. Every segment with
a pool has exactly one provider of a `leases` type with an endpoint on it,
and a segment without a pool has none; at most one provider of a
`boot_files` type per segment, and only on a segment with a pool. Such
endpoints name their segments. `dhcp_options(site, segment)` derives the
servers, router, domain name, next server and boot files, the search list
and the resolvers and time servers a client there uses.

`forwards`: list of `{endpoint, via, segment, from, port?}`: the endpoint (one
port) published on host `via`'s address on `segment` by DNAT, on `port`
(the endpoint's own by default), for `from`: `{segment: <name>}`, `{foreign:
<name>}`, a source group by name, a list of these, or `any` alone; `via` is not a
provider (an appliance may remap its own endpoint to another port on a segment it provides
it on), and the port is
free there: no endpoint `via` provides on `segment` and no other forward
takes the same protocol and port. `segment` may be a list on an appliance: the
first holds the published address, every further segment takes the same address
and port on its own interface (the free-port rule holds on each). A declared flow
to the service also reaches a non-appliance forward's published address. The source
arrives at the provider as itself only where `via` keeps it: a hypervisor node
masquerades every forward (its address on the target's segment), an appliance translates
into a tunnel (`doc/model/policy.md`, NAT). This is
distinct from `exposure`, which is an address on a public segment.

Product types and what a binding sets: `dhcp` (`reservations`,
`owns_subnets`, both true), `pxe`, `dns` (`suffixes`: extra domains a host's FQDN label
and every other name's relative part answer under; `upstreams`: what a
provider host itself asks), `ntp` (`upstream`: the external sources),
`syslog` (endpoints `plain` and `tls`; `transport` is `plain-tcp`, `tls`
or `pull`, required, no default), `identity` (`restored_copy`, false; its
`directory: {users, groups, roles?}` block, the user and group containers under the
base DN and the role scaffolds a bind account's `rbac_role` takes (the
product's: `read-only`), makes a provider the site's directory), `idp` (below),
`nfs`, `smb` (`exports: smb`, `workgroup`; the person slot
`smb-password/{service}`), `qnetd`, `reverse-proxy` (`redirects`; `proxy:
true`), `acme-issuer` (no endpoint), `static-site` (`sites`),
`alerting`, `dashboards`, `log-store`, `log-source` (`directory`,
`include`), `mesh-peer` (`provider`, a `mesh` provider of `site.yml`;
`routing`, false), `firewall-gui` (the appliance's GUI port, set by
endpoint override), `ssh-bastion`, `node-exporter`, `prometheus`, `dns-zone` (`zone`, `source`,
`account`, `interval`, `ttl`, `records`; [../doc/network.md#dynamic-zones](../doc/network.md#dynamic-zones)),
`media-relay`, `http-app`, `ikev2` and `wireguard` (the appliance's own listeners,
on an uplink it may not gateway; `ikev2` carries ESP, and may be a managed Linux host's, which
gateways the site's vpn pools on an `ipsec` interface of its own:
[../doc/network.md#the-ikev2-responder-of-a-linux-host](../doc/network.md#the-ikev2-responder-of-a-linux-host)), `cloud-booking` (an estate's booking service),
`node-anchor` (endpoint `wireguard`; its command account `anchor-sync`, called
by the `cloud-booking` providers, runs the reconciler with the grant
`anchor-apply`).

Names. A segment's `search` (default its own zone) gives the search list,
each zone under the base domain and the base domain last:
`search_list(site, segment)` feeds `resolv.conf` and DHCP option 119 alike.
`resolvers(site, host)` and `time_servers(site, host)` are the `dns` and
`ntp` providers on the host's own segments, else each provider's address on
its endpoint segments (reached through a router). `names()` carries the
retired and public flags and every name again under each `dns` suffix.

Publications and TLS. A binding's `tls` is `none`, `acme`, `internal-ca`,
`provider` (the hosting provider issues; the product only probes) or
`{mode: acme, delivery: self}` (the service issues for itself). An ACME
certificate's delivery derives otherwise: `share` for a guest of the
issuer's node (the issuer's store dataset, the `acme-issuer` parameter
`store`, is mounted read-only into it), `push` everywhere else. `publish`
is a list of `{names, via, auth, aliases?, path?, endpoint?, upstream_tls?,
rate_limit?, locations?, listen?, hidden?, default?, port?}`: `names` relative to
the base domain, canonical first; `aliases` redirect to it; `via` a
`reverse-proxy` service or `self`; `endpoint` the upstream (default
`http`); `upstream_tls` `none` (the default), `plain`, `internal-ca` or `insecure`; `auth` is
required: `none` (only on a type with `own_auth` or with `listen`),
`{oidc: {groups}}`, `{basic: {slot}}` or `{network: {segments, foreign, mesh}}`
(segments of the site, foreign rows of `policy.yml`, `mesh` providers that state a `prefix`,
at least one);
`rate_limit` `general` or `auth`; `locations` `[{path, return}]`; `listen`
binds to the proxy's address on a segment; `default` marks a single-purpose
proxy; `port` the proxy serves this publication on instead of its `https`
endpoint's, only through a proxy, with `listen` and `auth: network`, on no
port an endpoint of the proxy holds, and one listen segment per port of a
proxy (the pass from the network sources derives, kind `publication`). An
upstream with `upstream_tls: none` runs only across a backend segment or on the proxy
itself; `plain` says the segment carries it in clear and the site accepts that. Type flags: `proxy` (fronts publications: a `via` names a service of
such a type, the product's `reverse-proxy` or a site's own), `resolver` (a resolver of the
site: the contract of the product's `dns`, which carries it; the product installs Unbound only
for `dns`; offers 53 on udp and tcp), `own_auth`
(authenticates its own users), `trusts_proxy` (reads the forwarded headers),
`tls_front` (serves plain HTTP: published only `via` a proxy service, never
`self`, and a declared `allow` flow from a foreign row or `any` to it is refused
at load, naming the publication to write), `private_endpoints` (endpoints never
published and never opened to a foreign source; the `idp` type's `management`),
`client_endpoints` (the endpoints a consumer relation reaches, the realm's members at the
directory; absent: every endpoint),
`oidc_gate` (gates an `auth: oidc` publication on its serving host; the
proxy adds no authentication), `certificate: {key, chain, reload}` (where a
provider's server reads a pushed or site-CA certificate, and what reloads),
`agents` (offers actions to agents: the type's name, `[a-z][a-z0-9-]*`, is the
service's name on the wire, a host provides at most one service of it, and a
binding names its `groups`;
[../doc/model/approvals.md](../doc/model/approvals.md)). A type's `publish_defaults:
{locations?, rate_limit?: {paths, class}, root_redirect?, listen_only?:
[path]}` applies to every publication of it unless the publication says
otherwise: its locations where the publication names no such path, each
`listen_only` path answered 404 on a publication bound to no segment, the
rate class per path, the root redirect. A proxy's `redirects`
parameter (name -> target) and a static site's `sites` (name -> `{auth,
target?, keep_releases?}`, `target` a `web-hosting` provider) are typed
parameters.

What publications contribute: every published name, alias and proxy
redirect name (keys and targets are names; a target is published through
the same proxy) answers at the proxy's address (`names()`), and, where the proxy (or the self-publishing
service) has an `exposure`, is a public record at that address; the proxy
reaches each upstream by a derived flow (`proxy-<proxy>-<service>`).
`publications(site, proxy)` (names, routes with the resolved upstream URL,
auth, listen address, the type's default locations, rate paths and root
redirect), `certificates(site)` (per consumer host: primary,
SANs with every alias and redirect, delivery, issuer, units),
`public_records(site)` (an estate's anchor endpoint as a record with no value
and `dynamic: <host>`, which the public-dns driver fills). A command account
`at: push-consumers` lives on the hosts a
certificate is pushed to.

### The identity provider

The product's `idp` type (endpoints `http`, `management`; `own_auth`,
`trusts_proxy`, tier `identity`; service slots `db-password`,
`admin-password`, `bootstrap-password`; the bind account `idp-bind`; a
restore block, an observability block, `publish_defaults` keeping `/admin`
off a public publication and `/realms` in the `auth` rate class). Binding
params: `realm` (the application realm, not the Kerberos one), `browser_flow`
(`passkey-only` or `password`, required), `recovery_group` (required with
`passkey-only`: an entitlement group in no access rule that no person
profile seeds; `idp_recovery_group(site)`), records `webauthn` (`rp_id`
required: the IdP's public name or a parent of it; `display_name`,
`algorithms`, `user_verification`, `attestation`, `resident_key`,
`attachment` with the engine's defaults), `sessions` (`max`, `idle`,
required), `offline_max` (required), `brute_force`, `password_policy`,
`events`, `federation` (seconds; timeouts always set). The type's `clients:
{reserved, service_account_roles}` block is product data: the engine's
built-in client ids, which no declared or derived client may take (the
converge would stamp and later delete the built-in), and the
realm-management roles an `sso` service account may hold (reads only). The
recovery group holds no grant. An `idp` needs a public publication and a
directory to federate (a site with local users is
refused); one per site.

A type's `sso` block: `{protocol: oidc, callback, backchannel_logout,
logout_return?, groups = false, group_params = [], public = false,
service_account?: {roles}, wildcard_redirect = false, session_revoke?: {by:
mail|login}, own_idp_only = false}`; `session_revoke` is stated exactly where
`backchannel_logout` is false (the offboard ends sessions by one of them); a
`service_account` needs a confidential client (`public` refused beside it)
and its roles come from the `idp` type's `service_account_roles`; an
`own_idp_only` type signs in at the product's IdP alone and derives no client
under an external issuer.
`identity.yml relying_parties: name -> {protocol: saml|oidc, client_id,
attributes: [{name, source}], groups: [group] | all, redirect_uris?, acs?,
entity_id?, name_id?, signed_requests = false}`: a SAML party states `acs`
and `entity_id`, an OIDC party `redirect_uris` (required) and none of the
SAML keys; every `acs` and redirect URI is an https URL. The external party
issues its id.

`idp_clients(site)` derives every client the IdP carries, each with the
product marker `fundament.managed` (`entities.MANAGED_MARKER`): a gate per
service with an `auth: oidc` publication (redirects to each published name's
`/oauth2/callback`), a client per service of a type with `sso` (its first
publication's canonical name and path with the type's callback, or `/*`
where the type allows a wildcard), one per portal with `sso`
(`portal-<segment>`), one per relying party. A gate's and an `sso` client's
name is its id under the site's own IdP; under an external issuer the id is
the stored one (`client_id_ref(site, service)`, a client's `id_ref`), and no
`site.yml` or `services.yml` key states it. Refused: two clients of one id,
an `auth: oidc` publication on a site without an IdP, an `sso` service
without a publication, a wildcard where no type declares one. Without an IdP
no client derives. `idp_issuer(site)` (`https://<public name>/realms/<realm>`
and the account console), `idp_federation(site)` (the directory's LDAPS URL,
base, user and group DNs, the bind account and its password ref, the group
list), `idp_noninteractive(site)` (every account). Derived flows:
`idp-federation` (the IdP to the directory's `ldaps`) and `oidc-<service>`
(each confidential client's host to the IdP's public front, the proxy that
publishes it). Slot entities `client` (`service/<s>/oidc-client-secret`,
token, per confidential `sso` service and per gating proxy; imported under an
external issuer), `client-id` (`service/<s>/oidc-client-id`, text, imported,
per `sso` service and per gating proxy, under an external issuer only),
`portal` (`site/portal/<segment>/oidc-client-secret`) and `relying-party`
(`site/relying-party/<name>/client-secret`, an OIDC party's, imported), while
the site has an issuer.

### dns-records.yml

`{records: [{name, type, values, ttl?, prio?, mode?}], remove: [{name,
type, values?}]}`: the declared records of the public zone beside the derived
ones, and the withdrawn ones. The record set is reconciled additively; only
`remove` deletes, and only where the `public-dns` provider sets
`deletes: true`.

`mode` is `single` (the value replaces what stands at the name and type) or
`multi` (it stands beside it). Absent: TXT, MX, CAA, SRV and NS and a record
with several values are multi, the rest single. `single` with a second stated
value at that name and type is refused.

A `remove` row without `values` withdraws everything at its name and type.
With `values` (TXT, MX, CAA, SRV, NS) it withdraws only those and may stand
beside a stated record of the same name and type; an MX or SRV value without a
priority names it at every priority. The load refuses a row that withdraws
what the model states, derived records included: the whole of a stated name
and type, or a value both stated and withdrawn.

### policy.yml

`groups`: name -> `{segments?, hosts?, groups?, note?}` (a VPN pool is a segment;
`any` is reserved for every address, `site` for the catalogue's `from:
site`). `admin-sources` is a reserved name the
product reads (trusted admin sources: the jail's ignore list, the
connection projection); its members are the site's. `foreign`: name ->
`{prefix | prefixes, description?}`, IPv4 or IPv6 prefixes that are no segment of the
site; they may overlap one. `flows`: name ->
`{from, to, action, log?, order?, description?, category?, at?, ports?, note?}`. `from` is a
group name, `{segment: <name>}`, `{host: <name>}` (every address of the host), `{host:
<name>, segment: <name>}` (its address on that segment alone), `{class: <name>}` (every
address of every host with the class, implied ones followed), `{foreign: <name>}` or
`{portal: <segment>}` (the clients the segment's captive portal signed in; router only);
`to` is `{service:
<name>, hosts?, endpoints?, segments?}` (the service narrowed to some of its providers,
endpoints and the segments they are reached on), `{segment: <name>}`, `internet` (every address outside the site's
prefixes), `{foreign: <name>}`, `{interface: {host, name}}` (a host's port, attached or not),
`{multicast: <group address>}` (on the source's own segment) or `{fqdn: <name>}` (a host
name the appliance resolves); the last two render on the appliance only;
`at` lists where the flow renders, `router` and `host` (default both); `ports`, on a flow to a
segment, a foreign row, a multicast group or a host name, is a list of `{proto, port?,
icmp_types?}` (default every port);
`action` is `allow`, `deny` (drop silently) or `reject` (answer); `order` is
`early`, `normal` or `late`; `category` labels the flow for generated
diagrams. `command_callers`: command account -> a group name or `{segment:
<name>}`, the callers of an account an active catalogue entry declares
`from: site`; it lies inside `admin-sources` (as the controller does), and
a key naming no such account is refused. An account `from: site` the site
names no callers for is inactive: no host carries it, no flow and no slot
derive. `implicit_off`: a list of derived flow names that render nowhere, in every
mode; a name no derived flow carries is a check finding.

Segment attributes the rules read: `egress: allow|deny`, the routed
segment's default toward the internet, required on every segment an
appliance gateways and refused elsewhere (no product default; `egress(site,
segment)`); `allow` derives the segment's flow to the internet
(`egress-<segment>`, after every other flow, so the forward filter carries
its internet term), `deny` derives none; `masquerade` on a `backend` segment: its gateway host NATs it
out of its default route, the one NAT mechanism (`nat(site, host)`, which
also lists the forwards naming the host); `portal: {zone, template, zone_id?,
landing?, sso?: {origin?, logout_return?, port?, groups?}}` on a `guest` segment, the captive portal that gates
it (with `sso` it logs guests in at the IdP, one client per portal; its `origin` is
`https://<zone>.<base domain>[:port]` and `logout_return` the origin with `/?do=logout` where none is
stated, `doc/model/names.md#one-domain`); `gateway_access: false`
on a routed segment takes away the rules that let its clients reach their gateway's resolver,
time server and echo unasked. An ICMP endpoint takes
`icmp_types` (Aerleon's names: `echo-request`, `destination-unreachable`,
...).

The model derives flows no site writes: every pool's clients to their DHCP
server and boot provider (`dhcp-<segment>-<provider>`,
`pxe-<segment>-<provider>`), every segment's hosts to the `dns` and `ntp`
providers serving on it (`dns-<segment>-<provider>`,
`ntp-<segment>-<provider>`; one flow per provider host, so two providers
never merge into one set), and the
metrics server (a `prometheus` provider) to every scrape target
(`scrape-<host>-<service>`), and every `egress: allow` segment to the
internet (`egress-<segment>`, last). They are `allow` in `normal`, after the
declared flows, carry their `origin`, and narrow their target to the
providers, endpoints and segments they need. A declared flow named like a
derived one is refused. A declared `allow` whose effective rules
(its source prefixes, destinations, protocols, ports and ICMP types, a
group alias counted as its members) all lie within one derived flow's and
that has the same effect (order class `normal` and no `log`) is a twin: it loads
and is a check finding naming the derived flow; an equal twin takes the derived
flow's place, a narrower one renders beside it. A command
account's caller flow is never such a twin: it admits a forced command,
the declared flow a session. A narrower
allow with `log: true` or another class loads and renders beside the
derived flow, and so does a deny (an `early` deny carves an exception from
`egress: allow`). Effective rules are what the rule layer renders, per family: a service
target is its providers' addresses on its endpoints, a segment target the
segment's prefixes on every port, an interface target its addresses (or
the interface alone), the internet every address outside the site. So a
declared flow to a segment holds a derived flow to a provider whose
address lies in that segment, and an ICMP rule narrowed to some types never
holds one that admits all. A broader
declared `allow` (not `late`) loads and covers the derived flows it holds
whole: the rule layer and the export skip them, so the declared flow
renders alone; a DHCP flow, whose broadcast rule is more than its atoms,
is always rendered. `all_flows(site)` lists every declared and derived
flow, for every consumer (reboot dependents among them);
`rendered_flows(site)` is what `flows_to`, `flows_between_segments` and
the Aerleon export render. The DHCP flow states the protocol (DHCPv4): beside the unicast
renewal from the segment's prefix, its server's rule set holds two
broadcasts to `255.255.255.255/32` on the server's interface on the
segment: a client without a lease, from `0.0.0.0/32` (`Rule.broadcast`
`init`; Aerleon `<flow>-broadcast-udp` over the sets `unspecified` and
`broadcast`), and a rebinding client, from the segment's prefix
(`rebind`; `<flow>-rebind-udp`); no IPv6 rule. PXE needs no such term:
TFTP after the offer is unicast to the boot provider's address.

A flow becomes rules, one per address family and (protocol, ports, ICMP
types): `flows_to(site, host)` gives the host's inbound set (flows to a
service it provides, narrowed to its endpoints, flows to a segment it is on,
and flows to one of its interfaces, which set `Rule.interface` and match
the interface's addresses or, without one, the interface alone); a guest's
set is the same. `flows_from(site, host)` is a fenced host's outbound set, read from the
same flows at their source. `flows_between_segments` gives the appliance's set (only
traffic that enters one routed segment and leaves into another, or leaves
for the internet, keyed by the ingress segment). Rules sort by order class,
then deny and reject before allow, then the order the flows are written in; a
`late` deny or reject that overlaps a derived allow sorts in the derived flows'
class, ahead of it.
A family without a source address yields no rule; ICMP rules exist in IPv4
only, ICMPv6 rules in IPv6 only. A rule to the internet carries the site's
prefixes as `exclude`.

`aerleon_export(site, targets)` turns these rules into Aerleon's YAML
structures: networks per segment, host, source group and service; services
per site service and protocol (ranges kept); one input policy per host the
flows reach and one forward policy per appliance, with one filter per
address family and one term per flow, protocol and ingress segment, in our
order, the flow description as the comment. A derived flow's term names a
network and service set of its own (`flow-<name>`); the internet is
`internet` with `site` as `destination-exclude`; a flow to an interface
matches `source-interface` on the host. `targets` maps `input` and
`forward` to Aerleon header targets (default nftables). 

### identity.yml

- `realm`: `{ticket: {max_life, max_renew}, reauth_after?, auth_types?,
  default_shell?, cert_profiles?, id_range?, hbac?, domain?}`; `domain`, the
  domain of a member the realm reaches on a segment without a zone
  (`../doc/model/people.md#realms-domain`); durations like `18h`, `7d`;
  `reauth_after` defaults to `max_life`, `auth_types` to `[password,
  passkey]`, `default_shell` to `/bin/bash`; `cert_profiles`: name -> `{id,
  description, display_name?, eku?, acl?, requires_group?}`; `hbac` is
  `enforced` or `allow-all`, required on a directory site with no default:
  the identity converge sets the directory's built-in allow-all rule to match
  and asserts it; `allow-all` beside a person profile whose role group no access rule
  names is refused, and so is `enforced` while a realm member (a host whose
  classes carry the directory client) is named by no access entry, `all`
  included: the message lists the members (the converge preflight checks
  the live rules). `hbac` on a site without a directory is refused.
  Required on a site with a directory. The realm's name is `site.yml`'s `realm`.
  `id_range: {first, last}` is the range the directory allocates uids and
  gids from (a site value): required on a site with a directory, refused
  on one without; `first` is 1000 or above (below lie the distribution's
  system ids); a pinned group `gid` or person `uid` outside it is
  refused. On a hosted directory it is the uids onboarding allocates and pins alone.
- `groups`: name -> `{tier, description?, watch?, gid?, holds?}` (`role`,
  `entitlement`, `builtin`). `watch`: membership is a security decision,
  reported and alerted on. `gid`: required for a group local users are in,
  a pin on a directory, refused on a hosted-ldap site (the provider's number is
  the group's) except for a booking estate's group, outside `id_range`. `holds` (a `role`'s): the groups of tier
  `entitlement` every holder of the role has
  ([doc/model/groups.md#what-a-role-holds](../doc/model/groups.md#what-a-role-holds)).
- `access`: class -> the role groups that may log in on its hosts; `all`
  is every joined host.
- `grants`: name -> `{description, group | account, commands, runas?,
  options?, hosts?}`: commands as absolute paths, or `[ALL]` alone (sudo's every
  command, listed by `fundament check` as a finding), `runas` (default `root`)
  a user or `any`, `options` sudo Defaults settings as they are rendered
  (`["!authenticate"]`; a tag such as `NOPASSWD` is refused), `hosts` classes or
  `infrastructure`, the derived hosts the site runs on (default every host). The
  active catalogue entries' `grants` blocks join them; a site grant named like one
  is refused.
- `accounts`: name -> `{kind, description?, display?, auth?, groups?,
  rbac_role?, shell?, pubkey? | pubkeys_from_group?, home?, unattended?, uid?,
  known_by?}`; `kind` is `bind`, `service` or `shared`; `auth` is `password`,
  `keytab`, `pubkey` or a list; `groups` are structural memberships only;
  `shell` defaults to `/sbin/nologin`; `home` is the account's home directory
  (a normalized absolute path below `/`, refused on a `bind` account);
  `rbac_role` only on a `bind` account, one of the directory type's `roles`.
  On a site without a directory a `service` or `shared`
  account is a local user: `uid` required (unique with the persons'), its
  groups with a gid. `known_by` (a `shared` account with `auth: password`)
  names the group that knows the password: `known_by(site, group)` gives the
  accounts a group knows; no run rotates them. A
  type or class may contribute an `accounts` block, merged like grants and
  active with its entry; a site account named like a contributed one, or one
  name from two entries, is refused. Every `password` or `keytab` auth has
  the account kind's row in `slots.yml` (`bind`: `password`, `service`:
  `keytab`, `shared`: `password`), and a pair without a row is refused;
  `pubkey` and an account without `auth` need no slot and load on both
  backends, except a `bind` account, which exists to bind with a password
  and says `auth: password`. `keytab` needs a directory to mint it.
- `entitlements`: name -> `{description, brings, hosts, group?}`, the site's
  own entitlement, or `{group?, limits?}` (at least one), which maps an active
  catalogue entitlement to a group of the site's (one of tier `entitlement`)
  and states the site's values for its limits, key by key over the product's
  (refused for one that brings no limits). `brings` is a non-empty list of
  effects, each a one-key mapping `{<kind>: <value>}` of the product's
  vocabulary: `right` (a right one product role delivers;
  `thread-scheduling`, by `fundament.workstation.player`) and `limits`
  (`{rtprio?, nice?, memlock?}`, at least one: rtprio 0 to 99, nice -20 to
  19, memlock KiB or `unlimited`; at most once per entitlement; by
  `fundament.linux.group_limits`); any other key is refused. `hosts` lists
  the classes whose hosts deliver the effects. `group` defaults to
  `ent-<name>`. A site row named like a catalogue entitlement with any other
  key than `group` and `limits` is refused, and so is a mapping of an
  inactive or unknown one. Every entitlement in force has its group among
  `groups`, of tier `entitlement`, standing for it alone; a group
  `ent-<name>` the site does not declare is derived (no gid), and a site
  states its gid by declaring the row. On a host where an effect is in force
  its delivering role must run, and one right comes from one entitlement;
  several may bring limits.
  `entitlements(site)`, `entitlement_effects(site, host)`,
  `entitlement_holders(site, name)`, `group_limits(site, host)`
  ([../doc/model/groups.md](../doc/model/groups.md#entitlements)).

The backend is derived, never declared: an active service of a type with
a `directory` block (the product's `identity`) makes a directory site, a
`hosted-ldap` provider in `site.yml` a hosted-ldap site (persons, groups and
keys are the provider's: `groups` refused on persons, no group `gid` (the provider's
number is the group's), `realm` optional without `hbac`, `domain` or `id_range`,
no `keytab`), else the site has local users. `backend`, `realm`, `hbac` (one rule per access
entry with the class's hosts), `watched_groups`, `grants_on(site, host)`.

Catalogue blocks: `entitlements`: name -> `{description, brings, at?}` on a
type or class, active with its entry, its group the product's `ent-<name>`
unless the site maps it; a right delivered on every host that runs its
delivering role, limits on the hosts that run the role `at` names (a profile
row not selected by `group_limits`), other effects on the type's providers or
the class's hosts; one name from two entries is refused. `grants` (as above) and `command_accounts`: name ->
`{command, from, expiry_days, at, grant?}` on a type or class, the forced-command
accounts on either backend. `command` starts with a kit
program's name (resolved against the kit prefix at converge) or a
distribution binary's absolute path. A class's account lands only on its
hosts that provide an `ssh` endpoint, and an account no host carries
derives no slot. `from` is `site` (the site names the callers in
`policy.yml` `command_callers`; until it does the account is inactive) or
`{type: <service type>}` (its providers); `at` is `providers` (of the type,
or the class's hosts) or `push-consumers`. The account's host must provide
a service with an `ssh` endpoint (the product's `ssh` type); the model
derives the callers' flow to it (`command-<account>-<host>`). `grant` names
a grant of the same block whose `account` is the command account: the
privilege its one command needs (the anchor's reconciler).
`command_accounts(site, host)` gives each account with its `from=`
prefixes.

### persons.yml

login -> `{given, family, display?, mail?, uid?, keys?, login?, profile?,
quotas?, deliveries?, left?, root?, groups?, enabled?, approval_keys?, note?,
mac_backup?, alias?}`: one row per person,
for both backends. `display` defaults to "given family" and is the gecos;
`keys` are `[{key, verified_on?}]` (an SSH public key line, the date its
owner compared it in person: recorded, never proven), exact on both
backends; `login` is `key` (default), `password`,
`key+password` or `none`; `profile` a person profile (required unless
`people.yml` has a `default_profile`); `quotas` `{home?, offsite?}` over the
profile's and the provider's (the homes parent's `homes.quota`; for `offsite` the quota
of `person_backups`); `mac_backup` `{key?}` a Mac backed up at the off-site provider (`key`: the
bound key's public half, one line, written by `fundament person enrol`);
`deliveries` delivery -> params over the profile's; `left` the departure
date, set exactly when `enabled` is false (a returning person is enabled with
`left` cleared); `alias` of earlier releases is refused (a person on a hosted directory has the one address `<given>.<family>@<base domain>`; `mail` in the base domain states it in full where the names do not give it, [../doc/model/people.md#a-hosted-directory](../doc/model/people.md#a-hosted-directory)); `mail` required where a delivery the
profile switches on addresses persons by mail; `root` (false) puts the keys
into root's key file (`root_keys`). There is no `name`. The key is the
person's Unix login on every host and at every backend; no field names the
person otherwise, and two persons with one address (`mail`, else
`<login>@<base domain>`) are refused
([../doc/model/people.md#a-persons-name-is-the-login](../doc/model/people.md#a-persons-name-is-the-login)). On a site
without a directory `groups` and `uid` are required and every named group
has a `gid` (`local_users(site, host)`: the persons the host's access rules
admit); on a directory site `groups` are refused (memberships are the
directory's) and `uid` only pins. uids are unique across persons and
accounts, and on a site without a directory no uid equals a group's gid
(the user's private group would take it). Every date (`left`,
`verified_on`, `retired_on`) is a calendar date. `approval_keys` is
`{confirmed, automatic, delegation, connection}`, all four or the field absent,
each `{key, verified_on?}` with an `ssh-ed25519` or `ecdsa-sha2-nistp256` key:
four different keys, none a login key, an account's `pubkey`, another person's
approval key or a public half the site holds; no login path reads them
([../doc/model/people.md#approval-keys](../doc/model/people.md#approval-keys)). On a
site that binds an `approval-broker` or an `agents` type, a person with the field
is never `broker` or `hosts`, and on a local site has an account on every host of
a service for agents whose `groups` admit them
([../doc/model/approvals.md#checks](../doc/model/approvals.md#checks)).

### people.yml

`{default_profile?, retention_days, recovery_max_hours, retired_uids:
[{uid, login, retired_on}] (a uid once), profiles: name -> {description, groups,
deliveries: {<delivery>: bool}, quotas?, params?}}`; the two numbers are
required once a person exists (a leaver is retired only past
`retention_days`, an open recovery window alerts after
`recovery_max_hours`). A profile's `groups` hold exactly
one role group and entitlements, no builtin group and not the IdP's recovery
group; `deliveries` names every active delivery, on or off (no default),
switches on only active ones; `params` are delivery params. On a site
without a directory a profile's groups are among each member's `groups`. A
retired uid or login is never handed out again (person or account, any entry's)
and is never a system login's or a product's account; removing a person
without `retire` is the people converge's check, invisible to a
loader. `person_profile(site, login)` gives the profile applied: groups,
deliveries, params (person over profile over default), quotas.

Delivery contracts are a type block, `deliveries: name -> {order, on, keyed_by,
needs?, params?, needs_mail?, revoke_verifies?}`: active with the type; `on`
lists `onboard`, `offboard`, `retire` (a bare `on:` key, which YAML reads as
true, is taken as `on`); `keyed_by` `login` or `mail`; `needs_mail` defaults
to `keyed_by` being `mail`; `needs` names deliveries of a lower `order`;
names and orders are unique among the active types. `active_deliveries(site)`
lists them in onboard order. The product's `cloud-booking` declares `cloud`
(order 120, param `automation_key`, false).

`estate_persons(site, estate)`: on a site without a directory every enabled
member of the estate's group as `(login, uid, gid, gecos, mail, keys)`, the
gid the estate group's; None on a directory or hosted-ldap site, where the
directory answers. A `vpn` segment may name `members` (an identity group):
`vpn_identities(site, segment)` is `(group, persons)`, persons None on a
directory site, where the converge expands the group.

`local_users(site, host)`
([../doc/model/people.md#local-users](../doc/model/people.md#local-users)): on a site
without a directory, on a converged host, the persons and the `service` and `shared`
accounts whose groups the host's access admits, and every enabled person on
a host that serves persons (a provider of a type flagged `persons`, the
product's `smb`, or of the homes or a scratch share), each as `(name, kind, uid, groups
with gids, keys, shell, home, slots)`: a person's shell is the realm's
`default_shell`, an account's its own; `slots` are the user's slot refs. On
a directory site, none. `local_passwords(site, host)`: login -> the ref of the password
slot of each person the host's access admits whose login takes a password; the one
relation the `local_accounts` binding and the host's lookup scope read. `leavers(site)`: on a
site without a directory the login and uid of every disabled row and every retired id, whose
accounts `local_accounts` locks on every converged host.

A login is a slug (lower case, digits, inner hyphens), the same grammar
as a secret ref segment, because it names the entity's refs
(`person/<login>/password`): persons, identity accounts and command
accounts alike, and not all digits nor longer than 32 characters (what
useradd refuses). Any other login is refused by the loader.

Names never collide, on either backend: a person is not named like a group
(its user-private group would be that group), a group not like a command
account, an account not like a group, a person or a command account. The
targeted distributions' static system logins and groups are product data,
`catalogue/system-accounts.yml` (`{logins, groups, prefixes}`: Debian's
base-passwd, RHEL's setup, the base image's sysusers users, and the
`systemd-` and `_` prefixes; the product's catalogue only, a site file of
that name is refused by the layout). A person, an account or a command
account whose login is a system login or group (its private group would
clash), and an identity group named like a system group (`staff`, `users`,
`wheel` among them), are refused; so are a person and an identity group named
like a group a product role creates (`product_groups`, the player role's
`player-change`), and an identity group named like a product role's user
(`product`). The product owns the list; there is no override, a site renames.

### storage.yml

- `pools`: key -> `{host, key, name?, layout?, options?, properties?,
  snapshots?, snapshot_root?}`: the key is site-unique (datasets are written under it), `name`
  the pool's name on its host (default the key), unique per host, so two
  nodes may carry a pool of one name. A dataset is written under the key; on its host
  it is `<pool name>/<path>`, which `zfs_dataset(site, dataset)` gives with
  its host and mountpoint (default `/<name on the host>`), and which
  `dataset_properties` and the guests' mounts use; a pool key alone (a pool
  root, as a replica or backup source names it) gives the pool's name on its
  host, so every host-facing renderer has the one query. `key` is `file` (the key comes from the secret store),
  `prompt` (a hand types it after every boot; the guests on the pool do not
  start with the node, `prompt_guests(site, node)` lists them in startup
  order, and an explicit `onboot: true` there is refused) or `none`.
  `layout` is `{vdev, drives}` (`single`, `mirror`, `raidz1`, `raidz2`,
  `raidz3`; drives as `/dev/disk/by-id/` paths); none: the pool exists.
  `options` holds `ashift`. `properties` are the root's site-set keys
  (`compression`, `acltype`, `xattr`, `atime`, `dnodesize`, `sync`,
  `recordsize`); the cipher and the creation-only keys (`encryption`,
  `keyformat`, `keylocation`, `casesensitivity`, `normalization`,
  `utf8only`) are the product's and refused.
- `datasets`: `<pool>/<path>` -> `{quota?, parent?, properties?, received?,
  homes?, scratch?, snapshots?, snapshot_root?, backup?, mounts?}`. `parent`: the children are capped
  one by one, so `quota` is a ZFS `quota` here and a `refquota` elsewhere.
  `properties`: `recordsize`, `snapdir`, `mountpoint` over the product's
  defaults (`compression` lz4, `atime` off, mountpoint `/<dataset>`;
  `dataset_properties(site, dataset)`). `received`: created by its first
  `zfs receive`, never by the converge. `homes: {quota}`: the parent of the
  homes, one per pool host; under it a dataset per home, derived and stated by no row
  (`../doc/model/storage.md#homes`), `quota` a size (`50G`), the refquota of a new home. `scratch: {quota, compression?, dedup?,
  dedup_table_quota?}`: a NAS scratch dataset of per-person directories; `quota` per person
  (a size, `50G`), `compression` default `zstd`, `dedup` default off and then
  `dedup_table_quota` (`auto`, `none` or a size, the pool's) required; no `backup`,
  `snapshots`, `snapshot_root`, `homes`, `received`, `parent`, and under no zfs backup
  root. `backup`: an entry of `backups.yml` must hold it.
- `snapshots`: name -> `{hourly, daily, monthly, yearly, offset?}`; a
  dataset takes its own policy, else the nearest ancestor's, else its
  pool's (`snapshot_policy`). sanoid snapshots the roots of the host's ZFS
  backups; `snapshot_root: true` on a pool or dataset adds its whole tree,
  backed up or not. Such a root needs a policy; a host with no ZFS backup
  gets sanoid for it alone (the backup role's sanoid part, no collectors); a
  received dataset beneath it without a policy of its own is left alone.
- `volumes`: name -> `{host, mount, size, device?, type?, mounts?}`: a LUKS
  volume (size in GiB) the host unlocks; a host with one carries the
  encrypted-volume marker (`volumes_on`). The name is its LUKS2 label, by which
  the host finds it. Without `device` it is set up on the one blank disk of
  `size`; `device` names that disk instead. `type` is a cloud data volume's
  type, the provider's name, on a `cloud_vm` only. `mounts` are mount rows
  handing directories of it to guests of its host.
- `shares`: name -> `{service, export, clients, dataset?, mount?, binds?,
  ...}`. The protocol is the service type's `exports` (`nfs` or `smb`); the
  service has one host provider, the dataset is mounted at `export` on it, a share mounted
  at `/home` names a homes parent,
  `clients` is a group or `{segment: <name>}`, `mount` is `{path, options?,
  classes}`: the hosts of those classes mount it there. NFS: `sec` (`sys`,
  `krb5`, `krb5i`, `krb5p`, required), `xprtsec` (`none` default, `tls`, `mtls`:
  RPC-with-TLS from the site CA; without a directory
  `sec: sys` is a check finding unless `mtls` (`tls` alone is refused), and a host where a person has full root by a grant
  (`commands: [ALL]`) may not mount an `mtls` share unless the grant's role group has it on
  the server too; `../doc/model/storage.md#transport-security`) and `options` (`rw`, `sync`,
  `root_squash` true; `crossmnt`, `subtree_check` false; `export_options(site,
share)` adds the defaults). SMB: `smb`
  (`writable`, `write_list`, `create_mode`, `directory_mask`,
  `inherit_acls`, `force_group`, `guest_ok`), no `sec`, no `binds`. Both:
  `owner`, `group` (a name, or a numeric id where the pool host has no name
  for it, such as a container's shifted one), `mode` (an octal string) of
  the export directory.
  `shares_on(site, host, protocol)`.

One mount row serves both homes of a mounted directory: `{host, path, slot?,
ro?, subdir?, shift?}` under `datasets[].mounts` (the dataset, on the
pool's host or one of its guests) and `shares[].binds` (the share's mount
on the guest's parent, which must mount the share). A mount is its guest
and its `path`: a path twice on one guest is refused. The hypervisor's mount
number (`mpN`) is no model fact: the container role keeps the number the
live config holds for a path and gives a new path the lowest free one between those of the
mounts above and below its path. A mount of a homes parent brings a derived mount per home
below it.
`slot` pins a number, the exception for something outside the product that
expects it; unique per guest, and refused at converge where the live config
holds another path there. `subdir` is a relative directory inside the
source; `shift` maps ids for an unprivileged guest.

### backups.yml

- `defaults`: the settings host and monitor read alike (`lock_wait`,
  `read_lock_wait`, `dataset_timeout`, `sync_timeout`, `prune_lock_wait`,
  `check_lock_wait`, `verify_lock_wait`, `upload_limit_hours`).
- `repositories`: name -> `{provider, path, known_hosts?}`; the provider is
  an `offsite-backup` provider of `site.yml`, which states `kind`
  (`zfs-host`: `host`, `admin_login`, `dataset`, `port?`, `snapshot_ttl?`,
  `accounts?`, `telemetry_command?`, `person_backups?` `{account, path, host_key,
  fresh_within_hours, stale_after_hours, quota?}`: a Mac's backup per person, the
  block states no `port`, the provider's own is the target's, 22 where it states
  none; `sftp-box`: `host`, `port?`, `account?`, `person_backups?`).
- `pool_classes`: name -> `{prefix, numbers, retention}`: the local
  replica's rotating pools. A pool of `storage.yml` named `<prefix><n>` of a
  class an entry targets is a replica of the entry's one source pool: both
  have `key: file`, and the replica's key slot points at the source pool's
  (it receives the source's encrypted datasets), so the rotation adds no
  slot.
- `entries`: name -> `{host, source, target, schedule, engine?, timeout?,
  stale_after?, lock_group?, upload_limit?, runbook?, prune?, check?,
  verify?}`. `source` is `{zfs: [roots]}` (on the host's pools), `{service:
  <name>}` (its type declares `restore: {dump, guard?, load?, directory?, restore_point?}`) or `{tree:
  [paths]}` (absolute, read live, none a dataset's mountpoint on the host);
  `target` is `{restic: <repository>}` or `{zpool_class:
  <class>}`. A service names its entry with `backup:`.
  `backups_on(site, host)`, `restorable(site, service)`. No query crosses
  sites.

### virt.yml

- `storages`: name -> `{type, backing, nodes}`: `type` is `dir`, `lvmthin`
  or `zfspool`; `backing` the directory, thin pool or, for `zfspool`, `<pool
  name>[/<path>]`; `nodes` the hosts that carry guests and see it. A
  `zfspool` storage spans its nodes: every node carries a pool of that name
  (its `name` on the host), and a path is a declared dataset of each node's
  pool.
- `images`: name -> `{kind, arch, source, cloud_init, os?, version?,
  sha256?, ostype?, secure_boot?}`: `os` is an OS definition's key, left out only
  on a vendor image of an unmanaged guest; `version` the artefact's own; `kind` is `template` (a container of a
  Proxmox node), `incus-image` (a container of an Incus host; no `sha256`, `ostype` or
  `secure_boot`), `cloud`, `appliance` or `iso`; `cloud_init` is `pve`, `nocloud` or `none`;
  `secure_boot` says the image boots with Secure Boot on (default false).
- `clusters`: name -> `{members, master, link, ha?, quorum_device?, name?}`:
  every member holds an address on the `link` segment and is in one cluster
  only; `master` is the member the others join; `quorum_device` a `qnetd`
  service; `name` the cluster's name as pvecm knows it (letters, digits and
  hyphens, at most 15), where a live cluster spells it otherwise than the key;
  the key by default. No cluster: single nodes.

Queries: `guest(site, host)` (vmid, node, size, `onboot`, startup, storages,
image, NICs with the parent's bridge, mounts, the kind's keys),
`guest_mounts` (the guest's mount rows in the order of their source, a
pinned slot carried, no number otherwise), `memory_budget(site, node)` (the profile's memory
less its reserve against the guests that start with the node, a guest
without `memory` counted at its kind's default,
`guests.GUEST_MEMORY_DEFAULT`: 512 MiB for a container and a VM, the
hypervisor's config defaults (Proxmox `pct.conf` and `qm.conf`), while
`guest()` keeps `memory` unset;
where the profile declares `memory`, the loader refuses a node whose
`onboot` guests take more than total less reserve, and where it is silent
the budget stays a query), `cluster_peers`,
and `connection(site, host) -> (method, address, via, user, public, behind)`: a
play target outside the converge by its `login` at its address, through its
carrier; a cloud VM on its address on a `vpn` or `node-tunnel` segment with
`public`, its first public name, which a run may dial instead; `behind` names
the gateway of a WireGuard peer whose pool the controller sits in; else `ssh` to the
first address on the host's `ssh` endpoint, IPv4 first, where the first
matching rule (the host's, and the appliance's where the traffic crosses
it) admits every prefix of the site's `controller` on the endpoint's port,
counting declared flows and derived flows other than a command account's
caller flow (a forced command is no session), else `pct` through the parent's connection; otherwise refused, naming the
flow that denied each address or that no rule admits it (a container
refused because its node is names the node and gives the node's reason).

### cloud.yml

- `templates`: `[{provider, families, name, version?, region?, note?}]`, the
  registry of what may be booked (one for service VMs and nodes); a `name`
  starts with the provider's `image_prefix`, and a provider, family and
  region (none: every region) have one row;
  `cloud_templates(site, family, region=None)` gives the rows of a family, in
  a region or any. The bake ledger is not model data: only the bake program
  and the operator read it.
- `estates`: name -> `{booking, standby?, management_peer?, provider, account, service_id,
  node_class, families, warm: {warm, per_pair, max}, concurrency?,
  poll_seconds?, retention_days?, max_wait_ceiling?, notify: {receiver},
  group, tunnel, anchor, endpoint, zone, automation_keys?}`: one booking
  deployment. `booking` is a `cloud-booking` service, `anchor` a
  `node-anchor` service; `standby` a cold host, of kind `machine`, `vm`, `container` or `cloud_vm`;
  `management_peer` the host holding the tunnel's second row (the WireGuard
  management peer), the booking host or the standby, default the booking host; a
  named one needs that row; `node_class` the
  class booked nodes get their values from (nodes are no model hosts), one
  whose `kinds` admit `cloud_vm`; `warm` and `per_pair` at most `max`, the
  bound of the whole pool; every family has a registry row of the provider; `group`
  has a `gid`, the nodes' group; `tunnel` a `node-tunnel` segment;
  `endpoint` the anchor's public name, published as a public record the
  provider driver fills (`dynamic`), so a public-dns zone must hold it;
  `zone` the label instance names live under. Defaults: `concurrency` 20,
  `poll_seconds` 60, `retention_days` 30, `max_wait_ceiling` 14 (days),
  `automation_keys` false.

A `node-tunnel` segment, an estate's or not, holds node /32s allocated at
run time: the first host index the anchor's and at most one more (an
estate's: its anchor's provider and its active booking host, the management
peer; none where the booking host reaches the anchor routed or on its
bridge, and `management_peer` is then None), all on wireguard interfaces; no
pool; its prefix leaves at least one node address beyond the rows. `node_tunnel(site, estate) -> (prefix, anchor, anchor_address,
endpoint, port, destinations, management_peer, keepalive)`: `destinations`
are the /32s the flows from the tunnel segment reach (consumption is a flow,
not a list), `keepalive` 25 s.

A `cloud_vm` host states `placement: {provider, account, instance_type,
location, image, os_volume: {size}, spot?, description?, instance_name?}`, or
`candidates` (a non-empty list of distinct `{instance_type, location}` rows, first
preferred) in place of `instance_type` and `location`, never both:
`location` a region of the provider or `auto`, a row's a region only; `image` a provider image name
or `{template: <family>}`; `instance_name` defaults to the host name (the
A/B recovery slot overrides it) and is unique per provider and account. The public address is never stored. A data
volume is a `storage.yml` volume with `type` (the provider's), on cloud
hosts only.

### jobs.yml

name -> `{host, description, command, schedules, runbook?, after?, idle?,
stop_timeout?}` (`host/programs.md` 3.1): `command` an absolute path;
`schedules` a list of `{on_calendar, stale_after, timeout?, mode?}`, each a
unit `<job>[-<mode>]` (two schedules need a mode each).

### maintenance.yml

`{windows: {refresh, install, apply, jitter}, scope, overdue_days,
exclude?, feature_updates?, tiers?}`: `scope` is `security` or `all`;
`exclude` the classes left out of the all-hosts update; `feature_updates`
`{classes, reference_host}`; no reboot field (no automatic reboot).
`reboot_tiers(site)` is `tiers` where declared (host lists, rebooted in
order), else the converged hosts grouped by `tier_of` in reverse converge
order (hubs and clients first, the appliance last); the hypervisor tier
never reboots by the product. `tiers` is the override where the derivation
cannot place a host.

### observability.yml

- `alerting`: `{receivers, digest?, runbook_base?}`; a receiver is
  name -> `{kind, driver?, settings?, persons?, group?, server?}` (`chat`, `mail`,
  `issues`; persons need a `mail`; `server`, on a `chat` receiver of driver `zulip`, the
  chat server holding its bot where it is not the site's one `zulip` service: another of
  the site, a host name outside it, or `none`
  ([../doc/model/secrets.md](../doc/model/secrets.md#a-slot-a-converge-writes))); `digest` is `{receiver, schedule?}`. The mail
  relay is the `smtp-relay` provider of `site.yml`; `alerting.relay` is refused with that pointer.
- `retention`: `metrics_days`, `metrics_size`, `logs_days`,
  `archive_days`.
- `dashboard_roles`: `admin`, `editor`, `viewer` -> an identity group.
- `packs`: rule pack id -> `{params}`, bound against the pack's typed
  parameters; a pack must be shipped by an active entry, and a pack with a
  required parameter must be listed.
- `diag`: `{identities}`: login -> `{nouns}`. The login is a person of
  the site or `diag-agent`, the product's command account the agent runs
  as, while it is active (named in `policy.yml command_callers`); anything
  else is refused. The nouns the identity is narrowed to come
  from the diag vocabulary: the `verbs` of every catalogue `observability`
  block (active or not) plus the core nouns `sys`, `net` and `fs`.

Catalogue block `observability` on a type or class: `{collectors: [{name,
tier, entry}], rules: [{id, params?}], dashboards, verbs, units, probes?}`.
`observability_contributions(site)` merges the active blocks (rule packs
with their bound parameters; each id with the entries that ship it);
`hubs_of(site, host)`: the hosts whose derived data includes the host, each
with its reasons: `scrape` (the metrics servers, where it is a scrape
target), `dns` and `dhcp` (the providers serving its segments), `router`
(the appliance of each routed segment it is on), `identity` (the directory,
where it is a realm member), `backup` (the hosts running backup entries
whose source is on it). A one-host converge refreshes them.

`monitored_units(site, host)` is the units of the services it provides, of
its jobs and of the blocks of its types and classes; `diag_nouns(site)` the
active verbs, `diag_nouns(site, host)` the verbs of the blocks that apply to
the host. Scrape targets carry `instance` (the host name), `placement`
(a guest's parent) and the host's `classes` (implied included, sorted: the
inventory's `fundament_classes`).

Base: class flags `presence` (`always`, `on-demand`, `ephemeral`; whether a
missing host is an incident) and `encrypted` (its hosts install onto an
encrypted layout); a host may state its own `presence`. A container guest of
`on-demand` is the operator's to start and stop (autostart off, started by
its node only when created, left out of a converge while down). `presence(site,
host)` (the host's, its declared classes', its implied classes', else
`always`), `expected_up(site)`, `install_layout(site, host)` (`encrypted`
or `plain` for machines, VMs and cloud VMs; none for the rest). The OS
family is not modelled; facts decide.

### vulnerabilities.yml

A list of `{id, targets?, package?, reason, since, until}`: a known vulnerability the site accepts
for a while, bound to the scanner beside the metrics server as a Grype ignore rule
([../doc/observability.md#vuln_scan](../doc/observability.md#vuln_scan)). `id` is the advisory
id the scanner reports or one of its aliases (`CVE-`, `GHSA-`, `USN-`, ...); `targets` hosts of
the site or artifacts the product pins (`vulns.PINS`: `prometheus`, `alertmanager`,
`node_exporter`, `nvidia_gpu_exporter`, `uv`, `keycloak`, `oauth2-proxy`, `restic`), absent for
every target; `package` the package name as the scanner reports it, absent for any; `reason` one
Markdown paragraph; `since` and `until` dates, `until` the last day it holds. The load refuses an
entry without `reason` or `until`, an `until` before `since` and an unknown target. The load
reads no clock: the scanner drops an entry past its `until` on every run and counts its findings
open again, `fundament check` prints it as a finding line, and `fundament doc` lists the entries
that hold on the findings page. A host's `kernel_hold` acknowledges its held kernel's fixable
findings on its own; it needs no entry.

## Secret slots

The model names secret slots, never values; the secret store
(`doc/secret-store/index.md`) reads them through the model's view
(`fundament.secrets.site`). A slot is catalogue data, never a key in
Python:

- a type's or class's `secrets` block (see Catalogue): `host` slots derive
  per provider or member (`host/<host>/<key>`), `service` slots per service
  (`service/<service>/<key>`), `site` slots once while the entry is active
  (`site/<key>`); a row may carry `read_by`, the reader no role input shows (a role, the
  runner, a play, a program or a caller by hand), which keeps the finding for a slot nothing
  reads quiet ([doc/model/secrets.md](../doc/model/secrets.md#who-reads-a-slot)); a class's
  `host` row may carry `placed`, true or false: it then derives for hosts with a `placement`
  alone, or without one alone;
- the product's `catalogue/slots.yml`, keyed by entity: `host`
  (`ssh-host-key` per managed host, generated with its public half beside the
  site, and per play target, a `stop` text slot whose value is the host's
  public key lines, imported by the operator (`when: {target: true}`: a host
  with a `login`); `become-password` where `login.become` is
  `sudo-password`; `carrier-key`, generated with its public half, on a
  managed host that a play target with site rows names as its carrier
  (`when: {carrier: true}`)), `cloud-account` (`site/provider/<provider>/<account>/token`
  per account of a cloud provider), `estate` (`node-key`, `notifier`), `pool`
  (a file-keyed
  pool's `host/<host>/zfs-key-<pool>`), `volume`, `wireguard` (per interface
  of that type), `bmc` (per host whose hardware
  profile has a BMC, and the site's BMC slots once), `repository`
  (`site/backup/<repo>/...`), `provider` (per provider type; an
  `offsite-backup` provider of kind `zfs-host` has the quota `probe-key`),
  `receiver` (the first receiver of each kind the alerting provider sends
  through: `chat` a bot, `issues` a token; a `mail` receiver has none; a bot, a
  receiver's or an estate's, is `mint` or `stop` by `when: {chat_server: ...}`),
  `person` (without a directory `password` where the login
  uses one or a type serving every person is active, the password itself,
  from which the crypt and SMB NT hashes derive at converge; with a directory
  `initial-password` (grouped), `bundle-salt`, `certificate` (a `record` of
  `key`, `certificate`, `ca`, minted by the certificate delivery; PKCS#12
  derives); `automation-key` and `automation-key-previous` (mint, optional)
  where an estate the person belongs to (its group among the person's groups,
  or the profile's on a directory site) has `automation_keys` and the
  person's `cloud` param `automation_key` is on; a delivery param counts only
  while the profile switches the delivery on and the person is enabled, and a
  departed person derives no `generate` slot (`certificate` stays until the
  retirement removes the person),
  `account` (per kind: a `bind` or `shared` account's `password` where its
  auth has one, a `service` account's `keytab`) and `command-account`; `{name}` in a key is the
  entity's name and `when` narrows a row to a backend, an active entry or an
  entity attribute.

An `encrypted` class declares the host slot `disk-passphrase` with the
generator `password` (one passphrase per host). The product
types and classes declare the credentials the area specifications name:
`identity` its admin and directory-manager passwords, `dashboards` its
admin password, `pxe` the installer passphrase and root hash (per service; a machine holds
the passphrase in its own scope, it was handed it at install),
`managed` the automation key (site), `firewall` the appliance's API pair,
root password, configuration snapshot and optional firmware subscription. Three command
accounts carry a product default expiry of a year: `managed` contributes
`diag-agent` (the diag dispatcher's agent entrance, the kit program
`fundament-diag-dispatch agent`, `from: site`: its reach is the site's
`command_callers` entry, inactive without one; its key is
the diag agent key) and `inventory-pull` (the `prometheus` providers pull the
host's published package inventory over the distribution's `/usr/bin/rrsync
-ro`; inactive at a site without one), and `log-source` contributes `log-pull`
(the sink's providers pull the directory the same way).
`site.yml` `shared_slots` (`{disk-passphrase: site/disk-passphrase}`)
makes every entity's slot of that key a pointer at one ref, the owner; it
shares slots a catalogue type or class declares (looked up first, so a
catalogue slot keyed like a row is shared), and any other key that names a
`slots.yml` row (a person's `password`, an account's `keytab`, a pool's
`zfs-key-<pool>`) is refused. An entity's own `secrets: {<key>: <ref>}`
(on a host, a service, a person or an account) makes that entity's slot a
pointer and wins over `shared_slots`. A site class's own `shared_slots`, the same shape,
gives the hosts of the class one ref of their own for a key a catalogue type or class
declares for a host (a module signing key other than the fleet's); it wins over the site's
and creates its `site/` owner
([../doc/model/secrets.md](../doc/model/secrets.md#pointers)).

A ref two entries derive differently is refused, and so is a pointer
whose owner is not a slot of its own shape: the owner is a derived slot
(or the one `shared_slots` creates, always under `site/`) equal to the
pointer's but for the key
(kind, gate, required, generator, params, replace), on an entity the model
knows, never the pointer itself and never a pointer. No derived ref, owner
or not, lies above another on whole segments (`site/backup/offsite` beside
`site/backup/offsite/key`): the store cannot hold both. The view lists the entity names of every
namespace (host, service, account with the command accounts, person), the
derived slots and the pointers.

## The inventory projection

`inventory(site)` (`fundament_model.inventory`; the inventory plugin is a thin
wrapper that adds `fundament_site_dir` and the run's SSH identity) is a pure
function of the site: sorted hosts, groups and keys.

- Hosts: every model host but devices, named like the model host. Variables:
  `ansible_host` and `ansible_user` from `connection(site, host)` (root for a
  converged host, a play target's own `login.user`); a guest reached through
  its node gets `ansible_connection` (the Proxmox `pct` remote connection of
  `community.proxmox`, which the core collection declares and pins) and
  `proxmox_vmid`; an ssh hop through a carrier `fundament_jump: {host,
  address, user}`; a cloud VM `fundament_public` (its public name, empty
  where it has none) and a gateway's WireGuard peer `fundament_behind: {host,
  address, user}`, the other ways a run may choose; a play target `ansible_become`,
  `ansible_become_method` and, for `sudo-password`, `ansible_become_password`
  as the secret lookup expression, the one non-plain value. Then
  `fundament_host`, `fundament_kind`, `fundament_classes` (implied, sorted),
  `fundament_profiles`, `fundament_tier`, `fundament_roles` (`[{role, phase,
  tags}]`), `fundament_hardware`, `fundament_parent`, `fundament_os` (`{name, family,
  release, distributions}`, managed hosts), `fundament_params`
  (`<role>.<option>` -> `{value, level}`) and every resolved value again under
  the role's own option name, the role input itself. A parked or planned host carries
  `fundament_host` and `fundament_kind` only.
- Groups, every one created even when empty: `kind_<kind>`, `class_<class>`
  (implication followed), `profile_<profile>`, `hw_<row>`, `parent_<host>`
  (a host that carries or may carry guests), `managed`, `parked`, `planned`; characters
  outside `[A-Za-z0-9_]` become `_`, and two names mapping to one group are
  refused at load, as is a host named `managed`, `parked`, `planned`, `all` or
  `ungrouped` (a pattern for the group would match the host).
- `all_vars`: interpreter discovery, pipelining, `IdentitiesOnly`.
- The projection is byte-stable: the same files give the same output in any
  process, whatever the hash seed (a test runs three seeds).
- `unreachable`: each managed host or play target no connection derives for
  (a play target's carrier included), with the reason; it is projected
  without `ansible_host`.

The same reasons are the load's check findings, whose one
home is `unreachable_targets(site) -> {host: Finding(host, via, rule, line)}`:
every managed host and play target without a derivable connection; `via` the
host whose connection failed on the way (a play target's carrier, a
container's node; none for the host's own ssh), `rule` what denied it (a
flow, or no rule on a named host), `line` the text. `load_site` returns the
site with `findings`, those lines in host order. Such a site loads, because the
secret CLI, the state report and every query read it while a flow is still
being declared; every reader surfaces the findings, and the runner's
pre-flight refuses a run whose target set holds one.

`host_keys(site) -> {host: HostKey(ref, public)}`: each managed host's and
play target's `ssh-host-key` slot (a pointer resolved), from which the
runner writes the run's `known_hosts`. `public` is true for a generated key, whose public half the
store writes under `public/`, and false for a play target's slot, whose value
is the public key lines; a play target whose slot is empty is scanned on
first contact, its fingerprint reported, and the host refused until the
operator imports the lines.

## Identifiers and export

Every declared entity has a stable key, `<site>/<kind>/<name>[/<name>]`
(`fundament_model.entity_keys`): `example/interface/fw/vlan10`,
`example/attachment/office/2`, `example/dataset/tank/homes`,
`example/estate/lab`, `example/person-profile/staff`. An export to NetBox
or Infrahub keys its objects on these, so a re-export updates instead of
duplicating. Each site is one namespace (a NetBox VRF and site,
an Infrahub namespace): two sites may reuse address space. Classes export
as tags named after the class, inside the site's namespace. Derived objects (addresses, pools,
services per provider) are exported, never read back.

## A second site

A second site is a directory of its own, written like the first: there is
no inheritance between sites.

## A part of a site

A setup that travels from a site is a part of it, described in one file,
`parts/<part>.yml`, and loaded as a load of its own, `<site>/<part>`
([../doc/model/part.md](../doc/model/part.md)). A host file belongs to a part
by `part: <part>`: the site's load leaves it out, the part's takes it.

What makes the part: `node` (required: its host that carries the twins),
`controller` (where the controller runs there, as site.yml's; unstated: the
site's, refused where that names a segment the part lacks),
`twins` (guests of the site it runs a copy of, each a name or `{<name>:
{note}}`), `twin_storage` (their root disks' storage), `travels` (`{classes,
offset?}`: the site's machines of these classes are devices here, at their
index plus the offset), `ranges` (`{tag_offset?, <segment of the site>:
<prefix>}`: the site's segment with this prefix and its VLAN tag plus the
offset, without its IPv6 plan, portal, pool and note), `homes` (logins of the
site, kept for the command that packs the part), `shares` (shares of the site, taken as the
site states them), `not_needed` (`{<service of the site>: <reason>}`: left
out on purpose).

Its own rows, each in the form of the site file of that name: `segments`,
`attachments` (`{<segment>: {<index>: row}}`), `services`, `storage`, `virt`,
`values` (`{<class>: {<role>.<option>: value}}`, the level `part-class`) and
`policy`.

From the site, unstated: `site.yml` under the part's name, the catalogue,
`identity.yml`, `persons.yml`, `people.yml`, `maintenance.yml`,
`observability.yml`, the images of `virt.yml`, and every service whose
provider is in the part, cut to the part's segments. A delivery whose type
has no provider in the part is off there. A row of the site's attachments
may name a part's own host: the site holds it as a device with that row.
A twin and a travelling machine keep their FQDN.
The load derives, ahead of every row of `policy`, a deny from each segment
of the part to every prefix of the site; no row of the file takes its name
or removes it. A part has no CA: no `site/ca/*` slot, no SSH host
certificate, no trust area, and what would take a certificate of a site CA
is refused. A service of the site a travelling machine reaches there and
the part lacks is a finding.
