---
id: captive-portal-admits-the-issuer-domain
title: Under an external issuer without groups in its token, the captive portal admits the issuer's domain
date: 2026-11-18
status: accepted
---

# Under an external issuer without groups in its token, the captive portal admits the issuer's domain

## Context

Under an external issuer whose token carries no groups, nothing between the
provider and the appliance's OIDC plugin can check a group. Home text:
`doc/model/idp.md`, the paragraph "The captive portal admits the domain".

## Decision

The portal admits every account of the issuer's domain, enforced at the
provider: its OAuth client is an internal app, and a guest gets a free
account in the domain through onboarding. A portal `sso` with `groups` on
such an issuer is refused at load. With the site's own IdP, `groups` names
the identity groups the portal's client admits.

## Consequences

- `fundament clients` prints the client's user type for the operator to set.
- A site that needs a group check at the portal puts Dex in front of the
  provider.
- Implemented in `fundament_model.idp.check_idp`.
