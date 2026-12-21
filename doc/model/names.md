# DNS and public names

*Explanation.*

Where every name of a site comes from, which of them the site's own resolvers answer,
which go into the public zone, and who asks whom. A site writes no list of DNS records for
its own hosts: names derive from segments, attachments, hosts and publications. Parsing is
`load_net.py` and `load_edge.py`; the names `resolve.py`, the public zone `edge.py`.
Terms: [terms.md](terms.md).

```mermaid
flowchart LR
  base[site.yml base_domain] --> inside
  seg[segment zone] --> inside[names the site's resolvers answer]
  att[attachment] --> inside
  extra[host names] --> inside
  pub[publications and redirects] --> inside
  pub -->|where the proxy is exposed| public[public zone]
  extra -->|public| public
  decl[dns-records.yml] --> public
  zone[dns-zone service] -->|filled by a source, forwarded| inside
```

## The names of a host

`base_domain` of `site.yml` is the domain everything inside the site lives under. Below, a
host `web1` attached to a segment with `zone: int`, base domain `example.org`:

| Name | Derives from | Example |
|---|---|---|
| attachment name | a row on a zoned segment, `<label>.<zone>.<base domain>`; the label is the owner, or `<owner>-bmc` for the board's NIC | `web1.int.example.org` |
| plain name | the same row with `plain: true` | `web1.example.org` |
| extra name | a host's `names` entry, under the base domain, or under the segment's zone with `zoned: true` | `docs.example.org`, `docs.int.example.org` |
| suffix name | each suffix in a `dns` binding's `suffixes`: a host's FQDN as its label alone, every other name under the base domain as its first label | `web1.lan` |

A row on a segment without a zone derives no attachment name, and a retired row derives none. An extra
name sits at one attachment: the one `at` names, else the host's one attachment on a
segment with `dhcp`. A `retired` extra name stays taken and is never answered. One name
written twice, case aside, is a load problem naming both homes.

## Which name is the host

| Query | The name | Used for |
|---|---|---|
| `query.fqdn(site, host)` | the label on the host's first own attachment on a zoned segment, in the order of `segments.yml` | the host's FQDN: its host TLS certificate's subject, the name `base` gives it outside a realm |
| `query.name_on(site, host, segment)` | the host's name on that one segment | a share server, a cluster peer |
| `query.realm_name(site, host)` | `realm.name` where the host states it, else its name on the segment the directory reaches it on | principals, the join, a realm member's hostname |

