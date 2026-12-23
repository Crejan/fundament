---
id: hosted-directory-person-has-one-address
title: A person on a hosted directory has one address, given.family, and none with the login in it
date: 2026-12-18
status: accepted
supersedes:
  - hosted-directory-person-gets-the-alias-of-their-name
---

# A person on a hosted directory has one address, given.family, and none with the login in it

Accepted by the mayor on 2026-12-18 as the working out of the operator's direction of that day.

## Context

On a hosted directory a person's primary address was `<login>@<base domain>` or the row's
`mail`, and the record
[A person on a hosted directory gets the mail alias given.family, set by the onboarding](hosted-directory-person-gets-the-alias-of-their-name.md)
added `<given>.<family>@<base domain>` beside it. Every address then carried the login, and an
address is public: it is written to people outside the site, appears in the headers of their
mail and in their calendar and chat.

## Decision

The operator, 2026-12-18, as reported through the operator's session and translated:

> As a mail address a person gets only `<given>.<family>@<domain>`. The address
> `<login>@<domain>` goes away, so that logins do not become public.

> The POSIX login stays the login for SSH, LDAP and the VPN identity.

The operator also ruled, the same day, that the existing accounts are renamed by hand, by the
operator, at the provider, including the removal of the old address where Google keeps it as an
alias: "Build no rename or migration path for existing accounts." The product therefore writes
no address of an account that exists and removes no alias; it stops, before any write, at an
account that still has the login's address (point 4).

The points below are the mayor's working out of that direction, as built; the operator can
object to any of them. Where the reading of Google's pages (below) or the code asked for another
form, the point says so.

1. On a hosted directory a person's one address is `<given>.<family>@<base domain>`, by the
   derivation of the earlier record's point 2, which stays with its tests (lower case; `ae`,
   `oe`, `ue`, `ss`; any other letter with a mark its base letter; white space one `-`; a hyphen
   only between two other characters; an apostrophe dropped; a letter that does not decompose is
   refused). A row's `mail` in the base domain states the address in full where the derivation
   does not serve (two persons of one name, a letter that does not decompose). The row key
   `alias` and the provider option `name_alias` are gone: each is refused at load, with a message
   that says what holds now. A site drops both from `persons.yml` and `site.yml`
   ([../operate/repin.md](../operate/repin.md)).
2. The load refuses, on a hosted directory, any address in the base domain whose local part is
   the login of a person of the site, a person who has left included: a row's `mail`, the
   derived address, a group's address, the provider's `admin_email` and the issuer's. There is no
   override. The refusal names the address and the person whose login it is.
3. No `<login>@<base domain>` stands in for a person's address on a hosted directory:
   `primary_mail`, `person_addresses`, the VPN certificate's mail name, the onboarding's and the
   offboarding's inputs, the leaver's report and the generated people page all read the one
   address. Two uses of the old address remain, and neither derives an address of the person:
   - It is named `legacy_address` in the inputs of the people actions, for two uses that
     derive no address of the person: the onboarding finds an account that still has it only to
     stop (point 4), and the offboarding, the status and the VPN signing find a person whose
     account is not renamed yet instead of taking them for nobody. A user that answers to it
     must have it as the primary address or as an alias of their own account; anything else
     fails the plan. Once the accounts are renamed and the alias removed nothing answers to it
     and the lookup is a 404; a later release can delete it.
   - The model's table of addresses the place gate maps to a login keeps `<login>@<base domain>`
     as an address that gives no login (a refusal), so that a user someone creates at the provider
     under that address later is not taken for the person. And a leaver's VPN identities include
     it, because a certificate issued before the rename carries it until it renews.
   For a leaver whose row is gone the model cannot name the user (the names the address derives
   from went with the row): the hosted directory and each service that identifies a person by
   mail are a hand step in the report, and `persons.yml` keeps a leaver's row (`enabled: false`,
   `left`) on a hosted directory.

   On a site **without** a hosted directory `<login>@<base domain>` is still the default `mail`
   of a person: the mail name of a VPN certificate, the `mail` attribute of an entry in the
   site's own directory, the key a service that identifies by mail is asked by. No mailbox lies
   behind it and it is written to no one outside the site, so it is left as it is.
4. The onboarding. A new user is created with the address and no alias. It never writes the
   primary address of an account that exists and never removes an alias: there is no rename and
   no migration path in the product. Before any write, in the check run too, the plan stops:
   - at an account found only under `<login>@<base domain>` (not under the address): it says
     that the account is renamed at the provider by hand, and creates no second user for the
     person;
   - at an account under the address that still holds `<login>@<base domain>` as an alias: it
     names the alias to remove by hand.
   No run ever adds an address or alias with the login, and none puts one back. A user that is
   suspended is refused, as before. The durable property is
   `onboarding_never_writes_an_address_with_a_login_and_stops_at_an_account_that_has_one`.
   What the operator does by hand at the provider, after the hosts read the login from
   `posixUid` (the trap, in the reading below): rename the account in the console, remove the alias the
   rename leaves, then run the onboarding's check run for the person: it must print no stop.
