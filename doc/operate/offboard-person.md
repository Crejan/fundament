# Offboard a person

*Task.*

A person leaves the site. What the site files say, what `fundament person offboard` then ends at
which holder, and what stays by hand. The backend decides most of it; read it from the files as in
[add-person.md](add-person.md#the-backend-decides).

## Files

- `persons.yml`: the row stays, with `enabled: false` and `left: <date>` (one is set exactly when
  the other is; [../model/people.md#persons](../model/people.md#persons)). A disabled row keeps
  its login and uid; a returning person is enabled again with `left` cleared (and, where they
  were blocked, unblocked at the [approval broker](#the-approval-broker); on a hosted directory
  the suspended user is unsuspended in the provider's admin console, since `identity.onboard`
  refuses a suspended user; on the site's own directory `ipa user-enable`). Commit it before
  anything else: the command refuses a person whose row is enabled, so no converge can undo it.
- Leaving for good: delete the row and add the uid and login to `retired_uids` in `people.yml`,
  so neither is handed out again ([../model/people.md#retired-ids](../model/people.md#retired-ids)).
  The command takes a retired login too, and on a hosted site, where rows are optional, a login
  without a row: the provider knows the person by an address that derives from their names, which
  went with the row, so the report says the hosted directory (and each service that identifies
  a person by mail) is by hand. End those first, then delete the row, or keep it. On a local site the account such a person keeps on a host is locked by the
  converge under the retired login and uid, whoever created it.
- `identity.yml`: nothing, unless the person was named in a grant or an account's
  `pubkeys_from_group` by a group only they held.
- `fundament check`, `fundament flows` (a VPN segment's `members` or a source
  group may have changed), commit.

## The command

```
fundament person offboard LOGIN [--check] [--json]
```

From the controller, by the operator; an agent session is refused before the site loads. It runs
the play `identity.offboard`, which ends what a person holds at each holder below, in this order,
and then asks every holder again as [status](#what-a-person-still-holds) does. The exit code is
status's: 0 only when every row is `nothing`; 1 otherwise, so a site with a hand step or a lapse
does not reach 0; 2, 3 and 4 as in [../converge/index.md](../converge/index.md).

- A holder that fails never stops the next. The run names it (`not ended:` on stderr) and exits
  1. Nothing done is undone. The same command again finishes a half offboarding, since each holder
  acts on what it finds, and a holder that has nothing to end changes nothing.
- `--check` is status, plus a line naming the holders it would end. It ends nothing.
- Access only, never data: passkeys, sessions, certificates, memberships and keys go; homes,
  files and mail stay.

| Order | Holder | What the run does | Read again |
|---|---|---|---|
| 1 | approval broker | blocks the person, `page block LOGIN` on the broker's host ([below](#the-approval-broker)) | `page status` there: the line `blocked persons:` |
| 2 | hosted directory | removes every group membership and the SSH keys, then suspends the user, then signs it out; a person the provider does not know is no failure; the suspended account keeps the person's address, so it is not free for another person; the user is found by that address, else by `<login>@<base domain>`, and a person whose row is gone cannot be named, so that holder is by hand; the run refuses, before any write, the person whose account is the one the play acts as (`admin_email`: [../identity.md](../identity.md)) | the provider: active, memberships, keys |
| 2 | directory | disables the entry, prints the groups it is in and takes it out of the recovery group first, then of every other group of its own except the directory's `ipausers`; a preserved entry is not disabled again but is ended otherwise and says so; clears its SSH keys | the entry over ldapi |
| 3 | directory certificate | on one directory server, revokes the person's certificates at the directory's CA that it does not say are revoked (found as `identity.rotate_certificate` finds them, reason 0, the tool's default; a CA that cannot say stops the holder) | the CA, with the admin's ticket; a CA that cannot answer for a serial is `not asked`, and so is, [for now](#the-directory-ca-and-a-deleted-or-preserved-entry), a person without a live entry |
| 4 | IdP | clears the user cache, disables the local user, deletes its passkeys, ends its sessions, deletes its grants; fails the holder while one is left | the admin API, and the engine's database where the API lists no user |
| 5 | online signer | revokes every certificate still valid issued to the person | the signer's journal and its revocation list; a signer whose journal shows less than its key ever signed (lost, cut, or a host rebuilt with the old key), or whose list cannot be read, is `not asked`; a new signer with a journal from its key's first hand-over to the host is asked |
| 6 | appliance | where the appliance's IPsec is the product's: imports the signer's revocation list and ends the person's live tunnels, one by one, on the box (`VPN tunnels`) | the box's own list of sessions |
| 7 | dashboards | ends the sessions through the admin API, disables the user ([below](#applications-with-a-session-of-their-own)) | the admin API |

Not ended by the command, and named by status with their step: on a local site the account and the
key files of each host, which the next converge of that host locks and removes (`fundament converge
--limit <host>`; without `--limit` where the person's access did not admit every host), the
shared logins' keys of a directory site (converge the directory's host once the entry is
disabled), the scratch directories, and the holders of [the lists below](#what-a-person-still-holds)
that name a hand step. On a local site the command locks no account on a host: the converge is
the act, and the rows stay `held` until it ran. Nor does it converge the broker's host
([below](#the-approval-broker)).

**Not reached at all:** root on a host that runs without the directory client. Its keys are
placed by hand, the product keeps no list of them, and neither `offboard` nor `status` asks
such a host. The site's administrator removes the person's key there by hand
([host-without-directory-client.md](host-without-directory-client.md#roots-keys)); status
names each such host, holder `root keys placed by hand`, `not asked`, for every person.

### The approval broker

The run blocks the person on the broker's host: `page block LOGIN` against the running broker,
as root. The broker refuses their waiting requests at once, passes nothing more on under a
delegation of theirs and tells their machine. Two answers end the holder, a stored block and a
person the broker does not know; anything else is `not ended:` with the broker's words:

| `page block` exit | Means | Do |
|---|---|---|
| 0, `blocked and stored: LOGIN` | blocked; the same for a person blocked before | converge the broker's host |
| 4, `blocked, NOT stored: <why>` | in force in the broker's memory alone: a restart drops it | repair what keeps it from writing its register (`page status` names it), run the command again; no restart and no converge of the host before |
| 3, `no broker answers` | the broker is down, or does not admit the account | start `page.service`, run the command again |
| 1, `block refused: unknown-person` | ended, nothing to block: the broker knows a person only while its site file lists them or they hold a registered delegation. The row is `nothing` and says so | nothing |
| 2 | usage, or `/etc/page.json` cannot be read | on the host, `sudo page status` says why; repair that, run the command again |

- **One transaction.** The offboarding runs to its end. A holder that fails is fixed by the
  admin at once, whichever service it is, otherwise nobody can be sure the person is blocked.
- **What keeps a leaver from approving** is that the broker learns of the deactivation, through
  the converge of its host on a local site and through the sync on a site with a directory, which
  reads a disabled entry (the site's own directory) or lost memberships (a hosted one) within
  300 s ([../model/approvals.md#on-a-site-with-a-directory](../model/approvals.md#on-a-site-with-a-directory)),
  and accepts no approval from a person who is not active. `page block` in the offboarding makes
  it immediate, at any position in the run, and is what stops someone while the directory does
  not answer the sync: the broker keeps the last answer until it is older than
  `directory_max_age_seconds`.
- **Converge the broker's host** (`fundament converge --limit <host> --no-hubs`): the person
  leaves its site file and their certificates are removed. A block stays in the broker's
  register.
- **Not reached by a block:** a clearance the broker delivered before it. A service accepts a
  clearance for 60 seconds, and the broker cannot call it back.
- **Status** reads the line `blocked persons:` of `page status` on the same host. A person listed
  there is `nothing`, unless the broker is degraded (it cannot write its register): then `held`.
  For a person it does not list, no verb of `page` says without writing whether the broker knows
  them, so status reads `/etc/page/site.json` and the delegations in
  `/var/lib/page/register.json`: in one of them, `held`, `not blocked`; in neither, `nothing`,
  with the note that the broker does not know the person. Where the site file was written after
  `page.service` started (a converge whose `page check` failed), the row is `not asked`, and the
  offboarding says `not ended:`: on the host, run `sudo page check`, repair what it names, then
  restart `page.service` (not while its register cannot be written).
- **Undo**, for a person who returns and was blocked: `page unblock LOGIN` on the broker's host.

The block and the read of `page status` have met a broker built from the tools' source on one
machine with throwaway keys, never a broker's host with a site, `sudo` or an administrators'
group. The reads of the two files and of the unit's start have met no running broker
([hand check](#hand-check-a-real-approval-broker)).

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

## What a person still holds

`fundament person status LOGIN [--json]`, from the controller, by the operator. It asks every
holder the site has, whatever the person's profile says (a profile says what a person should get,
not what they have), and writes nothing: no file of the site, nothing in the store, and on a host
nothing but the ticket below (the play runs in check mode and uses reads alone). The read of the
directory's CA takes an admin ticket: no state of the site or of a holder changes; a ticket file
exists on the directory's host for the length of the read. `LOGIN` is a row of `persons.yml`, a
retired login, or on a hosted site any login. An agent session is refused.

One row per holder: `holder`, `host`, `state`, `detail`, `do` (the step that ends it). The states:

| State | Means |
|---|---|
| `nothing` | asked, and it holds nothing |
| `held` | asked, and it holds what `detail` says |
| `lapses` | nobody can end it; `detail` says until when |
| `not asked` | not asked, and `detail` says why; `do` is the hand step |

A holder that was to be asked and gave no answer (the host was not reached, a read failed, a task
file stated nothing, a signer's journal that does not reach back, a revocation list that cannot be
read, a CA that cannot answer for a serial) is `not asked`, never `nothing`.
The IdP row also says whether its federation filters locked users out of the realm.

Asked: the account and the key files of each converged host, the approval broker, the directory,
the directory's CA (the person's certificates it does not say are revoked), the IdP, the online
signer (the serials its journal names as still valid and its revocation list does not name), the
appliance's live tunnels, the dashboards, the scratch shares, the hosted directory, the store's slots and an open invitation.
Named with their hand step: the chat, the remote console, a hypervisor's web interface, the seat manager, `place`, booking, file
shares, an appliance's root keys and hand-made IPsec, the root keys of a host without the directory
client, a mesh, a gate's cookie, shared passwords, the
administrator's own access.
Rows in state `lapses` name what nobody can end: the logins a machine caches while offline, a Kerberos
ticket until its end, a certificate the controller signed for the VPN, and a gate's session cookie.
A site's own type with `own_auth` adds one `leaver` line
([../model/catalogue.md#the-leaver-block](../model/catalogue.md#the-leaver-block)).

### The groups row

On a site with its own directory or a hosted one, status ends the holders' rows with one row
`groups`: the memberships the person holds beyond those their profile gives, read from the
answers of the directory or the provider, no read of its own. It is the row to look at after a
role change: the onboarding adds the new profile's groups and never removes the old role's, so
the old one shows here as `held`, named by its group. `nothing` says `only the groups of the
profile <name>`. Where the directory or the provider could not be read the row is `not asked`
and names the holder and the cause, never `nothing`; like every row it counts for the exit code.
A site with local accounts has no such row: its groups are the `groups` of the person's row.

Status removes nothing, and neither does the onboarding. Whether a membership beyond the profile
stays is the administrator's: on a directory `ipa group-remove-member GROUP --users LOGIN` as an
admin, on a hosted directory the member list of the group in the provider's console. The
recovery group of an IdP shows here too while its window is open.

## Booked nodes

A running node keeps a removed or disabled person until `fundament-booking job update`, which only
the booking's owner or root starts; nothing pushes to running nodes by itself
([../cloud.md#the-account-table-of-a-directory-site](../cloud.md#the-account-table-of-a-directory-site)).
The booking row stays a hand step.

## Applications with a session of their own

Once the IdP (or the external issuer) is done no new login starts, but an application's own session
runs on: no type of the product takes a logout from the IdP (`backchannel_logout: false`). The
dashboards are ended by the command. Grafana refuses to disable a user who signed in through the
provider; such a user has no password of its own and cannot sign in again once the provider's
account is suspended, so the run records `sessions ended, the account is the IdP's` and goes on.
The other rows are by hand, by what `services.yml` holds; `<mail>` is the directory's `mail`.
Not run on a real system: the `zulip` command follows the server's source at 12.1 (the product's
`zulip_version`). It deactivates the person's bots with them: the bots a converge made belong to
the organisation's first owner, so give them another owner before that person is deactivated.

| Type | Do | See |
|---|---|---|
| `zulip` | on its host: `su zulip -c "/home/zulip/deployments/current/manage.py deactivate_user -f -r '<organisation>' <mail>"` (empty for the organisation at the server's own name), then once more without `-f` | `user deactivated`; the dry run lists no active session |
| `remote-console` | delete the user in its web interface; it has no session API | the user is gone |
| `place` | on its host, as root: release the person's reservations in `place`; `place token list`, then `place token revoke` for each of theirs: a token acts for days with the groups last seen | the list shows none of theirs |
| `seat-manager` | nothing for one person; a new `service/<service>/secret-key` ends everyone's session ([rotate-secret.md](rotate-secret.md#services-and-alerts)) | everyone signs in again |
| a gate (`auth: oidc`) | its cookie ends by itself after `docs_portal_cookie_expire` (8h by default); sooner with a new `service/<service>/cookie-secret`, everyone's | everyone signs in again |
| a guest portal with `sso`, a relying party, a site's own type | the session is the appliance's, the party's or the application's: end it there | no session of the person |

## Slots, certificates, shares, VPN

- **Slots.** A disabled person derives no `generate` slot (`secret_slots`): `person/<login>/password`
  on a local site, `initial-password` and `bundle-salt` elsewhere, and the slots of the person's
  deliveries. `fundament secret check` then lists them as orphans; the operator removes each
  with `fundament secret rm <ref>`. The `certificate` slot (gate `mint`) stays until the row
  is deleted.
- **A VPN certificate from the controller** (`network.vpn_client_cert`, no `ca` service): no
  revocation; it stays valid until it expires ([../network.md#vpn-client-certificates](../network.md#vpn-client-certificates)).
  From the online signer: revoked by the command, which then takes the list to the appliance
  and ends the person's tunnels. An appliance that keeps its own IPsec is a hand step.
  A machine that was replaced earlier holds no valid certificate: the enrolment of the new one
  revoked the old ([add-person.md](add-person.md#approval-keys)); a person whose enrolment
  could not revoke is listed by the row `online signer` as `held`.
- **VPN membership.** `vpn_identities` and the online signer's `login` provisioner admit enabled
  persons only: the person gets no new certificate.
- **Scratch.** The share server's next converge removes `<export>/<login>` of a disabled person
  ([../storage.md#nfs_scratch](../storage.md#nfs_scratch)).
- **Homes and other data.** Nothing removes a person's home or files. A leaver's home dataset,
  `<homes parent>/<login>`, stays as it is: no converge changes it, and in a container its mount
  is then named as not in the model and left. Once the site's retention allows, by hand and only
  then: on the file server's node, with the server's container stopped,
  `pct set <vmid> -delete mp<n>` for the mount the converge names; then, on the pool's host,
  `zfs destroy -r <homes parent>/<login>`, which also destroys its snapshots there. Copies in
  backups and replicas age out by their own retention.
- **A Mac's backup account.** Where the person's Mac was backed up
  ([add-person.md#a-macs-backup](add-person.md#a-macs-backup)) the report has a holder `off-site
  account <provider>`, not asked: the product does not reach the provider. At the provider, first
  remove the person's bound key (`mac_backup.key` of their row, shown in the holder's line) from
  the authorized keys of the account `account` names for the login: the Mac then logs in no more
  and can delete nothing. The account and its repository close with the person's data once the
  retention allows; the provider's snapshots of the account hold the history until the provider's
  own `snapshot_ttl` has run. The line is there for a retired login too, since the account is a
  function of the login. At an `sftp-box` provider the account is the one the person's row states:
  as the main account remove the key's line from the `.ssh/authorized_keys` of the sub-account's
  directory, then set that directory read-only in the provider's Console, so that a copy of the
  key deletes nothing; the history is the box's snapshots. A person whose row is gone has no
  account stated: the line says so, and the name is in the history of `persons.yml`.
- **Shared passwords.** `known_by` names the group that knows a `shared` account's password; no
  step marks or rotates it. Rotate each such password by hand ([rotate-secret.md](rotate-secret.md)).
- **Approval keys.** The approval system certifies enabled persons only (`approvals.approval_signers`).
- **An open invitation** (`person/<login>/setup-code`,
  [../model/approvals.md#a-persons-machine](../model/approvals.md#a-persons-machine)): it ends by
  its `expires`, and `fundament person enrol` refuses a disabled person before that.

## What the product does not do

- No removal of a root key placed by hand on a host without the directory client, and no list of
  who holds one ([host-without-directory-client.md](host-without-directory-client.md)).
- No `retire` event and no delivery runs: a chat or wiki account, a cloud key the person's profile
  delivered stays where it is.
- No end of an application's own session but the dashboards', and nothing at an external issuer.
- On a local site: no deletion of the user, its home or files; the lock is the end state.
- No revocation of a controller-issued VPN certificate.
- No removal of a person's store refs: `secret check` lists them.
- No rotation of a shared password the person knew.

## Hand check: a real directory and IdP

Nothing of the offboarding was run against a real directory or IdP before the first site did; the
property that a disabled person gets in nowhere is shown only here. Do it once per site with a
throwaway person (a row with a passkey registered in the IdP, a membership in one group beside the
directory's own, and one SSH key), then keep the date, the product commit and the result in the
site's decisions file. Valid for that commit only.

1. On the controller, in the site directory: `fundament person status <throwaway>`. See: the directory row `held`
   with the groups and the key, the IdP row `held` with `passkeys: 1` (and the line that the
   federation filters locked users out, or the line that it does not), and the person's passkey
   login works in a browser.
2. Mark the row disabled in `persons.yml` (`enabled: false`, `left: <today>`), `fundament check`,
   commit.
3. `fundament person offboard <throwaway>`. See: on stderr the groups the entry leaves before it
   leaves them; no `not ended:` line; the last report rows for the directory and the IdP are
   `nothing`. The exit code is 1 for the holders that stay by hand: that is right.
4. On the IdP's host, `psql keycloak` as the database user: `select u.username, u.enabled, c.type
   from user_entity u left join credential c on c.user_id = u.id where u.username = '<throwaway>'`.
   See: no row, or no `webauthn` type in it.
5. In a browser with no session: the passkey login of the throwaway person. See: refused, at once
   if the cache was cleared. Then repeat it with a session opened before step 3: the session is
   over.
6. Wait the cache's lifespan (`keycloak_federation_cache_lifespan`), try the passkey login again.
   See: still refused. This is the part the filter and the cache decide: if the person gets in after
   a cached user's lifespan, the federation's filter is not live: `fundament person status` says
   so, and a converge of the IdP's host pushes it.
7. `fundament person offboard <throwaway>` once more. See: nothing changes and no `not
   ended:` line.

## Hand check: a real approval broker

That a leaver is blocked is shown only on a broker. Do it once per site with a throwaway person
who is enrolled (a row with `approval_keys`, the broker's host converged), then keep the date, the
product commit and the result in the site's decisions file. Valid for that commit only.

1. On the broker's host: `sudo page status`. See: `blocked persons:` does not name the throwaway.
2. On the controller, in the site directory: mark the row disabled (`enabled: false`, `left: <today>`), `fundament check`, commit. Converge nothing.
3. `fundament person offboard <throwaway>`. See: no `not ended:` line for the broker, and its
   row `nothing` with `blocked`.
4. On the broker's host: `sudo page status`. See: `blocked persons:` names the throwaway.
5. `fundament converge --limit <broker host> --no-hubs`, then `fundament person status
   <throwaway>`. See: the broker's row is still `nothing`.
6. `fundament person offboard <throwaway>` once more. See: the task `Block the person at the
   broker` reports no change.
7. On the broker's host: `sudo page unblock <throwaway>`. See: `unblocked and stored: <throwaway>`.
8. `fundament person offboard <throwaway>` once more. See: no `not ended:` line for the broker,
   and its row `nothing` with `the broker does not know the person: nothing to block` (step 5 took
   the person out of the site file; one who registered a delegation is still known, is blocked
   again and reads `blocked`: then run step 7 again).

## Hand check: a revoked certificate is not held

That both certificate rows end at `nothing` is shown only on a real directory CA and a real online
signer. Do it once per site with a throwaway person, enabled, in a group the directory's
certificate profile admits and, where the site's online signer has a sign-in, in the `members`
of a VPN segment; keep the date, the product commit and the result in the site's decisions file.
Valid for that commit only. `<site>` is the site directory. A signer whose key was made before
the slot carried `made`, and whose journal does not yet reach back as far as its longest
validity, reads `not asked` in steps 4 and 5, as designed; a signer made since is asked from the
moment its key first lay on the host.

1. On the controller: `fundament converge --site <site> --limit <signer's host>` (the host kit
   carries the revoke program). See: no failed task.
2. On the controller: `fundament play --site <site> identity.issue_certificate -e host=<directory
   host> -e person=<throwaway>`. See: no failed task.
3. Where `fundament ca client-config` names a `person` provisioner: on a device with the `step` CLI, `fundament ca client-config
   --site <site>` on the controller names `ca_url` and `root_fingerprint`; then on the device
   `step ca bootstrap --ca-url <ca_url> --fingerprint <root_fingerprint>` and `step ca certificate
   <throwaway's mail> throwaway.crt throwaway.key --provisioner login`, signing in as the
   throwaway. See: both files written.
4. On the controller: `fundament person status --site <site> <throwaway>`. See: the row `directory
   certificate` `held` with a serial, and the signer's row `held` with the serial of step 3.
5. In the site directory: set the row to `enabled: false`, `left: <today>`, `fundament check
   --site <site>`, commit. Then `fundament person offboard --site <site> <throwaway>`. See: no
   `not ended:` line for either, and both rows `nothing`.
6. On the directory host: `sudo find /tmp -name 'leaver-ccache-*'`. See: no output.
7. On the signer's host: `sudo systemctl stop step-ca`, then on the controller `fundament person
   status --site <site> <throwaway>`. See: the signer's row `not asked` with `no CRL from`. Then
   `sudo systemctl start step-ca` on the signer's host.

### The directory CA and a deleted or preserved entry

What `ipa cert-find` and `ipa cert-show` print for a deleted or preserved entry has not been seen
on a real directory, and a wrong `nothing` would let an offboarding pass over a valid certificate.
So until the steps below are recorded, the row `directory certificate` is `not asked` for such a
person, whatever the two tools answer. The line tells them by one read on the server the CA is
asked on: an entry of the login in the directory's users' container, over ldapi. A disabled entry
stands there, and nothing changes for it. A deleted and a preserved entry do not, and neither does
a login the directory never had: deleted and never there cannot be told apart, so both are
`not asked`. What the commands exit with for such a person:

- `fundament person status`: 1.
- `fundament person offboard`: 1. It still revokes the certificates `cert-find` names, and says
  `not ended:` for the directory certificate. With `--check` it revokes nothing, names the row
  among those it would end and exits 1.
- A run that is refused or cannot start exits 2, 3 or 4 as ever.

Recording the steps does not lift the rule by itself: that is a change of the product, made on
what steps 3 and 5 showed.

Do it once, on a real directory, with a second throwaway person like the first, whose entry is
live. `<login>` is theirs.

1. On the controller: `fundament play --site <site> identity.issue_certificate -e host=<directory
   host> -e person=<login>`. See: no failed task.
2. On the directory host: `kinit admin`, then `ipa cert-find --user=<login> --sizelimit=0 --raw`.
   See: one `serial_number`. Note it as `<serial>`.
3. On the directory host: `ipa user-del <login> --preserve`, then `ipa cert-find --user=<login>
   --sizelimit=0 --raw; echo "exit $?"` and `ipa cert-show <serial> --raw; echo "exit $?"`. Keep
   the whole output of both: whether the find still names `<serial>`, and whether the show says
   `revocation_reason`.
4. In the site directory: set the row to `enabled: false`, `left: <today>`, `fundament check
   --site <site>`, commit. On the controller: `fundament person status --site <site> <login>; echo
   "exit $?"`. See: the row `directory certificate` `not asked` with `no live entry`, and `exit 1`.
5. On the directory host: `ipa user-del <login>` (the preserved entry goes for good), then the two
   commands of step 3 again. Keep the whole output of both.
6. Step 4's command again. See: the same row and exit.
7. On the directory host: unless step 5 shows the certificate revoked, `ipa cert-revoke <serial>
   --revocation-reason=0`. Then `ipa cert-show <serial> --raw` and `kdestroy`. See:
   `revocation_reason`.

Keep the date, the product commit, the outputs of steps 3 and 5 and the results in the site's
decisions file. Valid for that commit only.

## Who does what

- **Agent:** the operator's list for the backend; the row, `retired_uids`, the checks, the commit.
- **Operator:** the command, the converges, the hand steps, `secret rm`.
- **The site's administrator:** root's keys on the hosts without the directory client.

## Concept page

[../model/people.md](../model/people.md); per backend:
[../model/people.md#which-backend-a-site-has](../model/people.md#which-backend-a-site-has).
