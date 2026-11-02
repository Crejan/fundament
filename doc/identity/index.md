# The identity client

What a realm member gets: it joins the realm, takes accounts, groups,
keys, sudo rules and login authorization from the directory through SSSD,
holds a Kerberos ticket the NFS `krb5p` homes and onward hops can use, and
keeps root's local path working when the directory fails. The product
profile `directory-client` in
`python/model/src/fundament_model/catalogue/profiles.yml`, three roles of
`fundament.linux`, and `ca_trust` in `base` for hosts outside the realm. The
rows, phases, predicates, bindings and `after` reasons live in that file;
the mechanism of rows, predicates and bindings is
[../model/roles.md#the-profile-table](../model/roles.md#the-profile-table).
Not here: the directory server, certificate issuance, the IdP, the people
lifecycle, the bastion and the SSH server baseline.

| Role | Page | Runs where |
|---|---|---|
| `fundament.linux.identity_client` | [identity_client.md](identity_client.md) | predicate `realm_member`, phase `identity` |
| `fundament.linux.login_gate` | [login_gate.md](login_gate.md) | predicate `realm_member`, phase `identity` |
| `fundament.linux.ticket_sync` | [ticket_sync.md](ticket_sync.md) | predicate `realm_member`, phase `service` |
| `fundament.linux.ca_trust` | [ca_trust.md](ca_trust.md) | profile `base`, predicate `realm_ca_consumer`, phase `identity` |

`realm_member` holds on a directory site for a host, not parked, with a
class flagged `realm` ([../model/inventory.md#realm-members](../model/inventory.md#realm-members));
`realm_ca_consumer` on a directory site for a host outside the realm that
provides a service whose type declares `realm_ca`
([../model/roles.md#predicates](../model/roles.md#predicates)). The class
`directory-client` names the profile and contributes `sssd.service` to the
monitored units; the sync's timer is not monitored, since a class may turn
the sync off.

The host programs (the gate, the sync, its user step, the session hook)
are `fundament_host.identity` on the kit:
[../host/programs.md#the-identity-domain](../host/programs.md#the-identity-domain).

## Which families

The three `directory-client` rows carry `os`, today the two apt families
(`profiles.yml`), and none of the three roles guards a family: the row decides, at
load. A realm
member on a family the rows do not admit is refused, naming host, role and families,
so the login path cannot be silently absent
([../model/roles.md#selection-by-os-family](../model/roles.md#selection-by-os-family)).

A site takes the rows on for another family with `also_runs` or `like`
([../model/catalogue.md#what-a-site-adds](../model/catalogue.md#what-a-site-adds)),
and that is the site's statement. On a host without `apt`, `identity_client` then
stops at its package step, by name, before the join and before any PAM or sshd
change.

## Order and why

`base` (name, hosts line) -> `host_kit` -> `admin_keys` (`access`) ->
`identity_client` -> `login_gate` (`identity`) -> storage's mounts ->
`ticket_sync` (`service`) -> the `harden` rows.

- `identity_client` after `admin_keys`: root's key source is final before
  the client changes how sshd authenticates.
- `login_gate` after `identity_client` and `host_kit`: the gate falls
  through to `pam_sss`, which the client puts in place, and is a kit
  program.
- `ticket_sync` in `service` after both: it needs the join and the kit,
  and, for sharing, the home mount, which phase `storage` places first.
- In tiers, the directory's hub step runs in tier `identity`, every client
  after it, so an entry is armed before its client joins.

Each role guards its bound strings at start against the model's patterns,
for a caller that does not go through the model. No role reads
`fundament_*`, the model or another host's variables; none delegates, none
adds a role-surface exception; every option is bound or a mechanism default
([../base/index.md#bindings-and-what-a-role-still-owns](../base/index.md#bindings-and-what-a-role-still-owns)
states the rule).

Refusals: `identity_client_servers`, `identity_client_fqdn`,
`identity_client_canonical_domains`, `identity_client_ca` and
`ca_trust_certificates` refuse rather than guess
([identity_client.md#what-the-binding-emits](identity_client.md#what-the-binding-emits),
[ca_trust.md](ca_trust.md)); the pre-flight then refuses the host as a
target ([../model/inventory.md#refused-inputs](../model/inventory.md#refused-inputs)).

## Boundary with the server theme

The client never binds itself, never reads the realm admin's password and
never calls the directory. What it relies on, which the directory server
theme owes:

- **Host entry, armed.** For every realm member the directory's hub step
  ensures a host entry under the model FQDN; an entry without a keytab is
  armed with the host's one-time password, `host/<h>/join-password`, read
  through a consumer relation of the directory's providers (decision
  47 B). It runs in tier `identity`, before the clients; a one-host
  converge of a client reaches it as a hub
  ([../model/inventory.md#hubs](../model/inventory.md#hubs)).
- **Membership** on the pre-created entry: hostgroups converged to exactly
  the model's hosts on the same hub step, so a host is bound before it
  joins (decision 10). The access rules' host lists include hosts of a
  class that are no realm members; the server filters them.
- **Re-arm** after a lost keytab (a reinstall under the same name, a join
  that failed after the keytab was issued): the entry's keys removed, then
  armed again. The client's failure message names it.
- **The CA file**: the server writes the realm CA's public file after
  install; until then the operator places it.

### Until the server theme exists

An enrolled host converges everything but the join. An unenrolled host
fails at the join with the boundary message; the operator arms the entry
on the directory by hand, then converges again. On the directory, with
the value from the controller:

```
fundament secret get host/HOST/join-password --to-file FILE
ipa host-add FQDN --password
```

`--password` takes the file's content as the entry's one-time password.
Then add the host to its hostgroups by hand. An entry that exists without a
keytab is armed with `ipa host-mod FQDN --password`; after a lost keytab,
`ipa host-disable FQDN` first, then arm it again. The slot is minted by
phase 0 of the first converge that targets the host.

An enrolled host whose key the KDC refuses fails every converge at the
keytab proof with these steps: disable and re-arm the entry, then, on the
host,

```
ipa-client-install --uninstall --unattended
```

and converge again, which joins. The role never unenrols a host whose
principal is in its keytab; an unreachable KDC and a clock skew are
different messages and need no re-arm
([identity_client.md#order-of-a-converge](identity_client.md#order-of-a-converge),
step 9).

## How a person logs in

On a directory site the login gate decides how a person logs in: by key
and the directory password, or by GSSAPI, with the password skipped while
a recent authentication's ticket is on the host
([login_gate.md](login_gate.md)). A person's `login` field is a
local-backend field ([../model/people.md](../model/people.md)); its
default `key` would mean key only, and no loader rule reads it on a
directory site. Root, the host's command accounts and the active accounts
flagged `unattended` log in by key alone.

Local accounts never depend on SSSD in the account and session phases:
root, the automation login and cron's accounts skip `pam_sss` in both. Root's keys come
from its own file, never from SSSD's keys command; the command accounts'
keys still come from SSSD until their key delivery (decision 29) exists,
and the unattended directory accounts' keys always do
([identity_client.md#order-of-a-converge](identity_client.md#order-of-a-converge),
steps 10 and 18). One dependency remains: `group: files sss` in
nsswitch still asks SSSD for a local account's supplementary groups
([../decisions/2026-10-29-identity-client-fixes.md#open](../decisions/2026-10-29-identity-client-fixes.md#open)).

Agent forwarding is not the product's: its one SSH client drop-in
forwards no agent ([identity_client.md#the-ssh-client-drop-in](identity_client.md#the-ssh-client-drop-in)).
A site that forwards agents writes its own site role.

## A site without a directory

`backend` is `local`, so `realm_member` and `realm_ca_consumer` are false
for every host: no identity row runs, no join slot derives, nothing of
SSSD, PAM or the MFA drop-in renders, and `base` and `admin_keys` are
unchanged. The classes that imply `directory-client` (workstation,
bastion, file server) stay usable. A directory is optional for every
class.

## What a site provides

- **The realm** in `identity.yml`: name, ticket windows (`max_life`,
  `max_renew`, `reauth_after`, which falls back to `max_life`) and
  `id_range` ([../model/people.md#realm-and-access](../model/people.md#realm-and-access)).
  `max_renew` is the renewable lifetime of SSSD, krb5 and the gate;
  `reauth_after` the gate's age; `id_range.first` the sync's uid floor.
- **The realm CA's public file**, `public/realm-ca.pem`, committed: the
  realm CA certificate (`/etc/ipa/ca.crt` on a directory server). Without
  it every realm member and every realm CA consumer is refused as a
  target ([../model/index.md#the-realm-cas-public-file](../model/index.md#the-realm-cas-public-file)).
- **An FQDN** for every realm member and every directory server: an
  attachment on a zoned segment
  ([../model/hosts.md#the-fqdn-and-a-hosts-name-on-a-segment](../model/hosts.md#the-fqdn-and-a-hosts-name-on-a-segment)).
- **Access rules** naming every realm member's class, with `realm.hbac`
  ([../model/people.md#realm-and-access](../model/people.md#realm-and-access)).
- **Accounts flagged `unattended`** for every directory account a program
  logs in with by key: the gate exempts them. Command accounts are exempt
  by derivation, root always.
- **Class values** where the defaults do not fit: `login_gate_enabled` off
  on a class without the password cadence; `ticket_sync_enabled` off on a
  class nobody logs in on; `ticket_sync_share_enabled` off where internal
  hosts are not reached through a bastion (a password typed at any
  internal login would spare the bastion's prompt); the SSSD and sync
  timings ([identity_client.md](identity_client.md),
  [ticket_sync.md](ticket_sync.md)).
- For sharing a ticket across hosts: a share mounted at `/home` with `sec`
  `krb5i` or `krb5p` on the members' classes (storage); without one, and
  over plain `krb5`, the sync stays local
  ([ticket_sync.md#what-the-binding-emits](ticket_sync.md#what-the-binding-emits)).

### Hosts the reference enrolled

The join is skipped on a host already enrolled under its model FQDN; the
files converge over what was there. The reference's own drop-ins (its MFA
drop-in, its keys drop-in, its SSH client drop-ins) are not the product's
names and stay until the site port removes them; a second SSH client
drop-in from another writer can win keys by sorting first.

## What the operator still verifies

No task of these roles has run on a host: the agent sandbox refuses the
local port `ansible-playbook` binds. The join is tested in parts only
(the modules on fixtures, the rendered argv without a secret, the refusal
and its message). The first live run, recommended: a throwaway realm on a
VM of the operator's own cluster, then one enrolled host of the first site.

On the controller, with the server side armed by hand on the test realm:
commit the realm CA's public file under the site's `public/`, then

```
fundament secret check
fundament converge SITE_DIR --limit HOST
```

for a fresh VM of a class implying `directory-client`. The run fails at
the join with the boundary message (phase 0 minted the join password).
Arm the entry ([Until the server theme exists](#until-the-server-theme-exists)),
then

```
fundament converge SITE_DIR --limit HOST
fundament converge SITE_DIR --limit HOST
fundament converge SITE_DIR --limit HOST --check
```

Shows:

- the second run joins; `klist -k` names `host/<fqdn>`;
  `sssctl domain-status` is online; `getent passwd PERSON` resolves;
  `sudo -l` lists a person's grant;
- `sshd -T -C user=root,host=localhost,addr=127.0.0.1` reports
  `authenticationmethods publickey`, and the same with `addr=` each of the
  host's own addresses; the runner still logs in after the MFA drop-in;
- a person logs in with key and password; a second login within the gate's
  age asks no password; `klist` shows a renewable ticket with the realm's
  window;
- with `sssd` stopped, root and the runner still log in, and cron runs;
  with an SSSD responder hung, root's key login does not wait;
- the ccache guard reports clean; `systemctl list-timers` lists the sync;
- on a host an earlier release converged, the first converge fails once
  naming `pam-auth-update --force` (that release's line edits left the
  stack locally modified); after it, the old session hook and
  `/etc/sssd/conf.d/50-fundament.conf` are gone;
- the tab after `session` in the line `pam-auth-update` writes from the
  ticket sync's profile, on which `ticket_sync_old_hook` relies;
- `pam-auth-update` placed the session jump directly before `pam_sss` in
  `common-session` and not in `common-session-noninteractive`, the ticket
  sync's hook last, `pam_mkhomedir` gone where `/home` is a share; after a
  local edit of `common-session` the converge fails naming
  `pam-auth-update --force`, and disabling the sync removes its hook;
- `/etc/sssd/sssd.conf` as the product writes it holds what
  `ipa-client-install` wrote for the realm on that distribution release
  (compare the installer's file before the first converge), and
  `sssctl config-check -c` accepted it as Ansible's `validate`;
- the keytab module's `klist -k FILE:/dev/fd/<n>` lists the host
  principal on MIT krb5;
- with a `krb5i` or `krb5p` home, a ticket that reached a host through
  the shared copy asks the password at that host's SSH login;
- run three is `changed=0`; `--check` reports no change.

Then an enrolled host of the first site: no join, the files converge over
the reference's, a user session survives the converge.

Live-only behaviour no test reaches: an sshd before OpenSSH 8.9 under the
MFA drop-in ([login_gate.md#the-lockout-paths](login_gate.md#the-lockout-paths));
the `.pth` isolation under an interpreter with a user site; the sync on a
hung NFS home, and `findmnt -T` on a home automounted over NFS. The records' Open lists:
[../decisions/2026-10-29-identity-client.md#open](../decisions/2026-10-29-identity-client.md#open),
[../decisions/2026-10-29-identity-client-fixes.md#open](../decisions/2026-10-29-identity-client-fixes.md#open).
