# A site's origin

*Explanation.*

A site may take hosts, catalogue and identity from another site of its own repository, its
origin: the machines that travel to it from there, the origin hosts it runs a copy of, the
origin's catalogue, and the origin's realm, groups, accounts, access and grants. The origin is
read at load and composed into the site before validation; nothing is generated, and nothing of
the site writes to the origin. The decision:
[../adr/site-takes-hosts-and-identity-from-an-origin.md](../adr/site-takes-hosts-and-identity-from-an-origin.md).
Code: `fundament_model.origin` (the mapping, the composition, the findings),
`catalogue.OriginLayer` (the catalogue layer), `loader._origin` (the load),
`loader.origin_root` (the path, for the converge).

## The origin

`site.yml`:

```
origin: ../lab
```

The path follows the rules of a shared roles directory
([site-roles.md#shared-between-the-sites-of-one-repository](site-roles.md#shared-between-the-sites-of-one-repository),
`site_roles.shared_root`): relative to the site, inside the site's repository, beside the site,
no link on the way. Beyond them:

- the origin is a site and loads as itself, first, with its own catalogue and roles; a problem of
  its load is the site's, each line naming the origin;
- one level: an origin that names an origin of its own is refused;
- one release: the origin's `release` equals the site's;
- `origin.yml` is the site's mapping, and refused without `origin`.

The origin's findings stay the origin's, and its secret store is never opened: the load reads
the origin's committed files, as it reads its own.

## The mapping, `origin.yml`

```
identity: origin
visitors:
  classes: [<class of the origin>, ...]
  segments:
    <segment>: {offset: <n>}
stand_ins:
  placement: {parent: <host of this site>, storage: <storage of virt.yml>}
  hosts: [<guest of the origin> | {<guest of the origin>: {note: <text>}}, ...]
```

Every key is optional. `identity: origin` takes the origin's identity; `visitors` names the
classes whose machines visit and the segments their attachments map to, each with an index
offset (default 0); `stand_ins` names the origin guests the site runs a copy of, and where it
places them. The origin's catalogue lies beneath the site's whenever there is an origin
([The catalogue](#the-catalogue)).

## Visitors

A visitor is an origin host of kind `machine`, not parked, whose classes (implied ones
included) meet `visitors.classes`, with an attachment on a mapped segment. All of them visit,
whether packed or not: a reservation for a machine left at home costs a name and an index.

Here a visitor is a host of kind `device`, `Host.origin` naming the origin, with no classes
and one attachment per mapped segment: its origin index plus the segment's offset, the MAC of
the origin interface the attachment names, its origin `plain` and `ipv6`. A BMC's attachment
and a retired one stay home. The site's DHCP server reserves the mapped address for the
origin's MAC, and its DNS answers the origin name there, so the machine itself changes nothing
when it moves.

What the load refuses:

| Refused | Why |
|---|---|
| a mapped segment missing on either side, or under another zone, or another base domain | a visitor keeps its origin FQDN |
| a visitor whose FQDN would differ (its origin FQDN lies on a segment not mapped) | the same |
| a visitor with two attachments on one mapped segment | a device holds one per segment |
| a visitor whose attachment is static in the origin, or has no MAC | it would keep its origin address; it leases the mapped one by its MAC |
| a listed class the origin's catalogue does not hold | a typo would select nothing |
| a site host file named like a visitor, a site attachment it owns, a site attachment at an index it takes | one home per host |

A visitor is never a converge target of the site: a device is no inventory host, derives no
slot, and a `--limit` naming it is refused naming its origin
([../converge/index.md#targets-and-hubs](../converge/index.md#targets-and-hubs)). Its host key,
firewall, resolver and network configuration are the origin's, converged from there; the
site's store holds nothing of it. Its host page names its origin.

<a id="trust-in-a-visitor"></a>
**Trust in a visitor.** A visitor keeps the host certificates its origin's CA signs; the site
has its own CA ([../adr/every-site-has-its-own-ca.md](../adr/every-site-has-its-own-ca.md)).
`origin.visitor_trust` reads the origin's committed halves (`Site.origin.ssh_ca_public`,
`site_ca_cert`) into two renderings beside the site's own: the origin's root after the site's in
`/etc/fundament/tls/ca.pem` of every host here with a TLS certificate (`host_tls_roots`,
[../linux.md#host_tls](../linux.md#host_tls); refused while the origin lacks
`public/site/ca/x509.pub`), and the origin's `@cert-authority` line, its patterns every name a
visitor is reached by here and no other, on the handbook's hosts page for an ssh client to append
beside the site's `public/site/ca/ssh.pub`. The site renders no `@cert-authority` line of its own
for its hosts or its controller, which pins host keys, never a visitor's. A stand-in answers
under its origin name with a certificate of the site's CA, so the SSH line leaves it out; the
root takes no scope, so a certificate the origin signed for that name verifies here over TLS.

**The finding.** Where a visitor's own firewall is on in the origin and admits a prefix of the
site's `admin-sources` to its sshd by no rule, the site's controller cannot reach it where it
visits: [findings.md#finding-visitor-ssh-unadmitted](findings.md#finding-visitor-ssh-unadmitted).
The fix is a flow in the origin (a foreign row of the visited site's prefixes to the visitor's
sshd), since the origin converges the machine.

## Stand-ins

A stand-in is an origin guest (a container, a VM or a router VM: a host with a placement) that
the site runs a copy of: the origin host whole, kind, OS, classes, interfaces with their MACs,
names, values, chassis, vmid and features, with this site's `placement.parent` and `storage`
(none: the parent's default; a VM's EFI disk follows it). `Host.stand_in` names the origin.
Its attachments are the origin's on every segment this site holds by the same name, each with
its index, `static`, `plain`, `ipv6` and MAC; one on a segment the site lacks stays home.

A stand-in is a host of the site in every other respect: an inventory host and a converge
target, a `--limit` names it, its slots are the site's own (its own host key in the site's
store, never the origin's), and its classes and values resolve against the site's catalogue,
the origin's lying beneath it. Its host page names its origin.

**Its note.** The `note` its `hosts` entry gives is its note here. Without one, its origin
host's note stays only where it runs every role its origin host runs (`origin.settle`), since
that note may tell of a role it does not run here; otherwise its page carries none, and its
roles and services say what it does here. The origin's own pages keep the origin note.

**What it leaves behind.** Its values (`params`) for a role it does not run here, the booking
values of a service the site does not provide, say, are dropped once the site validates
(`origin.settle`): the load decides from the site's own role list. An attachment on a segment
the site lacks stays home. Both are a finding, one line per stand-in, never silent:
[findings.md#finding-stand-in-left-behind](findings.md#finding-stand-in-left-behind).

What the load refuses:

| Refused | Why |
|---|---|
| a name in `stand_ins.hosts` that is no host of the origin | a typo would take nothing |
| an origin host without a placement (a machine, a device) | a stand-in is a guest the site places |
| a `placement.parent` that is no host of the site | the site places it |
| a stand-in whose FQDN would differ: its first zoned attachment is on a segment the site lacks, or under another zone or base domain | it keeps its origin FQDN |
| a site host file named like a stand-in, a site attachment it owns, a site attachment at an index it takes, a name both a visitor and a stand-in | one home per host |

The rest the site's own checks hold: the parent carries guests, the storage is one of its
`virt.yml` on that parent, the vmid is free, the site has an image of the stand-in's OS.

## The catalogue

A site with an origin has three catalogue layers: the product's, the origin's (`catalogue`
and roles, merged as the origin loads them, `catalogue.OriginLayer`), and its own on top. The
origin's classes, service types, profiles, hardware and CPU rows, OS rows and site roles serve
the site as they serve the origin; the site does not restate them.

- A site row named like an origin row is refused, as one named like a product row is: a site
  adds rows under its own names ([catalogue.md#two-layers](catalogue.md#two-layers)).
- The origin's class values are the level `origin-class`, between `product-class` and
  `site-class` ([roles.md#parameter-values](roles.md#parameter-values)): on every host of the
  site of that class, the site's own included, product classes such as `managed` too. A site
  value for the same class and key wins; the site catalogue page of the handbook lists it with
  the origin value it replaces.
- The origin's site roles resolve from the origin's roles directory (`site.yml site_roles` of
  the origin, else its `collections/`, `RoleSpec.origin` naming the origin); where both sites
  share one directory, its roles are both sites' and are read once. The converge checks the
  origin's directory's tree too and the snapshot carries it ([The converge](#the-converge)).
- `fundament doc SITE` writes the catalogue reference of the origin's catalogue, its rows
  beside the product's, so the site catalogue page links an origin row the site takes to its
  entry there.

## Identity

`identity: origin` takes the origin's `identity.yml` whole: realm, groups, access, grants,
accounts, relying parties, certificates, entitlements and their mappings
(`Identity.origin` names the origin). The site then holds no `identity.yml`, and its
`site.yml` `realm` equals the origin's; both are refused otherwise. Persons and people stay the
site's own, in groups of the taken identity. A mapping of a catalogue entitlement whose class
has no host here is inert, not refused: the origin keeps it for its own hosts.

## The converge

The boundary checks the origin's directory as a site directory (no ignored file a reader
reads, no link, no converting attribute), and the snapshot carries it beside the site at its
path in the checkout, with the roles directory it shares
([../converge/index.md#the-snapshot](../converge/index.md#the-snapshot)). The load of a run
reads the origin from the snapshot, read-only. An origin's checkout is the site's: a controller
of the site holds a checkout of the whole repository. A stand-in that runs a site role of the
origin's layer stages it from the origin's roles directory in the snapshot
(`targets.site_role_sources`); the run checks that directory's tree as it checks the site's.

## What is not composed

Segments, services, storage, flows, persons and people, jobs, backups and the virt rows
(storages, images, clusters) stay the site's. A stand-in's services are the site's to bind:
a service the origin's `services.yml` provides on it is not one here until the site's
`services.yml` says so.
