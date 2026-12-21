# Persons, accounts and the account backend

*Explanation.*

Who has an account where, on a site with a directory and on one without,
and what the people events (onboard, offboard, retire) read. Fields:
[model/README.md#identityyml](../../model/README.md#identityyml),
[model/README.md#personsyml](../../model/README.md#personsyml),
[model/README.md#peopleyml](../../model/README.md#peopleyml). Parsing and
checks are `load_identity.py` and `load_people.py`; queries `people.py`. Groups and
entitlements: [groups.md](groups.md). The task: [../operate/add-person.md](../operate/add-person.md).
Decisions: [person-name-is-the-login](../adr/person-name-is-the-login.md),
[identity-client-joins-by-one-time-password](../adr/identity-client-joins-by-one-time-password.md).

The page in five parts:

- The backend, and what differs per backend: [The backend is derived](#the-backend-is-derived), [Which backend a site has](#which-backend-a-site-has), [A hosted directory](#a-hosted-directory).
- Persons: [A person's name is the login](#a-persons-name-is-the-login), [Persons](#persons), [Approval keys](#approval-keys), [Person profiles](#person-profiles), [Deliveries](#deliveries).
- Logins and the realm: [Logins](#logins), [Realm's domain](#realms-domain), [Realm and access](#realm-and-access).
- What lands on a host: [Converged hosts](#converged-hosts), [Grants](#grants), [Accounts](#accounts), [Local users](#local-users), [Estate persons](#estate-persons), [VPN identities](#vpn-identities).
- Names a site may not take, and the forced-command accounts: [Login fields](#login-fields), [System logins and groups](#system-logins-and-groups), [Command accounts](#command-accounts).

## The backend is derived

A site never declares its account backend. `backend(site)` is `directory`
while a service of a type with a `directory` block (the product's
`identity`) is active
([catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule)),
else `local`. Binding the directory service is the switch; there is no
second place that could disagree with it.

On a directory site the directory is the one user store and no local
account beyond root exists, except the forced-command accounts below. On a
local site the same person rows render local users and their SMB
credentials, and service and shared accounts become local users too
([Local users](#local-users)); there is no separate share-account entity.

## Which backend a site has

Only the start page of the handbook (`fundament doc`) prints the backend; it follows from two files (`people.backend`):

| `services.yml`, `site.yml` | Backend |
|---|---|
| a service of a type with a `directory` block (the product's `identity`) that has a provider | `directory` |
| none, and a `site.yml` provider of type `hosted-ldap` | `hosted-ldap` |
| neither | `local` |

What differs, per backend:

| | `local` | `directory` | `hosted-ldap` |
|---|---|---|---|
| a person row's `groups` | required: the row is the membership's home | refused: memberships are the directory's; `identity.onboard` adds the profile's groups once, at creation, the rest is by hand (`ipa group-add-member`) | refused: the provider's; `identity.onboard` adds the profile's groups |
| who creates the person's user | `fundament.linux.local_accounts` at each converged host's converge, where the host's access admits the person | `fundament play identity.onboard -e person=<login>`, on the directory server | `fundament play identity.onboard -e person=<login>` |
| keys | the row's keys, written by `local_accounts` to `/etc/ssh/admin_keys/<login>` | the row's keys, written to the directory by `identity.onboard` at every run of it | the row's keys, written to the provider by `identity.onboard` |
| password | the slot `person/<login>/password` is generated where `login` uses a password; `local_accounts` sets it at every converge on each host whose access admits the person, and locks the password field of every other person there ([Local users](#local-users)) | the slot `initial-password` is generated; `identity.onboard` sets it as the first password when it creates the entry, valid past the first login, and never again | `identity.onboard` sets `initial-password` as the user's first password |
| grants | one sudoers drop-in by `local_accounts` | the directory's sudo rules, by `freeipa_server`; a grant to a command account is a local drop-in by `admin_keys` | one sudoers drop-in by `fundament.linux.ldap_client` |

Slots per backend: [secrets.md#person-and-account-slots](secrets.md#person-and-account-slots).
The steps in order: [../operate/add-person.md](../operate/add-person.md).

## A hosted directory

`backend(site)` is `hosted-ldap` where `site.yml` names a provider of type `hosted-ldap`
and no directory service is active (both at once are refused: one user store). The
people are a hosted workspace directory's: users, POSIX ids, groups and SSH public keys
live at the provider, and hosts read them live over its LDAP with one client certificate
per host, or one shared by a set of hosts ([../linux.md#ldap_client](../linux.md#ldap_client)). There is no realm, no
Kerberos, no HBAC and no sync job.

- The provider entry states the `ldaps://` URI, the user and group search bases and
  `id_range: {first, last}`, the uids onboarding allocates and pins (from `entities.FIRST_ID` up); a group's number is the provider's.
- `persons.yml` may be empty. A person row the site keeps is a directory site's: `groups`
  refused, `uid` a pin inside the range. It is what gives its person a home and a scratch
  directory ([storage.md#homes](storage.md#homes)), a profile and its deliveries: a person
  only at the provider logs in and has neither. A row needs `given` and `family`, `keys` for
  `identity.onboard` to write, and `mail` where a delivery addresses persons by one or the
  primary address is one of the base domain other than the derived one.
- A person's one address at the provider is `<given>.<family>@<base domain>`, derived from the
  row's names and set by `identity.onboard`
  ([../identity.md#people-on-a-hosted-directory](../identity.md#people-on-a-hosted-directory)): lower
  case, `ae oe ue ss` for the umlauts and the sharp s, any other mark dropped, an apostrophe
  dropped, a run of white space one `-`, a hyphen kept between two other characters; each name
  holds `a-z`, `0-9` and `-` only. A row's `mail` in the base domain states the address in full
  where that does not serve (two persons of one name, a letter that does not decompose). There is
  no alias and no `<login>@<base domain>`: the load refuses a name that gives no clean address, a
  second claim on an address (another person's, a group's at the provider, `admin_email`), and any
  address of the base domain whose local part is the login of a person of the site, a person who
  has left included, so that logins are not public. The row key `alias` and the provider option
  `name_alias` of earlier releases are refused with what holds now. The address is what a sign-in
  reports, so it is what `person_addresses` maps back to the row.
- `identity.yml` `groups` name the provider's groups by their LDAP `cn` and state no `gid`:
  the group's number is the provider's, which the hosts take as it is, and the load refuses a
  `gid` there (the one exception is a booking estate's group, [groups.md](groups.md)). A
  provider group without a POSIX number is invisible to SSSD, so a grant's group must have
  one at the provider; the group report of `ldap_client` says what the directory gives each
  admitted group ([../linux.md#ldap_client](../linux.md#ldap_client)). `access` and `grants`
  work as on a directory site, enforced by SSSD's access provider and one sudoers drop-in.
- `realm` is optional; its `hbac`, `domain` and `id_range` are refused, and so is a
  `keytab` account. `local_users` is empty, as on a directory site; `estate_persons` and
  `vpn_identities` give no persons (the provider answers).
- Every converged host has the imported slot `host/<host>/ldap-client`, a record
  `{certificate, key}` issued in the provider's console (gate `stop`), unless it runs
  [without the client](#a-host-without-the-directory-client) or presents
  [a shared client](#a-shared-client).

### A shared client

Where a site has many user machines, the provider entry may state
`shared_clients: {<name>: {hosts: [<host>, ...]}}`: one client at the provider, presented together
by exactly the hosts listed. The set is stated by host names, never by class, so no host lands on a
shared client by accident; the site decides which machines it lists. The name is `a-z`, `0-9` and
`-`.

- The slot is `site/ldap-client/<name>`, a record `{certificate, key}`, gate `stop`, the form of a
  host's. A listed host has no slot `host/<host>/ldap-client`: it points at the shared one, so the
  role reads it unchanged and a converge of that host gates the shared slot. A value stored under
  the host's own ref is a leftover that `fundament secret check` names, with its removal.
- Refused at load: a host on two clients, a host that is no host of the site, and a host that has
  no client slot to give up (not converged, parked, or without the directory client), and a host
  that also points its `ldap-client` slot in its own `secrets`. A host's
  class does not matter; nothing says which classes are user machines.
- Which client a host presents is on its page in the generated docs ("Directory client
  certificate"); the secrets page lists each shared slot with the hosts that read it. A shared
  slot that is missing is named by `fundament secret check` together with the hosts that wait on
  it.
- What it costs: one certificate on N hosts. A host that leaks it exposes the directory read and
  the credential check for all of them, and the remedy is a new certificate on all N
  ([../operate/rotate-shared-ldap-client.md](../operate/rotate-shared-ldap-client.md)). Hosts that
  are not listed keep their own client.

## A host without the directory client

A class may state `directory_client: none`. A host that has such a class, implications
included, runs without the directory client whatever another of its classes implies
(`people.without_directory_client`). It is for a site with a directory or a hosted one; a
local site has no client to leave out, and the load refuses the statement there. Why:
[../adr/host-without-directory-client-has-root-keys-placed-by-hand.md](../adr/host-without-directory-client-has-root-keys-placed-by-hand.md).

Root reaches such a host by ssh keys the site's administrator places and removes by hand,
offboarding included; the product keeps no list of who holds root there
([../operate/host-without-directory-client.md](../operate/host-without-directory-client.md)).

| On such a host | What holds |
|---|---|
| roles | no `ldap_client`; on a directory site no realm membership and no `identity_client`, `login_gate` or `ticket_sync` |
| slots | no `host/<host>/ldap-client` and no `join-password`; a stored one is an orphan |
| monitoring | the units of the classes with `realm: true` (`sssd.service`, `fundament-krb-sync.service`) are not watched |
| flows | the directory flows leave it out ([policy.md](policy.md)) |
| root's key file | the automation key and a cluster member's cluster keys; no `root: true` person's key |
| `/root/.ssh/authorized_keys` | read by sshd beside it, whatever `/home` is, and written by no role |
| logins | no person account and no key file of the product's; `people.admitted` is empty, so an `all` access entry admits nobody there, and what an entitlement writes on the host (limits, a rule) finds no member |
| grants | a command account's grant is written by `admin_keys`; a group's grant is not, no member of a group logs in |
| a leftover client | `admin_keys` refuses a host that still holds a client certificate or an enrolment |

Refused at load on such a host: the site's directory service, a type with `infopipe_readers`,
the approval broker, a Kerberos share it serves or mounts. Refused too: an `access` entry
naming a class that states the property, and a group's grant whose `hosts` names one.

## Converged hosts

A converged host, or managed host, is one whose classes, implied ones included, hold the
product class `managed` (`entities.MANAGED`, `people.converged(site, host)`); the states of a
host are defined in [hosts.md#the-states](hosts.md#the-states). Only converged hosts carry
grants and local users. The test is the class, not the kind: an appliance given a class that
implies `managed` gets them too, while a device, a host without `managed` and a play target
outside the converge ([inventory.md](inventory.md)) get neither.

## A person's name is the login

The key of a person's row in `persons.yml` is that person's Unix login on every host, on
every backend: the local user `local_accounts` creates, the realm's `uid` that sssd and the
IdP's federation (`usernameLDAPAttribute: uid`, the `preferred_username` claim) read, the
POSIX username the hosted directory's onboarding writes, the subject of the person's
certificates. One name is one person and one account everywhere, so a service may act as the
uid a certificate names.

- A row carries no second name: there is no username, alias or directory-name field, and
  `login` is the login method. An unknown key is refused.
- The login keeps its spelling (`_` included) on hosts, in the realm and at the provider.
  The one derived form is a secret ref's entity segment, which is a slug
  ([Logins](#logins)); a ref is no login and reaches no host as a name.
- Where a token or the provider names a person by mail (the VPN signer's login provisioner,
  the hosted directory's onboarding), the model maps the address
  back to the row's key. One address is therefore one row: two persons whose address
  (`mail`, else `<login>@<base domain>`; on a hosted directory the one address, never
  `<login>@<base domain>`) is one are refused at load (`load_identity.person_addresses`).
- A person's login is never a system login: not root nor another login, group or prefix
  of the targeted distributions, not an account or command account any catalogue entry
  declares (whether or not the site activates it), and not a user the product's roles
  create by a fixed name (`system-accounts.yml` `product`), nor a group they create
  (`product_groups`). All are refused at load
  ([System logins and groups](#system-logins-and-groups)); the uid floor
  `entities.FIRST_ID` keeps persons off system uids on every backend, a row without a pin
  included (the directory's and the provider's ranges start at the floor). A user a
  distribution package creates is outside the model's view.
- What the model cannot see is the directory's own content: a realm or a provider user
  created by hand under another name. A booking estate's nodes carry the names the
  directory gives; onboarding a person writes the row's key as the provider's POSIX username.

The rule is about persons. Identity accounts and command accounts are named by their key
too, but they are machines' logins and no token maps to them.

## Persons

`persons.yml` holds one row per person for both backends. The backend
decides what a row must and may say:

| | directory site | local site |
|---|---|---|
| `groups` | refused: memberships are the directory's | required |
| `uid` | optional, pins, inside `realm.id_range` | required, from `entities.FIRST_ID` up |
| group `gid` in `identity.yml` | optional, pins, inside `realm.id_range`; unique | required for every group a person names; unique; from `entities.FIRST_ID` up |
| `realm` in `identity.yml` | required, with `id_range` (`first` from `entities.FIRST_ID` up) and `hbac` | optional, without `id_range` |

On a hosted directory a group states no `gid` (the provider's number is the group's), except a
booking estate's group, whose `gid` is the booked nodes' alone and lies outside `id_range`.
A membership therefore has exactly one home per site. Two groups with one
gid are refused on both backends: on a directory site a gid is a pin, and
two groups pinned to one number are as wrong as two local ones. The uid
floor `entities.FIRST_ID` holds on every backend. The gid floor holds wherever a group states a gid
on a site without a directory; on a directory site the range does it, since `realm.id_range` starts
at `entities.FIRST_ID` or above. A
directory site's pin must lie in the range its directory allocates from,
`realm.id_range: {first, last}`, a site value with no product default (the
directory's own range); a pin below it collides with a distribution's
system group on every host, so the range itself starts at
`entities.FIRST_ID` or above: one floor for both backends. A local site
states no range: its floor is `entities.FIRST_ID` already. uids are unique
across persons and accounts; the range check covers a directory site's groups and
persons, and a hosted directory's persons (its `id_range` is the uids onboarding allocates).
On a local site no person's or account's uid equals a group's gid: a local
user's private group takes its uid as gid.
`local_users(site, host)` gives the persons a converged host's access
rules admit.

What a row says of the person:

- **Names.** `given` and `family`; `display` defaults to "given family"
  and is the gecos. There is no `name` field: a single name beside the two
  would be a second home that could disagree.
- **Keys.** Rows of `{key, verified_on?}`, never bare strings: the date a
  key was compared with its owner in person is recorded beside it (recorded,
  never proven). The keys are exact on both backends: the
  model's list is the whole attribute, set, never appended. A key is a
  whole `authorized_keys` line: type, base64 blob and an optional
  printable comment (`load_identity.SSH_KEY`, matched whole); options before
  the type or a second line after the blob are refused.
- **Login method.** `login` is `key`, `password`, `key+password` or `none`;
  it decides whether a local person has a password slot and whether the
  person gets a shell ([Local users](#local-users)). It is a local-backend
  field: on a directory site the login gate decides how a person logs in,
  and no load rule reads `login` there
  ([../linux.md#identity_client](../linux.md#identity_client)).
- **Profile, quotas, deliveries.** The person profile applied at onboard
  and the person's overrides of it ([Person profiles](#person-profiles)).
- **Departure.** `left` is set exactly when `enabled` is false: a leaver
  has a date, an active person none. Every date in the person files is a
  real calendar date; an impossible one is one problem, not followed by an
  `enabled`/`left` one. A returning person is enabled with
  `left` cleared and keeps login and uid.
- **Mac backup.** `mac_backup` states that the person's Mac backs up to the site's off-site
  provider ([A person's Mac backup](#a-persons-mac-backup)).
- **Mail.** Required where a delivery the person's profile switches on
  addresses persons by mail.

`persons`, `root_keys` (the keys of persons with `root`) and
`watched_groups` (groups whose membership is a security decision) are site
queries. A person's secret slots depend on the backend
([secrets.md#person-and-account-slots](secrets.md#person-and-account-slots)).

## Approval keys

`approval_keys` holds the four keys a person approves with, one per purpose:
`confirmed` and `automatic` (the two the issuer certifies, under the principals
`<login>:confirmed` and `<login>:automatic`), `delegation` and `connection`.
Each is a `keys` row, `{key, verified_on?}`, which `fundament person enrol` writes
([approvals.md#a-persons-machine](approvals.md#a-persons-machine)). The field is optional; a row
carries all four or none, and a replaced machine replaces the block. It is a
field of its own so that no login path (`local_users`, `root_keys`, the
directory's or the provider's key list) can reach it. Refused at load:

- a purpose other than the four, or a partial set;
- a key that is not one OpenSSH public key line of type `ssh-ed25519` or
  `ecdsa-sha2-nistp256`, the two the approval system certifies;
- two purposes of one person with one key: a service tells a confirmed approval
  from an automatic one only by the name in the certificate;
- an approval key that is a login key or a `mac_backup.key` of any person, an account's `pubkey`,
  another person's approval key, or a public half the site holds (automation,
  account, node, cluster, SSH host and carrier keys, the site's SSH
  CA, the approvals CA, the broker's signing key). Keys compare by type and blob, so a comment changes nothing; a leaver's
  row counts.

The login method plays no part: a `login: none` person still has an account
the approval system can act as. On a hosted site a login key entered at the
provider by hand is outside the model; that it never equals an approval key is the
rule of whoever enters it.

`approval_signers(site)` (`approvals.py`) is what the issuer certifies: per
enabled person with the field, sorted by login, `{login, keys: {confirmed,
automatic}}` with the key lines. `approval_principals(login)` gives the two
certificate names from the login alone.

## Person profiles

A person profile is what onboarding applies: groups, which deliveries run,
their parameters, quotas. Profiles live in the site's `people.yml`, beside
the people numbers (retention, recovery window, retired ids); the word
`profiles` in the catalogue is the role table's
([roles.md#the-profile-table](roles.md#the-profile-table)), and the queries
are named apart (`person_profile` against the profile table's `profiles`).

A profile holds exactly one role group plus entitlements
([groups.md](groups.md)), no builtin group, not the IdP's recovery group
([idp.md#the-recovery-group](idp.md#the-recovery-group)) and no group its role
[holds](groups.md#what-a-role-holds): what every holder of the role has is stated on the role,
a profile states what one person is given beyond it. It names every
active delivery, on or off, with no default, and switches on only active
ones. On a local site a profile's groups must be among each member's
`groups`, since there the person row is the membership's home. A required
delivery parameter must come from the profile or the person. A
lookup-shaped delivery parameter is refused at load, as a role param is
([roles.md#lookup-shaped-values](roles.md#lookup-shaped-values)).

`person_profile(site, login)` gives the profile as applied: groups,
deliveries and parameters (person over profile over default), quotas
(person over profile over the homes parent's quota, or for `offsite` the provider's
`quota`); the home quota is the refquota of the
person's home dataset ([storage.md#homes](storage.md#homes)).
`people.yml`'s two numbers, `retention_days` and `recovery_max_hours`, are required once
a person exists. No product step reads either: there is no `retire` step and no alert on a
recovery window's length.

### Retired ids

`retired_uids` lists uids and logins that left the site for good; neither
is handed out again, to a person (a disabled one included) or an account of
`identity.yml` or a catalogue entry, active on the site or not. A uid listed
twice, a uid below `entities.FIRST_ID`, and a login that is a system login or
a product's account are refused: on a local site the account with that login
and uid is locked on every converged host
([../linux.md#who-left-is-locked](../linux.md#who-left-is-locked)).
Removing a person row without the `retire` event is invisible to a loader,
which sees only the current file, and no product step checks it.

## Deliveries

A delivery is one step of onboarding, offboarding or retirement that a
service type owns (a chat account, a wiki account, a cloud key). Its
contract is a type block `deliveries`, active with its type: its order, the
events it runs on, whether it is keyed by login or mail, which earlier
deliveries it needs, its typed parameters, whether its revocation verifies.
Names and orders are unique across active types and `needs` points at a
lower order, so the onboard order is total and checked.
`active_deliveries(site)` lists them in that order. No delivery name is
written in Python: the product's `cloud-booking` declares `cloud` with its
`automation_key` parameter, and the person slots read it by name from
`slots.yml` ([secrets.md#person-and-account-slots](secrets.md#person-and-account-slots)).

## Logins

A person's or account's login is a POSIX name, `_check.LOGIN`: a lowercase letter or `_`, then
lowercase letters, digits, `_` or `-`, at most 32. A restored realm's logins are kept as they are,
and that spelling reaches the realm, paths and sudo rules. A secret ref segment is a slug, so the
refs carry `_check.ref_entity(login)`, the login with outer `_` and `-` gone and inner `_` as `-`:
`svc_x` has `account/svc-x/password`, and its public half lies under `public/account/svc-x/`. Two
logins of one kind with one slug, or a login with none (`___`), are refused at load.

A login a catalogue entry names (an IdP's bind account) is the catalogue's: a site's account of
another spelling is a different account.

## Realm's domain

A member's name in the realm, `query.realm_name(site, host)`, is its FQDN on the attachment
the realm reaches it on (`query.realm_attachment`): its first attachment on a segment of a
directory service's endpoints, else its first on a zoned segment. On that attachment a `plain`
row gives the base-domain name, any other row the zone's; on a segment without a zone the name
is `<host>.<domain>` under `realm.domain`, and without `domain` the member has none and its
bindings are refused. A host states otherwise with `realm: {name}`. Two hosts with one realm
name are refused. A realm's principals cannot be renamed in place, so these are facts the
live realm fixes: an endpoint enrolled under its segment's zone keeps that name, a container
enrolled flat on the base domain is a `plain` row.

Everything that names a principal or the directory's certificate binds to it: the directory's
hostname, its member list and hostgroups, the client's join and servers, `nfs/<host>`, the
`server` of a share with `sec: krb5*`, the IdP's federation URL, a member's `base_fqdn`. The
resolver answers the realm name too, at the realm's attachment, unless a row says it already.
`realm(site).domain` is the domain, else the site's base domain. On a site without a directory,
`domain` is refused.

**A renamed principal is never the default.** On a host whose keytab holds host principals
and none is `host/<realm name>`, `base` does not write the static name and `identity_client`
does not unenrol: both refuse, naming the enrolled and the model's principal. The site then
states the enrolled name (`realm: {name}`) or `realm: {reenrol: true}`, which unenrols and
joins under the model's name with a fresh join password.

## Realm and access

`realm(site)` returns the ticket policy, its defaults and `id_range`; `hbac(site)` one
rule per `access` entry with the class's hosts, `all` standing for every
joined host. `access` names role groups only.

`realm.hbac` (`enforced` or `allow-all`) is required on a directory site,
with no default. The converge only compares it with the directory's built-in
allow-all rule and reports a difference; it never disables the rule. Enforcing is the
play `fundament play identity.hbac_enforce -e host=<directory server>`, which first
checks that every scoped rule exists and is enabled and that every bound group has a
member, and stops with the list instead of locking anyone out. The rule is disabled,
never deleted, so re-enabling it stays the break-glass. Neither
value is a safe default: `enforced` would lock out every host no access rule
names on a realm running allow-all today, and `allow-all` would make the
unsafe state the unstated one. Authoritative membership binds
only with allow-all off.

Refused at load:

- `realm.hbac` on a site without a directory: it is the directory's access
  control.
- `allow-all` beside a person profile whose role group no access rule
  names. Under allow-all its members log in everywhere, and the site would
  depend on enforcement staying off without saying so.
- `enforced` while a realm member (an unparked host,
  [inventory.md#realm-members](inventory.md#realm-members)) is named by no
  non-empty access entry for one of its classes or `all`; the refusal lists
  the hosts. With the built-in rule off nobody could log in on them, and
  the preflight above would pass vacuously on rules that name nothing. The
  preflight stays the live check; this is the model's.

Queries the identity client binds:

- `realm_member(site, host)`
  ([inventory.md#realm-members](inventory.md#realm-members)).
- `realm_ca(site)`: the realm CA's certificates or `None`
  ([index.md#the-realm-cas-public-file](index.md#the-realm-cas-public-file)).
- `pubkey_only(site, host)`: the logins that authenticate by key alone,
  `root` first (a floor the site can only extend), then the host's
  command accounts, then every active account flagged `unattended`, each
  sorted, each once; a name that is no `LOGIN` raises. Nobody types a
  second factor for them
  ([../linux.md#login_gate](../linux.md#login_gate)).
- `infopipe_readers(site, host)`: the `infopipe_readers` of the types of
  the services the host provides, sorted, each once.

## Grants

Sudo grants come from two homes merged: the site's `grants` and the
`grants` blocks of active catalogue entries, so a product type that needs a
grant ships it and it appears only where the type is bound. A site grant
named like a catalogue grant is refused, and so are two catalogue entries
contributing one grant. A grant without `hosts` applies by origin: a site
grant on every converged host, a type's on the type's providers, a class's
on the class's hosts; `hosts` narrows to classes. `grants_on(site, host)`
gives a converged host's grants.

A grant's `options` are sudo Defaults settings (`name`, `!name` or `name=value`, the
name in lowercase), bound to the grant's commands: a rendered drop-in holds them as
`Defaults!<alias> <options>`, a directory's sudo rule as its sudo options. A grant that
asks for no password states `options: ["!authenticate"]` (quoted: YAML reads a bare `!`
as a tag). A sudoers tag (`NOPASSWD`, `NOEXEC`, `SETENV` and their like) belongs to a
rule, not to a Defaults line, and the load refuses it, naming the setting to write
instead. A lowercase name sudo does not know passes the load; where a drop-in is
rendered, `visudo` refuses it at converge.

A grant's `commands` are absolute paths, or `[ALL]`: sudo's own every command, alone in
its list and rendered as such. It is allowed and never silent: `fundament check` lists each
as a finding (`people.full_root`: the grant, its group, as whom and on which hosts). It is
how a site without a directory server says what a directory's own sudo rules say elsewhere,
that the operators are root.

On a site without a directory, sudo asks a grant's user for the local password unless the
grant's `options` hold `!authenticate`. A person in the grant's group who logs in by key
only has none, so `fundament check` lists each such grant and person as a finding
(`people.passwordless_grants`).

### The infrastructure

`hosts` may name `infrastructure` beside classes: `people.infrastructure(site)`, the
converged, unparked hosts the site runs on rather than works at, derived and never listed:

- the host of a service pinned to it (`provided_by: {host}`);
- a hypervisor (`query.hypervisor`: it carries guests or has a class that may);
- a segment's router (the attachment at the segment's gateway index), where converged.

A class-provided service makes no host infrastructure: `provided_by: {class}` is an agent
on every host of the class (sshd, a node exporter), and counting it would make every host
infrastructure. A class whose hosts are infrastructure all the same (a bastion) is named
beside it. `infrastructure` is reserved: a catalogue class of that name is refused.

## Accounts

`accounts` are non-person accounts of kind `bind`, `service` or `shared`.
There is no `local` kind: a local login is a person. A command account is
no `accounts` kind either; it is a catalogue block.

An account's `auth` is backed by a slot or is model data. Only a
secret-backed auth (`password`, `keytab`) needs the row of the account's
kind in `slots.yml`; one without is refused by name, since the store
would otherwise refuse every write of a credential the model never
derived. `pubkey` is model data (`entities.PUBLIC_AUTH`), and a service
or shared account with `pubkey` or no auth loads on both backends and
derives no slot. A bind account exists to authenticate by password, so it
must name `auth: password`. A `keytab` account on a site without a
directory is refused: nothing could mint it. Which kind has which rows is
[secrets.md#person-and-account-slots](secrets.md#person-and-account-slots).

Accounts have the two homes grants have: the site's `accounts` and the
`accounts` blocks of active types and classes, merged
(`active_accounts(site)`). A product type that needs an account (the IdP's
bind account) ships it and it exists only where the type is bound; product
names are the product's. A site account named like a
contributed one, and one name from two entries, are refused.

- `home` is a path, not a switch, so a
  renderer never invents the directory. It is absolute, normalized and not
  `/`, and never on a `bind` account, which is a directory entry that never
  logs in.
- `rbac_role` is a `bind` account's directory role only; on a directory
  site it is one of the active directory type's `directory.roles`, the
  role vocabulary the product ships with the type. It is not required.
- `uid` is required on a local site for `service` and `shared` accounts,
  which become local users there; it pins on a directory site.
- `known_by` names the group that knows a `shared` account's password
  (only with `auth: password`). The query `known_by(site, group)` gives the
  shared accounts a group knows, those of a group it
  [holds](groups.md#what-a-role-holds) among them. Nothing calls it: no offboard marks such a
  password and no converge rotates it
  ([secrets.md#rotation](secrets.md#rotation)).

## Local users

`local_users(site, host)` is what a local site renders on a converged host:
the persons and the `service` and `shared` accounts whose groups the
host's access admits, and every enabled person on a host that serves
persons. A host serves persons when it provides a type flagged `persons`
(the product's `smb`, whose password database holds everyone) or a share of a
homes parent or of a scratch dataset. A server of homes carries the accounts that own one too. On a directory site the answer is empty: the directory answers.

Each user carries name, kind, uid, groups with gids, keys, shell, home and
its slot refs:

- **Shell.** A person's is the realm's `default_shell`, `/sbin/nologin`
  where `login: none`; an account's is its own.
- **Keys.** A person's key rows; an account's `pubkey`, else the keys of
  the persons in `pubkeys_from_group`.
- **Home.** An account's declared path; a person's none, the renderer's
  default: the model holds no home path for persons.
- **Password.** `local_passwords(site, host)`: a person whose `login` is
  `password` or `key+password` and whom the host's access admits gets the
  stored `person/<login>/password` there, set by `local_accounts` at every
  converge ([../linux.md#local_accounts](../linux.md#local_accounts)). A
  host that holds the account only because it serves persons sets none.
  Every other person on the host has the password field locked: key login
  stays, a password set by hand on the host is gone at the next converge.
  This holds at every converge: a site whose
  persons use a password set by hand on a host gives each such person a
  password login method (`password` or `key+password`) first, then hands
  over the stored value.
  SSH never takes a password, so a `password` person logs in at a console
  or desktop only.

The shell constants live in `people.py`, one home for the loader and the
query.

## Estate persons

`estate_persons(site, estate)` is who may log in on a booking estate's
nodes ([cloud.md#booking-estates](cloud.md#booking-estates)): on a local
site every enabled member of the estate's group as login, uid, gid, gecos,
mail and keys, the gid the estate group's, not a person field. On a
directory or hosted-directory site it is None: the booking service reads the group
from the directory
([../cloud.md#the-account-table-of-a-directory-site](../cloud.md#the-account-table-of-a-directory-site)).

## VPN identities

A `vpn` segment may name `members`, an identity group.
`vpn_identities(site, segment)` is that group with its persons on a local
site, and the group with None elsewhere, where the directory or Google holds
the memberships. One membership home per backend, as for persons.

**Who gets a certificate** (`fundament_model.vpn`). A segment *takes certificates* when it
names `members` and is gatewayed on an `ipsec` interface of a host that terminates IPsec for it: an
appliance, or a managed Linux host that provides an `ikev2` service, whoever configures its IPsec. A person's certificate is for segments: it carries the person's mail
(else `<login>@<base domain>`; on a hosted directory the person's one address) and, for every segment that admits them, the identity
`<login>@<segment>.vpn.<base domain>`. A segment admits an enabled person of `persons.yml` who
is, now, in its members group or in a role that [holds](groups.md#what-a-role-holds) it:

| Backend | Who answers |
|---|---|
| `local` | `persons.yml`: the model |
| `directory` | the person's entry, read on the directory's first server in the same run; a person without an entry or with a locked one gets nothing |
| `hosted-ldap` | `members.hasMember` per group at Google, in the same run; a person the provider does not know gets nothing |

Off a local site nothing is signed without that answer, and a person no segment admits gets no
certificate. Who asks: the controller (`network.vpn_client_cert`, on a site without a `ca`
service) and the online signer's sign-in
([../identity.md#who-the-sign-in-admits](../identity.md#who-the-sign-in-admits)).

The load refuses a person's mail under `vpn.<base domain>`, which would read as a segment's
identity, and an IPsec segment whose name is no label of that domain (a-z, 0-9 and inner
hyphens, at most 63).

## A person's Mac backup

`mac_backup: {account?, key?}` in a person's row says the person's Mac is backed up at the
off-site provider, which states the path and the limits once, and the account where it derives
from the login ([storage.md#a-persons-mac-backup](storage.md#a-persons-mac-backup)); `mac_backup:
{}` is the row before the Mac's enrolment. `account` is the name an `sftp-box` provider gave the
person's account, an off-site login ([Login fields](#login-fields)); a row at a `zfs-host`
states none ([storage.md#at-an-sftp-box](storage.md#at-an-sftp-box)). `key` is the bound key's public half, one `authorized_keys`
line (`ecdsa-sha2-nistp256` from a Mac), which the person's `pledge` makes for the backup program;
`fundament person enrol` writes it from the Mac's enrolment request
([approvals.md#a-macs-backup-key](approvals.md#a-macs-backup-key)). It is public and the only
value of the Mac's backup the model holds.
The load refuses a row with `mac_backup` where no provider states `person_backups`, and a key that
is no public key line.
Until `key` is there `fundament check` lists the person
([findings.md#finding-mac-backup-key](findings.md#finding-mac-backup-key)); a disabled person's
row keeps it, which the offboarding names
([../operate/offboard-person.md](../operate/offboard-person.md)). The
off-site quota of the person's account is `quotas.offsite`: the person's, else the profile's,
else the provider's `quota`; at an `sftp-box`, which has no quota per account, none is stated.

## Login fields

Every model field that names a remote account, an off-site provider's apart (below), is a login name,
`_check.LOGIN` (a portable POSIX login, at most the shadow-utils length),
checked at load through `Check.login`, always as a full match; anything
else is a problem naming the field. The fields: a play target's
`login.user` ([inventory.md](inventory.md)), a grant's `runas`
([Grants](#grants)), a share's `owner` and
`group` ([storage.md#shares](storage.md#shares)), and the product's system
logins and groups ([System logins and groups](#system-logins-and-groups)).
Reason: such a string reaches ssh, sudoers or `chown` as one word, and a
free-text login reached the converge's `ProxyCommand`
([../converge/index.md#ssh_config](../converge/index.md#ssh_config)).

The account at an off-site provider has its own rule, `_check.OFFSITE_LOGIN`: the provider
names it, so it may also start with a digit. A lowercase letter, a digit or `_`, then
lowercase letters, digits, `_` or `-`, at most 32; one of digits only is written in quotes.
It holds for a repository's `account`, an offsite provider's `admin_login` and `account`
(`load_storage.OFFSITE_LOGINS`), a web-hosting provider's `account` ([edge.md](edge.md)) and
`person_backups`' `account` once `{login}` is filled in ([storage.md](storage.md)).

An entity's login (`load_identity.login_of`: persons, identity accounts,
command accounts, diag identities) is a `LOGIN` whose secret ref segment,
`ref_entity(login)`, is a `NAME` ([Logins](#logins) above): an uppercase
letter or a login without a letter or digit is refused at load as a model
problem naming the entity, never reached as a store error.

One login is one account. Refused at load, on both backends:

- a person, an identity account or a command account whose login is a
  system login or a system group (its user-private group would be that
  group), or starts with a system prefix
  ([System logins and groups](#system-logins-and-groups));
- an identity account or a person named like a command account;
- a person named like a group: its user-private group would be that group,
  which the directory refuses to create and `useradd -U` fails on;
- a group named like a command account;
- two catalogue entries declaring one command account;
- a retired login or uid ([Retired ids](#retired-ids));
- an identity group named like a system group or starting with a system
  prefix.

The name checks read the command accounts as the active entries declare
them (`people.catalogue_command_blocks`), whether or not the site activates
them ([Command accounts](#command-accounts)): a product account's name
stays taken on every site whose entry is active.

### System logins and groups

The roles render users and groups onto hosts that already carry the
distribution's own: a site `daemon` would be rendered with a site uid and a
password login over the system `daemon`, a site `staff` group would shadow
the system one. The product therefore carries the static system logins and
groups of the distributions it targets as product data,
`catalogue/system-accounts.yml` (`logins`, `groups`, `prefixes` for the
packages' system users and groups), read by
`system_accounts.system_accounts()`:

- It is the union over both mirror families, because a host's distribution
  family is no model data; the file's header names its sources (the
  distributions' base passwd and group lists and the base image's sysusers
  users).
- It is product layer only: a site catalogue file of that name is refused
  by the closed layout ([catalogue.md#two-layers](catalogue.md#two-layers)).
  There is no override; a site whose person, account or group needs one of
  these names renames it.
- The checks run on both backends: a directory user or group shadowed by a
  local one on a host is as broken as a local clash.
- Its `product` list names the users the product's own roles create by a fixed
  name or a role default (the observability roles' users, `step`, `keycloak`,
  `oauth2-proxy`, ...). It binds persons, and identity groups through the
  users' private groups; the accounts and command accounts of inactive catalogue
  entries bind persons only (`load_identity.product_accounts`).
- Its `product_groups` list names the groups the product's roles create by a
  fixed name beside those private groups (`player-change`, the player role's
  change socket group). Neither a person nor an identity group takes one.

Forced-command accounts are no system accounts: they are command accounts,
checked against persons, accounts and groups like any other.

## Command accounts

A command account is a local account that exists only to receive one forced command over
SSH (a log mirror source, a diagnostic dispatcher, a certificate push receiver, the anchor's
reconciler). It is declared by the catalogue entry whose mechanism needs it: a
`command_accounts` block on a type or class, active by the active rule, on
both backends. Each names the command, who may call (`from`: `site`, the
callers the site names, or `{type}` for that type's providers), the key
expiry, and where the
account lives (`at`: the type's providers or the class's hosts, or
`seats`, the desktops `place` offers
([../workstation.md#place](../workstation.md#place)), or
`push-consumers`, the hosts a certificate is pushed to (a grant of the
block for such an account lands where the account is, not on the type's
providers),
[edge.md#tls-and-certificate-delivery](edge.md#tls-and-certificate-delivery)).

Where the one command needs a privilege, `grant` names a grant of the same
block whose `account` is the command account; a grant of another block or
for another account is refused, so the privilege ships with the mechanism
that needs it and is active exactly where the account is.

The account's target is the first service of its host with an `ssh`
endpoint (the product type `ssh`, a host's SSH daemon;
`query.ssh_service`). Where it lands follows its origin
(`people.account_hosts`):

- a type's account lives on the type's providers, and a provider without
  an `ssh` endpoint is refused: binding the type is the site's choice of
  that host;
- a class's account lands only on the class's hosts that provide an `ssh`
  endpoint, and is absent elsewhere: a class spans hosts the site never
  meant to run sshd on.

The model derives the callers' flow to each account host
([policy.md#implicit-flows](policy.md#implicit-flows)) and the caller's key
slot ([secrets.md#person-and-account-slots](secrets.md#person-and-account-slots)).
A broader declared flow, such as a site's admin ssh flow to every sshd,
covers the caller flow in rendering only; the caller flow stays in
`all_flows` and keeps its dependency
([policy.md#duplicates-and-coverage](policy.md#duplicates-and-coverage)).
An account no host carries derives neither a key slot nor an account
entity.

Who may call is the reach of a forced command into every host the account
lands on, and the firewall cannot scope a flow to one key's command: the
caller flow opens the host's sshd. So the product names a caller source
only where its own model fixes it (`{type}`, the providers of a service
type). An account `from: site` leaves the callers to the site, in
`policy.yml` `command_callers`
([policy.md#command-callers](policy.md#command-callers)), and
`people.command_blocks` resolves it there:

- named: the account takes that group or segment as its source;
- not named: the account is inactive. It lands on no host and derives no
  caller flow, no key slot and no account entity; the catalogue entry
  stays active for everything else it carries.

An account `from: {type}` whose type no host of the site provides is inactive
the same way: it has no caller.

`command_accounts(site, host)` gives each account in effect on a host with
its callers' own prefixes. A binding writes into the key's `from=` what they
arrive as at the host's ssh (`masquerade.ssh_arrivals`), the sources the
host's own firewall rows of the caller flow admit: behind a gateway host's
masquerade its address, through the appliance's tunnel NAT the tunnel address
beside the caller's own. The pull and anchor keys take these; the inventory
pull's are those of its path (`vulns.pull_arrivals`).

`command` starts with a kit program's name, which the converge resolves
against the kit prefix (a role input), or with an absolute path.
Anything else is refused, and so is a command holding a control
character.

The product's observability accounts, each with a key expiry of a
year (the product default; no specification names one):

| Account | Entry | Command | Callers |
|---|---|---|---|
| `diag-agent` | class `managed`, on its hosts that run sshd | `/usr/local/sbin/diag-dispatch agent`, which `fundament.observability.diag` installs | `site` |
| `inventory-pull` | class `managed`, on its hosts that run sshd | the distribution's `/usr/bin/rrsync -ro` | the `prometheus` providers |
| `log-pull` | type `log-source`, on its providers | the distribution's `/usr/bin/rrsync -ro` | the `syslog` providers |

`diag-agent` (`entities.DIAG_AGENT`) is the diag dispatcher's agent
entrance. Its reach is the site's: no host carries it until `policy.yml`
`command_callers` names its callers, and then only the managed hosts that
run sshd. `log-pull` is the sink pulling a source's log directory
read-only; `inventory-pull` the vulnerability scanner pulling a host's
published package inventory read-only, at a site with a metrics server
only. `fundament.observability.pull_source` serves both, one directory
each.
Their exact rows are `catalogue/classes.yml` and
`catalogue/service-types.yml`.

A grant's default scope and a command account's hosts both resolve a
catalogue entry to hosts through one function, `people.entry_hosts(site,
entry)`: a type's providers, a class's hosts.

## What a site provides

- Every person with `given` and `family`, keys as rows, `left` on every
  disabled person, `mail` where a switched-on delivery needs it.
- `people.yml` once it has a person: the two numbers, profiles (or a
  default profile), retired ids.
- On a directory site, `realm.hbac`, and with `enforced` an access entry
  naming every realm member's class (or `all`); on a local site none.
- Persons, accounts and identity groups named apart from the system logins
  and groups ([System logins and groups](#system-logins-and-groups)).
- On a local site, a `uid` for every service and shared account and a gid
  for their groups, uids kept off gids; `known_by` where a group knows a shared password.

On a hosted-ldap site, a `hosted-ldap` provider in `site.yml`, the groups (without gids),
`access` and `grants`, and each converged host's `ldap-client` record.

`fundament.linux.local_accounts` renders local users, their groups and the
host's grants on a local site ([../linux.md#local_accounts](../linux.md#local_accounts)).
No product step runs a delivery or the `retire` event; on a hosted directory the playbooks
`identity.onboard` and `identity.offboard` act on one person
([../identity.md#people-on-a-hosted-directory](../identity.md#people-on-a-hosted-directory)),
on a directory site `identity.onboard` creates one
([../identity.md#directory_person](../identity.md#directory_person)).
