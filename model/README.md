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
| uplink, default route, RA-accepting interface, unattached ports, WireGuard peers | interfaces, attachments, `routes`, `default_route` (`fundament_model.hostnet`) |
| host classes with implied ones, profiles | host classes + catalogue |
| service providers and endpoints | service + catalogue type |
| host firewall rules, appliance rules | flows + source groups + services, and the flows the model derives |
| NAT of a host | `masquerade` segments it gateways, `forwards` that name it |
| Aerleon definitions and policies | the rules above (`fundament_model.aerleon`) |
| scrape targets, with instance, placement and classes | services with a monitoring block |
| observability contributions, monitored units, diag nouns, reboot tiers, install layout | catalogue blocks, jobs, services, classes, consumption |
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
`load_catalogue(*dirs)` gives the product with site directories merged;
`load_site(site_dir, product=...)` takes a loaded product catalogue for
tests.

- `service-types.yml` - per type: `description`, `endpoints` (name ->
  `{proto, port}`: `proto` is `tcp`, `udp`, `icmp` or `icmpv6`; `port` a
  number or a range `"first-last"`, none for ICMP), `units`, optional
  `monitoring` (`{exporter, endpoint, path}`), `exports` (`nfs`: a provider
  serves shares), `leases` (a provider is the DHCP server of the segments its
  endpoints are on), `boot_files` (firmware -> file a boot provider hands out
  through DHCP), and the blocks below.
- `classes.yml` - per class: `description`, `profiles` (profile-table
  entries), optional `kinds` (host kinds it applies to), `implies` (classes it
  includes), `guests` (a host of the class carries containers and VMs) and
  the blocks below.
- `hardware/<profile>.yml` - per profile: `manufacturer`, `model` (unique
  together), `description`, `firmware` (`efi` or `bios`), `tpm`, optional
  `bmc` (`{protocol}`), `memory` (MiB) with `memory_reserve` (MiB the host
  keeps for its OS and the ZFS ARC: required with `memory`, `null` counts
  as absent, refused without, below it), `cores`, `wol` (the board wakes on
  LAN), `consoles` (serial consoles, the preferred first) and `bios` (the
  settings the board requires, keys from the BIOS vocabulary below). A
  host's BIOS policy never contradicts its profile's `bios`. Profiles are
  site rows; the product ships none.

Blocks on a type or a class. A block is **active** while its type has a
provider or its class a host (implied classes count); what consumes a block
reads only the active ones (`active_types`, `active_classes`).

- `params`: name (snake case) -> `{type, choices?, default?}`; `type` is
  `str`, `int`, `bool`, `list` (of strings), `enum` (with `choices`) or `map`
  (a table of name -> value). Without a default the parameter is required.
  A binding sets `params:` (a service in `services.yml`); every declared
  parameter comes back, defaults filled in, and nothing undeclared passes.
  Class parameters are declared here and bound by the profile table, which
  is not built yet.
- `restore` (types): `{dump, guard?, load?}`, how a provider's state is
  dumped and loaded back; a `{service}` backup source needs it.
- `secrets`: a list of secret slots, each the secret store's slot
  (`{key, kind, gate, required?, generator?, params?}`,
  `doc/secret-store/index.md`) plus `ns`, the namespace its ref derives in:
  `host` (per provider or member host), `service` (per service, types only)
  or `site` (once while the block is active).

Vocabularies the code selects on are fixed in the package
(`fundament_model.entities`): segment roles, host kinds, interface types,
protocols, flow actions and order classes, TLS modes, NFS security flavours,
group tiers.

## A site directory: `sites/<site>/`

```
site.yml                   identity of the site
catalogue/                 the site's own types, classes, hardware profiles
segments.yml               address plan
attachments/<segment>.yml  who holds which index on a segment
hosts/<host>.yml           one file per host
services.yml               what runs where
policy.yml                 source groups and flows
identity.yml               realm, groups, access rules, grants, accounts
persons.yml                persons, for either account backend
storage.yml                pools, datasets, shares
virt.yml                   Proxmox storages, guest images, clusters, cloud templates
backups.yml                backup entries, repositories, pool classes, defaults
jobs.yml                   scheduled jobs
maintenance.yml            update windows, scope, reboot tiers
observability.yml          alert routing, retention, dashboard roles, rule pack parameters
dns-records.yml            declared public records and the withdrawn ones
public/<ref>.pub           the secret store's public halves (written by init, not read)
```

