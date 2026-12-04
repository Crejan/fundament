---
id: roles-and-entitlements-follow-one-naming
title: Roles and entitlements follow one naming, and a person profile is a role's default
date: 2026-12-04
status: proposed
---

# Roles and entitlements follow one naming, and a person profile is a role's default

## Context

The operator's direction of 2026-12-04: the groups need a clear line, in the product first and
then at the sites. How roles and entitlements are named (for example `role-admin` rather than
`role-infra-admin`, entitlements as `ent-<service or area>-<right>`), where an entitlement comes
from, and which entitlements each role gets by default through the profiles. Their examples: a
developer role that gets the fieldbus and realtime entitlements by default, and the
administration of `place` through an entitlement `ent-place-admin` instead of a role.

In this record a **role** is an identity group of tier `role`, and a **profile** is a person
profile of `people.yml`, not a row of the role table. An Ansible role, a bind account's
`rbac_role` and a dashboard role are other things.

### What the product names today

The product has no role group, no person profile and no sudo grant to a group; the grants of its
catalogue (`cert-install`, `anchor-apply`, `seat-manage`) go to forced-command accounts (read in
`python/model/src/fundament_model/catalogue/`). It has three entitlements, and beside them a few
group names of its own:

| Name | Comes from | Grants | Read by |
|---|---|---|---|
| `ent-rt-tuning` | type `player`, entitlement `rt-tuning`, right `thread-scheduling` | the root daemon changes the scheduling of the holder's own threads, on approval | `fundament.workstation.player`, `user_group` of `/etc/p-layer.toml` |
| `ent-fieldbus` | class `realtime`, entitlement `fieldbus`, right `fieldbus-ports` | the fieldbus ports with raw sockets, and setting their link | `fundament.workstation.ethercat_cap`, the group of `/etc/sudoers.d/ethercat-cap` |
| `ent-realtime` | class `workstation`, entitlement `realtime`, at `fundament.workstation.realtime_limits` | limits `rtprio: 90`, `nice: -20`, `memlock: unlimited` | `fundament.linux.group_limits`, `/etc/security/limits.d/90-fundament-groups.conf` |
| `netdev` | the role default of `workstation_network_group`; the role runs on class `workstation` | every NetworkManager polkit action without authentication | `fundament.network.workstation_network`, a polkit rule |
| `admins` | the directory's own superuser group | what the directory gives it | `identity_client_probe_group` of `fundament.linux.identity_client`; the default of the alert parameter `ipa_privileged_group_regex` |
| `ipausers` | the directory's own group of every user | no right | the leaver check leaves it out (`DIRECTORY_DEFAULT_GROUPS` in `python/model/src/fundament_model/leaver.py`) |

