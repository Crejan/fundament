---
id: entitlement-says-what-it-brings
title: An entitlement is a model object that says what it brings; every host derives it
date: 2026-11-26
status: proposed
---

# An entitlement is a model object that says what it brings; every host derives it

## Context

A group of tier `entitlement` carried nothing by itself. Its effect lived in whichever role
took its name as an input: a class value naming the fieldbus capability group, a class value
naming the seat group, a service param naming the group whose members may reserve a seat.
The model checked such a name at best for being an identity group, and nothing said what a
member of the group gets on which host. Resource limits went to every login on a workstation
(`*` in the limits file), not to the members of a group. The directory holds sudo rules,
HBAC rules and SELinux user maps centrally and has no object for resource limits (the FreeIPA
API's `sudorule`, `hbacrule`, `selinuxusermap`; SSSD's responders `nss`, `pam`, `sudo`,
`autofs`, `ssh`, `pac`, `ifp`). Home text: `doc/model/groups.md`, "Entitlements".

## Decision

An entitlement is a model object: a name, a description, the group that stands for it, and
`brings`, a list of effects from a fixed product vocabulary. It is declared once and every
host derives what its holders get there, as a flow is declared once and every firewall
derives its rules. A role binds from the derived result and never takes a loose group name.

- **Product defines, site adds and maps.** The product defines generic entitlements in the
  catalogue, contributed by the service type or class they belong to and active only where
  that entry is active on the site, as the `accounts` and `grants` blocks are. A site may
  declare its own in the same shape in `identity.yml` (with the classes that deliver it), and
  may map a product entitlement to a group it already has, so a directory with such a group
  needs no rename. A site never redefines what a product entitlement brings
  ([site-adds-rows-never-redefines](site-adds-rows-never-redefines.md)): a site row named like
  one with anything but the mapping is refused.
- **Generic group.** A product entitlement's group is `ent-<name>`, fixed by the product,
  unless the site maps it. The group exists among the site's groups, tier `entitlement`, as
  soon as the entitlement is active; the site states a gid by writing the row itself. A row of
  another tier, or a mapping to a group that is not an entitlement, is refused.
- **Effects derived per host.** An effect is delivered on the hosts of the contributing entry
  (a type's providers, a class's hosts) or, for a site entitlement, of the classes it names.
  Each effect kind names the role that delivers it; an effect on a host where that role does
  not run is refused, and so is an effect key outside the vocabulary.
- **Limits.** Resource limits (`rtprio`, `nice`, `memlock`) are an effect with product
  defaults and a site override, delivered to the entitlement's group instead of every login.
- **Delivery per identity system.** An entitlement states the effect; the delivery is chosen
  per effect kind by what the site's identity system offers:

  | Effect | Directory site | Hosted directory site | Local site |
  |---|---|---|---|
  | `right` | the product role that delivers it, on the host; the group through SSSD | the same; the group through SSSD over LDAP | the same; a local group |
  | sudo grant (grants today, not yet attached to an entitlement) | a sudo rule in the directory, read through SSSD; a grant to an account outside the directory, or on a host outside the realm, a drop-in `admin_keys` writes | a sudoers drop-in `ldap_client` writes | a sudoers drop-in `local_accounts` writes |
  | `limits` | a host file (`group_limits`); the group resolved through NSS | the same | the same |
  | capability or device access | no effect kind of its own; the fieldbus ports are the right `fieldbus-ports` | the same | the same |

## Consequences

- `fundament_model.entitlements` holds the vocabulary (`EFFECTS`, `RIGHTS`), the parsing of
  the catalogue block and the site rows, the queries `entitlements`, `entitlement_effects`,
  `entitlement_holders`, `group_limits`, the checks and the findings. The effects are `right`
  and `limits`. The product entitlements are `rt-tuning` of the type `player` (the right,
  bound into `user_group` of `/etc/p-layer.toml` by `bind_player`, and limits) and `realtime`
  of the class `workstation` (limits).
- The limits file for every login is gone: `fundament.linux.group_limits` writes `@<group>`
  lines where a limits effect lands, and the realtime role removes the old file. A site whose
  people had the limits by logging in gives them the entitlement's group.
- Roles that take a group name migrate to an entitlement and bind from it, deleting the old
  input: the fieldbus capability role (to the right `fieldbus-ports` of the class `realtime`'s
  entitlement `fieldbus`), the seat and remote desktop groups. Existing `grants` may attach to
  an entitlement.
- `fundament check` reports, on a local site, a right in force on a host where no local user
  holds its group: the right admits nobody there. On a directory or hosted directory site
  a person's membership is the directory's: no finding, and `entitlement_holders` names the
  accounts alone. The same finding covers limits, and limits on an unprivileged container are
  a finding on every site. Load refuses an effect without its role on the host and two
  entitlements bringing one right to one host; several may bring limits.
- A site with a directory that already has a group for a product entitlement maps it; a site
  without one gets `ent-<name>` derived and states members and, on a local site, the gid.
