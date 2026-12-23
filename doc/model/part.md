# A part of a site

*Explanation.*

A part of a site is a setup that travels: a node of its own, twins of some of the site's
guests on it, and the site's machines of some classes, on address ranges of its own. The site
describes it in one file, `parts/<name>.yml`, and it loads as a load of its own. From outside
it is one site with a part; inside it is two loads: the site's holds nothing of the part, and
the part's holds no host or address of the site's own. The part has no `site.yml`, catalogue,
identity, store or CA of its own. The decision:
[../adr/part-of-a-site-is-described-in-one-file.md](../adr/part-of-a-site-is-described-in-one-file.md).
Code: `fundament_model.part` (the file, the rules, the composition, the findings),
`loader._load_part` (the load).

## The two loads

| Path | Load |
|---|---|
| `<site>` | the site: its files, without the host files that name a part; `parts/` is read by name only |
| `<site>/<part>` | the part `parts/<part>.yml` describes: the site loads first, as itself, and the part is composed from it |

`load_site` takes either path (`part.split_path`: a path that is no directory, whose last
component names a file of `parts/` in the directory above). A part's name is the name of its
load (`SiteInfo.name`; `SiteInfo.part_of` names the site), under the rules of a site's name,
and no directory of the site carries it. A problem of the site's load stops the part's, under
one line naming the part. A broken part file never stops the site.

A host file belongs to a part by `part: <name>` ([hosts.md](hosts.md)): the site's load leaves
it out, that part's load takes it. A part's own machines are its node, and what else only it
has (its router, a workstation guest).

**The node's row at home.** A row of the site's attachments may keep naming a part's own
host: its address at home, so that nothing else takes it, and its name. The site's load
holds such a host as a device with that row would be held: the address reserved, the name
served, no class, no role, not in the inventory, never converged; the row is a device's (no
`interface`, its MAC on the row where it leases). The site's lock and findings are those of
a site that states the device. A part's own host without a row in the site is left out.

## The file, `parts/<name>.yml`

What makes the part:

```
node: <host of the part>
controller: {segment: <segment of the part>} | {group: <group of its policy>}
twins: [<guest of the site> | {<guest of the site>: {note: <text>}}, ...]
twin_storage: <storage of the part's virt rows>
travels: {classes: [<class of the site>, ...], offset: <n>}
ranges: {tag_offset: <n>, <segment of the site>: <prefix>, ...}
homes: [<login>, ...]
shares: [<share of the site>, ...]
not_needed: {<service of the site>: <reason>, ...}
```

Only `node` is required. Its own rows, each in the form of the site file of that name:

```
segments: {<segment>: <row of segments.yml>}
attachments: {<segment>: {<index>: <row of an attachments file>}}
services: {<service>: <row of services.yml>}
storage: {pools, datasets, shares, snapshots, volumes}
virt: {storages, images, clusters, guest_backups}
values: {<class>: {<role>.<option>: <value>}}
policy: {groups, flows, foreign, implicit_off, command_callers}
```

A problem in one of them names the site file whose form it has (`segments.yml`,
`policy.yml`).

## What follows from the site

