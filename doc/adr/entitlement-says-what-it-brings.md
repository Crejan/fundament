---
id: entitlement-says-what-it-brings
title: An entitlement is a model object that says what it brings; every host derives it
date: 2026-11-26
status: accepted
---

# An entitlement is a model object that says what it brings; every host derives it

## Context

A group of tier `entitlement` carried nothing by itself. Its effect lived in whichever role
took its name as an input, the model checked such a name at best for being an identity
group, and nothing said what a member of the group gets on which host. Resource limits went
to every login on a workstation (`*` in the limits file), not to the members of a group.
The directory holds sudo rules, HBAC rules and SELinux user maps centrally and has no object
for resource limits (the FreeIPA API's `sudorule`, `hbacrule`, `selinuxusermap`; SSSD's
responders `nss`, `pam`, `sudo`, `autofs`, `ssh`, `pac`, `ifp`). Home text:
`doc/model/groups.md`, "Entitlements".

## Decision

An entitlement is a model object: a name, a description, the group that stands for it, and
`brings`, a list of effects from a fixed product vocabulary. It is declared once and every
host derives what its holders get there, as a flow is declared once and every firewall
derives its rules.

- **Product defines, site adds and maps.** A service type or class declares entitlements in
  the catalogue, in force only where that entry is active on the site. A site declares its
  own in the same shape in `identity.yml`, with `hosts`, the classes that deliver it, and an
  optional `group`. A site row of `group` and `limits` alone maps a product entitlement to a
  group the site already has and states its limits values over the product's; any other row
  named like a product entitlement is refused
  ([site-adds-rows-never-redefines](site-adds-rows-never-redefines.md)).
- **The group.** The group is `ent-<name>` unless mapped or stated. Such a group enters the
  site's groups, tier `entitlement`, as soon as the entitlement is in force; the site states
  a gid by writing the row itself. One group stands for one entitlement. A group that is no
  identity group, or of another tier, is refused.
- **Effect kinds.** `right` (a right one product role delivers) and `limits` (`rtprio`,
  `nice`, `memlock`, written for the group instead of every login). Any other key is
  refused.
- **An effect lands where its mechanism runs**, on converged hosts only: a product
  entitlement's right wherever its delivering role runs; its limits wherever its anchor role
  (`at`) runs, or without one on the contributing entry's hosts; a site entitlement's
  effects on the hosts of its stated classes. An effect on a host where its delivering role
  does not run is refused, and so are two entitlements bringing one right to one host.
- **A role binds from the derived result.** Its binding reads the group of the entitlement
  that brings its right on the host. Where none does, the binding passes an empty group
  where the role's software reads that as nobody, and otherwise refuses the input.

An entitlement states the effect; the delivery is chosen per effect kind by what the site's
identity system offers:

| Effect | Directory site | Hosted directory site | Local site | Built |
|---|---|---|---|---|
| `right` | the product role that delivers it, on the host; the group through SSSD | the same; the group through SSSD over the provider's LDAP | the same; a local group `local_accounts` creates | yes |
| `limits` | a host file `group_limits` writes; the group through NSS (SSSD) | the same | the same; the group from the local group file | yes |
| sudo grant | a sudo rule in the directory, read through SSSD; a grant to an account outside the directory, or on a host outside the realm, a drop-in `admin_keys` writes | a sudoers drop-in `ldap_client` writes | a sudoers drop-in `local_accounts` writes | delivered as `grants` today, not attached to an entitlement |
| capability or device access | no effect kind; the fieldbus ports became the right `fieldbus-ports` | the same | the same | no effect kind |

Decided, not built:

- sudo grants are not attached to an entitlement; they stay the `grants` blocks;
- a right that a web application checks from a token's group claim has no effect kind;
- one entitlement with effects on more than one catalogue entry's hosts;
- roles that still take a group name as an input, stated as a class value or a service
  param, move to an entitlement and lose that input.

## Consequences

- A site whose people had the limits by logging in gives them the entitlement's group.
- `fundament check` reports, on a local site, a right or limits in force on a host where no
  local user holds the group: the effect admits nobody there. On a directory or hosted
  directory site membership is the directory's, so no such finding. Limits on an
  unprivileged container are a finding on every site.
- On a local site a person who holds a derived `ent-<name>` group needs its gid, so the site
  writes the row; a directory site needs nothing but the members.
- Implemented in `fundament_model.entitlements` (`EFFECTS`, `RIGHTS`, `entitlements`,
  `entitlement_effects`, `right_group`, `group_limits`, `entitlement_holders`,
  `check_entitlements`, `entitlement_findings`); the limits by `fundament.linux.group_limits`.
