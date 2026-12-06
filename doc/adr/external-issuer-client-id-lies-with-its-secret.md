---
id: external-issuer-client-id-lies-with-its-secret
title: Under an external issuer a client's id lies with its secret in the store
date: 2026-12-06
status: accepted
---

# Under an external issuer a client's id lies with its secret in the store

## Context

Under an external issuer (a `site.yml` provider of type `oidc-issuer`) nothing in the product
creates a client: the operator registers each one from `fundament clients` and imports its
secret ([../model/idp.md#an-external-issuer](../model/idp.md#an-external-issuer)). The model
used the derived client's name as its id. Under the site's own IdP that holds, since the converge
creates the client under that id. An external issuer may assign the id itself.

The context describes the product as read on 2026-12-04, before anything of this record was
built.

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

### What the product rendered

`python/model/src/fundament_model/bindings.py` unless said otherwise.

| Signs in | Role input | Id under an external issuer | Written by |
|---|---|---|---|
| gate of a static site | `docs_portal_client_id` | the service's name | `bind_docs_portal` |
| gate of `place` | `place_client_id` | the service's name | `bind_place` |
| dashboards | `grafana_oauth_client_id` | the service's name | `bind_grafana`, from the derived client |
| remote console | `meshcentral_oidc_client_id` | the service's name | `bind_meshcentral` |
| chat | `zulip_oidc_client_id` | the service's name | `bind_zulip` |
| certificate signer | `client_id` in `step_ca_login` | the service's name | `bind_step_ca`, from the derived client |
| seat manager | `seat_manager_oidc_client_id` | none: the input was refused, it signs in at the site's own IdP only | `bind_seat_manager` |
| captive portal | `client_id` in `opnsense_captive_portal_portals` | `portal-<segment>`; the uploaded page read it nowhere, and id and secret went onto the appliance by hand | `_portal_rows` |
| relying party | none | `client_id` of `identity.yml`, the site's own statement | `clients` in `idp.py` |

All the role inputs above are bound, so no level of a site sets them, and the provider row refuses
unknown keys. Both refusals were tried on a scratch copy of a site. `fundament clients` printed per
client its name, redirect URIs, origins and secret slot, and had no place for an assigned id: on
the fixture site `example-hosted` the clients were `handbook`, `chat`, `dashboards` and
`portal-guest`. So at Google the gates, dashboards, remote console and chat would each have asked
under a client id Google never issued, and the signer likewise.

## Decision

The operator decided on 2026-12-06, in their words: "Q1 c, the client id lies with the secret in
the store." That is option C below.

### The shape in the store

A second slot beside the secret's: `service/<service>/oidc-client-id`, kind `text`, gate `stop`,
per `gate` and `sso` client, under an external issuer only (`slots.yml` entity `client-id`). Each
slot holds one plain string, so `fundament secret put` takes id and secret as the issuer shows
them, no role takes a combined value apart, and a new secret on the same client replaces one slot.
One combined value would have needed a way for a lookup, or for each role, to pick a field.

- Under an external issuer the stored id is the only one a render carries. There is no fallback to
  the name, also not at an issuer that lets the operator choose the id: such a site imports the id
  it chose. No key of the site model states it.
- The client keeps its name everywhere else: the listing, the slots, the flows, the leaver check.
- Under the site's own IdP nothing changes: the id is the client's name and no id slot derives.
- A missing id is a missing secret to `fundament secret check` and to the converge's secret gate.
  The load asks nothing of the store and refuses nothing for it.
- `fundament clients` names per client the slot that takes the id. It prints no id: the listing
  does not open the store.
- The six role inputs of the table that carried the service's name read the slot. The signer's
  login map holds no lookup, so the id left it for an input of its own,
  `step_ca_login_client_id`.
- The captive portal has no id slot: nothing the product renders reads its id, which goes onto the
  appliance by hand with the secret. Its row carries an empty `client_id`.
- A relying party keeps `client_id` in `identity.yml`; under an external issuer that is the id the
  issuer assigned.
- A type whose program signs in at the product's IdP alone says so (`sso.own_idp_only`, the seat
  manager). Under an external issuer it is no client: `fundament clients` does not list it, no
  client slot derives and its binding refuses the host.

### The options

What was weighed before the decision. The draft recommended A, since the id is no secret (the
browser sends it in every sign-in request) and a reader of `site.yml` would have seen the ids
together.

| | A: a map on the issuer's row | B: a key on each service | C: with the secret in the store | D: a public file beside the slot |
|---|---|---|---|---|
| The operator | pastes the id into `site.yml`, commits | the same, in `services.yml` | imports the id beside the secret | adds a file under `public/` |
| Load, `check` and `fundament clients` see the id without the store | yes | yes | no | yes |
| New in the product | one provider key and its checks | a service key, refused beside an own IdP | another slot under an external issuer; the signer's login map holds no secret lookup, so its input changes | a file kind in the site's layout that the operator writes; a public half today is derived from a slot's key or certificate |
| Changing the issuer | the ids go with the row | every service is edited | every slot is imported again | every file is replaced |

## Consequences

- A site at an external issuer imports one id per `gate` and `sso` client when it repins
  ([../operate/repin.md](../operate/repin.md#an-external-issuers-client-ids-lie-in-the-store));
  until then a converge of those hosts stops at the secret gate.
- No vendor's id format is checked. A secret pasted into the id's slot fails only at sign-in, and
  is then sent to the issuer and to browsers as an id.
- Which id a client has is read in the store or at the issuer, not in the site's files.

What this does not solve:

- **The signer at Google.** Its client answers on the person's loopback. Google's
  [OAuth 2.0 for Desktop Apps](https://developers.google.com/identity/protocols/oauth2/native-app)
  names the type Desktop app for such a program, the product's text says Web application for every
  client, and the derived redirects include a `/*` wildcard. Whether Google takes either was not
  established.

Not verified: no sign-in was tried at any provider or on a host, and the Google Cloud console
itself was not opened. The table is read from the code; its rows for the static-site gate, the
dashboards, the remote console, chat, the seat manager and the captive portal were also rendered
from a scratch copy of a site. What was built was rendered from the model, not converged.
