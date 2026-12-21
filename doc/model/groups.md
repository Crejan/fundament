# Groups and entitlements

*Explanation.*

An identity group is a row of `identity.yml` `groups`: a name, a `tier`, and optionally
`description`, `watch`, `gid` and `holds` ([below](#what-a-role-holds))
([model/README.md#identityyml](../../model/README.md#identityyml)). This page gathers the
group concept: the three tiers, how a person becomes a member, how a group reaches a host,
the entitlements and what they bring, and what a group carries on a host. The detailed rules
stay where they are and are linked: [people.md](people.md), [idp.md](idp.md),
[../identity.md](../identity.md) and the role pages. Parsing is `load_identity.py` and
`entitlements.py`, the checks `load_identity.check_identity`, `entitlements.check_entitlements`,
`load_people.py` and `idp.py`, the queries `people.py` and `entitlements.py`.

## The three tiers

`tier` is required and one of `entities.GROUP_TIERS`.

**Role.** What a person is on the site. It is the one tier an `access` rule may name: an
access entry naming another tier is refused ("only role groups decide where someone logs
in", [people.md#realm-and-access](people.md#realm-and-access)). A person profile holds
exactly one role group. On a directory site with `realm.hbac: allow-all`, a profile's role
group that no access rule names is refused. Its row may say what every holder of the role has
([below](#what-a-role-holds)).

**Entitlement.** A right held person by person. A profile holds any number of them beside
its role group ([people.md#person-profiles](people.md#person-profiles)). No access rule
names one, so an entitlement never decides a login. The group of an
[entitlement](#entitlements) has this tier. The IdP's `recovery_group` must be an
entitlement, and no profile and no grant may name it
([idp.md#the-recovery-group](idp.md#the-recovery-group)).

**Builtin.** A group the directory has of its own. The directory server neither creates nor
describes it: `bind_freeipa_server` leaves builtin groups out of `freeipa_server_groups`. A
profile may not hold one.

What the tier does not restrict:

- A grant's `group` may name a group of any tier. The one group a grant may not name is the
  IdP's recovery group.
- A local person row's `groups` carry no tier rule: the row must list its profile's groups
  and may list more.
- Every other field that names a group (an account's `groups`, `pubkeys_from_group` and
  `known_by`, a segment's `members`, an estate's `group`, the group lists below) takes any
  tier.

Beside these checks the tier changes one derivation: `people.root_grants` with a server
leaves out the `ALL` grant of a role group that has full root on the server too, never one
of another tier, since an entitlement is held person by person
([storage.md#transport-security](storage.md#transport-security)).

Names: a group is never named like a person, an account, a command account or a system
group of the targeted distributions
([people.md#system-logins-and-groups](people.md#system-logins-and-groups)).

## Membership

One home per backend ([people.md#the-backend-is-derived](people.md#the-backend-is-derived)):

| Backend | Where a person's memberships live | How they are made |
|---|---|---|
| `directory` | the directory | `identity.onboard` adds the profile's groups once, when it creates the person; after that by hand, `ipa group-add-member` ([../identity.md#what-a-site-does-by-hand](../identity.md#what-a-site-does-by-hand)); a person row's `groups` is refused |
| `local` | the person row's `groups` in `persons.yml` | stated in the row, required; it lists the profile's groups |
| `hosted-ldap` | the provider | the `identity.onboard` playbook adds the profile's groups at the provider, `identity.offboard` removes every membership ([../identity.md#people-on-a-hosted-directory](../identity.md#people-on-a-hosted-directory)); a person row's `groups` is refused |

Where the model needs a directory person's groups (the person slots,
`secret_slots._groups`), it reads the profile's groups and what its role
[holds](#what-a-role-holds).

An account's `groups` are structural memberships: the directory server converges them with
the account, and on a local site they are the local user's groups
([people.md#accounts](people.md#accounts)).

## How a group reaches a host

```mermaid
flowchart LR
  P[person] -->|member| R[role group]
  P -->|member| E[entitlement]
  R -->|access rule of a class| L[account and login on the class's hosts]
  E -->|grant or role input| X[a right on a host]
  L -.->|needed to use| X
```

- **Directory.** A realm member resolves groups and memberships through SSSD over NSS
  ([../linux.md#identity_client](../linux.md#identity_client)). Who may log in is HBAC: one
  rule per access entry (`people.hbac`), in force with `realm.hbac: enforced`; with
  `allow-all` the directory's built-in rule admits every user on every member. A `gid` is a
  pin inside `realm.id_range`.
- **Hosted directory.** `ldap_client` reads the provider over LDAP through SSSD; its access
  provider admits `people.admitted(site, host)`, the groups of the access entries for the
  host's classes, and denies all when there are none
  ([../linux.md#ldap_client](../linux.md#ldap_client)). A group without a POSIX gid at the
  provider is invisible to SSSD. A group's number is the provider's: the site states no `gid`
  for it and the load refuses one ([people.md](people.md#a-hosted-directory)); the booking
  estate's group is the one exception, below. `id_range` is the uids onboarding allocates, and
  `ldap_client` takes its `first` as SSSD's `min_id` and sets no upper limit.
- **A host without the directory client**, on either kind: no group admits anybody there,
  and no person account or key file is the product's
  ([people.md#a-host-without-the-directory-client](people.md#a-host-without-the-directory-client)).
- **Local.** `local_accounts` renders `people.local_users(site, host)` on a converged host
  ([people.md#local-users](people.md#local-users),
  [../linux.md#local_accounts](../linux.md#local_accounts)): an enabled person whose
  `groups` meet `admitted(site, host)`; every enabled person where the host serves persons
  (it provides a type flagged `persons`, the homes share or a scratch share); a `service` or
  `shared` account whose `groups` meet `admitted`. Each user carries all its groups. The
  role creates the groups the host's users hold, at their gids, and nothing else: a group no
  user on the host holds does not exist there. Every group a local person or local account
  names needs a `gid`, at least `entities.FIRST_ID`.

An estate's `group` needs a `gid` on every backend: it is the nodes' group
([cloud.md#booking-estates](cloud.md#booking-estates)). On a hosted directory this is the
only group that states one: the number is on the booked nodes alone, and lies outside
`id_range`, so it cannot be a uid onboarding allocates.

**The trap: an entitlement gives no account and no login.** `admitted` holds the groups of
access entries, and those are role groups. A person is on a host through the access rule of
their role group, or because the host serves persons. A right an entitlement carries on a
host (a sudo rule, a seat group, a fieldbus group) reaches only the members who log in there
through their role group. On a directory site the membership is visible on every member
through SSSD; the login is still HBAC's.

## Entitlements

An entitlement is a model object: a name, a description, the group that stands for it, and
`brings`, the effects its holders get, each from the product's fixed vocabulary. It is
declared once, and every host it applies to derives what its holders get there, as a flow is
declared once in `policy.yml` and every firewall derives its rules from it. A role binds from
that derived result and never takes the group's name from a site value.

Who declares one:

- **The product.** A service type or class carries an `entitlements` block, `name ->
  {description, brings, at?, user_text?}`, active only where its entry is active on the site,
  as its `accounts` and `grants` blocks are. Its group is `ent-<name>`, fixed by the product.
  `at` names an anchor role: the entitlement's limits land on every host that runs it, whatever
  class took its profile row. `user_text` is what a holder reads in the user guide; a site's
  own entitlement shows its `description` there.
- **The site.** `identity.yml` `entitlements` may declare the site's own in the same shape,
  `{description, brings, hosts, group?}`: `hosts` lists the classes whose hosts deliver it,
  `group` defaults to `ent-<name>`.
- **A mapping.** A site row of `group` and `limits` alone, either or both, maps a product
  entitlement to a group the site already has, so a directory with such a group needs no
  rename, and states the site's values for its limits ([below](#limits)). A site never
  redefines what a product entitlement brings: a row named like one with any other key is
  refused, and so is a mapping of one that is not active on the site.

The product's entitlements:

| Entitlement | Contributed by | Group | Brings | Delivered by |
|---|---|---|---|---|
| `thread-scheduling-use` | type `player` | `ent-thread-scheduling-use` | right `thread-scheduling`: have the root daemon change the scheduling of one's own threads | `fundament.workstation.player`, `user_group` in `/etc/p-layer.toml` ([approvals.md#the-player-role](approvals.md#the-player-role)) |
| `fieldbus-use` | class `realtime` | `ent-fieldbus-use` | right `fieldbus-ports`: use the fieldbus ports with raw sockets and set their link | `fundament.workstation.ethercat_cap`, the group of `/etc/sudoers.d/ethercat-cap` ([../workstation.md#realtime_limits-rt_tools-realtime_tuning-ethercat_cap](../workstation.md#realtime_limits-rt_tools-realtime_tuning-ethercat_cap)) |
| `realtime-use` | class `workstation`; delivered `at` `fundament.workstation.realtime_limits`, on every host with the profile `workstation` | `ent-realtime-use` | limits `rtprio: 90, nice: -20, memlock: unlimited`: run realtime-scheduled code | `fundament.linux.group_limits` |
| `network-admin` | class `workstation` | `ent-network-admin` | right `network-connections`: the NetworkManager actions without authentication, but those on the machine's host name and global DNS, to change the other ports; the uplink is not NetworkManager's, and what a holder can still do beyond those ports is in [../network.md#what-network-admin-reaches](../network.md#what-network-admin-reaches) | `fundament.network.workstation_network`, a polkit rule |
| `place-admin` | type `place` | `ent-place-admin` | right `place-administration`: administer `place` and every desktop | `fundament.workstation.place`: `admin_groups` of `/etc/p-lace.toml` and of every imported seat, and a group the gate admits ([../workstation.md#place](../workstation.md#place)) |
| `remote-console-admin` | type `remote-console` | `ent-remote-console-admin` | right `remote-console-administration`: site administrator of the remote console | `fundament.enroll.meshcentral`, `siteadmin` of the OIDC strategy ([../enroll.md#meshcentral](../enroll.md#meshcentral)) |
| `approval-broker-admin` | type `approval-broker` | `ent-approval-broker-admin` | right `approval-broker-administration`: administer the broker | `fundament.identity.approval_broker`: the broker's `administrators_group` and the unit's supplementary group ([approvals.md#the-broker](approvals.md#the-broker)) |

**Read from a sign-in.** `place` and the remote console read their administrators from the groups
the sign-in asserts, under an issuer with `groups_api: google` the group's address (which the remote
console does not match, [../enroll.md#meshcentral](../enroll.md#meshcentral)). No host needs
the group. The gate of a service with `auth: {oidc: {groups}}` admits the groups of its type's
entitlements besides those the publication names, so `ent-place-admin` is named nowhere. The
broker reads its group on its host.

**Params replaced.** `admin_groups` of `place` and of `remote-console` and `administrators_group`
of `approval-broker` are gone; a service that states one is refused at load. What a site does:
[../operate/repin.md#an-administrator-of-a-service-holds-an-entitlement](../operate/repin.md#an-administrator-of-a-service-holds-an-entitlement).

**Renamed.** Four names are gone, and a row of `identity.yml` `entitlements` under an old one
is refused at load with the new one:

| Old | Entitlement now | Old group |
|---|---|---|
| `fieldbus` | `fieldbus-use` | `ent-fieldbus` |
| `realtime` | `realtime-use` | `ent-realtime` |
| `rt-tuning` | `thread-scheduling-use` | `ent-rt-tuning` |
| `netdev` (a group, once the default of the polkit rule's input) | `network-admin` | `netdev` |

A site keeps the group it has by mapping the new entitlement to it. The product derives the
old group no more, so the site declares its row, of tier `entitlement`, with the gid it has:

```yaml
groups:
  ent-fieldbus: {tier: entitlement}      # and gid: where local persons name it
entitlements:
  fieldbus-use: {group: ent-fieldbus}    # was no row, or fieldbus: {group: ...}
```

The same holds for `realtime-use`, `thread-scheduling-use` and `network-admin` (`network-admin:
{group: netdev}`); persons, profiles, accounts and grants go on naming the group. A site that
declares an old group and maps nothing to it loads: the new group is derived beside it with no
member, and whoever held the right through the old one loses it. A person row, profile or
account that names an old derived group the site declares no row for is refused for the missing
group.

`thread-scheduling-use` brings no limits, so a holder cannot set a realtime policy by hand past the
approval the daemon asks for; the tools apply the target process's limits, so with stock
limits a holder can have the daemon set affinity, raise nice and leave a realtime policy, and
lowering nice or setting a realtime priority needs the limits of `realtime-use` (or a site
entitlement that brings limits to the host).

The effects (`entitlements.EFFECTS`), each `{<kind>: <value>}` in `brings`; any other key is
refused:

| Kind | Value | Delivered by |
|---|---|---|
| `right` | a right of `entitlements.RIGHTS` | the one product role that delivers it |
| `limits` | `{rtprio?, nice?, memlock?}`, at least one: `rtprio` 0 to 99, `nice` -20 to 19, `memlock` KiB or `unlimited` | `fundament.linux.group_limits` |

Where the effects are delivered: a product entitlement's right, once its entry is active on
the site, on every converged host that runs the right's delivering role, whatever class put
the role there; its limits on every converged host that runs its anchor role (`at`); its
other effects on the converged hosts of the contributing entry (a type's providers, a class's
hosts); a site entitlement's effects on the hosts of the classes it names.
`entitlements.entitlement_hosts(site, ent)` answers where any of its effects lands, so a
host of a class that takes the anchor role's profile without the contributing class counts.

**The group.** An entitlement in force puts its group into the site's groups with tier
`entitlement` and no gid, without the site declaring it. A site states the gid by writing the
row itself, `ent-thread-scheduling-use: {tier: entitlement, gid: 3002}`; the rule that every group a
local person or account names needs a gid then applies unchanged. A declared row with another
tier, a mapping to a group that is not an entitlement, and two entitlements on one group are
refused. On a directory site the derived group is created in the directory like any other
non-builtin group; membership stays the directory's.

**Queries.** `entitlements(site)` the entitlements in force with their groups resolved;
`entitlement_effects(site, host)` what the host delivers, as `(entitlement, group,
effect)`; `entitlement_holders(site, name)` the logins the model knows to hold it: the
accounts whose `groups` name its group, and on a local site the enabled persons whose row
does. On a directory or hosted directory site a person's membership is no model data, and
the answer holds the accounts alone.

**Checks.** Refused at load: an effect on a host where its delivering role does not run, two
entitlements bringing one right to one host (the role takes one group), `limits` twice in one
`brings`, limits values on a mapping row of an entitlement that brings no limits, a site
entitlement's class that is no class. Several entitlements may bring limits to one host, one
line set per group. Findings: on a local site, a right or limits in force on a host where no
local user is in its group (the host then has no such group, and the effect admits nobody),
the rights a service reads from a sign-in aside (`place-administration`,
`remote-console-administration`);
on any site, limits on an unprivileged container, where no process may raise a hard limit
over the container's own.

### Limits

A `limits` effect raises resource limits for the entitlement's group on the hosts it is in
force on. The product states its values on the product entitlement; a site states its own on
the mapping row, key by key over the product's, with or without `group`:

```yaml
entitlements:
  realtime-use: {group: rt-users, limits: {memlock: 1048576}}  # rt-users: rtprio 90, nice -20, memlock 1048576
```

This is a value, not a redefinition of what the entitlement brings. A site's own entitlement
states its limits in `brings`. `fundament.linux.group_limits` writes one file per host,
`/etc/security/limits.d/90-fundament-groups.conf`, an `@<group> - <limit> <value>` line per
stated limit, soft and hard alike ([../linux.md#group_limits](../linux.md#group_limits)). On a
host where `realtime-use` and a site entitlement with limits are both in force, both groups get
their lines. Which line wins for a person in both groups with different values is pam_limits'
rule, not verified here.

What the limits reach, and what not: pam_limits applies them when a PAM session opens (an
ssh login, `login`, `su`, and the systemd user manager, whose PAM stack has pam_limits on
Debian and Ubuntu), never to a session already open, and never to a system unit, which takes
`LimitRTPRIO=` and the like in the unit. The sources are on the role's page.

### Delivery per identity system

An entitlement states the effect; how it is delivered is chosen per effect kind by what the
site's identity system offers.

| Effect | Directory site | Hosted directory site | Local site |
|---|---|---|---|
| `right` | the product role that delivers it, on the host; the group resolves through SSSD, or the service reads it from a sign-in | the same; the group resolves through SSSD over the provider's LDAP | the same; the group is a local group `local_accounts` creates where a user on the host holds it |
| sudo grant (`grants`; not yet attached to an entitlement) | a sudo rule in the directory (`freeipa_server_grants`), read through SSSD; a grant to an account the directory does not hold, and every grant on a host outside the realm, is a drop-in `admin_keys` writes | a sudoers drop-in `ldap_client` writes from `grants_on` | `/etc/sudoers.d/fundament-grants`, written by `local_accounts` from `grants_on` |
| `limits` | a host file, `group_limits`; the group resolves through NSS (SSSD) | the same | the same; the group resolves through the local group file |
| capability or device access | no effect kind of its own: the fieldbus ports are the right `fieldbus-ports`, delivered like any right | the same | the same |

The directory holds sudo rules, HBAC rules and SELinux user maps centrally, and nothing for
resource limits: the FreeIPA API has `sudorule`, `hbacrule` and `selinuxusermap` and no object
for limits, and SSSD's responders are `nss`, `pam`, `sudo`, `autofs`, `ssh`, `pac` and `ifp`.

## What a role holds

A role group's row may list `holds`: groups of tier `entitlement`, the derived group of a
product entitlement, the group a site mapped one to, or any other of the site's. Every holder of
the role has them, at any time. A [person profile](people.md#person-profiles) acts once, when it
creates a person; a hold also reaches the persons who exist, so a new entitlement is given to a
role in one line.

```yaml
groups:
  role-developer:
    tier: role
    holds: [ent-fieldbus-use, ent-realtime-use]
```

The load refuses (`holds.check_holds`):

- `holds` on a row whose tier is not `role`;
- a name that is no identity group, the derived group of an entitlement that is not in force on
  the site among them (that group does not exist);
- a group of another tier, the role itself, the IdP's `recovery_group`, a name listed twice;
- a person profile that lists a group its role holds: at onboarding it would add a membership of
  the person's own, which stays when the person changes role;
- on a local site, a held group without a `gid` where a person or an account is in the role.

Holding gives no login: `access` names role groups only, and a right on a host reaches a holder
only where they have an account ([above](#how-a-group-reaches-a-host)).

**Local site.** The person rows are the memberships, so the load derives them: a person, a
`service` or a `shared` account in a role is also in the groups the role holds. Every reader sees
it, programs of others included, and no row has to list a held group.

**Directory and hosted directory site.** Nobody is made a member: nothing is written at the
directory or the provider, and no group is nested in another. The product names the role beside
the group wherever it names the group (`people.standing_groups`). **The directory's console does
not show it**: there a holder of the role is a member of the role alone. The people page and the
user guide `fundament doc` writes, and `fundament person status`, say what a role holds.

| Reader of a group | With the roles that hold it |
|---|---|
| sudo grant, the directory's rule (`freeipa_server`) | the rule takes each; a role of the model that no longer stands in it is taken out at the converge |
| sudo grant, drop-in (`ldap_client`, `admin_keys`) | a line per group; the file is written whole |
| right `network-connections` (`workstation_network`) | the polkit rule tests each |
| right `fieldbus-ports` (`ethercat_cap`) | the sudo lines per group |
| limits (`group_limits`) | the same lines per role |
| right `place-administration` (`place`) | the admin groups, the gate and every imported seat |
| right `remote-console-administration` (`meshcentral`) | the list of site administrators |
| a gate or sign-in that reads a token's groups: publications, the documentation portal, a relying party | each is admitted. An application that maps groups to rights of its own does not learn it: whoever sets it up maps the role group too |
| the groups of a service for agents (the broker's directory sync) | the members of a holding role count as members of the named group |
| `dashboard_roles` | the role path tests each |
| account `pubkeys_from_group` (`ipa_group_pubkeys`) | the members of each give their keys |
| certificate profile `requires_group` (`ipa_cert`) | a direct member of any |
| `known_by`, watched groups, a person's slots | a holding role counts; a watched group watches the roles that hold it |

**One name only.** Where a program takes a single group, the load refuses a role that holds the
group it reads and says which program cannot be told; the persons get the membership at the
directory or the provider:

- the thread-scheduling daemon's `user_group` (right `thread-scheduling`);
- the approval broker's administrators (right `approval-broker-administration`);
- the seat manager's `entitled_group`;
- a booking estate's `group`;
- the desktop seat helpers' `dcv_server_seat_group`;
- a share's `group`, which owns its export directory.

**Not read through a hold.** A value the site states itself (`ssh_server_allow_groups`, a site
role's input, an alert receiver's `group`) is taken as written: name the role beside the group
where the input takes a list. A VPN segment's `members`, login (HBAC and the hosted access
list) and the token's groups claim, which carries the person's own groups, are as without a
hold.

**A dropped line ends the right** at the next converge of what reads it (on the broker, its next
directory sync). A membership a person has of their own, from a profile or by hand, stays until
someone removes it.

An entitlement in force that no role holds and nobody is known to is a
[finding](findings.md#finding-entitlement-nobody-holds).

## What a group carries on a host

By itself, nothing: a group row writes no file, rule or limit on a host. The directory
server creates every non-builtin group in the directory with its description, and the IdP
creates one realm group per model group, of every tier, without role mappings
([../identity.md#keycloak](../identity.md#keycloak)). What a member gets on a host comes from
one of the following.

### An entitlement's effects

The effects of the entitlement the group stands for, on the hosts where it is in force
([above](#entitlements)).

### A sudo rule: a grant

A `grants` entry that names the group, from the site's `identity.yml` or from the `grants`
block of an active catalogue entry ([people.md#grants](people.md#grants)). Delivered per
backend:

- **Directory:** a sudo rule in the directory (`freeipa_server_grants`, scoped to the
  hostgroups of its classes), read through SSSD on realm members and the directory's own
  servers. A grant to an account the directory does not hold (`people.local_grant`), and
  every grant on a host outside the realm, is a drop-in that `admin_keys` writes
  (`people.unrendered_grants`, [../linux.md#admin_keys](../linux.md#admin_keys)).
- **Local:** `local_accounts` writes `grants_on(site, host)` to
  `/etc/sudoers.d/fundament-grants`, a group as `%<group>`.
- **Hosted directory:** `ldap_client` writes `grants_on(site, host)` as one sudoers drop-in.
- **A host without the directory client:** a command account's grant alone, a drop-in
  `admin_keys` writes; no group's grant applies
  ([people.md#a-host-without-the-directory-client](people.md#a-host-without-the-directory-client)).

### A right from a role input

A role that takes a group's name as an input gives the group's members a right. The name
comes from a class value (`profiles.yml`), a service's params (`services.yml`) or another
model file. Where a type's param names the group, the type's `user_rights` says in one
sentence what a member may do, for the user guide
([services.md#what-a-type-carries](services.md#what-a-type-carries)). The product's cases:

| Input (role) | Where the name is stated | What a member gets | Model check of the name |
|---|---|---|---|
| `dcv_server_seat_group` ([fundament.workstation.dcv_server](../workstation.md#dcv_server)) | class value | may claim and release a seat (the helpers check membership); with `dcv_server_seat_sudoers` a local sudo rule for the helpers | none; the role checks the grammar |
| `ssh_server_allow_groups` ([fundament.linux.ssh_server](../linux.md#the-ported-host-roles)) | class or host value | a login by ssh: where the list is set, sshd admits only members of its groups, a backstop to the access rules | none; the role refuses a list without `root` |
| `seat-manager` param `entitled_group` ([fundament.workstation.seat_manager](../workstation.md#seat_manager)) | `services.yml` | may reserve a seat, read from the token's groups claim | the binding refuses a name that is no identity group ([inventory.md#refused-inputs](inventory.md#refused-inputs)) |
| `realm.cert_profiles.<name>.requires_group` ([fundament.identity.ipa_cert](../identity.md#ipa_cert)) | `identity.yml` | a user certificate of the first profile; a user outside the group gets none | must be an identity group |
| `player` param `groups`, any type flagged `agents` ([approvals.md#a-service-for-agents](approvals.md#a-service-for-agents)) | `services.yml` | their agents may use the service; the groups reach the broker's site file | non-empty, identity groups; on a local site every admitted person with approval keys has an account on the host |
| `idp` param `recovery_group` ([fundament.identity.keycloak](../identity.md#keycloak)) | `services.yml` | a recovery window: the login path to register a passkey | an entitlement, in no profile and no grant ([idp.md#the-recovery-group](idp.md#the-recovery-group)) |
| account `pubkeys_from_group` ([fundament.identity.ipa_group_pubkeys](../identity.md#ipa_group_pubkeys)) | `identity.yml` | the members' keys are the account's key set; on a local site through `local_users` | must be an identity group |
| account `known_by` | `identity.yml` | knows the shared account's password; a leaver's report names it to be changed (`fundament person status`) | must be an identity group |
| group `watch` ([fundament.identity.ipa_access_exporter](../identity.md#ipa_access_exporter)) | the group's own row | nothing; the membership is reported and alerted on | the row itself |
| estate `group` ([cloud.md#booking-estates](cloud.md#booking-estates)) | `cloud.yml` | an account on the estate's nodes and full sudo there (`cloud_node_image_sudo_group`) | an identity group with a gid |
| segment `members` ([people.md#vpn-identities](people.md#vpn-identities)) | `segments.yml` | a VPN identity on the segment | must be an identity group |
| publication `auth: {oidc: {groups}}`, a portal's `sso.groups`, a relying party's `groups` ([idp.md](idp.md)) | `services.yml`, `segments.yml`, `identity.yml` | passes the gate, the portal, the party | must be identity groups |
| `dashboard_roles`, a receiver's `group` ([operations.md#observability](operations.md#observability)) | `observability.yml` | a Grafana role; the chat receiver's subscription | must be identity groups |

### Resource limits

Only an entitlement's `limits` effect ([above](#limits)). No limits apply to every login:
`fundament.workstation.realtime_limits` keeps the RT sysctl on the hosts with the profile
`workstation` and removes the limits file for `*` an earlier release wrote
([../workstation.md#realtime_limits-rt_tools-realtime_tuning-ethercat_cap](../workstation.md#realtime_limits-rt_tools-realtime_tuning-ethercat_cap)).

## A worked example

A local site (no directory service) with one person and the tuning entitlement.
`identity.yml`:

```yaml
groups:
  crew: {tier: role, gid: 3001}
  ent-thread-scheduling-use: {tier: entitlement, gid: 3002}
access:
  workstation: [crew]
```

`services.yml` binds a `player` service on `rig1` (beside the approval broker the type
needs, [approvals.md](approvals.md)). `people.yml` has a profile `operator` with
`groups: [crew, ent-thread-scheduling-use]`; `persons.yml` a person `ada` with `uid: 2001`,
`profile: operator` and `groups: [crew, ent-thread-scheduling-use]`. The hosts: `rig1` and `ws1` of
class `workstation`, `files1` of a class the access rules do not name, serving no persons.

The broker brings `approval-broker-admin` to its host: until a local user there is in
`ent-approval-broker-admin`, nobody administers it and `fundament check` says so.

The service makes the type `player` active, and with it `thread-scheduling-use`: its group is
`ent-thread-scheduling-use`, its effect the right `thread-scheduling`, delivered on `rig1`, the type's
provider. The site writes the group's row only to state its gid; without the row the group
is still there, without a gid, and `ada`'s row naming it is refused for want of one.

| Host | Local user | Groups created | What `ent-thread-scheduling-use` brings |
|---|---|---|---|
| `rig1` | `ada`, in `crew` and `ent-thread-scheduling-use` | `crew` 3001, `ent-thread-scheduling-use` 3002, `ada`'s private group | `user_group = "ent-thread-scheduling-use"` in `/etc/p-layer.toml`: the daemon changes the scheduling of `ada`'s own threads; no limits file lines: `thread-scheduling-use` brings none |
| `ws1` | `ada`, in `crew` and `ent-thread-scheduling-use` | the same | nothing: no `player` there |
| `files1` | none | none | nothing |

Both hosts are workstations, so `realtime-use` and `network-admin` are in force on both too:
`ent-realtime-use` and `ent-network-admin` are derived, and the limits file on each has
`@ent-realtime-use` lines. Nobody holds either, so `fundament check` reports on `rig1` and
`ws1` that they admit nobody; to give `ada` RT limits on `ws1` the site writes
`ent-realtime-use: {tier: entitlement, gid: 3003}` and adds the group to her profile and her
row.

Without `ent-thread-scheduling-use` in her row, `ada` still logs in on `rig1` and the daemon changes
nothing for her; `fundament check` then reports that the right admits nobody on `rig1`.
Without `crew` she has no account on any host, the entitlement notwithstanding. A site whose
directory already has a group for this maps the entitlement instead of renaming:

```yaml
entitlements:
  thread-scheduling-use: {group: rt-users}
```

`rt-users` must be a declared group of tier `entitlement`; no `ent-thread-scheduling-use` is derived then,
and the role writes `user_group = "rt-users"`.

