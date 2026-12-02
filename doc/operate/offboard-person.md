# Offboard a person

*Task.*

A person leaves the site. What the site files say, what the product then does at which run, and
what stays by hand. The backend decides most of it; read it from the files as in
[add-person.md](add-person.md#the-backend-decides). On a directory site with an `idp` service begin
with [the directory and its IdP](#the-directory-and-its-idp-by-hand); everything else can wait.

## Files

- `persons.yml`: the row stays, with `enabled: false` and `left: <date>` (one is set exactly when
  the other is; [../model/people.md#persons](../model/people.md#persons)). A disabled row keeps
  its login and uid; a returning person is enabled again with `left` cleared.
- Leaving for good: delete the row and add the uid and login to `retired_uids` in `people.yml`,
  so neither is handed out again ([../model/people.md#retired-ids](../model/people.md#retired-ids)).
  No product step checks that a deleted row was retired, and on a local site the account such a
  person keeps on a host is locked only where `local_accounts` created it.
- `identity.yml`: nothing, unless the person was named in a grant or an account's
  `pubkeys_from_group` by a group only they held.
- `fundament check SITE`, `fundament flows --site SITE` (a VPN segment's `members` or a source
  group may have changed), commit.

## What a person still holds

`fundament person status SITE LOGIN [--json]`, from the controller, by the operator. It asks every
holder the site has, whatever the person's profile says (a profile says what a person should get,
not what they have), and writes nothing: no file of the site, nothing on a host (the play runs in
check mode and uses reads alone), nothing in the store. `LOGIN` is a row of `persons.yml`, a retired
login, or on a hosted site any login. An agent session is refused.

One row per holder: `holder`, `host`, `state`, `detail`, `do` (the step that ends it). The states:

| State | Means |
|---|---|
| `nothing` | asked, and it holds nothing |
| `held` | asked, and it holds what `detail` says |
| `lapses` | nobody can end it; `detail` says until when |
| `not asked` | not asked, and `detail` says why; `do` is the hand step |

A holder that was to be asked and gave no answer (the host was not reached, a read failed, a task
file stated nothing) is `not asked: no answer`, never `nothing`. Exit 0 only when every row is
`nothing`; a site with a hand step does not reach it. The IdP row also says whether its federation
filters locked users out of the realm.

Asked: the account and the key files of each converged host, the directory, the IdP, the online
signer (the serials the journal names, a revoked one is not told apart), the dashboards, the
scratch shares, the hosted directory, the store's slots and an open invitation. Named with their
hand step: the chat, the remote console, the seat manager, the approval broker, booking, file
shares, an appliance's root keys and identity list, a mesh, a gate's cookie, shared passwords, the
administrator's own access. A site's own type with `own_auth` adds one `leaver` line
([../model/catalogue.md#the-leaver-block](../model/catalogue.md#the-leaver-block)).

## What the product does, per backend

| | `local` | `directory` | `hosted-ldap` |
|---|---|---|---|
| The account | each converged host's next converge: `local_accounts` locks the account with the row's or the retired login and uid, whoever created it (account expired, key file removed, out of the role's groups), never deletes it; `--check` names each first. A host that fails with `not known to be locked: <login>` may hold [an open account](#an-account-not-known-to-be-locked). [One of the two does not match](#a-login-or-uid-that-does-not-match): the host fails | by hand: `ipa user-disable` on the directory, then at once [its IdP](#the-directory-and-its-idp-by-hand); `ipa user-del` only after that | `fundament play SITE identity.offboard -e person=<login> --check`, then without `--check`: suspends the user, removes every group membership, signs the user out ([what the play does](#the-play-on-a-hosted-directory)) |
| Logins on hosts | gone with the lock | the directory answers; the HBAC rules follow its memberships | the provider answers |
| Memberships | the model's go with the row; on a host the lock takes the account out of the role's groups, never out of its primary group ([which groups](../linux.md#who-left-is-locked)) | by hand: `ipa group-remove-member` | removed by `identity.offboard` |
| Keys | the key file removed by `local_accounts` | no product step wrote them; remove them in the directory by hand | the provider's, with the suspended user |
| Root's break-glass key (a person with `root`) | removed from `/etc/ssh/admin_keys/root` by `admin_keys` at each host's next converge (root's file is exact) | same | same |
| Passkeys and web logins | no `idp` is possible; with an `oidc-issuer` provider suspend and sign out at the provider by hand | no product step: [by hand](#the-directory-and-its-idp-by-hand) in the IdP; with an `oidc-issuer` provider suspend and sign out there by hand | `identity.offboard` suspends the user and signs it out at the provider |
| Service sessions | no product step: [by hand](#applications-with-a-session-of-their-own), and a service's own account is removed there | no product step: [by hand](#applications-with-a-session-of-their-own); no logout in the IdP or at an issuer ends them | `identity.offboard` ends the dashboards' sessions through their admin API and names every other `sso` service but the signer, whose sessions are ended by hand. A dashboards user who signed in through the provider is not disabled there: the play says `sessions ended, the account is the IdP's` |
| Booked nodes (an estate's `booking` service) | the account table loses the person at the booking host's next converge | the service reads the group and the account's lock itself: after `ipa user-disable` or `ipa group-remove-member` the next push carries the person no more, once SSSD on the booking host has it ([within 15 minutes](../cloud.md#the-account-table-of-a-directory-site)). A node that runs keeps the account until `fundament-booking job update`, which its owner or root on the booking host starts | booking is not supported |
| Certificates of the online signer (`ca` service) | `fundament ca revoke SITE <login>` | `fundament ca revoke SITE <login>` | revoked by `identity.offboard` |

Each converge needs the operator's run: `fundament converge SITE --check`, then without, or with
`--limit` on the classes whose access admitted the person. On a local site run it without `--limit`:
an account may be on a host whose access never admitted the person, and only a converge of that
host locks it.

### The play on a hosted directory

`identity.offboard` takes access away in this order: the account at the provider (suspend, the
memberships, sign-out), then the person's certificates at the online signer, then the dashboards'
sessions; last it names the services whose sessions end by hand. A holder that fails or is not
reached does not stop the next. The run then ends as failed, and its last task lists each holder
not done (`not done:`, one line each, with the host and the answer); repeat the run once that
holder is back, or do its step by hand: `fundament ca revoke SITE <login>` for the certificates,
the `dashboards` row [below](#applications-with-a-session-of-their-own) for the sessions. A
repeated run changes nothing that is already done.

Grafana refuses to disable a user who signed in through the provider. Such a user has no password
of its own and cannot sign in again once the provider's account is suspended, so the play reports
`sessions ended, the account is the IdP's` for it and goes on; it does not fail the run.

### A login or uid that does not match

For a local site, where a host fails at "Refuse a model id or name the host holds otherwise" with
`account <name> has uid <n>, the leaver <login> uid <uid>`. The role changed no account there, and
every run ends for that host at this point until it is settled. On the host, `getent passwd <name>`
and whose files lie in the home say who it is:

- **The leaver's own account, its login or uid written wrong in the row:** correct the row (or the
  `retired_uids` entry) to what the host holds and converge again; it is locked.
- **The leaver's own account, made under another uid or name on this host:** lock it by hand
  (`usermod -e 1 <name>`, remove `/etc/ssh/admin_keys/<name>`), then give it a login and a uid no row
  and no retired entry holds, or delete it.
- **Somebody else's account:** give it another login or uid on the host, one no row and no retired
  entry holds. Never delete the retired entry to get past this: nothing would lock the leaver's
  account where it is still open, and its login and uid could be handed out again.

### An account not known to be locked

For a local site, where a host fails at "Fail where an account to lock is not known to be locked",
with the reason behind the login. Repair it on the host, then converge it again:

- **`no shadow line`, `the expiry is not set`:** the lock did not take and the account is open. `pwck -r`
  shows what is wrong with the files; `pwconv` makes a missing line.
- **`cannot be read`:** whether it is locked nobody knows. `/etc/shadow` is missing or unreadable, or
  the host has no `cut`.

## The directory and its IdP, by hand

For a directory site with an `idp` service. A passkey is stored and checked in the IdP and never asks
the directory, so `ipa user-disable` alone leaves every web login open, and a session outlives it.
No product step closes them: `identity.offboard` is the hosted directory's, and
`identity.recovery_window` with `window=close` ends sessions but deletes no passkey. Do all of this in
one sitting, before memberships, keys, certificates, the site files and any converge.

Not promised: the realm's import gives the federation the filter `(!(nsAccountLock=TRUE))`, but no
converge pushes it, so a realm not made by that import may lack it. Whether it stops a passkey login
was never tried on a real IdP: do every step on every realm. The commands follow the engine's admin
CLI and API; they too were not run on a real IdP.

On the operator's terminal, the two passwords for the prompts below (then clear the scrollback):

```
fundament secret SITE get service/<identity service>/admin-password --print
fundament secret SITE get service/<idp service>/admin-password --print
```

Two shells, both open before the first step: `fundament ssh SITE <directory host>`, and
`fundament ssh SITE <IdP host>` with `PATH=$PATH:/opt/keycloak/bin`. `<realm>` is the `idp` service's
`params.realm`.

| Shell | Do | See |
|---|---|---|
| IdP | `kcadm.sh config credentials --server http://localhost:8080 --realm master --user admin` | the password prompt, then no error |
| IdP | before the directory changes: `kcadm.sh get users -r <realm> -q username=<login> -q exact=true --fields id,username,enabled` | one user; its `id` is `<id>` below |
| directory | `kinit admin`; `ipa user-disable <login>`; with a `recovery_group` `ipa group-remove-member <recovery group> --users=<login>`; `kdestroy` | `Disabled user account` or already disabled; members removed 1, or 0 for no member |
| IdP | at once: `kcadm.sh create clear-user-cache -r <realm> -s realm=<realm>` | no error; later reads ask the directory |
| IdP | the local user: `kcadm.sh update users/<id> -r <realm> -s enabled=false` | no error. A refusal (the federation is read-only): go on, the next steps carry the revocation |
| IdP | the passkeys: `kcadm.sh get users/<id>/credentials -r <realm> --fields id,type`, then for each of type `webauthn-passwordless` or `webauthn` `kcadm.sh delete users/<id>/credentials/<credential id> -r <realm>` | each delete without an error |
| IdP | the sessions: `kcadm.sh create users/<id>/logout -r <realm> -s realm=<realm> -s user=<id>` | no error |
| IdP | offline grants, which a logout leaves: `kcadm.sh get users/<id>/consents -r <realm> --fields clientId`, then for each `kcadm.sh delete users/<id>/consents/<clientId> -r <realm>` | `[ ]`, or each delete without an error |
| IdP | the re-read: `kcadm.sh get users/<id> -r <realm> --fields enabled`, and the same `get` on `users/<id>/credentials`, `/sessions` and `/consents` (without `--fields`) | `enabled` false; no credential of a `webauthn` type; `[ ]`; `[ ]` |
| IdP | last: `rm ~/.keycloak/kcadm.config` | the admin's tokens are off the host |

- **The re-read shows a passkey, a session or a grant:** the person still gets in. Repeat that step
  and the re-read; the offboarding is not done before.
- **`enabled` stays true:** switch the user off in the admin console, the `idp` service's publication
  with `listen`. Until then a passkey registered later logs in again.
- **`User not found`, or no user in the first read:** that is no re-read. The import also sets
  `removeInvalidUsersEnabled`, with which the engine, by its source, deletes a user the filter hides,
  passkeys included. Disable in the directory, clear the cache, then ask the engine's database in the
  IdP shell. `(0 rows)`: no local user and no passkey is left; go on with the last row. A row with a
  `webauthn` type: not done, repeat from the cache step.

  ```
  runuser -u postgres -- psql keycloak -c "select u.id, u.enabled, c.type from user_entity u left join credential c on c.user_id = u.id where u.username = '<login>'"
  ```

## Applications with a session of their own

Once the IdP (or the external issuer) is done no new login starts, but an application's own session
runs on: no type of the product takes a logout from the IdP (`backchannel_logout: false`). By what
`services.yml` holds; `<mail>` is the directory's `mail`. Not run on a real system either: the
`dashboards` commands follow Grafana's API and source at 12.2.0 (the product pins no version of it),
the `zulip` ones the server's source at 12.1 (the product's `zulip_version`), and the other rows the
product's own roles and slots.

| Type | Do | See |
|---|---|---|
| `dashboards` | on its host, the password `service/<service>/admin-password` at each prompt: `curl -u admin 'http://127.0.0.1:3000/api/users/lookup?loginOrEmail=<mail>'`, else with `<login>`; `curl -u admin -X POST http://127.0.0.1:3000/api/admin/users/<its id>/logout`; `curl -u admin http://127.0.0.1:3000/api/admin/users/<its id>/auth-tokens` | a user with its `id` (not found by both: never signed in); `User logged out`; `[]` |
| `zulip` | on its host: `su zulip -c "/home/zulip/deployments/current/manage.py deactivate_user -f -r '<organisation>' <mail>"` (empty for the organisation at the server's own name), then once more without `-f` | `user deactivated`; the dry run lists no active session |
| `remote-console` | delete the user in its web interface; it has no session API | the user is gone |
| `seat-manager` | nothing for one person; a new `service/<service>/secret-key` ends everyone's session ([rotate-secret.md](rotate-secret.md#by-gate)) | everyone signs in again |
| a gate (`auth: oidc`) | its cookie ends by itself after `docs_portal_cookie_expire` (8h by default); sooner with a new `service/<service>/cookie-secret`, everyone's | everyone signs in again |
| a guest portal with `sso`, a relying party, a site's own type | the session is the appliance's, the party's or the application's: end it there | no session of the person |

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
- **An open invitation** (`person/<login>/setup-code`,
  [../model/approvals.md#a-persons-machine](../model/approvals.md#a-persons-machine)): it ends by
  its `expires`, and `fundament person enrol` refuses a disabled person before that.

## What the product does not do

- No `retire` event and no delivery runs: a chat or wiki account, a cloud key the person's profile
  delivered stays where it is (`identity.offboard` on a hosted directory aside).
- On a directory site: no disabling, no membership removal, no key removal, no certificate
  revocation in the directory; in its IdP no passkey removal, no end of a session, no disabling of
  the local user.
- On a directory or local site: no end of an application's own session, and nothing at an external
  issuer.
- On a local site: no deletion of the user, its home or files; the lock is the end state.
- No revocation of a controller-issued VPN certificate.
- No removal of a person's store refs: `secret check` lists them.
- No rotation of a shared password the person knew.

## Who does what

- **Agent:** the operator's list for the backend, the IdP's steps first; the row, `retired_uids`, the
  checks, the commit.
- **Operator:** the directory's and the IdP's steps, the applications' sessions, the plays, the
  revocations, the converges, `secret rm`.

## Concept page

[../model/people.md](../model/people.md); per backend:
[../model/people.md#which-backend-a-site-has](../model/people.md#which-backend-a-site-has).
