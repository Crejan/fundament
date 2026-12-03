---
id: person-name-is-the-login
title: A person's name in the site is the Unix login on every host, at every backend
date: 2026-11-24
status: accepted
---

# A person's name in the site is the Unix login on every host, at every backend

## Context

A service that admits a person by certificate acts as the uid the certificate names, so
the name in the site, the login on a host and the subject of a certificate must be one
name for one person. The three account backends (local users, a directory with an IdP, a
hosted directory with an external issuer) each reach the host's login by another path,
and the sign-in paths that name a person by mail (the VPN signer's login provisioner,
the hosted directory's onboarding) map the address back to a row. Home text:
`doc/model/people.md`, "A person's name is the login".

## Decision

The key of a person's row in `persons.yml` is the person's login on every host, in the
realm, at the hosted provider and in the person's certificates; an approval certificate
adds the purpose after a colon. A row has no second name. The login keeps its spelling; the only derived form is a secret ref's entity
segment, `ref_entity(login)`, because a ref is no login and reaches no host as a name.
Where the model maps an address back to a person, one address is one row. A person's
login is never a system login: not root, not a login or group of the targeted
distributions, not an account the product declares or its roles create.

## Consequences

- `load_identity._one_address_one_login`, over `load_identity.person_addresses`, refuses
  two persons with one address at load; `persons_of` refuses any key outside the row's fields.
- `load_identity.check_identity` refuses a person named like a system login
  (`catalogue/system-accounts.yml`: the distributions' logins, groups and prefixes, and
  the `product` list of users the roles create) or like any catalogue entry's account or
  command account (`load_identity.product_accounts`). The uid floor `entities.FIRST_ID`
  keeps persons off system uids. Users a distribution package creates stay outside the
  model's view.
- `fundament_model.hosted.onboard_inputs` writes the row's key as the provider's POSIX
  username and derives the initial password's ref through `ref_entity`.
- The approval broker's site file names a person by the login
  (`approvals.approval_view`); an approval certificate's principal is `<login>:<purpose>`
  (`approvals.approval_principals`), the login unmapped.
- A realm or provider user made by hand under another name is outside the model's view;
  such a user has no row and therefore no account the product derives.

## Corrections

- 2026-12-03: a consequence said `estate_persons` refuses a provider user whose POSIX
  username is not the login of the row with its address. No product query reads a hosted
  directory's users: `estate_persons` gives no persons there and the booking service reads
  the estate's group over SSSD, under the names the directory gives.
