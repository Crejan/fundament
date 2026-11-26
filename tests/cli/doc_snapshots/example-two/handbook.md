<!-- findings.md -->
# Findings

What loads but a converge refuses, as `fundament check` lists it, by what found it. Reading
them: Read the findings (`operate/read-findings.md`).

## Hosts no connection reaches

Explained in `model/findings.md#finding-unreachable-host`.

- desk1: the controller reaches no ssh endpoint on it, and it is no container to reach through its node (198.51.100.84: no rule on desk1 admits it; 2001:db8:1:20::84: no rule on desk1 admits it)

## Role inputs without a value

Explained in `model/findings.md#finding-refused-input`.

- host desk1: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put --from-file site/automation-key KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host hv1: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put --from-file site/automation-key KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host hv1: public/site/automation-key.pub is missing; the installed machines trust the automation key: import or create it, then commit the file to the site
- host hv1: public/site/automation-key.pub is missing; lxc_container bootstraps its guests with the automation key's public half
- host hv2: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put --from-file site/automation-key KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host jump: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put --from-file site/automation-key KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host quorum: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put --from-file site/automation-key KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site
- host store: public/site/automation-key.pub is missing; admin_keys writes root's key file only with the automation key: import it (`fundament secret put --from-file site/automation-key KEYFILE`, or create one with `fundament secret init site/automation-key`), which writes that file, then commit the file to the site

## Managed hosts without their host key's half

Explained in `model/findings.md#finding-host-key-half-missing`.

- host desk1: public/host/desk1/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret SITE init host/desk1/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret SITE rm host/desk1/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host jump: public/host/jump/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret SITE init host/jump/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret SITE rm host/jump/ssh-host-key`, then init); commit the file, and the host's next converge installs the key
- host store: public/host/store/ssh-host-key.pub is missing, so no run, cluster or broker pins the key the host presents and its host key delivery is pending: `fundament secret SITE init host/store/ssh-host-key` writes the file (where init says the ref exists, the store holds it without its half: `fundament secret SITE rm host/store/ssh-host-key`, then init); commit the file, and the host's next converge installs the key

## Rights or limits that admit nobody

Explained in `model/findings.md#finding-entitlement-admits-nobody`.

- host desk1: entitlement realtime brings limits rtprio 90, nice -20, memlock unlimited, and no local user there is in its group ent-realtime, so it admits nobody; give a person with an account on desk1 the group in persons.yml

## No role writes the firewall

Explained in `model/findings.md#finding-no-firewall-role`.

- host hv1: no role writes its firewall; the 12 rules the model renders for it are not enforced, and policy.lock leaves them out
- host hv2: no role writes its firewall; the 16 rules the model renders for it are not enforced, and policy.lock leaves them out

## policy.lock and proposed rows

Explained in `model/findings.md#what-fundament-check-prints`; in depth: `model/policy.md#policylock`.

- policy.lock is missing; `fundament flows --baseline` writes it, and every change of the applied rules shows in it from then on

## The site's hand-written pages

Explained in `model/findings.md#what-fundament-check-prints`; in depth: `operate/site-pages.md#the-fixed-layout`.

