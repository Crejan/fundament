# First install of a site

*Task.*

A site whose model is written and whose hosts are not yet installed or converged: what must exist
before the first run, the order of the first hosts, and what the product offers for the machines
nothing can install yet. Adding one host to a running site is [add-host.md](add-host.md).

## Before anything runs

| What | Where | Done when |
|---|---|---|
| The site repository | a git repository on `main`, `site.yml` with `release` pinned to the installed release, three numbers and quoted, as `fundament --version` prints it ([../converge/index.md#the-release-pin](../converge/index.md#the-release-pin)) | `fundament check` exits 0 or only with findings the first run expects |
| The first `policy.lock` | `fundament flows --baseline`, committed | `fundament flows` exits 0 |
| A controller with the release | `fundament --version` prints `release v<pinned>`; a source tree or an untagged or changed build prints `not a release: ...`, and a verb that opens the store or reaches a host refuses it ([../converge/index.md#the-release-pin](../converge/index.md#the-release-pin)); `ssh`, `ssh-agent`, `ssh-add`, `git`, `git-crypt` on `PATH` ([new-controller.md](new-controller.md)) | |
| The store | `fundament secret init-store --remote <url>`, `fundament secret check` | `fundament secret status` answers `usable` |
| The automation key | `fundament secret init site/automation-key`, then commit `public/site/automation-key.pub` | the half is tracked; every verb that reaches a host needs it (exit 3 without) |
| The imported slots | `fundament secret slots`: every line with `gate=stop` and `required=yes` is a value the operator imports with `fundament secret put <ref> --from-file <file>` | a converge's secret gate names every missing one of its run and stops with exit 3 |
| The automation key on the first hosts | root's authorized keys on each host the converge reaches first | the converge logs in as root with that key only |

- `gate=generate` slots need nothing: the secret gate of the first converge that targets their host
  creates them. Where a value exists already (a pool key, a repository password, an appliance's
  API pair), import it first: a generated value opens nothing that exists
  ([../converge/index.md#the-secret-store-the-operators-half](../converge/index.md#the-secret-store-the-operators-half)).
- `gate=mint` slots are made by the roles at converge, the chat bots among them where a chat
  service of the site writes them ([The chat server's bots](#the-chat-servers-bots));
  `required=no` slots switch their feature off while empty.
- The automation key reaches a host by the install: the boot service's user-data and the ISO put
  it in root's key file, `lxc_container` and `proxmox_vm` put it into the guests they create. On a
  machine installed by hand it goes into `/root/.ssh/authorized_keys` by hand. From the host's
  first converge on, `fundament.linux.admin_keys` owns root's key file
  ([../linux.md#admin_keys](../linux.md#admin_keys)).

## The order of the first hosts

A converge runs one play per tier, in the order `appliance`, `hypervisor`, `identity`, `storage`,
`shared`, `client`, `hub` (`entities.TIERS`). A host's tier is derived (`operations.tier_of`):
`appliance` by kind, `hypervisor` by a class that carries guests or a guest placed on it, else the
earliest tier of the services it provides (a type's `tier`, else `identity` for the directory,
`storage` for a type that exports shares, else `shared`), else `client`. `fundament doc`
lists the hosts by tier on its start page and per host the converge command and its hubs in
`operations.md`.

The appliance tier converges nothing: the `firewall` class is not `managed`, and its own plays
run it ([The appliance](#the-appliance)). Each later tier is a converge, limited to the hosts that
exist:

```
fundament converge --limit <host or class> --no-hubs --check
fundament converge --limit <host or class> --no-hubs
```

- `--limit` names a model host or a class, repeatable, never a pattern. Without `--limit` the run
  takes every managed host that is not `planned`: one not yet installed and not planned fails as
  unreachable (exit 1) while the others go on, and the gate has written its host key's half
  before it was ever reached ([question b](#b-what-trust-does-a-first-contact-get)). A site that
  goes live in steps plans the hosts that are not there ([A site that goes live in
  steps](#a-site-that-goes-live-in-steps)).
- A chat server of the site writes bots that other hosts read: converge its host before them, or
  in one run with them ([The chat server's bots](#the-chat-servers-bots)).
- `--no-hubs` keeps out the hubs a limit adds. Use it until the hubs exist ([question a](#a-skipping-the-hubs-before-the-monitoring-hub-exists)).
- A directory converges before its realm members: it arms their host entries. After its first
  converge, copy its CA file into `public/realm-ca.pem` and commit it
  ([../identity.md#what-a-site-does-by-hand](../identity.md#what-a-site-does-by-hand)). A Linux
  responder without a `ca` service waits for that file, and a cloud start commits it last
  ([A directory server and no ca service](#a-directory-server-and-no-ca-service)).
- When the hubs (the monitoring hub, resolvers, DHCP servers, routers, the directory, backup
  hosts: `inventory.hubs_of`) exist, converge them, or the whole site without `--limit`.

## The gates of each run

What must be true before a run may start, and what it leaves to do before the next. Every
converge and play also needs the site checkout clean on `main` (the boundary refuses a run while
the public halves of the last one are uncommitted) and the store `usable`.

| Run | May start when | Leaves |
|---|---|---|
| Any converge | every `stop` slot of the run imported: the targets' own and the hubs' (`host/<target>/...`), the one the runner connects with (`site/automation-key`) and what the targets read of the site-wide ones; a run that reaches every installed host asks for every site-wide one (`site/...` but a provider slot only controller plays read, every enabled person's, every identity account's), less those only a planned host reads and every required `stop` one no host of the run reads (`secret_slots.run_slots`); a chat bot its chat server's converge writes only where a target reads it and that server is no target, naming the server; else exit 3 naming them all. The targets load without a refused input (`fundament check` shows none for them), else the pre-flight refuses with exit 2 | public halves to commit (`commit:` lines) |
| The appliance's play | the box installed (by hand, or a router VM its node's converge created); its slots filled by `init` or `put`; its host key imported where it is a play target | the policy on the box |
| A hypervisor's first converge | the machine installed with the automation key in root's key file | its half and its generated slots; the guests it creates, absent before |
| A cluster member's first converge | `public/host/<member>/cluster-key.pub` and `public/host/<member>/ssh-host-key.pub` committed, the quorum device's half too: the cluster binding refuses the member without them ([../virt.md#proxmox_cluster](../virt.md#proxmox_cluster)). A half that is not the host's live key makes the probe refuse it ([question b](#b-what-trust-does-a-first-contact-get)): adopt the live key instead (`fundament secret put host/<member>/ssh-host-key --from-file <its private key file>`), or plan the `--rekey` run | |
| A container guest's creation (its node's converge) | its half committed before this run (`fundament secret init host/<guest>/ssh-host-key`, then commit `public/host/<guest>/ssh-host-key.pub`): the container is then born with its slot key. The node's run never makes the guest's key; without the half the guest is born with its own | the guest presenting its half from its first start |
| A guest's first converge | its node converged in this run or before; for a guest with ssh, the flow that admits the controller | its half, where it had none |
| The directory's first converge | its tier's predecessors | `public/realm-ca.pem` to copy from the server and commit by hand |
| A realm member's first converge | the directory converged (it arms the member's entry) and `public/realm-ca.pem` committed: until then `identity_client` is refused and so is the member as a target | |
| Each host's second converge | its half committed | the slot key installed (`ssh_host_key`) |
| The chat server's first converge | its tier's predecessors; `zulip_organization_name` and `zulip_organization_owner` stated | the organisation and each bot, its zuliprc in the store |
| A hub's converge, or the whole site | every host it derives from converged | |

```mermaid
flowchart LR
  A[appliance: its plays] --> H[hypervisor: node converge creates guests]
  H --> I[identity] --> S[storage] --> SH[shared] --> C[client] --> HB[hub]
```

## The chat server's bots

The alerting provider posts as a bot of the chat receiver, and the booking service of an estate as
a bot of the receiver the estate notifies. Where that bot lives on a chat service of the site
([../model/secrets.md#a-slot-a-converge-writes](../model/secrets.md#a-slot-a-converge-writes)),
the converge of its host makes it: the organisation where the server has none, then each bot, its
zuliprc into the slot. Nothing is imported. The site states the organisation's name and owner
(`fundament.edge.zulip.zulip_organization_name`, `zulip_organization_owner: {email, full_name}`).

A new site gets to a running chat without those values: converge the tiers before the chat
server's, then its host, by a limit that names none of the readers:

```
fundament converge --site <site directory> --limit <chat host> --no-hubs --check
fundament converge --site <site directory> --limit <chat host> --no-hubs
```

Then converge the readers, or the whole site. A run with the chat host and a reader applies the
chat server's roles first. A check run writes no bot: until the chat host's first real converge,
a check run that includes a reader fails at the reader's role, the value missing.

The owner is made without a password. With a sign-in at the site's issuer the owner signs in
there, under the address stated; without one the operator sets a password on the chat host:
`su zulip -c "/home/zulip/deployments/current/manage.py change_password -r '' <mail>"`.

## The very first machine

The boot service (a `pxe` service) installs machines over the network
([../enroll.md#the-chain](../enroll.md#the-chain)). Where it lives on one of the first
hypervisors, or on a guest of one, that hypervisor cannot be installed from it. What the product
offers:

- **The ISO.** `fundament iso build [--site DIR] [--layout bare-metal|vm] [--keyboard K]` builds
  the Ubuntu autoinstall medium from the `Image` of `kind: iso` whose `os` is of family
  ubuntu (`--release 26.04` names one where the site has several); `fundament iso usb [ISO]` writes
  it to a stick. It needs the `pxe` service in the model
  (its slots `service/<pxe>/install-passphrase` and `install-root-hash` are the install's disk key
  and root hash), `public/site/automation-key.pub`, and `xorriso` on the controller
  ([../enroll.md#the-image-builder](../enroll.md#the-image-builder)). It installs Ubuntu only;
  `make install` puts it into the installed tool
  ([install-release.md](install-release.md#build-and-install)).
- **The hypervisor.** The product has no unattended installer for a bare-metal Proxmox hypervisor (a rented VM gets Proxmox from `proxmox_install` on the Debian the provider ships, [../virt.md#proxmox_install](../virt.md#proxmox_install)). The boot
  service's menu carries the Proxmox installer as an interactive entry, and `enroll.pxe_install`
  refuses a host whose `os` is not the medium's. The first hypervisor is installed by hand from
  the vendor's medium, with the automation key in root's key file.
- **The host file.** `fundament adopt --class <class> [--apply]` writes a BMC machine
  into the model from its Redfish answers (host file, two attachment rows, the BMC login), whether
  or not an OS is on it; it installs nothing ([../enroll.md#adopt](../enroll.md#adopt)). Without
  Redfish the host file and rows are written by hand. `adopt` and `discover` need the DHCP
  provider reachable over SSH, which on a first install may not exist yet.
- **Not in the product:** a way to bring the boot service up before the machine it runs on, an
  unattended Proxmox install, or a step that writes the automation key onto a machine installed by
  hand.

A machine installed by hand then converges like any other: its first converge trusts its host key
on first use ([question b](#b-what-trust-does-a-first-contact-get)).

## Guests

A node's converge creates its guests: `lxc_container` and `proxmox_vm` (tier `hypervisor`) create
each one absent, with the automation key, and start it
([../virt.md#lxc_container](../virt.md#lxc_container), [../virt.md#proxmox_vm](../virt.md#proxmox_vm)).
The guest's own roles run in its own tier: limit the run to both, or converge the guest after its
node. A container the rules admit no ssh to is reached through its node (`pct`), and a container
with an ssh flow is still bootstrapped through its node first
([../converge/index.md#a-pct-guest](../converge/index.md#a-pct-guest)). A container whose half is
committed before its node's run is born with its slot key; the node's run never makes that key
([question b](#b-what-trust-does-a-first-contact-get)). A Debian 13 container from the Proxmox
template comes with `ssh.socket` enabled; its first converge moves sshd to `ssh.service`, one
restart of the listener that open sessions survive ([../linux.md#sshd](../linux.md#sshd)).

## The appliance

The appliance is not converged. Its plays take `-e fundament_firewall=<host>`
([../network.md#the-appliance](../network.md#the-appliance)):

- A router VM (an appliance with a `placement`) is created by its node's `proxmox_vm` from a
  FreeBSD image; `fundament play network.opnsense_build -e fundament_firewall=<host>` places
  the seed `config.xml` (`opnsense_bootstrap`), converts it to OPNsense and converges its policy.
- A box installed by hand gets only `fundament play network.opnsense_converge -e
  fundament_firewall=<host> --check`, then without `--check`; a box that is not disposable needs
  `-e opnsense_converge_target_confirmed=<host>`, a first run past hand-made items
  `-e opnsense_converge_takeover=true`.
- A play has no secret gate: the appliance's slots (`host/<fw>/api-key`, `api-secret`
  generated; imported `root-password-hash` on a router VM, `root-password` on a
  box installed by hand, which a converge writes to it where the box holds another
  ([../network.md#the-root-password](../network.md#the-root-password))) hold values before its play:
  `fundament secret init <ref>` for a generated one, `put` for an imported one or for the API
  pair a hand-installed box made. A play target's host key is imported before its play; missing,
  the run scans it, names the fingerprint and the ref, and exits 3
  ([../converge/index.md#host-keys](../converge/index.md#host-keys)).

## A gateway on a Linux host

Where the site's IKEv2 responder is a Linux host and the site has a `ca` service, the responder
needs the signer's revocation list and the signer may not exist yet (a guest the gateway itself
creates). The order is the gateway, its signer, the gateway's list
([../network.md#the-revocation-list-of-a-linux-responder](../network.md#the-revocation-list-of-a-linux-responder)):

| Step | Command | What you see |
|---|---|---|
| 1. the gateway | `fundament converge --limit <gateway> --no-hubs --check`, then without `--check` | the run passes. The check says `the real run fetches <url>. Without a current list the responder is installed and admits nobody`; the real run ends with `The responder is installed and admits nobody: no revocation list is held (no CRL from <url>: <reason>)`. On the host `systemctl is-active strongswan` prints `inactive`, and public SSH is open |
| 2. the signer | `fundament converge --limit <signer's host> --no-hubs` | `step-ca.service` active |
| 3. the gateway's list | `fundament converge --limit <gateway> --no-hubs` | a changed task `Enable and start the responder where a current revocation list is held`, no `admits nobody` line. `strongswan` is `active`, and public SSH closes within a minute |

The first start is that converge's, never the timer's: from the signer's first run on the timer
places the list (`journalctl -t ikev2-crl`: `the list held is current until <time>; a new list`)
and the unit stays disabled, so public SSH stays open until you run step 3. After that first start
the timer stops and starts the responder by itself.

Step 2 needs the controller to reach the signer's host while the responder does not run. Where the
gateway is a cloud VM the run goes through it ([below](#a-site-that-starts-in-the-cloud)). A
gateway that is no cloud VM has no public way: a controller whose only way there is its pool needs
another path to the signer's host before step 2.

If step 3 leaves the responder down, read the reason in `journalctl -t ikev2-crl`: the name does not
resolve on the gateway, nothing answers at it, or the list is refused with its reason.

### A site that starts in the cloud

The gateway is a cloud VM and the controller's segment (`site.yml` `controller`) is a pool its
responder ends. Until that responder runs there is no pool, so every run goes in by the gateway's
public side, where [the door](../network.md#the-ikev2-responder-of-a-linux-host) is open, and
reaches what lies behind the gateway through it. The runner chooses the way itself and says which
([../converge/index.md#the-way-to-a-cloud-vm](../converge/index.md#the-way-to-a-cloud-vm)). The
model needs: the gateway's public name (`names` with `public: true`), the flow from the controller
to the hosts' ssh (`{from: admin-sources, to: {service: sshd}}`), and on every other cloud VM a
`wireguard` interface that lists the gateway as its peer.

| Step | Command | What you see |
|---|---|---|
| 1. the instances | for the gateway and each other cloud VM `fundament play cloud.provision -e host=<vm> --check`, then without `--check`; the second is billable | the check: what would be ordered and which public names would be set, nothing ordered. Then the instance, and its public names pointed at the provider's address |
| 2. the gateway, dry | `fundament converge --limit <gateway> --no-hubs --check`, with `--at <gateway>=<address>` while its public name does not resolve (the address as the provider's console shows it) | `way to <gateway>:` its public name or the `--at` address; `first contact:` with a fingerprint |
| 3. the host key | compare that fingerprint with `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` in the provider's console of the instance; commit the `public/` files the report names | the same fingerprint. Another one: `ssh-keygen -R <gateway> -f <state>/known_hosts`, and nothing more is run against that address |
| 4. the gateway | `fundament converge --limit <gateway> --no-hubs`, with the same `--at` where step 2 needed it | `host key delivery pending` names it: this run installs the slot's key. The responder admits nobody, public SSH is open (step 1 of the table above); its containers are created |
| 5. behind it | `fundament converge --limit <guest or spoke> --no-hubs`, one or several | a container on the gateway hops through it on the gateway's own way. A spoke VM's first run reads `way to <vm>: its public name` (or give `--at`), checked as steps 2 and 3; from then on its firewall shuts its public side and the report reads `through <gateway>`; where the gateway still needs step 2's `--at`, that run takes the same one |
| 6. the signer | `fundament converge --limit <signer's host> --no-hubs` | through the gateway; `step-ca.service` active |
| 7. the first certificate | `fundament person vpn-cert <login> <request>`, then its import on the machine that dials ([below](#the-controllers-first-certificate)) | `<login>-<site>.pem` and `site-ca.pem`; the identity in the keychain and a VPN profile for it, not yet connected |
| 8. the gateway's list | `fundament converge --limit <gateway> --no-hubs`. **It closes public SSH** | `strongswan` active, public SSH closes within a minute |
| 9. the first dial | connect the controller's machine to the VPN ([../network.md#the-first-vpn-of-a-site](../network.md#the-first-vpn-of-a-site)), then `fundament converge --check` | every `way to <vm>:` line reads `its tunnel address` |

- A first contact trusts the key it is shown once and records it. Every later contact, at whatever
  address, checks that line or the committed half under the host's name; a half committed before
  the first contact makes it a refusal and a `--rekey` run instead
  ([question b](#b-what-trust-does-a-first-contact-get)).
- Once `fundament secret init host/<guest>/ssh-host-key` and the commit precede step 4, a
  container is born with its slot key and nothing about it is trusted on first use.
- Step 8 is a run of the gateway alone, and the one that starts the responder: once it runs, the
  door closes within a minute and no new connection opens at the public address. From step 6 until
  step 7's import, no run converges the gateway, so also no `fundament converge` without
  `--limit`.
- Keep a root session on the gateway open (`fundament ssh <gateway>`) from before step 8 until
  step 9 has passed: the door keeps established connections. If the VPN does not connect,
  `systemctl disable --now strongswan` there opens public SSH again within a minute, and step 8
  is run again once the cause is mended.
- A site without a `ca` service has no steps 6 to 8 and no list to wait for. Where the memberships
  are persons.yml's or a hosted directory's, which need no host to answer, its responder runs, and
  the door closes, from step 4: make the certificate before it, with
  `fundament play network.vpn_client_cert`
  ([../network.md#vpn-client-certificates](../network.md#vpn-client-certificates)). A site with a
  directory server of its own has [an order of its own](#a-directory-server-and-no-ca-service).
- Where a site has both a directory server and a `ca` service, step 7 asks the directory: converge
  its host and create the account first (steps 5 and 6 of
  [the table below](#a-directory-server-and-no-ca-service)).
- A host behind an appliance, and the appliance itself, have no way through the gateway's door.

### A directory server and no ca service

The first certificate needs the directory's answer, so the directory's host exists, with the
person's account on it, before the gateway's responder first starts. Without a `ca` service the
responder waits for that by itself: while `public/realm-ca.pem` is not in the site, a converge
installs it and keeps `strongswan` down, so public SSH stays open. Commit that file only after the
certificate is imported: from that commit on, the next converge of the gateway closes public SSH.

The directory is a guest of the gateway: the plays below reach it through the gateway's door. No
play reaches a directory on another cloud VM while the responder is down. Until step 8 neither the
gateway nor any other host converged here carries a class that joins the realm: a realm member is
refused as a target while the file is missing.

Steps 1 to 4 of the table above come first. Step 2 and step 4 say `The responder is installed and
admits nobody: public/realm-ca.pem is not in the site`; after step 4 `systemctl is-active
strongswan` on the gateway prints `inactive`, and the directory's guest is created. Where step 2
needed `--at`, each command below takes the same one. No run on real hosts has measured these
steps. Then:

| Step | Command | What you see |
|---|---|---|
| 5. the directory | `fundament converge --limit <directory's guest> --no-hubs`; commit the `public/` files the report names | through the gateway; `ipa.service` active |
| 6. the account | `fundament play identity.onboard -e person=<login> --check`, then without `--check` ([add-person.md](add-person.md)) | the entry with its profile's groups. The group that is the pool's `members` is among them, or add it by hand as that page says |
| 7. the first certificate | the key on the machine that dials, as [below](#the-controllers-first-certificate); then `fundament play network.vpn_client_cert -e person=<login> -e csr=<directory>/vpn.csr -e dest=<directory>/<login>-<site>.pem`, `<directory>` absolute; then the import, as below | `<login>:` and the pools it opens; `<login>-<site>.pem` and `site-ca.pem`; the identity in the keychain and a VPN profile for it, not yet connected |
| 8. the directory's CA | in the site: `fundament cp <directory's guest>:/etc/ipa/ca.crt public/realm-ca.pem`, then commit the file | the file holds the CA's certificate, and the commit takes it |
| 9. the responder | `fundament converge --limit <gateway> --no-hubs`. **It closes public SSH** | the changed tasks `Let the responder start` and `Start strongSwan where no signer keeps a list`; `strongswan` active, public SSH closes within a minute |
| 10. the first dial | as step 9 of the table above | every `way to <vm>:` line reads `its tunnel address` |

Keep a root session on the gateway open from before step 9 until step 10 has passed, as for step 8
above. If the VPN does not connect, `systemctl disable --now strongswan` there opens public SSH
again within a minute, and step 9 is run again once the cause is mended: a responder the converge
once let start is never held back again.

### The controller's first certificate

On a site with a `ca` service the online signer signs it, reached through the gateway's door;
without one the VPN CA does, on the controller (`fundament play network.vpn_client_cert`, in place
of the second table's command). The person is the one who administers, a row of persons.yml whom a
segment of the responder admits. The key is made on the machine that dials and never leaves it. How
it is kept there until `pledge` holds it is a proposal, not yet decided
([../adr/first-vpn-key-is-a-file-until-pledge-holds-it.md](../adr/first-vpn-key-is-a-file-until-pledge-holds-it.md)).
No Mac ran the commands of the first and third table.

On the Mac that dials, in the account that holds the VPN profile; `<login>` is also the request's
one common name:

| Command | What you see |
|---|---|
| `mkdir -m 700 ~/vpn-key && cd ~/vpn-key` | nothing |
| `/usr/bin/openssl ecparam -name prime256v1 -genkey -noout -out vpn.key && chmod 600 vpn.key` | nothing |
| `/usr/bin/openssl req -new -sha256 -key vpn.key -subj "/CN=<login>" -out vpn.csr` | `vpn.csr`, which holds no secret |

On the controller, with `vpn.csr` copied there:

| Command | What you see |
|---|---|
| `fundament person vpn-cert <login> vpn.csr --out <directory>`, with `--at <gateway>=<address>` where step 2 needed it | the memberships are asked, the signer signs; `<directory>/<login>-<site>.pem` (the certificate, then the signer's intermediate), valid until the date it names, and `<directory>/site-ca.pem`. With `--at`, `way to <gateway>:` names that address: it holds because the gateway's converge left a key of it here. Without one the command refuses, `no key of it is known here`, and nothing is signed |

Back on the Mac, with the two files in `~/vpn-key`:

| Command | What you see |
|---|---|
| `/usr/bin/openssl pkcs12 -export -inkey vpn.key -in <login>-<site>.pem -out vpn.p12` | it asks twice for a passphrase of your choice |
| `security import vpn.p12 -k ~/Library/Keychains/login.keychain-db -x` | it asks for that passphrase; `1 identity imported` |
| `security add-trusted-cert -r trustRoot -k ~/Library/Keychains/login.keychain-db site-ca.pem` | macOS asks for your password |
| `rm vpn.key vpn.p12` | nothing |
| System Settings, VPN, add an IKEv2 configuration: server address and remote ID the gateway's public name, local ID `<login>@<segment>.vpn.<base domain>`, authentication by certificate | the configuration, not yet connected |

A signer's certificate is its own: `fundament ca list <login>` shows it and `fundament ca revoke`
ends it. One of the VPN CA has no record and no revocation
([../network.md#vpn-client-certificates](../network.md#vpn-client-certificates)).

### A converge that fails

Run it again, with the same command and the same `--at`. The gateway's door is placed and opened in
phase `access`, before its firewall drops anything, and the converge waits for it: a run that fails
there or anywhere later leaves public SSH open while the responder does not run. A run that fails
earlier has shut nothing yet. Where the door cannot be opened, the run fails at that step, before
the firewall. A spoke with [a door of its own](#a-spokes-own-door) is shut between `ufw_base` and the
door's next tick: wait a minute.

Until the host's `sshd` policy has run (phase `harden`), the SSH the door leaves open is configured
as the provider's image configured it, as it was before the first converge.

### The responder is down later

strongSwan stopped, failed, or held back for want of a current revocation list (a signer away
longer than `crl_hours`): the pool is gone and the door opens within a minute. Nothing in the
files or the commands changes; run them off the VPN.

1. `fundament ssh <gateway>`. It prints `way to <gateway>: its public name <name> (<address>),
   which presents a key known for it; its tunnel address <address> does not answer`. The key is
   checked, nothing is trusted anew. Where the name does not resolve or points elsewhere, add
   `--at <gateway>=<address>`.
2. On the gateway read `systemctl status strongswan`, `journalctl -u strongswan` and
   `journalctl -t ikev2-crl`.
3. Repair by a converge, which takes the same way: the gateway (`--limit <gateway> --no-hubs`), or
   for a missing list first the signer's host, through the gateway, then the gateway.
4. Connect to the VPN again.

### A spoke's own door

A cloud VM behind the gateway has no door unless the site gives it one: its firewall shuts its
public side, and with its tunnel down the gateway cannot reach it either. A gateway rebuilt on another
address is no such case for a spoke that dials it by name with a `keepalive`: it finds the new address
by itself ([../network.md#a-peer-made-anew-at-another-address](../network.md#a-peer-made-anew-at-another-address)).
The door is the same one the gateway has, watching the handshake instead of the responder:

| What | Value |
|---|---|
| class on the spoke | `wireguard-fallback` |
| `wg_fallback_ssh_peer` | the gateway's public key, the content of `public/host/<gateway>/wireguard-<interface>.pub` |
| `wg_fallback_ssh_backend` | `ufw` |
| the spoke's peer entry for the gateway | with `keepalive`, or an idle tunnel reads as lost |
| `wg_fallback_ssh_interface` | the spoke's tunnel, where it is not `wg0` |

It opens public SSH, from any source and on keys only, while that handshake is absent or older than
the grace (15 minutes). The controller then takes the spoke's first public name, or `--at`. Whether
a spoke gets this is the site's choice: it is a second way in from the internet.

### Where only the provider's console helps

Nothing the product places on a host answers these. Find out before step 1 whether the provider
offers a console; where it offers none, each ends in the instance made anew.

- A gateway whose responder runs and that the controller cannot connect to (the network the
  controller sits in drops IKE, a certificate or profile on the controller's side is wrong). The
  door reads whether the responder runs, not whether anyone gets through, so it stays shut.
- A cloud VM whose tunnel is down and that has no door of its own. Not a spoke of a rebuilt gateway
  that finds it again by name
  ([the conditions](../network.md#a-peer-made-anew-at-another-address)).
- A tunnel that handshakes and carries nothing: a door that watches it stays shut.
- A host whose `sshd` does not run, or that does not boot, or whose network does not come up.

Step 3 above also reads the host key's fingerprint there. Without a console that first contact is
trusted unverified.

## A site that goes live in steps

The model holds the whole site, and a first step installs part of it. Mark each host of a later
step `planned: true` in its host file ([../model/hosts.md#the-states](../model/hosts.md#the-states)):
it keeps its services, flows and every derived set, so the rules the installed hosts render for
it and `policy.lock` are what they will be, and no run reaches it. Not `parked`: that leaves the
host out of every derived set, so the services its class provides and the flows from it stop
loading and its rules leave `policy.lock`, to come back at the installation.

- `fundament converge`, with no `--limit` and no `--no-hubs`, reaches exactly the installed
  hosts. A hub of a limited run that is planned is named in the summary and left out.
- The gate asks the run for what its hosts read. A slot only planned hosts read is asked of
  no run until the host is installed.
- `fundament check` says once per kind what an installed host would wait on from the planned
  ones ([../model/findings.md#finding-planned-service-waits](../model/findings.md#finding-planned-service-waits)).
  The line stays open until the host is installed: `check` is red while a step is outstanding,
  as meant, and `acknowledged.yml` is for what is accepted for good, not for a step not done yet.
- Installing a host is removing `planned: true`: commit, then converge it as
  [The order of the first hosts](#the-order-of-the-first-hosts) says. Nothing else in the site changes.

## Three questions

### a. Skipping the hubs before the monitoring hub exists

`--no-hubs` suffices, and a first converge needs it while a hub does not answer. A limit adds each managed host
`inventory.hubs_of` names (scrape, dns, dhcp, router, identity, backup) as hub-only
(`fundament_cli.converge.targets.targets`). A hub-only host runs phase 0 and its tier play's facts
and OS gate, and no role: every role include in `fundament.core.converge` skips
`fundament_run.hub_only`. So a refresh changes nothing on the hub today, and leaving it out loses
nothing. Without `--no-hubs`, a hub that is in the model but not installed:

- joins the run's slots (`converge.cli.converge`, `run_slots` over targets and hubs): a missing
  `stop` slot of the hub stops the run with exit 3 before any host, and the gate generates the
  hub's `generate` slots, its host key's half among them;
- fails as unreachable when its tier play gathers facts, after the targets converged: exit 1.

A hub the product does not manage (the appliance) and a managed hub no connection derives for are
dropped before the play and named on a `hub <name> dropped:` line. The hub's own converge, later,
renders what it derives from the new hosts.

### b. What trust does a first contact get?

Decided before the play (`ssh.trust`, then the probe in `converge.cli._probe`), reported on one
`host key accepted for <host>: ...` line per contacted host in `report.txt` and in `report.json`
(`host_trust`), which the runner also prints to stderr:

| The host at the run's start | Trust word | What happens |
|---|---|---|
| No public half, no carried line | `first-use` | `accept-new`: the first key it presents is recorded in `<state>/known_hosts`; the last report line lists it under `trusted on first use`, and a `first contact:` line gives the fingerprint to check out of band |
| A public half (from `fundament secret init` or an earlier gate) | `half`, planned; the probe decides | a container its node created after the half was committed presents its half: `half`, accepted. Any other host (a machine, a VM, a PXE install, a container that existed before the commit) presents its own key, neither half nor carried line: `refused`, exit 3, both fingerprints named. Check the fingerprint on the console, then `fundament converge --limit <host> --rekey <host>` |
| A public half, the host not answering yet (a guest its node creates in this run) | `unprobed` | strict on the half; a container is born with its slot key and its tasks verify against the half, and the next run reads `half`; a VM presents its own key and fails at its first task |
| A line carried from an earlier run, the half committed since | `carried-pre-delivery` | accepted; the converge installs the slot key |
| No half, a line carried for this alias from earlier runs | `carried` | strict on the carried line |
| No half, nothing carried by name, hashed lines in the carried file | `hashed-line-present` | first use, or a hashed line of the carried file that ssh enforces |
| A play target | `slot` | its imported slot value only |
| A host named by `--rekey` that presents neither its half nor its carried line | `rekey` | the key it presents is pinned for this run only, so the converge installs the slot key |

A container reached through `pct` gets no trust word of its own: its node is the contacted host.
So for a container guest, commit its half before its node's run creates it: the guest is born
with its slot key ([../virt.md#lxc_container](../virt.md#lxc_container)) and nothing is trusted
on first use. For a machine, a VM and a PXE install nothing changes: converge it before its half
exists; a half written before the host was ever reached (an `init`, or a run that included the
host while it was down) costs one out-of-band check and one `--rekey` run.

### c. What a dry run writes into the site's working tree

A `--check` run writes public halves. (On a host it refreshes the apt package lists and changes nothing else,
[../converge/index.md#the-package-lists](../converge/index.md#the-package-lists).) Phase 0 runs under `--check`: the pre-flight reads only, and the secret gate
(`fundament.core.secret_gate`, which runs in check mode on purpose) creates every missing
`generate` slot of the run in the store (the git-crypt provider commits and pushes each write) and writes each public half
into the checkout's `public/`, `public/host/<host>/ssh-host-key.pub` among them. The report names
each on a `generated:` and a `commit: public/...` line; the next run, `--check` or not, is refused
by the boundary until they are committed. A missing `stop` slot stops a `--check` run with exit 3
as it stops a real one, and so does a chat bot a target reads without its writer in the run;
any other `mint` slot is only listed (`to mint:`). Beside the site: the first
contacts are merged into `<state>/known_hosts`, and the outputs are kept under `<output>/<run-id>/`.

## Host key delivery

The first converge of a host without a half trusts it on first use and generates
`host/<host>/ssh-host-key`, writing its half. Commit it. The next converge accepts the carried
line (`carried-pre-delivery`, listed under `host key delivery pending`) and
`fundament.linux.ssh_host_key` installs the slot key; from the run after, the host presents its
half (`half`). [../linux.md#ssh_host_key](../linux.md#ssh_host_key).

A container guest takes a shorter path, with no first use: `fundament secret init
host/<guest>/ssh-host-key`, commit `public/host/<guest>/ssh-host-key.pub`, then the node's run
that creates the guest places the slot key in it before sshd first serves the controller; the
guest's first probe reads `half` (`unprobed` when the node and the guest share the run, which
then verifies the guest against the half).

## Who does what

- **Agent:** the model files, `fundament check`, `fundament flows --baseline`, the commit; the
  operator's list in order: the store, the imports by ref, the hand installs, the plays, each
  converge with its limit.
- **Operator:** the controller, the store, the imports, the hand installs and the automation key
  on them, the ISO, the plays, the converges, the out-of-band fingerprint checks, the commits of
  `public/`.

## Concept page

[../converge/index.md](../converge/index.md); the chain of a machine:
[../enroll.md#the-chain](../enroll.md#the-chain).

## Not needed

The boundary's and the snapshot's details, the hermetic Ansible settings, the store's providers.
