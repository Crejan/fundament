# Publications, certificates and public records

*Explanation.*

How a service is published through a reverse proxy, how its certificate is
issued and delivered, and what the public zone holds. The site's authorities side by
side: [certificates.md](certificates.md); names inside and public: [names.md](names.md).
Fields:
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
Three rules are load-bearing and checked at load:

- **`auth` is required, never defaulted.** `none` is admissible only on a
  type flagged `own_auth` (it authenticates its own users) or with a
  `listen` restriction, which counts as the source restriction. A service
  cannot end up public and unauthenticated by omission.
- **A plain upstream** (no TLS between proxy and service) is admitted only
  on a `backend` segment or on the proxy's own host (loopback);
  `insecure` upstream TLS is an explicit value. `upstream_tls: plain`
  acknowledges the hop on any segment: the segment carries the upstream in
  clear and the site accepts that (a one-segment site has no backend); the
  binding passes the upstream unchanged and every consumer takes it.
- **The proxy's own name** is taken by a publication only at a `path`: a
  name the serving host holds at that address admits a path publication
  (`resolve_names` leaves the name the host's); a whole-name publication
  or an alias under it is a duplicate name
  ([../edge.md#nginx_reverse_proxy](../edge.md#nginx_reverse_proxy)).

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

An `auth: network` publication names its sources: `segments` of the site,
`foreign` rows of `policy.yml` ([policy.md](policy.md)), `mesh` providers of `site.yml` that
state a `prefix`, or any of them, so a mesh can reach a published name. A
segment, foreign or mesh name that does not exist is refused at load. What the
publication admits is one derivation, `edge.network_allow(site, auth)`: the
prefixes of the segments (v4 and v6) and of the foreign rows, in the order
named, once each; the product's proxy renders its allow list from it and
`site_publications` hands it to a site's proxy as `auth_allow`
([site-roles.md#values-from-the-model](site-roles.md#values-from-the-model)).

### A publication on its own port

A publication is served on its proxy's `https` endpoint port unless it states
`port`: an admin console beside a service's public publication, answered to
one pool on a port of its own. Such a publication goes through a proxy (never
`self`, which serves on its endpoint's port), binds one address (`listen`)
and names its sources (`auth: network`): the pass derives from them, one
implicit flow of kind `publication` per source
(`publication-<service>-<name>-<source>`), to the proxy's `listen` address on
that port, at the router and on the proxy
([policy.md#the-kinds](policy.md#the-kinds)). The load refuses a port an
endpoint of the proxy holds (it listens on every address) and a port two
publications of one proxy state with different `listen` segments, naming
both. The server block, its aliases' redirect, the landing link, the IdP's
admin URL, the certificate probe, the `site_publications` row and the
handbook's address carry the port.

## What a publication contributes

- Every published name, alias and redirect name answers at the proxy's
  address in `names()` ([services.md#names](services.md#names)), so every
  name the certificate covers resolves. One exception: a name (or alias)
  that is a live `public` name of the cloud VM serving the publication (the
  provider for `via: self`, the proxy's host for `via: <proxy>`) derives no
  site name, unless the publication has a `listen` segment. Public DNS answers
  it with the VM's dynamic record ([hosts.md](hosts.md#the-fqdn-and-a-hosts-name-on-a-segment)), and a
  site client reaches the provider's address like any other client. The VM's
  own names under its tunnel zone stay. The certificate, the proxy's server
  names, the IdP's redirect URIs, the certificate probes and the public records
  are built from the publication's names and do not change. The site-CA and
  SSH host certificate principals (`ca_names`) do: they lose the name.
- To keep such a name internal, the VM does not mark it `public`. The
  publication's name is then a site name at the VM's first address, as for
  any publication, and the VM gets no dynamic public record for it. A name
  that public DNS answers with the provider's address while the site's
  resolvers answer the tunnel address (split horizon on purpose) cannot be
  stated today. A `listen` publication keeps its name at the segment's
  address, but it is bound to that segment only, so the public record would
  lead nowhere for it.
- Where the proxy (or the self-publishing service) has an `exposure`, those
  names are public records at the exposed address
  ([Public records](#public-records)).
- A proxy reaches each upstream on another host by a derived flow
  ([policy.md#implicit-flows](policy.md#implicit-flows)).

## TLS and certificate delivery

A binding's `tls` is `none`, `acme`, `internal-ca`, `provider` (the hosting
provider issues; the product only probes) or `{mode: acme, delivery:
self}` (the service issues for itself). One issuer (an `acme-issuer`
service) holds the DNS credential; every other ACME certificate reaches its
consumer by a derived delivery:

- `share` for a guest of the node of an issuer that node runs (a container of a Proxmox node, the
  one `acme_run_timer` starts): the issuer's store dataset (the
  `acme-issuer` parameter `store`, a typed parameter with a product default
  path) is mounted read-only into the consumer, its own directory only, at `/etc/ssl/acme`, by a derived mount row
  ([virt.md#mount-rows](virt.md#mount-rows)); a share delivery without such a
  dataset is refused;
- `push` everywhere else, the guests of an Incus host's issuer and an issuer on a VM or a machine
  included, which are standalone ([../edge.md#acme_issuer-acme_run_timer-acme_cert](../edge.md#acme_issuer-acme_run_timer-acme_cert)):
  the receiving half is the `acme-issuer` type's
  command account `cert-push`, `at: push-consumers` on each consumer host
  ([people.md#command-accounts](people.md#command-accounts)), with its
  grant `cert-install`; the issuer sends key and chain at its converge
  ([../edge.md#cert_receive](../edge.md#cert_receive)).

`tls: internal-ca` gives the provider a certificate for the same names,
delivery `site-ca`: signed by the site CA on the controller at the
provider's converge. Either delivery is installed where the provider's
type says (`certificate: {key, chain, reload}`); a type without that block
takes none and its certificate stays in the store.

`certificates(site)` gives, per consumer host, the primary name, the SANs
(every alias and every redirect name the proxy answers), the delivery, the
issuer and the units.

## Providers

`site.yml` `providers` are external services the site uses, each `{type,
...}` with fields per type from the product vocabulary: `acme`,
`web-hosting`, `public-dns`, `mesh`, `cloud`, `offsite-backup`, `hosted-ldap`, `oidc-issuer`,
`smtp-relay` ([storage.md#backups](storage.md#backups), [operations.md#the-mail-relay](operations.md#the-mail-relay)). A site with ACME names an
`acme` provider and binds an `acme-issuer` service. The `cloud` provider:
[cloud.md#the-provider-entry](cloud.md#the-provider-entry). Each provider type
has its own secret slots ([secrets.md#entity-slots](secrets.md#entity-slots)).

An `acme` provider's `register_account_and_agree_to_terms` is the site's one statement that the
issuer registers an account at the CA, or keeps the one it has, and agrees to the CA's terms in the
site's name; the rule is [../adr/a-vendors-terms-are-agreed-only-by-one-site-value-that-names-both.md](../adr/a-vendors-terms-are-agreed-only-by-one-site-value-that-names-both.md).
Only `true` states it. Left out, the issuer's host has a refused input
([findings.md#finding-refused-input](findings.md#finding-refused-input)): `fundament check` lists a
`finding:` line naming the provider, its directory and `meta.termsOfService` of the directory
document, where the CA publishes its terms (RFC 8555 section 7.1.1), the pre-flight refuses a
converge of that host before anything changes, and the site's other hosts converge. `false` is
refused at load, with the line that a site which does not agree drops the provider and every `tls:
acme`.

An `acme` provider's `dns_hook` is the ACME client's name for the DNS host's
API, and the record `service/<issuer>/dns-env` holds the variables that hook
reads. For the zones the product's `public-dns` drivers manage:

| `driver` | `dns_hook` | Variables of `dns-env` |
|---|---|---|
| `ionos` | `dns_ionos` | `IONOS_PREFIX`, `IONOS_SECRET`: the two halves of the API key `<prefix>.<secret>` |
| `hetzner` | `dns_hetznercloud` | `HETZNER_TOKEN`: the project's Cloud API token, the value of `site/provider/<provider>/token` |

`dns_hetzner`, the hook of Hetzner's retired DNS console API, is refused.

A `web-hosting` provider states `host` (a DNS name), `account`
(the login the provider names, [people.md](people.md#logins): it may start with a digit),
`docroot` (a relative path of plain segments), `transport` (`sftp`
or `rsync`), `keep` (plain names under the docroot that are another
publisher's) and `known_hosts`, the host's key lines as `ssh-keyscan` prints
them, each starting with the host: the deploy pins to them and refuses a
provider without. A `static-site` service's site with a `target` may carry
`source: {git, ref?, build?, dist?}`: the repository URL (https, ssh or the
scp form), the ref (default `main`), the make target that builds it (a plain
name; none means no build) and the directory the build leaves (default the
clone's root, `.`). Every value is a plain word, since they reach the
deploy's mirror script and argv. `web_deploy_inputs(site, service)` gives
the one targeted site's source and provider with the deploy key's slot, and
refuses none or several targeted sites, a site without a source and a
provider without `known_hosts` by name. A `mesh` provider states `driver`
and `management` ([../network.md#the-mesh-peer](../network.md#the-mesh-peer)), `dns:
{domain}` where its client brings a resolver ([services.md](services.md#several-dns-services-one-choice)),
and `api` where its management's API base is not the `management` URL's origin; `prefix`
(and `prefix6`) and `members` state the mesh as a source and the group its policies admit
([../network.md#the-meshs-management](../network.md#the-meshs-management)).

## Public records

`public_records(site)` derives the public zone from the published and
redirect names, the hosts' `public` extra names and each booking estate's
anchor endpoint, and adds the records `dns-records.yml` declares. An
endpoint record, and a `public` extra name on a cloud VM, is `dynamic`: it
names the host and carries no value, since the provider's address changes
on a rebuild and only the provider driver knows it; the driver fills it
([cloud.md#booking-estates](cloud.md#booking-estates)). The reconciler is additive: it deletes
only what `remove` lists, and only where the `public-dns` provider sets
`deletes: true`. A row of `remove` takes a name and type whole, or with
`values` only those, so a zone host's default MX or SPF goes while the
site's own stays; the load refuses a row that withdraws a stated record
([schema](../../model/README.md#dns-recordsyml)). A record that vanishes from the model is therefore left
in the zone until a person lists it; nothing is deleted by inference.
`None` without a `public-dns` provider.
