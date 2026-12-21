# Rotate a secret

*Task.*

Replace a stored value and get the new one to its consumers: one section per kind of slot. Each
section says whether **the product carries the rotation out** (the commands below, then a
converge of the named hosts) or whether it is **a hand step** (the consumer keeps its own copy,
or the role sets the value only at first install; the product changes nothing there). A hand
step is done at the tool and is not described by the product, except where the section names a
page or a role that holds the command. An agent never runs these commands: it writes them out
for the operator, complete, and says which run delivers the value.

## Files

None in the model, but for a person's approval keys (`persons.yml`). A slot with a pair generator
(`public=` in `fundament secret slots`) writes its public half to `public/<ref>.pub`, which
the operator commits. Store rules:
[../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates),
[../secret-store/cli.md#rules](../secret-store/cli.md#rules).

## The commands every section uses

On the controller, in the site directory (from elsewhere add `--site SITE`; SITE is that
directory), REF a line of `fundament secret slots`. A pointer (`shared_slots`, an entity's `secrets:`) is rotated at
its owner, for every entity that points there.

| Name | Commands | For |
|---|---|---|
| **new value** | `fundament secret rm REF`, then `fundament secret init REF` | a `generate` slot: the store makes the value. The gate of a converge would do the `init`; a play has no gate |
| **import** | `fundament secret put REF --from-file FILE --replace` | a `stop` slot, or a value made elsewhere. Refused on a `pinned` slot |
| **mint** | `fundament secret rm REF`, then the play or converge that mints; no `rm` where the slot has `replace: true` | a `mint` slot |
| **keep the old value** | `fundament secret get REF --to-file FILE`, a new file outside every checkout | before `rm`: the store does not give a removed value back |
| **read a value** | `fundament secret get REF --print` on a terminal, then clear the scrollback | a value a person types |
| **commit the half** | `git -C SITE add public`, `git -C SITE commit` | a pair, before the next run: it reads the committed half |
| **converge** | `fundament converge --limit HOST --check`, then without `--check` | the run that delivers |

`rm` and every `--replace` ask for the ref typed back. "On HOST" is a root shell there
(`fundament ssh HOST`); `fundament cp FILE HOST:PATH --owner root:root --mode 0400`
carries a key file over. Delete every file written with `--to-file` at the end, unless the section
says to keep it.

A section that names neither an `rm` nor a hand step first is safe in any order. Where it names a
hand step before the store's, **run no converge of that host in between**.

## Automation key

`site/automation-key`, pinned. By hand on every host, before the store:
[../linux.md#rotating-the-automation-key](../linux.md#rotating-the-automation-key) (the new public
line into `/etc/ssh/admin_keys/root`, `rm`, `put --from-file`, commit, converge). What is born with
the half (a container, an installer medium, a cloud image) takes the new one at its next build:
`fundament iso build`, `fundament play cloud.build_cloud_node_image`.

## A managed host's SSH host key

`host/HOST/ssh-host-key`. The product carries it out, with one out-of-band check.

1. New value (or import the private key file of a key to keep), commit the half.
2. `fundament converge --limit HOST --rekey HOST`. The host presents the old key, neither
   the new half nor a carried line; `--rekey` accepts it for this run
   ([../converge/index.md#host-keys](../converge/index.md#host-keys)). Check the fingerprint the
   report line names out of band. The converge installs the slot's key, removes the host's
   certificate, signs a new one and reloads sshd
   ([../linux.md#ssh_host_key](../linux.md#ssh_host_key)).
3. `fundament converge --limit HOST`: `host key accepted for HOST: its public half`.
4. `fundament converge`: the cluster members, the approval broker and the log sinks pin the
   new half, and on a directory site the host's directory entry takes it; until the directory
   server has converged, every realm machine refuses the host
   ([../identity.md#freeipa_server](../identity.md#freeipa_server)).

By hand: people who pinned the plain key remove it from their known hosts; who trusts the
site's SSH CA does nothing.

## A play target's host key and become password

`host/HOST/ssh-host-key` (`stop`, the public key lines) and `host/HOST/become-password`. By hand:
change the key or the password on the target, check the new fingerprint out of band, import. The
next run that contacts the target reads them
([../converge/index.md#host-keys](../converge/index.md#host-keys)).

## Keys between hosts

| Slot | Run | The run does | By hand |
|---|---|---|---|
| `host/HOST/carrier-key` | new value, commit the half | the next `fundament play linux.site_roles -e host=TARGET` installs it on the carrier | before that play: append the new half to the target login's `authorized_keys`; after it: remove the old line |
| `host/HOST/cluster-key` | new value, commit the half, `fundament converge` with every member and the quorum device in one run | `admin_keys` authorizes the new half on each of them, `proxmox_cluster` installs the private one as root's `id_rsa` | none; a limited run leaves members that do not know the key |
| `account/ACCOUNT/ssh-key` of `cert-push`, `log-pull`, `inventory-pull`, `anchor-sync`, `place-dcv` | new value, commit the half, `fundament converge` with the caller and every account host in one run | the caller's role replaces the private half, the account hosts the key line with a new expiry | none; a push or pull between the two halves of the run fails once and its next one works |
| `account/diag-agent/ssh-key` and any account whose caller is no host | the same; the account hosts only | the account hosts replace the key line | hand the private half to the caller: `get REF --to-file FILE` |

The account keys expire after a year (`expiry_days`): the yearly rotation is this row.

## Join password and LDAP client

| Slot | Run | The run does | By hand |
|---|---|---|---|
| `host/HOST/join-password` | new value, converge the directory, then HOST | arms an entry that holds no keytab; a joined host never reads it | none. A joined host's keytab: [replace-host.md](replace-host.md) |
| `host/HOST/ldap-client` | import (a record `{certificate, key}`), converge HOST | installs the pair, restarts SSSD | issue the pair in the provider's console first, revoke the old one there last |
| `site/ldap-client/NAME` (a shared client) | import (`put --replace`), converge every host on it | installs the pair on each, restarts SSSD | [rotate-shared-ldap-client.md](rotate-shared-ldap-client.md) |

## Proxmox subscription key

| Slot | Run | The run does | By hand |
|---|---|---|---|
| `host/HOST/proxmox-subscription` | import (the key as the shop gives it), converge HOST | sets the key where the node holds another or none, and refuses before it changes a repository if the vendor does not take it as active | buy the key for the node's socket count first |

## Disk passphrase

`host/HOST/disk-passphrase`. **Hand step; the product does not carry it out.** The
`disk_encryption` role reads the stored value only to open the LUKS device and bind the TPM slot
of clevis, and changes no key slot from a changed value
([../linux.md#disk_encryption](../linux.md#disk_encryption)): a converge with a new stored value
and an old device key stops at the role's probe and changes nothing. The key slot is changed on
the host at the LUKS tool, by hand, and is not described by the product (gap); the store then
holds the same value. Order: keep the old value (`get REF --to-file FILE`), new value, change
the slot on HOST with both, only then converge. With `shared_slots` REF is the owner, and the
slot is changed on every host that points there.

## A LUKS volume's key

`host/HOST/luks-VOLUME` (`fundament.virt.guest_volumes`, `fundament.edge.zulip`). **Hand step; the
product does not carry it out.** Both roles write the store's value into a key file on the host
(`guest_volumes`, the zulip role's key file) and add no key slot to the volume. A converge
after a bare `rm` and `init` leaves a volume that the key file no longer opens at the next boot.
Order: keep the old value, new value, add the new key to the volume on HOST at the LUKS tool by
hand (not described by the product: gap), only then converge HOST so the file matches, and
remove the old key slot.

## A ZFS pool's key

`host/HOST/zfs-key-POOL`. **Hand step; the product does not carry it out.** It runs no
`zfs change-key` ([../storage.md#zfs_pool](../storage.md#zfs_pool): not ported, it needs a store
action that archives the old key). A converge with a changed value and an unchanged file stops
at `secret_file` (`on_differ: fail`) and overwrites nothing. Snapshots sent raw before the
change and rotation pools not yet changed open with the old key only, so **keep the old value
and its file** (`get REF --to-file FILE`, a file outside every checkout). The change of the
pool's key is done at the ZFS tool by hand, on every pool that points at the slot, and is not
described by the product (gap); the store then holds the same value.

## A person's password

| Slot | Kind | Run | By hand |
|---|---|---|---|
| `person/LOGIN/password` (local site) | product | new value, converge the hosts that admit the person: `local_accounts` sets it on each | hand it over as at onboarding ([add-person.md](add-person.md#who-does-what)) |
| `person/LOGIN/initial-password` (hosted directory) | hand step | none: only `identity.onboard` reads it, for a user it creates | a live password is the provider's: reset it there |
| `person/LOGIN/smb-password/SERVICE` | site role | new value, converge the server: the product ships no role that reads it, so without a site role nothing changes ([../model/findings.md#finding-slot-unread](../model/findings.md#finding-slot-unread)) | tell the person |

A directory site's person has no password slot of use here; `ipa passwd LOGIN` on the directory
([../identity.md](../identity.md#what-a-site-does-by-hand)).

## A certificate

| Slot | Kind | Run | By hand |
|---|---|---|---|
| `person/LOGIN/certificate` (mint, replace) | product | `fundament play identity.rotate_certificate -e host=DIRECTORY -e person=LOGIN`: revokes the person's live certificates and issues a new one | rebuild and hand over a bundle made from the old one |
| `site/certificate/NAME` (mint, replace) | product for the issue | no `rm` (`replace: true`); converge the directory | revoke the old one on the directory at the tool by hand (gap) and install the new one where it is used |

## An account's password

`account/ACCOUNT/password` of a `bind` or `shared` account, and `account/ACCOUNT/keytab`.

- **On a directory site** a password is set on create only. Make the new value: keep the old one,
  new value, read it. On the directory, with an admin's ticket: `ipa passwd ACCOUNT`, the new
  value twice. **Then converge the directory**: an admin's reset expires the password at once, and
  the converge sets the account's far expiry again (`krbpasswordexpiration`); until then its binds
  fail. Then the account's reader: for the IdP's federation bind one converge of the IdP host with
  `fundament.identity.keycloak.keycloak_federation_force_bind_push: true` in `hosts/HOST.yml`
  `params`, removed after; for the access exporter the directory's own converge did it.
- **A shared account with `known_by`: hand step, a person is told.** The group's members know
  the password. No run rotates it when a member leaves or tells the group. The model's query
  `known_by(site, group)` (`people.py`) names the accounts a group's members know, and a person's
  offboarding lists them in its line `shared passwords`
  ([offboard-person.md](offboard-person.md)). The operator rotates each account found as above
  and tells the remaining members of the group out of band.
- **On a local site** no role sets a `shared` account's password: the slot is a finding, and the
  account takes keys.
- **A keytab** (mint): `rm`, converge the directory (it mints only while the slot is empty, and the
  old keytab is void from then), then the host that reads it: the seat manager's.

## The directory and the IdP

| Slot | Kind | What a converge does with a changed value | Procedure |
|---|---|---|---|
| `service/DIRECTORY/admin-password` | hand step | `freeipa_server` logs in as admin with it at every converge (`kinit`) and sets it only at the install (`--admin-password`) | change the admin's password on the directory (`ipa passwd admin`, [../identity.md](../identity.md#what-a-site-does-by-hand)), then import the same value and converge the directory |
| `service/DIRECTORY/directory-manager-password` | hand step | read only by the install (`--ds-password`) | change it at the directory server by hand (not described by the product: gap), then import so the store agrees |
| `service/IDP/admin-password` | product | `keycloak` (`master_admin.yml`) resets the permanent admin's password to the stored value at every converge, logging in with the old one or the bootstrap admin | new value, converge the IdP host |
| `service/IDP/bootstrap-password` | first install only | read only on an empty database (`keycloak-bootstrap.env.j2`); a changed value changes nothing | none; no rotation |
| `service/IDP/db-password` | product | `keycloak` sets the database user's password and writes it into the engine's configuration, then restarts the IdP | new value, converge the IdP host |

## OIDC secrets

| Slot | Run | By hand |
|---|---|---|
| `service/SERVICE/oidc-client-secret`, own IdP | new value, converge the service's host and the IdP's in one run: `fundament converge --limit HOST --limit IDPHOST` | none; logins fail between the two |
| the same, external issuer (`stop`) | import, converge the service's host | make the new secret at the issuer first, remove the old one there last. A client made anew has a new id too: import `service/SERVICE/oidc-client-id` in the same run |
| `site/portal/SEGMENT/oidc-client-secret` (own IdP) | new value, converge the IdP: `keycloak` sets the client's secret from it | enter it on the appliance's portal by hand (read the value; not described by the product: gap). With an external issuer the slot is a `stop` one: import the issuer's secret, and enter it on the appliance by hand; nothing in the product reads it |
| `site/relying-party/NAME/client-secret` (own IdP only) | import, converge the IdP: `keycloak` sets the client's secret from it | the party issues it; tell the party |

## Services and alerts

| Slot | Kind | Run | By hand |
|---|---|---|---|
| `service/DASHBOARDS/admin-password` | hand step | the `grafana` role writes `grafana.ini`, but the server takes the admin password only at its first start and keeps it in its database: a changed value changes nothing running. `identity.offboard` logs in as `admin` with the stored value (`grafana_revoke.yml`) and fails once it differs from the server's | make the server's admin password the stored one at the dashboards server, by hand (not described by the product: gap); the stored value and the server's must agree before an offboarding |
| `service/ISSUER/dns-env` | product | import, converge the issuer: `acme_issuer` writes `dns.env` from it | issue the DNS credential first, revoke the old one last |
| `service/UPS/snmp-auth-password`, `snmp-priv-password` | product | import, converge the host: `nut` writes them and restarts the server | set them on the UPS first |
| `service/LICENSE/license-file` | product | import, converge the host: `dcv_license_server` writes the file and re-reads it | none |
| `service/LICENSE/isv-settings` | hand step | the role writes `nice.set` with no handler: nothing re-reads it | restart the license server on the host by hand (not described by the product: gap) |
| `service/SERVICE/cookie-secret`, `secret-key` | product | new value, converge the host; everyone signs in again | none |
| `site/alerting/NAME/bot`, `site/alerting/NAME/token` | product | import, converge the alerting host: `alertmanager` writes them and restarts | issue the new one first, revoke the old one last |
| `site/estate/NAME/notifier` | product | import, converge the booking host: `booking` replaces the file | as above |
| a bot slot above that the chat server's converge writes (gate `mint`) | product, with a hand step in Zulip | the chat server writes an empty slot only; the reader's converge replaces its file | renew the bot's key in Zulip, `rm` the slot, converge the chat server, then the reader |
| `site/estate/NAME/node-key` | product | new value, commit the half, converge the booking host, `fundament play cloud.build_cloud_node_image -e host=<builder> -e version=<n.n>` | booked nodes and images from before keep the old half until they are rebuilt |

## Backup repositories

| Slot | Kind | What a converge does | Procedure |
|---|---|---|---|
| `site/backup/REPO/key` | product, with a hand step at the provider | `backup` replaces the key file on every host that writes REPO | keep the old value; new value; commit the half; put `public/site/backup/REPO/key.pub` into the account's `authorized_keys` at the provider (by hand) before the converge of every host that writes REPO; remove the old line there after |
| `site/backup/REPO/password` | hand step | `backup` replaces the password file and adds no key to the repository, so a converge alone leaves a repository the file no longer opens | add the new password as a key of the repository at the restic tool by hand (not described by the product: gap; a host whose entries on REPO are preserve's has no restic, so from a machine that has one), only then converge every host that writes REPO, and remove the old key. Keep the old value until the last |
| `site/provider/NAME/probe-key` (a `zfs-host` box) | product, with a hand step at the provider | `backup` replaces the quota probe's key file | new value; commit the half; put its line at the provider under the same forced command; converge the host that probes the quota; remove the old line |

## Provider credentials

By hand for each: issue the new one at the vendor first, revoke the old one after the last reader
ran. Import, then:

| Slot | What reads it |
|---|---|
| `site/provider/NAME/token` of `public-dns` | `fundament play cloud.sync_public_dns`, `cloud.provision`; a site role with `provider:NAME/token`: converge its host |
| `site/provider/NAME/ACCOUNT/token` | the `cloud.*` plays; converge the booking host and a zone's host |
| `site/provider/NAME/token` of `mesh` | `fundament play network.mesh_inventory`, `network.mesh_converge` |
| `site/provider/NAME/setup-key` | a peer that is not enrolled; no enrolled peer changes |
| `site/provider/NAME/admin-key` of `hosted-ldap` | `identity.onboard`, `identity.offboard`, `identity.person_status`, `network.vpn_groups`, `network.vpn_client_cert`, `network.vpn_list`, `network.vpn_sign` |
| `site/provider/NAME/service-account` | converge the gates' hosts |
| `site/provider/NAME/deploy-key` (generated) | new value, commit the half, authorize it at the host; `fundament play cloud.web_deploy -e service=SERVICE`; remove the old line |

## A WireGuard interface's key

| Slot | Kind | Run | By hand |
|---|---|---|---|
| `host/HOST/wireguard-INTERFACE` | hand step | `rm`, then `init` (or the gate): a new value, and the public half changes (`public/host/HOST/wireguard-INTERFACE.pub`, commit it). A converged host takes the new key at its next converge, and so does every converged peer that lists it, which restarts those tunnels | the appliance and any peer the product does not converge take the new public half by hand. A host reached only through the tunnel loses its run: converge it by its other address, or change both ends inside the same window |

## The appliance

| Slot | Kind | By hand | Then |
|---|---|---|---|
| `host/FW/api-key`, `api-secret` | product after a hand step | make a second key pair for the API user at the appliance | import both (`put REF --from-file FILE --replace`), `fundament play network.opnsense_converge -e fundament_firewall=FW --check`, then without `--check`; delete the old pair at the appliance |
| `host/FW/config-snapshot` | nothing to rotate | none | the converge's copy of the box's configuration. The keys inside it are rotated at the box; the store's history keeps the earlier ones |
| `host/FW/root-password` | product, a delivered box | the operator chooses the new password and writes it to a file, one line | `put REF --from-file FILE --replace`, `fundament play network.opnsense_converge -e fundament_firewall=FW --check`, then with `-e opnsense_converge_target_confirmed=FW`: the run finds root's hash is another's and writes it; log in with it before closing the session you have open ([../network.md#the-root-password](../network.md#the-root-password)). Delete the file |
| `host/FW/root-password-hash` | first install only, a router VM | none | `opnsense_bootstrap` reads it for a router VM's next build only; a changed value changes nothing running. The role's input names `openssl passwd -6` for the hash |
| `host/FW/firmware-subscription` | on a delivered box: product after the vendor's new key; on a router VM: first install only | the new key from the vendor | delivered box: `put REF --from-file FILE --replace`, `fundament play network.opnsense_converge -e fundament_firewall=FW --check`, then with `-e opnsense_converge_target_confirmed=FW`: the run writes the key ([../network.md#the-subscription-key](../network.md#the-subscription-key)). Router VM: `opnsense_bootstrap` reads it for the next build only |

## BMC, installer, MOK

- **`host/HOST/bmc-admin-password`.** `enroll.bmc_setup` logs in with the stored value or with the
  login record's, so the old one goes into the record first: a file with `user` and `password` (the
  old administrator password), `fundament secret put host/HOST/bmc-login --kind record
  --from-file FILE --replace`; new value; `fundament play enroll.bmc_setup -e host=HOST`. It
  moves the BMC login. The BIOS administrator password has no change the product can make from an
  unknown old one: check the play's report line, and set it in the BIOS where it does not say `set`
  or `already set`. A BMC without Redfish: by hand on the board, then import.
- **`host/HOST/bmc-login`**: import after a change on the board. **`site/bmc/factory`**: import.
- **`service/PXE/install-passphrase`**: new value, converge the boot host, with no install under
  way: `enroll` replaces the passphrase of the machines it installed. **`install-root-hash`**:
  import, converge the boot host; installed machines keep theirs.
- **`dkms-mok-key`, `dkms-mok-cert`**: hand step for the pair (made at the tool, not described by
  the product: gap); import both, then per host converge, `fundament play linux.mok_enroll
  -e host=HOST` and a reboot through MokManager at the console. Modules signed with the old key
  load until they are rebuilt and the old certificate is removed at the host by hand (gap).
  **`mok-enroll-password`**: new value; the next `linux.mok_enroll` uses it. Hosts without the
  directory client take a pair of their own, rotated the same way for them alone
  ([host-without-directory-client.md#the-module-signing-key](host-without-directory-client.md#the-module-signing-key)).

## The site CAs

Every site derives `site/ca/x509` and `site/ca/ssh`, and one with a VPN `site/ca/vpn`. There is no overlap: the new CA replaces the
old one, and what does not know it yet trusts nothing of the new one. Plan a window in which every
host converges.

- **`site/ca/x509`**, the root of every host TLS certificate, of NFS over TLS and of the
  appliance's IKEv2 server certificate.
  1. Keep the old value; new value; commit the half.
  2. `fundament converge`, then `fundament play network.opnsense_converge -e
     fundament_firewall=FW`: every leaf is signed again, since the one in place is not this CA's.
  3. By hand: every person's VPN profile gets the new certificate the device verifies the server
     by; what else imported the old root.
- **`site/ca/vpn`**, the root of persons' VPN certificates and of the online signer. Every
  person's certificate ends with it.
  1. Keep the old value; new value; commit the half.
  2. With a `ca` service: `fundament play identity.ca_intermediate`, commit
     `public/site/ca/intermediate.pub`, converge the signer's host.
  3. `fundament play network.opnsense_converge -e fundament_firewall=FW`.
  4. By hand: the connections of an appliance that keeps its own IPsec admit the new authority,
     the old one is removed there; every person enrols for a new certificate.
- **`site/ca/ssh`**, the host certificates' CA. By hand first: new value, and the new line of
  `public/site/ca/ssh.pub` into every client's `known_hosts` beside the old one. Commit the half,
  `fundament converge` (every host certificate is signed again), then remove the old line.
- **`site/ca/intermediate`**, the online signer (mint, replace): `fundament play
  identity.ca_intermediate` renews the certificate inside its window and keeps the key. A new key:
  `rm`, the play, commit the half, converge the `ca` service's host, then the appliance. Certificates of the old key are checked against a CRL nothing renews: issue
  them again.

## The approval keys

- **`site/ca/approvals`**, pinned: services and persons' machines trust its half, and there is no
  overlap. `rm`, `init`, commit the half; `fundament converge --limit BROKER --limit SERVICEHOST1 --limit SERVICEHOST2`
  (the broker's and the persons' certificates are signed again, the services get the half). By
  hand: every person's machine gets the new half. Between the two nobody can approve, and approvals
  under way are lost.
- **`service/BROKER/signing-key`**: new value, commit the half, converge the broker's host: the CA
  certifies the new half and the broker restarts. Nothing else pins it.
- **A person's four keys** are in no store: the person makes new ones on the machine with a new
  invitation and enrolment (`fundament person invite`, then `enrol`:
  [add-person.md#approval-keys](add-person.md#approval-keys)), which write the block `approval_keys`
  in `persons.yml` ([../model/people.md#approval-keys](../model/people.md#approval-keys)); commit,
  converge the broker's host: it signs the new certificates and drops the old ones. A lost machine
  is this, at once.

## A site's own slot

A slot of a site's class or service type goes by its gate: new value, import or mint, then the
converge of the host whose site role reads it. What the role does with a changed value is the
role's; the site states a hand step in its `doc/by-hand.md`.

A host key replaced on a host that runs a service for agents is something the persons see: a
`pledge` whose settings list the host with the old key refuses its requests and `pledge status`
shows it
([../model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services](../model/approvals.md#the-floor-for-a-site-that-pins-pledge-or-lists-its-services)).

## Commands the agent runs

| Command | Expect |
|---|---|
| `fundament secret slots` | the ref, kind, gate, generator and public file of the slot to rotate |
| `fundament doc` | the host page of the consumer: which role reads it, in which phase |

## Concept page

[../secret-store/index.md#slots-and-gates](../secret-store/index.md#slots-and-gates); where a
slot derives and who reads it: [../model/secrets.md](../model/secrets.md#who-reads-a-slot).

## Not needed

Providers, routes and the store's transaction; the generators' parameters.
