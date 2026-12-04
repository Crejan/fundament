---
id: host-without-directory-client-takes-holders-from-the-model
title: On a host without the directory client, the holders of a right come from the model and log in by key with sudo without a password
date: 2026-12-04
status: proposed
---

# On a host without the directory client, the holders of a right come from the model and log in by key with sudo without a password

## Context

The operator's direction of 2026-12-04, for a development host outside the internal network of a
site with a hosted directory: root there means login with one's own ssh key and sudo without a
password. No directory access is needed on such a host, no secrets belong on it, and it and its
class run without the directory client and hold no client certificate. The right is meant to be
an entitlement held person by person.

### What the product has today

| Piece | On a hosted directory today | Where |
|---|---|---|
| The directory client | every managed host gets `ldap_client`, and with it the slot `host/<host>/ldap-client`, a client certificate and key; no class or host value leaves it out | the predicate `ldap_client` in `python/model/src/fundament_model/profile_table.py`, `catalogue/slots.yml` of the model package |
| Local accounts | none: `local_accounts` runs on a local site only, and `local_users` is empty elsewhere | `python/model/src/fundament_model/people.py`, [../linux.md#local_accounts](../linux.md#local_accounts) |
| A person row | optional; `keys` is the list onboarding writes to the provider; `uid` only pins; `groups` is refused | [../model/people.md#a-hosted-directory](../model/people.md#a-hosted-directory) |
| `root: true` | the person's keys in root's key file on every host; no account, no scope | `people.root_keys`, [../linux.md#admin_keys](../linux.md#admin_keys) |
| Grants | `ldap_client` writes the host's grants as one sudoers drop-in; `admin_keys` writes drop-ins only on a directory site | [../model/people.md#grants](../model/people.md#grants) |
| Who logs in | the groups of the `access` entries, role groups only; an entitlement decides no login | [../model/groups.md#how-a-group-reaches-a-host](../model/groups.md#how-a-group-reaches-a-host) |
| Removal | membership and key at the provider; `identity.offboard` removes both, then suspends | [hosted-directory-access-ends-by-membership-and-key](hosted-directory-access-ends-by-membership-and-key.md) |

Per directory kind, what a host without the client would take:

- **Local.** Every host is one. `local_accounts` writes users, groups, keys and grants from
  `persons.yml`, and the row is the membership's home. A holder still needs a role group the
  host's access admits.
- **Directory** (the site's own). A class that implies `directory-client` brings the client; a
  `managed` host without it is outside the realm and gets no person accounts at all. `admin_keys`
  writes its grants, which then name groups the host cannot resolve.
- **Hosted directory.** There is no host without the client. The `directory-client` class has no
  effect on the roles here (`realm_member` is a directory site's), and the client comes from
  `managed` itself.

Measured on a copy of the fixture site `example-hosted` with an added host of class `realtime`:
it derives `ldap_client`, the slots `ldap-client`, `ssh-host-key`, `dkms-mok-key`,
`dkms-mok-cert` and `mok-enroll-password`, the watched unit `sssd.service` (from the implied
class `directory-client`) and the effects of `fieldbus-use`, `realtime-use` and `network-admin`.
So a model that wants such a host without the client cannot say it: the gap is the product's.

On a hosted directory, booked cloud nodes are the one place where accounts with full sudo already
exist without a directory client: the booking host reads the estate's group through its own SSSD
and pushes the account table to the node, whose image gives the group `NOPASSWD: ALL`
([../cloud.md#the-account-table-of-a-directory-site](../cloud.md#the-account-table-of-a-directory-site),
`fundament.cloud.cloud_node_image`). A static host has nothing of that.

### The problem

Who holds the right is a membership, and on a hosted directory memberships live at the provider,
which such a host must not ask. Something else has to hold the list of holders and their public
keys, and has to make it true again when a person loses the right or leaves.

### The options

| | A: the site's model | B: the converge reads the provider | C: a committed file from a refresh | D: a push from a host with the client |
|---|---|---|---|---|
| Who writes the list | a commit to `persons.yml` | the provider's group managers | the provider's group managers, then a command and a commit | the provider's group managers |
| The host holds | accounts, public keys, a sudoers file | the same | the same | the same, and the pusher's key as a root-equivalent login |
| A removed person is out | at the next converge of the host, after the commit is on `main` | at the next converge | after refresh, commit and converge | without a converge: SSSD's cache (up to 15 minutes) plus the push interval |
| Provider offboarding alone | takes nothing away here | enough, with a converge | takes nothing away until the refresh | enough |
| Leaver check | the model names the holders; the host is asked | the same, once the provider answered | the same, from the file | the host is asked; the model names nobody |
| Generated pages | list the holders | cannot without a network read | list the file | cannot |
| A new host | converge | converge, with the admin key | converge | converge, and register at the pusher |
| Cost in the product | small: a class property and relaxed refusals | a provider read in the runner, a credential, failure rules | A, and a command, a file in the closed layout, a staleness check | a new service, a command account that makes root accounts, a flow into the host |

**A: the holders are written in the model.** Either a person row names the right (`groups`, the
field a local site uses) or the right's own row lists persons. The row form is recommended: the
keys are there already, `enabled: false` removes every holding with no second edit, and the
queries behind `local_accounts` read it today. A list on the right shows its holders in one place
but needs a new field and new queries, and the generated pages can list the holders either way.

**B: the converge reads the provider.** The controller has Google's client and the admin key
(`identity.onboard`, [../identity.md#people-on-a-hosted-directory](../identity.md#people-on-a-hosted-directory)).
That key is optional today, used by the people plays, and delegated with write scopes; a converge
would need it, or a second slot with read scopes. The model loads without a network, so `check`,
`flows` and the pages would not know the holders. Whoever manages the group at the provider would
grant root on the host with no commit to the site. Keys come from the provider, a key entered
there by hand included. A read that fails must fail the host: an empty answer would lock everybody
out and a kept table would keep a leaver. Suspension stays unread
([hosted-directory-access-ends-by-membership-and-key](hosted-directory-access-ends-by-membership-and-key.md)).

**C: a generated file.** A controller command reads the provider and writes logins, ids and keys
into a file of the site, which the operator commits. The converge stays on committed data
([converge-runs-only-merged-code](converge-runs-only-merged-code.md)). It costs all of A and more,
and a refresh nobody runs is silent.

**D: the booking pattern.** A service on an inside host reads the group over SSSD and pushes
accounts and keys through a forced command on the target. It is the only option that ends access
without a converge, and it keeps one home for the membership. It needs a long-running writer with
root on a host outside the internal network, a standing key for it, and rules for a directory that
does not answer. The booking service pushes to rented nodes it created, at preparation and
`job update`; it is not that writer as it stands.

Not pursued: **root's key file per class** (holders' keys in `/etc/ssh/admin_keys/root`, as
`root: true` does everywhere). It is the smallest change and not what was asked: no personal
account, no sudo, a shared root login. A user certificate from the site's SSH CA
(`fundament.core.site_ca_sign`, `kind: ssh_user`) changes how a key is proven, not where the
holders live, and the host still needs the account.

## Decision

Proposed, not decided. Nothing is built. Option A, the person row.

### The class property

A class may state `directory_client: none`. A host that has such a class, implications included,
runs without the directory client whatever another of its classes implies: the realtime and
workstation classes imply `directory-client`, so the statement has to win. On such a host:

- `local_accounts` runs and `ldap_client` does not; on a directory site `identity_client`,
  `login_gate` and `ticket_sync` do not run either, and the host is no realm member.
- No slot `host/<host>/ldap-client` and no `join-password` is derived. `fundament secret check`
  lists a stored one as an orphan.
- The implied class's `sssd.service` is not watched.
- `local_accounts` writes every grant of the host; `admin_keys` writes none.

The load refuses on such a host whatever needs the client: the site's directory service, a type
with `infopipe_readers` (the booking service), a Kerberos share it serves or mounts. The role
refuses a host that is still set up with a client: a certificate under `/etc/sssd/ldap` on a
hosted directory, an enrolment on the site's own.

### The right and its holders

The right is a group of tier `entitlement`, and the `access` entry of the class names it:

```yaml
# catalogue/classes.yml of the site
dev-rt:
  description: A realtime development host outside the internal network.
  implies: [realtime]
  directory_client: none
# identity.yml
groups:
  ent-dev-rt-root: {tier: entitlement, gid: 20010}
access:
  dev-rt: [ent-dev-rt-root]
grants:
  dev-rt-root:
    description: Holders are root on the development hosts.
    group: ent-dev-rt-root
    commands: [ALL]
    runas: root
    options: ["!authenticate"]
    hosts: [dev-rt]
# persons.yml
ada:
  given: Ada
  family: Sample
  uid: 10005
  groups: [ent-dev-rt-root]
  keys:
    - {key: "ssh-ed25519 AAAA... ada@example.org"}
```

- The `access` entry of a class without the client names groups of tier `entitlement` and no
  others; every other entry names role groups only, as today. This is the one exception to "an
  entitlement decides no login".
- A group such an entry names is **held in the model**. A person row of a hosted or directory site
  may list these groups and no other. The load refuses the group wherever the provider's or the
  directory's membership would be read: a person profile, a grant or role input on a host with the
  client, a publication, portal or relying party, an account. The directory server does not create
  it. One group keeps one home for its membership; the home is now chosen per group, not per site.
- The admitted persons of such a host are the enabled rows that list one of its groups. An `all`
  entry's role groups have no members there, since no row can list them. Administrators reach the
  host with the automation key and their `root: true` keys, as every host.
- The word `root` and the shape `ent-<area>-root` are those proposed in
  [roles-and-entitlements-follow-one-naming](roles-and-entitlements-follow-one-naming.md). This
  record does not depend on it: any name works. That draft also lets a role hold groups and keeps
  `access` to role groups. A model-held group is given person by person, so no role holds it, and
  the load refuses that too; the exception for `access` would be this record's.
- The group and the grant stay two rows.
  [entitlement-says-what-it-brings](entitlement-says-what-it-brings.md) leaves sudo grants
  unattached to an entitlement object; once they attach, the grant moves into it.

### The account, the key, sudo

| Piece | On the host | From |
|---|---|---|
| Name | the person's login | the row's key ([person-name-is-the-login](person-name-is-the-login.md)) |
| uid | the user and its private group | the row's `uid`, now required for a holder, inside the provider's range and equal to what the provider holds |
| Group | the right's group at its gid | `identity.yml`; a gid of the provider's range that the provider does not use |
| Shell | the realm's `default_shell`, else `/bin/bash`; `login: none` gives no shell | as `local_users` does |
| Home | `/home/<login>`, made where missing | new: `local_accounts` makes no home for a person today |
| Password | locked | as for every person without a password slot; a hosted site derives none that a host reads |
| Key | `/etc/ssh/admin_keys/<login>`, exactly the row's `keys` | the model; a key added at the provider by hand does not reach this host |
| Sudo | `/etc/sudoers.d/fundament-grants`, `NOPASSWD` by `!authenticate` | the grant |

The grant is full root. `fundament check` lists it as a finding on every run; the site records its
acceptance in `acknowledged.yml`, which changes no exit code
([../model/findings.md#acknowledged-findings](../model/findings.md#acknowledged-findings)). The
load also refuses such a host as a client of a `sec: sys` share with `xprtsec: mtls`: only a role
group that has root on the server too is let through, never an entitlement
([../model/storage.md#transport-security](../model/storage.md#transport-security)). On the fixture
copy that refused the host while class `workstation` mounted such shares. The site keeps those
mounts off the class.

### Removal

| What happens | What the site does | What the host does at its converge |
|---|---|---|
| a person loses the right | the group leaves the row | locks the account (the role created it, the model no longer holds it): expired, key file removed, out of the group |
| a person leaves | `enabled: false`, `left`, commit; `fundament person offboard` | the same; the disabled and retired logins are locked as on a local site |
| a person is suspended or removed at the provider only | the row has to be edited too | nothing |

`fundament person status` needs a new row per such host: the account. Today it asks a hosted
site's hosts for the person's keys only in key files other than the person's own, so it would
report nothing while the account and its key stand.

### What the product builds

The class field and its refusals; the predicates `ldap_client`, `local_accounts` and
`realm_member`, the slot rows and the watched units per host; `groups` on a remote site's person
row for model-held groups; `local_users`, `leavers`, `entitlement_holders`, the passwordless-grant
and nobody-holds findings per host instead of per local site; the home; the refusal of a leftover
certificate; the account row of the leaver check; the pages, which list a model-held group's
holders where they now say the provider keeps them. Option B, C or D would build the class
property and these predicates too.

### Questions for the operator

**Q1. Where is the list of holders?**
Options: (a) in the site's model, the person row (A): root is given and taken by a commit and your
converge, and offboarding at the provider alone takes nothing away on this host; (b) at the
provider, pushed by an inside host (D): out within minutes with no converge, for a new service that
holds root on the outside host; (c) at the provider, read at each converge (B): the converge needs
a provider credential, and whoever manages the group there grants root. Recommendation: (a).
Blocked: building any of it, and a site's rows.

**Q2. Does `fundament person offboard` lock the account on these hosts itself?**
Options: (a) yes, a new ending step: the command expires the account and removes the key file, and
a host it does not reach stays open in the report; (b) no, as on a local site today: status shows
the account as held until you converge the host. Recommendation: (a), since a leaver here has root.
Blocked: the step; (b) needs only the status row.

**Q3. Which secrets may such a host still hold?** It holds no directory credential. It keeps its
own SSH host key, a TLS pair where a class or share asks for one, and through the workstation class
the module signing key (MOK). A site may share one MOK between hosts, and whoever is root reads
it. Options: (a) its MOK is its own: the load refuses a shared one that reaches such a host; (b)
such a class signs no modules: no DKMS module loads there under Secure Boot; (c) a shared MOK is
accepted. Recommendation: (a). Consequence of (a): one key pair and one enrolment per such host,
and a way out of `shared_slots`, which the product builds: a host cannot point its slot back at
itself today ([../../model/README.md](../../model/README.md)). Blocked: that check, and the host's
key slots.

## Consequences

- A host of such a class cannot carry the directory client by mistake: the model derives neither
  the role nor the certificate. Holders written in the model cannot be given to a host that keeps
  the client, since only a class without it may admit an entitlement group. A site that sets
  neither has an ordinary host with the client; the product does not infer the class from where a
  host stands.
- [hosted-directory-access-ends-by-membership-and-key](hosted-directory-access-ends-by-membership-and-key.md)
  stands: membership and key admit. On such a host both are the model's, so whoever offboards or
  suspends by hand at the provider also edits `persons.yml` and converges.
- A host that ran the client before is installed anew, or the client and its files are removed by
  hand; its certificate is revoked in the provider's console and its slot removed. No product step
  does either.

What this does not solve:

- **Root persists.** Locking an account removes the account's login, not what its holder left as
  root: another key, another account, a unit. A converge restores only what a role writes whole.
  After a holder leaves in doubt, install the host anew.
- **No converge, no removal.** A host that is off, parked or unreachable keeps its accounts.
- **Other rights on the host.** `fieldbus-use`, `realtime-use`, `network-admin` and any other group
  kept at the provider have no member there. Holders have the same through sudo, but no raised
  limits at login. Several model-held groups in the class's `access` entry would admit more
  logins, not give these.
- **The uid.** Nothing compares the row's `uid` with the provider's: onboarding keeps an id the
  provider user already has in range over a differing pin (read in
  `collections/ansible_collections/fundament/identity/plugins/module_utils/workspace.py`).
  Nor does the model see which gids the provider uses.
- **The network.** The flow that lets the holders reach sshd, and what the host itself may reach,
  are the site's `policy.yml`.

Not verified: nothing was run on a host or a provider. Not tried: a login with a home the role
would make, and the removal of SSSD from a host that ran it. That an expired account takes no key
login is what `local_accounts` relies on today; it was not tried here. Measured on a scratch copy
of the fixture site: what a host of class `realtime` derives, the refusal of a person row's
`groups`, the grant and its full-root finding, the share refusal, and the leaver check's holders on
the host. Everything else is read from the code and the pages.
