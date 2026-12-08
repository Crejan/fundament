<!-- findings.md -->
# Findings

The findings of the loaded site, as `fundament check` lists them, by what found them; only
some refuse a run. Reading them: Read a finding (`operate/read-findings.md`).

## Hosts no connection reaches

Explained in `model/findings.md#finding-unreachable-host`.

- desk1: the controller reaches no ssh endpoint on it, and it is no container to reach through its node (198.51.100.84: no rule on desk1 admits it; 2001:db8:1:20::84: no rule on desk1 admits it)

## Role inputs without a value

Explained in `model/findings.md#finding-refused-input`.

- host desk1: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key`, adding --from-file and the private key's file; or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host hv1: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key`, adding --from-file and the private key's file; or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host hv1: public/site/automation-key.pub is missing; the installed machines trust the automation key: import or create it, then commit the file to the site
- host hv1: public/site/automation-key.pub is missing; lxc_container bootstraps its guests with the automation key's public half
- host hv2: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key`, adding --from-file and the private key's file; or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host jump: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key`, adding --from-file and the private key's file; or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host quorum: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key`, adding --from-file and the private key's file; or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host store: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key`, adding --from-file and the private key's file; or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site

## Managed hosts without their host key's half

Explained in `model/findings.md#finding-host-key-half-missing`.

- host desk1: public/host/desk1/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/desk1/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/desk1/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host jump: public/host/jump/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/jump/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/jump/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host store: public/host/store/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/store/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/store/ssh-host-key`, then init); commit the file, and the host's next converge installs the key

## Rights or limits that admit nobody

Explained in `model/findings.md#finding-entitlement-admits-nobody`.

- host desk1: entitlement network-admin brings right network-connections, and no local user there is in its group ent-network-admin, so it admits nobody; give a person with an account on desk1 the group in persons.yml
- host desk1: entitlement realtime-use brings limits rtprio 90, nice -20, memlock unlimited, and no local user there is in its group ent-realtime-use, so it admits nobody; give a person with an account on desk1 the group in persons.yml

## Firewall set off

Explained in `model/findings.md#finding-firewall-off`.

- the default of fundament.virt.proxmox_firewall sets the firewall off (fundament.virt.proxmox_firewall.proxmox_firewall_enable none): 2 hosts (hv1, hv2), the rules the model renders for them are not enforced

## Secret slots nothing reads

Explained in `model/findings.md#finding-slot-unread`.

- slot account/media/password (account media): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot host/fw/wireguard-wg0 (wireguard fw/wg0): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot host/probe/wireguard-wg0 (wireguard probe/wg0): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot person/carol/smb-password/smbfiles (service type smb service smbfiles): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot person/dave/smb-password/smbfiles (service type smb service smbfiles): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot service/cloud-license/isv-settings (service type dcv-license): nothing on this site reads it, and no run asks for a value; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot service/cloud-license/license-file (service type dcv-license): nothing on this site reads it, and no run asks for a value; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot site/provider/far-box/probe-key (provider far-box): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it

## Delivered appliances without business firmware

Explained in `model/findings.md#finding-appliance-no-subscription`.

- slot host/fw/firmware-subscription (class firewall): without a business key this delivered appliance runs the community firmware, and the site states no fundament.network.opnsense_converge.opnsense_converge_firmware_mirror: put the key into the slot and set the vendor's business mirror on the host, or acknowledge the line where the community firmware is accepted for good

## Off-site repositories without their host or host key

Explained in `model/findings.md#finding-offsite-repository`.

- host hv1: repository far (backup family): provider far-box states host far.example.net, a documentation or example name; state the provider's host in site.yml providers.far-box.host
- host hv1: repository far (backup family): states no known_hosts line; the converge pins only the lines repositories state, and ssh refuses a host without one; record the provider's host key line in backups.yml repositories.far.known_hosts

## policy.lock and proposed rows

Explained in `model/findings.md#what-fundament-check-prints`; in depth: `model/policy.md#policylock`.

- policy.lock is missing; `fundament flows --baseline` writes it, and every change of the applied rules shows in it from then on

## The site's hand-written pages

Explained in `model/findings.md#what-fundament-check-prints`; in depth: `operate/site-pages.md#the-fixed-layout`.