Only `site.yml` and `segments.yml` are required. The layout is closed, so
a misspelt file is never ignored: in every directory the loader reads (the
top level, `hosts/`, `attachments/`, `catalogue/`, `catalogue/hardware/`)
a file with a YAML suffix other than `.yml` in any case (`.yaml`, `.YML`)
is refused, and so is a `.yml` the directory does not name (any but the
files above at the top level; any but `service-types.yml` and
`classes.yml` in `catalogue/`) and a directory the layout does not name,
nested ones included. `public/` belongs to the layout but is never read:
the secret store writes the public halves there
(`doc/secret-store/index.md`). Dot files are ignored. Every name is a slug (lower
case, digits, hyphens).

### site.yml

`name` (equals the directory name), `base_domain`, `realm` (upper case),
optional `timezone` (default `Etc/UTC`), `locale` (default `C.UTF-8`),
`contact` (the site's role address: the ACME account, vendor installers that
ask for an administrator), `mirrors` (OS family `debian` or `rhel` -> package
mirror URL; none: the distribution's own), `providers` (name -> `{type,
...}` with the type's fields: `public-dns` `{zone, driver, deletes?}`
(deletes false), `acme` `{directory, dns, contact?, key_type?, challenge?,
wildcard?}` (`dns` a public-dns provider, `challenge` `dns-01` or
`http-01`), `web-hosting` `{host, account, docroot, transport, keep?}`
(`sftp` or `rsync`; `keep` the subdirectories other publishers own),
`mesh` `{driver?, management?}`, `offsite-backup` (below, `backups.yml`),
`cloud` `{driver, region?}`), `secrets` (`{type, routes?}`: the provider type
of the site's secret store, and `routes`, ref prefix -> the provider type
that holds the refs under it; `doc/secret-store/providers.md`) and
`shared_slots` (slot key -> one `site/...` ref every entity's slot of that
key points at) and `controller` (where the controller runs: a source group
or `{segment: <name>}`, required while the reserved group `admin-sources`
has members and lying inside them; `connection` checks the rules from it). The site has no name prefix: paths, unit, metric and
environment names are the product's own (`doc/host/index.md#product-names`)
and class tags live in the site's export namespace.

### segments.yml

Segment name -> `{prefix, role, prefix6?, vlan?, gateway?, zone?,
interface_prefix?, dhcp?, gateway6?, search?}`. A segment is an address
plan and nothing else. `search` lists the zones (of segments) a short name
is tried in. `gateway6` is a link-local IPv6 gateway the hex-octet rule
cannot derive. A static address without a segment of its own (a host-only
bridge, a transfer link) is a one-row segment of role `backend`.
An address is (segment, index): the index counts from the prefix's network
address, so index 0 (the network address) and the last index (the
broadcast) are refused. `role` is exactly one of `management`, `internal`,
`guest`, `backend`, `vpn`, `public`; code selects segments by role, never by
name. A VPN pool is a segment with role `vpn`; public addresses are a
segment with role `public`. `gateway` is the gateway's index. `zone` is a
label under the base domain; a segment without one carries no names.
`interface_prefix` names a host's default interface on the segment (`lan`
gives `lan0`). `dhcp` says the segment has a pool; who serves it is a
service (below). IPv6 follows the hex-octet rule: the last IPv4 octet is
written as the hex digits of the interface id (`.66` is `::66`), so a
segment with `prefix6` needs an IPv4 prefix of /24 or longer. Prefixes and
VLANs must not overlap.

### attachments/<segment>.yml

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

### hosts/<host>.yml

`kind` (`machine`, `container`, `vm`, `appliance`, `device`, `cloud_vm`),
`classes`, `hardware` (a catalogue profile), `interfaces`, `names`, for a
container or VM `placement`, and:

- `routes`: list of `{prefix, gateway}`; the gateway lies on one of the
  host's segments.
- `default_route`: the segment whose gateway carries the default route;
  required when the host holds static attachments on two segments with a
  gateway. Without it the default leaves through the uplink's lease, else
  through the one static attachment behind a gateway.
- `accept_ra` (default true): the interface carrying the management
  attachment accepts router advertisements, no other; false turns all off.
- `passthrough`: PCI addresses (`0000:41:00.0`, every function) guests may
  own; machines only.
- `kernel_hold`: `{series, reason}`: the kernel series the host stays on.
- `network_managed` (default true): false leaves a cold spare's installer
  network alone.
- `disposable` (default false): rebuilt rather than repaired; converged
  without a confirmation.
