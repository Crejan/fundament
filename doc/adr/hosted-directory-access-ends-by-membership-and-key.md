---
id: hosted-directory-access-ends-by-membership-and-key
title: On a hosted directory, access ends by group membership and key, not by suspension
date: 2026-12-03
status: accepted
---

# On a hosted directory, access ends by group membership and key, not by suspension

## Context

Hosts of a hosted-ldap site read users, groups and keys over the provider's LDAP through
SSSD, and a booking host hands the accounts of the estate's group to booked nodes from the
same reading. The site's own directory states a disabled account (`nsAccountLock`), and
the booking service takes such a person out. The one hosted directory the product's people
lifecycle drives (Google) documents that a suspended account cannot verify a password over
LDAP and can still be found by a search, and its LDAP schema lists no attribute that says
suspended. A key login asks for no password. Home text: `doc/cloud.md`, "The account table
of a directory site".

Learning the suspended state needs the provider's directory API. Asked from every host that
admits keys, each would hold a credential that reads all users; asked from the booking host
alone, suspension would end node accounts and no host login. A table the controller renders
through the API keeps the admin key off the hosts and leaves a suspended person out, but a
change in the directory would reach the nodes only after a converge of the booking host.

## Decision

On a hosted directory the product reads no suspended state. What admits a person to a host
or a booked node is membership of an admitted group and a key. `identity.offboard` removes
both before it suspends the account. Whoever suspends by hand at the provider also removes
the person from the groups.

## Consequences

- A suspension by hand at the provider ends password logins and web sign-ins, not key
  logins on hosts or the account on booked nodes, while the person stays in an admitted
  group with a key.
- A change of membership or key counts on a host once SSSD asks again
  (`ldap_client_cache_timeout`) and reaches a running node at its next push.