- doc/handover.md is missing: contacts, contracts, costs, the store custodian, physical facts, where controller state and the store key live (operate/site-pages.md#the-fixed-layout)
- doc/by-hand.md is missing: what is done by hand, outside any run (operate/site-pages.md#the-fixed-layout)
- doc/decisions.md is missing: the site's dated decisions (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md is missing: per slot where its value comes from, no values (operate/site-pages.md#the-fixed-layout)
<!-- index.md -->
# example-two: the site handbook

An invented second lab, independent of `example`, run by its own administrator. Two hypervisors and a storage server stand in its room; its own CA signs the hosts' certificates, a mesh overlay from the provider `overlay` connects the members, and backups go to the remote ZFS host `far-box`. It runs the directory, file shares, desktops and monitoring under example.net.

Generated by `fundament doc` from the model: change the model and build again, never this
page. What only a person knows is in [the site's own pages](#the-sites-own-pages).

## Start here

- **Taking the site over:** [reaching the site](reach.md), then [operations](operations.md) and
  [findings](findings.md).
- **Using the site:** the user guide is a tree of its own, built with
  `fundament doc --site example-two --audience users`; Publish the user guide of a site (`operate/publish-user-guide.md`).
- **Changing the site, as a person or an agent:** start at The change loop and the task map (`operate/index.md`); look in
  [the site's own catalogue](site-catalogue.md) and in
  [the product's](reference/catalogue/index.md) before designing anything new.

| | |
|---|---|
| Realm | EXAMPLE.NET |
| Domain | example.net |
| Accounts | local: people become local users on each host (words of this page: the terms page) |
| Release | 0.6, pinned in `site.yml` ([operations](operations.md#the-release-pin)) |

## This tree

| Page | |
|---|---|
| [Where is what](where.md) | every web address, entry point and host name, with who may pass |
| [Reaching the site](reach.md) | how an administrator gets in, and what the model does not show |
| [Hosts](hosts/index.md) | 12 hosts |
| [Network](network/index.md) | 8 segments |
| [Services](services.md) | 19 services |
| [Flows](flows/index.md) | 29 flows |
| [Secrets](secrets.md) | 47 slots |
| [Operations](operations.md) | converge and play commands |
| [Providers](providers.md) | 3 providers: the outside parties `site.yml` names |
| [Storage](storage.md) | 2 pools, 3 datasets, 3 shares, 1 backup |
| [People](people.md) | 2 persons |
| [Findings](findings.md) | 31 findings |
| [Catalogue](reference/catalogue/index.md) | what the release ships: classes, service types, profiles, roles |

## Hosts by converge tier

A whole converge runs the tiers in this order; each host's command is on
[operations](operations.md). The groups from "play target" on are no tier: hosts a converge does not run.

### appliance

Hosts of kind appliance, the network's firewall and router.

| Host | Kind | Classes |
|---|---|---|
| [core](hosts/core.md) | appliance |  |
| [fw](hosts/fw.md) | appliance | firewall |

### hypervisor

Hosts that carry guests (containers and virtual machines); the derived reboot order leaves them out.

| Host | Kind | Classes |
|---|---|---|
| [hv1](hosts/hv1.md) | machine | hypervisor |
| [hv2](hosts/hv2.md) | machine | hypervisor |

### storage

Hosts that provide file shares and other storage services.

| Host | Kind | Classes |
|---|---|---|
| [store](hosts/store.md) | container | file-server |

### shared

Hosts that provide a service to others and belong to no other tier.

| Host | Kind | Classes |
|---|---|---|
| [jump](hosts/jump.md) | container | bastion |
| [quorum](hosts/quorum.md) | container | managed |

### client

Hosts that provide only their own agents (ssh, metrics, log source).

| Host | Kind | Classes |
|---|---|---|
| [desk1](hosts/desk1.md) | machine | family-desk |

### play target

Hosts no converge runs; a play reaches them with their own login.

| Host | Kind | Classes |
|---|---|---|
| [lab1](hosts/lab1.md) | machine |  |

### not converged

Hosts no run reaches: devices, or hosts without the class `managed`.

| Host | Kind | Classes |
|---|---|---|
| [probe](hosts/probe.md) | machine |  |
| [rlm](hosts/rlm.md) | device |  |
| [ups1](hosts/ups1.md) | device |  |

## Services

| Service | Type | On |
|---|---|---|
| [chat](services.md#service-chat) | chat | [store](hosts/store.md) |
| [cloud-license](services.md#service-cloud-license) | dcv-license | [rlm](hosts/rlm.md) |
| [cloud-names](services.md#service-cloud-names) | dns-zone | [hv2](hosts/hv2.md) |
| [dhcp](services.md#service-dhcp) | dhcp | [fw](hosts/fw.md) |
| [ike](services.md#service-ike) | ikev2 | [fw](hosts/fw.md) |
| [jump-seat](services.md#service-jump-seat) | dcv | [jump](hosts/jump.md) |
| [lab-names](services.md#service-lab-names) | dns-zone | [hv2](hosts/hv2.md) |
| [logs](services.md#service-logs) | syslog | [hv1](hosts/hv1.md) |
| [mesh](services.md#service-mesh) | mesh-peer | [hv1](hosts/hv1.md) |
| [netboot](services.md#service-netboot) | pxe | [hv1](hosts/hv1.md) |
| [nfsfiles](services.md#service-nfsfiles) | nfs | [store](hosts/store.md) |
| [portal-login](services.md#service-portal-login) | http-app | [fw](hosts/fw.md) |
| [quorum](services.md#service-quorum) | qnetd | [quorum](hosts/quorum.md) |
| [resolver](services.md#service-resolver) | dns | [hv1](hosts/hv1.md) |
| [signer](services.md#service-signer) | ca | [hv2](hosts/hv2.md) |
| [smbfiles](services.md#service-smbfiles) | smb | [store](hosts/store.md) |
| [spoke-metrics](services.md#service-spoke-metrics) | http-app | [probe](hosts/probe.md) |
| [sshd](services.md#service-sshd) | ssh | [desk1](hosts/desk1.md), [hv1](hosts/hv1.md), [hv2](hosts/hv2.md), [jump](hosts/jump.md), [quorum](hosts/quorum.md), [store](hosts/store.md) |
| [time](services.md#service-time) | ntp | [hv1](hosts/hv1.md) |

## People

- Accounts: persons 2, identity groups 5, backend local: [people](people.md).
- Who logs in where and with which grants: [people](people.md#who-logs-in-where).
- Entitlements in force, with their group and what they bring:
    - network-admin (ent-network-admin): right network-connections
    - realtime-use (ent-realtime-use): limits rtprio 90, nice -20, memlock unlimited
- Root: break-glass login for [carol](people.md#person-carol); who runs commands as root, per host: [people](people.md#root).

## Findings

31 findings, as `fundament check` lists them: [findings](findings.md).

## The site's own pages

Kept by hand in the site directory; a missing one is a gap in the handover.

| Page | What |
|---|---|
| [README.md](site/README.md) | What the site is, its basic commands, where things are and where state lives instead |
| doc/handover.md: missing | Contacts, contracts, costs, the store custodian, physical facts, where controller state and the store key live |
| doc/by-hand.md: missing | What is done by hand, outside any run |
| doc/decisions.md: missing | The site's dated decisions |
| doc/secrets-sources.md: missing | Per slot where its value comes from, no values |

## The operations guide

Start at The change loop and the task map (`operate/index.md`): the change loop, who does which step, and the task map. One page per
task:

- Add a host of an existing class (`operate/add-host.md`)
- Add a service to a host (`operate/add-service.md`)
- Open a flow (`operate/open-flow.md`)
- Switch on a node's firewall (`operate/switch-node-firewall.md`)
- Take a node to a venue (`operate/take-node-to-venue.md`)
- Add a person (`operate/add-person.md`)
- Offboard a person (`operate/offboard-person.md`)
- Run a host without the directory client; give or take root there (`operate/host-without-directory-client.md`)
- Rotate a secret (`operate/rotate-secret.md`)
- Move the release pin (`operate/repin.md`)
- Read a finding (`operate/read-findings.md`)
- See which hosts are in sync (`operate/site-overview.md`)
- Accept a known vulnerability (`operate/accept-vulnerability.md`)
- A converge failed (`operate/failed-converge.md`)
- Replace or reinstall a host (`operate/replace-host.md`)
- Set up a controller (`operate/new-controller.md`)
- Install the pinned release (`operate/install-release.md`)
- First install of a site (`operate/first-install.md`)
- Take over a hand-made appliance (`operate/appliance-takeover.md`)
- Keep the appliance's firmware current (`operate/appliance-firmware.md`)
- Review the mesh account (`operate/review-mesh.md`)
- Restore from a backup (`operate/restore.md`)
- Build or change a site's structure (`operate/build-site.md`); look in [the catalogue](reference/catalogue/index.md) first
- Describe a part of a site that travels (`operate/describe-part.md`)
- Build a part of a site at home (`operate/build-part.md`)
- Pack a part of a site before departure (`operate/pack-part.md`)
- Write the site's own pages (`operate/site-pages.md`)
- Publish the user guide of a site (`operate/publish-user-guide.md`)
<!-- operations.md -->
# Operations

The commands that run this site, from the model. Every command names the
site as `--site <site-dir>`, `<site-dir>` being this site's directory, `example-two` below:
run from the directory that holds it, or leave the option out inside it. Every run is `--check` first. When one fails: A converge failed (`operate/failed-converge.md`). How an administrator gets in at all:
[reaching the site](reach.md).

## Converge

The whole site, every tier in order:

```
fundament converge --site example-two --check
fundament converge --site example-two
```

One host, with the hubs whose data includes it ("Refreshes": the run converges them too,
unless `--no-hubs`; "Not refreshed": hubs no converge reaches, which take the change from their
own play). A `--limit` also takes a class.

| Host | Tier | Command | Refreshes | Not refreshed |
|---|---|---|---|---|
| [hv1](hosts/hv1.md) | hypervisor | `fundament converge --site example-two --limit hv1` |  | [fw](hosts/fw.md) (dhcp, router) |
| [hv2](hosts/hv2.md) | hypervisor | `fundament converge --site example-two --limit hv2` | [hv1](hosts/hv1.md) (dns) | [fw](hosts/fw.md) (dhcp, router) |
| [store](hosts/store.md) | storage | `fundament converge --site example-two --limit store` |  | [fw](hosts/fw.md) (dhcp, router) |
| [jump](hosts/jump.md) | shared | `fundament converge --site example-two --limit jump` |  | [fw](hosts/fw.md) (dhcp, router) |
| [quorum](hosts/quorum.md) | shared | `fundament converge --site example-two --limit quorum` | [hv1](hosts/hv1.md) (dns) | [fw](hosts/fw.md) (dhcp, router) |
| [desk1](hosts/desk1.md) | client | `fundament converge --site example-two --limit desk1` |  | [fw](hosts/fw.md) (dhcp, router) |

A run refuses these hosts as targets until the model gives them a connection:

- desk1: the controller reaches no ssh endpoint on it, and it is no container to reach through its node (198.51.100.84: no rule on desk1 admits it; 2001:db8:1:20::84: no rule on desk1 admits it)

No run reaches [probe](hosts/probe.md), [rlm](hosts/rlm.md), [ups1](hosts/ups1.md): parked, planned, a device, or without the `managed` class.

## Plays outside the converge

**The appliance [fw](hosts/fw.md).** No converge touches it; its policy comes from its own play.
It is not disposable: the play refuses to write it without
`-e opnsense_converge_target_confirmed=fw`, the confirmation below.
Taking over a running one: Take over a hand-made appliance (`operate/appliance-takeover.md`).

```
fundament play --site example-two network.opnsense_converge -e fundament_firewall=fw --check
fundament play --site example-two network.opnsense_converge -e fundament_firewall=fw -e opnsense_converge_target_confirmed=fw
```

Its other plays, each run with `--check` first:

| Playbook | Kind | What it does | Command |
|---|---|---|---|
| network.vpn_list | lifecycle | The online signer's valid certificates, the revocation list each appliance and Linux responder holds, and the listed persons' groups, asked now. | `fundament play --site example-two network.vpn_list` |

## Playbooks

The playbooks that apply to this site, as `fundament play --list` names them: one whose roles
a host of the site carries, one that targets the providers of a service type the site has, one
that acts on the site CA or a hosted directory where the site has it, and another
controller-side one of a collection the site runs. Each runs as
`fundament play --site example-two <playbook> -e ...` with what its collection's page names.

### Build or install

| Playbook | What it does |
|---|---|
| enroll.enroll | One-time setup of a machine after its install, before its first converge: disarm, interface names, the install passphrase replaced by the host's, the TPM binding, the MOK import. |
| enroll.pxe_install | Arm one host for an autoinstall on its next network boot; the flag stays until enroll or pxe_disarm. |
| linux.mok_enroll | Queue the MOK import of one host; a reboot through MokManager follows by hand. |
| storage.setup_zfs_pool | Creates one declared pool: never part of a converge. |

### Converge

| Playbook | What it does |
|---|---|
| linux.site_roles | Runs the site roles of one play target on its carrier, against the target over ssh. |
| network.opnsense_converge | The appliance's policy from the model. |

### Lifecycle

| Playbook | What it does |
|---|---|
| enroll.pxe_disarm | Remove a host's armed files and per-host user-data; the same tasks enroll runs first. |
| identity.ca_intermediate | Mint or renew the online signer on the controller and write its certificate's public half. |
| identity.ca_revoke | Revoke at the online signer, one serial or every certificate still valid of a person, and on the appliances and Linux responders in the same run: the revocation list onto them, the person's tunnels ended. |
| identity.offboard | Ends what a person holds, at every holder the site has that a task file can end. |
| identity.person_status | What a person still holds, asked of every holder of the site that can be asked. |
| network.mesh_inventory | A read-only inventory of the mesh provider's account. |
| network.vpn_groups | One person's groups at the holder of the memberships, stated as `vpn_member_of`; the enrolment asks it before anything is signed. |
| network.vpn_list | The online signer's valid certificates, the revocation list each appliance and Linux responder holds, and the listed persons' groups, asked now. |
| network.vpn_sign | Has the online signer sign one person's VPN request, for the identities the model names: the request in base64 DER (`csr`), the identities space separated (`names`). |
| storage.empty_scratch | Empties one person's scratch directory on every server of a scratch share, keeping the directory. |
| storage.nfs_crl | Signs the site CA's CRL of the revoked host certificates anew and takes it to every NFS-over-TLS host, without a converge. |

## The release pin

The site is written against release 0.6, stated as `release:` in `site.yml`. Every
command refuses another major.minor. Moving it: Move the release pin (`operate/repin.md`).

## The rule set and policy.lock

`fundament flows --site example-two` compares `policy.lock` with the rules the model
gives; `fundament flows --site example-two --apply` accepts them after review.
Now:

- policy.lock is missing; `fundament flows --baseline` writes it, and every change of the applied rules shows in it from then on
<!-- providers.md -->
# Providers

The outside parties the site's `site.yml` names under `providers`: a public DNS zone, a
certificate authority, a cloud, web hosting, an off-site backup box. No credential is here;
each one's secrets are slots on [secrets](secrets.md).

| Provider | Type | Settings |
|---|---|---|
| far-box | offsite-backup | kind zfs-host; host far.example.net; admin_login admin; dataset backups; snapshot_ttl 30d; accounts site |
| nimbus | cloud | driver verda; accounts lookup; image_prefix _nb_ |
| overlay | mesh | driver netbird; management https://mesh.example.net; dns domain |
<!-- reach.md -->
# Reaching the site

How an administrator gets in, from the model: where the controller sits and what the rules
admit it to, the VPNs, the entries from outside and the appliance's console. Then, plainly,
what the model does not show. The names to type: [where is what](where.md).

## The controller

The converge runs from segment [admin](network/admin.md) (`site.yml` `controller`), prefixes
198.51.100.0/26, 2001:db8:1:10::/64. Each run reaches its hosts this way:

| How | Hosts | Which |
|---|---|---|
| ssh, directly | 4 | [hv1](hosts/hv1.md), [hv2](hosts/hv2.md), [lab1](hosts/lab1.md), [quorum](hosts/quorum.md) |
| `pct` on node [hv1](hosts/hv1.md) | 2 | [jump](hosts/jump.md), [store](hosts/store.md) |
| refused, see the finding | 1 | [desk1](hosts/desk1.md) |

What the rules admit from there, by the hosts' classes and the ports their services answer
on:

| Classes | Hosts | Ports |
|---|---|---|
| firewall | [fw](hosts/fw.md) | udp/67 |
| hypervisor | [hv2](hosts/hv2.md) | tcp/22, tcp/53, udp/53, tcp/443 |
| hypervisor | [hv1](hosts/hv1.md) | tcp/22, tcp/53, udp/53, udp/67, udp/69, udp/123, tcp/514, udp/4011, tcp/6514, tcp/8080, udp/50000-50100, udp/51820 |
| machine | [probe](hosts/probe.md) | tcp/9100 |
| managed | [quorum](hosts/quorum.md) | tcp/22, tcp/5403 |

## VPN

### remote

| | |
|---|---|
| Pool | [remote](network/remote.md) |
| Terminated on | [fw](hosts/fw.md), wireguard |
| A client dials | vpn.example.net, udp, port not stated |
| Who may connect | group [family](people.md#identity-family): [carol](people.md#person-carol), [dave](people.md#person-dave) |

No flow admits its clients to any service.

### roam

| | |
|---|---|
| Pool | [roam](network/roam.md) |
| Terminated on | [fw](hosts/fw.md), ipsec |
| A client dials | vpn.example.net, udp/500, udp/4500 |
| Who may connect | group [family](people.md#identity-family): [carol](people.md#person-carol), [dave](people.md#person-dave) |

What its clients may reach:

| Classes | Hosts | Ports |
|---|---|---|
| file-server | [store](hosts/store.md) | tcp/445 |
| hypervisor | [hv2](hosts/hv2.md) | tcp/443 |
| hypervisor | [hv1](hosts/hv1.md) | tcp/53, udp/53 |

### Mesh overlay

The hosts that are peers of a mesh the provider runs; a peer that routes for segments carries
the mesh's clients onto them.

| Host | Service | Provider | Routes for |
|---|---|---|---|
| [hv1](hosts/hv1.md) | [mesh](services.md#service-mesh) | overlay | [admin](network/admin.md) |

## Entries from outside a service's segment

Forwards (a port on another host's address) and exposures (an address of the service's own on
a public segment).

| Service | Endpoint | Port | Entered at | Segment | Who may come | Provider |
|---|---|---|---|---|---|---|
| [cloud-license](services.md#service-cloud-license) | rlm | tcp/5053 | [probe](hosts/probe.md): 192.0.2.74 | [remote](network/remote.md) (vpn) | anyone | [rlm](hosts/rlm.md) |
| [cloud-license](services.md#service-cloud-license) | isv | tcp/5054 | [probe](hosts/probe.md): 192.0.2.74 | [remote](network/remote.md) (vpn) | anyone | [rlm](hosts/rlm.md) |
| [portal-login](services.md#service-portal-login) | https | tcp/443 | [fw](hosts/fw.md): 198.51.100.129 | [guest](network/guest.md) (guest) | anyone | [fw](hosts/fw.md) |

## What the model does not show

- One controller location is modelled, not a machine: which machine it is, where its state and the store key live, and a second administrator's controller are not in the model.
- No path from the controller to desk1: the controller reaches no ssh endpoint on it, and it is no container to reach through its node (198.51.100.84: no rule on desk1 admits it; 2001:db8:1:20::84: no rule on desk1 admits it) (the finding kind unreachable-host).
- Who joins the mesh overlay, and with which address, is decided in the mesh provider's own management, not in the model.
- VPN pool [remote](network/remote.md): no flow admits its clients to any service.
- No ssh entry from outside is modelled (no forward or exposure of an ssh endpoint): from outside, an administrator comes in over a VPN or not at all.
- The appliance [core](hosts/core.md) has no management service in the model (a `firewall-gui` service): where its console answers is not stated.
- The appliance [fw](hosts/fw.md) has no management service in the model (a `firewall-gui` service): where its console answers is not stated.

What only a person knows (where the controller's state and the store key live, who holds the
store key, the contacts): the site's `doc/handover.md`, which this site does not have yet; see Write the site's own pages (`operate/site-pages.md`).
<!-- secrets.md -->
# Secrets

Every slot of the site, as `fundament secret slots --site example-two` lists it; the store was not
opened and no value is read. A `stop` slot's value comes from outside, by hand, from the
source the site's `doc/secrets-sources.md` states; `generate` and `mint` slots are filled by
the store or a play, unless the site states a source for one there too (a value it imported,
a host key adopted from a live host): that row names both. "Read by" names the hosts whose
run renders the slot and the plays (`fundament play`) that read it on the controller; "every
converge" is a site-wide slot each run checks; empty: the model names no reader. Words such
as slot, ref and gate: the terms page. Rotating one: Rotate a secret (`operate/rotate-secret.md`).

The site has no `doc/secrets-sources.md`: no `stop` slot states its source.

## stop

Where a run finds no value: the run stops: the value comes from outside, by hand.

| Ref | Kind | Required | Read by | Source |
|---|---|---|---|---|
| `host/desk1/dkms-mok-cert` | blob | yes | [desk1](hosts/desk1.md) | no source stated |
| `host/desk1/dkms-mok-key` | blob | yes | [desk1](hosts/desk1.md) | no source stated |
| `host/fw/firmware-subscription` | text | no | [fw](hosts/fw.md) | no source stated |
| `host/fw/root-password` | text | yes | [fw](hosts/fw.md) | no source stated |
| `host/hv1/bmc-login` | record | yes | [hv1](hosts/hv1.md) | no source stated |
| `host/hv2/bmc-login` | record | yes | [hv2](hosts/hv2.md) | no source stated |
| `host/lab1/become-password` | text | yes | [lab1](hosts/lab1.md) | no source stated |
| `host/lab1/ssh-host-key` | text | yes | [lab1](hosts/lab1.md) | no source stated |
| `host/probe/bmc-login` | record | yes | [probe](hosts/probe.md) | no source stated |
| `service/cloud-license/isv-settings` | blob | yes | [rlm](hosts/rlm.md) | no source stated |
| `service/cloud-license/license-file` | blob | yes | [rlm](hosts/rlm.md) | no source stated |
| `service/netboot/install-root-hash` | hash | yes | [hv1](hosts/hv1.md) | no source stated |
| `site/bmc/factory` | text | no | every converge | no source stated |
| `site/provider/nimbus/lookup/token` | text | yes | [hv2](hosts/hv2.md), `cloud.list_cloud_bases` | no source stated |
| `site/provider/overlay/setup-key` | text | yes | [hv1](hosts/hv1.md) | no source stated |
| `site/provider/overlay/token` | text | no | `network.mesh_inventory` | no source stated |

## generate

Where a run finds no value: the store makes the value.

| Ref | Kind | Generator | Required | Public half | Read by |
|---|---|---|---|---|---|
| `account/media/password` | text | password | yes |  | every converge |
| `host/desk1/mok-enroll-password` | text | password | yes |  | [desk1](hosts/desk1.md) |
| `host/desk1/ssh-host-key` | blob | ssh-key | yes | `public/host/desk1/ssh-host-key.pub` missing | [desk1](hosts/desk1.md) |
| `host/fw/api-key` | text | token | yes |  | [fw](hosts/fw.md) |
| `host/fw/api-secret` | text | token | yes |  | [fw](hosts/fw.md) |
| `host/fw/wireguard-wg0` | text | wireguard | yes | `public/host/fw/wireguard-wg0.pub` committed | [fw](hosts/fw.md) |
| `host/hv1/bmc-admin-password` | text | password | yes |  | [hv1](hosts/hv1.md) |
| `host/hv1/cluster-key` | blob | ssh-key | yes | `public/host/hv1/cluster-key.pub` committed | [hv1](hosts/hv1.md) |
| `host/hv1/ssh-host-key` | blob | ssh-key | yes | `public/host/hv1/ssh-host-key.pub` committed | [hv1](hosts/hv1.md) |
| `host/hv2/bmc-admin-password` | text | password | yes |  | [hv2](hosts/hv2.md) |
| `host/hv2/cluster-key` | blob | ssh-key | yes | `public/host/hv2/cluster-key.pub` committed | [hv2](hosts/hv2.md) |
| `host/hv2/ssh-host-key` | blob | ssh-key | yes | `public/host/hv2/ssh-host-key.pub` committed | [hv2](hosts/hv2.md) |
| `host/jump/ssh-host-key` | blob | ssh-key | yes | `public/host/jump/ssh-host-key.pub` missing | [hv1](hosts/hv1.md), [jump](hosts/jump.md) |
| `host/probe/bmc-admin-password` | text | password | yes |  | [probe](hosts/probe.md) |
| `host/probe/wireguard-wg0` | text | wireguard | yes | `public/host/probe/wireguard-wg0.pub` committed | [probe](hosts/probe.md) |
| `host/quorum/ssh-host-key` | blob | ssh-key | yes | `public/host/quorum/ssh-host-key.pub` committed | [hv1](hosts/hv1.md), [quorum](hosts/quorum.md) |
| `host/store/ssh-host-key` | blob | ssh-key | yes | `public/host/store/ssh-host-key.pub` missing | [hv1](hosts/hv1.md), [store](hosts/store.md) |
| `person/carol/password` | text | password | yes |  | [desk1](hosts/desk1.md), [hv1](hosts/hv1.md), [hv2](hosts/hv2.md), [jump](hosts/jump.md), [quorum](hosts/quorum.md), [store](hosts/store.md) |
| `person/carol/smb-password/smbfiles` | text | password | yes |  | [store](hosts/store.md) |
| `person/dave/password` | text | password | yes |  | [desk1](hosts/desk1.md) |
| `person/dave/smb-password/smbfiles` | text | password | yes |  | [store](hosts/store.md) |
| `service/netboot/install-passphrase` | text | password | yes |  | [desk1](hosts/desk1.md), [hv1](hosts/hv1.md), [hv2](hosts/hv2.md), [lab1](hosts/lab1.md), [probe](hosts/probe.md) |
| `site/automation-key` | blob | ssh-key | yes | `public/site/automation-key.pub` missing | every converge |
| `site/backup/far/key` | blob | ssh-key | yes | `public/site/backup/far/key.pub` missing | [hv1](hosts/hv1.md) |
| `site/backup/far/password` | text | password | yes |  | [hv1](hosts/hv1.md) |
| `site/ca/ssh` | blob | ssh-ca | yes | `public/site/ca/ssh.pub` committed | every converge |
| `site/ca/vpn` | record | x509-ca | yes | `public/site/ca/vpn.pub` committed | every converge |
| `site/ca/x509` | record | x509-ca | yes | `public/site/ca/x509.pub` committed | every converge |
| `site/provider/far-box/probe-key` | blob | ssh-key | yes | `public/site/provider/far-box/probe-key.pub` missing | every converge |

## mint

Where a run finds no value: the play that creates the secret on its target writes it.

| Ref | Kind | Required | Read by |
|---|---|---|---|
| `host/fw/config-snapshot` | blob | no | [fw](hosts/fw.md) |
| `site/ca/intermediate` | record | yes | every converge |
<!-- site-catalogue.md -->
# Site catalogue

What this site adds to the product's [catalogue](reference/catalogue/index.md): look here, and
there, before designing anything. A site row is named differently from every product row and
never redefines one; each entry says what product entry it builds on. The only thing a site
sets on a product entry is a class value.

## Classes

<a id="class-family-desk"></a>

### family-desk

Adds a class to the product's; implies the product class [workstation](reference/catalogue/classes.md#workstation).

A shared desktop at home.

- Kinds: machine
- Implies: [workstation](reference/catalogue/classes.md#workstation)
- All implied: [managed](reference/catalogue/classes.md#managed), [directory-client](reference/catalogue/classes.md#directory-client), [workstation](reference/catalogue/classes.md#workstation)
- Profiles: [desk](#profile-desk)
- Profiles through implied classes: [base](reference/catalogue/profiles.md#base), [storage](reference/catalogue/profiles.md#storage), [network-machine](reference/catalogue/profiles.md#network-machine), [observability](reference/catalogue/profiles.md#observability), [directory-client](reference/catalogue/profiles.md#directory-client), [workstation](reference/catalogue/profiles.md#workstation), [network-endpoint](reference/catalogue/profiles.md#network-endpoint)
- Roles through its profiles: [example.site.journal](#role-example-site-journal), [example.site.kiosk](#role-example-site-kiosk)
- Hosts: [desk1](hosts/desk1.md)

## Class values

Values of role options that every host of a class takes, from the site's `catalogue/profiles.yml`.

| Class | Role option | Value | Effect |
|---|---|---|---|
| [family-desk](#class-family-desk) | example.site.journal.journal_cap | 8G | adds, on the site's own class |
| [family-desk](#class-family-desk) | example.site.journal.journal_forward | true | adds, on the site's own class |

## Service types

<a id="type-chat"></a>

### chat

Adds a service type to the product's.

The household chat server.

- Tier: derived
- Endpoints: https 8448/tcp
- Units: chat.service
- Deliveries: chat
- Services of this type: [chat](services.md#service-chat)

## Profiles

<a id="profile-desk"></a>

### desk

Adds a profile to the product's.

Selected by: [family-desk](#class-family-desk).

| Role | Phase | When |
|---|---|---|
| [example.site.journal](#role-example-site-journal) | os |  |
| [example.site.kiosk](#role-example-site-kiosk) | service | hardware_gpu |

## Hardware

| Hardware | Effect | What | Board | Memory (MiB) | Cores | Hosts |
|---|---|---|---|---|---|---|
| <a id="hardware-generic-desktop"></a>generic-desktop | adds | Small desktop without a BMC. | Sample Works SW-D3 |  |  | [desk1](hosts/desk1.md) |
| <a id="hardware-generic-server"></a>generic-server | adds | Rack server with an IPMI BMC. | Sample Works SW-R7 | 131072 | 32 | [hv1](hosts/hv1.md), [hv2](hosts/hv2.md), [probe](hosts/probe.md) |

## Site roles

<a id="role-example-site-journal"></a>

### example.site.journal

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

Journal size and forwarding.

Run by the profile rows of: [desk](#profile-desk).

Carried by: [desk1](hosts/desk1.md).

| Input | Type | Default |
|---|---|---|
| journal_cap | str | 1G |
| journal_forward | bool | false |

<a id="role-example-site-kiosk"></a>

### example.site.kiosk

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

A kiosk session on a shared display.

Run by the profile rows of: [desk](#profile-desk).

No host carries it.

| Input | Type | Default |
|---|---|---|
| kiosk_idle_minutes | int | 10 |
| kiosk_url | str | '' |
<!-- where.md -->
# Where is what

Every name of the site a person types, from the model: the web addresses first, then the
services addressed by name and port, then each host's names. How an administrator gets in:
[reaching the site](reach.md).

## Web addresses

The model publishes no name.

## Entry points and consoles

Services addressed by name and port rather than a URL, and the shares by server and export.

| What | Service | On | Name or address | Ports | Reached from | Web console |
|---|---|---|---|---|---|---|
| VPN (IKEv2) | [ike](services.md#service-ike) | [fw](hosts/fw.md) | vpn.example.net | udp/500, udp/4500 | anyone |  |
| remote desktop | [jump-seat](services.md#service-jump-seat) | [jump](hosts/jump.md) | jump.example.net, jump.office.example.net | tcp/8443, udp/8443 | no flow admits it | https://jump.example.net:8443/ |
| smb share family | [smbfiles](services.md#service-smbfiles) | [store](hosts/store.md) | //files.example.net/family | tcp/445 | group [roamers](flows/index.md#group-roamers), segment [office](network/office.md) |  |
| nfs share family-nfs | [nfsfiles](services.md#service-nfsfiles) | [store](hosts/store.md) | files.example.net:/srv/family | tcp/2049 | segment [office](network/office.md) |  |
| nfs share scratch | [nfsfiles](services.md#service-nfsfiles) | [store](hosts/store.md) | files.example.net:/srv/scratch | tcp/2049 | segment [office](network/office.md) |  |

## Host names

The names that resolve to each host, the web addresses above left out.

| Host | Names |
|---|---|
| [desk1](hosts/desk1.md) | desk1.office.example.net |
| [fw](hosts/fw.md) | fw.admin.example.net, fw.guest.example.net, fw.office.example.net, gw.example.net, vpn.example.net |
| [hv1](hosts/hv1.md) | hv1-bmc.admin.example.net, hv1.admin.example.net, hv1.office.example.net |
| [hv2](hosts/hv2.md) | hv2.admin.example.net |
| [jump](hosts/jump.md) | jump.example.net, jump.office.example.net |
| [lab1](hosts/lab1.md) | lab1.guest.example.net, lab1.office.example.net |
| [quorum](hosts/quorum.md) | quorum.admin.example.net |
| [store](hosts/store.md) | files.example.net, store.example.net, store.office.example.net |
| [ups1](hosts/ups1.md) | ups1.admin.example.net |