- `bios`: the host's BIOS policy, keys `boot_mode`, `secure_boot`,
  `virtualization`, `iommu`, `sriov`, `hyperthreading`, `c_states`,
  `power_on_ac`, `wake_on_lan`, `pxe_boot`, `tpm`; needs `hardware`, and
  never contradicts the profile's required settings.

- `interfaces`: list of `{name, type, ...}`. `type` is `ethernet`, `bond`,
  `bridge`, `vlan`, `wireguard` or `wireless`. A bond lists its `members`,
  pins its MAC (member 0's) and may set `mode` (`802.3ad`, `active-backup`,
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
  `test-pair`, only on an interface no attachment uses), `far_end`
  (`{switch, port, bundle?}`, the switch a `device` or `appliance`), `key`
  (an appliance's `wan`, `lan` or `opt<N>`, unique; NIC order is list
  order) and on a `wireguard` interface `listen_port` and `peers` (`[{host,
  allowed: [segment], endpoint?: {segment}, keepalive?}]`: the peer host has
  a wireguard interface, `allowed` segments route to it, `endpoint` is the
  segment it is dialled on).
- `names`: list of `{name, at?, retired?, public?}`: extra names under the
  base domain, at one of the host's attachments, by default its only one on
  a segment with a pool. `retired` keeps a name so nobody takes it; nobody
  answers it. `public` marks a name at a `public` segment that is also a
  public record.
- `placement`: `{parent, vmid, chassis?, storage?, efi_storage?, image?,
  ...}`; the parent is a machine of a class with `guests` and holds an
  attachment on every segment the guest is on (the bridge); vmids are
  unique per site. `chassis` keys are whole numbers in fixed units:
  `memory` and `swap` in MiB, `disk` in GiB, `vcpus` a count; `onboot` is
  true or false (left out: true); `startup` is `{order, up?, down?}`.
  `storage` and `efi_storage` name storages of `virt.yml` the parent is a
  node of; `image` an image there (a container takes a `template`, a VM any
  other kind). A VM takes `firmware` (`efi`), `secure_boot` (false; the
  image must boot with it), `machine` (`q35` or `i440fx`), `cpu` (`host`),
  `cpu_affinity` (a core set like `0-7,16-23`), `balloon` (true), `agent`
  (true), `serial` (false), `pci` (a subset of the parent's
  `passthrough`), `pci_primary` (one of them) and `usb` (`vendor:product`).
  A container takes `unprivileged` (true), `features`, `devices` (`tun`,
  `autofs`, `fuse`, `kvm`) and `idmap` (`[{type: uid|gid, inside, outside,
  count}]`). A key of the other kind is refused.

### services.yml

Service name -> `{type, provided_by, segments?, endpoints?, exposure?, tls?,
monitoring?, units?, params?, forwards?}`. `params` binds the type's
parameters. `provided_by` is `{host: <name>}` or `{class: <name>}`; a class
must have at least one host. Endpoints come from the type;
`endpoints` overrides one by name (`port`, `proto`, `segments`) or adds one.
`segments` are the segments every endpoint is reached on; an endpoint
without segments listens on every address of its provider. `exposure` is
`{segment, index}`: the row on a `public` segment the service is reached at
from outside. `tls` is `none`, `acme` or `internal-ca`. `monitoring`
overrides the type's block (`via`: the segments a scraper reaches providers
on, in preference order) or switches it off with `false`.

DHCP and network boot are services, never segment flags. Every segment with
a pool has exactly one provider of a `leases` type with an endpoint on it,
and a segment without a pool has none; at most one provider of a
`boot_files` type per segment, and only on a segment with a pool. Such
endpoints name their segments. `dhcp_options(site, segment)` derives the
servers, router, domain name, next server and boot files, the search list
and the resolvers and time servers a client there uses.

