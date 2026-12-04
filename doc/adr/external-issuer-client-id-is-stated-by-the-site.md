---
id: external-issuer-client-id-is-stated-by-the-site
title: Under an external issuer the site states each client id the issuer assigned, on the issuer's provider row
date: 2026-12-04
status: proposed
---

# Under an external issuer the site states each client id the issuer assigned, on the issuer's provider row

## Context

Under an external issuer (a `site.yml` provider of type `oidc-issuer`) nothing in the product
creates a client: the operator registers each one from `fundament clients` and imports its
secret ([../model/idp.md#an-external-issuer](../model/idp.md#an-external-issuer)). The model
uses the derived client's name as its id. Under the site's own IdP that holds, since the converge
creates the client under that id. An external issuer may assign the id itself.

The context describes the product as read on 2026-12-04, before anything of this record was
built; "today" means that state.

### Google assigns the id

Read in Google's documentation:

- [Manage OAuth Clients](https://support.google.com/cloud/answer/15549257): "After creating your
  OAuth client, you will receive a client ID and sometimes, a client secret." The secret is shown
  in full only at creation.
- [Create access credentials](https://developers.google.com/workspace/guides/create-credentials):
  the form of a Web application client takes a name ("This name is only shown in the Google Cloud
  Console."), authorized JavaScript origins and authorized redirect URIs, and has no field for a
  client id.
- [Get your Google API client ID](https://developers.google.com/identity/gsi/web/guides/get-google-api-clientid)
  gives the shape of one: `1234567890-abc123def456.apps.googleusercontent.com`.

No page read says in words that the creator cannot choose the id. That follows from the form,
which has no place for it, and from the id arriving after creation.

### What the product renders today

`python/model/src/fundament_model/bindings.py` unless said otherwise.

| Signs in | Role input | Id under an external issuer | Written by |
|---|---|---|---|
| gate of a static site | `docs_portal_client_id` | the service's name | `bind_docs_portal` |
| gate of `place` | `place_client_id` | the service's name | `bind_place` |
| dashboards | `grafana_oauth_client_id` | the service's name | `bind_grafana`, from the derived client |
| remote console | `meshcentral_oidc_client_id` | the service's name | `bind_meshcentral` |
| chat | `zulip_oidc_client_id` | the service's name | `bind_zulip` |
| certificate signer | `client_id` in `step_ca_login` | the service's name | `bind_step_ca`, from the derived client |
| seat manager | `seat_manager_oidc_client_id` | none: the input is refused, it signs in at the site's own IdP only | `bind_seat_manager` |
| captive portal | `client_id` in `opnsense_captive_portal_portals` | `portal-<segment>`; the uploaded page reads it nowhere, and id and secret go onto the appliance by hand | `_portal_rows` |
| relying party | none | `client_id` of `identity.yml`, the site's own statement | `clients` in `idp.py` |

All the role inputs above are bound, so no level of a site sets them, and the provider row refuses
unknown keys. Both refusals were tried on a scratch copy of a site. `fundament clients` prints per
client its name, redirect URIs, origins and secret slot, and has no place for an assigned id: on
the fixture site `example-hosted` the clients are `handbook`, `chat`, `dashboards` and
`portal-guest`. So at Google the gates, dashboards, remote console and chat would each ask under a
client id Google never issued, and the signer likewise.

## Decision

Proposed, not decided. Nothing is built.

### Where the id is stated

A map `client_ids` on the issuer's provider row, from the client's name as `fundament clients`
prints it to the id the issuer assigned:

```yaml
# site.yml
providers:
  workspace-sso:
    type: oidc-issuer
    issuer: https://accounts.example.org
    client_ids:
      chat: 1111111111-aaaa.apps.googleusercontent.com
      dashboards: 1111111111-bbbb.apps.googleusercontent.com
      handbook: 1111111111-cccc.apps.googleusercontent.com
```

- Under an external issuer the stated id is the only one a render carries. There is no fallback to
  the name, also not at an issuer that lets the operator choose the id: such a site writes the
  name.
- The client keeps its name everywhere else: the listing, the secret slot, the flows, the leaver
  check. The provider row holds the ids because they exist only for this site at this issuer.
- Under the site's own IdP nothing changes.
- The captive portal takes no entry: nothing the product renders reads its id. Under an external
  issuer its row carries an empty `client_id`.
- A relying party keeps `client_id` in `identity.yml`; under an external issuer that is the id the
  issuer assigned.

### What the load refuses

| The site | Result |
|---|---|
| states no id for a client of kind `gate` or `sso` | loads; the input that would carry the id is refused on its host, a finding that names the client and the key, and the pre-flight refuses a converge that targets the host |
| states an entry that names no `gate` or `sso` client of the site (a typo, a removed service, a portal, a relying party) | refused |
| states an empty id, or one with other characters than letters, digits, `.`, `_` and `-` (the value goes into several configuration formats) | refused |
| gives two clients one id, an entry or a relying party's | refused: one client per consumer, so a secret stays on its host |

A missing id cannot refuse the load: the operator registers the clients from `fundament clients`,
which needs the site to load
([missing-required-option-is-a-host-finding](missing-required-option-is-a-host-finding.md)).
It adds no new wait: the same hosts already wait for the secret of the same registration, a `stop`
slot.

### The listing, the by-hand step, secrets-sources

Under an external issuer `fundament clients` prints one more line per client: `id <stated id>`, or
`id not stated: providers.<issuer>.client_ids.<name>`; for a portal
`id on the appliance, with the secret`.

The by-hand step of [../model/idp.md#an-external-issuer](../model/idp.md#an-external-issuer), for
each client:

1. Create it in the Google Cloud console as today, with the redirect URIs and origins
   `fundament clients` prints.
2. Google shows the client id and the secret. Import the secret into the slot the listing names.
3. Write the id under `providers.<issuer>.client_ids.<name>` in `site.yml`, commit, and converge
   the host. A portal's id and secret are entered on the appliance instead.
4. A new secret on the same client keeps the id. A client made anew has a new id and a new secret:
   take both again.

The site's `secrets-sources.md` keeps one row per slot. The row of such a secret names the
registration and where its id went, for example
`Google Cloud console, the OAuth client for chat; its id is in site.yml`. The id gets no row: it
is no slot, and a row that names no slot is a finding.

### The options

| | A: a map on the issuer's row | B: a key on each service | C: with the secret in the store | D: a public file beside the slot |
|---|---|---|---|---|
| The operator | pastes the id into `site.yml`, commits | the same, in `services.yml` | imports id and secret as one value | adds a file under `public/` |
| Load, `check` and `fundament clients` see the id without the store | yes | yes | no | yes |
| New in the product | one provider key and its checks | a service key, refused beside an own IdP | another slot shape under an external issuer; the signer's login map holds no secret lookup, so its input changes | a file kind in the site's layout that the operator writes; a public half today is derived from a slot's key or certificate |
| Changing the issuer | the ids go with the row | every service is edited | every slot is imported again | every file is replaced |

A is recommended. The id is no secret, since the browser sends it in every sign-in request; it is
a fact of one registration at one issuer; and a reader of `site.yml` sees them together.

### Question for the operator

**Q1. Where does a site state the client id Google gives each of its web logins?** Today the
product renders the service's name, which Google did not issue. Options: (a) one map in
`site.yml` on the issuer's row (A); (b) a key on each service in `services.yml` (B); (c) stored
with the secret (C). Recommendation: (a). Consequence of (a): after creating each client you paste
its id into `site.yml` and commit, besides importing the secret, and a host with such a login is
not converged until both are there. Blocked: building it, and every such sign-in at Google.

## Consequences

- A site at an external issuer states one id per `gate` and `sso` client when it repins; until
  then those hosts carry findings.
- The load checks no vendor's id format. A secret pasted as an id passes, lands in git and fails
  only at sign-in.
- To build: the provider key and its checks; a client's id apart from its name; the six inputs in
  the table that carry the service's name, and the portal's row; the line of `fundament clients`;
  `doc/model/idp.md`, `doc/model/certificates.md`, `model/README.md` and the repin page.

What this does not solve:

- **The seat manager** is refused under an external issuer, while `fundament clients` still lists
  its client and a `stop` slot derives for its secret: a registration and an import that serve
  nothing.
- **The remote console's administrators** under the `google` preset
  ([../enroll.md#meshcentral](../enroll.md#meshcentral)).
- **The signer at Google.** Its client answers on the person's loopback. Google's
  [OAuth 2.0 for Desktop Apps](https://developers.google.com/identity/protocols/oauth2/native-app)
  names the type Desktop app for such a program, the product's text says Web application for every
  client, and the derived redirects include a `/*` wildcard. Whether Google takes either was not
  established.

Not verified: no sign-in was tried at any provider or on a host, and the Google Cloud console
itself was not opened. The table is read from the code; its rows for the static-site gate, the
dashboards, the remote console, chat, the seat manager and the captive portal were also rendered
from a scratch copy of a site.
