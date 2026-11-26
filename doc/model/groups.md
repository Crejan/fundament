# Groups and entitlements

*Explanation.*

An identity group is a row of `identity.yml` `groups`: a name, a `tier`, and optionally
`description`, `watch` and `gid`
([model/README.md#identityyml](../../model/README.md#identityyml)). This page gathers the
group concept: the three tiers, how a person becomes a member, how a group reaches a host,
and what a group carries there. The detailed rules stay where they are and are linked:
[people.md](people.md), [idp.md](idp.md), [../identity.md](../identity.md) and the role
pages. Parsing is `load_identity.py`, the checks `load_identity.check_identity`,
`load_people.py` and `idp.py`, the queries `people.py`.

## The three tiers

`tier` is required and one of `entities.GROUP_TIERS`.

**Role.** What a person is on the site. It is the one tier an `access` rule may name: an
access entry naming another tier is refused ("only role groups decide where someone logs
in", [people.md#realm-and-access](people.md#realm-and-access)). A person profile holds
exactly one role group. On a directory site with `realm.hbac: allow-all`, a profile's role
group that no access rule names is refused.

**Entitlement.** A right held person by person. A profile holds any number of them beside
its role group ([people.md#person-profiles](people.md#person-profiles)). No access rule
names one, so an entitlement never decides a login. The IdP's `recovery_group` must be an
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
| `directory` | the directory | by hand, `ipa group-add-member` ([../identity.md#what-a-site-does-by-hand](../identity.md#what-a-site-does-by-hand)); a person row's `groups` is refused |
| `local` | the person row's `groups` in `persons.yml` | stated in the row, required; it lists the profile's groups |
| `hosted-ldap` | the provider | the `identity.onboard` playbook adds the profile's groups at the provider, `identity.offboard` removes every membership ([../identity.md#people-on-a-hosted-directory](../identity.md#people-on-a-hosted-directory)); a person row's `groups` is refused |

Where the model needs a directory person's groups (the person slots,
`secret_slots._groups`), it reads the profile's groups.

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
  provider is invisible to SSSD. A `gid` is a pin inside the provider's `id_range`.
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
([cloud.md#booking-estates](cloud.md#booking-estates)).

**The trap: an entitlement gives no account and no login.** `admitted` holds the groups of
access entries, and those are role groups. A person is on a host through the access rule of
their role group, or because the host serves persons. A right an entitlement carries on a
host (a sudo rule, a seat group, a fieldbus group) reaches only the members who log in there
through their role group. On a directory site the membership is visible on every member
through SSSD; the login is still HBAC's.

## What a group carries on a host

By itself, nothing: a group row writes no file, rule or limit on a host. The directory
server creates every non-builtin group in the directory with its description, and the IdP
creates one realm group per model group, of every tier, without role mappings
([../identity.md#keycloak](../identity.md#keycloak)). What a member gets on a host comes from
one of the following.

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

### A right from a role input

A role that takes a group's name as an input gives the group's members a right. The name
comes from a class value (`profiles.yml`), a service's params (`services.yml`) or another
model file. The product's cases:

| Input (role) | Where the name is stated | What a member gets | Model check of the name |
|---|---|---|---|
| `ethercat_cap_group` ([fundament.workstation.ethercat_cap](../workstation.md#realtime_limits-rt_tools-realtime_tuning-ethercat_cap)) | class value | sudo rules for the CAP_NET_RAW wrappers and for `ethtool` and `ip link` on the fieldbus ports | none; the role checks the grammar |
| `dcv_server_seat_group` ([fundament.workstation.dcv_server](../workstation.md#dcv_server)) | class value | may claim and release a seat (the helpers check membership); with `dcv_server_seat_sudoers` a local sudo rule for the helpers | none; the role checks the grammar |
| `seat-manager` param `entitled_group` ([fundament.workstation.seat_manager](../workstation.md#seat_manager)) | `services.yml` | may reserve a seat, read from the token's groups claim | the binding refuses a name that is no identity group ([inventory.md#refused-inputs](inventory.md#refused-inputs)) |
| `realm.cert_profiles.<name>.requires_group` ([fundament.identity.ipa_cert](../identity.md#ipa_cert)) | `identity.yml` | a user certificate of the first profile; a user outside the group gets none | must be an identity group |
| `approval-broker` param `administrators_group` ([fundament.identity.approval_broker](approvals.md#the-broker)) | `services.yml` | administers the broker; the unit takes the group as supplementary group | must be an identity group; on a local site an account on the broker's host carries it |
| `player` param `groups`, any type flagged `agents` ([approvals.md#a-service-for-agents](approvals.md#a-service-for-agents)) | `services.yml` | their agents may use the service; the groups reach the broker's site file | non-empty, identity groups; on a local site every admitted person with approval keys has an account on the host |
| `idp` param `recovery_group` ([fundament.identity.keycloak](../identity.md#keycloak)) | `services.yml` | a recovery window: the login path to register a passkey | an entitlement, in no profile and no grant ([idp.md#the-recovery-group](idp.md#the-recovery-group)) |
| account `pubkeys_from_group` ([fundament.identity.ipa_group_pubkeys](../identity.md#ipa_group_pubkeys)) | `identity.yml` | the members' keys are the account's key set; on a local site through `local_users` | must be an identity group |
| account `known_by` | `identity.yml` | knows the shared account's password; a member's offboard marks it for rotation (`people.known_by`) | must be an identity group |
| group `watch` ([fundament.identity.ipa_access_exporter](../identity.md#ipa_access_exporter)) | the group's own row | nothing; the membership is reported and alerted on | the row itself |
| estate `group` ([cloud.md#booking-estates](cloud.md#booking-estates)) | `cloud.yml` | an account on the estate's nodes and full sudo there (`cloud_node_image_sudo_group`) | an identity group with a gid |
| segment `members` ([people.md#vpn-identities](people.md#vpn-identities)) | `segments.yml` | a VPN identity on the segment | must be an identity group |
| publication `auth: {oidc: {groups}}`, a portal's `sso.groups`, a relying party's `groups` ([idp.md](idp.md)) | `services.yml`, `segments.yml`, `identity.yml` | passes the gate, the portal, the party | must be identity groups |
| `remote-console` param `admin_groups` ([fundament.enroll.meshcentral](../enroll.md#meshcentral)) | `services.yml` | site admin on an OIDC login | none |
| `dashboard_roles`, a receiver's `group` ([operations.md#observability](operations.md#observability)) | `observability.yml` | a Grafana role; the chat receiver's subscription | must be identity groups |

### Resource limits

No group carries resource limits. `fundament.workstation.realtime_limits` writes
`/etc/security/limits.d/99-realtime.conf` for `*` (`rtprio`, `memlock`, `nice`) and its
sysctl file on every host with the profile `workstation`: the class `workstation` and the
classes that imply it (`desktop`, `realtime`). Every login on those hosts has the limits
([../workstation.md#realtime_limits-rt_tools-realtime_tuning-ethercat_cap](../workstation.md#realtime_limits-rt_tools-realtime_tuning-ethercat_cap)).

## A worked example

A local site (no directory service). `identity.yml`:

```yaml
groups:
  crew: {tier: role, gid: 3001}
  bus-operators: {tier: entitlement, gid: 3002}
access:
  workstation: [crew]
grants:
  restart-bus:
    description: Restart the fieldbus service.
    group: bus-operators
    commands: [/usr/bin/systemctl restart fieldbus.service]
    hosts: [realtime]
```

`people.yml` has a profile `operator` with `groups: [crew, bus-operators]`; `persons.yml`
a person `ada` with `uid: 2001`, `profile: operator` and `groups: [crew, bus-operators]`.
The hosts: `rig1` of class `realtime`, `ws1` of class `workstation`, `files1` of a class
the access rules do not name, serving no persons.

| Host | Local user | Groups created | Sudo rule |
|---|---|---|---|
| `rig1` | `ada`, in `crew` and `bus-operators` | `crew` 3001, `bus-operators` 3002, `ada`'s private group | `%bus-operators ALL=(root)` the restart command |
| `ws1` | `ada`, in `crew` and `bus-operators` | the same | none: the grant names `realtime` |
| `files1` | none | none | none |

On `rig1` and `ws1` `ada` also has the realtime limits, as every login there does. Had the
access entry named only `realtime`, `ada` would be on `rig1` alone; without `crew` in her
row she would be on no host, `bus-operators` notwithstanding.
