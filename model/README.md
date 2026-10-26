# The site model

One model per site holds every fact about it: its networks, hosts, services,
who may reach what, identity and storage. Modules never store a site fact;
they derive their configuration from the model through the query layer, the
Python package `fundament_model` (`python/model/`). This directory holds the
schema (this file) and the product catalogue; site data lives in the site's
own repository, never here. The only site in the product is the invented
fixture under `tests/model/fixtures/sites/example/`.

## Declared and derived

A site declares the entities below, as pure YAML: no templates, no
expressions, no reference into another tool's variables. Everything else is
derived by the package and never written down:

| Derived | From |
|---|---|
| addresses (IPv4 and IPv6), CIDRs, gateways | segment binding + attachment index |
| DNS names | attachment + segment zone + base domain, `plain`, host `names` |
| DHCP reservations and pools | leased segments, rows with a MAC |
| guests of a hypervisor | host placement |
| host classes with implied ones, profiles | host classes + catalogue |
| service providers and endpoints | service + catalogue type |
| host firewall rules, appliance rules | flows + source groups + services |
| scrape targets | services with a monitoring block |
| NFS exports and client mounts | shares |

The loader validates every reference and runs the derivations once; a site
that loads is a site every query can answer. Problems are collected and
raised together as one `ModelError`, each line naming the file, segment,
owner, service or flow it is about.

## Product catalogue: `model/catalogue/`

- `service-types.yml` - per type: `description`, `endpoints` (name ->
  `{port, proto}`, the ports the software defines), `units`, optional
  `monitoring` (`{exporter, endpoint, path}`) and `exports` (`nfs`: a
  provider serves shares).
- `classes.yml` - per class: `description`, `profiles` (profile-table
  entries), optional `kinds` (host kinds it applies to), `implies` (classes it
  includes) and `guests` (a host of the class carries containers and VMs).
- `hardware/<model>.yml` - per model: `description`, `firmware` (`efi` or
  `bios`), `tpm`, optional `bmc` (`{protocol, console}`).

Vocabularies the code selects on are fixed in the package
(`fundament_model.entities`): segment roles, host kinds, protocols, flow
actions and order classes, exposure, TLS modes, NFS security flavours, group
tiers.

## A site directory: `sites/<site>/`

```
site.yml                   identity of the site
segments.yml               networks
attachments/<segment>.yml  who holds which index on a segment
hosts/<host>.yml           one file per host
services.yml               what runs where
policy.yml                 source groups and flows
identity.yml               groups and access rules
storage.yml                pools, datasets, shares
jobs.yml                   scheduled jobs (stub)
```

Only `site.yml` and `segments.yml` are required.

### site.yml

`name` (equals the directory name), `base_domain`, `realm` (upper case),
`prefix` (the product prefix in paths and unit names), optional `timezone`
and `providers` (name -> `{type, ...}`: public DNS, offsite backup, cloud).

### segments.yml

Segment name -> `{network, network6?, roles?, vlan?, gateway?, zone?, port?,
dhcp?}`. An address is (segment, index): the index counts from the network
address, so index 0 (the network address) and the last index (the broadcast)
are refused. `gateway` is the gateway's index. `zone` is a label under the
base domain; a segment without one carries no names. `port` is the default
port prefix of a host on the segment (`lan` gives `lan0`). `dhcp` says the
segment is leased. `roles` is how code selects a segment (`management`,
`trusted`, `guest`, `backend`, `vpn`, `public`, `pxe`), never its name; a
VPN pool is a segment with role `vpn`. IPv6 follows the hex-octet rule: the
last IPv4 octet is written as the hex digits of the interface id (`.66` is
`::66`), so a segment with `network6` needs an IPv4 network of /24 or
longer. Networks and VLANs must not overlap.

### attachments/<segment>.yml

Index -> `{owner, port?, static?, plain?, retired?, ipv6?, mac?}`. A key
written twice is refused (the YAML reader keeps the last silently). `owner`
is a host; `port` one of its ports (the segment's default where left out;
`bmc` is the BMC's own NIC, named `<owner>-bmc`). `static`: the owner
configures the address itself. `plain`: the name also lives on the base
domain. `retired`: the index is kept so it is not handed out again.
`ipv6: false` drops IPv6; `ipv6: "::a"` sets the interface id. `mac` only
for an owner without a ports table (a device). One owner:port per segment; a
leased row needs a MAC unless it is static or retired. The row at the
gateway index is the segment's router; when its owner is an `appliance`,
traffic between segments crosses it.

### hosts/<host>.yml

`kind` (`machine`, `container`, `vm`, `appliance`, `device`, `cloud_vm`),
`classes`, `hardware` (a catalogue model), `ports` (list of `{name, mac?,
members?, over?, description?}`: `members` makes a bond, which pins its MAC;
`over` a bridge or VLAN interface carrying another port's MAC), `names`
(list of `{name, at?}`: extra names under the base domain, at one of the
host's attachments, by default its only one on a leased segment), and for a
container or VM `placement` (`{parent, vmid, chassis?}`; the parent is a
machine of a class with `guests`; vmids are unique per site). MACs are
unique across the site; quote them, YAML reads `12:34:56:...` as a number.

### services.yml

Service name -> `{type, provided_by, segment?, endpoints?, exposure?, tls?,
monitoring?, units?}`. `provided_by` is `{host: <name>}` or `{class:
<name>}`; a class must have at least one host. Endpoints come from the type;
`endpoints` overrides one by name (`port`, `proto`, `segment`) or adds one.
`segment` is the segment every endpoint is reached on; an endpoint without
one listens on every address of its provider. `exposure` is `internal` or
`public`, `tls` is `none`, `acme` or `internal-ca`. `monitoring` overrides
the type's block (`via`: the segments a scraper reaches providers on, in
preference order) or switches it off with `false`.

### policy.yml

`groups`: name -> `{segments?, pools?, hosts?, groups?}` (`pools` are
segments with role `vpn`; `any` is reserved for every address).
`flows`: name -> `{from, to, action, log?, order?}`. `from` is a group name,
`{segment: <name>}` or `{host: <name>}`; `to` is `{service: <name>}` or
`{segment: <name>}`; `action` is `allow` or `deny`; `order` is `early`,
`normal` or `late`.

A flow becomes rules, one per address family and port: `flows_to(site,
host)` gives the host's inbound set (flows to a service it provides, narrowed
to its endpoints, and flows to a segment it is on); `flows_between_segments`
gives the appliance's set (only traffic that enters one routed segment and
leaves into another, keyed by the ingress segment). Rules sort by order
class, then deny before allow, then the order the flows are written in.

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

## A second site

An independent site is a new directory with its own files. A twin, a site
that keeps another's hosts, indices and names and moves only its networks,
is a directory whose `site.yml` says:

```yaml
name: <twin>
twin_of: <base site, a sibling directory>
rebind:
  <segment>: {network: <cidr>, network6: <cidr or null>}
```

Any other key in the twin's `site.yml` overrides the base's.
Every file the twin does not hold is read from the base; a file it holds
replaces the base's file whole (an attachment table, a host). A twin rebinds
only segments the base declares, and a base is no twin itself.
