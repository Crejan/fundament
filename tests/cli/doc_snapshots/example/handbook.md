<!-- findings.md -->
# Findings

The findings of the loaded site, as `fundament check` lists them, by what found them; only
some refuse a run. Reading them: [Read a finding](product/operate/read-findings.md).

## Hosts no connection reaches

Explained in [`model/findings.md#finding-unreachable-host`](product/model/findings.md#finding-unreachable-host).

- desk1: the controller reaches no ssh endpoint on it, and it is no container to reach through its node (192.0.2.84: no rule on desk1 admits it; 2001:db8:0:20::84: no rule on desk1 admits it)

## Role inputs without a value

Explained in [`model/findings.md#finding-refused-input`](product/model/findings.md#finding-refused-input).

- host anchor1: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key --from-file KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host desk1: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key --from-file KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host dir1: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key --from-file KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host hv1: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key --from-file KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host hv1: public/site/automation-key.pub is missing; the installed machines trust the automation key: import or create it, then commit the file to the site
- host hv1: public/site/automation-key.pub is missing; lxc_container bootstraps its guests with the automation key's public half
- host hv1: public/site/automation-key.pub is missing; proxmox_vm bootstraps its guests with the automation key's public half
- host jump: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key --from-file KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host spoke1: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key --from-file KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host store: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put site/automation-key --from-file KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site

## Managed hosts without their host key's half

Explained in [`model/findings.md#finding-host-key-half-missing`](product/model/findings.md#finding-host-key-half-missing).

- host anchor1: public/host/anchor1/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/anchor1/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/anchor1/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host desk1: public/host/desk1/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/desk1/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/desk1/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host dir1: public/host/dir1/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/dir1/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/dir1/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host hv1: public/host/hv1/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/hv1/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/hv1/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host jump: public/host/jump/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/jump/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/jump/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host spoke1: public/host/spoke1/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/spoke1/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/spoke1/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host store: public/host/store/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret init host/store/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret rm host/store/ssh-host-key`, then init); commit the file, and the host's next converge installs the key

## Entitlements no role holds and nobody is known to

Explained in [`model/findings.md#finding-entitlement-nobody-holds`](product/model/findings.md#finding-entitlement-nobody-holds).

- entitlement network-admin: no role holds its group ent-network-admin, and the model knows nobody who does (memberships are made at the directory); name the group under holds on a role's row in identity.yml, or acknowledge this line with who is given it person by person
- entitlement realtime-use: no role holds its group ent-realtime-use, and the model knows nobody who does (memberships are made at the directory); name the group under holds on a role's row in identity.yml, or acknowledge this line with who is given it person by person

## Firewall set off

Explained in [`model/findings.md#finding-firewall-off`](product/model/findings.md#finding-firewall-off).

- the default of fundament.virt.proxmox_firewall sets the firewall off (fundament.virt.proxmox_firewall.proxmox_firewall_enable none): 1 hosts (hv1), the rules the model renders for them are not enforced

## Secret slots nothing reads

Explained in [`model/findings.md#finding-slot-unread`](product/model/findings.md#finding-slot-unread).

- slot host/anchor1/wireguard-wgn (wireguard anchor1/wgn): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot host/fw/wireguard-wg0 (wireguard fw/wg0): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot host/spoke1/luks-data (volume data): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot host/spoke1/wireguard-wg0 (wireguard spoke1/wg0): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot host/spoke1/wireguard-wgb (wireguard spoke1/wgb): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot service/issuer/dns-env (service type acme-issuer): nothing on this site reads it, and the gate stops a run that has no value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot service/wiki/admin-password (service type wiki): nothing on this site reads it, and the gate makes a value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it
- slot site/alerting/ops/bot (receiver ops): nothing on this site reads it, and the gate stops a run that has no value for it; bind a role that reads it (a site role: `secrets` in its meta/fundament.yml), drop what derives it, or acknowledge it

## Delivered appliances without business firmware

Explained in [`model/findings.md#finding-appliance-no-subscription`](product/model/findings.md#finding-appliance-no-subscription).

- slot host/fw/firmware-subscription (class firewall): without a business key this delivered appliance runs the community firmware, and the site states no fundament.network.opnsense_converge.opnsense_converge_firmware_mirror: put the key into the slot and set the vendor's business mirror on the host, or acknowledge the line where the community firmware is accepted for good

## policy.lock and proposed rows

Explained in [`model/findings.md#what-fundament-check-prints`](product/model/findings.md#what-fundament-check-prints); in depth: [`model/policy.md#policylock`](product/model/policy.md#policylock).

- policy.lock is missing; `fundament flows --baseline` writes it, and every change of the applied rules shows in it from then on

## The site's hand-written pages

Explained in [`model/findings.md#what-fundament-check-prints`](product/model/findings.md#what-fundament-check-prints); in depth: [`operate/site-pages.md#the-fixed-layout`](product/operate/site-pages.md#the-fixed-layout).

- doc/secrets-sources.md has no row for slot host/desk1/dkms-mok-cert (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot host/desk1/dkms-mok-key (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot host/fw/firmware-subscription (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot host/hv1/bmc-login (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot host/robot1/ssh-host-key (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot service/netboot/install-root-hash (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot site/alerting/ops/bot (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot site/bmc/factory (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot site/estate/lab/notifier (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot site/provider/cloudy/bake/token (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot site/provider/cloudy/booking/token (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot site/provider/cloudy/svc/token (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot site/provider/dns-host/token (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md has no row for slot site/relying-party/partner/client-secret (gate stop): where its value comes from (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md row host/retired9/wifi-psk names no slot of the site
<!-- index.md -->
# example: the site handbook

The invented lab of the example group, run by its administrators for the group's researchers and guests. It stands in one server room behind its own firewall, with a hypervisor, a storage server and desks on the floor; booked compute comes from the cloud provider `cloudy`, backups go to the offsite box `vault-box`. It runs the directory and sign-in, file shares, remote desktops, monitoring and the public web pages under example.org.

Generated by `fundament doc` from the model: change the model and build again, never this
page. What only a person knows is in [the site's own pages](#the-sites-own-pages).

## Start here

- **Taking the site over:** [reaching the site](reach.md), then [operations](operations.md) and
  [findings](findings.md).
- **Using the site:** the user guide is a tree of its own, built with
  `fundament doc --site example --audience users`; [Publish the user guide of a site](product/operate/publish-user-guide.md).
- **Changing the site, as a person or an agent:** start at [The change loop and the task map](product/operate/index.md); look in
  [the site's own catalogue](site-catalogue.md) and in
  [the product's](reference/catalogue/index.md) before designing anything new.

| | |
|---|---|
| Realm | EXAMPLE.ORG |
| Domain | example.org |
| Accounts | directory: people and groups live in a directory service of the site (words of this page: [the terms page](product/model/terms.md)) |
| Release | 0.6, pinned in `site.yml` ([operations](operations.md#the-release-pin)) |
| Contact | hostmaster@example.org |

## This tree

| Page | |
|---|---|
| [Where is what](where.md) | every web address, entry point and host name, with who may pass |
| [Reaching the site](reach.md) | how an administrator gets in, and what the model does not show |
| [Hosts](hosts/index.md) | 14 hosts |
| [Network](network/index.md) | 7 segments |
| [Services](services.md) | 21 services |
| [Flows](flows/index.md) | 59 flows |
| [Secrets](secrets.md) | 77 slots |
| [Operations](operations.md) | converge and play commands |
| [Providers](providers.md) | 5 providers: the outside parties `site.yml` names |
| [Storage](storage.md) | 3 pools, 6 datasets, 3 shares, 3 backups |
| [People](people.md) | 1 person |
| [Findings](findings.md) | 46 findings |
| [Catalogue](reference/catalogue/index.md) | what the release ships: classes, service types, profiles, roles |

## Hosts by converge tier

A whole converge runs the tiers in this order; each host's command is on
[operations](operations.md). The groups from "play target" on are no tier: hosts a converge does not run.

### appliance

Hosts of kind appliance, the network's firewall and router.

| Host | Kind | Classes |
|---|---|---|
| [fw](hosts/fw.md) | appliance | firewall |

### hypervisor

Hosts that carry guests (containers and virtual machines); the derived reboot order leaves them out.

| Host | Kind | Classes |
|---|---|---|
| [hv1](hosts/hv1.md) | machine | hypervisor, rack-server |

### identity

Hosts that provide the directory or sign-in services.

| Host | Kind | Classes |
|---|---|---|
| [dir1](hosts/dir1.md) | container | directory-server |
| [store](hosts/store.md) | container | file-server, idp-server |

### shared

Hosts that provide a service to others and belong to no other tier.

| Host | Kind | Classes |
|---|---|---|
| [jump](hosts/jump.md) | container | bastion |
| [spoke1](hosts/spoke1.md) | cloud_vm | edge-node |
| [anchor1](hosts/anchor1.md) | machine | managed |

### client

Hosts that provide only their own agents (ssh, metrics, log source).

| Host | Kind | Classes |
|---|---|---|
| [desk1](hosts/desk1.md) | machine | laptop |

### play target

Hosts no converge runs; a play reaches them with their own login.

| Host | Kind | Classes |
|---|---|---|
| [robot1](hosts/robot1.md) | machine |  |

### not converged

Hosts no run reaches: devices, or hosts without the class `managed`.

| Host | Kind | Classes |
|---|---|---|
| [acme1](hosts/acme1.md) | container |  |
| [sw1](hosts/sw1.md) | device |  |
| [ups1](hosts/ups1.md) | device |  |
| [vm1](hosts/vm1.md) | vm |  |

### parked

Hosts kept in the model that no converge reaches.

| Host | Kind | Classes |
|---|---|---|
| [old1](hosts/old1.md) | machine | workstation |

## Services

| Service | Type | On |
|---|---|---|
| [anchor](services.md#service-anchor) | node-anchor | [anchor1](hosts/anchor1.md) |
| [bastion](services.md#service-bastion) | ssh-bastion | [jump](hosts/jump.md) |
| [booking](services.md#service-booking) | cloud-booking | [spoke1](hosts/spoke1.md) |
| [dhcp](services.md#service-dhcp) | dhcp | [fw](hosts/fw.md) |
| [directory](services.md#service-directory) | identity | [dir1](hosts/dir1.md) |
| [files](services.md#service-files) | nfs | [store](hosts/store.md) |
| [handbook](services.md#service-handbook) | static-site | [store](hosts/store.md) |
| [issuer](services.md#service-issuer) | acme-issuer | [acme1](hosts/acme1.md) |
| [login](services.md#service-login) | idp | [store](hosts/store.md) |
| [logs](services.md#service-logs) | syslog | [store](hosts/store.md) |
| [metrics](services.md#service-metrics) | prometheus | [store](hosts/store.md) |
| [netboot](services.md#service-netboot) | pxe | [hv1](hosts/hv1.md) |
| [node-metrics](services.md#service-node-metrics) | node-exporter | 7 hosts |
| [pages](services.md#service-pages) | static-site | [spoke1](hosts/spoke1.md) |
| [proxy](services.md#service-proxy) | reverse-proxy | [jump](hosts/jump.md) |
| [resolver](services.md#service-resolver) | dns | [fw](hosts/fw.md) |
| [seats](services.md#service-seats) | seat-manager | [jump](hosts/jump.md) |
| [sshd](services.md#service-sshd) | ssh | 7 hosts |
| [time](services.md#service-time) | ntp | [fw](hosts/fw.md) |
| [wg-listen](services.md#service-wg-listen) | wireguard | [fw](hosts/fw.md) |
| [wiki](services.md#service-wiki) | wiki | [jump](hosts/jump.md) |

## People

- Accounts: persons 1, identity groups 9, backend directory: [people](people.md).
- Who logs in where and with which grants: [people](people.md#who-logs-in-where).
- Entitlements in force, with their group and what they bring:
    - network-admin (ent-network-admin): right network-connections
    - realtime-use (ent-realtime-use): limits rtprio 90, nice -20, memlock unlimited
- Root: break-glass login for [alice](people.md#person-alice); who runs commands as root, per host: [people](people.md#root).

## Findings

46 findings, as `fundament check` lists them: [findings](findings.md).

## The site's own pages

Kept by hand in the site directory; a missing one is a gap in the handover.

| Page | What |
|---|---|
| [README.md](site/README.md) | What the site is, its basic commands, where things are and where state lives instead |
| [doc/handover.md](site/doc/handover.md) | Contacts, contracts, costs, the store custodian, physical facts, where controller state and the store key live |
| [doc/by-hand.md](site/doc/by-hand.md) | What is done by hand, outside any run |
| [doc/decisions.md](site/doc/decisions.md) | The site's dated decisions |
| [doc/secrets-sources.md](site/doc/secrets-sources.md) | Per slot where its value comes from, no values |

## The operations guide

Start at [The change loop and the task map](product/operate/index.md): the change loop, who does which step, and the task map. One page per
task:

- [Add a host of an existing class](product/operate/add-host.md)
- [Add a service to a host](product/operate/add-service.md)
- [Open a flow](product/operate/open-flow.md)
- [Switch on a node's firewall](product/operate/switch-node-firewall.md)
- [Take a node to a venue](product/operate/take-node-to-venue.md)
- [Add a person](product/operate/add-person.md)
- [Offboard a person](product/operate/offboard-person.md)
- [Run a host without the directory client; give or take root there](product/operate/host-without-directory-client.md)
- [Rotate a secret](product/operate/rotate-secret.md)
- [Move the release pin](product/operate/repin.md)
- [Read a finding](product/operate/read-findings.md)
- [See which hosts are in sync](product/operate/site-overview.md)
- [Accept a known vulnerability](product/operate/accept-vulnerability.md)
- [A converge failed](product/operate/failed-converge.md)
- [Replace or reinstall a host](product/operate/replace-host.md)
- [Set up a controller](product/operate/new-controller.md)
- [Install the pinned release](product/operate/install-release.md)
- [First install of a site](product/operate/first-install.md)
- [Take over a hand-made appliance](product/operate/appliance-takeover.md)
- [Keep the appliance's firmware current](product/operate/appliance-firmware.md)
- [Review the mesh account](product/operate/review-mesh.md)
- [Restore from a backup](product/operate/restore.md)
- [Build or change a site's structure](product/operate/build-site.md); look in [the catalogue](reference/catalogue/index.md) first
- [Describe a part of a site that travels](product/operate/describe-part.md)
- [Build a part of a site at home](product/operate/build-part.md)
- [Pack a part of a site before departure](product/operate/pack-part.md)
- [Write the site's own pages](product/operate/site-pages.md)
- [Publish the user guide of a site](product/operate/publish-user-guide.md)
<!-- operations.md -->
# Operations

The commands that run this site, from the model. Every command names the
site as `--site <site-dir>`, `<site-dir>` being this site's directory, `example` below:
run from the directory that holds it, or leave the option out inside it. Every run is `--check` first. When one fails: [A converge failed](product/operate/failed-converge.md). How an administrator gets in at all:
[reaching the site](reach.md).

## Converge

The whole site, every tier in order:

```
fundament converge --site example --check
fundament converge --site example
```

One host, with the hubs whose data includes it ("Refreshes": the run converges them too,
unless `--no-hubs`; "Not refreshed": hubs no converge reaches, which take the change from their
own play). A `--limit` also takes a class.

| Host | Tier | Command | Refreshes | Not refreshed |
|---|---|---|---|---|
| [hv1](hosts/hv1.md) | hypervisor | `fundament converge --site example --limit hv1` | [store](hosts/store.md) (scrape) | [fw](hosts/fw.md) (dhcp, dns, router) |
| [dir1](hosts/dir1.md) | identity | `fundament converge --site example --limit dir1` | [store](hosts/store.md) (scrape) | [fw](hosts/fw.md) (dhcp, dns, router) |
| [store](hosts/store.md) | identity | `fundament converge --site example --limit store` | [dir1](hosts/dir1.md) (identity) | [fw](hosts/fw.md) (dhcp, dns, router) |
| [anchor1](hosts/anchor1.md) | shared | `fundament converge --site example --limit anchor1` | [store](hosts/store.md) (scrape) | [fw](hosts/fw.md) (dhcp, dns, router) |
| [jump](hosts/jump.md) | shared | `fundament converge --site example --limit jump` | [dir1](hosts/dir1.md) (identity), [store](hosts/store.md) (scrape) | [fw](hosts/fw.md) (dhcp, dns, router) |
| [spoke1](hosts/spoke1.md) | shared | `fundament converge --site example --limit spoke1` | [store](hosts/store.md) (scrape) | [fw](hosts/fw.md) (router) |
| [desk1](hosts/desk1.md) | client | `fundament converge --site example --limit desk1` | [dir1](hosts/dir1.md) (identity), [store](hosts/store.md) (scrape) | [fw](hosts/fw.md) (dhcp, dns, router) |

A run refuses these hosts as targets until the model gives them a connection:

- desk1: the controller reaches no ssh endpoint on it, and it is no container to reach through its node (192.0.2.84: no rule on desk1 admits it; 2001:db8:0:20::84: no rule on desk1 admits it)

No run reaches [acme1](hosts/acme1.md), [old1](hosts/old1.md), [sw1](hosts/sw1.md), [ups1](hosts/ups1.md), [vm1](hosts/vm1.md): parked, a device, or without the `managed` class.

## Plays outside the converge

**The appliance [fw](hosts/fw.md).** No converge touches it; its policy comes from its own play.
Taking over a running one: [Take over a hand-made appliance](product/operate/appliance-takeover.md).

```
fundament play --site example network.opnsense_converge -e fundament_firewall=fw --check
fundament play --site example network.opnsense_converge -e fundament_firewall=fw
```

Its other plays, each run with `--check` first:

| Playbook | Kind | What it does | Command |
|---|---|---|---|
| network.opnsense_portal | lifecycle | Upload the captive portal templates. | `fundament play --site example network.opnsense_portal -e fundament_firewall=fw` |

## Playbooks

The playbooks that apply to this site, as `fundament play --list` names them: one whose roles
a host of the site carries, one that targets the providers of a service type the site has, one
that acts on the site CA or a hosted directory where the site has it, and another
controller-side one of a collection the site runs. Each runs as
`fundament play --site example <playbook> -e ...` with what its collection's page names.

### Build or install

| Playbook | What it does |
|---|---|
| cloud.provision | Create or find a host's instance at its provider, from its placement, and point its dynamic public names at the address the provider returned. |
| enroll.bmc_setup | First setup of a BMC host over Redfish, from the controller; the host needs no OS. |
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
| cloud.delete_cloud_vm | Delete a cloud VM's instance and every volume it holds, by its placement's hostname; a missing instance is a no-op. |
| cloud.list_cloud_bases | List a provider's base images, id and name, to pick an image for a placement or a bake. |
| cloud.sync_public_dns | Reconcile the public zone against the model: adds what is missing, updates what differs, deletes only what `remove` lists where the provider sets `deletes`. |
| cloud.web_deploy | Build a static site from its repository and mirror it onto its web-hosting provider: a dry run first, its differences in the report, then the mirror (not in check mode). |
| edge.publish_docs | Publish a built static site: pack on the controller, unpack into the portal's incoming tree, call the promote program, which is what every other publisher must use too. |
| enroll.pxe_disarm | Remove a host's armed files and per-host user-data; the same tasks enroll runs first. |
| identity.ca_intermediate | Mint or renew the online signer on the controller and write its certificate's public half. |
| identity.ca_root | Re-issue the site CA's root with path length 1, its key, subject and expiry kept. |
| identity.export_realm | Read-only capture of the live realm into `dest` on the controller, for a diff. |
| identity.hbac_enforce | Turns the scoped HBAC rules into enforcement; never part of a converge. |
| identity.issue_certificate | Issues one person's certificate: `host` the directory server, `person` the login. |
| identity.offboard | Ends what a person holds, at every holder the site has that a task file can end. |
| identity.onboard | Onboard a person: the user, its uid, keys and the profile's groups, at the hosted workspace directory or in the site's directory. |
| identity.person_status | What a person still holds, asked of every holder of the site that can be asked. |
| identity.recovery_window | Opens or closes a person's recovery window. |
| identity.restore_directory | Restores a full archive that already lies on this server's backup storage. |
| identity.rotate_certificate | Revokes a person's live certificates (reason 4, superseded) and reissues. |
| network.opnsense_portal | Upload the captive portal templates. |
| network.vpn_client_cert | Issues an IKEv2 client certificate from the site CA for one person (site-ca). |
| storage.empty_scratch | Empties one person's scratch directory on every server of a scratch share, keeping the directory. |
| storage.make_homes | Makes, mounts and gives the missing homes without a converge. |

## The release pin

The site is written against release 0.6, stated as `release:` in `site.yml`. Every
command refuses another major.minor. Moving it: [Move the release pin](product/operate/repin.md).

## The rule set and policy.lock

`fundament flows --site example` compares `policy.lock` with the rules the model
gives; `fundament flows --site example --apply` accepts them after review.
Now:

- policy.lock is missing; `fundament flows --baseline` writes it, and every change of the applied rules shows in it from then on
<!-- providers.md -->
# Providers

The outside parties the site's `site.yml` names under `providers`: a public DNS zone, a
certificate authority, a cloud, web hosting, an off-site backup box. No credential is here;
each one's secrets are slots on [secrets](secrets.md).

| Provider | Type | Settings |
|---|---|---|
| certs | acme | directory https://acme.example.net/directory; dns dns-host; dns_hook dns_nsupdate; wildcard office |
| cloudy | cloud | driver example-cloud; accounts svc, booking, bake; regions eu-1, eu-2; image_prefix _ex_; ssh_key automation; ipv4_only yes; ingress yes |
| dns-host | public-dns | zone example.org; driver rfc2136 |
| vault-box | offsite-backup | kind sftp-box; host backup.example.net; port 23; account u0001 |
| webspace | web-hosting | host web.example.net; account site; docroot htdocs; transport sftp; keep downloads; known_hosts 1 pinned |
<!-- reach.md -->
# Reaching the site

How an administrator gets in, from the model: where the controller sits and what the rules
admit it to, the VPNs, the entries from outside and the appliance's console. Then, plainly,
what the model does not show. The names to type: [where is what](where.md).

## The controller

The converge runs from segment [admin](network/admin.md) (`site.yml` `controller`), prefixes
192.0.2.0/26, 2001:db8:0:10::/64. Each run reaches its hosts this way:

| How | Hosts | Which |
|---|---|---|
| ssh, directly | 4 | [anchor1](hosts/anchor1.md), [hv1](hosts/hv1.md), [jump](hosts/jump.md), [spoke1](hosts/spoke1.md) |
| `pct` on node [hv1](hosts/hv1.md) | 2 | [dir1](hosts/dir1.md), [store](hosts/store.md) |
| ssh through [jump](hosts/jump.md) | 1 | [robot1](hosts/robot1.md) |
| refused, see the finding | 1 | [desk1](hosts/desk1.md) |

What the rules admit from there, by the hosts' classes and the ports their services answer
on:

| Classes | Hosts | Ports |
|---|---|---|
| bastion | [jump](hosts/jump.md) | tcp/22, tcp/443, tcp/8443, tcp/9100 |
| directory-server | [dir1](hosts/dir1.md) | tcp/9100 |
| edge-node | [spoke1](hosts/spoke1.md) | tcp/9100 |
| file-server, idp-server | [store](hosts/store.md) | tcp/2049, tcp/9100 |
| firewall | [fw](hosts/fw.md) | tcp/53, udp/53, udp/67, udp/123 |
| hypervisor, rack-server | [hv1](hosts/hv1.md) | tcp/22, udp/67, udp/69, udp/4011, tcp/8080, tcp/9100, udp/50000-50100 |
| laptop | [desk1](hosts/desk1.md) | tcp/9100 |
| managed | [anchor1](hosts/anchor1.md) | tcp/22, tcp/9100, udp/51820 |

## VPN

### remote

| | |
|---|---|
| Pool | [remote](network/remote.md) |
| Terminated on | [fw](hosts/fw.md), wireguard |
| A client dials | vpn.example.org, udp/51820 |
| Who may connect | group [admins](people.md#identity-admins): the members of admins in the directory |

What its clients may reach:

| Classes | Hosts | Ports |
|---|---|---|
| bastion | [jump](hosts/jump.md) | tcp/22, tcp/443, tcp/8443, tcp/9100 |
| directory-server | [dir1](hosts/dir1.md) | tcp/9100 |
| edge-node | [spoke1](hosts/spoke1.md) | tcp/9100 |
| file-server, idp-server | [store](hosts/store.md) | tcp/2049, tcp/9100 |
| firewall | [fw](hosts/fw.md) | tcp/53, udp/53, udp/67, udp/123 |
| hypervisor, rack-server | [hv1](hosts/hv1.md) | tcp/22, udp/67, udp/69, udp/4011, tcp/8080, tcp/9100, udp/50000-50100 |
| laptop | [desk1](hosts/desk1.md) | tcp/9100 |
| managed | [anchor1](hosts/anchor1.md) | tcp/22, tcp/9100, udp/51820 |

## Entries from outside a service's segment

Forwards (a port on another host's address) and exposures (an address of the service's own on
a public segment).

| Service | Endpoint | Port | Entered at | Segment | Who may come | Provider |
|---|---|---|---|---|---|---|
| [bastion](services.md#service-bastion) | ssh, echo, echo6 | tcp/22 | [fw](hosts/fw.md): 198.51.100.194 | [uplink](network/uplink.md) (public) | as the flows admit | [jump](hosts/jump.md) |
| [logs](services.md#service-logs) | tls | tcp/16514 | [hv1](hosts/hv1.md): 192.0.2.10 | [admin](network/admin.md) (management) | segment [office](network/office.md); arrives as 192.0.2.69, [hv1](hosts/hv1.md) translates it | [store](hosts/store.md) |
| [pages](services.md#service-pages) | http | tcp/8080 | [fw](hosts/fw.md): vpn.example.org | [uplink](network/uplink.md) (public) | foreign partner; arrives as 198.51.100.129, [fw](hosts/fw.md) translates it | [spoke1](hosts/spoke1.md) |
| [proxy](services.md#service-proxy) | https | tcp/443 | [fw](hosts/fw.md): vpn.example.org | [uplink](network/uplink.md) (public) | anyone | [jump](hosts/jump.md) |
| [proxy](services.md#service-proxy) | http, https | tcp/80, tcp/443 | [fw](hosts/fw.md): 198.51.100.194 | [uplink](network/uplink.md) (public) | as the flows admit | [jump](hosts/jump.md) |

## What the model does not show

- One controller location is modelled, not a machine: which machine it is, where its state and the store key live, and a second administrator's controller are not in the model.
- No path from the controller to desk1: the controller reaches no ssh endpoint on it, and it is no container to reach through its node (192.0.2.84: no rule on desk1 admits it; 2001:db8:0:20::84: no rule on desk1 admits it) ([the finding kind unreachable-host](product/model/findings.md#finding-unreachable-host)).
- The appliance [fw](hosts/fw.md) has no management service in the model (a `firewall-gui` service): where its console answers is not stated.

What only a person knows (where the controller's state and the store key live, who holds the
store key, the contacts): [the site's handover page](site/doc/handover.md).
<!-- secrets.md -->
# Secrets

Every slot of the site, as `fundament secret slots --site example` lists it; the store was not
opened and no value is read. A `stop` slot's value comes from outside, by hand, from the
source the site's `doc/secrets-sources.md` states; `generate` and `mint` slots are filled by
the store or a play, unless the site states a source for one there too (a value it imported,
a host key adopted from a live host): that row names both. "Read by" names the hosts whose
run renders the slot and the plays (`fundament play`) that read it on the controller; "every
converge" is a site-wide slot each run checks; empty: the model names no reader. Words such
as slot, ref and gate: [the terms page](product/model/terms.md). Rotating one: [Rotate a secret](product/operate/rotate-secret.md).

## stop

Where a run finds no value: the run stops: the value comes from outside, by hand.

| Ref | Kind | Required | Read by | Source |
|---|---|---|---|---|
| `host/desk1/dkms-mok-cert` | blob | yes | [desk1](hosts/desk1.md) | no source stated |
| `host/desk1/dkms-mok-key` | blob | yes | [desk1](hosts/desk1.md) | no source stated |
| `host/fw/firmware-subscription` | text | no | [fw](hosts/fw.md) | no source stated |
| `host/fw/root-password` | text | yes | [fw](hosts/fw.md) | [Chosen by the operator; a converge holds the appliance to it](site/doc/secrets-sources.md) |
| `host/hv1/bmc-login` | record | yes | [hv1](hosts/hv1.md) | no source stated |
| `host/robot1/ssh-host-key` | text | yes | [robot1](hosts/robot1.md) | no source stated |
| `service/issuer/dns-env` | record | yes | [acme1](hosts/acme1.md) | [The DNS host's account page, API token section](site/doc/secrets-sources.md) |
| `service/netboot/install-root-hash` | hash | yes | [hv1](hosts/hv1.md) | no source stated |
| `site/alerting/ops/bot` | blob | yes | every converge | no source stated |
| `site/bmc/factory` | text | no | every converge | no source stated |
| `site/estate/lab/notifier` | blob | yes | [spoke1](hosts/spoke1.md) | no source stated |
| `site/provider/cloudy/bake/token` | text | yes | `cloud.list_cloud_bases` | no source stated |
| `site/provider/cloudy/booking/token` | text | yes | [spoke1](hosts/spoke1.md), `cloud.list_cloud_bases` | no source stated |
| `site/provider/cloudy/svc/token` | text | yes | `cloud.build_cloud_node_image`, `cloud.delete_cloud_vm`, `cloud.list_cloud_bases`, `cloud.provision` | no source stated |
| `site/provider/dns-host/token` | text | yes | `cloud.provision`, `cloud.sync_public_dns` | no source stated |
| `site/relying-party/partner/client-secret` | text | yes | [store](hosts/store.md) | no source stated |

## generate

Where a run finds no value: the store makes the value.

| Ref | Kind | Generator | Required | Public half | Read by | Shared by | Source |
|---|---|---|---|---|---|---|---|
| `account/access-exporter/password` | text | password | yes |  | [dir1](hosts/dir1.md) |  |  |
| `account/anchor-sync/ssh-key` | blob | ssh-key | yes | `public/account/anchor-sync/ssh-key.pub` committed | [anchor1](hosts/anchor1.md), [spoke1](hosts/spoke1.md) |  |  |
| `account/cert-push/ssh-key` | blob | ssh-key | yes | `public/account/cert-push/ssh-key.pub` missing | [acme1](hosts/acme1.md), [spoke1](hosts/spoke1.md) |  |  |
| `account/diag-agent/ssh-key` | blob | ssh-key | yes | `public/account/diag-agent/ssh-key.pub` missing | 7 hosts |  |  |
| `account/idp-bind/password` | text | password | yes |  | [dir1](hosts/dir1.md), [store](hosts/store.md) |  |  |
| `account/inventory-pull/ssh-key` | blob | ssh-key | yes | `public/account/inventory-pull/ssh-key.pub` missing | 7 hosts |  |  |
| `account/svc-bind/password` | text | password | yes |  | [dir1](hosts/dir1.md) |  |  |
| `account/svc-reports/password` | text | password | yes |  | [dir1](hosts/dir1.md) |  |  |
| `account/wiki-bind/password` | text | password | yes |  | [dir1](hosts/dir1.md) |  |  |
| `account/wiki-mirror/ssh-key` | blob | ssh-key | yes | `public/account/wiki-mirror/ssh-key.pub` missing | [jump](hosts/jump.md) |  |  |
| `host/anchor1/ssh-host-key` | blob | ssh-key | yes | `public/host/anchor1/ssh-host-key.pub` missing | [anchor1](hosts/anchor1.md) |  | [Adopted from the live host before its first converge](site/doc/secrets-sources.md); generated by the product, source stated by the site |
| `host/anchor1/wireguard-wgn` | text | wireguard | yes | `public/host/anchor1/wireguard-wgn.pub` missing | [anchor1](hosts/anchor1.md) |  |  |
| `host/desk1/join-password` | text | password | yes |  | [desk1](hosts/desk1.md), [dir1](hosts/dir1.md) |  |  |
| `host/desk1/mok-enroll-password` | text | password | yes |  | [desk1](hosts/desk1.md) |  |  |
| `host/desk1/ssh-host-key` | blob | ssh-key | yes | `public/host/desk1/ssh-host-key.pub` missing | [desk1](hosts/desk1.md) |  |  |
| `host/dir1/ssh-host-key` | blob | ssh-key | yes | `public/host/dir1/ssh-host-key.pub` missing | [dir1](hosts/dir1.md), [hv1](hosts/hv1.md) |  |  |
| `host/fw/api-key` | text | token | yes |  | [fw](hosts/fw.md) |  |  |
| `host/fw/api-secret` | text | token | yes |  | [fw](hosts/fw.md) |  |  |
| `host/fw/wireguard-wg0` | text | wireguard | yes | `public/host/fw/wireguard-wg0.pub` missing | [fw](hosts/fw.md) |  |  |
| `host/hv1/bmc-admin-password` | text | password | yes |  | [hv1](hosts/hv1.md) |  |  |
| `host/hv1/ssh-host-key` | blob | ssh-key | yes | `public/host/hv1/ssh-host-key.pub` missing | [hv1](hosts/hv1.md) |  |  |
| `host/hv1/zfs-key-tank` | text | token | yes |  | [hv1](hosts/hv1.md) |  |  |
| `host/jump/join-password` | text | password | yes |  | [dir1](hosts/dir1.md), [jump](hosts/jump.md) |  |  |
| `host/jump/ssh-host-key` | blob | ssh-key | yes | `public/host/jump/ssh-host-key.pub` missing | [hv1](hosts/hv1.md), [jump](hosts/jump.md) |  |  |
| `host/old1/ssh-host-key` | blob | ssh-key | yes | `public/host/old1/ssh-host-key.pub` missing |  |  |  |
| `host/spoke1/luks-data` | text | password | yes |  | [spoke1](hosts/spoke1.md) |  |  |
| `host/spoke1/ssh-host-key` | blob | ssh-key | yes | `public/host/spoke1/ssh-host-key.pub` missing | [spoke1](hosts/spoke1.md) |  |  |
| `host/spoke1/wireguard-wg0` | text | wireguard | yes | `public/host/spoke1/wireguard-wg0.pub` missing | [spoke1](hosts/spoke1.md) |  |  |
| `host/spoke1/wireguard-wgb` | text | wireguard | yes | `public/host/spoke1/wireguard-wgb.pub` missing | [spoke1](hosts/spoke1.md) |  |  |
| `host/store/join-password` | text | password | yes |  | [dir1](hosts/dir1.md), [store](hosts/store.md) |  |  |
| `host/store/ssh-host-key` | blob | ssh-key | yes | `public/host/store/ssh-host-key.pub` missing | [hv1](hosts/hv1.md), [store](hosts/store.md) |  |  |
| `person/alice/bundle-salt` | text | token | yes |  | every converge |  |  |
| `person/alice/initial-password` | text | password | yes |  | [dir1](hosts/dir1.md) |  |  |
| `service/directory/admin-password` | text | password | yes |  | [dir1](hosts/dir1.md) |  |  |
| `service/directory/directory-manager-password` | text | password | yes |  | [dir1](hosts/dir1.md) |  |  |
| `service/handbook/cookie-secret` | text | token | yes |  | [store](hosts/store.md) |  |  |
| `service/handbook/oidc-client-secret` | text | token | yes |  | [store](hosts/store.md) |  |  |
| `service/login/admin-password` | text | password | yes |  | [store](hosts/store.md) |  |  |
| `service/login/bootstrap-password` | text | password | yes |  | [store](hosts/store.md) |  |  |
| `service/login/db-password` | text | password | yes |  | [store](hosts/store.md) |  |  |
| `service/netboot/install-passphrase` | text | password | yes |  | [anchor1](hosts/anchor1.md), [desk1](hosts/desk1.md), [hv1](hosts/hv1.md), [robot1](hosts/robot1.md) |  |  |
| `service/seats/oidc-client-secret` | text | token | yes |  | [jump](hosts/jump.md), [store](hosts/store.md) |  |  |
| `service/seats/secret-key` | text | password | yes |  | [jump](hosts/jump.md) |  |  |
| `service/wiki/admin-password` | text | password | yes |  | [jump](hosts/jump.md) |  |  |
| `service/wiki/oidc-client-secret` | text | token | yes |  | [jump](hosts/jump.md), [store](hosts/store.md) |  |  |
| `site/automation-key` | blob | ssh-key | yes | `public/site/automation-key.pub` missing | every converge |  |  |
| `site/backup/offsite/key` | blob | ssh-key | yes | `public/site/backup/offsite/key.pub` missing | [hv1](hosts/hv1.md), [jump](hosts/jump.md) |  |  |
| `site/backup/offsite/password` | text | password | yes |  | [hv1](hosts/hv1.md), [jump](hosts/jump.md) |  |  |
| `site/ca/ssh` | blob | ssh-ca | yes | `public/site/ca/ssh.pub` committed | every converge |  |  |
| `site/ca/x509` | record | x509-ca | yes | `public/site/ca/x509.pub` committed | every converge |  |  |
| `site/disk-passphrase` | text | password | yes |  | [desk1](hosts/desk1.md) | `host/desk1/disk-passphrase` |  |
| `site/estate/lab/node-key` | blob | ssh-key | yes | `public/site/estate/lab/node-key.pub` missing | [spoke1](hosts/spoke1.md) |  |  |
| `site/portal/guest/oidc-client-secret` | text | token | yes |  | [store](hosts/store.md) |  |  |
| `site/provider/webspace/deploy-key` | blob | ssh-key | yes | `public/site/provider/webspace/deploy-key.pub` missing | `cloud.web_deploy` |  |  |

## mint

Where a run finds no value: the play that creates the secret on its target writes it.

| Ref | Kind | Required | Read by |
|---|---|---|---|
| `account/svc-desktops/keytab` | blob | yes | [dir1](hosts/dir1.md), [jump](hosts/jump.md) |
| `host/fw/config-snapshot` | blob | no | [fw](hosts/fw.md) |
| `person/alice/automation-key` | blob | no | every converge |
| `person/alice/automation-key-previous` | blob | no | every converge |
| `person/alice/certificate` | record | yes | [dir1](hosts/dir1.md) |
| `person/bob/certificate` | record | yes | [dir1](hosts/dir1.md) |
| `site/certificate/signer` | record | yes | [dir1](hosts/dir1.md) |

## Rows naming no slot

`doc/secrets-sources.md` states a source for these refs, which the model derives no slot for:
host/retired9/wifi-psk.
<!-- site-catalogue.md -->
# Site catalogue

What this site adds to the product's [catalogue](reference/catalogue/index.md): look here, and
there, before designing anything. A site row is named differently from every product row and
never redefines one; each entry says what product entry it builds on. The only thing a site
sets on a product entry is a class value.

## Classes

<a id="class-kiosk"></a>

### kiosk

Adds a class to the product's; implies the product class [workstation](reference/catalogue/classes.md#workstation).

A shared display terminal in a public room.

- Kinds: machine
- Implies: [workstation](reference/catalogue/classes.md#workstation)
- All implied: [managed](reference/catalogue/classes.md#managed), [directory-client](reference/catalogue/classes.md#directory-client), [workstation](reference/catalogue/classes.md#workstation)
- Profiles: [kiosk](#profile-kiosk)
- Profiles through implied classes: [base](reference/catalogue/profiles.md#base), [storage](reference/catalogue/profiles.md#storage), [network-machine](reference/catalogue/profiles.md#network-machine), [observability](reference/catalogue/profiles.md#observability), [directory-client](reference/catalogue/profiles.md#directory-client), [workstation](reference/catalogue/profiles.md#workstation), [network-endpoint](reference/catalogue/profiles.md#network-endpoint)
- Presence: on-demand
- Secret slots: host kiosk-token (text, generate); host autologin-password (text, generate)
- Roles through its profiles: [example.site.kiosk](#role-example-site-kiosk)

<a id="class-laptop"></a>

### laptop

Adds a class to the product's; implies the product class [workstation](reference/catalogue/classes.md#workstation).

A workstation that travels; its disk is encrypted.

- Kinds: machine
- Implies: [workstation](reference/catalogue/classes.md#workstation)
- All implied: [managed](reference/catalogue/classes.md#managed), [directory-client](reference/catalogue/classes.md#directory-client), [workstation](reference/catalogue/classes.md#workstation)
- Profiles: [laptop](#profile-laptop)
- Profiles through implied classes: [base](reference/catalogue/profiles.md#base), [storage](reference/catalogue/profiles.md#storage), [network-machine](reference/catalogue/profiles.md#network-machine), [observability](reference/catalogue/profiles.md#observability), [directory-client](reference/catalogue/profiles.md#directory-client), [workstation](reference/catalogue/profiles.md#workstation), [network-endpoint](reference/catalogue/profiles.md#network-endpoint)
- Flags: encrypted layout
- Secret slots: host disk-passphrase (text, generate)
- Roles through its profiles: [example.site.journal](#role-example-site-journal), [example.site.gpu_driver](#role-example-site-gpu-driver), [example.site.nic_module](#role-example-site-nic-module), [example.site.dir_client](#role-example-site-dir-client)
- Hosts: [desk1](hosts/desk1.md)

<a id="class-edge-node"></a>

### edge-node

Adds a class to the product's; implies the product class [managed](reference/catalogue/classes.md#managed).

A cloud node at the edge; it receives its certificate by push.

- Kinds: cloud_vm
- Implies: [managed](reference/catalogue/classes.md#managed)
- Profiles: [edge](#profile-edge)
- Profiles through implied classes: [base](reference/catalogue/profiles.md#base), [storage](reference/catalogue/profiles.md#storage), [network-machine](reference/catalogue/profiles.md#network-machine), [observability](reference/catalogue/profiles.md#observability)
- Roles through its profiles: [example.site.edge_agent](#role-example-site-edge-agent)
- Hosts: [spoke1](hosts/spoke1.md)

<a id="class-rack-server"></a>

### rack-server

Adds a class to the product's; implies the product class [managed](reference/catalogue/classes.md#managed).

A rack machine with the site's tuning and its hardware's exporters.

- Kinds: machine
- Implies: [managed](reference/catalogue/classes.md#managed)
- Profiles: [rack](#profile-rack)
- Profiles through implied classes: [base](reference/catalogue/profiles.md#base), [storage](reference/catalogue/profiles.md#storage), [network-machine](reference/catalogue/profiles.md#network-machine), [observability](reference/catalogue/profiles.md#observability)
- Roles through its profiles: [example.site.realtime](#role-example-site-realtime), [example.site.vault_agent](#role-example-site-vault-agent), [example.site.site_diag](#role-example-site-site-diag), [example.site.site_psu](#role-example-site-site-psu)
- Hosts: [hv1](hosts/hv1.md)

## Class values

Values of role options that every host of a class takes, from the site's `catalogue/profiles.yml`.

| Class | Role option | Value | Effect |
|---|---|---|---|
| [laptop](#class-laptop) | example.site.journal.journal_forward | true | adds, on the site's own class |
| [rack-server](#class-rack-server) | example.site.realtime.realtime_governor | powersave | adds, on the site's own class |
| [rack-server](#class-rack-server) | example.site.site_diag.site_diag_timeout | 60 | adds, on the site's own class |
| [workstation](reference/catalogue/classes.md#workstation) | example.site.journal.journal_cap | 2G | adds, on a product class |

## Service types

<a id="type-wiki"></a>

### wiki

Adds a service type to the product's.

The site's wiki, served by one of its containers.

- Tier: derived
- Endpoints: https 8443/tcp
- Units: wiki.service
- Flags: authenticates its own users, trusts the proxy's headers, signs in at the IdP, has a restore
- Deliveries: wiki-account
- For its users: The site's wiki; you sign in with your site account.
- Rights by param: `editors`: You may edit the wiki.
- Secret slots: service admin-password (text, generate)
- Grants: wiki-admin
- Accounts: wiki-bind
- Command accounts: wiki-mirror
- Observability: rules wiki; dashboards wiki; diag verbs wiki; units wiki-index.timer
- Services of this type: [wiki](services.md#service-wiki)

| Param | Type | Default | Required |
|---|---|---|---|
| theme | enum light, dark | light |  |
| editors | list |  | yes |
| max_upload_mb | int | 20 |  |

## Profiles

<a id="profile-kiosk"></a>

### kiosk

Adds a profile to the product's.

Selected by: [kiosk](#class-kiosk).

| Role | Phase | Binding |
|---|---|---|
| [example.site.kiosk](#role-example-site-kiosk) | service | base |

<a id="profile-laptop"></a>

### laptop

Adds a profile to the product's.

Selected by: [laptop](#class-laptop).

| Role | Phase | When |
|---|---|---|
| [example.site.journal](#role-example-site-journal) | os |  |
| [example.site.gpu_driver](#role-example-site-gpu-driver) | os | hardware_gpu |
| [example.site.nic_module](#role-example-site-nic-module) | os | hardware_module |
| [example.site.dir_client](#role-example-site-dir-client) | identity | realm_member |

<a id="profile-edge"></a>

### edge

Adds a profile to the product's.

Selected by: [edge-node](#class-edge-node).

| Role | Phase |
|---|---|
| [example.site.edge_agent](#role-example-site-edge-agent) | service |

<a id="profile-rack"></a>

### rack

Adds a profile to the product's.

Selected by: [rack-server](#class-rack-server).

| Role | Phase | When | After |
|---|---|---|---|
| [example.site.realtime](#role-example-site-realtime) | os |  |  |
| [example.site.vault_agent](#role-example-site-vault-agent) | storage | backups |  |
| [example.site.site_psu](#role-example-site-site-psu) | storage | hardware_psu_sensors |  |
| [example.site.site_diag](#role-example-site-site-diag) | observe | diag | site_psu |

## Hardware

| Hardware | Effect | What | Board | CPU | Memory (MiB) | Cores | Hosts |
|---|---|---|---|---|---|---|---|
| <a id="hardware-generic-desktop"></a>generic-desktop | adds | Desktop tower without a BMC. | Example Systems ED-200 |  | 16384 | 8 | [desk1](hosts/desk1.md) |
| <a id="hardware-generic-server"></a>generic-server | adds | Rack server with a Redfish BMC. | Example Systems ES-1100 | example-cpu16 | 65536 | 16 | [hv1](hosts/hv1.md) |

## Site roles

<a id="role-example-site-dir-client"></a>

### example.site.dir_client

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

The directory client.

Run by the profile rows of: [laptop](#profile-laptop).

Carried by: [desk1](hosts/desk1.md).

| Input | Type | Default |
|---|---|---|
| dir_client_mkhomedir | bool | true |

<a id="role-example-site-edge-agent"></a>

### example.site.edge_agent

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

The edge node's agent.

Run by the profile rows of: [edge](#profile-edge).

Carried by: [spoke1](hosts/spoke1.md).

| Input | Type | Default |
|---|---|---|
| edge_agent_peers | map | {} |

<a id="role-example-site-gpu-driver"></a>

### example.site.gpu_driver

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

The vendor GPU driver.

Run by the profile rows of: [laptop](#profile-laptop).

Carried by: [desk1](hosts/desk1.md).

| Input | Type | Default |
|---|---|---|
| gpu_driver_branch | enum stable, beta | stable |

<a id="role-example-site-journal"></a>

### example.site.journal

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

Journal size and forwarding.

Run by the profile rows of: [laptop](#profile-laptop).

Carried by: [desk1](hosts/desk1.md).

| Input | Type | Default |
|---|---|---|
| journal_cap | str | 1G |
| journal_forward | bool | false |

<a id="role-example-site-kiosk"></a>

### example.site.kiosk

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

A kiosk session on a shared display.

Run by the profile rows of: [kiosk](#profile-kiosk).

No host carries it.

| Input | Type | Required | Default | Set by |
|---|---|---|---|---|
| kiosk_idle_minutes | int |  | 10 |  |
| kiosk_token | str | yes |  | a secret slot of the host's class |
| kiosk_base_fqdn | str | yes |  | the profile row's binding |
| kiosk_url | str |  | '' |  |

<a id="role-example-site-nic-module"></a>

### example.site.nic_module

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

Out-of-tree NIC driver modules.

Run by the profile rows of: [laptop](#profile-laptop).

Carried by: [desk1](hosts/desk1.md).

| Input | Type | Default |
|---|---|---|
| nic_module_names | list | [] |

<a id="role-example-site-realtime"></a>

### example.site.realtime

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

Real-time tuning.

Run by the profile rows of: [rack](#profile-rack).

Carried by: [hv1](hosts/hv1.md).

| Input | Type | Default |
|---|---|---|
| realtime_governor | enum performance, powersave | powersave |
| realtime_isolcpus | str | '' |
| realtime_tuning | record {irq_affinity, latency_us} | {irq_affinity: '', latency_us: 50} |

<a id="role-example-site-site-diag"></a>

### example.site.site_diag

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

The diag toolkit.

Run by the profile rows of: [rack](#profile-rack).

Carried by: [hv1](hosts/hv1.md).

| Input | Type | Default |
|---|---|---|
| site_diag_timeout | int | 30 |

<a id="role-example-site-site-psu"></a>

### example.site.site_psu

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

PSU telemetry from the BMC.

Run by the profile rows of: [rack](#profile-rack).

Carried by: [hv1](hosts/hv1.md).

| Input | Type | Default |
|---|---|---|
| site_psu_interval | int | 60 |

<a id="role-example-site-vault-agent"></a>

### example.site.vault_agent

Adds a site role; it runs on its host through [fundament.linux.site_role](reference/roles/linux/site_role.md).

The backup runner's host side.

Run by the profile rows of: [rack](#profile-rack).

Carried by: [hv1](hosts/hv1.md).

| Input | Type | Default |
|---|---|---|
| vault_agent_nice | int | 10 |
<!-- where.md -->
# Where is what

Every name of the site a person types, from the model: the web addresses first, then the
services addressed by name and port, then each host's names. How an administrator gets in:
[reaching the site](reach.md).

## Web addresses

Each published name with the URL a client types, the service behind it, the host that
provides it, the front it passes ("self": the service answers itself) and who may pass.

| URL | Also answers | Service | On | Through | Who may pass |
|---|---|---|---|---|---|
| https://handbook.example.org/ |  | [handbook](services.md#service-handbook) (static-site) | [store](hosts/store.md) | [proxy](services.md#service-proxy) | signed-in members of team |
| https://id.example.org/ |  | [login](services.md#service-login) (idp) | [store](hosts/store.md) | [proxy](services.md#service-proxy) | no gate; the service's own login |
| https://pages.example.org:8080/ |  | [pages](services.md#service-pages) (static-site) | [spoke1](hosts/spoke1.md) | self | no gate; answered on [remote](network/remote.md) only |
| https://seats.example.org/ |  | [seats](services.md#service-seats) (seat-manager) | [jump](hosts/jump.md) | [proxy](services.md#service-proxy) | no gate; the service's own login |
| https://wiki.example.org/ | docs.example.org | [wiki](services.md#service-wiki) (wiki) | [jump](hosts/jump.md) | [proxy](services.md#service-proxy) | no gate; the service's own login |

## Entry points and consoles

Services addressed by name and port rather than a URL, and the shares by server and export.

| What | Service | On | Name or address | Ports | Reached from | Web console |
|---|---|---|---|---|---|---|
| ssh entry point | [bastion](services.md#service-bastion) | [jump](hosts/jump.md) | jump.example.org, jump.office.example.org, old-wiki.example.org | tcp/22 | group [admin-sources](flows/index.md#group-admin-sources), group [operators](flows/index.md#group-operators), group [visitors](flows/index.md#group-visitors), host [store](hosts/store.md) and 1 more |  |
| VPN (WireGuard) | [wg-listen](services.md#service-wg-listen) | [fw](hosts/fw.md) | vpn.example.org | udp/51820 | anyone |  |
| directory | [directory](services.md#service-directory) | [dir1](hosts/dir1.md) | dir1.office.example.org, ipa-ca.example.org | tcp/88, udp/88, tcp/464, tcp/636, tcp/443 | class directory-client, host [store](hosts/store.md) | https://dir1.office.example.org/ |
| nfs share homes | [files](services.md#service-files) | [store](hosts/store.md) | files.example.org:/srv/homes | tcp/2049 | group [staff](flows/index.md#group-staff), segment [office](network/office.md) |  |
| nfs share scratch | [files](services.md#service-files) | [store](hosts/store.md) | files.example.org:/srv/scratch | tcp/2049 | group [staff](flows/index.md#group-staff), segment [office](network/office.md) |  |
| nfs share user-scratch | [files](services.md#service-files) | [store](hosts/store.md) | files.example.org:/srv/user-scratch | tcp/2049 | group [staff](flows/index.md#group-staff), segment [office](network/office.md) |  |

## Host names

The names that resolve to each host, the web addresses above left out.

| Host | Names |
|---|---|
| [acme1](hosts/acme1.md) | acme1.admin.example.org |
| [anchor1](hosts/anchor1.md) | anchor1.admin.example.org |
| [desk1](hosts/desk1.md) | desk1.office.example.org |
| [dir1](hosts/dir1.md) | dir1.office.example.org, ipa-ca.example.org |
| [fw](hosts/fw.md) | fw.admin.example.org, fw.guest.example.org, fw.office.example.org, gw.example.org, vpn.example.org |
| [hv1](hosts/hv1.md) | hv1-bmc.admin.example.org, hv1.admin.example.org, hv1.office.example.org |
| [jump](hosts/jump.md) | jump.example.org, jump.office.example.org, old-wiki.example.org |
| [store](hosts/store.md) | files.example.org, store.example.org, store.office.example.org |
| [ups1](hosts/ups1.md) | ups1.admin.example.org |
| [vm1](hosts/vm1.md) | vm1.guest.example.org, vm1.office.example.org |