The directory server creates every identity group that is not `builtin`, and the IdP a realm
group per identity group. The Unix groups the roles make for their own services
(`fundament-tls`, `player-change`, the service accounts' private groups) and the appliance's
local `admins` are no identity groups and not part of this record. A comment in a seat helper of
`fundament.workstation.dcv_server` still names a default seat group `ent-dcv`; the code has
none.

Fixed by the product are the prefix `ent-` of a derived group (`entitlements.GROUP_PREFIX`), the
three names above (a site may map each to another group), the overridable default `netdev`, and
the directory's `admins` and `ipausers`. A site chooses every other name freely, within the name
grammar and outside the distributions' system groups and the product's accounts and groups
([../model/people.md](../model/people.md#system-logins-and-groups)). Nothing asks for `role-`,
and no product file names `role-admin`, `role-infra-admin` or another role group. The fixture
sites under `tests/model/fixtures/sites/` use bare words for roles (`team`, `family`,
`engineers`, `admins-it`, `bench-team`), entitlement groups with and without `ent-`
(`files-users`, `ent-media`), and one declares `admins` as a role.

Where a site names a group in a role input or a model file, the inputs are listed in
[../model/groups.md](../model/groups.md#a-right-from-a-role-input). `ssh_server_allow_groups`
and `workstation_network_group` take group names too and are in no row of that list.
[entitlement-says-what-it-brings](entitlement-says-what-it-brings.md) decides, not yet built, that
roles which take a group name as an input move to an entitlement and lose the input.

### How a role gets entitlements today

A profile holds exactly one role group and any number of entitlements, written out in the site's
`people.yml`; the product adds nothing to it. A profile is applied once: a directory site's
onboarding adds its groups when it creates the person, and later only on request; a hosted
directory's `identity.onboard` adds them at the provider; on a local site each person row must
list them, and the load refuses a row that lacks one. The role group decides where a person logs
in (`access`); an entitlement never does. An entitlement in force brings its group into the
site's groups with no member
([../model/groups.md](../model/groups.md#entitlements),
[../model/people.md](../model/people.md#person-profiles)).

### Where the patterns disagree

- The three entitlements follow no one shape: `rt-tuning` is an abbreviated activity, `fieldbus`
  a thing, `realtime` a property. None says what the holder may do, and the names of the rights
  (`thread-scheduling`, `fieldbus-ports`) are other words again.
- `netdev` is a group the product defaults to without an entitlement: no prefix, no derived
  group, no description, no check that it is an identity group.
- Administering a product service is a group name in a param, spelled `admin_groups` (`place`,
  `remote-console`) or `administrators_group` (`approval-broker`), and `dashboard_roles` for the
  dashboards. Such a group may be a role, so a role carries a right that no entitlement shows.
- The checks are uneven: `admin_groups` of `remote-console`, `workstation_network_group` and,
  without a `place` service, `dcv_server_seat_group` are not checked to name an identity group.
- Only a derived group is sure to start with `ent-`; a site entitlement and a mapping state any
  group.

## Decision

Proposed, not decided. Nothing is built.

### 1. Naming

- A role group is `role-<kind>`: the kind of person, as one word where one says it (`role-admin`,
  `role-developer`, `role-employee`, `role-guest`). A qualifier is added only where a site has
  two kinds of the same word that log in on different hosts. Reason: a person has exactly one
  role, so its name says who they are, and what they may do is in the profile.
- An entitlement is `<area>-<right>` in the model and `ent-<area>-<right>` as its group. The area
  is what the right is on: for the administration of a service its type (`place`,
  `remote-console`), else the thing (`fieldbus`, `network`, a site's `docs`). Reason: the name
  answers "on what, may do what" without a lookup, and `ent-` stays the derivation of today.
- The right is one of six words:

| Right | The holder may |
|---|---|
| `use` | use the thing or the service as its ordinary user |
| `guest` | use a service through its guest account |
| `read` | see, and change nothing |
| `edit` | change the content, not who may |
| `admin` | administer the service or the area, what others hold in it included |
| `root` | run every command as root on the area's hosts |

- A name never encodes the site or its organisation; a person or a team; a host or a network
  segment where a word for the thing exists; the program behind a service or the mechanism that
  delivers the right (sudo, polkit, a key); or who holds it by default. A role name carries no
  right and no service, an entitlement name no role. Reason: each of these changes while the
  right stays, and a rename costs a directory change.
- The product holds its own catalogue to this. The load refuses no name of a site's: a site's
  groups are its data, and a directory may hold them from before. A new word for a right is a
  change of this record.

### 2. Origin

The product brings an entitlement for what is the same right on every site: administering one of
its services, a device or a limit on a host. A site defines the rest: rights its own roles and
grants deliver, and audiences, which are lists of groups that may hold roles (who passes a
publication or a portal, whose agents use a service, who reserves a seat, holds a VPN identity,
books from an estate, knows a shared account).

- New product entitlements, each active only where its type is: `place-admin` (type `place`),
  `remote-console-admin` (type `remote-console`) and `approval-broker-admin` (type
  `approval-broker`). Each is a `right` of the effect vocabulary, delivered by the type's role.
- The binding passes the role the entitlement's group, in the form the issuer asserts it, and
  where the type has a gate of its own, the gate admits that group without the site naming it. The params `admin_groups` and
  `administrators_group` go, with no second way beside the entitlement. A site that names several
  groups there today gives those persons the one entitlement.
- Where a service reads the right from the sign-in's groups, the finding of a local site that no
  local user holds the group does not apply; the broker reads its group on the host, so there it
  does.
- These stay inputs, which narrows the accepted record's line. Audiences, as above. The seat
  group: one entitlement brings one group to every host that runs its role, and a booked node's
  seats may be claimed by another group than a desktop's. The IdP's `recovery_group`: membership
  is a time window, and no profile holds it. `dashboard_roles` is neither a class value nor a
  service param and stays a mapping of the dashboard server's levels to any group, the
  directory's own included.

The model then shows three kinds of group of tier `entitlement`:

| Kind | Declared in | The group | Who reads it |
|---|---|---|---|
| product entitlement | a service type's or class's `entitlements` block | derived `ent-<name>`, or the site's mapping | the product role that delivers the effect |
| site entitlement | `identity.yml` `entitlements` | derived or stated | the same effect mechanisms, on the classes it names |
| plain group | `identity.yml` `groups` | the row | the grants, inputs and model files that name it |

So that the third kind can be reviewed, the site's generated pages list for every entitlement
group its origin and its readers, and `fundament check` reports one that nothing in the model
reads.

### 3. Defaults

A profile is the default of a role. A site has a profile for each role group, named like the
role without `role-`, that lists the entitlements a person of the role gets; where people of one
role need different defaults, it has a further profile with the same role group. The product
ships no role group and no profile and adds no entitlement to a profile; it only recommends, in
the table below. A site changes a default by editing the list; one person's additional right is
a membership of theirs (the directory's, or the person row on a local site).

Reasons: the profile does exactly this today and needs nothing new; the product knows no role,
and a role name that switched behaviour would be a name as a switch; a default that came with the
product would widen rights by an upgrade, and on a local site stop the load until every person
row lists the new group.

The other way, for a site with many profiles that repeat each other: the catalogue ships kinds of
role with their default entitlements, a profile names its kind, gets those in force and may take
some out. It costs a catalogue block, a profile field, its checks, and the upgrade effect above.

### The product's names

Today the product gives no role any of them by default, since it has no profile.

| Today | Proposed | Grants | Read by | Recommended default of |
|---|---|---|---|---|
| `ent-rt-tuning` | `ent-thread-scheduling-use` | have the root daemon change the scheduling of one's own threads | `fundament.workstation.player` | no role: person by person |
| `ent-fieldbus` | `ent-fieldbus-use` | raw sockets and link settings on the fieldbus ports | `fundament.workstation.ethercat_cap` | `role-developer` |
| `ent-realtime` | `ent-realtime-use` | realtime priorities, locked memory, negative nice | `fundament.linux.group_limits` | `role-developer` |
| `netdev` | `ent-network-admin`, an entitlement of class `workstation` | every NetworkManager action without authentication | `fundament.network.workstation_network` | no role: person by person |
| any group in `place` `admin_groups` | `ent-place-admin` | administer `place` and every desktop | `fundament.workstation.place` | `role-admin` |
| any group in `remote-console` `admin_groups` | `ent-remote-console-admin` | site administrator of the remote console | `fundament.enroll.meshcentral` | `role-admin` |
| any group as `approval-broker` `administrators_group` | `ent-approval-broker-admin` | administer the broker | `fundament.identity.approval_broker` | `role-admin` |
| `admins` | unchanged, the directory's own | what the directory gives its superusers | `fundament.linux.identity_client`, the alert pack | no role: a profile holds no builtin group |
| `ipausers` | unchanged, the directory's own | nothing | the leaver check | every directory user is in it |

### Questions for the operator

**Q1. Do the product's four existing names move to the pattern?**
Options: (a) all four, as in the table; (b) the pattern holds for new names only, and
`rt-tuning`, `fieldbus`, `realtime` and `netdev` stay; (c) the right word is left out where it
would be `use`: `fieldbus` and `realtime` stay, the other two become `thread-scheduling` and
`network-admin`. Recommendation: (a). Consequence: every site that names one of the four edits
its model; by mapping the new entitlement to its present group it touches no host and no
directory. Blocked: the rename, and the proposed names in a site's review of its groups.

**Q2. Which group params become product entitlements?** The accepted record has every group input
move in time. Options: (a) the three admin params move, and audiences, the seat group and
`recovery_group` stay inputs, which narrows that record; (b) `place` alone moves now and the
accepted line stands for all others; (c) nothing moves yet. Recommendation: (a), one way for
every product service that checks an admin group. Consequence: under (a) those three params go,
and a site whose broker administrators are a role group needs a group of tier `entitlement` and
its members. Blocked: building them. A site can name a group of its own, `ent-place-admin`
included, in `admin_groups` today.

**Q3. Where does a role's default live?**
Options: (a) in the site's profile, the product only recommends; (b) kinds of role with default
entitlements in the product catalogue. Recommendation: (a). Consequence: sites repeat their
lists, and no upgrade changes what a new person gets. Blocked: nothing under (a), a site can
write its developer profile today; (b) has to be built first.

## Consequences

If accepted as recommended, the renames and the new entitlements are one change each, without a
compatibility name: the load refuses an old one.

| Change | In the product | In a site that uses it |
|---|---|---|
| `fieldbus` to `fieldbus-use`, `realtime` to `realtime-use` | their keys in `catalogue/classes.yml`; the refusal text of `bind_ethercat_cap`; the role READMEs, model pages, tests and handbook snapshots that name them | a mapping row takes the new key; profiles, person rows, accounts, grants and the group's row take the new group, or the site maps to the old one |
| `rt-tuning` to `thread-scheduling-use` | its key in `catalogue/service-types.yml`; the player's README, model pages, tests and snapshots | the same |
| `netdev` to `ent-network-admin` | a class entitlement and a right; a binding for `workstation_network_group`, whose default goes; the role's pages | a site with a `netdev` row maps `network-admin` to it; without, the derived group has no member, and whoever held the right through another `netdev` loses it |
| the three admin entitlements | `entitlements` blocks in `catalogue/service-types.yml`, three rights, three bindings, the params and their `user_rights` gone, the gate, tests and pages | the param goes from `services.yml`; the group is derived or mapped (to a group of tier `entitlement`, never a role); members are given; a publication need not name the group |

What a site does for a new group where it does not map it:

- **Directory.** The converge creates the new group. It renames and deletes none: the members are
  added by hand, and the old group is removed by hand.
- **Hosted directory.** The group, with a POSIX gid, and its members are made at the provider.
- **Local.** The new row needs a gid. `fundament.linux.local_accounts` refuses a gid that another
  group on the host holds, so the row takes a new one, or the group is renamed on the host first.
  The old group stays on the host without the role's users.

Not verified: everything in this record is read from the product's code, catalogue and pages.
None of the renames was run on a host, a directory or a provider, and whether a supported
distribution ships a local group `netdev` was not checked.

[entitlement-says-what-it-brings](entitlement-says-what-it-brings.md) stands. Of what it names as
decided and not built, this record would take up, for the admin rights, the right a web
application checks from a token's groups and the input that moves to an entitlement; what it
leaves an input narrows that record, as Q2 asks.