The FQDN rests on the declared segment order alone, so it does not move when a flow or the
controller moves. Rules, the realm name and what follows from a missing one:
[hosts.md#the-fqdn-and-a-hosts-name-on-a-segment](hosts.md#the-fqdn-and-a-hosts-name-on-a-segment),
[people.md#realms-domain](people.md#realms-domain).

## Published names

A publication's `names` and `aliases`, and a proxy's redirect names, are relative to the
base domain and answer at the proxy's address, or the service's own for `via: self`, so
that every name its certificate covers resolves
([edge.md#what-a-publication-contributes](edge.md#what-a-publication-contributes)). The one
exception is a name that a cloud VM also states as a live `public` extra name: public DNS
answers it, and the site derives none unless the publication has a `listen` segment.
Certificates and the names they carry: [certificates.md](certificates.md).

## Inside and public

The two sides are separate derivations from the same declarations.

| | Inside | Public zone |
|---|---|---|
| Query | `resolve.site_names(site)`; `query.live_names(site)`, the same without the retired ones; `query.names(site, host)`, one host's | `edge.public_records(site)` |
| Needs | `base_domain`, zoned segments | a `public-dns` provider in `site.yml`, with its `zone` ([edge.md#providers](edge.md#providers)) |
| Holds | attachment, plain, extra, published, redirect, realm and suffix names | published names and redirects of a proxy or service with an `exposure`, `public` extra names, estate endpoints, the rows of `dns-records.yml` |
| Address | the model's address | the exposure's address, or the `public` segment's for an extra name; a cloud VM's name or an estate endpoint has no value: `dynamic`, filled by the driver |
| Written by | the appliance's resolver overrides (`opnsense_converge`, area `host`, A records); `unbound_resolver` on a Linux host that provides the product's `dns`; a site role bound to `site_names` for a site's own resolver type ([site-roles.md#values-from-the-model](site-roles.md#values-from-the-model)) | `fundament play cloud.sync_public_dns`; a dynamic record by `fundament play cloud.provision -e host=HOST` ([../cloud.md](../cloud.md)) |

The product's `dns` service on a managed Linux host gets its names from
`fundament.network.unbound_resolver` (the live names, as the appliance answers them). A service of
a site's own type flagged `resolver` gets none: its site role reads them through the `site_names`
binding ([site-roles.md#values-from-the-model](site-roles.md#values-from-the-model)). A host's own
name in its `/etc/hosts` is written by `base` ([../linux.md#base](../linux.md#base)).

The public zone is reconciled additively. A record that leaves the model stays in the zone
until `dns-records.yml` lists it under `remove`, and is deleted only where the provider
sets `deletes: true` ([edge.md#public-records](edge.md#public-records)).

## Who resolves

- `resolvers(site, host)` picks the `dns` providers a host asks: those on its own segments,
  else the nearest address the declared flows admit. `dhcp_options` hands a pool's clients
  the same ([services.md#resolvers-and-time-servers](services.md#resolvers-and-time-servers)).
- With several DNS services, or a mesh that brings its own resolver, a host or class states
  `resolver` ([services.md#several-dns-services-one-choice](services.md#several-dns-services-one-choice)).
- A short name is tried in the segment's `search` zones (default its own zone), then the
  base domain, then `search` of `site.yml` ([services.md#search-list](services.md#search-list)).
- A `dns` service that is not on an appliance states `upstreams`: it forwards to them and
  never asks itself.

## Dynamic zones

Names that change between two converges, such as a cloud provider's running instances, get
a zone of their own: a `dns-zone` service, served by NSD on its host, filled by a source on
a timer, and forwarded to by every `dns` provider. It is no part of the names the resolvers answer (`live_names`):
[../network.md#dynamic-zones](../network.md#dynamic-zones), sources
[../cloud.md#zone-sources](../cloud.md#zone-sources).

## Name pools

The name pools of `names.yml` are something else: the list of names a new machine draws
from at intake, and the retired ones. They create no DNS record:
[../enroll.md#names](../enroll.md#names),
[model/README.md#namesyml](../../model/README.md#namesyml).

## One domain

`base_domain` is the one entry a domain change is. What is the base domain spelled in
another form is derived where the site states nothing, and a stated value wins
(`domain.py`):

| Where | Stated key | Derived from `base_domain` as |
|---|---|---|
| `site.yml` | `realm` | the domain in upper case |
| `hosted-ldap` provider | `users`, `groups` | `ou=Users,dc=...` and `ou=Groups,dc=...`, one `dc` per label |
| `hosted-ldap` provider | `admin_email` | `admin@<base_domain>` |
| `oidc-issuer` provider with `groups_api` | `admin_email`, `group_domain` | `admin@<base_domain>` and `<base_domain>` |
| `public-dns` provider | `zone` | `<base_domain>` |
| a segment's `portal` `sso` | `origin` | `https://<portal zone>.<base_domain>`, with `:<port>` where the `sso` states `port` |
| a segment's `portal` `sso` | `logout_return` | the origin and `/?do=logout` |
| `nginx_reverse_proxy` input | `nginx_reverse_proxy_index_logout_url` | the logout return of the site's one captive portal (level `derived`; none or several portals: empty) |
| `persons.yml` | `mail` | `<login>@<base_domain>` (as before) |

A stated value that equals its derivation is a finding, `redundant` (`fundament check`,
[findings.md](findings.md)): the site drops it, and the domain then changes in one place. A
site states a value only where it differs, for example a realm that is not the domain's
name or an admin account in another domain. A stated `origin` that is the portal name with
a port reads "state `port` instead", since `port` and `origin` are not stated together.

What stays stated, because the product cannot derive it: the realm's `domain`
([people.md#realms-domain](people.md#realms-domain)), whose presence opts the members of a
segment without a zone into a name under it and which a live realm fixes; a pinned
`webauthn.rp_id`, which a rename would orphan; and the inputs a site gives a role, such as the
chat server's administrator or an email template.
Those are the site's own words, found by the check where they must follow the domain: read the
names from the model ([`fundament query`](#reading-the-names)), never write them out a second time.

### Reading the names

`fundament query` prints one value of the loaded model per line, for a hand script or a page
that must not write a name out:

| Command | Prints |
|---|---|
| `fundament query domain` | the base domain |
| `fundament query realm` | the Kerberos realm |
| `fundament query host HOST` | the host's names, its FQDN first |
| `fundament query service SERVICE` | the names the service is published under, else its provider host's FQDN |

From Python the same are `site.info.base_domain`, `site.info.realm`, `query.fqdn` and
`query.names`, and `edge.publications`.

## What a site states

- `site.yml`: `base_domain`, `search`, the `public-dns` provider.
- `segments.yml`: `zone` and `search` per segment ([segments.md#zones-and-names](segments.md#zones-and-names)).
- `attachments/<segment>.yml`: `plain`, `retired` per row.
- `hosts/<host>.yml`: `names`, `resolver`, `realm.name`.
- `services.yml`: publications, `exposure`, a `dns` binding's `suffixes` and `upstreams`,
  `dns-zone` services.
- `dns-records.yml`: declared and withdrawn public records.
- `names.yml`: the name pools.

The tasks: [../operate/add-host.md](../operate/add-host.md),
[../operate/add-service.md](../operate/add-service.md).
