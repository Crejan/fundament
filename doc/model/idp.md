# The identity provider

*Explanation.*

The site's single sign-on front: the `idp` service type, what a consuming
type declares to become a client, the external parties, and the queries the
IdP converge reads. Schema:
[model/README.md#the-identity-provider](../../model/README.md#the-identity-provider).
Queries and checks are `idp.py`; derived flows `derived.py`; publish
defaults `edge.py`.

## The idp type

`idp` is a product type like any other: bound in `services.yml`, active
while it has a provider
([catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule)),
carrying its slots, its bind account (an `accounts` block,
[people.md#accounts](people.md#accounts)), restore and observability
blocks, `publish_defaults` and the engine's client rules (`clients`,
[Derived clients](#derived-clients)). Its tier is `identity`
([roles.md#tiers](roles.md#tiers)).

Refused at load:

- an `idp` on a site without a directory: the IdP
  federates the directory and holds no users of its own (35 C1); a local
  user source is a separate unit, built when a site asks;
- two `idp` services: one issuer per site;
- an `idp` without a public publication: the issuer URL and every redirect
  derive from it;
- `browser_flow: passkey-only` without a recovery group, a recovery group
  that is no entitlement, and a WebAuthn `rp_id` that is neither the
  IdP's public name nor a parent of it.

The binding's parameters with no product default (`browser_flow`,
`sessions`, `offline_max`, `webauthn.rp_id`) are safety-relevant and
declared, never defaulted.

## An external issuer

A site that signs in at a provider's issuer runs no IdP engine: `site.yml` names a
provider of type `oidc-issuer` with its `issuer` URL, and no `idp` service (both at once
are refused: one issuer per site). `idp_issuer(site)` is that URL, with no account
console and no realm. The clients derive as below, but nothing converges them: the
operator registers them by hand at the provider from `fundament clients`, which
prints each client's id, redirect URIs, origins, logout URIs and secret slot. Every client
secret is then imported (gate `stop`) instead of generated; a gate's cookie secret stays
the site's own. No `idp-federation` or `oidc-<service>` flow derives: the issuer is
outside the site.

**Clients stay by hand.** Google offers no supported API to create the OAuth clients of "Sign in
with Google": the IAP OAuth admin API covered only IAP's own clients and is deprecated, and
`gcloud iam oauth-clients` belongs to workforce identity federation, not to these. The operator
creates each one in the Google Cloud console (APIs and Services, Credentials, Create credentials,
OAuth client ID, type Web application), pastes the redirect URIs and origins `fundament clients`
prints, and imports the secret into the slot it names.

**Services that sign in themselves.** Under an external issuer with `groups_api: google`:

- the dashboards (type `dashboards`, whose `sso` block this round adds) use Grafana's own
  `google` provider, which reads the user's groups itself through the Cloud Identity API with
  the user's token (scope `cloud-identity.groups.readonly`, that API enabled in the client's
  project); the role map names groups by mail; `hosted_domain` is the base domain. Its
  callback is the type's `google_callback`, `/login/google`. Under an external issuer without
  `groups_api` the binding refuses: Grafana's generic provider needs the issuer's endpoints.
- the remote console uses MeshCentral's `google` preset with the workspace's `customer_id` (an
  `oidc-issuer` field, required where the site has a remote console); the group of
  `remote-console-admin` is named by mail, and the product's patch of MeshCentral reads the signing
  person's direct memberships with their token. By hand at Google: the Cloud Identity API enabled in
  the client's project, the scope `cloud-identity.groups.readonly` allowed for the client, each
  administrator a direct member of a named group, and that group's members allowed to view its
  members ([../enroll.md#administrators-under-google](../enroll.md#administrators-under-google)).

**The captive portal admits the domain** (operator, 2026-11-18). Under an external issuer whose
token carries no groups, nothing between the provider and the appliance's OIDC plugin can check
a group, so the portal admits every account of the issuer's domain, enforced at the provider: its
OAuth client is an Internal app (`fundament clients` prints `user type Internal`), and a guest gets
a free account in the domain through onboarding. A portal `sso` with `groups` on such an issuer
is refused at load; a site that ever needs a group check there puts Dex in front of the provider.
With the site's own IdP, `groups` names the identity groups the portal's client admits.

A provider whose ID token carries no groups states `groups_api: google`, `admin_email`
(the admin the lookup acts as) and `group_domain`. A gate with `auth: {oidc: {groups}}`
then asks the vendor's directory API for each user's groups instead of reading a claim,
naming each group as `<group>@<group_domain>`, with the service account key in the
imported slot `site/provider/<issuer>/service-account`
([../edge.md#docs_portal](../edge.md#docs_portal)). The Keycloak path is unchanged.

## The recovery group

The recovery group has one home, the binding's `recovery_group` (K10):
`idp_recovery_group(site)`. It is an entitlement group no access rule names
and no person profile seeds, so membership is always a deliberate act. It
holds no sudo grant either: a recovery window opens a login path, never a
command. The person-profile and grant checks read it
([people.md#person-profiles](people.md#person-profiles)) and the people
unit's alert watches its age.

## Consumers: the sso block

A service type that signs its users in through the IdP declares an `sso`
block: callback, logout, whether groups travel, whether it is a public
client, an optional service account with its roles (off unless declared), whether a wildcard redirect is allowed, and how the
offboard ends its sessions. `backchannel_logout` and `session_revoke` are
one contract (K7): where the client takes no back-channel logout,
`session_revoke` (by mail or login) is required, and only there, so an
offboard always has one way to end a person's sessions. Only `identity.offboard`
on a hosted directory reads it; on a site with its own IdP the sessions are
ended by hand
([../operate/offboard-person.md](../operate/offboard-person.md#applications-with-a-session-of-their-own)).

A service account authenticates with a secret, so `public` beside
`service_account` is refused. Its roles must be among the `idp` type's
`clients.service_account_roles`, product data that admits read roles only:
the admin roles are no service's, and a manage role is added to the list
when a type needs one.

An `sso` type or a portal `sso` on a site without an IdP is inert, not
refused: a type ships its block to every site, and only a site with an IdP
turns it on. An `auth: oidc` publication on a site without an IdP is
refused, since its service would gate on an issuer that does not exist.

## Derived clients

`idp_clients(site)` derives every client the IdP carries; a site declares
none of them:

| Client | One per | Redirects |
|---|---|---|
| gate | service with an `auth: oidc` publication (id: the service) | every gated name's gate callback (`idp.GATE_CALLBACK`) |
| service | service of a type with `sso` | its first publication's canonical name and path with the type's callback, or a wildcard where the type allows one |
| portal | segment whose portal has `sso` (`portal-<segment>`) | the portal's origin |
| relying party | `identity.yml` `relying_parties` entry | the party's own |

Each carries `MANAGED_MARKER`, so the IdP converge tells its own clients
from ones made by hand and removes only its own. Refused: two clients with
one id, an `sso` service without a publication, a wildcard where the type
declares none, and any client, derived or declared, whose id is one of the
engine's built-in clients (the `idp` type's `clients.reserved`, product
data): the converge would stamp the built-in as its own and delete it once
the row goes. Without an IdP no client derives.

One gate client per service, not per name: the gate is the serving host's, and one
client with every gated name's callback is one secret on one host.

## Relying parties

External parties (a SAML broker, a partner's OIDC application) are
`identity.yml` `relying_parties`: the party issues its client id, the site
states which attributes and groups it receives. A SAML party states its
`acs` and entity id; its client's redirect is the ACS. An OIDC party states
`redirect_uris`, required, the URLs it receives the code at, and is its
client's redirects; the SAML keys on an OIDC party and `redirect_uris` on a
SAML one are refused. Every ACS and redirect URI is an https URL with a
host, the place the IdP sends a token or an assertion: no plain-http and
no loopback redirect. An OIDC party's secret is the party's, imported (slot
`relying-party`, gate `stop`).

## Publish defaults

A type's `publish_defaults` are what every publication of the type gets
unless the publication says otherwise: extra locations, rate-limited paths
with their class, a root redirect, and paths answered only on a
listen-restricted publication. The `idp` row keeps `/admin` off a public
publication and puts `/realms` in the `auth` rate class.
`publications(site, proxy)` lays the defaults under the publication: a
location the publication names itself wins, and `listen_only` paths turn
into a 404 only where the publication is not bound to a segment
([edge.md#publications](edge.md#publications)). The `idp` row sets no root
redirect: its target depends on the binding's realm, which a type row
cannot name.

## Queries

- `idp_issuer(site)`: issuer URL, account console URL, application realm.
- `idp_federation(site)`: the directory's LDAPS URL, base, user and group
  DNs, bind account and its password ref, the group list. The DNs derive
  from the base domain and the `identity` type's `directory` block (user and
  group containers).
- `idp_clients(site)`: above.
- `idp_noninteractive(site)`: every active identity account, contributed
  ones included: a machine's login, never prompted.

## Derived flows and slots

Two flows derive ([policy.md#implicit-flows](policy.md#implicit-flows)):
`idp-federation`, the IdP to the directory's `ldaps`, and `oidc-<service>`,
each confidential client's host to the proxy that publishes the IdP (the
client talks to the issuer's public front, not to the IdP host). One flow
per consumer host, named after its first consumer (`sso` services before
gates, by name): an `sso` service and a gating proxy on one host would
otherwise derive two identical flows.

Client secrets are generated slots held by the consumer, so the consumer's
converge reads its own secret and the IdP reads the same ref:
`service/<service>/oidc-client-secret` per confidential `sso` service and
per gating proxy; `site/portal/<segment>/oidc-client-secret` per portal,
which no service owns; an OIDC relying party's imported secret.
[secrets.md#entity-slots](secrets.md#entity-slots).

## What a site provides

- On a directory site with single sign-on: an `idp` service, published
  publicly, with the required binding parameters and, for passkey-only, an
  entitlement group as recovery group.
- Its relying parties in `identity.yml`, each OIDC party with its
  `redirect_uris`, and each OIDC party's secret, imported; ids apart from
  the engine's built-in clients.
- `sso` on a guest portal that signs in through the IdP.
- With an external issuer: the `oidc-issuer` provider, each client registered at it by
  hand, its secret imported; with `groups_api`, the service account key imported and
  granted domain-wide delegation of the group read scope.

Not built: no IdP converge reads the clients. The gate callback path is the
edge unit's to confirm.
