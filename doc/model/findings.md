# Load problems, findings and run refusals

*Explanation.*

A defect in a site has one of three outcomes: it stops every reader, it is listed while
the site loads, or it stops one run or one host. This page defines the three, the rule
that picks one, every source of findings, and the exit codes. The load stages are
[loading.md#the-stages](loading.md#the-stages); terms: [terms.md](terms.md).

## The three outcomes

- **A load problem** is a problem of load stages 0 to 7: `load_site` collects every one
  and raises them together as one `ModelError`, one line each naming file and entity. No
  reader gets a `Site`: not `fundament check`, the converge, `fundament play`, the secret
  store's site view, nor `fundament doc`. This page says "load problem"; "load refusal"
  and "refused at load" on other pages mean the same.
- **A finding** is a line of stage 8, `Site.findings` (`inventory.check_findings`). The
  site loads and every query answers. `fundament check` lists the findings; the
  pre-flight and the projection read the two sources a run cannot do without (an
  unreachable host, a refused input) through their own functions; `fundament play` reads
  one (a carrier without its key's half). The others refuse nothing.
- **A run refusal** stops one run or one host of a run, against a site that loaded:
  - the pre-flight, `fundament_cli.converge.preflight.check`, run by the action
    `fundament.core.preflight` in phase 0: a target or `hub_only` host in
    `unreachable_targets` or with a refused input, and the run-level checks
    ([../converge/index.md#convergeyml](../converge/index.md#convergeyml)); it stops the
    whole run;
  - a refused input inside the role: the input is required, or the role's guard refuses
    the empty value; it fails that host;
  - the `stop` gate, `Store.gate` through the action `fundament.core.secret_gate` in
    phase 0: a required `stop` slot of the run without a value stops the whole run,
    naming every missing ref
    ([../secret-store/ansible.md#secret_gate](../secret-store/ansible.md#secret_gate));
  - the OS gate, the first task of every tier play, an assert of the host's facts against
    `fundament_os`: it fails that host, the others go on
    ([../converge/index.md#the-os-gate](../converge/index.md#the-os-gate));
  - `fundament play` of the site roles, `site_role_plan` in
    `fundament_cli.converge.play`: a carrier without its key's public half refuses the
    play.

The runner refuses more before any play (the boundary, the release pin, the store, a
host key the probe refuses): [../converge/index.md#the-command](../converge/index.md#the-command).

## Which outcome a defect gets

A defect the model itself needs to be right is a load problem: a shape, a name, a
reference, a value a derivation, a slot, a flow or a check reads. Deriving on from it
would state wrong facts to every reader, so the load stops.

A defect only one host's run needs is a finding on that host: its connection, or an input
of one of its roles. The site stays readable (the secret CLI, `fundament check`, every
query) while one flow or one operator fact is missing, and the pre-flight refuses a run
that targets the host, so no host converges half-bound. The decisions:

- [../adr/missing-required-option-is-a-host-finding.md](../adr/missing-required-option-is-a-host-finding.md):
  a required role option no level sets is a refused input at level `default`, not a load
  problem.
- [../adr/missing-required-type-param-is-a-host-finding.md](../adr/missing-required-type-param-is-a-host-finding.md):
  a required service type param marked `role_only`, which only the role reads, is a
  refused input on every provider when left out; a required param without the marker
  stays a load problem.

A state the site may hold but a reader should see (a grant of every command, an
unauthenticated share, a route nothing uses) is a finding that refuses nothing.

```mermaid
flowchart LR
  d[defect in the site] --> q{does the model read it?}
  q -->|yes| s07[stages 0 to 7] --> lp[load problem: ModelError]
  lp --> all[every reader stops; check exit 2, converge exit 1]
  q -->|"no: one host's connection or input"| s8a[stage 8] --> fh[finding on the host]
  fh --> chk1[check lists it, exit 1]
  fh --> pf[pre-flight refuses a run that targets it, exit 2]
  q -->|"no: a state to see"| s8b[stage 8] --> fl[finding, listed only]
  fl --> chk2[check lists it, exit 1; a converge runs]
  r[the run: a missing stop value, another OS] --> rr[run refusal]
  rr --> gate[stop gate: exit 3]
  rr --> os[OS gate fails the host: exit 1]
```

## The finding sources

`inventory.check_findings` concatenates these, in this order, and drops a line repeated
by text, so one fact a role refuses several inputs for is one line. Each heading below
has a fixed anchor.

<a id="finding-unreachable-host"></a>
### Unreachable host

`inventory.unreachable_targets`: a managed host or play target, not parked, not a device,
no connection derives for (its own ssh denied, its carrier or container node
unreachable). Refused by the pre-flight as a target or `hub_only` host; a limited run
drops such a hub and names it in the summary. Specifics:
[inventory.md#unreachable-hosts](inventory.md#unreachable-hosts).

<a id="finding-refused-input"></a>
### Refused input

`inventory.refused_inputs` over `profile_table.input_refusals`: an input of a converged
host's role that gets no value, because its binding returns a `Refusal`, the option is
required and no level sets it, or a service the host provides leaves out a `role_only`
param (`profile_table.unstated_params`). Refused by the pre-flight; the role refuses it
too. The two values by which a site agrees to a vendor's terms are such inputs when not stated: the
chat server's push value and the `acme` provider's `register_account_and_agree_to_terms`
([../adr/a-vendors-terms-are-agreed-only-by-one-site-value-that-names-both.md](../adr/a-vendors-terms-are-agreed-only-by-one-site-value-that-names-both.md)). Specifics: [inventory.md#refused-inputs](inventory.md#refused-inputs).

<a id="finding-full-root-grant"></a>
### Grant of every command

`people.full_root`: a grant with `commands: [ALL]`, who runs every command as whom on
which hosts. Listed only. [people.md#grants](people.md#grants).

<a id="finding-open-nfs-share"></a>
### Unauthenticated NFS share

`load_storage.open_nfs_shares`: on a site without a directory, an NFS share with
`sec: sys` and no transport security. Listed only; the line adds that `xprtsec: mtls`
closes it.
[storage.md#transport-security](storage.md#transport-security).

<a id="finding-unadmitted-forward"></a>
### Forward no flow admits

`policy.unadmitted_forwards`: a forward limited to a source whose prefixes no allow flow
at the provider's own firewall admits to the forwarded endpoint; where the forwarding host
translates the forward (a hypervisor node, an appliance into a tunnel), the one address
every source arrives as. Listed only.
[services.md#forwards](services.md#forwards).

<a id="finding-idle-peer-route"></a>
### Peer route no flow uses

`policy.idle_peer_routes`: a segment or address an appliance's WireGuard peer routes
that no allow rule of that appliance crosses into. Listed only.
[policy.md#the-appliances-own-inbound-set](policy.md#the-appliances-own-inbound-set).

<a id="finding-tunnel-nat-surplus"></a>
### Tunnel source NAT admits more

`masquerade.tunnel_nat_surplus`: a host port admitting an appliance's tunnel address
where the appliance's passes translated to that address carry senders no flow to the
port gives. Listed only. [policy.md#nat](policy.md#nat).

<a id="finding-carrier-key-missing"></a>
### Carrier without its key's public half

`inventory.carrier_key_findings`: a carrier of a play target whose carrier key's public
half is not in the site. `fundament play` of the site roles refuses its targets.
[site-roles.md#on-a-play-target](site-roles.md#on-a-play-target).

<a id="finding-policy-mode"></a>
### Policy modes

`derived.implicit_findings`: an `implicit_off` name no derived flow carries; an accepted
row whose implicit flow is gone; a declared allow within, or a declared block holding all
of, an applied derived flow; per relation a derived flow not applied in `check`, per kind
a count in `manual`. Listed only. [policy.md#policy-modes](policy.md#policy-modes).
The twin line ("lies within", "equals") ends in what deleting the row does, from the site
re-derived without it (`holders.deletion_effect`): "that changes nothing admitted"; or
"keep X" where deleting it would lose an admission (a host's, an appliance's or its tunnel
source NAT's, a DNAT's, a node tunnel destination, a hub's forward path), naming it; or
what it would only widen; with the implicit flows that render in the row's place.
[policy.md#duplicates-and-coverage](policy.md#duplicates-and-coverage).

<a id="finding-host-key-half-missing"></a>
### Managed host without its host key's half

`inventory.host_key_findings`: a managed, converged host, not parked, whose generated
`ssh-host-key` slot has no public half in the site. Nothing pins the key it presents, and
`fundament.linux.ssh_host_key` does not run there, so its host key delivery is pending. The
line names the command that writes `public/host/<host>/ssh-host-key.pub` and says to commit
it; the next converge installs the key. A binding that needs the half (the agents' service,
a cluster's join) refuses its input with the same line, so the host shows it once and the
pre-flight refuses it as a target. The run's `host key delivery pending` report line is a run
line, not this finding: [../converge/index.md#host-keys](../converge/index.md#host-keys).

<a id="finding-tunnel-nat-unconfigured"></a>
### Tunnel source NAT nothing configures

`masquerade.tunnel_nat_unconfigured`: an appliance whose derived tunnel source NAT rows
its converge leaves out (no `outbound` area, or no role that configures NAT). Listed
only. [policy.md#nat](policy.md#nat).

<a id="finding-entitlement-admits-nobody"></a>
### Right or limits that admit nobody

`entitlements.entitlement_findings`: on a local site, a right or limits an entitlement brings
to a host where no local user is in the entitlement's group. Listed only.
[groups.md](groups.md).

<a id="finding-entitlement-nobody-holds"></a>
### An entitlement nobody holds

`holds.unheld_entitlements`: an entitlement in force, the product's or the site's, whose effect
lands on a converged host, whose group no role holds and of which the model knows no holder: no
account of `identity.yml` or the catalogue lists the group, and on a directory or hosted
directory site the model holds no person's memberships. A profile that lists the group does not
count: it acts once and says nothing of the persons who exist. On a local site the line shows
only for a right read from a sign-in's groups; elsewhere the line above says it per host. Name
the group under [`holds`](groups.md#what-a-role-holds) on a role's row, or, where it is given
person by person on purpose, acknowledge the line with that as the reason
([acknowledged findings](#acknowledged-findings)). Listed only.

<a id="finding-limits-unprivileged-container"></a>
### Limits on an unprivileged container

`entitlements.entitlement_findings`: on any site, limits an entitlement brings to an
unprivileged container, where no process may raise a hard limit over the container's own.
Listed only. [../linux.md#group_limits](../linux.md#group_limits).

<a id="finding-firewall-off"></a>
### Firewall set off

`firewalls.firewall_findings`: a class or host that sets the firewall off on hosts flows
reach, one line per setter with its hosts, the default of `proxmox_firewall` included (a node
is off until the site switches its node level on). The rules the model renders for them are
not enforced. Listed only.
[policy.md#the-firewall-on-the-endpoints](policy.md#the-firewall-on-the-endpoints).

<a id="finding-node-hand-check-missing"></a>
### A switched node without its hand check date

`firewalls.firewall_findings`: a node whose `proxmox_firewall_enable` is `datacenter` or
`node` while `proxmox_firewall_hand_check` holds no date; the role refuses it at converge.
Record the node's read-only check and state its date. Listed only.
[../virt.md#the-hand-check](../virt.md#the-hand-check).

<a id="finding-no-firewall-role"></a>
### No role writes the firewall

`firewalls.firewall_findings`: a converged host flows reach on which no role writes a
firewall (an Incus host); its rendered rules are not enforced, and `policy.lock` leaves them
out. Listed only.
[policy.md#the-firewall-on-the-endpoints](policy.md#the-firewall-on-the-endpoints).

<a id="finding-class-port-surplus"></a>
### Class port surplus

`firewalls.class_port_surplus`: an allow to a class whose ports cover a service port of a
host of the class admits sources the service's own flows do not; one line per flow,
service and port, with the hosts and the sources beyond. Listed only.
[policy.md#the-firewall-on-the-endpoints](policy.md#the-firewall-on-the-endpoints).

<a id="finding-grant-asks-key-only-person"></a>
### Grant that asks a key-only person for a password

`people.passwordless_grants`: on a site without a directory, a grant placed on a converged
host, without `!authenticate` in its options, to a group with a member whose `login` is
`key`: sudo asks that person for a password the person has not got. One line per grant and
person. Listed only. [people.md#grants](people.md#grants).

<a id="finding-approvals-serve-nobody"></a>
### An approval broker that serves nobody

`approvals.approvals_serve_nobody`: on a site with an approval broker, no enabled person
holds approval keys; no service for agents is bound; on a local site, a service for
agents none of whose groups holds an enabled person with approval keys; or a `porter` whose
person is disabled, holds no approval keys or, on a local site, is in none of its groups.
One line per such service. Listed only. [approvals.md#findings](approvals.md#findings).

The next three are `part.part_findings`: what a part's load says of the part against its
site, kept as lines when the two are loaded together.

<a id="finding-part-lacks-service"></a>
### A service of the site a part lacks

A service of the site that a travelling machine reaches there by the site's rendered flows,
and that the part neither holds (by a twin, by a host of its own) nor gets with a travelling
machine that provides it, nor names under `not_needed`. One line per service, naming the
machines. The part does not work without its site until the service is stated under
`services` or named under `not_needed` with the reason. Listed only.
[part.md#services](part.md#services).

<a id="finding-travelling-ssh-unadmitted"></a>
### A travelling machine its site keeps from the part's ssh

A travelling machine whose own firewall, the one its site's rules write, is on and admits a
prefix of the part's `admin-sources` to its sshd by no allow rule. Nobody administering the
part reaches the machine there; the fix is a flow in the site, which converges it. Listed
only. [part.md#travelling-machines](part.md#travelling-machines).

<a id="finding-twin-left-behind"></a>
### What a twin leaves in its site

A twin whose original sets values for a role the twin does not run here (dropped at load,
each named), or holds an attachment on a segment the part lacks (left out). One line each per
twin. Listed only: what is dropped is the site's to keep, and a value the part wants is its
own under `values` or on the service's row. [part.md#twins](part.md#twins).

<a id="finding-part-creates-pack-target"></a>
### A dataset a part creates though its pack is to

`pack.created_targets`: in a part's load, the dataset of a share of `shares` or of a home of
`homes` that the part's `storage` states without `received`, on a node whose converge creates
its datasets (`fundament.virt.container_state_datasets`). Created empty there, it shares no
snapshot with the site's, and the pack refuses whole. One line per share or home: state the
dataset as `received: true`, so that the pack creates it, or, where the part keeps its own,
take the share off `shares` and state it under `storage` `shares` (the login off `homes`). One
the node already created is still destroyed by hand, as the pack's refusal says. Listed only.
[part.md#what-the-pack-sends](part.md#what-the-pack-sends).

<a id="finding-part-not-fresh"></a>
### A part not sent since its site changed

No line of `Site.findings`: what was sent and when is a fact of a run, so `fundament check` adds
it for a part (`fundament_cli.pack.stale`) from the record the part's pack keeps in the part's
run state on this controller, `<state>/pack.json`
([../operate/pack-part.md](../operate/pack-part.md)). One line per home of the part's `homes`,
share of its `shares` that names a dataset and, where the part holds a restored copy of the
directory, the archive, that no pack sent: `never sent`. One line for an archive older than the time within which the
site's job writes a newer full one (the `stale_after` of the `full` schedule of
`fundament-ipa-backup` on the directory server, kept with the record). A record that cannot be
read is one line, and the part is not known to be fresh. The record is one controller's: on
another every line reads `never sent`. Listed only.
[part.md#what-the-pack-sends](part.md#what-the-pack-sends).

<a id="finding-inventory-unpulled"></a>
### Hosts the vulnerability scanner does not pull

`vulns.unpulled_findings`: a host that carries the `inventory-pull` account and that a scanner
(a `prometheus` provider) does not pull: it has no committed host key half (its own or its
hop's; the pull is strict on it and never trusts a key on first use), or the scanner reaches it neither directly, on a segment of its own, through routes
(a segment behind an appliance's WireGuard peer included) or through its gateway host's masquerade (which reaches what a routed segment does), nor through the host's parent, as the controller reaches
a guest (`vulns.pull_path`). One line per host and scanner, with why. The scanner pulls and
scans nothing of it, so no alert stands for it; with no path no flow is derived either. A path in
the model (an address the scanner reaches, or a parent that is pulled itself) or the committed half
(`fundament secret init host/<host>/ssh-host-key`, committed) takes it in. Listed
only. [../observability.md](../observability.md).

<a id="finding-slot-unread"></a>
### Secret slot nothing reads

`slot_reads.unread_slots`: a slot the site derives whose ref no input of a role holds on a host
that is not parked (a product role's binding or a site role's `secrets`), no controller play
reads, and whose row states no reader (`read_by`:
[secrets.md#who-reads-a-slot](secrets.md#who-reads-a-slot)). The line names the slot, what
derives it and what the gate does with it. A required `stop` slot a host of a run holds in its
scope still stops that converge while it has no value; one no host holds is asked by no run, and
its line says so. Bind the role that reads it, drop what derives it, or acknowledge the line with
the reason. Listed only.

<a id="finding-appliance-no-subscription"></a>
### Delivered appliance without business firmware

`slot_reads.unkeyed_appliances`: a delivered appliance (class `firewall`, no `placement`), not
parked, whose site states no `opnsense_converge_firmware_mirror`. `check` reads no secret
store, so the stated mirror is what says that the box takes a subscription key. With a licence:
put the key into `host/<fw>/firmware-subscription` and set the mirror
([../network.md#the-subscription-key](../network.md#the-subscription-key)). A site that stays on
the community firmware for good acknowledges the line with that reason. A mirror stated over an
empty slot is no finding: every run of the appliance's converge says that there is no key.
Listed only.

<a id="finding-planned-service-waits"></a>
### A service only planned hosts provide

`planned.waiting_services`: one line per service type with a service whose providers are all
planned, not installed yet ([hosts.md#the-states](hosts.md#the-states)). What an installed host
needs of that type is not there until one of the providers is installed; the rules for it are
rendered already, so nothing changes at the installation but the service coming up. Not a
failure of a run. Listed only: the line stays open while the site is live in steps and ends when
the host is installed; a site's check is red while a step is outstanding, as meant, and the line
is no entry for `acknowledged.yml` ([below](#acknowledged-findings)).

<a id="finding-planned-backup-waits"></a>
### Backup entries whose source is not installed

`planned.waiting_backups`: one line for the entries an installed host would run against a
source (a pool, a service) on planned hosts alone. The host runs none of them
(`datasets.backups_on`), so its job does not fail every night against a host that is not there;
installing the source host puts them back. Listed only.

<a id="finding-mac-backup-key"></a>
### A Mac's backup waiting for its key

`mac_backup.mac_backup_findings`: one line per enabled person whose `mac_backup` states no `key`,
and, at an `sftp-box` provider, one per person whose row states no `account` (the provider names
it when the sub-account is made; `person invite` refuses until it is stated).
The site delivers the person's backup target in their bundle, the Mac's setup sends the bound
key's public half back in its enrolment request and `fundament person enrol` writes it, so a row
that gets `mac_backup` after the person's setup takes a new invitation. Until the key is in the
model the account at the provider has no key to open it to, and the Mac's first backup waits
([people.md#a-persons-mac-backup](people.md#a-persons-mac-backup),
[../operate/add-person.md](../operate/add-person.md#a-macs-backup)). Not a refusal and not a
failure of a run. Listed only: it ends when the key is written.

<a id="finding-offsite-repository"></a>
### Off-site repository without its host or host key

`backup_plan.offsite_findings`: per host a run reaches and restic repository an entry of it
writes over sftp, one line where the repository states no `known_hosts` line, and one where its
provider's `host` lies under a name reserved for documentation and tests (`.example`,
`.invalid`, `.test`, `example.com`, `example.net`, `example.org`). Where the converge reaches the
repository (a service entry, any entry on engine preserve) a new host's run stops at `backup`, in
phase `storage`: before the host's service, but after its `os`, `access` and `identity` phases, so
on a cloud host after the instance is ordered and billed. A `zfs` or `tree` entry of the kit
converges, and its first scheduled run fails. Fill both before provisioning. The line is per
repository: it shows also where another repository of the host states the same provider's key. The
account, the path and the fields of the provider's kind are load problems when left out or empty.
Not checked: whether a stated line is the key of the stated host. Listed only; a parked or planned
host has no line until a run reaches it.
[../storage.md#backup](../storage.md#backup).

<a id="finding-mac-backup-release"></a>
### A Mac's backup and the pinned pledge

`approvals.mac_backup_release_findings`: one line while the broker's binding states
`client_release` and an enabled person's row has `mac_backup`. That person's bundle carries the
`backup` member. A `pledge` from before the member refuses the whole bundle at setup, and one that
reads it but sends no `backup_key` has its request refused by `fundament person enrol`, the four
keys with it. A release built from the approval tools' commit `352ee842` or later does both.
fundament cannot tell either: the pin is a tag, a digest and a url, and a release names its commit
but no list of the members it reads or sends. So nothing is refused here; the line names the pinned
tag, and the administrator answers it:

1. Get the pinned release's commit: `pledge --version` of that release prints
   `(release <tag>, built from <commit>)`.
2. In a clone of the approval tools: `git merge-base --is-ancestor 352ee842 <commit>`. Exit 0:
   the release sends `backup_key`, and so reads `backup`; acknowledge the line with the commit as
   the reason ([acknowledged findings](#acknowledged-findings)). Exit 1: it does not; pin a release
   that does (`client_release`'s `tag`, `sha256` and `url`) before anyone with `mac_backup` is
   invited. Any other exit: the clone does not have one of the two commits; fetch and ask again.

The line carries the tag, so the next pin makes it news again and the old entry stale. Listed
only.

<a id="finding-key-exchange-release"></a>
### The hybrid key exchange and the pinned pledge

`approvals.key_exchange_release_findings`: one line while the bundle has a `vpn` member, the
VPN server's responder offers the hybrid key exchange (`ike_ml_kem` of its OS) and the broker's
`client_release` is not stated to read `vpn.key_exchange` (`reads_key_exchange`). A `pledge` that
does not read the member refuses the whole bundle, so the bundle leaves it out, and the person's
profile stays classical (X25519) until the pin moves: nobody's setup breaks. fundament cannot tell
what a release reads, as for [the backup](#finding-mac-backup-release): the pin is a tag and a
digest. Pin a release built from the approval tools' commit that reads the member, check it as
that finding does (`pledge --version`, `git merge-base --is-ancestor`), and state
`reads_key_exchange: true`; the bundle then names `hybrid` or `classical`. The pin and the
statement move together. No site's responder offers the hybrid today, so no site has the line;
`reads_key_exchange` alone writes `classical`. The line carries the tag. Listed only.

<a id="finding-tls-crl-release"></a>
### The revoked host certificates and the pinned pledge

`approvals.tls_crl_release_findings`: one line while the site has recorded a revoked host
certificate (`public/site/ca/revoked.txt`) and the broker's `client_release` is not stated to read
the broker's list (`reads_tls_crl`). A `pledge` of an older release answers the list's message with
an error and closes its connection, and a `pact` refuses a bundle with the member, so the broker's
setting `tls_crl` is left out and a pledge and a pact still trust the revoked certificate. Nobody's
setup breaks. fundament cannot tell what a release reads, as for [the backup](#finding-mac-backup-release):
pin a release built from the approval tools' commit `1056218` or later (`pledge --version` names
its commit; `git merge-base --is-ancestor 1056218 <commit>` exits 0) and state
`reads_tls_crl: true`. The line carries the tag. Listed only.

<a id="finding-redundant-value"></a>
### A stated value the base domain derives

`domain.redundant_findings`: a value the site states that equals what `base_domain` derives
([names.md#one-domain](names.md#one-domain)): `realm`, the `users`, `groups`, `admin_email`,
`group_domain` and `zone` of a provider, a captive portal's `origin` and `logout_return`, a proxy's
`nginx_reverse_proxy_index_logout_url` that is the portal's logout return, a person's `mail` that is `<login>@<base domain>` (on a hosted directory: that is `<given>.<family>@<base domain>`) and no delivery needs stated. The line says
`is redundant`, names the key and what derives it. Drop the key and the value follows the base
domain; keep it, with the line acknowledged, where the site means it to stay when the domain
changes. A captive portal's origin that is the portal name over https with a port reads "state
`port` instead". A part's load says nothing: its site does. Listed only.

<a id="finding-unprivileged-directory-client"></a>
### An unprivileged container that runs the hosted directory's client

`hosted.unprivileged_client_findings`: on a hosted-ldap site, a container that is unprivileged
and runs `ldap_client`. A group's number there is the provider's, far above any id a container
maps, and a user namespace accepts only mapped ids in the calls that set a process's groups, so a
login whose groups include one is refused (`initgroups: Invalid argument`). Three ways out: make
it a virtual machine or a privileged container (`unprivileged: false`), take its client away (its
class says `directory_client: none`), or state the whole map in its placement:

```yaml
idmap:
  - {type: uid, inside: 0, outside: 100000, count: 65536}
  - {type: gid, inside: 0, outside: 100000, count: 65536}
  - {type: gid, inside: 165536, outside: 165536, count: 4294801759}
```

A container is not listed where its gid rows leave no gap from 165536 to 4294967294 as identity
rows (inside equal to outside); any other gid row, one that covers less, leaves it listed
([../virt.md#an-id-map](../virt.md#an-id-map)). Listed only.

<a id="finding-rented-vm-attachment"></a>
### A rented VM that holds an attachment on a public segment

`hostnet.rented_vm_attachment_findings`: a `cloud_vm` with `network_managed: false` that holds an
attachment on a segment of role `public`. The provider's address is never a model value: a
placeholder there reaches every reader of the host's addresses (a responder's traffic selectors,
a hub's firewall rule and the firewalls of the hub's guests, the lock). The line names the host,
the interface and the segment. Name the provider-assigned port in `default_route` and state no
attachment and no segment for it. Listed only.
[hosts.md#uplink-and-default-route](hosts.md#uplink-and-default-route).

<a id="finding-unchecked-fetch"></a>
### An artifact fetched with no checksum

`unchecked.unchecked_fetches`: an image row (not of kind `incus-image`) of `virt.yml` whose source is a URL and that states no `sha256`, and a
host whose role fetches with no digest the product or the site holds: the chat server's installer
of a `zulip_version` other than the role's, the remote desktop bundle of a `dcv_server_package_url`,
the GPU driver's installer of another version or URL, the appliance bootstrap script of another
URL, the diagnostics package of a `diag_wheel` with no `diag_wheel_sha256`, and a repository key whose `mesh_peer_key_sha256` or `step_ca_apt_key_sha256` is emptied.
One line per row, or per host and artifact. The site loads and the converge goes on: the task that
fetches prints one warning line saying that the artifact is fetched unchecked and where its checksum
is stated. A checksum that is wrong always stops the task before anything of the artifact is used.
What the product pins itself is never optional and is no finding. State the digest where the line
says; the line is not for `acknowledged.yml` by default.
[../adr/a-missing-checksum-warns-and-is-a-finding-a-wrong-one-stops.md](../adr/a-missing-checksum-warns-and-is-a-finding-a-wrong-one-stops.md).

<a id="finding-relay-without-login"></a>
### A mail relay without a login outside the site's networks

`mail_relay.foreign_relay_findings`: the site's `smtp-relay` provider states no `user` and its host
is a name, or an address outside every segment of the site. A relay is trusted without a login only
where it is the site's own, stated by an address inside one of the site's segments and reached over
the tunnel; a relay elsewhere is reached with a login over TLS, since one that trusts a public
address the provider assigned trusts an address that may go to another tenant. Listed only: no
site's load breaks at a repin. State a `user` over TLS, or the address of the site's own relay.
[operations.md#the-mail-relay](operations.md#the-mail-relay), and the proposed record
[../adr/a-site-states-its-one-mail-relay-and-every-mail-sender-of-the-product-uses-it.md](../adr/a-site-states-its-one-mail-relay-and-every-mail-sender-of-the-product-uses-it.md).

## What `fundament check` prints

`fundament_cli.check.check`, one line each, by prefix:

| Prefix | Stream | What |
|---|---|---|
| `model:` | stderr | a load problem; nothing else is printed |
| `finding:` | stdout | a line of `Site.findings` (the sources above) |
| `finding: policy.lock` | stdout | the lock is missing or differs from the model's rule set (`policy_lock.lock_finding`, [policy.md#policylock](policy.md#policylock)) |
| `finding: policy.proposed.yml` | stdout | the proposed rows differ from the model's (`policy_lock.proposed_finding`, [policy.md#proposed-rows](policy.md#proposed-rows)) |
| `finding: vulnerabilities.yml` | stdout | an entry of `vulnerabilities.yml` past its `until`, `<id> for <targets> expired on <until>` (`vulns.expired_lines`; [../operate/accept-vulnerability.md#when-it-expires](../operate/accept-vulnerability.md#when-it-expires)) |
| `finding: home`, `share`, `the directory archive` | stdout | a part alone: what its file asks for and no pack sent, or an archive its site has renewed since (`pack.stale`, [above](#finding-part-not-fresh)) |
| `role:` | stdout | a problem of the site's own roles: the tree, declaration and surface check ([site-roles.md](site-roles.md)) |
| `release:` | stdout | the `release` pin differs from the installed release ([../converge/index.md#the-release-pin](../converge/index.md#the-release-pin)) |
| `layout:` | stdout | the site's hand-written pages against their fixed layout ([below](#check-layout)) |
| `acknowledged:` | stdout | a line of the kinds above that `acknowledged.yml` names, with its reason ([below](#acknowledged-findings)) |
| `acknowledged.yml:` | stdout | an entry of `acknowledged.yml` no line matches any more |

The two `policy` lines and the `vulnerabilities.yml` line carry the `finding:` prefix but are no
load findings: the loader reads neither policy file and no clock, and no converge refuses on
them. A `role:` line is what the converge
refuses at step 7, a `release:` line what it refuses right after the load.

<a id="check-layout"></a>
A `layout:` line (`fundament_cli.layout.problems`) names a file of the fixed layout (the
site's `README.md`, the pages under `<site>/doc/`) the site lacks, with what the file is for;
a `Makefile` that is missing or differs from the release's text, with the command that prints
it; and, where `secrets-sources.md`
is there, a `stop` slot without a row in it, by ref, and a row that names no slot of the
site. No value is read and no store opened; no converge refuses on them. The layout:
[../operate/site-pages.md#the-fixed-layout](../operate/site-pages.md#the-fixed-layout).
The last line,
on stderr: `check <site>: ok`, `N finding(s)` or `refused (N problem(s))`; where the site
acknowledges a line, `N new, M acknowledged` ([below](#acknowledged-findings)). `fundament doc`
renders the same lines as its `findings.md`. The converge prints none of the listed-only
findings.

## Acknowledged findings

`acknowledged.yml` in the site directory is the site's tracked record of the lines an
administrator has read and accepted for good, each with the reason; a step not done yet (a
planned host's lines) is no entry but an open line. It lets `fundament check` tell news
from what is known; it silences nothing and changes no exit code. The load never reads it (the
layout admits it, as it does `policy.lock`), and the converge and the pre-flight ignore it: a
finding the pre-flight refuses on refuses a run whether acknowledged or not.

```yaml
- finding: "grant ops-root: group ops runs every command as root on lab1"
  reason: "lab1 is the operators' bench; see [the decision](doc/decisions.md#lab1-root)"
  since: 2026-01-05
```

- `finding`: the line's text exactly as `fundament check` prints it, after its prefix
  (`finding: `, `role: `, `release: `, `layout: `). Matching is by that exact text, so a line
  whose wording a release changes is news again, on purpose: the administrator re-reads it.
  Every kind of line can be acknowledged; none carries a value that changes from one run to
  the next. A count in a line (a `policy.lock` difference, a policy mode's `manual` count)
  changes with the model, and the line is news again then. A `model:` line is a load problem,
  never a line to acknowledge.
- `reason`: why the line is accepted, required and not empty; that is the point of the file.
  It is Markdown, one paragraph (line breaks fold into spaces). The handbook renders it; a
  link written relative to the site directory, as in the example above to a heading of the
  site's own decisions page (or its by-hand page) under `doc/`, points at the copy
  `fundament doc` puts under `site/`. The check prints the reason as plain text.
- `since`: a date (`YYYY-MM-DD`), optional.
- `part`: the name of a part of the site (`parts/<part>.yml`), optional. The entry is then a
  line of that part, which has no file of its own: `fundament check` matches it against the
  part's lines alone, and an entry without `part` against the site's. A name that is no part
  of the site is refused.

`fundament check` prints an acknowledged line as `acknowledged: <line> (reason: <reason>)`,
the acknowledged lines first and the new ones after them, so the news stands right above the
summary. An entry no current line matches is stale: one new line `acknowledged.yml: no such
finding any more: <text>` (something was fixed or reworded). The exit stays 1 while any line
exists, acknowledged or not. A file that is not a list, an entry without `finding` or `reason`,
an empty reason, an unknown key, a `since` that is no date or a `finding` written twice
refuses the check: exit 2, one line each on stderr; `fundament doc` refuses the same file.

`fundament check --acknowledge-template` prints the new lines (not the stale ones) as
entries with an empty reason and today's date on stdout, and writes no file. The output is a
start to copy from: the check refuses an entry until its reason is filled in.

The handbook's `findings.md` lists within each source group the new lines first, then the
acknowledged ones with their reasons; stale entries form a group of their own. The start
page counts `N new, M acknowledged`.

## Exit codes by outcome

| Outcome | `fundament check` | `fundament converge` |
|---|---|---|
| nothing found | 0 | 0 when every host passed |
| load problem | 2 | 1 (`the model does not load`); 2 when the child's pre-flight load fails |
| finding, listed only | 1 | runs; the finding changes nothing |
| unreachable host or refused input of a target | 1 | 2, the pre-flight |
| `role:` line | 1 | 2 |
| `release:` line | 1 | 2 |
| `layout:` line | 1 | runs; not checked |
| missing `stop` value | not checked | 3, the gate |
| OS gate | not checked | 1, that host fails |

`fundament check` exits 2 also on a usage error, a missing directory or a malformed
`acknowledged.yml`; an acknowledged line counts as any other. The converge's
full table: [../converge/index.md#exit-codes](../converge/index.md#exit-codes).