`forwards`: list of `{endpoint, via, segment, port?}`: the endpoint (one
port) published on host `via`'s address on `segment` by DNAT, on `port`
(the endpoint's own by default); `via` is not a provider, and the port is
free there: no endpoint `via` provides on `segment` and no other forward
takes the same protocol and port. This is distinct
from `exposure`, which is an address on a public segment.

Product types and what a binding sets: `dhcp` (`reservations`,
`owns_subnets`, both true), `pxe`, `dns` (`suffixes`: extra domains every
internal name answers under), `ntp` (`upstream`: the external sources),
`syslog` (endpoints `plain` and `tls`; `transport` is `plain-tcp`, `tls`
or `pull`, required, no default), `identity` (`restored_copy`, false),
`nfs`, `smb` (`exports: smb`, `workgroup`), `qnetd`, `reverse-proxy`
(`redirects`), `acme-issuer` (no endpoint), `static-site` (`sites`),
`alerting`, `dashboards`, `log-store`, `log-source` (`directory`,
`include`), `mesh-peer` (`provider`, a `mesh` provider of `site.yml`;
`routing`, false), `firewall-gui` (the appliance's GUI port, set by
endpoint override), `ssh-bastion`, `node-exporter`, `prometheus`,
`media-relay`, `http-app`.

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
rate_limit?, locations?, listen?, hidden?, default?}`: `names` relative to
the base domain, canonical first; `aliases` redirect to it; `via` a
`reverse-proxy` service or `self`; `endpoint` the upstream (default
`http`); `upstream_tls` `none`, `internal-ca` or `insecure`; `auth` is
required: `none` (only on a type with `own_auth` or with `listen`),
`{oidc: {groups}}`, `{basic: {slot}}` or `{network: {segments}}`;
`rate_limit` `general` or `auth`; `locations` `[{path, return}]`; `listen`
binds to the proxy's address on a segment; `default` marks a single-purpose
proxy. A plain upstream runs only on a backend segment or on the proxy
itself. Type flags: `own_auth` (authenticates its own users),
`trusts_proxy` (reads the forwarded headers). A proxy's `redirects`
parameter (name -> target) and a static site's `sites` (name -> `{auth,
target?, keep_releases?}`, `target` a `web-hosting` provider) are typed
parameters.

What publications contribute: every published name, alias and proxy
redirect name (keys and targets are names; a target is published through
the same proxy) answers at the proxy's address (`names()`), and, where the proxy (or the self-publishing
service) has an `exposure`, is a public record at that address; the proxy
reaches each upstream by a derived flow (`proxy-<proxy>-<service>`).
`publications(site, proxy)` (names, routes with the resolved upstream URL,
auth, listen address), `certificates(site)` (per consumer host: primary,
SANs with every alias and redirect, delivery, issuer, units),
`public_records(site)`, `cert_probes(site)` (every public publication name,
port 443). A command account `at: push-consumers` lives on the hosts a
certificate is pushed to.

### dns-records.yml

`{records: [{name, type, values, ttl?, prio?, mode?}], remove: [{name,
type}]}`: the declared records of the public zone beside the derived ones,
and the withdrawn ones. The record set is reconciled additively; only
`remove` deletes, and only where the `public-dns` provider sets
`deletes: true`.

### policy.yml

`groups`: name -> `{segments?, hosts?, groups?}` (a VPN pool is a segment;
`any` is reserved for every address, `site` for the catalogue's `from:
site`). `admin-sources` is a reserved name the
product reads (trusted admin sources: the jail's ignore list, the
connection projection); its members are the site's. `flows`: name ->
`{from, to, action, log?, order?, description?, category?}`. `from` is a
group name, `{segment: <name>}` or `{host: <name>}`; `to` is `{service:
<name>}`, `{segment: <name>}`, `internet` (every address outside the site's
prefixes) or `{interface: {host, name}}` (a host's port, attached or not);
`action` is `allow`, `deny` (drop silently) or `reject` (answer); `order` is
`early`, `normal` or `late`; `category` labels the flow for generated
diagrams. `command_callers`: command account -> a group name or `{segment:
<name>}`, the callers of an account an active catalogue entry declares
`from: site`; it lies inside `admin-sources` (as the controller does), and
a key naming no such account is refused. An account `from: site` the site
names no callers for is inactive: no host carries it, no flow and no slot
derive.

Segment attributes the rules read: `egress: allow|deny`, the routed
segment's default toward the internet, required on every segment an
appliance gateways and refused elsewhere (no product default; `egress(site,
segment)`); `allow` derives the segment's flow to the internet
(`egress-<segment>`, after every other flow, so the forward filter carries
its internet term), `deny` derives none; `masquerade` on a `backend` segment: its gateway host NATs it
out of its default route, the one NAT mechanism (`nat(site, host)`, which
also lists the forwards naming the host); `portal: {zone, template}` on a
`guest` segment, the captive portal that gates it. An ICMP endpoint takes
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
derived one is refused, and so is a declared `allow` whose effective rules
(its source prefixes, destinations, protocols, ports and ICMP types, a
group alias counted as its members) all lie within one derived flow's and
that has the same effect: order class `normal` and no `log`. A command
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
set is the same. `flows_between_segments` gives the appliance's set (only
traffic that enters one routed segment and leaves into another, or leaves
for the internet, keyed by the ingress segment). Rules sort by order class,
then deny and reject before allow, then the order the flows are written in.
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
`forward` to Aerleon header targets (default nftables). Where no flow
changed, the export is the one revision 2 wrote.

### identity.yml

- `realm`: `{ticket: {max_life, max_renew}, reauth_after?, auth_types?,
  default_shell?, cert_profiles?, id_range?}`; durations like `18h`, `7d`;
  `reauth_after` defaults to `max_life`, `auth_types` to `[password,
  passkey]`, `default_shell` to `/bin/bash`; `cert_profiles`: name -> `{id,
  description, display_name?, eku?, acl?, requires_group?}`. Required on a
  site with a directory. The realm's name is `site.yml`'s `realm`.
  `id_range: {first, last}` is the range the directory allocates uids and
  gids from (a site value): required on a site with a directory, refused
  on one without; `first` is 1000 or above (below lie the distribution's
  system ids); a pinned group `gid` or person `uid` outside it is
  refused.
- `groups`: name -> `{tier, description?, watch?, gid?}` (`role`,
  `entitlement`, `builtin`). `watch`: membership is a security decision,
  reported and alerted on. `gid`: required for a group local users are in,
  a pin on a directory.
- `access`: class -> the role groups that may log in on its hosts; `all`
  is every joined host.
- `grants`: name -> `{description, group | account, commands, runas?,
  options?, hosts?}`: commands as absolute paths, `runas` (default `root`)
  a user or `any`, `options` sudo options verbatim, `hosts` classes (default
  every host). The active catalogue entries' `grants` blocks join them; a
  site grant named like one is refused.
- `accounts`: name -> `{kind, description?, display?, auth?, groups?,
  rbac_role?, shell?, pubkey? | pubkeys_from_group?, home?, unattended?}`;
  `kind` is `bind`, `service` or `shared`; `auth` is `password`, `keytab`,
  `pubkey` or a list; `groups` are structural memberships only; `shell`
  defaults to `/sbin/nologin`. Every `password` or `keytab` auth has the
  account kind's row in `slots.yml` (`bind`: `password`, `service`:
  `keytab`), and a pair without a row is refused; `pubkey` and an account
  without `auth` need no slot and load on both backends, except a `bind`
  account, which exists to bind with a password and says `auth: password`. `keytab` needs a directory to mint
  it.

The backend is derived, never declared: an active service of a type with
`directory: true` (the product's `identity`) makes a directory site, else
the site has local users. `backend`, `realm`, `hbac` (one rule per access
entry with the class's hosts), `watched_groups`, `grants_on(site, host)`.

Catalogue blocks: `grants` (as above) and `command_accounts`: name ->
`{command, from, expiry_days, at}` on a type or class, the forced-command
accounts of decision 29 on either backend. `command` starts with a kit
program's name (resolved against the kit prefix at converge) or a
distribution binary's absolute path. A class's account lands only on its
hosts that provide an `ssh` endpoint, and an account no host carries
derives no slot. `from` is `site` (the site names the callers in
`policy.yml` `command_callers`; until it does the account is inactive) or
`{type: <service type>}` (its providers); `at` is `providers` (of the type,
or the class's hosts) or `push-consumers`. The account's host must provide
a service with an `ssh` endpoint (the product's `ssh` type); the model
derives the callers' flow to it (`command-<account>-<host>`).
`command_accounts(site, host)` gives each account with its `from=`
prefixes.

### persons.yml

login -> `{name, mail?, uid?, keys?, root?, groups?, enabled?}`: one row per
person, for both backends. `keys` are SSH public key lines; `root` (false)
puts them into root's key file (`root_keys`); `enabled` (true). On a site
without a directory `groups` and `uid` are required and every named group
has a `gid` (`local_users(site, host)`: the persons the host's access rules
admit); on a directory site `groups` are refused (memberships are the
directory's) and `uid` only pins. uids are unique.

A login is a slug (lower case, digits, inner hyphens), the same grammar
as a secret ref segment, because it names the entity's refs
(`person/<login>/password`): persons, identity accounts and command
accounts alike, and not all digits nor longer than 32 characters (what
useradd refuses). Any other login is refused by the loader.

Names never collide, on either backend: a person is not named like a group
(its user-private group would be that group), a group not like a command
account, an account not like a group, a person or a command account. The
logins `root`, `nobody`, `sshd` and `rlm` and the groups `root`, `nobody`,
`nogroup`, `sshd` and `rlm` are the product's own system accounts and
refused. The product owns them; there is no override, a site renames.

### storage.yml

- `pools`: name -> `{host, key, layout?, options?, properties?,
  snapshots?}`. `key` is `file` (the key comes from the secret store),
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
  homes?, snapshots?, backup?, mounts?}`. `parent`: the children are capped
  one by one, so `quota` is a ZFS `quota` here and a `refquota` elsewhere.
  `properties`: `recordsize`, `snapdir`, `mountpoint` over the product's
  defaults (`compression` lz4, `atime` off, mountpoint `/<dataset>`;
  `dataset_properties(site, dataset)`). `received`: created by its first
  `zfs receive`, never by the converge. `homes: {quota}`: the parent of the
  per-person homes, one per pool host. `backup`: an entry of `backups.yml`
  must hold it.
