---
id: roles-and-entitlements-follow-one-naming
title: Roles and entitlements follow one naming, and a role says what every holder has
date: 2026-12-04
status: proposed
---

# Roles and entitlements follow one naming, and a role says what every holder has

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

The context describes the product as read on 2026-12-04, before anything of this record was
built; "today" means that state.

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
local `admins` are no identity groups and not part of this record.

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
[../model/groups.md](../model/groups.md#a-right-from-a-role-input).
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

Proposed. The operator answered Q1, Q2 and Q3 on 2026-12-04
([Questions for the operator](#questions-for-the-operator)) and asked with Q3 for an
amendment: a role says what every holder of it has. Section 3 designs it; it and its
questions Q4 and Q5 are open. This record builds nothing.

### 1. Naming

- A role group is `role-<kind>`: the kind of person, as one word where one says it (`role-admin`,
  `role-developer`, `role-employee`, `role-guest`). A qualifier is added only where a site has
  two kinds of the same word that log in on different hosts. Reason: a person has exactly one
  role, so its name says who they are, and what they may do is what the role holds and what
  they are given beyond it ([section 3](#3-defaults)).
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
  where the type has a gate of its own, the gate admits that group without the site naming it.
  The params `admin_groups` and `administrators_group` go, with no second way beside the
  entitlement. A site that names several groups there today gives those persons the one
  entitlement; where one of them is a role group, the role holds the entitlement's group
  ([section 3](#3-defaults)).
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

A role's default is what every holder of the role has, at any time. The site states it on the
role; a profile states what one person is given beyond it, once, at onboarding.

The case that asks for it: a new service brings a new entitlement, say the administration of the
remote console. A profile acts once, so listing the entitlement there gives it to the next
administrator and to none of those who exist. The operator, 2026-12-04: "the role says that
every holder of it has the entitlement".

#### Where the site declares it

A key `holds` on the role group's row of `identity.yml`: a list of groups of tier
`entitlement`.

```yaml
groups:
  role-developer:
    tier: role
    holds: [ent-fieldbus-use, ent-realtime-use]
```

It sits on the row because the role is that group: one home, true for every holder, whatever
profile created the person. It lists group names, as profiles, person rows, grants and access
rules do, so a mapped entitlement is held by the group the site mapped it to. The key is not
named `entitlements`, which in `identity.yml` is the block keyed by entitlement name. Which
groups of the tier may be listed is Q5; the design below assumes every one.

The load refuses:

- `holds` on a row whose tier is not `role`;
- a name that is no identity group of the site, the derived group of an entitlement that is not
  in force among them (that group does not exist); the refusal names both causes;
- a group of another tier: a builtin group, a role group, the role itself;
- the IdP's `recovery_group`, whose membership is a time window;
- a name listed twice;
- a profile that lists a group its role holds: at onboarding it would add a membership of the
  person's own, which stays when the person changes role.

A role that holds a group gets no login by it. `access` still names role groups only, and a
right on a host reaches the holder only where the holder has an account
([../model/groups.md](../model/groups.md#how-a-group-reaches-a-host)).

#### How it is delivered

Two ways: the product names the role group wherever it names a held group (**grant**), or the
role group becomes a member of the held group (**nest**).

Proposed: grant on a directory and on a hosted directory site. On a local site the product
derives the membership: the person rows are the memberships there, so a user in a role group is
rendered into the groups the role holds, in the model, and every reader sees it, programs of
others included. No row has to list a held group; a held group needs a gid like any group a
local person is in. One rule: where the product writes memberships it writes this one, and
where a directory writes them it grants the role.

What granting means for each reader of a group, on a directory or hosted directory site. Role
paths lie under `collections/ansible_collections/fundament/`.

| Reader | Done by | Grant the role as well |
|---|---|---|
| sudo grant, the directory's rule | `identity/roles/freeipa_server/tasks/grants.yml` | works: a rule takes several groups. Its binds only add (`action: member`), so the converge must also take out of its own rules a role of the model that no longer holds the group |
| sudo grant, drop-in | `linux/roles/ldap_client/templates/sudoers.j2`, `linux/roles/admin_keys/templates/grant.j2` | works: a line per group; the file is written whole |
| `network-admin`, polkit | `network/roles/workstation_network/templates/50-network.rules.j2` | works: the rule tests several groups; the input becomes a list |
| `fieldbus-use`, device and capability | `workstation/roles/ethercat_cap/templates/ethercat-cap.j2` | works: its sudo lines per group; the input becomes a list |
| limits | `linux/roles/group_limits/templates/limits.conf.j2` | works: the same lines per role group |
| `thread-scheduling-use` | `workstation/roles/player`, `user_group` of `/etc/p-layer.toml` | not as built: the daemon, of the approval tools, reads one name |
| `place-admin`, the desktops' gate | `workstation/roles/place` (`bind_place`: admin groups, gate, import) | works: lists |
| `remote-console-admin` | `enroll/roles/meshcentral/templates/config.json.j2`, `siteadmin` | works: a list. On a hosted directory see [Not verified](#not-verified) |
| `approval-broker-admin`, read on the host | `identity/roles/approval_broker` (`administrators.conf.j2`, `/etc/page.json`) | not as built: the settings name one group |
| gate or sign-in that reads a token's groups: publications, the documentation portal, portals, relying parties | `edge/roles/docs_portal/templates/oauth2-proxy.cfg.j2`, `bind_site_publications`, `idp.py` | works: lists. An application that maps groups to rights of its own does not learn it: whoever sets it up maps the role group too |
| token claim itself | `identity/roles/keycloak` (group mapper) | unchanged: the claim carries the person's own groups |
| groups of a service for agents (`player`, `porter`) | `python/host/src/fundament_host/approval_directory.py`, the broker's `directory.json` | works with a change: the sync counts the members of the holding roles as members of the named group |
| dashboard levels | `bind_grafana`, the role attribute path | works: the path tests each group |
| shared account's keys (`pubkeys_from_group`) | `identity/roles/ipa_group_pubkeys` | works: the search takes either group |
| certificate profile `requires_group` | `identity/roles/ipa_cert/tasks/issue.yml` | works: a direct member of either |
| `known_by`, watched groups, a person's slots | `people.known_by`, `identity/roles/ipa_access_exporter`, `secret_slots` | works with a change: a holding role counts; a watched group watches the roles that hold it |
| VPN segment `members` | `people.vpn_identity` | nothing to do today: on a directory or hosted directory site neither the controller's issuance nor the online signer reads a directory group |
| seat reservation `entitled_group` | `workstation/roles/seat_manager/templates/config.yaml.j2` | not as built: one name |
| booking estate `group` | `cloud/roles/booking/templates/config.toml.j2`, the nodes' group | not as built: one group, with one gid |
| desktop seat group | `workstation/roles/dcv_server/files/seat/`, a class value | not as built: the helpers test one name; the product's own, it could take a list |
| class values and site roles that take group names (`ssh_server_allow_groups`) | the site states them | not derived: the site names the role group beside the held one, where the input takes a list |
| login: HBAC, the hosted access list | `access` | untouched: it names role groups |
| `recovery_group`, `admins`, `ipausers` | | cannot be held |

Where a reader takes one name only, the load refuses a role that holds the group it reads and
says which program cannot be told; it never drops the holders silently.

What nesting would find:

| Kind | Does nesting exist | Hosts (SSSD) | Sign-ins and services | What the product would do there |
|---|---|---|---|---|
| directory | yes; `memberOf` includes indirect memberships, and the access exporter, the shared accounts' key read and the broker's sync read it | the directory's client is expected to resolve it; not run | Keycloak reads `memberOf`, so the claim would carry the held group; but the group mapper preserves inheritance (`preserve.group.inheritance`), and Keycloak refuses to sync groups where one has two parents [1], which a role under two held groups has. `ipa_cert` accepts direct members only | nest at the converge and remove a nesting the model dropped; stop preserving inheritance; let `ipa_cert` accept nested members |
| hosted directory (Google) | yes, a group can be a member of a group | not established: the LDAP schema page does not say whether `memberOf` includes indirect memberships [2]; `ldap_client` asks the server to resolve them (`ldap_initgroups_use_matching_rule_in_chain`); never tried | the gates' Google provider asks `members.hasMember`, which counts nested members within one domain [3] [4]; the dashboards' asks for direct groups [5]; the transitive query is limited to Enterprise Standard and Plus, Enterprise for Education and Cloud Identity Premium [6]; the broker's sync reads a person's `memberOf` | no product step writes a group into a group: a new play with the admin key, or by hand at the provider |
| local | no: a group file lists users | nothing to resolve | none | nothing: the product writes the memberships, which is the proposal for this kind |

The two ways:

| | Grant | Nest |
|---|---|---|
| changes in the product | one query, "the groups that stand for this one", read by every reader above; the directory's sudo rules lose a role that no longer holds | few readers change; the nesting is converged and removed at the directory, and written at a hosted provider |
| a host or service sees | no new membership: files, rules and gates name the role group beside the held one | the person is a member of the held group; files stay |
| a reader the product does not render, or one that takes one name | does not see the right; the load refuses what it can see | sees it, where the identity system resolves the nesting |
| a person changes role | the role membership is moved; what the old role held ends and what the new one holds starts, as soon as SSSD asks again and at the next sign-in | the same |
| leaver check | lists the role group, and must say what it holds; offboarding ends it with the role | the directory lists the held group too; offboarding ends it with the role |
| generated pages | list the holding roles per group and entitlement; the only place that shows who holds what | list the holding roles; the directory shows it as well |
| a line dropped from `holds` | ends at the next converge | ends once the nesting is removed |

Recommendation: grant (Q4). It needs direct memberships only, so on a hosted directory it does
not hang on what the provider and each service resolve; it writes nothing at a provider; and it
leaves the directory's federation as it is. Its price is the work in every reader, the programs
that take one name, and a directory console that does not show the right.

#### What is left for the profile

- the role group, exactly one, as today;
- groups of tier `entitlement` that a person of this profile is given beyond the role: added
  once at onboarding, memberships of the person's own, which stay until someone removes them;
- where people of one role start with different extras, a further profile with the same role
  group;
- deliveries, their parameters and quotas, unchanged.

A right one person has beyond the role stays a membership of theirs: the directory's, the
provider's, or the person row on a local site.

#### An entitlement nobody holds

A new finding, so that a new entitlement does not arrive unnoticed. On a directory and a hosted
directory site the model holds no person's memberships. "Known to hold" therefore means: a role
holds the group, or an active account of `identity.yml` or the catalogue lists it. A profile that
lists it does not count: it acts once, and says nothing of the persons who exist.

It shows for each entitlement in force, a product's or a site's, whose effect lands on a
converged host and that neither kind of holder is known for:

```
entitlement <name>: no role holds its group <group>, and the model knows nobody who does
(memberships are made at the <directory | provider>); name the group under holds on a role's
row in identity.yml, or acknowledge this line with who is given it person by person
```

An entitlement given person by person on purpose is acknowledged in the site's
`acknowledged.yml` with that as the reason. On a local site the model knows every membership.
There the existing finding that a right admits nobody on a host
([../model/findings.md](../model/findings.md#finding-entitlement-admits-nobody)) counts what
roles hold and stays the one line where it applies; the new line shows only for an entitlement
it does not cover.

#### What does not change

The site decides, never the product. The product ships no role group, no profile and no `holds`
entry, and reads no role's name as a switch. An entitlement an upgrade brings is held by no role
until the site writes it, so an upgrade widens no right; the finding says that it arrived. The
product only recommends, in the table below.

The other way weighed under Q3: the catalogue ships kinds of role with their default
entitlements, and a site's role names its kind. It costs a catalogue block, a field and its
checks, and an upgrade would widen rights.

### The product's names

Today the product gives no role any of them by default.

| Today | Proposed | Grants | Read by | Recommended to be held by |
|---|---|---|---|---|
| `ent-rt-tuning` | `ent-thread-scheduling-use` | have the root daemon change the scheduling of one's own threads | `fundament.workstation.player` | no role: person by person |
| `ent-fieldbus` | `ent-fieldbus-use` | raw sockets and link settings on the fieldbus ports | `fundament.workstation.ethercat_cap` | `role-developer` |
| `ent-realtime` | `ent-realtime-use` | realtime priorities, locked memory, negative nice | `fundament.linux.group_limits` | `role-developer` |
| `netdev` | `ent-network-admin`, an entitlement of class `workstation` | every NetworkManager action without authentication, on every connection it manages, the host's uplink among them | `fundament.network.workstation_network` | no role: person by person |
| any group in `place` `admin_groups` | `ent-place-admin` | administer `place` and every desktop | `fundament.workstation.place` | `role-admin` |
| any group in `remote-console` `admin_groups` | `ent-remote-console-admin` | site administrator of the remote console | `fundament.enroll.meshcentral` | `role-admin` |
| any group as `approval-broker` `administrators_group` | `ent-approval-broker-admin` | administer the broker | `fundament.identity.approval_broker` | `role-admin`; by membership on a directory or hosted directory site while the broker takes one group |
| `admins` | unchanged, the directory's own | what the directory gives its superusers | `fundament.linux.identity_client`, the alert pack | no role: a builtin group is never held |
| `ipausers` | unchanged, the directory's own | nothing | the leaver check | no role: every directory user is in it |

`ent-network-admin` stays recommended for no role although it often goes with `fieldbus-use`:
it is every NetworkManager action, and nothing in the product keeps the uplink out of
NetworkManager, so a holder can take the host off its network. A site that wants it for
everyone who works on the fieldbus writes it into that role's `holds`; the operator chose that
for one site (2026-12-04).

### Questions for the operator

#### Answered, 2026-12-04

**Q1. Do the product's four existing names move to the pattern?**
Options: (a) all four, as in the table; (b) the pattern holds for new names only, and
`rt-tuning`, `fieldbus`, `realtime` and `netdev` stay; (c) the right word is left out where it
would be `use`: `fieldbus` and `realtime` stay, the other two become `thread-scheduling` and
`network-admin`. Recommended: (a).
**Answer: a.** On `netdev` the operator added that the rename is fine "as long as the product
rule gives its holders the same", and that a directory group of that name would collide with the
local group of Debian and Ubuntu. Read from the code: the rule stays and only the group it tests
changes. It does not leave out the host's uplink, which NetworkManager manages like any other
connection.

**Q2. Which group params become product entitlements?** The accepted record has every group input
move in time. Options: (a) the three admin params move, and audiences, the seat group and
`recovery_group` stay inputs, which narrows that record; (b) `place` alone moves now and the
accepted line stands for all others; (c) nothing moves yet. Recommended: (a).
**Answer: a.**

**Q3. Where does a role's default live?**
Options: (a) in the site, the product only recommends; (b) kinds of role with default
entitlements in the product catalogue. Recommended: (a), then as a list in the site's profile.
**Answer: a, with an amendment:** in the site, but on the role, for every holder at any time and
not only at onboarding; "the site decides, never the product".

#### Open, on the amendment

**Q4. How does what a role holds reach hosts and services on a directory or hosted directory
site?**
Options:
(a) the product names the role group wherever it names a held group. Nothing is written at a
provider and nothing depends on nesting. Programs that take one group name (thread scheduling,
the broker's administrators, seat reservation, booking estates, the desktop seat helpers)
refuse a held group until they take a list, and the directory's own console does not show the
right.
(b) the role group is nested in the held group. Every reader sees it where nesting is resolved.
On a directory the converge also removes nestings, the IdP stops preserving group inheritance
and `ipa_cert` changes. On a hosted directory nesting is not established for the hosts and not
given for the dashboards: before anything is built, a hand check on the live directory (a group
nested there, `id` of a member on a host), and the nesting is written by a new play or by hand.
Recommendation: (a), with derived memberships on a local site.
Blocked: building `holds`.

**Q5. Which groups may a role hold?**
Options:
(a) every group of tier `entitlement`: the product's entitlements, the site's, and the site's
plain groups, those of its own sudo rules and audiences among them. Whatever a profile lists
beside the role today can move to the role. Under Q4 (a) the readers of the table in section 3
change.
(b) only a group that stands for an entitlement, a product's or a row of `identity.yml`
`entitlements`. It covers the administration of a new service, devices and limits with a
fraction of the readers; a site's plain groups stay with the profile or the hand, so for them
the case above remains.
Recommendation: (a): "every holder of the role has it" should hold for any right a site gives a
role.
Blocked: building `holds`.

## Consequences

### The renames and the admin entitlements, decided

The renames (Q1 a) and the new entitlements (Q2 a) are one change each, without a compatibility
name: the load refuses an old key in `identity.yml`.

| Change | In the product | In a site that uses it |
|---|---|---|
| `fieldbus` to `fieldbus-use`, `realtime` to `realtime-use` | their keys in `catalogue/classes.yml`; the refusal text of `bind_ethercat_cap`; the role READMEs, model pages, tests and handbook snapshots that name them | a mapping row takes the new key; profiles, person rows, accounts, grants and the group's row take the new group, or the site maps to the old one |
| `rt-tuning` to `thread-scheduling-use` | its key in `catalogue/service-types.yml`; the player's README, model pages, tests and snapshots | the same |
| `netdev` to `ent-network-admin` | a class entitlement and a right; a binding for `workstation_network_group`, whose default goes; the role's pages | a site with a `netdev` row maps `network-admin` to it; without, the derived group has no member, and whoever held the right through another `netdev` loses it |
| the three admin entitlements | `entitlements` blocks in `catalogue/service-types.yml`, three rights, three bindings, the params and their `user_rights` gone, the gate, tests and pages | the param goes from `services.yml`; the group is derived or mapped (to a group of tier `entitlement`, never a role); members are given, and a site that named a role group gives its persons the membership until a role can hold the group; a publication need not name the group |

What a site does for a new group where it does not map it:

- **Directory.** The converge creates the new group. It renames and deletes none: the members are
  added by hand, and the old group is removed by hand.
- **Hosted directory.** The group, with a POSIX gid, and its members are made at the provider.
- **Local.** The new row needs a gid. `fundament.linux.local_accounts` refuses a gid that another
  group on the host holds, so the row takes a new one, or the group is renamed on the host first.
  The old group stays on the host without the role's users.

### The amendment, as recommended

In the product: `holds` and its checks on the group row; derived memberships on a local site;
elsewhere one query for the groups that stand for a held one, read by every reader of section 3,
and the refusal where a reader takes one name; the directory's sudo rules losing a role that no
longer holds; the finding; the generated pages (per group and entitlement the roles that hold
it, per profile what its role holds, and on a directory or hosted directory site that the
directory's console does not show it); the leaver check saying what a person's role holds.

In a site: it writes `holds` on its role rows and takes those groups out of its profiles. The
memberships persons already have stay: whoever wants a role change to end the right removes
them once, at the directory, the provider or the person row.

### Not verified

Read from the product's code, catalogue and pages; no rename and nothing of the amendment was
run on a host, a directory or a provider. Not tried either: that SSSD and the directory's sudo
rules resolve nested groups on the directory the product installs; whether Google's LDAP
resolves them; whether the approval tools, the seat manager or the booking service accept a
list where the product passes one name.

The programs of others were read on 2026-12-04 from their default branches and pages, not from
the versions a site installs. This includes the remote console on a hosted directory: its
Google preset there asks for the customer's groups, not the person's memberships, and takes
their display names [7], while the product passes group mails. Whether any admin group reaches
the console there needs a hand check, with or without this record.

A local group `netdev` exists on the one Debian 13 system looked at; Ubuntu was not looked at.

1. Keycloak, `GroupTreeResolver`:
   <https://github.com/keycloak/keycloak/blob/main/federation/ldap/src/main/java/org/keycloak/storage/ldap/mappers/membership/group/GroupTreeResolver.java>
2. Google, Secure LDAP schema: <https://knowledge.workspace.google.com/admin/apps/secure-ldap-schema>
3. oauth2-proxy, Google provider: <https://github.com/oauth2-proxy/oauth2-proxy/blob/master/providers/google.go>
4. Google, `members.hasMember`:
   <https://developers.google.com/workspace/admin/directory/reference/rest/v1/members/hasMember>
5. Grafana, Google connector:
   <https://github.com/grafana/grafana/blob/main/pkg/login/social/connectors/google_oauth.go>
6. Google, `searchTransitiveGroups`:
   <https://docs.cloud.google.com/identity/docs/reference/rest/v1/groups.memberships/searchTransitiveGroups>
7. MeshCentral, `getGroups` in `webserver.js`: <https://github.com/Ylianst/MeshCentral/blob/master/webserver.js>;
   Google, `groups.list`: <https://docs.cloud.google.com/identity/docs/reference/rest/v1/groups/list>

[entitlement-says-what-it-brings](entitlement-says-what-it-brings.md) stands. Of what it names as
decided and not built, this record takes up, for the admin rights, the right a web application
checks from a token's groups and the input that moves to an entitlement; what it leaves an input
narrows that record (Q2 a). The amendment attaches no effect to a role: a role holds a group, and
what the group brings stays the entitlement's. Where it says a binding reads the one group of an
entitlement, a binding would read that group and the roles that hold it.