- doc/handover.md is missing: contacts, contracts, physical facts, where controller state and the store key live (operate/site-pages.md#the-fixed-layout)
- doc/by-hand.md is missing: what is done by hand, outside any run (operate/site-pages.md#the-fixed-layout)
- doc/decisions.md is missing: the site's dated decisions (operate/site-pages.md#the-fixed-layout)
- doc/secrets-sources.md is missing: per slot where its value comes from, no values (operate/site-pages.md#the-fixed-layout)
<!-- index.md -->
# example-two

The site's handbook, generated by `fundament doc` from the model: change the model and build
again, never this page. What only a person knows is in [the site's own pages](#the-sites-own-pages).

| | |
|---|---|
| Site | example-two |
| Realm | EXAMPLE.NET |
| Domain | example.net |
| Accounts | local |
| Release | 0.6, pinned in `site.yml` ([operations](operations.md#the-release-pin)) |

## This tree

| Page | |
|---|---|
| [Where is what](where.md) | every web address, entry point and host name, with who may pass |
| [Reaching the site](reach.md) | how an administrator gets in, and what the model does not show |
| [Hosts](hosts/index.md) | 12 |
| [Network](network/index.md) | 8 segments |
| [Services](services.md) | 19 |
| [Flows](flows/index.md) | 30 |
| [Secrets](secrets.md) | 46 slots |
| [Operations](operations.md) | converge and play commands |
| [Storage](storage.md) | |
| [People](people.md) | 2 persons |
| [Findings](findings.md) | 20 |
| [Catalogue](reference/catalogue/index.md) | what the release ships: classes, service types, profiles, roles |

## Hosts by converge tier

A whole converge runs the tiers in this order; each host's command is on
[operations](operations.md).

### appliance

| Host | Kind | Classes |
|---|---|---|
| [core](hosts/core.md) | appliance |  |
| [fw](hosts/fw.md) | appliance | firewall |

### hypervisor

| Host | Kind | Classes |
|---|---|---|
| [hv1](hosts/hv1.md) | machine | hypervisor |
| [hv2](hosts/hv2.md) | machine | hypervisor |

### storage

| Host | Kind | Classes |
|---|---|---|
| [store](hosts/store.md) | container | file-server |

### shared

| Host | Kind | Classes |
|---|---|---|
| [jump](hosts/jump.md) | container | bastion |
| [quorum](hosts/quorum.md) | container | managed |

### client

| Host | Kind | Classes |
|---|---|---|
| [desk1](hosts/desk1.md) | machine | family-desk |

### play target

| Host | Kind | Classes |
|---|---|---|
| [lab1](hosts/lab1.md) | machine |  |

### not converged

| Host | Kind | Classes |
|---|---|---|
| [probe](hosts/probe.md) | machine |  |
| [rlm](hosts/rlm.md) | device |  |
| [ups1](hosts/ups1.md) | device |  |

## Services

| Service | Type | On |
|---|---|---|
| chat | chat | [store](hosts/store.md) |
| cloud-license | dcv-license | [rlm](hosts/rlm.md) |
| cloud-names | dns-zone | [hv2](hosts/hv2.md) |
| dhcp | dhcp | [fw](hosts/fw.md) |
| ike | ikev2 | [fw](hosts/fw.md) |
| jump-seat | dcv | [jump](hosts/jump.md) |
| lab-names | dns-zone | [hv2](hosts/hv2.md) |
| logs | syslog | [hv1](hosts/hv1.md) |
| mesh | mesh-peer | [hv1](hosts/hv1.md) |
| netboot | pxe | [hv1](hosts/hv1.md) |
| nfsfiles | nfs | [store](hosts/store.md) |
| portal-login | http-app | [fw](hosts/fw.md) |
| quorum | qnetd | [quorum](hosts/quorum.md) |
| resolver | dns | [hv1](hosts/hv1.md) |
| signer | ca | [hv2](hosts/hv2.md) |
| smbfiles | smb | [store](hosts/store.md) |
| spoke-metrics | http-app | [probe](hosts/probe.md) |
| sshd | ssh | [desk1](hosts/desk1.md), [hv1](hosts/hv1.md), [hv2](hosts/hv2.md), [jump](hosts/jump.md), [quorum](hosts/quorum.md), [store](hosts/store.md) |
| time | ntp | [hv1](hosts/hv1.md) |

## People

- Accounts: persons 2, identity groups 4, backend local: [people](people.md).
- Who logs in where and with which grants: [people](people.md#who-logs-in-where).
- Entitlements in force, with their group and what they bring:
    - realtime (ent-realtime): limits rtprio 90, nice -20, memlock unlimited
- Root: break-glass login for carol; who runs commands as root, per host: [people](people.md#root).

## Findings

20 findings, as `fundament check` lists them: [findings](findings.md).

## The site's own pages

Kept by hand under the site's `doc/`; a missing one is a gap in the handover.

| Page | What |
|---|---|
| handover.md: missing | Contacts, contracts, physical facts, where controller state and the store key live |
| by-hand.md: missing | What is done by hand, outside any run |
| decisions.md: missing | The site's dated decisions |
| secrets-sources.md: missing | Per slot where its value comes from, no values |

## The operations guide

Start at The change loop and the task map (`operate/index.md`): the change loop, who does which step, and the task map. One page per
task:

- Add a host (`operate/add-host.md`)
- Add a service (`operate/add-service.md`)
- Open a flow (`operate/open-flow.md`)
- Add a person (`operate/add-person.md`)
- Rotate a secret (`operate/rotate-secret.md`)
- Move the release pin (`operate/repin.md`)
- Read the findings (`operate/read-findings.md`)
- A failed converge (`operate/failed-converge.md`)
- Replace a host (`operate/replace-host.md`)
- A new controller (`operate/new-controller.md`)
- Build or change a site: which existing thing to use (`operate/build-site.md`); look in [the catalogue](reference/catalogue/index.md) first
- The site's hand-written pages (`operate/site-pages.md`)
<!-- operations.md -->
# Operations

The commands that run this site, from the model. They name the site directory `example-two`:
run them from the directory that holds it, or leave the name out inside it. Every run is
`--check` first. When one fails: A failed converge (`operate/failed-converge.md`). How an administrator gets in at all:
[reaching the site](reach.md).

## Converge

The whole site, every tier in order:

```
fundament converge example-two --check
fundament converge example-two
```

One host, with the hubs whose data includes it ("Refreshes": the run converges them too,
unless `--no-hubs`; "Not refreshed": hubs no converge reaches, which take the change from their
own play). A `--limit` also takes a class.

| Host | Tier | Command | Refreshes | Not refreshed |
|---|---|---|---|---|
| [hv1](hosts/hv1.md) | hypervisor | `fundament converge example-two --limit hv1` |  | fw (dhcp, router) |
| [hv2](hosts/hv2.md) | hypervisor | `fundament converge example-two --limit hv2` | hv1 (dns) | fw (dhcp, router) |
| [store](hosts/store.md) | storage | `fundament converge example-two --limit store` |  | fw (dhcp, router) |
| [jump](hosts/jump.md) | shared | `fundament converge example-two --limit jump` |  | fw (dhcp, router) |
| [quorum](hosts/quorum.md) | shared | `fundament converge example-two --limit quorum` | hv1 (dns) | fw (dhcp, router) |
| [desk1](hosts/desk1.md) | client | `fundament converge example-two --limit desk1` |  | fw (dhcp, router) |

A run refuses these hosts as targets until the model gives them a connection:

- desk1: the controller reaches no ssh endpoint on it, and it is no container to reach through its node (198.51.100.84: no rule on desk1 admits it; 2001:db8:1:20::84: no rule on desk1 admits it)

No run reaches probe, rlm, ups1: parked, a device, or without the `managed` class.

## Plays outside the converge

**The appliance fw.** No converge touches it; its policy comes from its own play:

```
fundament play example-two network.opnsense_converge -e fundament_firewall=fw --check
fundament play example-two network.opnsense_converge -e fundament_firewall=fw -e opnsense_converge_target_confirmed=fw
```

## Lifecycle playbooks

The playbooks of the collections this site runs, as `fundament play --list` names them; each
runs as `fundament play example-two <playbook> -e ...` with what its collection's page names.
Listed by collection; a playbook may not apply to this site's backend.

| Playbook | What it does |
|---|---|
| enroll.bmc_setup | First setup of a BMC host over Redfish, from the controller; the host needs no OS. |
| enroll.enroll | One-time setup of a machine after its install, before its first converge: disarm, interface names, the install passphrase replaced by the host's, the TPM binding, the MOK import. |
| enroll.pxe_disarm | Remove a host's armed files and per-host user-data; the same tasks enroll runs first. |
| enroll.pxe_install | Arm one host for an autoinstall on its next network boot; the flag stays until enroll or pxe_disarm. |
| identity.ca_intermediate | Mint or renew the online signer on the controller and write its certificate's public half. |
| identity.ca_revoke | Revoke at the online signer: one serial, or every certificate still valid of a person. |
| identity.ca_root | Re-issue the site CA's root with path length 1, its key, subject and expiry kept. |
| identity.export_realm | Read-only capture of the live realm into `dest` on the controller, for a diff. |
| identity.hbac_enforce | Turns the scoped HBAC rules into enforcement; never part of a converge. |
| identity.issue_certificate | Issues one person's certificate: `host` the directory server, `person` the login. |
| identity.offboard | Offboard a person at the hosted workspace directory: suspend, drop the groups, sign out, then end each service's sessions and revoke their certificates. |
| identity.onboard | Onboard a person at the hosted workspace directory: the user, its uid, POSIX account, SSH keys and the profile's groups. |
| identity.recovery_window | Opens or closes a person's recovery window. |
| identity.restore_directory | Restores a full archive that already lies on this server's backup storage. |
| identity.rotate_certificate | Revokes a person's live certificates (reason 4, superseded) and reissues. |
| linux.mok_enroll | Queue the MOK import of one host; a reboot through MokManager follows by hand. |
| linux.site_roles | Runs the site roles of one play target on its carrier, against the target over ssh. |
| network.opnsense_build | Convert a booted FreeBSD router VM into a seeded OPNsense, then converge its policy. |
| network.opnsense_converge | The appliance's policy from the model. |
| network.opnsense_portal | Upload the captive portal templates. |
| network.vpn_client_cert | Issues an IKEv2 client certificate from the site CA for one person (site-ca). |
| storage.empty_scratch | Empties one person's scratch directory on every server of a scratch share, keeping the directory. |
| storage.setup_zfs_pool | Creates one declared pool: never part of a converge. |
| virt.guest_state | Starts or stops one container guest whose run state is the operator's (presence on-demand), on its node. |

## The release pin

The site is written against release 0.6, stated as `release:` in `site.yml`. Every
command refuses another major.minor. Moving it: Move the release pin (`operate/repin.md`).

## The rule set and policy.lock

`fundament flows --site example-two` compares `policy.lock` with the rules the model
gives; `fundament flows --site example-two --apply` accepts them after review.
Now:

- policy.lock is missing; `fundament flows --baseline` writes it, and every change of the applied rules shows in it from then on
<!-- reach.md -->
# Reaching the site

How an administrator gets in, from the model: where the controller sits and what the rules
admit it to, the VPNs, the entries from outside and the appliance's console. Then, plainly,
what the model does not show. The names to type: [where is what](where.md).

## The controller

The converge runs from segment admin (`site.yml` `controller`), prefixes
198.51.100.0/26, 2001:db8:1:10::/64. Each run reaches its hosts this way:

| How | Hosts | Which |
|---|---|---|
| ssh, directly | 4 | hv1, hv2, lab1, quorum |
| `pct` on node hv1 | 2 | jump, store |
| refused, see the finding | 1 | desk1 |

What the rules admit from there, by the hosts' classes and the ports their services answer
on:

| Classes | Hosts | Ports |
|---|---|---|
| firewall | fw | udp/67 |
| hypervisor | hv2 | tcp/22, tcp/53, udp/53, tcp/443 |
| hypervisor | hv1 | tcp/22, tcp/53, udp/53, udp/67, udp/69, udp/123, tcp/514, udp/4011, tcp/6514, tcp/8080, udp/50000-50100, udp/51820 |
| machine | probe | tcp/9100 |
| managed | quorum | tcp/22, tcp/5403 |

## VPN

### remote

| | |
|---|---|
| Terminated on | [fw](hosts/fw.md), wireguard |
| A client dials | vpn.example.net, udp, port not stated |
| Who may connect | group family: carol, dave |

What its clients may reach:

| Classes | Hosts | Ports |
|---|---|---|
| hypervisor | hv2 | tcp/443 |

### roam

| | |
|---|---|
| Terminated on | [fw](hosts/fw.md), ipsec |
| A client dials | vpn.example.net, udp/500, udp/4500 |
| Who may connect | group family: carol, dave |

What its clients may reach:

| Classes | Hosts | Ports |
|---|---|---|
| file-server | store | tcp/445 |
| hypervisor | hv2 | tcp/443 |
| hypervisor | hv1 | tcp/53, udp/53 |

### Mesh overlay

The hosts that are peers of a mesh the provider runs; a peer that routes for segments carries
the mesh's clients onto them.

| Host | Service | Provider | Routes for |
|---|---|---|---|
| hv1 | mesh | overlay | admin |

## Entries from outside a service's segment

Forwards (a port on another host's address) and exposures (an address of the service's own on
a public segment).

| Service | Endpoint | Port | Entered at | Segment | Who may come | Provider |
|---|---|---|---|---|---|---|
| cloud-license | rlm | tcp/5053 | probe: 192.0.2.74 | remote (vpn) | anyone | rlm |
| cloud-license | isv | tcp/5054 | probe: 192.0.2.74 | remote (vpn) | anyone | rlm |
| portal-login | https | tcp/443 | fw: 198.51.100.129 | guest (guest) | anyone | fw |

## What the model does not show

- One controller location is modelled, not a machine: which machine it is, where its state and the store key live, and a second administrator's controller are not in the model.
- No path from the controller to desk1: the controller reaches no ssh endpoint on it, and it is no container to reach through its node (198.51.100.84: no rule on desk1 admits it; 2001:db8:1:20::84: no rule on desk1 admits it) (the finding kind unreachable-host).
- Who joins the mesh overlay, and with which address, is decided in the mesh provider's own management, not in the model.
- No ssh entry from outside is modelled (no forward or exposure of an ssh endpoint): from outside, an administrator comes in over a VPN or not at all.
- The appliance core has no management service in the model (a `firewall-gui` service): where its console answers is not stated.
- The appliance fw has no management service in the model (a `firewall-gui` service): where its console answers is not stated.

What only a person knows (where the controller's state and the store key live, who holds the
store key, the contacts): the site's `doc/handover.md`, which this site does not have yet; see The site's hand-written pages (`operate/site-pages.md`).
<!-- secrets.md -->
# Secrets

Every slot of the site, as `fundament secret example-two slots` lists it; the store was not
opened and no value is read. A `stop` slot's value comes from outside, by hand, from the
source the site's `doc/secrets-sources.md` states; `generate` and `mint` slots are filled by
the store or a play, unless the site states a source for one there too (a value it imported,
a host key adopted from a live host): that row names both. "Read by" names the hosts whose
run renders the slot; "every converge" is a site-wide slot each run checks; empty: the model
names no reader. Rotating one: Rotate a secret (`operate/rotate-secret.md`).

The site has no `doc/secrets-sources.md`: no `stop` slot states its source.

## stop

| Ref | Kind | Required | Read by | Source |
|---|---|---|---|---|
| `host/desk1/dkms-mok-cert` | blob | yes | [desk1](hosts/desk1.md) | no source stated |
| `host/desk1/dkms-mok-key` | blob | yes | [desk1](hosts/desk1.md) | no source stated |
| `host/fw/firmware-subscription` | blob | no | [fw](hosts/fw.md) | no source stated |
| `host/fw/root-password-hash` | hash | yes | [fw](hosts/fw.md) | no source stated |
| `host/hv1/bmc-login` | record | yes | [hv1](hosts/hv1.md) | no source stated |
| `host/hv2/bmc-login` | record | yes | [hv2](hosts/hv2.md) | no source stated |
| `host/lab1/become-password` | text | yes | [lab1](hosts/lab1.md) | no source stated |
| `host/lab1/ssh-host-key` | text | yes | [lab1](hosts/lab1.md) | no source stated |
| `host/probe/bmc-login` | record | yes | [probe](hosts/probe.md) | no source stated |
| `service/cloud-license/isv-settings` | blob | yes | [rlm](hosts/rlm.md) | no source stated |
| `service/cloud-license/license-file` | blob | yes | [rlm](hosts/rlm.md) | no source stated |
| `service/netboot/install-root-hash` | hash | yes | [hv1](hosts/hv1.md) | no source stated |
| `site/bmc/factory` | text | no | every converge | no source stated |
| `site/provider/far-box/admin-key` | blob | yes | every converge | no source stated |
| `site/provider/nimbus/lookup/token` | text | yes | [hv2](hosts/hv2.md) | no source stated |
| `site/provider/overlay/setup-key` | text | yes | [hv1](hosts/hv1.md) | no source stated |

## generate

| Ref | Kind | Generator | Required | Public half | Read by |
|---|---|---|---|---|---|
| `account/media/password` | text | password | yes |  | every converge |
| `host/desk1/mok-enroll-password` | text | password | yes |  | [desk1](hosts/desk1.md) |
| `host/desk1/ssh-host-key` | blob | ssh-key | yes | `public/host/desk1/ssh-host-key.pub` missing | [desk1](hosts/desk1.md) |
| `host/fw/api-key` | text | token | yes |  | [fw](hosts/fw.md) |
| `host/fw/api-secret` | text | token | yes |  | [fw](hosts/fw.md) |
| `host/fw/config-push-key` | blob | ssh-key | yes | `public/host/fw/config-push-key.pub` missing | [fw](hosts/fw.md) |
| `host/fw/wireguard-wg0` | text | wireguard | yes | `public/host/fw/wireguard-wg0.pub` missing | [fw](hosts/fw.md) |
| `host/hv1/bmc-admin-password` | text | password | yes |  | [hv1](hosts/hv1.md) |
| `host/hv1/cluster-key` | blob | ssh-key | yes | `public/host/hv1/cluster-key.pub` committed | [hv1](hosts/hv1.md) |
| `host/hv1/ssh-host-key` | blob | ssh-key | yes | `public/host/hv1/ssh-host-key.pub` committed | [hv1](hosts/hv1.md) |
| `host/hv2/bmc-admin-password` | text | password | yes |  | [hv2](hosts/hv2.md) |
| `host/hv2/cluster-key` | blob | ssh-key | yes | `public/host/hv2/cluster-key.pub` committed | [hv2](hosts/hv2.md) |
| `host/hv2/ssh-host-key` | blob | ssh-key | yes | `public/host/hv2/ssh-host-key.pub` committed | [hv2](hosts/hv2.md) |
| `host/jump/ssh-host-key` | blob | ssh-key | yes | `public/host/jump/ssh-host-key.pub` missing | [jump](hosts/jump.md) |
| `host/probe/bmc-admin-password` | text | password | yes |  | [probe](hosts/probe.md) |
| `host/probe/wireguard-wg0` | text | wireguard | yes | `public/host/probe/wireguard-wg0.pub` missing | [probe](hosts/probe.md) |
| `host/quorum/ssh-host-key` | blob | ssh-key | yes | `public/host/quorum/ssh-host-key.pub` committed | [quorum](hosts/quorum.md) |
| `host/store/ssh-host-key` | blob | ssh-key | yes | `public/host/store/ssh-host-key.pub` missing | [store](hosts/store.md) |
| `person/carol/password` | text | password | yes |  | [desk1](hosts/desk1.md), [hv1](hosts/hv1.md), [hv2](hosts/hv2.md), [jump](hosts/jump.md), [quorum](hosts/quorum.md), [store](hosts/store.md) |
| `person/carol/smb-password/smbfiles` | text | password | yes |  | [store](hosts/store.md) |
| `person/dave/password` | text | password | yes |  | [desk1](hosts/desk1.md) |
| `person/dave/smb-password/smbfiles` | text | password | yes |  | [store](hosts/store.md) |
| `service/netboot/install-passphrase` | text | password | yes |  | [desk1](hosts/desk1.md), [hv1](hosts/hv1.md), [hv2](hosts/hv2.md), [lab1](hosts/lab1.md), [probe](hosts/probe.md) |
| `site/automation-key` | blob | ssh-key | yes | `public/site/automation-key.pub` missing | every converge |
| `site/backup/far/key` | blob | ssh-key | yes | `public/site/backup/far/key.pub` missing | every converge |
| `site/backup/far/password` | text | password | yes |  | every converge |
| `site/ca/ssh` | blob | ssh-ca | yes | `public/site/ca/ssh.pub` committed | every converge |
| `site/ca/x509` | record | x509-ca | yes | `public/site/ca/x509.pub` committed | every converge |
| `site/provider/far-box/probe-key` | blob | ssh-key | yes | `public/site/provider/far-box/probe-key.pub` missing | every converge |

## mint

| Ref | Kind | Required | Read by |
|---|---|---|---|
| `site/ca/intermediate` | record | yes | every converge |
<!-- where.md -->
# Where is what

Every name of the site a person types, from the model: the web addresses first, then the
services addressed by name and port, then each host's names. How an administrator gets in:
[reaching the site](reach.md).

## Web addresses

The model publishes no name.

## Entry points and consoles

Services addressed by name and port rather than a URL, and the shares by server and export.

| What | Service | On | Name or address | Ports | Web console |
|---|---|---|---|---|---|
| VPN (IKEv2) | ike | fw | vpn.example.net | udp/500, udp/4500 |  |
| remote desktop | jump-seat | jump | jump.example.net, jump.office.example.net | tcp/8443, udp/8443 | https://jump.example.net:8443/ |
| smb share family | smbfiles | store | //files.example.net/family | tcp/445 |  |
| nfs share family-nfs | nfsfiles | store | files.example.net:/srv/family | tcp/2049 |  |
| nfs share scratch | nfsfiles | store | files.example.net:/srv/scratch | tcp/2049 |  |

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