- `snapshots`: name -> `{hourly, daily, monthly, yearly, offset?}`; a
  dataset takes its own policy, else the nearest ancestor's, else its
  pool's (`snapshot_policy`).
- `volumes`: name -> `{host, mount, size, device?}`: a LUKS volume (size in
  GiB) the host unlocks; a host with one carries the encrypted-volume
  marker (`volumes_on`).
- `shares`: name -> `{service, export, clients, dataset?, mount?, binds?,
  ...}`. The protocol is the service type's `exports` (`nfs` or `smb`); the
  service has one host provider, the dataset is mounted at `export` on it,
  `clients` is a group or `{segment: <name>}`, `mount` is `{path, options?,
  classes}`: the hosts of those classes mount it there. NFS: `sec` (`sys`,
  `krb5`, `krb5i`, `krb5p`, required) and `options` (`rw`, `sync`,
  `root_squash` true; `crossmnt`, `subtree_check` false; `export_options(site,
share)` adds the defaults). SMB: `smb`
  (`writable`, `write_list`, `create_mode`, `directory_mask`,
  `inherit_acls`, `force_group`, `guest_ok`), no `sec`, no `binds`. Both:
  `owner`, `group`, `mode` (an octal string) of the export directory.
  `shares_on(site, host, protocol)`.

