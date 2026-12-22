# Secret slots and the site view

*Explanation.*

A **slot** is a secret a catalogue entry declares for the entities it applies to,
with its contract: kind, gate, generator, required, replace, pinned. A **ref** is
the one name of one secret, derived from a slot and one entity
(`host/<host>/ssh-host-key`); the store holds values under refs only. The **gate**
says what phase 0 of a run does when a ref of the run has no value: `stop` stops
the run, `generate` makes the value, `mint` leaves it to the play that creates it.

What the model tells the secret store: which secrets exist (slots), under
which ref each lives, which entities exist, and which refs point at others.
The store side (refs, kinds, gates, generators) is
[../secret-store/index.md](../secret-store/index.md); the schema of the
slot rows is [model/README.md#secret-slots](../../model/README.md#secret-slots).
Derivation is `secret_slots.py`; the view `secret_site.py`.

## Who makes a value, where it goes

| Gate | Kind | Who makes the value | Public half, where committed |
|---|---|---|---|
| `generate` | `text` (`password`, `token`) | the gate of a converge, or the operator's `fundament secret init` | none |
| `generate` | `text` (`wireguard`), `blob` (`ssh-key`, `ssh-ca`), `record` (`x509-ca`) | the gate, or `init`; the operator's `put` where the live key must be kept | `<site>/public/<ref>.pub`, written by the store, committed by the operator |
| `stop` | any | the operator, `fundament secret put --from-file`, or `import` when migrating | only where the slot names a pair generator: written by `put`, committed by the operator |
| `mint` | `record`, `blob` | the play or role that creates it on its target, through `fundament.core.secret_put` | only where the minter derives one (the online signer's certificate) |

Every value lives in the store on the controller, in the provider its ref routes to
(`site.yml` `secrets`, [../secret-store/index.md#routes-and-limits](../secret-store/index.md#routes-and-limits));
a public half lives in the site repository. The gate writes halves into the site
checkout's `public/`, so a converge that generated one leaves a file to commit. A value
is read by a converge whose run holds the ref ([The slots of a run](#the-slots-of-a-run)),
in a role of a host whose scope holds it ([The slots of a host](#the-slots-of-a-host)),
through the secret lookup; the site CA's refs only by `fundament.core.site_ca_sign` in
the controller process ([The site CA](#the-site-ca)). `fundament secret slots` lists
every slot with ref, kind, gate, generator and public file, without opening the store.

## Slots are catalogue data

No slot key is written in Python. A slot has two homes, both catalogue
data read by the store's `parse_slot` plus a namespace `ns`:

- a type's or class's `secrets` block, for slots a mechanism owns;
- the product's `catalogue/slots.yml`, keyed by entity, for the entities no
  catalogue entry owns: host, pool, volume, WireGuard interface,
  BMC, backup repository, provider (per provider type), cloud account,
  estate, OIDC client, portal, relying party, alert receiver (per receiver
  kind), person, account (per kind), command account.

In a `slots.yml` key `{name}` stands for the entity's name. `when` is the
one condition mechanism: it narrows a row to a backend, an active
catalogue entry or an entity attribute (a pool keyed by `file`, a bind
account authenticating by password, a managed host, a person whose login
uses a password, a person in an estate taking automation keys, a delivery parameter
`<delivery>.<param>` switched on). One entity's rows may derive in more
than one namespace (a BMC's login per host, the administrator password
once for the site). Which rows exist, with kind, gate and generator, is
`slots.yml` itself; a query that needs one slot finds it by an attribute of
its row, as `host_keys` finds the host key by its generator
([inventory.md#host-keys](inventory.md#host-keys)).

## Derived refs

`slot_ref` derives one ref per entity a slot applies to:

| Slot on | Namespace | One ref per |
|---|---|---|
| type, `ns: host` | `host/<host>/<key>` | provider host of an active service of the type |
| type, `ns: service` | `service/<service>/<key>` | service of the type |
| class, `ns: host` | `host/<host>/<key>` | host of the class |
| type or class, `ns: site` | `site/<key>` | site, once while the entry is active |
| `slots.yml` entity row | the row's `ns` | entity the row applies to |

Only active entries derive slots
([catalogue.md#blocks-and-the-active-rule](catalogue.md#blocks-and-the-active-rule)):
binding a service or assigning a class is what makes its secrets required.

A ref two entries derive differently (another kind, gate or generator) is
refused at load: one ref, one contract.

No derived ref, pointer owners included, lies above another on whole
segments (`site/backup/offsite` beside `site/backup/offsite/key`): the
store would refuse the second at its first write
([../secret-store/index.md#refs](../secret-store/index.md#refs)), so the
view could never be initialised. The model refuses the pair at load,
naming both refs and where each comes from.

A name that cannot be a ref segment never reaches the store as a
`RefError`: logins share the ref grammar
([people.md#logins](people.md#logins)), and a `RefError` from `slot_ref`
is turned into a problem line of the load, so the view and every query
fail with a `ModelError` naming the entity.

## Entity slots

The per-entity rows of `slots.yml` cover what a renderer delivers for a
model entity: a file-keyed pool's raw key on its host, a LUKS volume's
passphrase, a WireGuard interface's private key (its public half goes to the
site's `public/`,
[../secret-store/index.md#public-halves](../secret-store/index.md#public-halves)),
a backup repository's password and key, a credential per provider of
each provider type (an offsite backup provider of kind `zfs-host` has the quota
probe's key; no other kind of box is probed), the credential of the one alert
receiver of each kind the alerting provider sends through (a bot for `chat`, a token for
`issues`; a mail receiver has none: it sends through the site's relay, whose login, where it has one,
is the relay's own slot; a bot is
[written by a converge](#a-slot-a-converge-writes) or imported), and a
BMC's login on each host whose hardware profile has one,
with the site's BMC administrator password and an optional factory
login. A slot exists only where a reader does
([Who reads a slot](#who-reads-a-slot)): no row derives an ACME provider's account, an
offsite backup provider's admin key, since no role, play or program reads one. A row stays where a step a site documents uses the value or its public half (a WireGuard
interface's key, an external issuer's portal secret), since `put` refuses a ref no slot
derives; the finding lists it and the site acknowledges the line with that use. Further:

- per managed host its SSH host key, generated; per play target its SSH
  host key (the `slots.yml` WHEN key `target`: the host has a `login`) and,
  with a `sudo-password` login, its become password, both imported
  ([inventory.md#host-keys](inventory.md#host-keys));
- per carrier (a host whose site rows run for the play targets behind it) its identity
  `host/<h>/carrier-key`, generated as an `ssh-key`; the operator installs its public half in each
  target login's `authorized_keys` once ([inventory.md#host-keys](inventory.md#host-keys));
- per OIDC gate its session cookie `service/<s>/cookie-secret`, generated, beside the client's secret;
- per `smtp-relay` provider that states a `user` its `site/provider/<name>/password`, imported, never
  generated: the chat server and the alert manager read it, each writes it only into a file of its
  own, never into a configuration or the run's record
  ([operations.md#the-mail-relay](operations.md#the-mail-relay));
- per `mesh` provider its `site/provider/<name>/setup-key` (imported) and, optionally, the
  management API token `site/provider/<name>/token`, in no host's scope;
- per member of a `virt.yml` cluster its cluster key `host/<h>/cluster-key`
  (the `slots.yml` WHEN key `cluster_member`), generated as an
  `ssh-key` of `type: rsa` (4096 bits; an import takes any rsa key of 2048 or
  more, since pvecm makes that file as rsa and an existing member's key is
  imported with `put`): root's identity toward the other members and the
  quorum device, installed as root's `id_rsa` by the cluster role and
  authorized by `admin_keys` on every member and on the device; its public
  half `public/host/<h>/cluster-key.pub` is a committed site file the
  bindings read ([virt.md#virtyml](virt.md#virtyml));
- per Proxmox node that states `subscription: true` its subscription key `host/<h>/proxmox-subscription`
  (the `slots.yml` WHEN key `subscription`), imported: the key as the vendor's shop gives it;
  `fundament.virt.proxmox` sets it and reads the enterprise repository
  ([virt.md#a-subscription](../virt.md#a-subscription));
- per converged host of a hosted-ldap site its LDAP client certificate and key
  `host/<h>/ldap-client`, a record `{certificate, key}` issued in the provider's
  console, imported (WHEN `ldap_client`: a converged host of such a site that does not run
  [without the directory client](people.md#a-host-without-the-directory-client);
  [people.md#a-hosted-directory](people.md#a-hosted-directory)); a host listed in the provider's
  `shared_clients` has none of its own, and the client's one `site/ldap-client/<name>` (the
  same record, `stop`) is pointed at by every host listed ([people.md#a-shared-client](people.md#a-shared-client)); with an external
  issuer every OIDC client secret is imported instead of generated (WHEN `issuer`), each gate's
  and `sso` client's id is imported beside it as `service/<s>/oidc-client-id`
  (`slots.yml` entity `client-id`), and
  an `oidc-issuer` provider with `groups_api: google` has its service account key
  `site/provider/<name>/service-account`, imported, read by the gating hosts; a
  `hosted-ldap` provider has the controller's Admin SDK key `site/provider/<name>/admin-key`
  (imported, optional) and every person `person/<login>/initial-password` (generated, set by
  `identity.onboard`)
  ([idp.md#an-external-issuer](idp.md#an-external-issuer));
- per realm member its one-time join password `host/<h>/join-password`,
  generated (the `slots.yml` WHEN key `realm_member`, a host-row condition:
  the classes implying `directory-client` exist on local sites, which
  derive none). The client reads it as its own slot; the directory's read
  is a consumer relation the server theme adds. The store keeps the value
  after the join; the directory clears the one-time password when it
  issues the keytab, so the stored value works only while an entry is
  armed ([../linux.md#identity_client](../linux.md#identity_client));
- per account of a cloud provider its credential, imported, in place of one
  token per provider; per estate the node login key and the notifier
  credential ([cloud.md](cloud.md)), a bot's
  [written by a converge](#a-slot-a-converge-writes) or imported;
- per confidential OIDC client its secret, held under the consumer's
  service, a portal's under the site, an OIDC relying party's imported
  ([idp.md#derived-flows-and-slots](idp.md#derived-flows-and-slots)).

A rotation's replica pool receives its source pool's encrypted datasets,
so it opens with the source's key: its key slot is a pointer at the
source pool's file key, derived row by row from `slots.yml` (no key name
in Python), and the rotation adds no slot. The pointer passes the owner
check below; the storage side is
[storage.md#backups](storage.md#backups).

## The site CA

The site's authorities side by side, what each signs and who trusts it:
[certificates.md](certificates.md).

Every site has its own CA
([../adr/every-site-has-its-own-ca.md](../adr/every-site-has-its-own-ca.md)) and derives two
site slots for it (`slots.yml` `site-ca`), both generated by the gate; the site commits their
public halves once:

- `site/ca/x509`, a `record` of `key` and `certificate` (PEM) from the `x509-ca` generator:
  an EC P-256 CA, ten years; its public half `public/site/ca/x509.pub` is the CA
  certificate, read at load into `Site.site_ca_cert`;
- `site/ca/ssh`, an ed25519 key from the `ssh-ca` generator; its public half
  `public/site/ca/ssh.pub` is the known_hosts line `@cert-authority * <key>`, read at load
  into `Site.ssh_ca_public` (the key part).

Persons' VPN certificates have a root of their own (`slots.yml` `vpn-ca`): `site/ca/vpn`, a
`record` from the same generator, derived on a site with a vpn segment that takes certificates
([people.md#vpn-identities](people.md#vpn-identities)) or with a `ca` service, its public half
`public/site/ca/vpn.pub`, read at load into `Site.site_ca_vpn`.

The `x509-ca` generator makes a root with path length 1: one intermediate below it. A `ca`
service (step-ca) derives one more slot (`slots.yml` `ca`): `site/ca/intermediate`, a mint
`record` of `key` and `certificate` that `site_ca_sign` kind `intermediate` writes, signed by
the VPN CA, with its public half `public/site/ca/intermediate.pub`, read at load into
`Site.site_ca_intermediate` ([../identity.md](../identity.md#the-online-signer-step_ca)).

The site CA's list of revoked host certificates is the one file of this directory that is
neither a key nor a certificate: `public/site/ca/revoked.txt`, a line per revocation, the serial in
decimal and the time (UTC), written by `fundament ca revoke --host` and nothing else, read at load
into `Site.revoked_host_certificates`. A line that is not that, a serial out of range or named twice
is a load refusal. The controller signs the CRL from it at a run (`site_ca_sign` kind `crl`); it
keeps no other record of what it signed, so a host certificate that is not in the file is not
revoked ([../storage.md#nfs_tls](../storage.md#nfs_tls)).

The approvals CA is no part of this: a site that binds an `approval-broker` derives
`site/ca/approvals` (an Ed25519 key from the `ssh-key` generator, `pinned`, its public half
the bare key line `public/site/ca/approvals.pub`) and `service/<broker>/signing-key` from the
type's `secrets` block ([approvals.md#the-slots](approvals.md#the-slots)).

No host's scope holds a CA's ref, so no lookup renders a CA key. The one reader is
`fundament.core.site_ca_sign`, which signs in the controller process and returns
certificates only ([../core.md#site_ca_sign](../core.md#site_ca_sign)). The site CA is no
realm CA: a site with a directory has both, the realm's for what the directory issues.

A load does not need the two halves: a site that has not committed them loads, and the
bindings that read one refuse their host until it is committed (the appliance's `trust` area,
a `ca` service). The certificates the converge signs read the CA from the store, so the first
converge after the gate made the slots issues them already.

## Product credentials

The product's types and classes declare, as `secrets` blocks, the
credentials of the product's own mechanisms, so no site invents a slot
for one; among them the directory's admin and directory manager passwords,
the dashboards' admin password, the installer's disk passphrase and root
hash (site), the controller's automation key (class `managed`, site) and
the appliance's API pair, root password (a router VM's as a hash, a delivered box's itself),
configuration snapshot and optional firmware subscription (class `firewall`). The rows, each commented with
the specification it comes from, are `catalogue/service-types.yml` and
`catalogue/classes.yml`.

## Person and account slots

- A person on a local site has one login slot, `password`, generated (the
  person must be told it) by the `password` generator in the grouped
  alphabet, since it is typed by hand: 24 characters of
  `abcdefghjkmnpqrstuvwxyz23456789` in groups of four joined by `-`. It is
  the password itself, where the person's `login` uses one
  (`password`, `key+password`). It is in the lookup scope of exactly the
  hosts whose access admits the person (`people.local_passwords`), and
  `local_accounts` sets it there at every converge as its SHA-512 crypt
  hash, made on the controller and never stored
  ([../linux.md#the-password-stays-on-the-controller](../linux.md#the-password-stays-on-the-controller)).
  The store's value is the password on every such host: a `passwd` on a
  host lasts until the next converge, and a rotation is `rm`, then a
  converge.
- A service type may declare a slot with `ns: person` and `{service}` in its
  key: one slot per enabled person and service of the type, in the scope of
  the service's providers (`secret_slots.person_type_refs`). The product's
  `smb` declares `smb-password/{service}`, generated: the SMB account's
  password. No product role reads it; the product has no SMB role. A live
  passdb is imported into it before the first gate (`fundament
  secret put person/<login>/smb-password/<service> --from-file FILE`), and
  the gate generates only what is missing. A `persons: true` type derives no
  second login password.
- A person on a directory site has these slots: the initial
  password, typed by hand and so generated in the grouped alphabet; the
  bundle salt that keeps a rebuilt certificate bundle byte-stable (not
  secret); the certificate set, a `record` of key, certificate and CA
  minted by the certificate delivery, from which PKCS#12 derives. The
  certificate uses the store's `record` kind, not a store kind of its own;
  the store's slot carries no field contract, so the field list is a
  comment on the `slots.yml` row that the delivery and its readers agree
  on.
- On a site with an approval broker every person has `setup-code`, a `record`
  that holds an open invitation and nothing else: `fundament person` writes and
  deletes it, no gate asks for it, no host reads it
  ([approvals.md#the-slots](approvals.md#the-slots)).
- A delivery parameter counts for a person only while the person is
  enabled and the profile switches the delivery on; a parameter switched on
  under a delivery that is off derives nothing. A departed person
  (`enabled: false`) derives no `generate` slot, so the store's generate
  step never fills a first password for someone who left; minted slots
  (the certificate) stay until the retirement removes the person, since a
  revocation reads them. A store still holding a departed person's
  generated values reports them as orphans
  ([../secret-store/index.md#site-view](../secret-store/index.md#site-view)).
- On either backend, a person whose profile switches on the `cloud`
  delivery's `automation_key` parameter and who belongs to an estate taking
  automation keys has `automation-key` and `automation-key-previous`
  (mint, optional). Two slots, not slot generations: one predecessor kept
  while nodes still accept it, said by two fixed refs without a generation
  mechanism in the store. No product role or playbook writes either.
  Membership is by the estate's group: the person's `groups`
  on a local site, the groups the person's profile seeds on a directory
  site; another estate's keys make no slot.
- An account's slots depend on its kind and `auth` (a password for a bind
  account that authenticates by password, a minted keytab for a service
  account using one). A secret-backed auth with no row for the kind is
  refused; `pubkey` or no auth derives no slot. A shared account's
  `known_by` names the group to tell when its password changes; the query
  `people.known_by` exists, and nothing calls it; `person status` and offboarding read the field
  and list the shared passwords the leaver's group knows
  ([people.md#accounts](people.md#accounts)).
- Four mint rows set `replace: true`, so the play that mints them may
  overwrite a present value: `person/<login>/certificate`,
  `site/certificate/<name>`, `site/ca/intermediate` and the appliance's
  `host/<host>/config-snapshot` (class `firewall`). Every other mint slot
  keeps `replace` false: its value changes only after the ref is deleted
  ([../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates)).
- A command account has the caller's SSH key, generated; the account host
  installs its public half with `from=` and the expiry
  ([people.md#command-accounts](people.md#command-accounts)). An account
  no host carries, an inactive `from: site` account among them, derives
  no key slot. The diag agent key is this slot of the `diag-agent`
  account, derived once the site names its callers.

## The disk passphrase

A class flagged `encrypted` must declare the host slot `disk-passphrase`
with the generator `password`; the catalogue load refuses it otherwise. The
default is therefore one passphrase per host: one leaked value must not open
every disk. The operator's break-glass read is `fundament secret get
<ref> --print` on a terminal, or `--to-file`
([../secret-store/cli.md](../secret-store/cli.md)).

## Pointers

A pointer makes an entity's slot resolve to another ref instead of its
own:

- `site.yml` `shared_slots` maps a slot key to one ref; every entity's
  slot of that key points at it. Where no slot derives that ref, the
  model creates the owner, and only under `site/`: an owner in an entity
  namespace must be a slot the site derives already, else the pointer
  check refuses it, so no fleet value lands in a namespace whose
  lifecycle (a person's, a host's) would remove it. A fleet-wide disk passphrase is
  `shared_slots: {disk-passphrase: site/disk-passphrase}`. It shares only
  slots a catalogue type or class declares, never an entity row of
  `slots.yml`: one line must not give every local person one password or
  every command account one key. The catalogue is looked up first: a key
  a type or class declares is shared even where it looks like a row's
  (a site class's host slot `keytab`). Only a key no catalogue entry
  declares and that matches a `slots.yml` row's key (`{name}` standing
  for any slug) is refused naming the row.
- A site class's `shared_slots` maps a slot key to one ref for the hosts that have the class,
  in place of the site's `shared_slots`: the owner is a `site/` ref, created where no slot
  derives it, and joins the list once. Only a key a catalogue type or class declares for a
  host, one some host of the class has; two classes of one host pointing a key at two refs
  are refused.
- An entity's own `secrets: {<key>: <ref>}` (on a host, service, person or
  account) points that entity's slot; it wins over both. It creates no owner.

A host that [runs without the directory client](people.md#a-host-without-the-directory-client)
takes a module signing key other than the fleet's: whoever is root on it reads the private
key. One pair may serve all such hosts of a site, which the class states:
`shared_slots: {dkms-mok-key: site/dev/dkms-mok-key, dkms-mok-cert: site/dev/dkms-mok-cert,
mok-enroll-password: site/dev/mok-enroll-password}`. Nothing refuses a fleet pair that
reaches such a host.

The pointing ref leaves the slot list: the owner is the slot, and a shared
owner joins the list once. One check covers every path: the owner is not
the pointer itself, is no pointer itself, sits on an entity the view knows
(or `site`), is a derived slot or the one a `shared_slots` creates, and is
equal to the pointer's slot but for the key (kind, gate, required,
generator, params, replace, pinned). The last is the rule that a ref two entries
derive differently is refused, applied to owners; the refusal names each
field that differs. Also refused: a pointer key no slot of the entity has,
and a `shared_slots` key no catalogue entry declares at all. A shared key
a declared but not yet active entry owns is admitted, so a site may set it
before its first encrypted host.

## The view

`fundament_model.secret_site.load(site_dir)`, registered under the store's
entry-point group `fundament.secrets.site`, loads the site with the
package's catalogue and returns `SiteView` with:

- `entities`: the names of every namespace, `host`, `service`, `person`
  and `account` (active identity accounts, contributed ones included, and
  the command accounts some host carries, so an inactive one is none); none
  is left unmodelled, so the store checks every namespaced
  ref against the model;
- `slots`: every derived slot, pointing refs excluded;
- `shared`: pointing ref -> owner ref.

The loader runs the derivation as its last check, so a site that loads has
a consistent view. What the store does with it (`check`, `gate`, `init`):
[../secret-store/index.md#site-view](../secret-store/index.md#site-view).

## The slots of a host

`host_slots(site, host)` gives the slots derived for one host, each as
derived and, for a pointer, as resolved: every `host/<host>/` ref, the
`service/<s>/` refs of every service it provides (`providers`), the
`account/<a>/` refs of every command account it carries
(`account_hosts`), the per-person refs of a provided service's `ns: person`
slots, the slots its converge writes (`written_slots`), and what the host's site roles declare as `provider:` or `persons:`
secrets ([site-roles.md#values-from-the-model](site-roles.md#values-from-the-model)).
No other `site/`, `person/` or identity account ref.

The secret lookup reads a ref for a task's host only from this set
([../secret-store/ansible.md#lookup-secret](../secret-store/ansible.md#lookup-secret)),
and every action that hands a ref's value to a host (`secret_file`,
`site_params`) only from the set of the host the bytes land on.
A role that reads another entity's slot (a consumer of a service
credential, a directory server writing `person/` refs) widens it by that
relation in the model (`secret_slots._host_scope`) with the first such
role: by refs or a ref prefix of one entity kind, never a site-wide
wildcard. A role that needs a site-wide slot on a host is a model
decision then, not a widening of the lookup.
The relations so far: the directory server's (the identity accounts, the members' join
passwords, every person's `certificate` and `initial-password`, the last for
`identity.onboard`, which sets it when it creates the person; no other host reads a
person's first password), the IdP's, the alerting
provider's receivers, and a mesh peer's provider: a host that
provides a `mesh-peer` service reads `site/provider/<its provider>/setup-key`,
the setup key it enrols with, and no other slot of any provider (the provider's
management `token` is the controller's); a
zone's host: the one account token
`site/provider/<source>/<account>/token` its cloud source reads; and a
backup host: the key and password `site/backup/<repository>/` of each
restic repository it writes, and its offsite provider's probe key where
its binding probes the quota (`bindings.backup_reads`).

## The slots of a run

`run_slots(site, targets, hubs)` gives the slots a converge of its targets
and hub-only hosts gates, sorted, each pointer resolved to its owner: what
every host of the run reads and its converge writes, plus the slots the
runner itself reads (the automation key: a class slot that states
`read_by: the runner`) and, where the run reaches every installed host,
every `site/` ref but a [written one](#a-slot-a-converge-writes), every `person/` ref
(people are the directory's, not a host's) and the refs of every identity account,
less those only planned hosts read ([inventory.md#planned-hosts](inventory.md#planned-hosts)),
which wait for the installation, and less every required `stop` slot: a value the operator has to bring is
gated only where a host of the run reads it, whichever run it is. A guest segment's portal
secret under an external issuer, which goes onto the appliance by hand, is so asked by no run.
A limited run gates none of the site-wide ones that no host of
it reads: a lookup renders a ref for a host from its own scope alone, so one more would be of
no use to it. A slot only a planned host's converge writes is gated by no run. One
scope for both, so what the gate creates and what a lookup may read
cannot drift apart. A provider slot a controller play reads
(`controller_refs`: the mesh's management token, a cloud account's or the
public zone's token, the hosted directory's admin key) is no site-wide
ref: a converge gates it through a host of the run that reads it, or,
for a `generate` slot such as a deploy key, because the gate makes it.
The handbook's secrets page names those plays as its readers.

It is a derivation from the model, so the runner and the converge's
pre-flight call the same function and compare the results
([../converge/index.md#convergeyml](../converge/index.md#convergeyml)). A
limited run so creates values and public halves for its own hosts only.

## A slot a converge writes

The zuliprc of the alerting provider's chat bot (`site/alerting/<receiver>/bot`) and of each
estate's notifier (`site/estate/<estate>/notifier`) is made by the converge of the chat server
that holds the bot, where that is a chat service of the site: the slot's gate is `mint`
(`slots.yml` WHEN key `chat_server`). Elsewhere it is `stop`, the operator's import.

- **Which server** (`chat.bot_server`). A receiver of kind `chat` with driver `zulip` is on the
  site's one chat service (type `zulip`) by convention; an estate's notifier follows the receiver
  the estate notifies. The receiver's `server` says otherwise: another chat service of the site
  (the load asks for it where there are several), a host name outside the site, or `none`. A
  chat service has one provider.
- **What the writer does** ([../edge.md#zulip](../edge.md#zulip)). It fills an empty slot only. A
  filled slot is left as it is and no bot is made for it; for an empty slot whose bot exists, that
  bot's key is written. A check run writes nothing.
- **What a run asks.** A run that converges neither the writer nor a reader does not gate the
  slot; a hub-only host runs no role, so it neither reads nor writes. A run that converges the
  writer does not ask for the value. A run that converges a reader without the writer asks for it
  as for a `stop` slot, naming the writer (`awaited_slots`, `fundament_run.awaited`).
- **Order.** The writer's tier comes before the reader's, or both are in one: then the writer
  applies its roles before the reader does (`converge_waves`, `fundament_run.waves`), and on one
  host the profile table orders the writing role first. The load refuses a reader in an earlier
  tier than its writer, and hosts that each need at converge a value only another of them writes,
  naming them.

A chat server rebuilt without its dump leaves in the store keys no bot has, and a key renewed in
Zulip does not reach the store: in both cases the operator removes the value
(`fundament secret rm --site <site directory> <ref>`) and converges the chat server.

## Who reads a slot

A slot is read where a role's input holds its ref: a product role's binding (a `Lookup`), the
`secrets` of a site role (`meta/fundament.yml`), a ref a level sets, or a controller play
(`controller_refs`). What no input shows is stated once, as `read_by` on the catalogue row: a
role, which counts while a host of the site runs it, or the runner, a play, a program or a
caller by hand. The check finding for a slot nothing reads is
[findings.md#finding-slot-unread](findings.md#finding-slot-unread); it reads what `derive_all`
derives, the slots of the whole site, never the part-filtered `derive`, and a part gives none:
its site's check judges them, since a part holds some of the site's hosts only. Where a person
slot's reader is still to be designed, its row says so in `read_by` and the finding stays quiet.

## Rotation

What the product offers to replace a stored value, and where it does not. The page that carries
the procedure per slot kind, with the hosts to converge and every hand step, is
[../operate/rotate-secret.md](../operate/rotate-secret.md). The store commands are the
operator's: an agent never runs `fundament secret` (but `slots`), and hands the operator the exact
commands, with the site directory, the ref and what to commit
([../secret-store/index.md#the-agent-boundary](../secret-store/index.md#the-agent-boundary)).
`rm` and `put --replace` ask for the ref typed back on a terminal.

The commands, on a ref that already has a value
([../secret-store/cli.md](../secret-store/cli.md)):

- `fundament secret rm REF`: removes the value and its public file.
- `fundament secret put REF --from-file FILE --replace`: replaces the value, and the
  public half for a slot with a pair generator; refused on a `pinned` slot (exit 2).
- `init` is create-only: refused while the ref has a value, and on a `stop` or `mint`
  slot.
- `put` without `--replace` is create-only: refused while the ref has a value.
- `import` skips a ref that has a value (`exists, skipped`) and refuses a public file
  that differs.
- The gate of a converge fills a `generate` ref only while it is empty.

What a converge does with the new value is the reading role's, and the page says it per slot:

- **The product carries it out** where the role applies a changed value at its next converge
  (a file replaced, a configuration written and a service restarted, an account set from the
  stored value): replace the value, converge the hosts that read it.
- **A hand step** where the role sets the value only at the first install, or the consumer
  keeps its own copy (a LUKS volume's key slots, a pool's key, a repository's keys, a database
  or directory's password, an appliance's web interface). The product changes nothing there;
  the page names the step and where the product holds no description of it.
- **`known_by`** names the group whose members know a shared account's password. No run rotates
  it or tells the group: the model's query `known_by` names the accounts, and the operator
  rotates each and tells the members.

Per gate:

- **`generate`.** `rm`, then `init` or the next converge's gate makes a new value; or
  `put --replace` with one the operator made. Commit `public/` where the slot has a pair.
- **`generate`, pinned.** `site/automation-key`:
  [../linux.md#rotating-the-automation-key](../linux.md#rotating-the-automation-key)
  (add the new public key by hand, `rm`, `put`, commit, converge). `site/ca/approvals`: its
  steps are on the rotation page.
- **`stop`.** `put --replace`, or `rm` then `put`.
- **`mint`.** The play that mints writes a new value: a keytab after `rm` and a converge
  of the directory server (`ipa-getkeytab` voids the old one); a person's certificate
  with `fundament play identity.rotate_certificate` (revokes, then reissues); the
  online signer with `identity.ca_intermediate`, which renews it when due
  ([../identity.md](../identity.md)).

## What a site provides

- The values of its `stop` slots before the gate passes: provider tokens
  and keys, alert receiver credentials (a chat bot's only where
  [no converge writes it](#a-slot-a-converge-writes)), BMC login
  records, the installer's root hash, the appliance's root password (a router VM's as a hash),
  cloud account
  and estate notifier credentials (the notifier's by the same rule), OIDC relying-party secrets, play targets'
  become passwords, wherever the
  entity or the active entry exists. The gate generates the rest. A local
  site's person login passwords are generated, never imported; an SMB
  passdb's passwords are generated unless imported before the first gate.
- A token a third party mints on the controller (a CI runner's registration
  token, minted by the forge for an hour) is a `stop` slot by design:
  the product mints nothing it does not own, and a value that
  cannot be derived from the model is the site's to put, right before the
  run that registers. Nothing in the product fetches it.
- `shared_slots` where it wants one value for many entities, on catalogue
  slot keys only.
- A `secrets:` pointer on an entity that shares a value the catalogue
  derives per entity, at a derived slot of the same shape.
