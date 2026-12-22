---
id: hosted-directory-group-numbers-are-the-providers
title: On a hosted directory a group's POSIX number is the provider's, and the product sets none
date: 2026-12-08
status: accepted
---

# On a hosted directory a group's POSIX number is the provider's, and the product sets none

## Context

A hosted-ldap site's `identity.yml` may pin a group's `gid`, "as the provider holds it", inside the
provider entry's `id_range` ([../model/people.md](../model/people.md#a-hosted-directory)). A new
Google Workspace has no documented way to give a group a chosen number: no product play writes one
(`identity.onboard` writes users and their memberships) and the provider offers no field (below).
`ldap_client` renders `id_range` as SSSD's `min_id` and `max_id`, and SSSD ignores a group outside
them. If the provider's number lies outside, the group does not exist on a host, by name either,
and an access rule over it admits nobody.

### What the product does with a group's number today

Read in the sources on 2026-12-08.

| Use | What it needs |
|---|---|
| load: a pinned `gid` lies in `id_range`, the range onboarding also allocates uids from | the number |
| `ldap_client`: `min_id`, `max_id`, one range for users and groups | the number |
| login access, sudo grants, resource limits, polkit rules, seat helpers, the approval broker's `SupplementaryGroups`, the booking host's reading of the estate's group | the name, of a group SSSD accepts |
| VPN issuance and web gates | nothing on a host: they ask the provider's API or read a claim |
| a share's `group`, an SMB `force_group` | the name at converge; the files keep the number the serving host resolves, so server and clients need the same one, for as long as the files live |
| homes and scratch directories | the person's own group (gid = uid), no directory group |
| booked nodes (no directory client): the estate group's line in `extrausers` | the model's number, on the node only; the load requires it on every backend |
| the people page | shows it |

### What the provider documents (read on 2026-12-08)

