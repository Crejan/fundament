# fundament.cloud

*Explanation.*

A rented machine's life from the controller: the provider driver, the public zone, the tunnel hub's
firewall and the golden image of a booked node. Rows, phases and `after` reasons live in
`python/model/src/fundament_model/catalogue/profiles.yml`; the model's side (placement, registry,
estates, public records) is [model/cloud.md](model/cloud.md) and
[model/edge.md](model/edge.md#public-records). Options of each role: `meta/argument_specs.yml`.

| Role | Where it runs | Page section |
|---|---|---|
| `verda_provision` | a controller play: `provision`, `build_cloud_node_image`, `delete_cloud_vm` | [verda_provision](#verda_provision) |
| `ionos_dns_zone` | a controller play: `sync_public_dns` | [ionos_dns_zone, ionos_dns_record](#ionos_dns_zone-ionos_dns_record) |
| `ionos_dns_record` | a controller play: `provision` | [ionos_dns_zone, ionos_dns_record](#ionos_dns_zone-ionos_dns_record) |
| `hetzner_dns_zone` | a controller play: `sync_public_dns` | [hetzner_dns_zone, hetzner_dns_record](#hetzner_dns_zone-hetzner_dns_record) |
| `hetzner_dns_record` | a controller play: `provision` | [hetzner_dns_zone, hetzner_dns_record](#hetzner_dns_zone-hetzner_dns_record) |
| `cloud_hub_firewall` | profile `cloud-hub`, phase `access` | [cloud_hub_firewall](#cloud_hub_firewall) |
| `cloud_hub_listener_check` | profile `cloud-hub`, phase `harden` | [cloud_hub_listener_check](#cloud_hub_listener_check) |
| `cloud_node_image` | profile `cloud-node`, phase `os`; `build_cloud_node_image` | [cloud_node_image](#cloud_node_image) |
| `booking` | profile `base`, phase `service`, where a `cloud-booking` service is | [booking](#booking) |
| `node_anchor` | profile `base`, phase `service`, on the host of an estate's `node-anchor` service | [node_anchor](#node_anchor) |

Classes: `cloud-hub` (a machine or cloud VM terminating the node tunnel; `host_firewall` is false on
it, so no `ufw_base`; its container host is Proxmox VE 9 on Debian 13 through the class `hypervisor`,
[virt.md](virt.md), and every service on it answers only over the VPN, public ssh apart, until the site closes
it; [record](adr/cloud-hub-container-host-is-proxmox-ve-9-on-debian-13.md)), `cloud-node` (a cloud VM, the builder; booked nodes are no model hosts and take
their values from it).

## Controller plays

A driver runs where its credential is, on the controller, against an API: `hosts: localhost`, the
implicit one, no delegation. No profile row projects inputs onto it, so the playbooks bind through the
lookup `fundament.cloud.model`, a thin wrapper over the model: `provision <host>`
(`provision_inputs`), `public_dns` (`public_dns_inputs`), `provider <provider> <account>`
(`provider_credential`). It reads `fundament_site_dir`, which the inventory sets on `all`.

The lookup `fundament.core.secret` serves a task on the implicit localhost one thing: a
`site/provider/...` slot the play's run declares (`fundament_model.controller_refs`;
[secret-store/ansible.md](secret-store/ansible.md)). `provision` declares the token of every
placement's account and the public zone's, `delete_cloud_vm` the same, `build_cloud_node_image` the
placements' account tokens, `list_cloud_bases` every account's, `sync_public_dns` the public zone's,
`web_deploy` the deploy keys of the web-hosting targets. The token reaches a role input of a
controller play, never a host; a converge's gate checks a token only for a host of the run that
reads it, and still makes the generated deploy key. The lookup `fundament.cloud.model` also answers `web_deploy
<service>` (`web_deploy_inputs`).

A provider whose `driver` this collection does not ship fails by name before any request. It ships
`verda` for a `cloud` provider and `ionos` and `hetzner` for a `public-dns` provider.

| Playbook | Variables | What it does |
|---|---|---|
| `provision` | `host` | Creates or finds the instance from its placement, guards the address, points its dynamic public names at it; `fundament converge --limit <host>` follows. Billable. With `--check` and no instance yet it says the order and the names, and orders and writes nothing, and for a name the zone still holds it says where it points and that the real run repoints it; with an instance that is not running it says its state, and starts and awaits nothing. |
| `delete_cloud_vm` | `host` | Deletes the instance and every volume, then withdraws the host's dynamic public names (both zone drivers), so that none points at an address the provider gives to someone else. Where the provider holds no instance (it was deleted in its console, or by an earlier run) it says so and withdraws the names that remain. `--check` reads the zone and says which names it would withdraw. A deletion in the provider's console alone leaves the names in the zone until this play ran. |
| `list_cloud_bases` | `provider`, `account` | Prints each base image's id and name. |
| `sync_public_dns` | none | Reconciles the zone against `public_records`; a dynamic record stays with `provision`. A zone with no static record and no withdrawal ends with nothing to do. `--check` reads the zone, writes nothing and says what it would write. |
| `web_deploy` | `service` | Clones a static site's source at its ref, builds it (`make <target>`), mirrors the dist tree onto its `web-hosting` provider: a dry run whose differences are in the report, then the mirror; `--check` stops after the dry run. |
| `build_cloud_node_image` | `host` (the builder), `version`, optional `from_volume`, `teardown`, `cleanup`, `base_contains` | Bakes the image on the builder; deletes a failed builder unless `cleanup=false`; prints the registry row. Billable. |
| `update_cloud_node` | `host` (the class's model host), the extra variable `ansible_host` (the node), optional `force` | The user layer on a running node, seat-gated per role; never reboots. No command starts it: `fundament play` refuses `ansible_host`. |

The source's other playbooks: `provision_booking` is `provision` plus the booking host's rows, its users
table is the booking service's ([booking](#booking));
`cloud` (a dropped vendor's workstations over a dynamic inventory) has no successor.

All run by [`fundament play`](converge/index.md#fundament-play).

## verda_provision

Finds a non-deleted instance by hostname, starts it if offline, or creates it: one attempt on an explicit
type, or with `location: auto` the cheapest (type, location) that supports the image, walking past capacity
refusals. Waits for running with an address, records `verda_provision_public_ip` as a controller fact, adds
the host to the run at that address, root, `accept-new`.

Candidates: a placement may state `candidates`, the site's ordered rows `{instance_type, location}`,
instead of one type and location. The play first finds the host at the provider by its name: an instance
that exists is reused where it is, whatever the list says now, and where it is none of the rows the run
says so and moves nothing. A create walks the rows in the site's order and takes the first the provider
accepts; a capacity refusal (503 `service_unavailable`) moves to the next row, any other error stops the run
at once, and when no row is free the run fails naming each row with the provider's answer and orders nothing.
Nothing outside the rows is ever ordered: not a cheaper type, not another location. Where a volume
named like the host's own (its OS volume, its data volume) lies in a location, only the rows of that location
are eligible, and where no row is the run stops and orders nothing. With `--check` and no instance the play
reads the provider's availability and says, one line per row in order, `taken: the first row with capacity now`,
or not and why (`no capacity now`, `the provider does not list this type`, `not the location of the host's
volumes`), and that capacity can change before the order, when the real run takes the next free row of the
same list. The real run says which row it took and why it passed the rows before it. A site's hand script
that shows the line before a billable order shows these lines: the order may take any of them, none else.
`candidates` differs from `location: auto`: `auto` lets the provider's price decide, ignores the stated type
and takes any location; `candidates` is the site's order, and its locations are where the site says its data
may lie. A site that cares where data lies uses rows; `auto` stays for the bake target. The model cannot know
where an instance is without a provider call, so the finding that an instance is outside its rows belongs
to this play's check run, not to `fundament check`.

Image: a placement's `image` resolves by name; `{template: <family>}` is the newest registry row's name,
resolved to a volume in the location, a detached copy first. So a template takes a stated location: the
model refuses it with `location: auto`, and with `candidates` whose rows name more than one location.

The name is the provider's, as its API lists it: the plain Debian 13 image is `Debian 13`, and the CUDA and
Kubernetes variants beside it are other names. A name the API does not list fails the dry run too, with the
names it does list. The host is reached as root on `/usr/bin/python3` for a Debian image as for an Ubuntu
one; the provider's public documentation states neither for an image, so the first real run shows them.

Traps, all in the module's seam (`plugins/module_utils/verda.py`):

- The delete call reads its volume list three ways: empty keeps every volume, omitted deletes the OS
  volume, listed ids delete those. A hand-written delete is the one way to lose a golden image; only
  `action: absent_keep_volume` and `absent` issue one.
- Attach and detach need the instance offline; a volume for a new instance goes in the create body.
- The API says running before sshd answers: a following play waits for SSH.
- The public address is recycled: never a model value, an identity or a known-hosts key.
- Instance names are not unique at the provider: idempotency is as good as the site's naming (the model
  refuses two hosts of one name per account).

### A host born with a key of the controller's own

A host the model marks `presence: ephemeral` (its own or its class's) and places at Verda is born
with a host key the controller made for that one instance, so its first converge needs no
`--rekey` and no out-of-band check ([record](adr/a-short-lived-cloud-vm-is-born-with-a-key-the-controller-made.md)).
When the provision creates the instance it makes an Ed25519 pair with `ssh-keygen` in a private
directory of the run, orders the instance with an inline `startup_script` that places the private
half as the instance's only host key, restarts sshd and removes every copy of itself and of the
key it can reach, carries the public line for the host (the host's earlier lines are replaced),
and removes its own copy of the private half once the order was made. The first converge then
presents exactly the carried key (`the line carried for it`) and refuses any other before the
play; it installs the slot's key, and the run after it takes the public half and drops the line
([converge/index.md#host-keys](converge/index.md#host-keys)). The slot's key never leaves the
controller. An instance that exists is left as it is. A check run says that the instance is born
with such a key and shows no script.

Traps:

- The inline script is sent once with the order: not stored in the project's script list, not
  readable through `/v1/scripts`, and never in the play's output. What the provider keeps of it
  and where the instance keeps it are not stated by the provider's documentation; read on the
  instance by the try below.
- A host that answers before the script ran presents the image's own key and is refused: converge
  again once the script has run.
- A run killed between the order and the carried line leaves a host born with a key nobody
  carries: converge it with `--rekey` after a check, or delete it and provision again.
- The key is an Ed25519 key: the script removes the instance's other host keys.

#### The try on one real instance

`tools/probe/verda_first_contact.py` is the hand try on one real instance (the operator's, on the
Mac, in a shell of the controller account, billable): it names the site and the provider account
the order is billed to and the type and location the check run printed, asks once, shows that the
first contact presents the carried key and another key is refused, lists what the instance keeps
of the script and the key, runs the first converge's host-key phase, shows the carried line gone,
and deletes the instance on every way out, saying so with its id.

A site pins a release, and every product command that opens the store or reaches a host refuses a
build that is not that release unless the run asks `fundament --other-release COMMAND`
([converge/index.md](converge/index.md#the-release-pin)). The try runs on a build of a commit, so
it takes `--trial COMMIT` (40 hex digits): the tool named by `--fundament` must say it is built
from that commit, and every product command the script runs is given `--other-release`; the
product warns in the first and the last line of each. Without `--trial` the script gives none,
and on a site that pins another release the check run stops with the product's own refusal. The
tool for the try is made beside the installed one, in a directory of the try's own, so the tool
that converges the site is not replaced (`make install` would replace it).

1. **The tool beside the pinned one**, once, about 10 minutes, in the controller account (git,
   make, uv and the Python of `.python-version` as for `make install`; the account's clone of
   the product is `~/.local/share/fundament/product`, which the account's set-up with `--trial`
   makes, else `git clone --no-local <the URL `git remote get-url origin` prints in your own
   product checkout> ~/.local/share/fundament/product`). `COMMIT` is the product commit the try
   is on:

   ```
   export PATH="$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"
   P=$HOME/.local/share/fundament/product
   T=$HOME/.local/share/fundament/trial-tool
   git -C "$P" fetch origin && git -C "$P" checkout --detach COMMIT && cd "$P"
   make wheels DIST="$T/dist"
   env UV_TOOL_DIR="$T/tool" UV_TOOL_BIN_DIR="$T/bin" uv tool install \
       --python "$(cat .python-version)" --no-python-downloads \
       --find-links "$T/dist" --constraints "$T/dist/constraints.txt" \
       "$T"/dist/fundament_cli-*.whl
   "$T/bin/fundament" --version
   ```

   The last line reads `fundament <version> (not a release: ...; built from COMMIT)`.
   `fundament --version` without the path still names the pinned release: the installed tool is
   as it was.
2. **The dry run**, about a minute, orders nothing. Run it from inside the site directory (the
   one that holds `site.yml`, on its main branch, clean): the script takes the nearest
   `site.yml` at or above where it is run, says which site that is and stops where there is none.
   `--host` is the model's name of the cloud VM, a golden-image builder for example:

   ```
   python3 "$P/tools/probe/verda_first_contact.py" --host <host> --trial COMMIT \
       --fundament "$T/bin/fundament" --dry-run
   ```

   It ends `RESULT: PASS (dry run: nothing was ordered; TRIAL on product commit COMMIT ...)`.
   Before that the cost lines name the site, the provider and account of the host's placement
   (the project whose token the slot `site/provider/<provider>/<account>/token` holds) and what
   the check run said it would order.
   Before the cost lines the script checks, without an address and before anything is ordered,
   that the tool is built from the commit, that the host is a host of the site, that the check
   run ends well, that no instance named like the host exists and that the model marks the host
   short-lived at the provider. It also prints what `fundament check` lists of the host: a
   finding that is a refused input of the host (a tunnel peer's public half that is missing, for
   one) stops the first converge at its pre-flight, which runs before every phase whatever
   `--tags` says (`playbooks/converge.yml`, phase 0), so such a try orders for nothing; the
   product does not mark which finding is such a refusal, so the script shows them and the
   operator reads them. What the script cannot know before the order is a stop slot the
   converge gates for the host and the store does not hold (a slot the operator brings, a host's
   LDAP client record for one): no product command names the slots a converge of one host gates
   without an address. Such a try ends at its first converge, at once, with the product's
   reason in the `STOPPED` line, and the instance is deleted: only a host key refused before the
   play (`host key(s) refused before the play`) is polled again, every 30 s up to six minutes;
   any other exit 3 is not.
3. **The try**, 10 to 20 minutes, billable: the same command without `--dry-run`. It asks once;
   `order` orders, anything else stops with nothing ordered. It ends `RESULT: PASS` or
   `RESULT: STOPPED at "<step>": <reason>` and says `instance <id> of <host>: deleted with its
   volumes`; `NOT CONFIRMED DELETED` names what to delete in the provider's console. The log is
   `~/Library/Logs/fundament/verda-first-contact-<time>-<pid>.log` of the controller account.

It costs one instance of the type and location the check run printed (spot where it says spot)
and its OS volume, from the order until the script's delete. It leaves the host's key slot in the
store (a commit of the store clone, made by the first converge, which its report names), the
slot's public half under `public/host/<host>/` in the site (uncommitted), the log, and the
directory of step 1. To take it back:
`"$T/bin/fundament" secret --site <site directory> rm host/<host>/ssh-host-key` (it asks for the
ref typed back) removes the slot and its public half, a second store commit; to keep the host's
key instead, commit the public half. Last, `rm -rf "$HOME/.local/share/fundament/trial-tool"`
removes the tool beside the pinned one.

## ionos_dns_zone, ionos_dns_record

`ionos_dns_zone` plans against one snapshot of the zone (filter `ionos_dns_plan`): adds, updates in place,
deletes only what `remove` names, which the model empties unless the provider sets `deletes`: every record at
a name and type, or only the row's `values`. A and AAAA and CNAME match on name and type; TXT, MX, CAA, SRV
and NS on content too. A record with several values goes multi whatever its type. A second run plans nothing.
A TXT value is the same value bare, quoted whole or as several quoted strings; one over 255 octets is sent as
quoted strings of at most 255. An MX or SRV priority written in front of the value goes into `prio`.

`ionos_dns_record` upserts one record: the imperative path for a dynamic name, after `provision`'s guard (a
dotted-quad public IPv4, the driver's answer, never a connection address). `tasks_from: absent` withdraws
it, and `delete_cloud_vm` runs that for each dynamic name of the host; a name with no record is no error.
Before `provision` orders anything it lists the zones with the token (`tasks_from: zone`): a refused token
or a zone the account does not hold stops the run with nothing billed. A stop after the order is repeated:
the instance is found by its name, and a record already written is updated.

A `public` extra name on a cloud VM and an estate's anchor endpoint are the dynamic records. The API key is
`<prefix>.<secret>`, the slot `site/provider/<provider>/token`.

## hetzner_dns_zone, hetzner_dns_record

The second `public-dns` driver, through `community.dns`'s Hetzner record-set modules on
the Cloud API (`hetzner_api_token`; the retired DNS console API is not used). `hetzner_dns_zone` plans
against one snapshot of the zone's record sets (`hetzner_dns_record_set_info`, filter
`hetzner_dns_plan`, the IONOS contract over sets): A, AAAA and CNAME replace their set with the
declared value; TXT, MX, CAA, SRV and NS keep the live siblings and add the declared values beside
them (`mode` overrides per record); a TTL is the set's; an MX or SRV `prio` joins the value as its
first word; deletes only what `remove` names, which the model empties unless the provider sets `deletes`:
a set by name and type, or the row's `values` out of it, which keeps the siblings and deletes a set left empty.
A second run plans nothing. `hetzner_dns_record` sets one record set to one value: `provision`'s
dynamic names; `tasks_from: absent` deletes it, as `delete_cloud_vm` does. The token is `site/provider/<provider>/token`, the project's Cloud API token.

## web_deploy

A controller play: `fundament play cloud.web_deploy -e service=<name>` for a
`static-site` service whose one targeted site declares a `source` ([model/edge.md](model/edge.md#providers)).
Inside a temporary directory of the run: a shallow clone at the ref; `make <build>` in it where the
site names a target (the repository's Makefile owns the build); `<dist>/index.html` must exist; the
provider's `deploy-key` slot as the identity and its `known_hosts` lines as the only trusted key, both
through an ssh configuration of the run; then `lftp mirror --reverse --delete` over sftp (the
established tool for a host that gives no shell), or `rsync -az --delete` where the provider's
`transport` is `rsync`; kept names (`keep`) are excluded on both sides. The dry run's differences are
printed; the mirror follows unless the play runs with `--check`. The directory is removed whatever
happens. Trap: the mirror deletes what the model does not know under the docroot except the kept
names; a second publisher's directory goes into `keep`.

## cloud_hub_firewall

Inputs, bound by `bind_cloud_hub_firewall`: `_wg_ports` (the listen ports of its WireGuard interfaces),
`_ssh_interface` (its WireGuard interface's attachment on a `vpn`, else `node-tunnel` segment), `_spoke_subnet` (the prefix of the
tunnel of the estate it anchors), `_admin_sources` (`admin-sources`, IPv4), `_forward_allow`
(`node_tunnel.destinations`, from the pool; and on a bridge the hub gateways that an appliance's
WireGuard peer entry routes, each guest address from the site sources its flows admit, as they arrive
there, never from the bridge itself: tunnel to bridge only), `_metrics_sources` (who the flows admit to the metrics port,
IPv4, a pool the host terminates IKEv2 for left out), `_pool_flows` (what the flows allow such a pool to reach
on the host itself: [network.md](network.md#the-ikev2-responder-of-a-linux-host)), `_resolver` (who the
flows let ask the host's resolver, per interface: the guests of a Proxmox hub on their bridge), `_listeners` (the public listeners of the other services the host provides, the IKEv2 responder's IKE, NAT
traversal and ESP), `_management` (on a hub that is a Proxmox node, the management ports admitted on the tunnel
interface alone), `_guest_bridge` (the managed bridge of an Incus host, whose guests are admitted to its DHCP and
DNS), `_guest_egress`
(on a Proxmox hub, the guests' bridge prefix and the interface the host's NAT takes it out by; the role drops a
guest packet that leaves by another, so the NAT is the guests' only way out, and what the NAT does not
translate never reaches the tunnel), `_legacy_tables` (on a host of class `hypervisor`, the legacy iptables tables are
selected before the first rule: Proxmox's firewall service selects them at every start). Each missing fact is a `Refusal`,
so the role does not run half-configured.

IPv6: the hub serves nothing over it. Policy DROP for `INPUT` and `FORWARD`; loopback, established and
related, the ICMPv6 a host needs to keep its address and route (destination unreachable, packet too big,
time exceeded, parameter problem, router advertisement, neighbour solicitation and advertisement) and the
DHCPv6 reply of the link are admitted, nothing else. No flow of the model names an IPv6 source or
destination for the hub today, and the role has no row for one. What the model would need: the
bindings keep an IPv6 prefix of a flow out (`admin_sources`, the listeners, the resolver's and the
metrics sources) and the hub's addresses in an IPv6 segment prefix; a flow that did name them would be
bound as rows of the second family, beside the IPv4 ones. The rule files the boot restores
(`rules.v4`, `rules.v6`) are written by `netfilter-persistent save` at the end of the role wherever
they do not hold the live filter table, not only where a task changed something.

The role states the hub's filter rules and nothing else: they stand in chains of its own
(`fundament-hub-in`, `fundament-hub-fwd`, in both families), rebuilt from the inputs on every converge in one
`iptables-restore --noflush` with the policies of the built-in chains and one jump to each chain. A flow, a
source or a path the model drops or narrows leaves the host with that converge, and the rule files the
boot restores follow. The input chain must hold the accept for ssh over the tunnel: a render without it is
refused before anything is read or changed. `_door_comment` is the comment of the fallback door's rule
([network.md](network.md#tunnels)), empty where the host has no door.

The first converge of this form retires what the old form left in `INPUT` and `FORWARD` (rules added one by
one and never deleted): after the new chains and the jump stand, each rule goes by `-D` with the spec
`iptables-save` prints, except the jump to the role's chains, the door's tagged rule, a jump to a chain of
another writer and a rule on a container runtime's interface. A dry run (`--check`) lists what is added
and what is retired; that list is what to read on a hub before the real run
([operate/repin.md](operate/repin.md#a-cloud-hubs-firewall-admits-only-what-the-model-states)).

Traps: `README.md` of the role. The rule files the
boot restores are saved before the role ends, since the next role may reboot the host. A hub is reached
only over its tunnel once this ran: confirm SSH from a second session before closing the first. It does not
assert the live WireGuard port against the listen port; a config without one takes a random port at every
start, and `wg show` looks right.

## cloud_hub_listener_check

A hub's public side is what the model says and nothing else. The role reads the listening sockets
through the kit's `fundament-listener-check` (`ss -H -tulnp`) and fails the converge, naming each
socket, that is on no loopback address, on none of the host's private addresses and on no port of the
public set. It reads and changes nothing, so it runs in check mode too; a dry run of a fresh host has
no kit yet and says so.

Inputs, bound by `bind_cloud_hub_listener_check`: `_public` (the WireGuard listen ports, the IKEv2
responder's endpoints, the ports a flow from the internet names, ssh on tcp 22: the daemon is on every
address and the firewall and the fallback door scope it), `_private` (the host's addresses on a
segment of any role but `public`, both families). The DHCP clients' ports (udp 68 and 546) are the
role's `_always`. The settings file is `/etc/fundament/listener-check.json`.

Trap: it reads sockets, not rules, so a daemon on the wildcard fails although the firewall drops it.
The fix is the bind or turning the daemon off; a port that has to be public is a flow of the model
from the internet.

## cloud_node_image

A node's parts each have one writer: this role the substrate at bake, the booking service identity, the
tunnel and the owner's job at prepare, `update_cloud_node` the user layer, the provider's base image the
driver and the kernel.

Inputs, bound by `bind_cloud_node_image`: `_admin_keys` (the automation key's public half and the estate's
`node-key`, from `public/`), `_sudo_group` (the estate's group). The estate is the one whose `node_class` the
host has.

Bake order in `build_cloud_node_image`: provision; wait for SSH; gather facts; `fundament.linux.package_lists`; this role; `fundament.linux.user_scratch` with an
empty environment (the scratch root `/var/tmp/<user>` only, homes are local); `playbooks/tasks/user_layer.yml`
(the literal role list, a role without a row on the class skipped, each guarded by `fundament.workstation.seat_probe`; then the
assert that GNOME is the only session); de-personalise; power off; API shutdown re-issued until offline;
`absent_keep_volume` with `teardown=true`. Teardown is opt-in, so an unattended run deletes nothing and leaves
the builder powered off and billing. The template's name is `<image_prefix> v<version> <base with + as ->`;
the row for `cloud.yml` is printed, the ledger is not kept (git holds what built it).

Runtime tree in `files/node`, staged to `/opt/fundament-node`: `fundament-node-bootstrap` (first boot: host keys,
hostname, the marker `/etc/cloud-node/personalized`), `fundament-nvidia-xorg` (every boot, before the display
manager), `fundament-booking-startup` (mounts the pushed plans, runs the owner's script as the owner),
`fundament-depersonalize`, `fundament-node-install` (the self-service wrapper's runner).

Traps:

- Never a realm-membership role on a node: a public VM would enrol, mount homes, fetch the trust anchor.
- The base image is vetted before anything bills (`base_contains`, default `cuda`).
- A clone inherits the builder's driver userspace, valid within one GPU family; rebuild when it changes.
- Busy means a live DCV session, never the reservation file, which would strand a billable node.
- A pushed runtime unit is enabled, never restarted, under a live display manager.
- `fundament-depersonalize` is on every node and destroys. It refuses without `--yes`, aborts on a failed
  unmount rather than wipe through a mounted disk, keeps root's key file.
- A clone keeps the baked booking key: withdrawing it is a re-bake and new bookings.

## booking

The booking service is the package `python/booking` (`fundament-booking`); `make wheels` builds its wheel
into the role's `files/wheels`, which ships in the release like the host kit's. The role builds the
service's environment under the kit's prefix (`envs/booking`) with the kit's own build-beside-and-switch
(`host_kit` `tasks/env.yml`): `files/env` pins what `python/booking` pins and its lock, derived from
the workspace's (`make booking/lock`), holds the versions the tests run; then the wheel goes in
without resolving and `fundament-booking --version` proves the build. It writes `/etc/fundament-booking`
(`config.toml`, world-readable and without a secret; `users.toml`; `credentials`, `node.key`, `zuliprc`,
`tunnel.key`, 0600 to the service account), keeps its state in `/var/lib/fundament-booking`, ships the node
runtime from `cloud_node_image/files/node/central` to `/usr/share/fundament-booking/node` (pushed at prepare
and `job update`; nodes keep the per-booking data under the same `/var/lib/fundament-booking`), and runs
`cloud-booking.service` and the CLI `fundament-booking`.

A booking the service creates stays `preparing` until its node is prepared over SSH: the accounts, the
tunnel where it is on, the mount plans and the startup script, with or without a script in the request.
While the service has no account table at all (empty, and no directory answer yet) it logs
`identity-empty` and the node gets the accounts only with `job update`.

Inputs, bound by `bind_booking` from the estate whose `booking` service the host provides: the account's
token (`site/provider/<provider>/<account>/token`), `api_base` and `ipv4_only`; the node key
(`site/estate/<estate>/node-key`); the notifier (`site/estate/<estate>/notifier`, a zuliprc: the receiver
must be a `chat` one with driver `zulip`, else a refusal); `service_id`, the group and its gid; the
template map (per family and region the newest registry row; the family is the instance-type prefix a
booking asks for: the provider's instance family written as a model name, compared with the provider's
types without regard to case); warm pool, poll, concurrency and retention; the account table (`estate_persons` on a
local site; on a directory or hosted-directory site empty, and the group is read live through SSSD,
below); the zone
`<zone>.<base domain>` of the login line; the node tunnel (`node_tunnel`: endpoint, the anchor's
address, pool, destinations, and `booking_tunnel_reserved`, the segment's own row addresses no booking is given) with the forced-command account `cloud-booking` callers have on the anchor
and its caller key ([node_anchor](#node_anchor) is the anchor's side); `booking_state_mount`, the mount the
state directory lies on (the host's own volume or a mount into the guest, the deepest that is the directory
or a parent of it), empty when there is none. The site sets the tunnel peer's WireGuard public key (`booking_tunnel_public_key`;
empty leaves the tunnel off), the login line's ssh tag and the chat options. The chat topic names are
inputs too (`booking_zulip_command_topic`, `booking_zulip_general_topic`,
`booking_zulip_legacy_command_suffix`); a site whose users already have topics under other names sets them
here and nothing is renamed.

Traps: the socket is the only user surface, open by mode, the caller is its peercred uid; the CLI holds no
credential. The service deletes only an instance whose description carries its marker and service id; the
marker's words are what live instances carry. The unit names the environment build, so a new build
restarts it; the account table of a local site alone reloads in place (SIGHUP). `max_wait_ceiling` is not bound: the
service keeps its own 14 days. The service reads a missing `state.yaml` as an empty state, so it must never start on the bare
directory beneath an absent mount: where `booking_state_mount` is set the role refuses (in a dry run: says)
before it touches the directory or starts anything when that path is not a mount point, and never creates
the directory there; the unit carries `RequiresMountsFor=` the state directory and
`AssertPathIsMountPoint=` the mount, so a later boot without it fails the start visibly. A state directory
that holds anything and is owned by another account is refused at converge, and `ExecStartPre=test -O`
(as the service account) refuses it at every start; an empty directory, a fresh mount among them, is a
first install and becomes the service's. A mount the model moves leaves the old one in the guest's config
(the container role names it a stray and removes nothing).

### The account table of a directory site

Where the users are a directory's, the site's own or a hosted one, the service reads the estate's group
through the booking host's SSSD at every poll, in a thread the poll does not wait for, and before every
push to a node, which waits at most 20 seconds and goes on with the table in place. SSSD answers from its
caches, so a change in the directory counts once SSSD has it: within 15 minutes while the directory is
reachable (`identity_client_cache_timeout` or `ldap_client_cache_timeout`, 10 minutes, and the 5 of SSSD's
memory cache), not at all while it is not. `sss_cache -u <login> -g <group>` as root shortens that.

| SSSD says | The table |
|---|---|
| the group and its members | a name the group lacks is out at once, whatever the lookups after it say; a member with a key and an enabled account is in |
| the group, with nobody in it | empty, and an empty login database goes to a running node at `job update` |
| a member is disabled (the site's directory alone: `nsAccountLock`, over InfoPipe) | out at once too, also while still a member of the group and with keys |
| a member has no key | out |
| a member cannot be read while another can | out, after a second try: SSSD answers alike for a user it does not know, and somebody kept who should be gone is worse than somebody who waits a poll |
| the group, but no member can be read | who left is out, the others keep the record they had, nobody comes in |
| no group | unchanged |

What SSSD does not let the service tell apart:

- **No group** is also what a stopped, starting or offline SSSD says. A group deleted or renamed in the
  directory therefore keeps the last table until the service restarts: empty the group first. The journal
  says `users-unanswered` at every poll.
- **No member can be read** is also what a group says whose only member was deleted, until SSSD's copy of
  the group follows, and what a stopped InfoPipe, or one that does not admit the service, comes to. A
  person disabled while InfoPipe does not answer stays, because nothing says it: `users-unanswered` again.
  Removing the membership takes the person out in that state too.
- **A cached answer** looks like a fresh one.
- **An expired account.** Only the lock `ipa user-disable` sets is read; an expired principal or password
  is not a lock, and its keys stay.
- **A suspended user of a hosted directory.** The provider's LDAP still finds the user and states nothing
  that says suspended: the person stays in the table while in the estate's group with a key. `fundament
  play identity.offboard` removes the memberships and the keys before it suspends
  ([identity.md#people-on-a-hosted-directory](identity.md#people-on-a-hosted-directory)); a suspension by
  hand at the provider takes nobody out until the person also leaves the group
  ([adr](adr/hosted-directory-access-ends-by-membership-and-key.md)).

A start without an answer begins with no account, says `users-unanswered`, strips no node and takes the first
answer a later poll gets. A booked node that runs keeps the accounts it has until `fundament-booking job
update`, which its owner or root starts: the table reaches a node only with a push.

The type's `infopipe_readers` admits the account `fundament-booking` to InfoPipe, and the host's directory
client, `identity_client` or `ldap_client` (phase identity, so before the service), serves it the mail there
and, on the site's directory, the lock. A booking host on which only the booking role was converged can read
nobody, or reads every account as enabled where an earlier converge admitted the account without the lock:
converge the host whole.

A hosted directory holds the estate's group with the provider's number; the gid `identity.yml` states is
the booked nodes' alone, outside the provider's `id_range`, and the model's number is not set at the
provider. A member needs a POSIX account and a key there, both of which onboarding writes. Who may use the CLI on the booking host is the host's access rules, as on
every backend.

## node_anchor

The anchor's half of the peer push. The booking service sends the open bookings' peers as JSON
`[{"pubkey", "ip"}]` to the `anchor-sync` account; its forced command `fundament-anchor-sync` (a kit
program) refuses the whole set when one entry is out of shape, outside the tunnel's pool, on one of the
tunnel's own rows or given twice, and hands the set it parsed to `sudo -n fundament-anchor-apply apply`
(the grant `anchor-apply`). That reconciles the interface with `wg set` and a kernel /32 per peer, removes
only peers its state file (`/etc/wireguard/<interface>-booking-peers.json`) listed, and persists what
applied. Exit 0: the set was taken, stdout says how many applied and how many failed; exit 1: nothing was
applied, stderr says why, which the booking service logs or strands on. `fundament-anchor-replay.service`
replays the persisted set after wg-quick, `PartOf` it, and the role replays at every converge.

Inputs, bound by `bind_node_anchor` from the estate whose `node-anchor` service the host provides: the
interface of the anchor's row on the tunnel segment, the tunnel's prefix, the rows' addresses (refused as
node peers), the command account with its `from=` and expiry, and the caller key
`public/account/anchor-sync/ssh-key.pub` (missing: a finding of the check, and no key line, so no push lands).

Traps: the interface is not this role's; its wg-quick configuration (`wireguard`, rendered from the model) must exist first, else the role stops. The grant is rendered by the identity roles. The
interface's own peers are never touched, so the management peer stays in the interface's configuration.

## What a controller needs

`community.dns` (the Hetzner record-set modules) is pinned in `fundament.core`'s
`galaxy.yml` and ships in the release beside the other vendored collections
([converge/index.md#what-the-release-carries](converge/index.md#what-the-release-carries)); `lftp`
or `rsync` and `git` and `make` on the controller for `web_deploy`.

## Zone sources

A `dns-zone` service names its instances ([network.md](network.md#dynamic-zones)). Its sync runs
the adapter `fundament-dns-source-<driver> <settings>`, a kit program on the zone's host: it prints a
JSON list of `{name, type, value}` on stdout and exits 0, or exits nonzero, and reads its
credential from the token file the settings name. A new source is one adapter and its driver in
`fundament_model.dns_zone.SOURCE_DRIVERS`; nothing else changes.

- `static`: the service's `records`, as they are.
- `verda`: the provider's running instances, an A record per instance with an address, named by
  its hostname as a DNS label; a name two instances share gets an id suffix each. The two calls
  (the client-credentials token, `GET /instances?status=running`) are the ones the controller's
  client in `plugins/module_utils/verda.py` makes, on the same slot
  `site/provider/<provider>/<account>/token` and `api_base`; that client is an Ansible module_util
  and a host carries no Ansible, so the adapter makes them through the kit's HTTP primitive.
  Read-only credentials suffice.

## What a site provides

| Input | Type | What it is |
|---|---|---|
| `site.yml` `providers.<name>` `type: cloud`, `driver: verda` | string | The driver; another name fails `provision` by name |
| `accounts`, `image_prefix`, `ssh_key` | map, string | Accounts by purpose; the template name prefix, whose leading `_` hides a volume from users; the provider's key object for the automation key, which the operator uploads to the provider |
| `api_base` | url, optional | Another API base, an https URL (http only to a loopback address): the account's token is sent to it, so the load refuses another |
| `site/provider/<provider>/<account>/token` | secret, imported | `<client id>:<client secret>` |
| `dns-zone` service with `source: <provider>` | `services.yml` | A zone of the provider's running instances; its host reads the account's token |
| `site.yml` `providers.<name>` `type: public-dns`, `driver: ionos` or `hetzner`, `zone`, `deletes` | string, bool | The zone; whether `remove` deletes |
| `site/provider/<name>/token` | secret, imported | IONOS: `<prefix>.<secret>`, the API key; Hetzner: the project's Cloud API token |
| `site.yml` `providers.<name>` `type: web-hosting`: `host`, `account`, `docroot` (relative, plain segments), `transport` (`sftp`, `rsync`), `keep` (plain names), `known_hosts` (the host's key lines, `ssh-keyscan`) | strings, lists | Where a static site is mirrored, as what, what stays; the host key the deploy pins to, a site fact |
| `site/provider/<name>/deploy-key` | secret, generated | The deploy's identity; its public half goes to the hosting account by hand |
| `static-site` service `sites.<name>`: `target`, `source: {git, ref?, build?, dist?}` | map | The repository (https, ssh or scp form), the ref (default `main`), the make target (none: no build), the tree to mirror (default the clone) |
| `dns-records.yml` `records`, `remove` | rows | Declared records; withdrawals, whole or by `values` ([schema](../model/README.md#dns-recordsyml)) |
| A host's `public` extra name, on a cloud VM | name | A dynamic record `provision` fills |
| Host `kind: cloud_vm`, `placement` | map | provider, account, type, location (the provider's own spelling) or `auto`, or `candidates` (the ordered rows `{instance_type, location}`), `spot`, `image` or `{template}`, OS volume |
| `storage.yml` volume on a cloud host | row | At most one data volume, created with the instance |
| `cloud.yml` `templates` | rows | Registry rows, names under `image_prefix` |
| Class `cloud-hub` on the anchor; `listen_port` on its WireGuard interface; its attachment on a `vpn` or `node-tunnel` segment | host fields | What the hub's firewall derives from |
| `default_route` on a cloud hub that carries guests: the provider-assigned port, with no attachment | host field | The interface the guests' masquerade and the guest egress rule take; no provider address is in the model ([model/hosts.md](model/hosts.md#uplink-and-default-route)) |
| The estate in `cloud.yml`, flows from the tunnel segment | map, flows | The node pool and the paths through the hub |
| `admin-sources` in `policy.yml`; a flow admitting the scraper to the metrics port | group, flow | Who reaches nodes and metrics through the hub |
| A host of class `cloud-node`, the builder: `placement` with `location: auto`, `spot: true`, an `image` by name, a large OS volume; an attachment on a tunnel segment | host | Bake target; instance type is ignored under autoselect; class values for its roles |
| `public/site/automation-key.pub`, `public/site/estate/<estate>/node-key.pub`, committed | file | Root's keys on every clone: `fundament secret init` writes them |
| An estate with `node_class: cloud-node` | field | Whose group and node key the image takes |
| A `dcv` service `provided_by: {class: cloud-node}`, `params.license` naming the nodes' `dcv-license` service (empty where the provider licenses DCV) | `services.yml` | The image's DCV license; the builder is refused without one ([model/cloud.md](model/cloud.md#dcv-on-booked-nodes)) |
| `public/account/anchor-sync/ssh-key.pub`, committed; the anchor's WireGuard interface on the tunnel segment, its key slot and public half (`public/host/<anchor>/wireguard-<interface>.pub`) | file, host | The booking host's key on the anchor; where the peers land |
| `booking_tunnel_public_key` on the booking host | string | The tunnel peer's WireGuard public key; until set, booked nodes get no tunnel |
| An estate's `families` | names | The instance-type prefixes bookings ask for, as the provider spells its types |
