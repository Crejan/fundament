# The site model

One model per site holds every fact about it: its address plan, hosts,
services, who may reach what, identity and storage. Modules never store a
site fact; they derive their configuration from the model through the query
layer, the Python package `fundament_model` (`python/model/`). This
directory holds the schema (this file) and the product catalogue; site data
lives in the site's own repository, never here. The only sites in the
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
| guests of a hypervisor | host placement |
| host classes with implied ones, profiles | host classes + catalogue |
| service providers and endpoints | service + catalogue type |
| host firewall rules, appliance rules | flows + source groups + services |
| Aerleon definitions and policies | the rules above (`fundament_model.aerleon`) |
| scrape targets | services with a monitoring block |
| NFS exports and client mounts | shares |

The loader validates every reference and runs the derivations once; a site
that loads is a site every query can answer. Problems are collected and
raised together as one `ModelError`, each line naming the file, segment,
owner, service or flow it is about.

## Product catalogue: `model/catalogue/`

- `service-types.yml` - per type: `description`, `endpoints` (name ->
  `{proto, port}`: `proto` is `tcp`, `udp`, `icmp` or `icmpv6`; `port` a
  number or a range `"first-last"`, none for ICMP), `units`, optional
  `monitoring` (`{exporter, endpoint, path}`), `exports` (`nfs`: a provider
  serves shares), `leases` (a provider is the DHCP server of the segments its
  endpoints are on) and `boot_files` (firmware -> file a boot provider hands
  out through DHCP).
- `classes.yml` - per class: `description`, `profiles` (profile-table
  entries), optional `kinds` (host kinds it applies to), `implies` (classes it
  includes) and `guests` (a host of the class carries containers and VMs).
- `hardware/<profile>.yml` - per profile: `manufacturer`, `model` (unique
  together), `description`, `firmware` (`efi` or `bios`), `tpm`, optional
  `bmc` (`{protocol, console}`).

Vocabularies the code selects on are fixed in the package
(`fundament_model.entities`): segment roles, host kinds, interface types,
protocols, flow actions and order classes, TLS modes, NFS security flavours,
group tiers.

## A site directory: `sites/<site>/`

```
site.yml                   identity of the site
segments.yml               address plan
attachments/<segment>.yml  who holds which index on a segment
hosts/<host>.yml           one file per host
services.yml               what runs where
policy.yml                 source groups and flows
identity.yml               groups and access rules
storage.yml                pools, datasets, shares
jobs.yml                   scheduled jobs (stub)
```

Only `site.yml` and `segments.yml` are required. Every name is a slug
(lower case, digits, hyphens).

### site.yml

`name` (equals the directory name), `base_domain`, `realm` (upper case),
`prefix` (the prefix of exported class tags, `<prefix>-<class>`; paths,
unit, metric and environment names are the product's own,
`doc/host/index.md#product-names`),
optional `timezone`, `providers` (name -> `{type, ...}`: public DNS,
offsite backup, cloud) and `secrets` (`{type, routes?}`: the provider type
of the site's secret store, and `routes`, ref prefix -> the provider type
that holds the refs under it; `doc/secret-store/providers.md`).

### segments.yml

Segment name -> `{prefix, role, prefix6?, vlan?, gateway?, zone?,
interface_prefix?, dhcp?}`. A segment is an address plan and nothing else.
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
`classes`, `hardware` (a catalogue profile), `interfaces`, `names` and, for a
container or VM, `placement`.

- `interfaces`: list of `{name, type, mac?, members?, parent?, bridge?,
  description?}`. `type` is `ethernet`, `bond`, `bridge`, `vlan` or
  `wireguard`. A bond lists its `members` and pins its MAC (member 0's). A
  vlan names its `parent` and takes its MAC. An interface that is a port of
  a bridge names the `bridge`; the bridge takes the MAC of its first port.
  MACs are unique across the site; quote them, YAML reads `12:34:56:...` as
  a number.
- `names`: list of `{name, at?}`: extra names under the base domain, at one
  of the host's attachments, by default its only one on a segment with a
  pool.
- `placement`: `{parent, vmid, chassis?}`; the parent is a machine of a
  class with `guests`; vmids are unique per site. `chassis` keys are whole
  numbers in fixed units: `memory` in MiB, `disk` in GiB, `vcpus` a count,
  `startup` an order; `onboot` is true or false.

### services.yml

Service name -> `{type, provided_by, segments?, endpoints?, exposure?, tls?,
monitoring?, units?}`. `provided_by` is `{host: <name>}` or `{class:
<name>}`; a class must have at least one host. Endpoints come from the type;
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
servers, router, domain name, next server and boot files.

### policy.yml

`groups`: name -> `{segments?, hosts?, groups?}` (a VPN pool is a segment;
`any` is reserved for every address). `flows`: name -> `{from, to, action,
log?, order?, description?}`. `from` is a group name, `{segment: <name>}` or
`{host: <name>}`; `to` is `{service: <name>}` or `{segment: <name>}`;
`action` is `allow`, `deny` (drop silently) or `reject` (answer); `order` is
`early`, `normal` or `late`.

A flow becomes rules, one per address family and (protocol, ports):
`flows_to(site, host)` gives the host's inbound set (flows to a service it
provides, narrowed to its endpoints, and flows to a segment it is on);
`flows_between_segments` gives the appliance's set (only traffic that enters
one routed segment and leaves into another, keyed by the ingress segment).
Rules sort by order class, then deny and reject before allow, then the order
the flows are written in. A family without a source address yields no rule;
ICMP rules exist in IPv4 only, ICMPv6 rules in IPv6 only. Egress defaults
and NAT are not modelled yet.

`aerleon_export(site, targets)` turns these rules into Aerleon's YAML
structures: networks per segment, host, source group and service; services
per site service and protocol (ranges kept); one input policy per host the
flows reach and one forward policy per appliance, with one filter per
address family and one term per flow, protocol and ingress segment, in our
order, the flow description as the comment. `targets` maps `input` and
`forward` to Aerleon header targets (default nftables).

### identity.yml

`groups`: name -> `{tier, description?}` (`role`, `entitlement`,
`builtin`); `access`: class -> the groups that may log in on its hosts.
Group membership is not in the model.

### storage.yml

`pools`: name -> `{host}`. `datasets`: `<pool>/<path>` -> `{quota?,
backup?, mounts?}`, each mount `{host, path}` on the pool's host or one of
its guests. `shares`: name -> `{service, dataset?, export, clients, sec,
mount}`; the service is an `nfs`-type service with one host provider, the
dataset is mounted at `export` on it, `clients` is a group or `{segment:
<name>}`, `sec` is `sys`, `krb5`, `krb5i` or `krb5p`, `mount` is `{path,
options?, classes}`: the hosts of those classes mount it there.

### jobs.yml

Stub: name -> `{host, schedule}`.

## Identifiers and export

Every declared entity has a stable key, `<site>/<kind>/<name>[/<name>]`
(`fundament_model.entity_keys`): `example/interface/fw/vlan10`,
`example/attachment/office/2`, `example/dataset/tank/homes`. An export to
NetBox or Infrahub keys its objects on these, so a re-export updates
instead of duplicating. Each site is one namespace (a NetBox VRF and site,
an Infrahub namespace): two sites may reuse address space. Classes export
as tags named `<site prefix>-<class>`. Derived objects (addresses, pools,
services per provider) are exported, never read back.

## A second site

A second site is a directory of its own, written like the first: there is
no inheritance between sites. A portable part of a site is more segments,
routed somehow, with hosts and services declared like anywhere else.
