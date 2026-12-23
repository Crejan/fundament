# fundament.identity

*Explanation.*

The server side of the realm: the directory, its certificates, the access exporter and the identity
provider. The client side is [fundament.linux](linux.md) (`identity_client`, `login_gate`,
`ticket_sync`, `ca_trust`); both bind to the same entities of `identity.yml`. Rows, phases, predicates
and `after` reasons live in `python/model/src/fundament_model/catalogue/profiles.yml`. Options of each
role: `meta/argument_specs.yml`; bound options: `meta/fundament.yml`.

| Role | Profile, row | Page section |
|---|---|---|
| `freeipa_server` | `directory-server`, predicate `directory_provider`, `identity` | [freeipa_server](#freeipa_server) |
| `ipa_group_pubkeys` | `directory-server`, predicate `directory_provider`, `identity` | [ipa_group_pubkeys](#ipa_group_pubkeys) |
| `ipa_cert` | `directory-server`, predicate `directory_provider`, `identity` | [ipa_cert](#ipa_cert) |
| `ipa_access_exporter` | `directory-server`, predicate `directory_provider`, `observe` | [ipa_access_exporter](#ipa_access_exporter) |
| `directory_person` | `directory-server`, predicate `directory_provider`, action row: the converge never runs it | [directory_person](#directory_person) |
| `keycloak` | `idp-server`, predicate `idp_provider`, `service` | [keycloak](#keycloak) |
| `step_ca` | `base`, predicate `ca_provider`, `service` | [The online signer](#the-online-signer-step_ca) |
| `approval_broker` | `base`, predicate `approval_broker_provider`, `service` | [The approval broker](#the-approval-broker-approval_broker) |
| `porter` | `base`, predicate `porter_provider`, `service` | [porter](#porter-porter) |

Classes: `directory-server` and `idp-server` both imply `managed`. The class joins a host to the rows;
the predicate holds only where the host provides the service, so a class without its service runs no
row. The directory's provider is no realm member: give it no class that implies `directory-client`.
The directory rows run on the `rhel` family, the IdP's on `debian` and `ubuntu`.

Lookup scope: a role reads a slot only if it is derived for its host. A directory provider also reads
the identity accounts, every member's `join-password`, the certificate slots and every person's
`initial-password` (for `onboard`); an IdP provider also
reads its clients' secrets and its bind password. A hub of a limited run gates those slots as well.

Playbooks, under `playbooks/`, run by [`fundament play`](converge/index.md#fundament-play):

| Playbook | Variables | What it does |
|---|---|---|
| `hbac_enforce` | `host` | disables `allow_all` after a preflight |
| `issue_certificate` | `host`, `person` | issues a person's certificate into the store |
| `rotate_certificate` | `host`, `person` | revokes a person's live certificates, then reissues |
| `restore_directory` | `host`, `archive`, `resolv` | restores a full archive already on this server, and repairs it |
| `recovery_window` | `directory`, `idp`, `person`, `window`, `recovery_group` | opens or closes a person's passkey recovery window |
| `export_realm` | `host`, `dest` | read-only capture of the live realm to the controller |
| `onboard` | `person`, `seed_groups` | hosted-ldap: the person's user at the workspace ([people](#people-on-a-hosted-directory)); directory: the person's entry in the directory ([directory_person](#directory_person)); it ends with `storage.make_homes`, so the person's home is made in the same run; the operator's alone |
| `offboard` | `person` | ends what the person holds at the approval broker (a block), the hosted directory or the directory, the directory's CA, the IdP, the online signer, the responder's tunnels (the appliance or the Linux host) and the dashboards, in that order; every holder is attempted, and the run fails naming each one not ended; `fundament person offboard` starts it and asks again ([offboard-person](operate/offboard-person.md#the-command)) |
| `ca_intermediate` | `days`, `renew_days` | mints or renews the online signer on the controller ([below](#the-online-signer-step_ca)) |
| `person_status` | `person` | what the person still holds at every holder, one row each; reads only, in check mode (the read of the directory's CA keeps an admin ticket on its host while it lasts); `fundament person status` starts it ([offboard-person](operate/offboard-person.md#what-a-person-still-holds)) |
| `ca_revoke` | `cert_serial` or `person` | revokes at the online signer, takes the list to the appliances and ends the person's live tunnels (`fundament ca revoke`) |

No test runs a role of this collection in a play: the checks read its files or render one, and the
bindings are tested against the fixture sites. Which roles have run on a site's host is not recorded
here. The access exporter's readers and its scrape are tested against certificates and a CRL made in
the test and read by the real `openssl`, served on loopback, with `ldapsearch` standing in for the
directory; what only a host shows is the directory's own LDIF and the CRL Dogtag publishes.

## freeipa_server

Order: the host's name, the packages, the install on a first run, the backup wrapper, IPA started, the
firewall pin, the web certificate, then inside one admin ticket: ticket policy, global config,
certificate issuance, groups, RBAC scaffold, accounts, grants, members, host keys, HBAC. The ticket
is removed in `always`, because one left behind is valid for the ticket life. A grant's sudo rule
names its group and the roles that [hold](model/groups.md#what-a-role-holds) it. The binds only add,
so a membership set by hand stays; a role of the model that no longer stands in a rule of the model
is taken out of it.

**The name on an LXC guest**. `ipa-server-install` needs `hostname` to answer the FQDN. A
Proxmox start writes the guest's config hostname, which `lxc_container` sets to the realm name, whole
into `/etc/hostname` on the RHEL family and maps it in its section of `/etc/hosts`; the role's hostname
task is then a no-op and it writes no hosts line (`freeipa_server_names_by_node`), since every start
would rewrite one inside the section. See [virt](virt.md#lxc_container).

**A restored copy.** The service's `restored_copy` decides four things together: no bootstrap (a host
without a realm fails with the restore instruction, because a bootstrap would invent a second realm with
other UIDs), no backup wrapper (a second lineage of the source's archives), no issuance (the copy
continues the original's serial range, so both CA ACLs and certmonger go off) and no HBAC converge (the
restored realm holds rules naming hosts this site may not know).

**Members.** Each realm member's entry is created and armed with its one-time join password; an entry
without a keytab is armed again, and one with a keytab is left alone. The hostgroups then bind every member.
A directory converges before its members, or their join finds no entry.

**Host keys.** Realm machines take a host's SSH key from its directory entry. The entry of each
member, and the server's own, is held to one value: the committed half of the host's
`ssh-host-key` slot, which `ssh_host_key` installs ([linux.md#ssh_host_key](linux.md#ssh_host_key)).
`ipa-client-install` replaces an entry's keys with every `/etc/ssh/*.pub` of the host when it joins
(the server's install does the same for its own), so after a join the entry holds more until the
directory converges again. The host needs no right for it, and a changed half reaches the entry
only at a directory converge: until then realm machines refuse the host, and so they do while the
entry holds a new half the host has not installed. A host without a committed Ed25519 half is not
touched. A restored copy is converged the same way, so its entries drop the original's keys; an
entry it does not hold is not created.

**HBAC.** One hostgroup `<class>-hosts` per class in `access` or in a grant's `hosts`, one rule
`<class>-login` per access entry; `all` is `hostcategory: all`. Binds use `action: member`, which only
adds, so a removed member or rule stays in the directory until removed by hand. The model's `hbac` value
is compared with `allow_all` and a difference is reported; only the playbook `hbac_enforce` disables it,
after proving every rule is enabled and every bound group has members. `ipa hbacrule-enable allow_all` is
the break-glass.

**Accounts.** Regular users under `cn=users`, because sysaccounts bypass RBAC. A password is set on create
only. The expiry is far in the future, because IPA expires a new credential and a keytab-only `kinit` then
fails. A keytab is minted only while its slot is empty, because `ipa-getkeytab` voids the old one on every
call; rotate by emptying the slot.

**Certificate profiles.** A user profile is derived on the live CA from `caIPAserviceCert` by the module
`ipa_cert_profile`, so the subject base, the OCSP AIA and the CRL points come along. It is touched only when
a derived key differs, because `certprofile-mod` disables the profile while it runs. Only the CA's own "not
found" means missing; any other failure stops the run. The service ACL is narrowed after the user ACLs exist.

**Backups.** `/usr/local/sbin/fundament-ipa-backup data|full` sets its own `PATH`, because a scheduler's
lacks `/usr/sbin`. A full run stops IPA, and its trap restarts it; the trap does not survive SIGKILL. The
version file travels beside each full archive, because `ipa-restore` refuses another version. The schedules
are the site's `jobs.yml`, rendered by `fundament.linux.monitored_job`.

**The firewall pin.** Present only where a flow reaches the `ldaps` endpoint. 636 opens only through accepts
from the flows' sources and the server's own addresses, since IPA talks LDAPS to itself. A first stand-up
pre-stages the ruleset offline and loads it whole, because a partial one closes IPA's ports.

**The web certificate.** With `tls: acme` on the service: not `ipa-server-certinstall`, which installs the
leaf only and breaks the chain. One program trusts the root and the chain root-most first, replaces httpd's
files, reloads httpd and runs `ipa-certupdate`. A path unit runs it on renewal. The shipped root
(`files/isrgrootx1.pem`) must track the ACME CA's hierarchy.

## ipa_group_pubkeys

An account with `pubkeys_from_group` gets the keys of that group's enabled members, and of those of
the roles that [hold](model/groups.md#what-a-role-holds) it, read over ldapi and written whole, so someone who leaves or is disabled loses the key on the next run. It has no dependency,
so the people lifecycle can call it alone. LDIF prints a non-ASCII value in base64; `['']` is `ipauser`'s
idiom for removing all keys.

## directory_person

The person's entry in the directory, run by the playbook `onboard` on the provider of the `identity`
service (`-e person=<login>`, a `persons.yml` row; `--check` writes nothing). Bound by
`bind_directory_person`: the admin password, the restored-copy flag, the IdP's `recovery_group`
(empty without one) and every enabled person as `{first, last, gecos, mail, uid, keys, groups,
password_ref}`: mail the row's or `<login>@<base domain>`, `uid` the row's pin or 0, `groups` the
profile's, `password_ref` `person/<login>/initial-password`, a ref, never a value. Shell and home are
the realm's defaults.

Refused before any write: no enabled row, a restored copy, a disabled or preserved entry, an entry
whose uid differs from the pin, a profile group the directory does not hold. The run that creates the
entry sets the uid pin, the first password from the store and its expiry far in the future (the IdP
checks a password at the KDC, which refuses an expired one), adds the profile's groups and, with a
`recovery_group`, opens the recovery window through `recovery_window`. Every run sets names, mail and
keys to the row; the keys are the whole attribute, so an existing entry's keys the row does not list
are removed, named by fingerprint, `--check` included; a row without keys leaves them alone. Password,
expiry, uid and memberships of an existing entry are never touched; `-e seed_groups=true` adds the
profile's groups it lacks. The playbook then runs `ipa_group_pubkeys`, so a shared account has the
person's keys now. The reads go through `ipa user-show` under an admin ticket removed afterwards, as
`ipauser`'s query finds no preserved entry.

## ipa_cert

At converge it issues every entry of `identity.yml certificates` into `site/certificate/<name>`; a restored
copy issues none. A person's certificate of the realm comes through `issue_certificate`, into
`person/<login>/certificate`; it is no VPN credential
([network.md](network.md#vpn-client-certificates)). Both are records of `key`, `certificate` and `ca`.

A stored certificate is kept unless it is inside the renewal window or revoked. A CA that cannot say whether
it is revoked stops the run. With nothing stored and live certificates in the CA, the role refuses rather
than stack an orphan: rotate. A user outside the profile's `requires_group` and the roles that hold it gets none, by
direct membership only. The module `ipa_cert_verify` checks a user certificate's usage, subject base and OCSP responder,
because IPA barely validates a profile at import.

**Not built:** the PKCS#12 bundle. It derives from the record at delivery, part of the people lifecycle, and
macOS accepts only the legacy form (3DES, SHA-1 MAC). `requires_group` and the EKU are read from the realm's
first profile; a second user profile gets its CA ACL but `ipa_cert` does not issue from it.

## ipa_access_exporter

Answers `/metrics` from LDAP at scrape time, on the host kit's interpreter, with the catalogue's
`access-exporter` bind account. It reports group membership and nesting for groups with `watch: true` and the roles that hold one, account
state, certificate expiry, the CRL's window and a CA probe. An LDAP failure fails the whole scrape with 500,
because an empty answer would read as everyone removed. The CA is probed over the path IPA itself uses,
because a unit that reads active says nothing about an undeployed webapp. Certificates are read through
`openssl`, cached per blob, since the kit carries no X.509 reader.

Scrape sources come from the flows to the `access-metrics` endpoint; a `prometheus` provider derives one.
The firewalld rule applies only where firewalld runs, so on a directory without an LDAPS flow the port is open
and the appliance decides reach. A new kit build changes the unit, which restarts the process.

## keycloak

Order: Java and PostgreSQL, the engine pinned by version and sha256, the configuration, the unit
`fundament-idp`, the skeleton import, the permanent admin, the realm's policy, then groups, clients, offline
scope, federation, recovery flow and browser flow.

- **The import** runs once, only while the realm is absent, with the service stopped. The file holds the bind
  credential and is removed in `always`. It carries engine shapes and built-in clients only.
- **The permanent admin.** A bootstrap admin is deleted only after a fresh token as the permanent one reads the
  master realm. The password is reset to the store's value on every run, which heals a restored database.
- **Clients** are derived, never declared: a proxy gating with `auth: oidc`, a type with `sso`, a segment's
  portal, a relying party. A client the model drops is deleted only if it carries `fundament.managed`.
- **The federation** is read-only. Config keys go by REST, because the engine rejects a module's update of an
  import-made component with 400. The engine masks the bind credential in a GET, so a rotation needs
  `keycloak_federation_force_bind_push`.
- **The browser flow** binds last, because it can lock everyone out. It warns about people without a passkey,
  binds anyway so a rollback is never blocked, and then asserts the binding names the flow.
- **Offline tokens.** The `offline_access` scope is detached from the realm's defaults and from every client,
  because logout does not touch an offline session.

- **The restore programs** the catalogue names for the type, deployed to `/usr/local/sbin`:
  `fundament-idp-dump` writes the database with `pg_dump` (custom format, uncompressed, no owner or grants)
  to stdout, `fundament-idp-stop` stops the engine, `fundament-idp-load` replaces the database from the
  restored dump in one transaction under the model's database user and starts the engine. The engine
  migrates the schema forward on its start, so a dump of an older release loads. The realm's converge
  runs again at the next converge and reconciles what the dump holds with the model.

**Not built:** the fingerprint push of the bind credential. The upgrade path is the source's: change
`keycloak_version` and `keycloak_sha256`.

## The online signer (step_ca)

Every site signs its leaves with its own CA on the controller at converge
([core.md#site_ca_sign](core.md#site_ca_sign)). Persons' VPN certificates have a root of their
own, the VPN CA, and a `ca` service adds an online signer under it: smallstep `step-ca` on the
service's host, so a person's device can get and renew a short-lived certificate on its own and
the site can revoke. It signs persons' VPN certificates and nothing else: a host's certificate
is the site CA's, signed at converge. One `ca` service per site, on one host.

**The chain.** The root is the VPN CA, `site/ca/vpn`, a slot of its own that the secret gate
generates on a site with a vpn segment that takes certificates
([model/people.md#vpn-identities](model/people.md#vpn-identities)) or with a `ca` service; the
site commits `public/site/ca/vpn.pub`, the one authority the IKEv2 responder takes persons'
certificates from. The key never leaves the controller. The signer's key and certificate are an
intermediate (path length 0, key usage certificate and CRL signing) the root signs in the
controller's process: `site_ca_sign` kind `intermediate`, its own mint slot
`site/ca/intermediate`, its certificate in `public/site/ca/intermediate.pub`. The key is made
once and kept: a renewal (inside `intermediate_renew_days`, default 180 of `intermediate_days`,
default 1825) re-signs it, so a CRL the signer issued verifies against either certificate. Only
a signature reads the root's key; whether the signer is still current is asked of the public
half. `step_ca` mints it at converge and receives the signer's key from the action alone; no
host's lookup scope holds the slot.

**Provisioners**, derived from the model, no site rule:

| Name | Type | What |
|---|---|---|
| `login` | OIDC | a person's first VPN certificate by their own sign-in at the site's issuer, redirect `http://127.0.0.1:10000` (the person's step CLI), client id the service's name or the stored one (`service/<service>/oidc-client-id`). Only where the sign-in can say whom a segment admits, [below](#who-the-sign-in-admits). |
| `revoke` | JWK | a key made on the signer's host that signs revocation tokens; its template makes no certificate. |
| `enrol` | JWK | a key made on the signer's host that signs the one request of a person's enrolment (`/usr/local/sbin/fundament-ca-sign`, which `network.vpn_sign` runs): the token's subject is the login, its claim `user.names` (where `step ca token --set-file` puts its data) the identities the controller derived, and `files/enrol.tpl` makes the certificate from them, client usage only; a token without a name issues nothing, and `fundament-ca-sign` refuses to hand on a certificate whose names are not the asked ones. Renewal is on. |

Renewal is step-ca's own: `step ca renew` with the certificate itself (mTLS) while it is valid,
no login; it keeps the names, so it asks nobody again, and nothing but a revocation ends the
chain of renewals (step-ca has no setting to bound it, [network.md](network.md#a-persons-vpn-certificate-at-enrolment)). Validity is the service's `vpn_days`
(default 60); the client renews at two thirds. After a certificate has lapsed the person gets a
new one the way they got the first.

### Who the sign-in admits

The certificate names the person's mail and one identity per segment that admits them,
`<login>@<segment>.vpn.<base domain>`, client usage only (`files/vpn-client.tpl`); a person no
segment admits gets none.

| Site | The sign-in |
|---|---|
| local, with an issuer | the memberships are `persons.yml`'s: the converge renders each segment's persons into the template, so a change reaches the sign-in at the next converge of the signer's host. A local site without an issuer states `oidc: false` |
| directory, own IdP | the token's `groups` claim: a segment is named where the claim holds its members group or a role that holds it. A token without the claim gets no certificate |
| directory at an external issuer, hosted directory | none: the token names no group of the directory. No provisioner, no client and no secret slot derive |

A site of the last row that has a `ca` service gets a person's VPN certificate at their
enrolment: `fundament person enrol` asks the holder of the memberships (the directory, or Google
as an admin) and has the `enrol` provisioner sign the request
([network.md#a-persons-vpn-certificate-at-enrolment](network.md#a-persons-vpn-certificate-at-enrolment)).
It needs the approval broker and a pinned `pledge` as every invitation does. For a machine
without one, the controller's at a cloud start among them, `fundament person vpn-cert` has the
signer sign a request from a file
([network.md#a-certificate-from-a-request-in-a-file](network.md#a-certificate-from-a-request-in-a-file)).
The controller signs none where a signer exists.

**The programs** are pinned: `step_ca_version` (`0.30.2-1`) and `step_ca_cli_version` (`0.31.0-1`),
the exact versions smallstep's apt repository names, so a converge never changes a site's CA
with the day it runs. The release moves them after reading and measuring the new ones; a site
that must move earlier states a newer version of its own, and one that states an empty value is
refused. A host that holds a newer package than the pin fails the install, naming the package.

**Revocation.** step-ca's CRL is on (`crl_hours`, default 24, regenerated at two thirds and on
every revocation), served at `<url>/1.0/crl`. The appliance's `trust` area imports it onto the
signer's authority, at converge and in the run of a revocation
([network.md](network.md#the-appliance)). A Linux responder fetches it by a timer as well, and runs
only while the list it holds is current
([network.md](network.md#the-revocation-list-of-a-linux-responder)). `fundament ca revoke <serial|login>` runs
`identity.ca_revoke`: it revokes on the signer's host, then, on every appliance that takes
persons, imports the list and ends the person's live tunnels, each by itself, and reads them
again. The run fails naming whatever did not answer or still holds a tunnel, an appliance that
keeps its own IPsec included. A revoked serial ends every tunnel of its person; another
certificate of theirs connects again. The offboarding (`identity.offboard`) does the same as two
holders, the signer and the appliance's tunnels. That the appliance then refuses a new tunnel is
a check by hand ([network.md#the-first-vpn-of-a-site](network.md#the-first-vpn-of-a-site)).
`fundament-ca-revoke --person <login> --list` prints a person's certificates still valid that
the signer's CRL, asked of the signer itself, does not name; a CRL it cannot read fails it, and
status shows `not asked`.

**A host's certificate** is the site CA's, not the signer's, and has a revocation of its own:
`fundament ca revoke --host <serial>` (decimal) writes the serial into
`public/site/ca/revoked.txt`, which the model reads, and runs `storage.nfs_crl`. The controller
signs the site CA's CRL from that file and takes it to the NFS servers over TLS
([storage.md#nfs_tls](storage.md#nfs_tls)) and to the approval broker, which sends it to every
pledge ([operate/revoke-host-certificate.md](operate/revoke-host-certificate.md)); nothing else reads it, and a host renews its
certificate at a converge, no daemon. The controller keeps no ledger of what it signed: the serial
comes off the host, `openssl x509 -in /etc/fundament/tls/host.pem -noout -serial`.

**The list.** `fundament ca list [LOGIN] [--json]` (`network.vpn_list`, reads only; the
operator's) prints every certificate the signer issued that is still valid: serial, login, end,
revoked or not, the segments it names. For each listed person it asks the holder of the
memberships now and names the segments that no longer admit them, which is where a membership
that ended shows, since the signer renews without asking; it is ended by a revocation. It prints
the date of each appliance's revocation list and the revoked serials that list lacks. Exit 0
only where every holder answered, no appliance lacks a revocation and no valid certificate names
a segment that no longer admits its person.

A person's certificates are found in the
signer's journal (one JSON line per issued certificate): journald on that host must keep at least
the longest validity it issues. The journal is whole where it holds an entry from before that
window, or one from the moment the signer's key first lay on its host: the controller keeps that
moment (`handed`) in the slot `site/ca/intermediate`, written once by the converge that first
installs the key, right before it starts the signer, and the host passes it to
`fundament-ca-revoke` as `--key-handed`. The key may be made days earlier (the mint is a step of
a release day, the signer's converge follows when it follows): a key signs nothing before it lies
on a host, so the hand-over is the anchor, not the making. The comparison is against the host's
journal; a host clock up to ten minutes ahead of the controller's still passes, and a clock
behind it always does. A host rebuilt with the restored key gets the old moment, so a journal
that begins at the rebuild is not whole. Any other signer (vacuumed, a key from before the slot
carried `made`, one whose unit had run before the converge recorded anything, or a rebuilt host)
is not asked: `fundament-ca-revoke` exits 3 and says which of them it is, and status shows
`not asked`.

**Expiry.** Every site-CA leaf on a host (SSH host certificate, host TLS certificate) and the
signer's own certificate are watched by `fundament-cert-expiry` and alert at 21 and 7 days
([observability.md](observability.md)).

**What a person's device does** (built outside the product): `step ca bootstrap` with the CA URL
and the root's fingerprint, `step ca certificate --provisioner login` once where the sign-in
derives, then `step ca renew` from a timer; the VPN profile references the keychain identity. The
contract it relies on is one command: `fundament ca client-config` prints JSON with `ca_url`,
`root_fingerprint` (the VPN CA's), `provisioners` (`person`, empty where no sign-in derives),
`vpn_days`, `renew_after` and `crl_url`.

**Order of the first run**: the secret gate (`fundament secret init`) makes the VPN CA; commit
`public/site/ca/vpn.pub`; `fundament play identity.ca_intermediate`; commit
`public/site/ca/intermediate.pub`; register the client at the site's own issuer by converge;
converge. On a site without a `ca` service the controller signs a person's VPN certificate
instead (`network.vpn_client_cert`, [network.md#vpn-client-certificates](network.md#vpn-client-certificates)).

## The approval broker (approval_broker)

The broker `page` of the approval tools on the provider of the site's `approval-broker` service,
on Debian: it weighs a person's approval and vouches for it in its own name. It sits here
because it is an authority over persons: it holds their approval certificates, issued by the
approvals CA on the controller (`site_ca_sign` kind `ssh_user`), beside its own. What the model
says of it, the files it reads, its order of work and the hand checks:
[model/approvals.md](model/approvals.md). On a site with a directory its `directory.json` is
kept by the host's sync, bound as the host itself
([model/approvals.md#on-a-site-with-a-directory](model/approvals.md#on-a-site-with-a-directory)).
Every input is bound by `bind_approval_broker`; a
binding without `release` refuses the host, and so does a missing public half of the approvals CA
or of the broker's key until `fundament secret init` writes it and the site commits it. Where the
site pins `pledge`, the settings carry `client_release` (the tag `pledge --version` names and the
package's digest, no url), which the broker names to every `pledge`; that needs a release built
from the tools' commit `06cd3b1` or later, and an older one is refused by `page check` before the
restart, not by the role
([model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services](model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services)).

## porter (porter)

The command service `porter` of the approval tools on the provider of a service of type
`porter`, on Debian: compiled catalogues of a host's commands offered to the agents of one
person, each run under its catalogue's account by one sudo rule, on that person's approval.
It sits here because it acts under an account of the host for a person. What a site states,
the role's order of work, what sudo's log keeps of a call and the hand check:
[model/approvals.md](model/approvals.md#porter-commands-of-a-host). Every input is bound by
`bind_porter`.

## People on a hosted directory

A host [without the directory client](model/people.md#a-host-without-the-directory-client)
is outside all of this: root reaches it by keys the site's administrator places and removes
by hand, and nothing here, `offboard` and `person_status` included, reaches them
([operate/host-without-directory-client.md](operate/host-without-directory-client.md)).

On a hosted-ldap site ([model/people.md#a-hosted-directory](model/people.md#a-hosted-directory))
the people lifecycle runs against the workspace's Admin SDK, on the controller, through Google's
own client (`google-api-python-client`, `google-auth`) with the provider's admin key
`site/provider/<hosted-ldap>/admin-key` (imported, optional) acting as its `admin_email`. The
plugin `workspace_person` plans every step first; `--check` prints the plan and writes nothing.

- **onboard** (`-e person=<login>`, a `persons.yml` row): creates the user with the person's one
  address `<given>.<family>@<base domain>` (or the row's `mail` in that domain; never one with the
  login in it, [model/people.md#a-hosted-directory](model/people.md#a-hosted-directory)), the name, the one-time password
  from `person/<ref_entity(login)>/initial-password` (generated when absent; the provider asks for a new one
  at first sign-in; the run prints the route, `fundament secret get <ref> --print`). It
  allocates the uid: the user's own if it lies in the provider's `id_range`, else the row's pin
  (refused when another user holds it), else one above the highest in the range, never a retired
  uid; a full range is refused. It writes `posixAccounts` (the login, uid, gid = uid,
  `/home/<login>`, `/bin/bash`, primary, `operatingSystemType` linux and an empty `systemId`,
  without which Secure LDAP does not serve the account by name or number; an existing user whose
  POSIX account is missing, differs in uid or login, or carries no `systemId` gets the step `set the POSIX account of <address>: <login> uid <n>`) and `sshPublicKeys` exactly as the row lists them: this is
  the one way keys reach the provider. It adds the profile's groups (`<group>@<group domain>`).
  An existing user is updated, not recreated; a suspended one is refused before any write
  (re-enabling a leaver is a decision taken by hand, as on the site's own directory). A user that
  exists under `<login>@<base domain>`, the address of earlier releases, is not touched: the
  onboarding writes no address of an existing account and removes no alias, ever. The plan stops
  before any write, in the check run too, at an account that is still under that address (the
  account is renamed at the provider by hand) and at an account under the new address that still
  holds it as an alias (the alias is removed by hand); it never creates a second user for the
  person. The operator's hand steps, with their order, are in
  [operate/repin.md](operate/repin.md). What a rename changes in chat, the dashboards, the VPN
  certificate and the signer, and the places where a login can still be seen, is in
  [adr/hosted-directory-person-has-one-address.md](adr/hosted-directory-person-has-one-address.md).
  The login on a host is the POSIX username (`posixUid` in Google's Secure LDAP, which
  `ldap_client` reads; its `uid` follows the address), so a rename by hand changes no login.
  Before any step is planned it asks the provider
  for each of those groups (`groups.get`); the check run and the real run both fail, before
  the first write, naming every group the provider does not have. Create each at the provider
  (the run does not), then run again.
- **offboard**: removes every group membership and the SSH keys, suspends the user, then
  `users.signOut` (web and device sessions, sign-in cookies); the same command goes on to the
  online signer's certificates and the dashboards' sessions through Grafana's admin API (logout on
  every device where a session is open, then disable). The memberships go before the suspension,
  so a run that stops half way has taken the rights first. A user the provider does not know is
  no failure, and a run on a person already offboarded changes nothing. The sign-out is no read of
  the Directory API: it runs at every offboarding and is never counted as a change.
  The suspended account keeps its address, so that it is not free for another person while the
  account exists. The user is found by the person's one address, else by `<login>@<base domain>`,
  so a leaver whose account was never renamed is ended and not taken for nobody; a leaver whose row
  is gone cannot be named (the address derives from the names), and the report says that step is by
  hand: a hosted directory keeps a leaver's row.
  The check run and the real run refuse, before any write, the person whose account at the
  provider is the one the play acts as: `admin_email` is its primary address or one of its
  aliases. Suspending it would cut off every later onboarding, offboarding, status and VPN signing,
  and only the provider's console brings it back. Give another account the super admin role, point
  `admin_email` at it, then run again. Any other administrator is offboarded as a person; the
  last super administrator is not told from the user record, so only the account the play acts as
  is refused.
  A holder that fails or is not reached is recorded and the next is attempted all the same; the
  last task fails the run and names each holder not ended, with its host.
- **A dashboards user from the provider**: Grafana refuses to disable a user with external auth
  info (500 `Could not disable external user`, `AdminDisableUser` in `pkg/api/admin_users.go`).
  Such a user was created at its first sign-in without a password, so with the provider's account
  suspended it cannot sign in again; the play reports `sessions ended, the account is the IdP's`
  and goes on. A password set on such a user by hand would let it in: the play does not see one.
- **A booking estate's persons**: nothing of the lifecycle writes to a node. The booking host
  reads the estate's group live through its own SSSD
  ([cloud.md#the-account-table-of-a-directory-site](cloud.md#the-account-table-of-a-directory-site));
  offboard's removal of the memberships and keys is what takes a person out of it.

The admin key's domain-wide delegation (Admin console, Security, API controls) holds these four
scopes, all under `https://www.googleapis.com/auth/`:

| Scope | Calls of the Directory API | Asked for by |
|---|---|---|
| `admin.directory.user` | `users.get`, `users.list`, `users.insert`, `users.update` | `onboard`, `offboard`, `status`, `vpn_groups` |
| `admin.directory.group.member` | `members.hasMember`, `members.insert`, `members.delete` | `onboard`, `offboard`, `vpn_groups` |
| `admin.directory.group.readonly` | `groups.get`, `groups.list` | `onboard`, `offboard`, `status` |
| `admin.directory.user.security` | `users.signOut` | `offboard` |

An action of `workspace_person` asks for its own scopes only. Google refuses the whole token
request when one of them is not delegated, so such an action fails before its first call. A
missing scope is added by editing the client ID's entry there; Google allows up to 24 hours for
it to take effect. The gate's key
(`site/provider/<issuer>/service-account`) is a separate one with only
`admin.directory.group.readonly`: it reaches a host, the admin key stays on the controller.

## What a site provides

**Hosts and services**

| Where | What | Notes |
|---|---|---|
| `hosts/<dir>.yml` | `classes: [directory-server]`, `os` of the `rhel` family | a realm name: an attachment on a zoned segment, `plain` where it is enrolled on the base domain |
| `hosts/<member>.yml` | `realm: {name?, reenrol?}` | only where the enrolled name is not the derived one, or to re-enrol ([people.md](model/people.md#realms-domain)) |
| `hosts/<dir>.yml` | a `names` entry `ipa-ca` | FreeIPA writes that name into every certificate's OCSP and CRL URIs |
| `hosts/<idp>.yml` | class `idp-server`, `os` of the `debian` or `ubuntu` family | |
| `services.yml` | a service of type `identity` provided by the directory host | this makes it a directory site |
| `services.yml` | that service's `params.restored_copy` | bool, default `false` |
| `services.yml` | that service's `tls: acme` | installs the web certificate; the output must be mounted at `freeipa_server_cert_mount` |
| `services.yml` | a service of type `idp` with a public publication `via` a proxy | its first name is the issuer; a second publication with `listen` is the admin console; `via: self` is refused (plain HTTP) |
| `services.yml` | a `reverse-proxy` service on the IdP host (`provided_by`, `tls: acme`), or a site type with `proxy: true` | the TLS front; `fundament.edge.nginx_reverse_proxy` lands on the host with it |
| `policy.yml` | the public flow to that proxy service, not to the IdP | a foreign or `any` flow to the IdP's own ports (8080, 9000) is refused at load |
| `site.yml` | `realm`, `base_domain` | the Kerberos realm; the realm's domain is the base domain unless `realm.domain` says |
| `policy.yml` | a flow to the `ldaps` endpoint | any such flow turns the pin on; the IdP's is derived |
| `jobs.yml` | the backup schedules, see below | none on a restored copy |
| `public/realm-ca.pem` | `/etc/ipa/ca.crt` of the server, committed | see [by hand](#what-a-site-does-by-hand) |

**The realm**, `identity.yml`:

| Key | Type | Required | What it is |
|---|---|---|---|
| `realm.ticket.max_life` | duration | yes | ticket lifetime, like `18h` |
| `realm.ticket.max_renew` | duration | yes | renewable lifetime, like `7d` |
| `realm.id_range` | `{first, last}` | on a directory site | the ids the directory allocates; `first` at least 1000; refused on a site without a directory |
| `realm.hbac` | `enforced`, `allow-all` | on a directory site | what `allow_all` should be, no default; reported, never applied by a converge (the play `identity.hbac_enforce` enforces) |
| `realm.domain` | FQDN | no | the realm's domain, for members whose segment has no zone ([model/people.md#realms-domain](model/people.md#realms-domain)) |
| `realm.reauth_after` | duration | no | the login gate's age; default `max_life` |
| `realm.auth_types` | list | no | default `password`, `passkey` |
| `realm.default_shell` | path | no | default `/bin/bash` |
| `realm.cert_profiles.<name>.id` | str | yes | the profile's id; also names its CA ACL by default |
| `realm.cert_profiles.<name>.description` | str | yes | |
| `realm.cert_profiles.<name>.display_name` | str | no | the label on the CA's UI; default the description |
| `realm.cert_profiles.<name>.eku` | OIDs | yes | what a certificate carries alone; `1.3.6.1.5.5.7.3.2` is clientAuth |
| `realm.cert_profiles.<name>.acl` | str | no | default `users_<id>` |
| `realm.cert_profiles.<name>.requires_group` | group | no | a user outside it gets no certificate |

| Key | Type | Required | What it is |
|---|---|---|---|
| `groups.<name>.tier` | `role`, `entitlement`, `builtin` | yes | a `builtin` is the directory's own: never created or described; [model/groups.md](model/groups.md) |
| `groups.<name>.description` | str | no | plain text |
| `groups.<name>.watch` | bool | no | the exporter reports membership |
| `groups.<name>.holds` | groups | no | on a role group: the entitlement groups its holders hold ([model/groups.md#what-a-role-holds](model/groups.md#what-a-role-holds)) |
| `groups.<name>.gid` | int | no | a directory's pin, inside `id_range`; refused on a hosted directory (the provider's number), except a booking estate's group, outside `id_range` |
| `access.<class or all>` | groups | no | role groups that may log in there |
| `grants.<name>` | `{description, group or account, commands, runas, options, hosts}` | no | a sudo rule; `hosts` are classes, default every host; a grant to an account the directory does not hold (a command account) is a local drop-in by `admin_keys` instead |
| `accounts.<name>.kind` | `bind`, `service`, `shared` | yes | |
| `accounts.<name>.auth` | `password`, `keytab`, `pubkey` | no | one or a list; decides the slots |
| `accounts.<name>.display` | str | no | gives the first and last name a directory user needs |
| `accounts.<name>.description` | str | no | |
| `accounts.<name>.groups` | groups | no | structural memberships only |
| `accounts.<name>.rbac_role` | `read-only` | no | a `bind` account's directory role |
| `accounts.<name>.shell` | path | no | default `/sbin/nologin` |
| `accounts.<name>.pubkey` | key line | no | excludes `pubkeys_from_group` |
| `accounts.<name>.pubkeys_from_group` | group | no | the key set is that group's |
| `accounts.<name>.unattended` | bool | no | key only, no second factor |
| `accounts.<name>.home` | absolute path | no | the account's home; refused on a `bind` account |
| `accounts.<name>.uid` | int | no | at least `entities.FIRST_ID` |
| `accounts.<name>.known_by` | group | no | on a `shared` account with `auth: password`: the group that knows the password |
| `certificates.<name>.cn` | FQDN | yes | a server certificate, issued at converge |
| `relying_parties.<name>` | `{protocol, client_id, ...}` | no | an external party, below |

Person memberships are not model data: they are the directory's, seeded by the people lifecycle.

**The IdP**, the `idp` service's `params`:

| Param | Type | Default | What it is |
|---|---|---|---|
| `realm` | str | required | the application realm, a lower-case slug; not the Kerberos realm |
| `browser_flow` | `passkey-only`, `password` | required | |
| `recovery_group` | group | empty | an `entitlement`, in no access rule, holding no grant; required with `passkey-only` |
| `webauthn.rp_id` | str | required | a parent of the public name, or that name; a passkey is bound to it for life |
| `webauthn.display_name` | str | the realm | what authenticators show |
| `webauthn.algorithms` | list | `ES256`, `RS256` | |
| `webauthn.user_verification` | enum | `required` | `required`, `preferred`, `discouraged` |
| `webauthn.attestation` | enum | `none` | `none`, `indirect`, `direct` |
| `webauthn.resident_key` | enum | `required` | `required`, `preferred`, `discouraged` |
| `webauthn.attachment` | enum | `any` | `any`, `platform`, `cross-platform` |
| `sessions.max` | duration | required | a login's whole life |
| `sessions.idle` | duration | required | idle time that ends it |
| `offline_max` | duration | required | the hard end of a refreshed offline token |
| `brute_force.max_failures` | int | `10` | |
| `brute_force.permanent` | bool | `false` | |
| `brute_force.wait_increment` | int | `30` | seconds |
| `brute_force.max_wait` | int | `300` | seconds |
| `password_policy` | str | `length(12)`, no user name, no mail | the engine's syntax |
| `events.expiry_days` | int | `14` | |
| `federation.full_sync` | int | `60` | seconds; what carries a group grant across |
| `federation.cache_lifespan` | int | `3600` | seconds |
| `federation.connect_timeout` | int | `5` | seconds |
| `federation.read_timeout` | int | `10` | seconds |

A relying party is an external party, under `identity.yml relying_parties`; every other client derives:

| Key | Type | What it is |
|---|---|---|
| `protocol` | `saml`, `oidc` | |
| `client_id` | str | issued by the other party |
| `groups` | groups or `all` | required: who may reach it |
| `attributes` | `{name, source}` list | required, may be empty: the party's names, verbatim; `source` a user property or attribute |
| `acs`, `entity_id`, `name_id`, `signed_requests` | SAML only | |
| `redirect_uris` | OIDC only | its secret is the operator's import, `site/relying-party/<name>/client-secret` |

**Slots.** Generated at the first converge: `service/<dir>/admin-password`,
`service/<dir>/directory-manager-password`, `service/<idp>/db-password`, `service/<idp>/admin-password`,
`service/<idp>/bootstrap-password`, `account/<bind>/password`, a client's `oidc-client-secret`,
`host/<member>/join-password`. Minted by the roles: `account/<service>/keytab`, `site/certificate/<name>`,
`person/<login>/certificate`. Bringing an existing realm: import these before the first converge.

**A backup job**, in `jobs.yml`; the source's calendar:

```yaml
directory-backup:
  host: dir1
  description: Back the directory up; the full run stops IPA.
  command: /usr/local/sbin/fundament-ipa-backup
  schedules:
    - {on_calendar: "*-*-* 03:15:00", stale_after: 25h, timeout: 1h, mode: data}
    # Unbounded: a kill halfway leaves IPA stopped, and a hung run shows as an outage first.
    - {on_calendar: "Sun *-*-* 04:30:00", stale_after: 8d, timeout: infinity, mode: full}
```

Mount a dataset at `freeipa_server_backup_dir`, so a lost server leaves its archives.

**Role options a site may set**; every other input is bound:

| Option | Type | Default | What it is |
|---|---|---|---|
| `freeipa_server_backup_dir` | path | `/var/lib/ipa/backup` | where archives land |
| `freeipa_server_backup_retention_days` | int | `30` | when they are pruned |
| `freeipa_server_firewall_zone` | str | `public` | the firewalld zone |
| `freeipa_server_firewall_services` | list | `ssh`, `freeipa-ldap`, `https` | no 636 among them |
| `freeipa_server_ldaps_port` | int | `636` | |
| `freeipa_server_cert_mount` | path | `/etc/ssl/acme` | holds `fullchain.pem`, `server.crt`, `server.key` |
| `freeipa_server_restore_marker` | path | `/var/lib/fundament/ipa-restored-from.json` | outside every path `ipa-restore` writes |
| `ipa_cert_server_profile` | str | `caIPAserviceCert` | FreeIPA's own |
| `ipa_cert_key_size` | int | `2048` | RSA bits |
| `ipa_cert_renew_window_days` | int | `30` | reissue this close to the end |
| `ipa_access_exporter_port` | int | `9105` | must equal the `access-metrics` endpoint |
| `ipa_access_exporter_listen_address` | str | `0.0.0.0` | firewalld decides reach |
| `ipa_access_exporter_ldap_timeout` | int | `10` | seconds; slow is `up=0` |
| `ipa_access_exporter_config_dir` | path | `/etc/fundament-ipa-access-exporter` | holds the bind password |
| `ipa_access_exporter_crl_path` | path | `/var/lib/ipa/pki-ca/publish/MasterCRL.bin` | |
| `ipa_access_exporter_ca_cert_path` | path | `/etc/ipa/ca.crt` | |
| `ipa_access_exporter_ca_probe_timeout` | int | `5` | seconds |
| `ipa_access_exporter_ca_probe_interval` | int | `60` | seconds |
| `keycloak_version`, `keycloak_sha256` | str | the pinned release | change together |
| `keycloak_java_package` | str | `openjdk-21-jre-headless` | |
| `keycloak_data_dir` | path | `/var/lib/keycloak` | |
| `keycloak_log_dir` | path | `/var/log/keycloak` | |
| `keycloak_log_rotate_days` | int | `30` | outlives the events' expiry |
| `keycloak_log_max_size` | str | `100M` | |
| `keycloak_http_port` | int | `8080` | must equal the `http` endpoint |
| `keycloak_db_name`, `keycloak_db_user` | str | `keycloak` | |
| `keycloak_admin_user` | str | `admin` | the permanent admin |
| `keycloak_bootstrap_admin_user` | str | `bootstrap` | must differ from the permanent one |
| `keycloak_bootstrap_env_file` | path | `/etc/default/fundament-idp` | root 0600 |
| `keycloak_federation_cache_policy` | str | `MAX_LIFESPAN` | |
| `keycloak_federation_force_bind_push` | bool | `false` | set on a rotation run |
| `keycloak_passkey_default_action` | bool | `true` | registration asked of a new user |
| `keycloak_interlock_user_page_size` | int | `1000` | a full page warns |
| `keycloak_brute_force_protected` | bool | `true` | master realm too |
| `keycloak_brute_force_quick_login_check_milliseconds` | int | `1000` | |
| `keycloak_brute_force_minimum_quick_login_wait_seconds` | int | `60` | |
| `keycloak_brute_force_max_delta_time_seconds` | int | `43200` | when the failure count resets |
| `keycloak_remember_me` | bool | `false` | |
| `keycloak_sso_session_max_lifespan_remember_me`, `keycloak_sso_session_idle_timeout_remember_me` | int | `0` | |
| `keycloak_events_enabled`, `keycloak_admin_events_enabled` | bool | `true` | |
| `keycloak_admin_events_details_enabled` | bool | `false` | details carry pushed secrets |
| `keycloak_offline_session_max_lifespan_enabled` | bool | `true` | |
| `keycloak_edit_username_allowed` | bool | `false` | the directory owns the uid |
| `keycloak_revoke_refresh_token` | bool | `true` | a replayed refresh revokes the chain |
| `keycloak_refresh_token_max_reuse` | int | `0` | |

## What a site does by hand

- **The realm CA.** After the first converge of the directory, copy `/etc/ipa/ca.crt` to `public/realm-ca.pem`
  and commit it. Until then a member's `identity_client` and an IdP's `ca_trust` are refused.
- **Membership.** `ipa group-add-member`; only an account's structural groups are converged, and a
  person's profile groups once, when `onboard` creates the entry.
- **A person's first password.** `fundament secret get person/<login>/initial-password --print`
  on the operator's terminal, to the person out of band; a reset later is `ipa passwd`.
- **Closing a recovery window** `onboard` opened: `recovery_window` with `window=close`, once the
  person has registered a passkey.
- **Enforcing HBAC.** Back-fill the bound groups, run `ipa hbactest`, then the playbook `hbac_enforce`.
- **A removed rule, hostgroup member or client's hand-made twin.** Binds only add: delete it in the directory.
- **Moving an archive to a restored copy.** `restore_directory` needs the archive and its `.versions` file on the
  server's backup storage. For a part of a site `fundament part pack --site SITE/<part>` selects the
  newest full one, sends it and proves its digest
  ([operate/pack-part.md](operate/pack-part.md)); anywhere else which host holds it and how it
  travels are the site's. The source's pointer file was not ported: the pack prints the
  archive's name with the restore.
- **Rotating a password.** `ipa passwd` for an account; then the slot, then
  `keycloak_federation_force_bind_push` for the IdP's bind.
- **A recovery window** is an authorization decision: authenticate the person out of band before opening one.

## What a controller needs

`freeipa.ansible_freeipa` (the `ipa*` modules), `community.general` from 12.5.0 (`keycloak_*`, the
`keycloak_authentication_v2` module), `community.postgresql` and `ansible.posix` (`firewalld`) are pinned in
`fundament.core`'s `galaxy.yml`. The runner's only collection path is the release's own root
([converge/index.md#hermetic-ansible](converge/index.md#hermetic-ansible)), and the release carries them there
([converge/index.md#what-the-release-carries](converge/index.md#what-the-release-carries)).

The directory host needs the package `ansible-freeipa`, which the role installs, and `openssl` on the host for
`ipa_cert`, which FreeIPA brings.
