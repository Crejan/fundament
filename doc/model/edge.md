# Publications, certificates and public records

How a service is published through a reverse proxy, how its certificate is
issued and delivered, and what the public zone holds. Fields:
[model/README.md#servicesyml](../../model/README.md#servicesyml)
(publications and TLS),
[model/README.md#dns-recordsyml](../../model/README.md#dns-recordsyml),
[model/README.md#siteyml](../../model/README.md#siteyml) (providers).
Parsing and checks are `load_edge.py`; queries `edge.py`.

## Publications

A binding's `publish` is a list: one entry per set of names served through
one proxy (a service of a type flagged `proxy`: the product's
`reverse-proxy`, or a site's own proxy type) or by the service itself
(`self`). `edge.is_proxy` and `edge.proxies` read the flag; a `via` on a
type without it is refused at load.
Two rules are load-bearing and checked at load:

- **`auth` is required, never defaulted.** `none` is admissible only on a
  type flagged `own_auth` (it authenticates its own users) or with a
  `listen` restriction, which counts as the source restriction. A service
  cannot end up public and unauthenticated by omission.
- **A plain upstream** (no TLS between proxy and service) is admitted only
  on a `backend` segment or on the proxy's own host (loopback);
  `insecure` upstream TLS is an explicit value.

`publications(site, proxy)` is what a proxy renders: every publication
through it, the upstream resolved on a segment the proxy holds an address
on, auth and listen address, and the type's `publish_defaults` laid under
the publication (locations, rate-limited paths, root redirect, paths kept
off a public publication; the publication wins,
[idp.md#publish-defaults](idp.md#publish-defaults)). An `auth: oidc`
publication needs a type flagged `oidc_gate`: the gate runs on the serving host and the proxy
stays generic; it is that service's client of the IdP
([idp.md#derived-clients](idp.md#derived-clients)). A type flagged
`trusts_proxy` reads the forwarded headers. A proxy's `redirects` and a static site's `sites` are
typed parameters of their types. The `map` type checks only that
`redirects` is a mapping; what its keys and targets must be is the
README's ([model/README.md#servicesyml](../../model/README.md#servicesyml)).

## What a publication contributes

- Every published name, alias and redirect name answers at the proxy's
  address in `names()` ([services.md#names](services.md#names)), so every
  name the certificate covers resolves.
- Where the proxy (or the self-publishing service) has an `exposure`, those
  names are public records at the exposed address
  ([Public records](#public-records)).
- A proxy reaches each upstream on another host by a derived flow
  ([policy.md#derived-flows](policy.md#derived-flows)).

## TLS and certificate delivery

A binding's `tls` is `none`, `acme`, `internal-ca`, `provider` (the hosting
provider issues; the product only probes) or `{mode: acme, delivery:
self}` (the service issues for itself). One issuer (an `acme-issuer`
service) holds the DNS credential; every other ACME certificate reaches its
consumer by a derived delivery:

- `share` for a guest of the issuer's node: the issuer's store dataset (the
  `acme-issuer` parameter `store`, a typed parameter with a product default
  path) is mounted read-only into the consumer, its own directory only, at `/etc/ssl/acme`, by a derived mount row
  ([virt.md#mount-rows](virt.md#mount-rows)); a share delivery without such a
  dataset is refused;
- `push` everywhere else: the receiving half is a command account `at:
  push-consumers` on each consumer host
  ([people.md#command-accounts](people.md#command-accounts)).

`certificates(site)` gives, per consumer host, the primary name, the SANs
(every alias and every redirect name the proxy answers), the delivery, the
issuer and the units. `cert_probes(site)` probes every name the
public zone answers for a publication, on port 443.

## Providers

`site.yml` `providers` are external services the site uses, each `{type,
...}` with fields per type from the product vocabulary: `acme`,
`web-hosting`, `public-dns`, `mesh`, `cloud`, `offsite-backup`
([storage.md#backups](storage.md#backups)). A site with ACME names an
`acme` provider and binds an `acme-issuer` service. The `cloud` provider:
[cloud.md#the-provider-entry](cloud.md#the-provider-entry). Each provider type
has its own secret slots ([secrets.md#entity-slots](secrets.md#entity-slots)).

## Public records

`public_records(site)` derives the public zone from the published and
redirect names, the hosts' `public` extra names and each booking estate's
anchor endpoint, and adds the records `dns-records.yml` declares. An
endpoint record, and a `public` extra name on a cloud VM, is `dynamic`: it
names the host and carries no value, since the provider's address changes
on a rebuild and only the provider driver knows it; the driver fills it
([cloud.md#booking-estates](cloud.md#booking-estates)). The reconciler is additive: it deletes
only what `remove` lists, and only where the `public-dns` provider sets
`deletes: true`. A record that vanishes from the model is therefore left
in the zone until a person lists it; nothing is deleted by inference.
`None` without a `public-dns` provider.
