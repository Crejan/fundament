# Add a person

*Task.*

Give a person an account, the logins of their role group and the rights of their entitlements.
What the site files must say depends on the account backend.

## The backend decides

The site never declares its backend; the model derives it
([../model/people.md#the-backend-is-derived](../model/people.md#the-backend-is-derived)). No
command prints it. Read it from the files:

| `services.yml` / `site.yml` | Backend |
|---|---|
| a service of type `identity` (the directory) | `directory` |
| no such service, and a `site.yml` provider of type `hosted-ldap` | `hosted-ldap` |
| neither | `local` |

| | `local` | `directory` | `hosted-ldap` |
|---|---|---|---|
| `persons.yml` `groups` | required, includes the profile's groups | refused | refused |
| `persons.yml` `uid` | required, 1000 or above, unique | optional pin inside `realm.id_range` | optional pin inside the provider's `id_range` |
| where memberships live | the row | the directory, by hand: `ipa group-add-member` | the provider; `identity.onboard` adds the profile's groups |
| how the account is made | `local_accounts` at converge, on each converged host the person's role group is admitted to | the product has no step that creates a person's user in the directory | `fundament play SITE identity.onboard -e person=<login>` |
| secret slots | `person/<login>/password` (generate) where the login uses a password | `initial-password`, `bundle-salt` (generate), `certificate` (mint) | `initial-password` (generate) |

Details per backend: [../model/people.md#persons](../model/people.md#persons),
[../model/people.md#a-hosted-directory](../model/people.md#a-hosted-directory),
[../model/groups.md#membership](../model/groups.md#membership).

## Files

- `persons.yml`: the row keyed by the login (the person's Unix login everywhere): `given`,
  `family`, `keys` as `{key, verified_on?}` rows, `login` (`key`, `password`, `key+password`,
  `none`; read on a local site), `profile`, `mail` where a delivery the profile switches on
  needs it, `enabled: true`, plus `groups` and `uid` as the table says. Fields:
  [../../model/README.md#personsyml](../../model/README.md#personsyml).
- `people.yml`: a profile only when no existing one fits. A profile holds exactly one role group
  plus entitlements, and names every active delivery on or off
  ([../model/people.md#person-profiles](../model/people.md#person-profiles)).
- `identity.yml`: a group only when none fits. `tier: role` decides where a person logs in
  (through `access`), `tier: entitlement` is a right held person by person (a grant or a role
  input names it); an entitlement gives no login
  ([../model/groups.md](../model/groups.md)).

## Commands

| Command | Expect |
|---|---|
| `fundament check SITE` | loads; a row breaking the backend's rules is a `model:` line naming it |
| `fundament secret SITE slots` | the person's `person/<login>/...` slots |
| `fundament doc SITE` | `people.md`: groups, who logs in where, grants with their origin, persons |

`fundament flows` changes only where the person's group is a VPN segment's `members` or a source
group.

## Who does what

- **Agent:** the rows, the checks, the commit; the operator's list below for the site's backend.
- **Operator, local:** `fundament converge SITE --limit <class> --check`, then the real run, for
  each class whose access the role group is in. The gate generates `person/<login>/password`
  where the login uses a password, and `local_accounts` sets it on every host that admits the
  person. The handover: `fundament secret SITE get person/<login>/password --print` on the
  operator's terminal, the value to the person out of band (in person or by a channel the
  site trusts), then the scrollback cleared. There is no first-login change: the stored value is the password,
  and a `passwd` on a host is undone by the next converge. SSH takes no password, so a
  `login: password` person logs in at a console or desktop. A person with `login: key` or
  `none` has the password field locked on every host: the first converge with this release
  removes a password set by hand on a host for such a person, so a site that relies on one
  gives the person `key+password` or `password` first.
- **Operator, directory:** the product creates no person's user in the directory and names no
  procedure for it. Memberships are by hand, `ipa group-add-member`
  ([../identity.md#what-a-site-does-by-hand](../identity.md#what-a-site-does-by-hand));
  a certificate: `fundament play SITE identity.issue_certificate -e host=<directory server> -e person=<login>`.
- **Operator, hosted-ldap:** `fundament play SITE identity.onboard -e person=<login> --check`, then
  without `--check`; the run names the initial password's ref to read with `get --print`
  ([../identity.md#people-on-a-hosted-directory](../identity.md#people-on-a-hosted-directory)).

## Concept page

[../model/people.md](../model/people.md) for persons and profiles,
[../model/groups.md](../model/groups.md) for groups and entitlements.

## Not needed

Accounts, command accounts and approval keys, unless the task names them; the IdP internals.