| Of the site | In the part |
|---|---|
| `site.yml` | whole, under the part's name: base domain, realm, time zone, locale, release, mirrors, `default_os`, `site_roles`, `search`, `policy` modes; `controller` unless the file states its own |
| `catalogue/`, the site's roles | whole; `values` is a level of its own above the site's class values |
| `identity.yml`, `persons.yml`, `people.yml` | whole; a delivery whose type has no provider in the part is off there |
| `maintenance.yml`, `observability.yml` | whole |
| `segments.yml` | each segment of `ranges`, renumbered ([Segments](#segments)) |
| `hosts/` | the host files that name the part; the twins; the travelling machines |
| `attachments/` | the twins' rows at their index, the travelling machines' at theirs plus the offset |
| `services.yml` | each service whose provider is in the part, but those of `not_needed` ([Services](#services)) |
| `storage.yml` | each share of `shares`, as the site states it |
| `virt.yml` | the images |
| `policy.yml` | nothing: the part's flows are its `policy`, behind the derived rows ([The part never reaches its site](#the-part-never-reaches-its-site)) |
| `jobs.yml`, `backups.yml`, `dns-records.yml`, `cloud.yml`, `names.yml`, `vulnerabilities.yml` | nothing |

**The controller.** Where the controller runs is the site's (`site.yml` `controller`) unless
the file states `controller`, in the form of site.yml's. Where the site's names a segment or
a group the part has none of, the load refuses and names the key to write.

**Deliveries.** `people.yml` is the site's, whole, profiles and persons. In a part's load a
delivery whose type has no provider in the part is off, with its params, in every profile and
for every person: nothing is refused and nothing is written for it (`part.without_deliveries`).

**Homes.** An entry of `homes` is a login the site knows, a person's or an account's, and where
the site has a homes parent one with a home below it ([storage.md#homes](storage.md#homes));
another is refused. It is kept on the part (`Part.homes`) for the pack
([What the pack sends](#what-the-pack-sends)), and in the part's load that home is `received`,
with or without a row: the part's converge never creates, sizes or gives it. Every other home of
the part's load is made there, empty. A share of the homes parent listed under `shares` brings
the share, not its content.

## Segments

A segment of `ranges` is the site's row of that name with the part's prefix and, where the
site's row has a VLAN tag, that tag plus `tag_offset`. Role, gateway index, zone, interface
prefix, `dhcp`, `egress`, `masquerade` and `gateway_access` are the site's; `search` keeps the
zones the part holds. What stays with the site: `prefix6`, `gateway6`, `slaac`, `portal`,
`pool` and the note, since an IPv6 plan, a captive portal and a device's pool are the site's
own.

A segment the part states under `segments` is its own, whole: one the site lacks (a transfer
network), or one of the site's that differs here in more than its range. A segment has a range
or a row, never both. A range that overlaps a prefix of the site is refused. The site's order
comes first: a host's FQDN goes by it.

## Twins

A twin is a guest of the site (a container, a VM or a router VM: a host with a placement)
that the part runs a copy of: the site's host whole, kind, OS, classes, interfaces with their
MACs, names, values, chassis, vmid and features, placed on `node` with its root disk on
`twin_storage` (none: the node's default; a VM's EFI disk follows it). `Host.twin` marks it.
Its attachments are the site's on every segment the part holds by the same name, each with
its index, `static`, `plain`, `ipv6` and MAC; one on a segment the part lacks stays behind.

A twin is a host of the part in every other respect: an inventory host and a converge
target, with slots of the part's own (its own host key, never its original's), its classes
and values resolved in the part's load.

**Its note.** The `note` its `twins` entry gives is its note here. Without one, its note in
the site stays only where it runs every role its original runs (`part.settle`), since that
note may tell of a role it does not run here.

**What it leaves behind.** Its values (`params`) for a role it does not run here are dropped
once the part validates (`part.settle`), and an attachment on a segment the part lacks stays.
Both are a finding, one line per twin:
[findings.md#finding-twin-left-behind](findings.md#finding-twin-left-behind).

## Travelling machines

A travelling machine is a host of the site of kind `machine`, not parked, whose classes
(implied ones included) meet `travels.classes`, with an attachment on a segment both loads
hold by one name. All of them travel, whether packed or not: a reservation for a machine left
at home costs a name and an index.

In the part it is a host of kind `device`, `Host.travelling` set, with no classes and one
attachment per such segment: its index plus `offset`, the MAC of the interface its attachment
names in the site, its `plain` and `ipv6`. A BMC's attachment and a retired one stay behind.
The part's DHCP server reserves that address for the MAC, and its DNS answers the machine's
name there, so the machine itself changes nothing when it travels.

A travelling machine is never a converge target of the part: a device is no inventory host,
derives no slot, and a `--limit` naming it is refused. Its host key, firewall, resolver and
network configuration are the site's, converged from there.

**The finding.** Where a travelling machine's own firewall is on in the site and admits a
prefix of the part's `admin-sources` to its sshd by no rule, nobody administering the part
reaches it there:
[findings.md#finding-travelling-ssh-unadmitted](findings.md#finding-travelling-ssh-unadmitted).
The fix is a flow in the site (a foreign row of the part's prefixes to the machine's sshd).

What the load refuses, of twins and travelling machines:

| Refused | Why |
|---|---|
| a twin or a travelling machine whose FQDN would differ: its zoned segment is none of the part's, or lies under another zone | it keeps its FQDN |
| a name in `twins` that is no host of the site, or a host without a placement | a twin is a guest the part places |
| a `node` that is no host of the part | the part places its twins on it |
| a travelling machine with two attachments on one segment, a static one, or one without a MAC | here it is a device that leases one address per segment by its MAC |
| a class in `travels` the site's catalogue does not hold | a typo would select nothing |
| a part's host file named like a twin or a travelling machine, a row of `attachments` one of them owns, a row at an index one of them takes | one home per host |

## Services

A service of the site is a service of the part when its provider is there: `provided_by:
{host}` names a twin, a travelling machine or a host of the part; `provided_by: {class}` names
a class a twin or a host of the part carries. The row is the site's, cut to the segments the
part has in every member that names segments: `segments`, an endpoint's `segments`,
`monitoring.via`, `exposure`, a forward's `segment`, a publication's `listen` and its network
sources. A service offered on none of the part's segments (its `segments`, or those of one of
its endpoints, name only segments the part lacks) is left out, without a word in
`not_needed`; an `exposure`, a forward or a publication that stands on a segment the part
lacks goes alone. `via` may come out empty: the scrape then takes the endpoint's segments,
and where the row names none, the provider's only segment
([services.md](services.md)). A service named in
`not_needed` is left out, with the reason the file gives. A row under `services` is the
part's own, in place of the site's row of that name: the services of its own router and node,
a twin's service that differs here.

**It works without the site.** Every service of the site that a travelling machine reaches
there by the site's rendered flows is a service of the part, or is provided by a travelling
machine, which brings it along, or is named in `not_needed`, or has a provider the part
still reaches: one with an address outside what the part is kept from
([The part never reaches its site](#the-part-never-reaches-its-site); the finding and those
rows read one set, `part._site_prefixes`), or a cloud guest with a public name, which stands
on its provider's address and on none the model holds. A provider whose public name stands
on one of the site's own public addresses is not reached: those are in the set. A service
that is none of these is a finding naming the service and the machines:
[findings.md#finding-part-lacks-service](findings.md#finding-part-lacks-service). The check
sees flows, not what a program does on its own (an agent that calls home, a package mirror).
A name in `not_needed` that is no service of the site is refused.

## The part never reaches its site

The load derives the rows that keep the part from its site: a foreign row `site` holding
every prefix of the site, IPv4 and IPv6, and its own addresses on a `public` segment, and per
segment of the part a flow `apart-<segment>` from that segment to it: `deny`, logged, `early`
and ahead of every row of the file, so no pass of the part comes before it
([policy.md#rules](policy.md#rules)). They are no rows of the file: a row named like one is
refused, and nothing in the file removes them (`implicit_off` names implicit flows, and these
are none).

The row holds the prefixes of the site's segments and the site's own public addresses,
nothing wider. A site that keeps a larger range for itself (a supernet, ranges with no segment
yet) writes its own deny row in the part's `policy`, beside the derived ones.

A segment the part states on a prefix of the site is the site's own network, the node's side
at home, and is no source of such a row. The node's own uplink is the host's, not a guest's,
and no rule of the part covers it.

## No CA

A part has no CA, neither its own nor its site's
([../adr/every-site-has-its-own-ca.md](../adr/every-site-has-its-own-ca.md)): it derives no
`site/ca/*` slot, its hosts run no `fundament.linux.ssh_host_cert` (the predicate `site_ca`),
its appliance writes no `trust` area whatever `opnsense_converge_areas` says, and its load
reads no file under `public/site/ca/`. Its hosts are reached by their pinned host keys, as
every run reaches them. What would take a certificate of a site CA is refused: a service of
type `ca`, a service with `tls: internal-ca`, a host of class `tls-host`, an end of an
`xprtsec` share, a provider of an approval service, an IKEv2 responder. The site's own CA is unchanged.

A twin that provides the site's directory is a restored copy of its realm: the row of that
service states `params.restored_copy: true`, or the load refuses, since the twin would
bootstrap a realm of its own.

## The store and the key

A part has no store of its own. Its refs are bare in the model, as a site's are
(`secret_slots.derive`); in the site's store they lie behind `parts/<part>/`, and its public
halves under `public/parts/<part>/`, in the layout of `public/`: a twin has its original's
name and a key of its own. The prefix is applied in one place, where a ref meets a provider
(`fundament_secrets.provider.Scoped`): a part's load is handed each provider scoped to the
part, and nothing it names resolves outside `parts/<part>/`. A site's store lists, checks
and reads none of it ([../secret-store/index.md#a-part-of-a-site](../secret-store/index.md#a-part-of-a-site)).
A part's slot list holds what something in the part reads. The slots of the site's alerting
receivers and providers (`site/alerting/*`, `site/provider/*`) are listed only where a host
of the part reads them (a twin of the alerting service, a mesh peer, a zone's host, a
backup the part states) or a play that takes one of its cloud hosts does; a value only the
site's controller uses is not filled a second time in the part's store.
A finding of a part names a missing half where it lies on disk and the command with the
part's path. The realm's CA (`public/realm-ca.pem`) is the site's, the same for a part's
restored directory.

A part's key is its site's with the part's name, `<site>.<base domain>+<part>`
(`site.site_key`; a `+` is in no name and no domain, so no site's key is a part's). Its
converge settings, run state and lock go by it (`SiteInfo.key`); the store, its settings file
and the record of whose store it is stay the site's (`SiteInfo.store_key`).

## What the pack sends

`fundament part pack --site <site dir>/<part>` sends the part what it travels with, from the site and
never back ([../operate/pack-part.md](../operate/pack-part.md)). What and between which two
hosts is read from the two loads together, `fundament_model.pack.plan`:

| Sent | From, in the site | Onto, in the part |
|---|---|---|
| each home of `homes` | `<homes parent>/<login>`, the one dataset of `storage.yml` with `homes` | `<homes parent>/<login>` of the part's `storage` |
| each share of `shares` but one of a homes parent | the share's `dataset` | the same share's `dataset` in the part, stated under its `storage` |
| the newest full directory archive, where the part holds a restored copy (`restored_copy`) | the dataset mounted at the directory server's backup directory | the dataset mounted at the copy's backup directory |

A home and a share travel as datasets and the archive between two datasets; what no dataset
holds is not sent, the pack names it as left to a hand, and `fundament check` asks no pack of
it. A share's dataset, and a listed home the part states a row of, is `received`
([storage.md#pools-and-datasets](storage.md#pools-and-datasets)): the first pack creates it.
One the part's node creates instead is empty and refuses the pack whole
([findings.md#finding-part-creates-pack-target](findings.md#finding-part-creates-pack-target)).
Everything of one side lies on one host.

**The two ends.** Each is a host as its own load reaches it: at the address the controller of
that load connects to (`guests.connection`, ssh itself, no jump and no `pct`), pinned on the
public half of its host key in its own load's directory of `public/`, admitted by its own
load's automation key. The run calls them `pack_source` and `pack_target`, words no model host
has. No name of either load connects anything: a twin carries its original's name, so the
dataset behind the site's directory server and the one behind the part's copy are found by
one guest name in two loads, and lie on two hosts. It is the one run whose agent holds two
automation keys and whose ssh configuration holds a host outside its load
(`converge.play.pack_binding`).

**The record and the freshness.** The pack keeps what the part holds in the part's run state,
`<state>/pack.json`, by the part's key: `archive` with its name and the time it was written,
`home/<login>` and `share/<name>` with the snapshot sent, each with the time of the pack.
`fundament check` reads it for the part
([findings.md#finding-part-not-fresh](findings.md#finding-part-not-fresh)).

## The commands

A part is `<site dir>/<part>` as the value of `--site` wherever a command takes the site; there is no option for the part.

| Command | Given the site | Given the part's path |
|---|---|---|
| `fundament check` | the site, then each part: its lines behind `part <part>: `, whether it is fresh among them, a closing line per load, the worst exit status | that part alone |
| `fundament flows` | the site's lock, then each part's under `part <part>:`; exit 1 while one differs | that part's; `--baseline`, `--apply`, `--prune` write the load named alone |
| `fundament secret slots` | the site's slots, then each part's with `part=<part>` | that part's |
| `fundament doc` | the site's handbook, with the model's pages of each part beside the site's | refused: a part has no handbook of its own |
| `fundament secret` `put`, `get`, `init`, `exists`, `list`, `rm`, `check`, `import` | the site's refs | the part's, behind its prefix; `init-store` is the site's alone |
| `fundament converge`, `play`, `ssh`, `cp` | a run of the site: none of a part's hosts | a run of the part: the boundary and the snapshot are the site's directory, the load and the store the part's |
| `fundament part ... build` | refused, with the form to use | the part's converges and plays in order, at home ([../operate/build-part.md](../operate/build-part.md)) |
| `fundament part ... pack` | refused, with the form to use | the archive, the homes and the shares, sent from the site ([../operate/pack-part.md](../operate/pack-part.md)) |

A run takes one load. A part's own host named in a run of the site (`--limit`, a play's
`-e`, the host of `ssh` or `cp`) is refused by name, with the part's path. The pack is the one
run that reaches a host of the other load, by address and key alone
([What the pack sends](#what-the-pack-sends)).

A part's lock is `parts/<part>.lock`, its proposed rows `parts/<part>.proposed`, beside its
file; neither is read by a load. `flows --accept` edits a site's `policy.yml` alone: a part's
rows are written into its file by hand.

A part has no `acknowledged.yml`: its finding is acknowledged in the site's, by an entry with
`part: <part>` beside `finding` and `reason`
([findings.md#acknowledged-findings](findings.md#acknowledged-findings)).

The handbook holds, under `parts/<part>/` and in a section of the navigation, the pages the
model gives for a load (hosts, network, flows, firewalls, storage, services, people), rendered
from the part's load; the start page names each part, and the catalogue page shows a part's
`values` as its class values. The handbook's own pages (start, where, reach, secrets,
operations, findings) are the site's alone: a part's findings and slots are `fundament
check`'s and `fundament secret slots`'s to name.

Every other command takes the site and refuses a part's path with the site's path to use
(exit 2): `person`, `ca`, `clients`, `controller`, `ssh-config`, the user guide, `iso` and the
intake commands but `flows`. A part has no persons, CA, clients, controller or handbook of
its own. The site's user guide holds each part: a block of a profile's ssh config and a page on
bringing data home ([../operate/publish-user-guide.md#a-part-of-the-site](../operate/publish-user-guide.md#a-part-of-the-site)).
The refusal lies where a command's `--site` becomes a directory
(`fundament_secrets.site.site_directory`): a command takes a part only by saying so there.

## What a part cannot say

A part has no catalogue rows, identity, persons or people of its own, no jobs, backups, public
records, cloud rows or name pools, and its `policy` modes are its site's. A ranged segment
carries no note (a YAML comment does), and a service that follows by host or class is kept
out by `not_needed` alone.