One mount row serves both homes of a mounted directory: `{host, path, slot?,
ro?, subdir?, shift?}` under `datasets[].mounts` (the dataset, on the
pool's host or one of its guests) and `shares[].binds` (the share's mount
on the guest's parent, which must mount the share). `slot` is the guest's
fixed mount slot, unique per guest; `subdir` a relative directory inside
the source; `shift` maps ids for an unprivileged guest.

### backups.yml

- `defaults`: the settings host and monitor read alike (`lock_wait`,
  `read_lock_wait`, `dataset_timeout`, `sync_timeout`, `prune_lock_wait`,
  `check_lock_wait`, `verify_lock_wait`, `upload_limit_hours`).
- `repositories`: name -> `{provider, path, known_hosts?}`; the provider is
  an `offsite-backup` provider of `site.yml`, which states `kind`
  (`zfs-host`: `host`, `admin_login`, `dataset`, `snapshot_ttl?`,
  `accounts?`, `telemetry_command?`; `sftp-box`: `host`, `port?`,
  `account?`).
- `pool_classes`: name -> `{prefix, numbers, retention}`: the local
  replica's rotating pools. A pool of `storage.yml` named `<prefix><n>` of a
  class an entry targets is a replica of the entry's one source pool: both
  have `key: file`, and the replica's key slot points at the source pool's
  (it receives the source's encrypted datasets), so the rotation adds no
  slot.
- `entries`: name -> `{host, source, target, schedule, engine?, timeout?,
  stale_after?, lock_group?, upload_limit?, runbook?, prune?, check?,
  verify?}`. `source` is `{zfs: [roots]}` (on the host's pools), `{service:
  <name>}` (its type declares `restore: {dump, guard?, load?}`) or `{tree:
  [paths]}`; `target` is `{restic: <repository>}` or `{zpool_class:
  <class>}`. A service names its entry with `backup:`.
  `backups_on(site, host)`, `restorable(site, service)`. No query crosses
  sites.

### virt.yml

- `storages`: name -> `{type, backing, nodes}`: `type` is `dir`, `lvmthin`
  or `zfspool`; `backing` the directory, thin pool or dataset; `nodes` the
  hosts that carry guests and see it.
- `images`: name -> `{kind, family, arch, source, cloud_init, version?,
  sha256?, ostype?, secure_boot?}`: `kind` is `template`, `cloud`,
  `appliance` or `iso`; `cloud_init` is `pve`, `nocloud` or `none`;
  `secure_boot` says the image boots with Secure Boot on (default false).
- `clusters`: name -> `{members, master, link, ha?, qdevice?}`: every member
  holds an address on the `link` segment and is in one cluster only;
  `master` is the member the others join; `qdevice` a `qnetd` service. No
  cluster: single nodes.
- `templates`: family -> `[{version, image}]`, the cloud node registry.

Queries: `guest(site, host)` (vmid, node, size, `onboot`, startup, storages,
image, NICs with the parent's bridge, mounts, the kind's keys),
`guest_mounts` (declared slots kept, the rest take the free slots in the
order of their source), `memory_budget(site, node)` (the profile's memory
less its reserve against the guests that start with the node, a guest
without `memory` counted at its kind's default,
`guests.GUEST_MEMORY_DEFAULT`: 512 MiB for a container and a VM, the
hypervisor's config defaults (Proxmox `pct.conf` and `qm.conf`), while `guest()` keeps `memory` unset;
where the profile declares `memory`, the loader refuses a node whose
`onboot` guests take more than total less reserve, and where it is silent
the budget stays a query), `cluster_peers`,
`cloud_templates(site, family)` and `connection(site, host)`: `ssh` to the
first address on the host's `ssh` endpoint, IPv4 first, where the first
matching rule (the host's, and the appliance's where the traffic crosses
it) admits every prefix of the site's `controller` on the endpoint's port,
counting declared flows and derived flows other than a command account's
caller flow (a forced command is no session), else `pct` through the parent's connection; otherwise refused, naming the
flow that denied each address or that no rule admits it (a container
refused because its node is names the node and gives the node's reason).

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
order), else derived from consumption: first the hosts nothing depends on,
then those others depend on (the server of a mounted share, the directory,
a resolver or time server others use, the target of a flow from another
host). A host that carries guests is in no tier.

### observability.yml

- `alerting`: `{receivers, digest?, relay?, runbook_base?}`; a receiver is
  name -> `{kind, driver?, settings?, persons?, group?}` (`chat`, `mail`,
  `issues`; persons need a `mail`); `digest` is `{receiver, schedule?}`;
  `relay` the mail relay `host:port`.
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
`monitored_units(site, host)` is the units of the services it provides, of
its jobs and of the blocks of its types and classes; `diag_nouns(site)` the
active verbs. Scrape targets carry `instance` (the host name), `placement`
(a guest's parent) and the host's `classes`.

Base: class flags `presence` (`always`, `on-demand`, `ephemeral`; whether a
missing host is an incident) and `encrypted` (its hosts install onto an
encrypted layout); a host may state its own `presence`. `presence(site,
host)` (the host's, its declared classes', its implied classes', else
`always`), `expected_up(site)`, `install_layout(site, host)` (`encrypted`
or `plain` for machines, VMs and cloud VMs; none for the rest). The OS
family is not modelled; facts decide.

## Secret slots

The model names secret slots, never values; the secret store
(`doc/secret-store/index.md`) reads them through the model's view
(`fundament.secrets.site`). A slot is catalogue data, never a key in
Python:

- a type's or class's `secrets` block (see Catalogue): `host` slots derive
  per provider or member (`host/<host>/<key>`), `service` slots per service
  (`service/<service>/<key>`), `site` slots once while the entry is active
  (`site/<key>`);
- the product's `catalogue/slots.yml`, keyed by entity: `pool` (a file-keyed
  pool's `host/<host>/zfs-key-<pool>`), `volume`, `wireguard` and
  `wireless` (per interface of that type), `bmc` (per host whose hardware
  profile has a BMC, and the site's BMC slots once), `repository`
  (`site/backup/<repo>/...`), `provider` (per provider type; an
  `offsite-backup` provider has its `admin-key` and the quota `probe-key`),
  `receiver` (per alert receiver kind: `chat` a bot, `issues` a token, `mail`
  the optional `alerting/<name>/smtp` record, user and password, for a relay
  that asks for SMTP AUTH; absent, no AUTH), `person` (`password` on a site without a directory, the
  password itself, from which the crypt and SMB NT hashes derive at
  converge; a directory site's person slots are the people unit's),
  `account` (per kind) and `command-account`; `{name}` in a key is the
  entity's name and `when` narrows a row to a backend, an active entry or an
  entity attribute.

An `encrypted` class declares the host slot `disk-passphrase` with the
generator `password` (one passphrase per host, decision 26). The product
types and classes declare the credentials the area specifications name:
`identity` its admin and directory-manager passwords, `dashboards` its
admin password, `pxe` the installer passphrase and root hash (site),
`managed` the automation key (site), `firewall` the appliance's API pair,
root hash, config push key and optional firmware subscription. Two command
accounts carry a product default expiry of a year: `managed` contributes
`diag-agent` (the diag dispatcher's agent entrance, the kit program
`fundament-diag-dispatch agent`, `from: site`: its reach is the site's
`command_callers` entry, inactive without one; its key is
the diag agent key), and `log-source` contributes `log-pull` (the sink's
providers pull the directory over the distribution's `/usr/bin/rrsync
-ro`).
`site.yml` `shared_slots` (`{disk-passphrase: site/disk-passphrase}`)
makes every entity's slot of that key a pointer at one ref, the owner; it
shares slots a catalogue type or class declares (looked up first, so a
catalogue slot keyed like a row is shared), and any other key that names a
`slots.yml` row (a person's `password`, an account's `keytab`, a pool's
`zfs-key-<pool>`) is refused. An entity's own `secrets: {<key>: <ref>}`
(on a host, a service, a person or an account) makes that entity's slot a
pointer and wins over `shared_slots`.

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

## Identifiers and export

Every declared entity has a stable key, `<site>/<kind>/<name>[/<name>]`
(`fundament_model.entity_keys`): `example/interface/fw/vlan10`,
`example/attachment/office/2`, `example/dataset/tank/homes`. An export to
NetBox or Infrahub keys its objects on these, so a re-export updates
instead of duplicating. Each site is one namespace (a NetBox VRF and site,
an Infrahub namespace): two sites may reuse address space. Classes export
as tags named after the class, inside the site's namespace. Derived objects (addresses, pools,
services per provider) are exported, never read back.

## A second site

A second site is a directory of its own, written like the first: there is
no inheritance between sites. A portable part of a site is more segments,
routed somehow, with hosts and services declared like anywhere else.

## Revisions

- 1 - the prototype: address plan, hosts, services, flows, storage.
- 2 (`fundament-model` 0.2.0) - no twin, one role per segment, DHCP and PXE
  as services, the Aerleon export, stable keys.
- 0.3.0 - the secret store binding (`site.yml` `secrets`) and the site view.
- 3 (`fundament-model` 0.4.0) - the catalogue in the package with a site
  layer, typed parameters and catalogue blocks; interfaces and host
  network attributes, hardware board facts; service types for every area,
  search lists and name flags; egress, masquerade, internet and interface
  targets, derived flows; guests, clusters and the mount row; pools,
  snapshots, volumes, shares per protocol and backups; persons for both
  account backends, grants, accounts and command accounts; presence,
  maintenance and observability; publications, certificates and public
  records; the secret site view.
- 0.4.1 - the revision 3 review fixes: one login grammar; pointers checked
  like derived slots, `shared_slots` on catalogue slots only, no prefix pairs;
  account auth backed by a slot row; name clashes and the product's system
  logins refused; `*.yaml` files refused; derived client flows named per
  provider; the DHCP broadcast term; forward port clashes refused; the memory
  budget a loader check; the directory's id range; `egress: allow` rendered;
  `site.yml controller` and `connection` from it; diag identities validated,
  replica pools on their source pool's key; the product's credential slots.
- 0.4.2 - the second revision 3 review fixes: a directory's `id_range` starts
  at 1000 or above; the subset rule compares effective rules (a segment,
  interface or internet target by its prefixes; ICMP types); a duplicate is
  one with the derived flow's effect (class `normal`, no `log`); the site
  layout is closed (any suffix case, nested and unknown directories); a
  diag identity is a person or `diag-agent`; the group `sshd` is reserved;
  `shared_slots` looks up catalogue slots before slots.yml rows; a command
  account `from: site` takes its callers from `policy.yml command_callers`,
  inactive without them, and `connection` ignores caller flows; a mail
  receiver's optional SMTP AUTH record; the memory budget counts guest
  defaults and keeps the profile's `memory_reserve` free.
