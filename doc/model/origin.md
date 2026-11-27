# A site's origin

*Explanation.*

A site may take hosts and identity from another site of its own repository, its origin: the
machines that travel to it from there, and the origin's realm, groups, accounts, access and
grants. The origin is read at load and composed into the site before validation; nothing is
generated, and nothing of the site writes to the origin. The decision draft:
[../adr/site-takes-hosts-and-identity-from-an-origin.md](../adr/site-takes-hosts-and-identity-from-an-origin.md).
Code: `fundament_model.origin` (the mapping, the composition, the finding),
`loader._origin` (the load), `loader.origin_root` (the path, for the converge).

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
```

Both keys are optional. `identity: origin` takes the origin's identity; `visitors` names the
classes whose machines visit and the segments their attachments map to, each with an index
offset (default 0).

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

**The finding.** Where a visitor's own firewall is on in the origin and admits a prefix of the
site's `admin-sources` to its sshd by no rule, the site's controller cannot reach it where it
visits: [findings.md#finding-visitor-ssh-unadmitted](findings.md#finding-visitor-ssh-unadmitted).
The fix is a flow in the origin (a foreign row of the visited site's prefixes to the visitor's
sshd), since the origin converges the machine.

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
of the site holds a checkout of the whole repository.

## What is not composed

Segments, services, storage, flows, persons and people, jobs and the catalogue stay the site's.
A host the origin runs that the site runs too, with its own placement (a stand-in), is written
by the site in full today.