5. What a rename by hand invalidates and what repairs it (the reading of Google's pages, for
   the operator's hand step):
   - **The VPN certificate's mail name** is the address, so a certificate issued before the
     rename names `<login>@<base domain>` in it until the next enrolment or renewal issues one
     anew (it keeps the login as its subject, point 6). The signer's table of sign-in address to
     login is rewritten by the next converge of the signer's host; the old address cannot sign in
     any more, so the table holds the new one only.
   - **The signer's and the chat's match of a sign-in to a person** reads the `email` claim.
     Google's pages say that claim "may not be unique to this account and could change over
     time" and that `sub` is the stable identifier, so a rename changes what the claim carries.
     The signer maps the new address to the login (`person_addresses`). Chat and the dashboards
     find or make a user by that address: the first sign-in after the rename makes a second user
     there, and the account made before it stays under `<login>@<base domain>`. Repair by hand,
     before the person signs in the first time: in the chat server `./manage.py
     change_user_email` (Zulip's management commands, read 2026-12-18) gives the account its new
     address; in the dashboards the old user is found by the offboarding by that address too (a
     leaver's lookup tries the address, the address of an earlier version and the login) and is
     left until then.
   - **Group memberships** follow the rename: Google's page says the address change is updated
     in all groups the user is a member of. The plan reads the memberships under the address the
     provider has now.
   - **The delegation.** The key acts as `admin_email`, an address that is an alias of the super
     admin's account (the model refuses an `admin_email` with a login as its local part). A rename of that account
     keeps the alias, so the delegation's subject stays. Google's pages call the delegation's `sub` "the email
     address of the user", and name no case of an alias: that an alias is accepted is what the
     product relies on already, and the first run after the rename of that account is the proof.
   - **Sessions and tokens**: Google's pages name none. They say the user signs in with the new
     address, that a Chrome profile, an Android work profile and an OAuth or OpenID app
     installed from the Marketplace have to be made or installed again. A person's open sessions
     and the tokens of the product's own sign-in are not stated to end.
6. Where a person's login can still be seen from outside the site, and what is done. "Verified"
   is what the code or a page of 2026-12-18 shows; the rest is said as not verified.

   | Place | The login there | What is done |
   |---|---|---|
   | The address of a person (Google mail, calendar, chat, the headers of what they send) | No: the one address is `given.family` | This record |
   | The product's own mail (the alert digest's sender and recipients, a delivery to a person) | No: the sender is a setting the site states, a recipient is the person's address or `mail` (verified in `bindings.py`, `hosted.py`) | Nothing |
   | Mail sent before the rename | Yes, in the archives of those who got it | Cannot be repaired by the product; said here |
   | The alias `<login>@<base domain>` at the provider | Yes, until removed | Not removed by the product: the operator removes it by hand, and the onboarding stops at an account that still holds it (point 4) |
   | Chat's and the dashboards' users made before the rename | Yes: the account is keyed by the address it was made under | Point 5: by hand, once, named in the repin note; a visitor sees them only where the service lists its users |
   | A VPN certificate (subject and the identity `<login>@<segment>.vpn.<base domain>`) | Yes, by the operator's word | Kept. Who sees it: the responder at each tunnel, and whoever answers at the responder's address, since the initiator sends its identity and certificate before it has verified the responder (RFC 7296 section 1.2: "a man-in-the-middle attacker who cannot complete the IKE_AUTH exchange can nonetheless see the identity of the initiator"). Who obtains one: a person after a sign-in at the signer, as before |
   | A host's certificate from a public CA (public logs) | No: no host or service name is derived from a login (a read of every derivation in the model: the only names built from a login are the VPN identity, an SSH target in a person's own instructions and a pledge file name) | The load refuses nothing more, since there is nothing derived to refuse; a name a site states is its own |
   | Public DNS records the model derives | No, for the same read | Nothing |
   | The provider's directory answers (Secure LDAP) | Yes for a client that holds a certificate: `posixUid` is the login, `uid`, `googleUid` and the `cn` the address's local part (Google's schema page) | The hosts' clients read `posixUid`; certificates are the hosts' only. Whether the people-directory of the workspace (what another user of the domain sees) shows `posixAccounts` is not verified |
   | The names of a person's accounts at a provider | Yes at a `zfs-host` (the account template is filled with the login) and where a site states an `sftp-box` account | An SSH name at a provider the site chose, which the operator's word keeps; an `sftp-box` account is the provider's own naming |
   | Generated pages | The people page now pairs login and address; a person's own page and pledge file carry their login | They are the site's own and the person's; a site that publishes the people page publishes the pairing |

### What was read at Google, 2026-12-18

- Changing a user's address
  ([Change a user's email address](https://support.google.com/a/answer/9710299), updated
  2026-12-17; [Overview](https://knowledge.workspace.google.com/admin/users/overview-changing-a-directory-users-name-or-email-address)):
  the user starts to receive mail at the new address, signs in with it ("the old email address
  won't work"), and "continue[s] to get email sent to their old address, which becomes an email
  alias". A user with 30 aliases cannot be renamed.
- [users.update](https://developers.google.com/workspace/admin/directory/reference/rest/v1/users/update)
  (updated 2026-03-10): `userKey` is the primary address, an alias or the unique id; scope
  `admin.directory.user`. The page does not say what a change of `primaryEmail` does to the old
  address; the help pages above do.
- [User aliases](https://developers.google.com/workspace/admin/directory/v1/guides/manage-user-aliases)
  (updated 2026-09-03) and
  [users.aliases.delete](https://developers.google.com/workspace/admin/directory/reference/rest/v1/users.aliases/delete):
  the old address can be removed at once with the delete, which takes `userKey` and `alias`, scope
  `admin.directory.user` (no new scope); "it can take up to 24 hours for the alias to be removed";
  "a deleted user alias can be used again as another user's alias immediately".
- [Impact on Google apps when changing a user's email address](https://knowledge.workspace.google.com/admin/users/impact-on-google-apps-when-changing-a-users-email-address):
  "to reuse the old address, you first need to remove the email alias"; Groups are updated in
  every group the user is in; a Marketplace or OAuth/OpenID app that keeps data by the address
  loses it; old chat data is kept and others see the new address. It does not say what happens to
  sessions or tokens.
- [Secure LDAP schema](https://support.google.com/a/answer/9188164) (updated 2026-12-17):
  `uid` is "the username portion of their email address"; `googleUid` the same; `posixUid`
  "the user's username or, if it is set, the user's POSIX username"; `cn` holds the username and
  the display name; `mail` the address. **This is the trap.** SSSD's default (`ldap_user_name`
  is `uid` under `rfc2307bis`) reads the login from the attribute that follows the address, so a
  rename would change every person's login on every host, in the sudo rules and in their home.
  The ldap_client role now states `ldap_user_name = posixUid`. Not verified, and what the
  operator's first run shows first: that the provider answers a search filtered on `posixUid`,
  which SSSD makes of every lookup by name (the vendor's pages show `uid` and `mail` filters
  only). Until then, converge one host and ask it `getent passwd` for the operator's own login.
  Root's keys do not go through SSSD, so the converge still reaches a host where it fails.
- [Sign in with Google, OpenID Connect](https://developers.google.com/identity/openid-connect/openid-connect)
  (updated 2026-11-19): `sub` is "unique among all Google Accounts and never reused ... never
  changed"; the `email` claim "may not be unique to this account and could change over time".
  The page does not say that the claim reports the new primary address after a rename; the help
  pages say the user signs in with the new address, so that is taken.
- [Service accounts, delegation](https://developers.google.com/identity/protocols/oauth2/service-account)
  (updated 2026-11-19): `sub` is "the email address of the user for which the application is
  requesting delegated access". Nothing is said of an alias or of a rename.
- [Zulip management commands](https://zulip.readthedocs.io/en/latest/production/management-commands.html):
  `./manage.py change_user_email`, "change a user's email address".

Not verified and not claimed: how long the rename itself takes to hold (Google states 24 hours for
alias changes only); whether open sessions and tokens end; whether an alias is accepted as the
delegation's subject; that `posixUid` is searchable; what the real API answers for each call. The
tests model the provider as the pages above state it, with the old address kept as an alias.

## Consequences

- The earlier record is superseded: the alias is no more; a site that stated `name_alias` or a
  row's `alias` drops them (refused at load, with this record named in the repin note).
- The operator renames the existing accounts by hand, after the hosts read the login from
  `posixUid`; the onboarding stops at an account not yet renamed and at an alias not yet removed.
- The people actions find an account by its address first, else by `<login>@<base domain>`,
  until every account is renamed.
- A hosted directory's leaver keeps their row.

## Corrections

- 2026-12-23, point 4 and "What was read at Google": the onboarding wrote the POSIX account
  without a `systemId`. Google's Secure LDAP schema page (updated 2026-12-17) says a number set
  through the Directory API is searchable only where `systemId` was set with it, and a directory
  client of a site then got the provider's defaults instead (`posixUid` the username, `uidNumber`
  a stable identifier), so no login resolved by name. The onboarding now writes `systemId` (the
  empty string, the field's default in Google's OS Login `PosixAccount` reference; the Directory
  API reference and the schema page state no value) and `operatingSystemType: linux`, and an
  account without a `systemId` is set again by the onboarding.
- 2026-12-23, "Not verified": that `posixUid` is searchable is measured. At one site the
  provider answered a filter on `posixUid` and SSSD resolved a user by it, with the provider's
  own default for the user. Not verified still: that the empty `systemId` is what makes the
  directory serve the written account, and whether the API returns an empty `systemId`.
