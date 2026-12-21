# Add a person

*Task.*

Give a person an account, the logins of their role group and the rights of their entitlements,
and their machine its approval keys. What the site files must say depends on the account backend.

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
| where memberships live | the row | the directory; `identity.onboard` adds the profile's groups once, at creation, then by hand: `ipa group-add-member` | the provider; `identity.onboard` adds the profile's groups |
| how the account is made | `local_accounts` at converge, on each converged host the person's role group is admitted to | `fundament play identity.onboard -e person=<login>` | `fundament play identity.onboard -e person=<login>` |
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
  On every backend the row is what gives the person a home dataset and a scratch directory,
  where the site has them; its `quotas.home`, or the profile's, is the home's refquota
  ([../model/storage.md#homes](../model/storage.md#homes)).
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
| `fundament check` | loads; a row breaking the backend's rules is a `model:` line naming it |
| `fundament secret slots` | the person's `person/<login>/...` slots |
| `fundament doc` | `people.md`: groups, who logs in where, grants with their origin, persons |

`fundament flows` changes only where the person's group is a VPN segment's `members` or a source
group.

## Who does what

- **Agent:** the rows, the checks, the commit; the operator's list below for the site's backend.
- **Operator, approval keys:** [below](#approval-keys); an agent session runs neither command.
- **Operator, local:** `fundament converge --limit <class> --check`, then the real run, for
  each class whose access the role group is in. The gate generates `person/<login>/password`
  where the login uses a password, and `local_accounts` sets it on every host that admits the
  person. Where the site has homes, the person's is made by the converge of the homes' pool host
  and given by the file server's; a converge limited to other classes leaves it to
  `fundament play storage.make_homes`. The handover: `fundament secret get person/<login>/password --print` on the
  operator's terminal, the value to the person out of band (in person or by a channel the
  site trusts), then the scrollback cleared. There is no first-login change: the stored value is the password,
  and a `passwd` on a host is undone by the next converge. SSH takes no password, so a
  `login: password` person logs in at a console or desktop. A person with `login: key` or
  `none` has the password field locked on every host: every converge
  removes a password set by hand on a host for such a person, so a site that relies on one
  gives the person `key+password` or `password` first.
- **Operator, directory:** after a converge of the directory server (its gate generates
  `person/<login>/initial-password`), `fundament play identity.onboard -e person=<login>
  --check`, then without `--check`. The run creates the entry with the row's names, mail, uid pin
  and keys, the first password from the store (valid past the first login) and the profile's
  groups, entitlements included. On a site whose IdP has a `recovery_group` it opens the
  person's recovery window for the first passkey and prints the command that closes it. A
  second run brings names, mail and keys to the row and touches no password, uid or
  membership; the keys are the row's whole list, so `--check` names, by fingerprint, every key
  of an existing entry the row does not list, which the real run removes: align the row
  first. The run refuses, before it writes, a person with no enabled row, a restored copy, a
  disabled or preserved entry, an entry whose uid differs from the row's pin, and a profile
  group the directory does not hold. An entry left without its groups by a failed run takes
  them with `-e seed_groups=true`. Adding a member to a watched group raises the
  directory-access rules: expected for an onboarding.
  What stays by hand ([../identity.md#what-a-site-does-by-hand](../identity.md#what-a-site-does-by-hand)):
  handing over the first password (`fundament secret get person/<login>/initial-password
  --print` on the operator's terminal, out of band, scrollback cleared); closing the recovery
  window once the passkey is registered (`identity.recovery_window` with `window=close`); every
  membership after creation (`ipa group-add-member`, `ipa group-remove-member`; after a role
  change the old role's group stays, and `fundament person status` lists it in its row `groups`,
  [offboard-person.md](offboard-person.md#the-groups-row)); re-enabling a
  leaver, a uid change, a password reset; the certificate:
  `fundament play identity.issue_certificate -e host=<directory server> -e person=<login>`;
  off-site account and deliveries, which no product step runs on any backend; approval
  keys ([below](#approval-keys)).
- **Operator, hosted-ldap:** `fundament play identity.onboard -e person=<login> --check`, then
  without `--check`; the run names the initial password's ref to read with `get --print`
  ([../identity.md#people-on-a-hosted-directory](../identity.md#people-on-a-hosted-directory)).
- **The home** on a directory or hosted-ldap site: `identity.onboard` ends with
  `storage.make_homes`, which makes the missing home datasets, mounts them into the file server's
  container and gives each its person. Expect the person's home among the created datasets; a
  line `no account <login> on this host yet` means the server does not resolve them yet: run
  `fundament play storage.make_homes` again once `getent passwd <login>` on the server answers.
  Until then the home is root's and the person cannot write it
  ([../storage.md#homes](../storage.md#homes)).
- **VPN, every backend:** first the membership that stands for the segment (its `members`
  group, or a role that holds it). On a site with a `ca` service the person signs in at the
  signer, where `fundament ca client-config` names a `person` provisioner; where it names none
  the certificate comes with the enrolment ([Approval keys](#approval-keys)), or for a machine
  without one from a request in a file, `fundament person vpn-cert`
  ([../network.md#a-certificate-from-a-request-in-a-file](../network.md#a-certificate-from-a-request-in-a-file)).
  Without a `ca` service the operator signs the request
  the person sends: `fundament play network.vpn_client_cert -e person=<login> -e csr=<file>
  -e dest=<absolute path of the certificate to write>`. The directory's `issue_certificate` gives no VPN credential. Details:
  [../network.md#vpn-client-certificates](../network.md#vpn-client-certificates); a site's first
  VPN has [checks by hand](../network.md#the-first-vpn-of-a-site).
- **`identity.onboard` is the operator's** on either backend: it sets a first password from the
  store, so an agent session never runs it, `--check` included.

## Approval keys

On a site with an `approval-broker`, for a person whose agents may ask a service. The row above
comes first; the account backend makes no difference. A new machine and a lost one take the same
steps, which replace all four keys. The broker's binding states `client_release`, the release of
`pledge` the person installs: its `tag` is the one `pledge --version` names, its `url` the place
the file is published, which may carry another name
([../model/approvals.md#the-broker](../model/approvals.md#the-broker)). Every person's `pledge` is
at the tools' commit `06cd3b1` or later before `client_release` is first stated and before the
first service enters itself; an older one ends its connection at either
([../model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services](../model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services)).

| Who | Do | Expect |
|---|---|---|
| operator | `fundament person invite <login>` in a directory of their own | `<login>-<site>.pledge` there, and the code as the last line of the terminal |
| operator | send the file by mail; give the code by another way (in person, by phone), never in the same message; clear the scrollback | |
| person | installs `pledge` and runs `pledge setup <file>`, as their page of the user guide says | `<login>-<site>.enrolment` beside the file, which they send back |
| operator | `fundament person enrol <file>`; with the person present, `--in-person`, and compare the fingerprints it prints with the ones on their screen before the commit: four, and for [a Mac's backup](#a-macs-backup) a fifth | `persons.yml` holds the keys; `fundament check`'s lines; the code is deleted. A key that did not change keeps its `verified_on`, a changed one loses it, `--in-person` dates all four; where nothing changes the file is not written and the last line says so |
| operator | commit `persons.yml`; `fundament converge --site <site> --limit <broker host> --no-hubs` | the broker has the person's certificates; `pledge` connects at its next retry |
| operator | where the site has persons' VPN certificates: send `<login>-<site>.vpn`, which `enrol` wrote into its `--out` (the working directory), to the person by any channel; it holds no secret | the person's `pledge` takes it and makes the VPN profiles. A person no segment admits gets no file and the run said so |

- **On a site with a directory** the person is active at the broker only as the directory says:
  enabled (the site's own) or in one of the groups the broker's services name (hosted). The
  converge adds the name to what the sync asks for
  ([../model/approvals.md#on-a-site-with-a-directory](../model/approvals.md#on-a-site-with-a-directory)).
- **The code is lost, or its days are over:** `invite` again; file and code before are void.
- **A replaced machine:** `enrol` revokes the person's earlier VPN certificates after it signs
  the new one and says their serials; the old machine's profile stops connecting at the
  responder's next fetch of the revocation list, and its live tunnel ends at once. Where it says
  `not all revoked` the new certificate is valid and the exit is 1: run `fundament ca revoke
  --site <site> <serial>` for each serial it names. A person has one enrolled machine; a second
  one at the same time is not offered, and the next enrolment revokes the other's certificate.
  On a new site the first enrolment of each person ends with `no earlier VPN certificate was
  valid` and exit 0, although the signer is days old, and however many days lie between the
  key's making and its converge. Exit 1 with `does not reach back to the key's first
  hand-over` is a real finding: the journal was lost or cut, or the host rebuilt with the
  old key, so certificates it signed before are not seen (`fundament ca list` shows none of
  them either). A signer whose key was made before this release has no recorded hand-over and
  answers as before, with `no recorded hand-over`, until its journal reaches back the longest
  validity or the signer is minted anew
  ([repin.md](repin.md#a-signer-key-made-before-this-release)).
  [Hand check](#hand-check-a-replaced-machine-holds-no-valid-certificate), once.
- **The person sets up again with the same keys** (after a full expiry): `enrol` takes it, keeps
  the dates and, where nothing changed, writes nothing; the broker's converge is still what
  makes the new certificates.
- **File and code went out in one message:** `invite` again at once, before any `enrol`: whoever
  read it can send in keys of their own.
- **A fingerprint differs:** do not commit; `git -C SITE checkout -- persons.yml`, then `invite`
  again.
- **`enrol` refuses:** nothing has changed; the line says which rule. The checks in their order:
  [../model/approvals.md#a-persons-machine](../model/approvals.md#a-persons-machine).

### Hand check: a replaced machine holds no valid certificate

Shown only on a real online signer and a real responder. Once per site, with the first real
second enrolment of a person (a new Mac, or a re-made key), or with a throwaway person in a VPN
segment; keep the date, the product commit and the result in the site's decisions file. Valid for
that commit only. `<site>` is the site directory.

1. The person is enrolled and connected, their profile `A` from the first enrolment.
2. `fundament ca list --site <site> <login>`. See: one certificate `valid`, its serial `S1`.
3. `fundament person invite`, the new setup, `fundament person enrol` as in the table above. See:
   the line `revoked the earlier VPN certificates S1` and exit 0.
4. `fundament ca list --site <site> <login>`. See: `S1` `revoked`, the new serial `valid`, and each
   appliance's list holding `S1`.
5. The person's old connection ends; with the old profile `A` (the old machine, or the same Mac
   before the new profile is installed) the connection is refused once the responder has fetched
   its list, up to its refresh period (`ca list` names the next due fetch). See: the refusal.
6. The person installs the new `.vpn` and connects. See: the connection.

## A Mac's backup

On a site whose off-site provider states `person_backups`
([../model/storage.md#a-persons-mac-backup](../model/storage.md#a-persons-mac-backup)), for a
person whose Mac is backed up. The person's `pledge` is a release that reads the bundle's `backup`
member, or its setup refuses the whole file, and that sends `backup_key` in its enrolment request,
or `enrol` refuses the request. fundament cannot tell either of the pinned release:
`fundament check` lists it until you have checked it and acknowledged the line
([../model/findings.md#finding-mac-backup-release](../model/findings.md#finding-mac-backup-release)).
The repository's password is made on the Mac and is never in the model, the bundle or the store.
The bound key is made by `pledge` and its private half stays on the Mac; its public half comes to
the model in the enrolment request, never as a line sent or typed by hand.

| Who | Do | Expect |
|---|---|---|
| operator | at an `sftp-box` provider only: the person's sub-account at the provider ([below](#at-an-sftp-box-provider)), steps 1 and 2 | the name the provider gave it |
| operator | `persons.yml`: `mac_backup: {}` on the person's row, with `account: <the name the provider gave>` at an `sftp-box` provider; `fundament check`; commit | a `finding:` line, `mac_backup states no key`, until the key is in (at an `sftp-box` also `states no account`, until the account is in the row), and one that names the pinned `pledge` release |
| operator | before the invite: check that the pinned release reads `backup` and sends `backup_key`, as [the finding](../model/findings.md#finding-mac-backup-release) says; pin another where it does not, else acknowledge the line | `git merge-base` exits 0; the line is `acknowledged:` |
| operator | `fundament person invite <login>` as in [Approval keys](#approval-keys), for a person who is set up already too | the invite's closing lines say the bundle names the backup target |
| person | `pledge setup <file>`: it keeps the target and makes the bound key (their yes) | `<login>-<site>.enrolment`, which carries the key's public half; they send it back |
| operator | `fundament person enrol <file>` as in [Approval keys](#approval-keys); with `--in-person`, the fifth fingerprint, `mac_backup.key`, against what `pledge keys list` on the Mac shows for the backup program's bound key | the row's `mac_backup.key` is written, the finding for the person is gone; commit |
| person | in the backup app: it takes the target and the key from `pledge` and shows the repository password once; they keep it in their password manager | |
| operator | at the provider, by hand ([below](#the-account-at-the-provider)); at an `sftp-box` provider the key's line, step 3 ([below](#at-an-sftp-box-provider)) | the person's first backup logs in |

- **`invite` refuses with "the provider names its accounts itself":** the row has no `account`
  (an `sftp-box` provider). Make the sub-account at the provider first, then state its name in the
  row.
- **`invite` refuses with "a documentation or example name":** the provider's `host` in `site.yml`
  is a placeholder (`fundament check` lists it as well), and a bundle with it would make the
  person's `pledge` keep that target and bind the backup key to it. State the provider's host and
  its `person_backups.host_key`, then `invite` again. The invitation is refused whole, never
  written without its backup: a person set up without it would have to be set up again.
- **`enrol` says the request has no `backup_key`:** the person's `pledge` does not send it. Pin
  a release that does, have them install it, and `invite` them again.
- **`enrol` says `mac_backup.key` is another key and is not replaced:** a new Mac, another backup
  account or another host key of the provider makes a new bound key. Where one of these is why,
  take `key` out of the row (`mac_backup: {}`), run `enrol` with the same file again, and replace
  the line in the account at the provider. Where none is, do not: `invite` again.
- The other refusals, a row and a bundle that disagree:
  [../model/approvals.md#a-macs-backup-key](../model/approvals.md#a-macs-backup-key).

### The account at the provider

No converge reaches the provider: the controller's store holds no admin key for it
([../model/storage.md#a-persons-mac-backup](../model/storage.md#a-persons-mac-backup)). The
facts the step needs are the model's: the account (`mac_backup.account_of`, `account` with the
login), the repository's path, the quota (`fundament doc`'s user guide names the person's
`offsite` quota, `person_profile(site, login).quotas["offsite"]`) and the line in `key`. At the
provider, as the administrator, in this order:

1. The account named for the person, confined to its path, with the quota. Where the provider
   confines an account to a directory of its own, the account sees nothing outside its path.
2. The line of `key` as the only line of the account's authorized keys.
3. Check: a login with the bound key lists nothing outside the repository's path and no other
   person's account; the provider reports the quota the site states, and the quota probe shows
   the account among `offsite_account_*` within the hour.

What an administrator's login can do at a given provider is not something the product has
verified, so no script here: the steps are what the provider's own management offers. A provider
that offers no way to confine and bound an account cannot back up a Mac as the site states it.

#### At an sftp-box provider

The provider names the account, the row states it, and the box has no quota per account
([../model/storage.md#at-an-sftp-box](../model/storage.md#at-an-sftp-box)). As the box's owner,
in the provider's Console and over SFTP as the main account (a Hetzner Storage Box is the one this
was read for; where the provider's documentation does not state a thing, it says so in
[the ADR](../adr/a-persons-mac-backup-at-an-sftp-box-has-an-account-the-provider-named-in-the-persons-row.md)):

1. In the Console, add a sub-account with a directory of its own (`/home/<directory>`; the site
   names it). The Console shows the name it gave: that is `account` of the person's row.
2. Switch SSH on for it, as the Console offers it. The sub-account sees its own directory only.
3. After `person enrol`: over SFTP on the box's port as the main account, the line of `key` as the
   only line of `<the directory>/.ssh/authorized_keys`, in the OpenSSH format `key` is in.
4. Check: the first backup of the Mac arrives. Whether the box takes the bound key's type
   (ECDSA P-256) and the SFTP subsystem on its port is not stated by the provider, and is first
   shown by that login.

Once, for the site and not per person: the box's automatic snapshot plan is on and keeps the
history the site wants (the sentence "the history rests on the provider's snapshots" holds only
then), and the box's host key line is the one `person_backups.host_key` states
(`ssh-keyscan -p <port> <host>` on the Mac, compared with the fingerprints the provider
publishes). The box's use is the provider's view: no probe reads it.

## Concept page

[../model/people.md](../model/people.md) for persons and profiles,
[../model/groups.md](../model/groups.md) for groups and entitlements.

## Not needed

Accounts and command accounts, unless the task names them; the IdP internals.
