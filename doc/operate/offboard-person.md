# Offboard a person

*Task.*

A person leaves the site. What the site files say, what the product then does at which run, and
what stays by hand. The backend decides most of it; read it from the files as in
[add-person.md](add-person.md#the-backend-decides).

## Files

- `persons.yml`: the row stays, with `enabled: false` and `left: <date>` (one is set exactly when
  the other is; [../model/people.md#persons](../model/people.md#persons)). A disabled row keeps
  its login and uid; a returning person is enabled again with `left` cleared.
- Leaving for good: delete the row and add the uid and login to `retired_uids` in `people.yml`,
  so neither is handed out again ([../model/people.md#retired-ids](../model/people.md#retired-ids)).
  No product step checks that a deleted row was retired.
- `identity.yml`: nothing, unless the person was named in a grant or an account's
  `pubkeys_from_group` by a group only they held.
- `fundament check SITE`, `fundament flows --site SITE` (a VPN segment's `members` or a source
  group may have changed), commit.

## What the product does, per backend

| | `local` | `directory` | `hosted-ldap` |
|---|---|---|---|
| The account | each converged host's next converge: `local_accounts` locks the recorded user (account expired, key file removed), never deletes it | by hand: `ipa user-disable` or `ipa user-del` on the directory | `fundament play SITE identity.offboard -e person=<login> --check`, then without `--check`: suspends the user, removes every group membership, signs the user out |
| Logins on hosts | gone with the lock | the directory answers; the HBAC rules follow its memberships | the provider answers |
| Memberships | the row's `groups`, gone with the row's lock | by hand: `ipa group-remove-member` | removed by `identity.offboard` |
| Keys | the key file removed by `local_accounts` | no product step wrote them; remove them in the directory by hand | the provider's, with the suspended user |
| Root's break-glass key (a person with `root`) | removed from `/etc/ssh/admin_keys/root` by `admin_keys` at each host's next converge (root's file is exact) | same | same |
| Service sessions | none | none | `identity.offboard` ends the dashboards' sessions through their admin API and names the remote console, whose sessions are ended by hand |
| Certificates of the online signer (`ca` service) | `fundament ca revoke SITE <login>` | `fundament ca revoke SITE <login>` | revoked by `identity.offboard` |

Each converge needs the operator's run: `fundament converge SITE --check`, then without, or with
`--limit` on the classes whose access admitted the person.

## Slots, certificates, shares, VPN

- **Slots.** A disabled person derives no `generate` slot (`secret_slots`): `person/<login>/password`
  on a local site, `initial-password` and `bundle-salt` elsewhere, and the slots of the person's
  deliveries. `fundament secret SITE check` then lists them as orphans; the operator removes each
  with `fundament secret SITE rm <ref>`. The `certificate` slot (gate `mint`) stays until the row
  is deleted.
- **A directory certificate** (`identity.issue_certificate`): no product step revokes it; revoke
  it in the directory by hand. `identity.rotate_certificate` revokes and reissues, for a person
  who stays.
- **A VPN certificate from the controller** (`network.vpn_client_cert`, no `ca` service): no
  revocation; it stays valid until it expires ([../network.md#vpn-client-certificates](../network.md#vpn-client-certificates)).
  From the online signer: revoked as in the table; the appliance learns it with the CRL at its
  next converge.
- **VPN membership.** `vpn_identities` and the online signer's `login` provisioner admit enabled
  persons only: the person gets no new certificate.
- **Scratch.** The share server's next converge removes `<export>/<login>` of a disabled person
  ([../storage.md#nfs_scratch](../storage.md#nfs_scratch)).
- **Homes and other data.** Nothing removes a person's home or files.
- **Shared passwords.** `known_by` names the group that knows a `shared` account's password; no
  step marks or rotates it. Rotate each such password by hand ([rotate-secret.md](rotate-secret.md)).
- **Approval keys.** The approval system certifies enabled persons only (`approvals.approval_signers`).

## What the product does not do

- No `retire` event and no delivery runs: a chat or wiki account, a cloud key the person's profile
  delivered stays where it is (`identity.offboard` on a hosted directory aside).
- On a directory site: no disabling, no membership removal, no key removal, no certificate
  revocation in the directory.
- On a local site: no deletion of the user, its home or files; the lock is the end state.
- No revocation of a controller-issued VPN certificate.
- No removal of a person's store refs: `secret check` lists them.
- No rotation of a shared password the person knew.

## Who does what

- **Agent:** the row, `retired_uids`, the checks, the commit; the operator's list for the backend.
- **Operator:** the plays, the revocations, the converges, the directory steps, `secret rm`.

## Concept page

[../model/people.md](../model/people.md); per backend:
[../model/people.md#which-backend-a-site-has](../model/people.md#which-backend-a-site-has).