- [Secure LDAP schema](https://knowledge.workspace.google.com/admin/apps/secure-ldap-schema): a
  group is `objectClass: top, groupOfNames, posixGroup`; its `gidNumber` is "The POSIX GID number
  for the group. This is a stable unique ID, but the group cannot be efficiently looked up by it."
  The page states no derivation, no range and no way to set it; what it says about numbers an
  administrator set through the Admin SDK is about users. A group also carries `objectSid`.
- [Directory API, Group](https://developers.google.com/workspace/admin/directory/reference/rest/v1/groups):
  no gid and no POSIX field.
- [POSIX groups deprecation](https://docs.cloud.google.com/identity/docs/deprecations/posix-groups):
  "you can no longer create new POSIX groups", "existing POSIX groups will be removed on or after
  September 26, 2025". It does not mention Secure LDAP.
- No range is published. One number seen elsewhere, in an error of
  [SSSD issue 7668](https://github.com/SSSD/sssd/issues/7668): "cannot find name for group ID
  706618022" (a user's primary or a group's, it does not say). The same issue reports searches by
  `uidNumber` that Google answered with nothing; one commenter wrote in November 2025 that it
  worked again.

Not verified: that a group carries a `gidNumber` today, how large it is, that it stays.

### What SSSD offers

Read in the manual pages of sssd 2.10.1 (Debian 13); nothing was run.

- `min_id`, `max_id`: an entry outside "is ignored", and the limits "affect even saving entries to
  cache". There is no separate range for groups; `max_id = 0`, the default, is no upper limit.
- `ldap_id_mapping` computes numbers from `objectSid`, "supports only ActiveDirectory objectSID
  mapping", and then ignores `uidNumber` and `gidNumber` for users too.
- `auto_private_groups`, which `ldap_client` sets, allows no uid and gid of the same number.
- A search base takes an LDAP filter.
- `sss_override group-add NAME --gid N` makes a local view for the `ldap` provider. "Overrides data
  are stored in the SSSD cache. If the cache is deleted, all local overrides are lost." The first
  one needs a restart. `override_gid` changes users' primary group only.

### Containers

A user namespace accepts "only the mapped values" in the calls that set group ids
(`user_namespaces(7)`). A container is unprivileged unless the model says otherwise, and the whole
map in the [Proxmox wiki's example](https://pve.proxmox.com/wiki/Unprivileged_LXC_containers)
covers the ids 0 to 65535. A number like the one above lies outside, so a login whose groups
include it is expected to fail there. Not tested. What another hypervisor's default maps was not
read.

### Options

| Option | Costs | Leaves open |
|---|---|---|
| **1. SSSD computes the numbers** (`ldap_id_mapping`) | every uid changes too: onboarded uids and file owners are ignored; documented for Active Directory only | whether it works against Google at all |
| **2. The model's numbers, written on each host** (`sss_override` by `ldap_client`) | state in each host's SSSD cache that is lost with it, silently; every file server and client must carry the same rows, so converge order matters; SSSD must still accept the provider's number first (inferred from the limits above), so the range is widened anyway; unmodelled groups keep theirs unless the group search is filtered to the model's | whether memberships at login show the overridden number |
| **3. The provider's numbers, as they are** | the site chooses no number; an unprivileged container with logins needs a map that covers them; a group deleted and made again has a new number, and its files must be re-owned | the numbers' size; lookups by number |
| **4. A group store of the site's own beside the provider** | SSSD domains are not expected to give one domain's user a group of another (not verified), so it takes a second NSS source and a copy of the memberships; a second place to administer people; against "one user store", which the load enforces | how memberships would stay live |

## Decision

Accepted by the operator on 2026-12-13: "(a), the product takes Google's numbers as they are, once
B12's probe shows each group carries one above 20999; otherwise you come back." Option 3. The
condition held for the one group read (below, "The reading").

On a hosted directory a group's number is the provider's. The product states, sets and overrides
none.

- A group in `identity.yml` takes no `gid` on a hosted-ldap site and the load refuses one. The
  exception is a booking estate's group: its `gid` stays required, is the number on the booked
  nodes only, and lies outside `id_range`.
- `id_range` keeps one meaning: the uids onboarding allocates and pins. `ldap_client` takes its
  `first` as `min_id`, so system ids stay out, and sets no `max_id`. A site states nothing new.
- `fundament check` reports an unprivileged container that runs the directory client on such a
  site: make it a VM or privileged, take its client away, or state an `idmap` that covers the
  numbers.

Why: the only use found that wants a number the model chose is the booked nodes', which stays. All
others want a name, or one number that is the same on every host, which the provider's is without
anything written per host. It is mostly removal.

Option 2 is the one to take instead if people must log in on unprivileged containers whose map the
site will not widen, or if files already owned by chosen numbers must keep them. For the containers
it also needs the group search filtered to the model's groups, and neither was tried.

## Consequences

- Without an upper limit, an account at the provider that onboarding never wrote resolves on the
  hosts under the provider's own uid. It logs in only if it is in an admitted group, as the
  provider's administrator decides; today the range is expected to hide it.
- Every group a person is in at the provider appears on the hosts, named in the model or not.
- A file's group may show as a number where the provider does not answer a lookup by number.
- Leaving the provider means re-owning the files its groups own.
- A site removes the `gid` of its groups. The pages that say a group is made at the provider with
  a POSIX gid, or pinned to one, change with the code: the model's people, group and cloud pages,
  `doc/cloud.md`, `doc/linux.md`, the repin guide and the broker's README.
- Directory and local sites are unchanged.

### The reading

Read on 2026-12-21, from a converge of a host that runs `ldap_client` against the provider (the
trial tool built from commit 915b1757): the report listed one group, an admitting role group, and
gave its `gidNumber` as a ten-digit number far above `max_id` and the site's whole `id_range`; the
host did not know the group (the number lay outside the range then in force, so SSSD ignored it),
and a search of the directory by that number was answered with one entry. So a group read there
carries a number above the range and the provider answers a lookup by it. Only that one group was
read: the others are shown by the group report of each later converge, which says where a number
lies (below `min_id`: ignored; inside the uid range: taken; above: admitted). What stays for a
person is the next converge's lines showing SSSD resolving a group by the provider's number, and
one login by group.

What shows it: the guest cannot show the real Secure LDAP, but the first converge of a host that runs
`ldap_client` with a real client certificate ("read group information" on for its LDAP client at
the provider) does: after the online probe the role reports one line per group the host admits
or a grant names, each starting `ldap_client group:`, and one line for a search by the first
number found. They give the host's `getent group` answer, the directory's `gidNumber` (read the
way the provider's
[testing page](https://knowledge.workspace.google.com/admin/apps/secure-ldap-connectivity-testing)
reads, with the certificate and no `-x`), where the number lies (below `min_id`, inside the uid range, above),
and whether a lookup by number is answered: one entry, or none. The lines are grepped from the
converge's output; nothing is run by hand.

A number below `id_range`'s `first` is ignored, and one inside `id_range` could be a uid's too:
either sends the decision back to the operator. A number above is the case the option rests on.
What stays for a person is comparing a later converge's numbers with the first (do they stay),
and `getent group <name>` with one login for what SSSD does with a number.

## Corrections

- 2026-12-22: the decision's "or state an `idmap` that covers the numbers" reads as if a site had to know the numbers. It does not: one identity row for the gids above the node's default block covers every number the provider can give (`{type: gid, inside: 165536, outside: 165536, count: 4294801759}`), beside the two base rows, because a site that states any row states the whole map. The decision stands.
