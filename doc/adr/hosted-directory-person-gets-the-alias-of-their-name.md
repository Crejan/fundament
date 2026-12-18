---
id: hosted-directory-person-gets-the-alias-of-their-name
title: A person on a hosted directory gets the mail alias given.family, set by the onboarding
date: 2026-12-14
status: superseded
---

# A person on a hosted directory gets the mail alias given.family, set by the onboarding

Superseded on 2026-12-18 by [A person on a hosted directory has one address, given.family, and none with the login in it](hosted-directory-person-has-one-address.md): the operator's direction is that `<login>@<base domain>` goes away and `<given>.<family>@<base domain>` is the one address, not an alias beside it. The derivation of point 2 and the rule that two claims on one address are refused stay, in the new record.

## Context

On a hosted directory a person's primary address is `<login>@<base domain>` or the row's `mail`.
People are written to as `<given>.<family>`, which no row states.

## Decision

The operator, 2026-12-14, as reported through the operator's session and translated:

> For the users, mail aliases are to be made automatically as well: firstname.lastname@domain.

The points below are the mayor's working out of that direction, not the operator's words; the
operator can object to any of them.

1. The hosted-ldap provider states `name_alias: true`. One scheme, `<given>.<family>@<base
   domain>`; no list of schemes. A site that does not state it gets no alias, and a row's `alias`
   is refused there. The option on another provider type is refused as an unknown key.
2. The load derives the local part: lower case; `ae`, `oe`, `ue`, `ss` for the umlauts and the
   sharp s; any other letter with a mark becomes its base letter; a run of white space inside a
   name becomes one `-`, so several given names stay several; a hyphen stays; an apostrophe is
   dropped. Each side holds `a-z`, `0-9` and `-` only. The builder tightened this to a hyphen
   only between two other characters, since a leading or trailing one is no clean address. A
   letter that does not decompose (`o` with a stroke, a letter of another script) is refused,
   with the override named.
3. A row may state `alias`, the local part itself, checked by the same characters (names joined
   by dots). It settles two persons of one name.
4. The load refuses two persons with one alias, and an alias that is another person's primary
   address or `mail`, a group's address at the provider, or the provider's `admin_email`. An alias
   equal to the person's own primary address is no collision and is not set again. A person who
   has left counts, since the alias stays.
5. The onboarding plans one line for a person whose record at the provider lacks the alias, and
   none where it is there (compared without case, in `aliases` and `nonEditableAliases`). A user
   that exists gets it at the next onboarding. It never removes an alias. It asks the provider
   for the alias first (`users.get` and `groups.get`, which take an alias as the key); a user or
   group that has it fails the plan before any write, naming the alias and the holder.
6. The offboarding leaves the alias with the suspended account.
7. The alias is not in `person_addresses`, the addresses a sign-in finds the person by: Google's
   sign-in reports the primary address. It is part of the check that keeps two claims from one
   address (point 4).
8. The generated people page has a `Mail alias` column where the site states the option.

### What was read at Google, and what is not verified

Read 2026-12-14:

- [users.aliases.insert](https://developers.google.com/workspace/admin/directory/reference/rest/v1/users.aliases/insert):
  the scopes it accepts include `admin.directory.user`, which `onboard` asks already; so no new
  scope and no new hand step at a site. The body is `{"alias": "<address>"}`.
- [Manage user aliases](https://developers.google.com/workspace/admin/directory/v1/guides/manage-user-aliases):
  success is 201; the domain's ownership must be confirmed before an alias is created; aliases
  are not supported for guest users; at most 30 per user; the user gets mail "within 24 hours".
- The discovery document the client ships agrees on the scopes of `users.aliases.insert` and
  `users.aliases.list`.

Not verified, and not claimed:

- What Google answers for an alias another user or group has: the pages do not say. The plan asks
  first and fails with the alias and the status on any answer other than a record or a 404.
- Whether `aliases` of `users.get` lists every address; the reference calls `nonEditableAliases`
  "typically outside the account's primary domain or sub-domain", and the plan reads both.
- Whether a domain alias of the Workspace carries a user's alias by itself.
- The first run against Google's real API is the operator's, at a site.

## Consequences

- Nothing changes for a site without the option.
- A removed alias is the operator's to remove at the provider; the product never does.
