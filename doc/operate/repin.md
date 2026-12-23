# Move the release pin

*Task.*

`site.yml` `release` names the exact product release the site runs on, the version of
`fundament --version`, quoted (`release: "0.7.0"`); from 0.8.0 `release_sha256` and
`release_source` beside it say where a controller installs that release from and what it must
find there. `converge`, `play` and every verb that opens
the store or reaches a host refuse another version, and the same version from a build that is
no release, with exit 2 before the store opens; `check` lists it as a `release:` line. To run
the site on another fundament state on purpose, `fundament --other-release <command> ...` goes
on and warns, in its first and last line and in its record. Nothing moves the pin for you
([../converge/index.md#the-release-pin](../converge/index.md#the-release-pin)).

## Files

- `site.yml` `release`, quoted, and from 0.8.0 `release_sha256` and `release_source`.
- `policy.lock`, as the new release renders the rules.
- Whatever the new release reads differently: a renamed role in `catalogue/profiles.yml` and in
  host, hardware and CPU `params` is refused at load by its old name
  ([../model/roles.md#what-a-site-provides](../model/roles.md#what-a-site-provides)).

## Commands

In this order, with the new release installed on the controller
([../converge/index.md#installing-the-cli](../converge/index.md#installing-the-cli)):

| Command | Expect |
|---|---|
| `fundament --version` | the new release and the commit it was built from: `fundament <version> (release v<version>, published wheels sha256:<release_sha256>, built from <commit>)` for the installed published release (a build at the tag leaves out the middle part) |
| `fundament check` | a `release:` line naming the pin and the installed version; every `model:` line is a change the site must adapt to; every new `finding:` line is something the new release refuses on a host ([read-findings.md](read-findings.md)) |
| `fundament flows` | per host the rules the new release adds, removes or widens, and the appliance's; review each |
| `fundament flows --apply` | `written: policy.lock`, and `policy.proposed.yml` where rows are proposed |
| edit `release` in `site.yml`, `fundament check` | no `release:` line |
| `fundament secret slots` | new `gate=stop` slots the new release derives |
| `fundament doc` | `findings.md` and the host pages, to diff against the build from the old release |

Commit the pin, the lock and the adaptations together; the message names the product commit
`fundament --version` printed: `repinned to <commit>`. That line is where the site records the
commit it was read against, not its README
([site-pages.md#the-product-commit](site-pages.md#the-product-commit)). A new build of the same
version moves no pin: where the site adapts to one all the same, its commit says
`repinned to <commit>` too.

## What a repin brings

What a release asks of a site beyond the table above, by release: the section of the coming
release first (the number the product's root `pyproject.toml` carries), then one section per
release before it, and last what was written before the first release. A change that asks
something of a site writes its note into the section of the coming release; a release that asks
nothing has no section. A site moving its pin reads every section above its own pin's release up
to the new one. These notes are the changelog a site reads; nothing is generated
([release.md](release.md)).

## 0.9.0

### A person on a hosted directory is onboarded again, so that the provider serves their POSIX account

On a hosted directory the onboarding wrote the person's POSIX account without a `systemId`. Google
says (Secure LDAP schema, updated 2026-12-17) that the number of an account set through the API is
searchable only where `systemId` was set with it, and the directory served the account's own
defaults instead: no login resolved by name on a directory client (`getent passwd <login>` printed
nothing), root's key still worked. The onboarding now writes `systemId` (the empty string, the
default of the field in Google's OS Login reference, since the Directory API reference and the
schema page name no value) and `operatingSystemType: linux`, and an existing account without a
`systemId` is a difference: one step line, in the check run too. A site that was onboarded by an
earlier release is repaired by one onboarding run per person. Only a site with a hosted-ldap
provider is concerned. Not verified against Google from the guest: that the empty string is what
makes the directory serve the account, and whether the API returns an empty `systemId` at all (the
second run in step 3 shows it).

| Who | Step |
|---|---|
| operator | the pin moved to this release |
| operator | for each person: `fundament play identity.onboard -e person=<login> --check`. A person onboarded by an earlier release prints the step `set the POSIX account of <address>: <login> uid <n>`, with the uid they have now; a person who has no stop and no step is done. An account renamed by hand shows the stop of the entry below until the rename is complete |
| operator | `fundament play identity.onboard -e person=<login>` for that person, then the same with `--check`: it must print no step. A step line that comes back at once means the API does not return an empty `systemId`: stop and report it, the account is written but the check cannot tell |
| operator | on one host of the directory clients, converge it first if the pin is new there (`fundament converge --limit <host>`), then `ssh <host> getent passwd <login>` and `getent passwd <uid>`: each must print the person's passwd line with their login. The directory serves a changed account after its own caching (Google states no time for POSIX attributes): ask again after a few minutes before reading a silence as a fault |
| operator | if it prints nothing, run on the host `sss_cache -E` and ask again; if it still prints nothing, report the plan line, the two commands and their output |

### An unprivileged container with a wide gid map works end to end

The gid map the hosted directory's group numbers need (the way out `fundament check` names for an
unprivileged container that runs the client) is now complete in the product. A site that states
an `idmap` states the whole map: the load refuses one on a privileged container, one whose uid or
gid rows leave a gap in 0-65535 (pve-container adds its default rows only where the config has no
`lxc.idmap` line at all), rows that overlap inside the container or on the node, and a row that
ends past 4294967294. The converge writes root's delegation for the rows' outside ranges beyond
the node's default block into `/etc/subuid` and `/etc/subgid` (one marked block in each, before
the guest's first start), removes the `lxc.idmap` lines of a guest that the model no longer
states, and refuses a changed base (the rows that map 0-65535) on an existing guest with the line
that says rebuild. The finding stays listed unless the gid rows hold every gid from 165536 up to
4294967294 as identity rows.

| Who | Step |
|---|---|
| site, a container that runs the directory client and keeps it | state the three rows of [../virt.md#an-id-map](../virt.md#an-id-map) in its placement; a map stated before with only a gid row, or a uid row on a privileged container, is refused at load and names what to state |
| site, an existing container whose `idmap` lines were written by hand or by an earlier release | the first converge removes the lines the rows do not state and refuses a base that differs from its live one; state the base it has |
| operator, the proof | one login by a person whose group has a number of the provider's, at the first converge of the container: `id` in the container shows that gid. A trial node showed the kernel's side with a local group of such a number ([the ADR](../adr/hosted-directory-group-numbers-are-the-providers.md#the-trial-on-a-proxmox-node)); only the provider's answer through the client shows the rest |

### A container host without an image is a finding, and its node's converge refuses it

A host of kind container that states no image (none in its placement, and no managed host with
an os that exactly one image of its kind fits) loads as before; `fundament check` now lists it as
a finding of its node, and the node's converge refuses before any task with the same sentence.
Before, the run failed in the template task with a templating error. A converge that refused a
changed id-map base also left the delegation of the refused range in `/etc/subuid` and
`/etc/subgid` until the next run; the base of every guest is now checked before the first write.

| Who | Step |
|---|---|
| site, a container host the finding names | state `image:` in its placement, naming a row of kind `template` (`incus-image` on an Incus host) of `virt.yml`; or leave the host out of the converge until it is finished |

### The appliance converge deletes the filter rules and aliases the model no longer derives, by a digest

`opnsense_converge` never removed anything of its own: a pass the model dropped stayed on the
firewall until someone deleted it by hand, and filter rules and aliases were not even searched, so
it was not reported either. It now searches both areas every run (an owned area that derives nothing
too) and prints the delete pass in its report, `--check` included:

```
rule: write 1
rule: delete <uuid> [fundament] <label>
rule: unmarked found <uuid> <description>
alias: kept <uuid> [fundament] <label> (named by rule <description>)
rule: refused <uuid> [fundament] <label> (may be the way in ...)
delete set: 1 item(s), digest <16 hex digits>
held back: nothing is deleted without -e opnsense_converge_delete_confirmed=<digest>
```

An item is in the delete set only where its description starts with the run's tag
(`opnsense_converge_tag`, default `[fundament]`) and the model no longer derives it. Never in it:
an unmarked item (the seed's admin rules, the firmware's anti-lockout rule and every rule made in
the GUI are unmarked), an automatic or legacy rule of the box, an alias that a remaining rule, a
remaining alias or a searched NAT item still names, and a marked rule that may be the way in (a
pass to the box itself or one of its addresses on its SSH or GUI port): it is `refused` and stays
until its uuid is named with `-e 'opnsense_converge_delete_way_in=["<uuid>"]'`. A run narrowed by
`opnsense_converge_owner` deletes nothing. Where `opnsense_converge_seed_prefix` is set and the tag
is still the default, no delete pass runs (the tag would match the other site's items on the box):
state a tag of the site's own first with `opnsense_converge_tag`; the next converge rewrites every
description once, as an update.

A run without the digest writes as before and deletes nothing; it prints what it held back.
The operator's way: `--check`, read the `delete` lines, then the same run with
`-e opnsense_converge_target_confirmed=<fw> -e opnsense_converge_delete_confirmed=<digest>`. The
run computes the set again before its first write and stops with nothing changed where its digest
differs (the box or the model moved since the check). It deletes after every write and apply of
the run, rules before aliases, applies each area and takes the `after` snapshot. The `before`
snapshot in the store holds every item the run deleted and is the undo
([restore.md](restore.md#the-appliances-configuration)); there is no single-item undo.

Source NAT, port forwards, IPsec, WireGuard and the DNS and DHCP areas still delete nothing; their
stale items stay until deleted by hand, as before.

| Who | Step |
|---|---|
| site, an appliance whose model dropped a flow | run the converge with `--check`, read the `delete`, `refused` and `unmarked found` lines, then the real run with the digest |
| site, a box with a seed prefix | state `opnsense_converge_tag` of the site's own before the first delete |
| site, nothing stale on the box | nothing; the report says `delete set: 0 item(s)` |

### A missing checksum loads and warns, a wrong one stops

One rule for every artifact whose checksum a site or an image row may leave out: the model loads,
the converge of that host goes on and prints one warning line at the task that fetches (the artifact,
that it is fetched unchecked, where its checksum is stated), and `fundament check` lists one finding
per artifact and host or image row ([the finding](../model/findings.md#finding-unchecked-fetch)). A
checksum the file does not match stops the task before anything of the artifact is used. The places:

| Artifact | Where the checksum is stated | Missing, before | Missing, now |
|---|---|---|---|
| the chat server's installer of a `zulip_version` the role does not pin | `zulip_installer_sha256` | stops before the first change | warns, finding |
| the remote desktop bundle of a site's own `dcv_server_package_url` | `dcv_server_package_sha256` | stops before the download | warns, finding |
| the GPU driver's installer of another version or URL | `nvidia_desktop_driver_sha256` | stops before the first change | warns, finding |
| the appliance bootstrap script of another URL | `opnsense_bootstrap_sha256` | stops before the first change | warns, finding |
| the diagnostics package a site names (`diag_wheel`, a controller path or an https URL) | `diag_wheel_sha256` | stops before the first change | warns, finding |
| the image of a guest (VM or container template) and the installer media | `sha256` of the image row in `virt.yml` | loaded in silence | warns, finding |
| the hypervisor installer image of the boot service | `sha256` of its image row | loaded in silence | warns, finding |
| the bootable installer built on the controller (`fundament iso`) | `sha256` of its image row | loaded in silence | warns on stderr, finding |
| a repository key (`apt_source`) whose caller states no key sha256 | the caller's key sha256 input (`mesh_peer_key_sha256`, `step_ca_apt_key_sha256`) | loaded in silence | warns, finding |

The five roles that stopped (the first five rows) are loosened by the operator's decision of 2026-12-22. What the product
pins itself (a digest in the repository, a role default or its table) is never optional.

| Who | Step |
|---|---|
| site, a finding "fetched without a checksum" | state the digest where the line says; it is not for `acknowledged.yml` by default |
| operator | nothing |

### The host kit's uv lives in the kit's prefix

`host_kit_uv_bin` now defaults to `/opt/fundament/bin/uv`, no longer `/usr/local/bin/uv`: the
product claims no file in `/usr/local/bin` that a vendor's installer may claim (the chat server's
installer writes its own uv there, and every converge after an install or an upgrade of it put the
kit's back). No model line changes, and everything that runs uv takes the value bound. A site that
sets `host_kit_uv_bin` itself sees nothing. A person's `uv` on a host that carries `developer`
(a workstation, a cloud node) stays on PATH: the role links `/usr/local/bin/uv` to the kit's. A host
that carries no `developer` has no `uv` on the system path from the kit any more.

The copy an earlier release made at `/usr/local/bin/uv`: where `developer` runs, it is removed when
its sha256 is the kit's current binary's and replaced by the link; any other regular file there
stops that run, naming it (remove it after looking, then converge again). Where `developer` does
not run, the copy stays, since the role cannot tell it from a vendor's. On a host that carries no
chat server's uv it is the kit's old, unused copy; the one command that removes it is
`rm /usr/local/bin/uv` on that host, after `/usr/local/bin/uv --version` shows `uv 0.13.5` there
(a chat server's own is another version and stays).

### Engine preserve takes a zfs source and every retention rule

An entry on `engine: preserve` ([../storage.md#preserve](../storage.md#preserve)) takes a `zfs`
source beside `service` and `tree`, and renders what `fundament-backup` rendered for restic: the
retention with `unlimited` and a `within` in restic's duration form (`7d`, `1y6m`), `max_repack`,
the upload limit with its hours, the check's result metrics and `backup_writer: false`. **The switch
of an existing repository is one converge:** `engine: preserve` on every entry of a repository
restic wrote stops the kit's timers and runs of those entries, moves the kit's ledgers away and
gives the units to preserve, in this order and before preserve's first run
([../storage.md#a-repository-restic-wrote](../storage.md#a-repository-restic-wrote)). A site that
writes the word nowhere changes nothing.

| Who | Step |
|---|---|
| site, `backups.yml` | nothing is required; a repository has one program that writes and prunes it, so `engine: preserve` is on every entry of a repository, on every host, or on none (refused at load: `repository <name>: backup <a> writes it with engine preserve and backup <b> without it`) |
| site, `backups.yml`, an entry with `engine: preserve` | its `prune.keep` may now hold `unlimited` and a `within` that is not whole days; its `prune.max_repack`, `upload_limit` and `check` are rendered, and there is no `finding:` line for them any more (the finding is gone, and a rule preserve cannot say is a refusal) |
| site, a `zfs` entry on preserve | one source per dataset: the root and every dataset the model has beneath it. A dataset made outside the model fails the run, naming it, until the model holds it: add it to `storage.yml` before it is created |
| operator, once per host, before the converge that switches, as root | the two `find` commands of [../storage.md#a-backup_excludes-file](../storage.md#a-backup_excludes-file): a line of a hand-made `.backup_excludes` that starts with `/` or `!` or holds a `$`, and a file that is not root's or is writable by others, is read differently by preserve or refused |
| operator, with `fundament converge --check` first | a line `switch to preserve: the real run stops <units>` per host that still has the kit's units of such an entry; the real run moves the kit's ledger of each entry to `/var/lib/fundament/kit-ledgers/` and its freshness series are absent until preserve's first run |
| operator, after the switch | `BackupCheckCompleted` is announced for these entries too: preserve writes `fundament_backup_check_<entry>.prom` |

### A cloud VM keeps the name its model states across a boot

On a host that has cloud-init (a rented VM), `base` places `/etc/cloud/cloud.cfg.d/zz-fundament-names.cfg`
(`preserve_hostname: true`, `manage_etc_hosts: false`) before it writes the host's name and hosts
line, as it did for a Proxmox node only (`proxmox_install` no longer places it; the module reading
cloud-init's merged configuration is now `fundament.linux.cloud_init_names`). A boot no longer puts
the provider's metadata name back into `/etc/hosts` until the next converge. A provider's name is not
kept. Where a file of the image that sorts after it, or the instance's user-data or vendor-data, still
manages the name, the converge prints a `WARNING:` naming the files; only the VM's order can change
user-data. Nothing is required of a site otherwise.

### The locale task reports a change only where the value changes

`base` writes the locale file as before but not again where its `LANG` line already equals the
model's: a file cloud-init rewrote without the product's header line is no change any more. Nothing
is required of a site.

### An off-site provider states its ssh port once

A `zfs-host` provider takes `port` (1 to 65535, 22 where left out) as an `sftp-box` always did, and
the quota probe of a `zfs-host` now connects to it with `-p` and checks the host key against
`/etc/fundament/backup/known_hosts`, the file the repositories pin, where it used the default
`known_hosts` of root. `person_backups` no longer takes `port`: a person's Mac uses the provider's.
A site whose provider answers on 22 and states no `port` in `person_backups` changes nothing, except
that the quota probe needs the provider's line in a repository's `known_hosts` (`fundament check`
names a repository without one).

| Who | Step |
|---|---|
| site, `site.yml`, a provider that states `person_backups.port` | move it to the provider's `port`; the load refuses the block's own with `port is the provider's own`; a provider whose `person_backups` named another port than the hosts use is not one provider any more |
| site, `site.yml`, a `zfs-host` provider whose ssh answers on another port | state `port` on the provider; its repositories' `known_hosts` line is the one `ssh-keyscan -p <port> <host>` prints |

### A pool member's client is handed the site's private domains beside the resolver

The Linux IKEv2 responder now sends, beside the resolver a pool hands its clients, the domains that
resolver answers privately: INTERNAL_DNS_DOMAIN (configuration attribute 25, RFC 8598), one attribute
per domain, from the model's list of the site's private names (the zone of each live name, a name
directly under the base domain standing for itself, each zone the resolver forwards; never a cloud
VM's public name). Every pool of the host gets the same list; a pool with no resolver gets none. The
list is public names of the site only and is in the run's record with the resolver (`ikev2_responder_connections`).
No model line changes.

What a site sees: `swanctl --list-conns` is unchanged and `/etc/swanctl/swanctl.conf` has one
more line in each pool that has a `dns` (`25 = <domain>, <domain>, ...`). Whether a client acts on the
domains is the client's: a client that does not know the attribute ignores it; the built-in client of
macOS 27 takes it (read at a site on 2026-12-23: after a reconnect `scutil --dns` shows one
supplemental resolver per domain on the tunnel interface with the pool's resolver as nameserver).
Where a Mac's `scutil --dns` still shows the pool's resolver as a scoped resolver with no domain
after a reconnect, that client does not honour it.
The appliance's pool sends nothing of this: its pool model has no field for the attribute.

| Who | Step |
|---|---|
| site, a Linux responder | converge the host (`fundament converge --limit <host>`): the responder's load changes the pools; a live tunnel is not ended, a client reads the attribute at its next connect |
| operator, once, optional | reconnect a Mac on the VPN and read `scutil --dns`: a resolver for the site's domains that is not scoped to the tunnel alone means the Mac honours the attribute |

### A cloud hub's firewall admits only what the model states

`cloud_hub_firewall` used to add a rule for every flow, source and path and never deleted one: a
flow the model dropped or a source it narrowed stayed on the hub, and the saved rule files brought it
back at every boot. It now owns chains of its own (`fundament-hub-in`, `fundament-hub-fwd`, both
families) and rebuilds them from the model on every converge in one commit, with the policies. The
first converge on this release also retires the rules of the old form from the built-in `INPUT` and
`FORWARD` (a `-D` for each, after the new chains and the jump stand): everything except the jump to
the new chains, the fallback door's tagged rule, a jump to a chain of another writer and a rule on a
container runtime's interface (`docker0`, `br-` and 12 hex digits). A rule that another writer put
directly into `INPUT` or `FORWARD`, with no chain of its own, goes too.

Run the converge of a hub with `--check` first: it prints the rules to add and the rules to retire.
What to look at in the retired ones: a rule for a flow, a scrape source or an admin source the model
no longer states is the point of the change; a rule you do not recognise and want kept needs a chain
of its own and a jump from `INPUT` or `FORWARD` (that jump stays). The wg_fallback_ssh watchdog
also deletes tagged rules of an older port from `INPUT` on its next tick.

| Who | Step |
|---|---|
| site, a cloud hub that has carried an earlier release | run its converge with `--check` once, read the list of retired rules, then the real run; a rule of another writer you want kept moves into a chain of its own first |
| site, a hub with no rule of the old form | nothing; the first converge only builds the chains |

### The first backup of a service entry runs after its service

The seed backup of an entry whose repository holds nothing (the first backup, so that a reprovision
never bootstraps empty over data still good elsewhere) moved from `fundament.storage.backup` to the new
role `fundament.storage.backup_seed`, in phase `observe` after the service phase, because the dump
reads the service. A converge that stopped before the service was installed (a chat server's installer,
say) no longer makes every later converge stop at `Run the backup unit once now`; a first converge
seeds too, where it did not before. Nothing is required of a site.

### The host kit has no `tasks/restart_stale.yml`

The task file `fundament.linux.host_kit` offered a consumer (`tasks_from: restart_stale`, with
`host_kit_unit`) is gone; no role of the product called it. A unit that carries the kit's live build
(`Environment=FUNDAMENT_HOST_KIT_BUILD=`) changes with a new build and its role's handler restarts
it, as the product's own units do. A site role cannot have called the file: `include_role` and
`import_role` are refused in a site role ([../model/site-roles.md](../model/site-roles.md)). Nothing is
required of a site.

### The kit's prune forgets only the snapshots of its own host

`fundament-backup prune` of a restic entry now runs `restic forget --host <node name>`, so a
repository that another writer also writes keeps that writer's snapshots untouched, and `--dry-run`
names only this host's. `backup` passes the same `--host`, the node name restic recorded by default
until now, so snapshots already in a repository are still found and thinned. A site whose
repository holds snapshots under a host name this host no longer has (the host was renamed): they
are no longer thinned, and the prune does not remove them. `fundament-backup snapshots <entry>` now
prints the host as its third column; a name that is not this host's is one of these or another
writer's. A site that wants the old ones gone forgets them once by hand, with `restic forget
--host <old name>` and the keep policy of the entry, on the host that writes, after the timers of
the repository are stopped. Nothing is required of a site otherwise.

### The chat server registers at the vendor's push service only where the site states it

`fundament.edge.zulip` no longer accepts the vendor's terms or registers the server for mobile push
notifications on every site, and it has no default either way. One site value, a host or class
`params` value, states both: `fundament.edge.zulip.zulip_enable_push_and_agree_to_terms`. `true`
states the site's acceptance of the vendor's Terms of Service (<https://zulip.com/policies/terms>) for
its Mobile Push Notification Service in the name of `zulip_admin_email`, and registers the server
there with its public name and that address (more than ten users need a paid plan of the vendor);
`false` installs without push and accepts nothing. Every site with a chat server states the value,
true or false, BEFORE its first converge on this release: without it the run is refused before it
changes anything, with one line that names the value and links the terms. The value replaces the
earlier `zulip_push_notifications`, which is gone; a model that still states it does not load, and
the finding names it. `fundament.edge.zulip.zulip_usage_statistics: true` adds the server's usage
statistics (default false, refused unless the first is true).

A server installed by an earlier release with push on that states `true` keeps it; one that states
`false` gets both settings in `/etc/zulip/settings.py` set to `False` at its next converge: the server
stops forwarding and uploading, and the converge says in one line that the registration made earlier
stays at the vendor. The role never deactivates it; the operator's hand step is in the
[role's README](../../collections/ansible_collections/fundament/edge/roles/zulip/README.md#switching-push-off).
Where push is stated true, every organisation also requires end-to-end encrypted notifications: a
person on an app older than 12.0 gets none.

| Who | Step |
|---|---|
| site, every chat server | `zulip_enable_push_and_agree_to_terms: true` or `false` in the host's `params`, before the first converge on this release |
| site, a chat server that sent usage statistics and keeps doing so | `zulip_usage_statistics: true` as well |
| operator, a chat server whose push is now off and whose registration should end | the hand step of the role's README, after cancelling any paid plan |

### The ACME issuer registers an account at the CA only where the site states that it agrees to the CA's terms

acme.sh registers an account at the CA on its first issue and sends, in the site's name, that the
site agrees to the CA's terms; before, no site value said so. The `acme` provider of `site.yml` now
has one value that states both, `register_account_and_agree_to_terms`. `true`: the issuer registers
an account at the provider's directory with the contact address, or keeps the one it has, agreeing to
that CA's terms. Not stated: the issuer's host is a refused input, a `finding:` line of
`fundament check` that names the provider, its directory and where the CA publishes its terms
(`meta.termsOfService` of the directory document, RFC 8555 section 7.1.1), and a converge that
targets the host is refused by the pre-flight before anything changes on it, in check mode too; the
site's other hosts converge. `false` is refused at load: a site that does not agree to the CA's terms
drops the provider and every service with `tls: acme`.

An issuer that already holds an account stops at its next converge until the site states `true`:
nothing on it changes, its certificates stay, and its own renewal unit keeps renewing with the
account it has, because that runs outside the converge. With `true`, nothing new is sent to the CA.
Every site with an `acme` provider states `true` before its first converge on this release.

The client is cloned at a commit now, not a tag (`acme_issuer_client_commit`, the commit the tag
`3.1.7` names); `acme_issuer_client_version` stays the number the installed client states. A host
that has `3.1.7` installed is not cloned again.

| Who | Step |
|---|---|
| site, `site.yml`, every `acme` provider | `register_account_and_agree_to_terms: true`, before the first converge on this release |
| site, a site that does not agree to its CA's terms | drop the `acme` provider and every `tls: acme` |

### A site states its one mail relay as a provider, and the chat server sends through it

`alerting.relay` of `observability.yml` is gone: a site that still states it does not load, and the
message names the row to write. The relay is now a provider of `site.yml`, `type: smtp-relay` with
`host`, `port`, `tls` (`starttls`, `implicit` or `none`) and an optional `user`, at most one per
site ([doc/model/operations.md](../model/operations.md#the-mail-relay)). The alert manager and the
chat server both send through it; before, the alert manager alone read a relay and the chat server
sent no mail. A site with no row sends no mail from either.

With a `user` the password is the slot `site/provider/<name>/password`: import it with
`fundament secret put` before the first converge of a host that reads it, which stops until it is
there. A row with a `user` and `tls: none` does not load. The alert manager now follows the row's
`tls` for `smtp_require_tls` (its template held `false` before). The chat server's settings and the
mail it sends from `noreply@<base domain>` are the role's
([README](../../collections/ansible_collections/fundament/edge/roles/zulip/README.md#mail)); the
relay must let the host send for that domain, and its SPF, DKIM and DMARC rows are the site's, in
`dns-records.yml`. Every host that provides a `zulip` service, or an `alerting` service where the
alert manager sends mail (a digest receiver with an addressed person), gets an implicit flow to the
relay's host and port, which a fenced host opens only where the relay is stated by address. The
alert manager says its host's own name in EHLO, since a relay may refuse `localhost`; its port rule
(implicit TLS on 465 only) holds only where it sends mail.

The one line a site with `alerting.relay: <host>:<port>` changes: drop it and write, in
`site.yml`, `providers: {mail-relay: {type: smtp-relay, host: <host>, port: <port>, tls: none}}`
(or `starttls` where the relay offers it; port 465 is `implicit`).

A relay with no `user` whose host is a name, or an address outside every segment of the site, is a
finding of `fundament check` ("a relay without a login outside the site's networks"), listed only:
state a `user` over TLS, or the address of a relay of the site's own
([findings](../model/findings.md#finding-relay-without-login)).

| Who | Step |
|---|---|
| site, a site with `alerting.relay` | move it to an `smtp-relay` provider of `site.yml` before the first converge on this release |
| site, a site that wants the chat server's mail | an `smtp-relay` provider, the relay's DNS rows in `dns-records.yml`, and with a login the slot `site/provider/<name>/password` |

### A lost chat server is restored by its own role, at its restore point

A chat server whose backup repository holds a dump is now rebuilt from it by one converge:
`fundament.edge.zulip` installs Zulip, binds the data volume and the uploads, and then restores the
newest dump of its entry (`fundament.storage.backup`, `tasks_from: restore_point`), before it makes
anything of its own (the settings it holds, the IdP login, the organisation, the bots). Before, the
backup role tried the restore in phase storage, where Zulip is not installed, and a lost chat host
could not be rebuilt by a converge. The service type states it as `restore: {restore_point: true}`
(the chat server's); the identity provider's type does not, and keeps its order. The backup role no
longer reprovisions the chat server's entries in phase storage. Nothing is required of a site.

What a site meets: a converge of a chat host whose repository holds dumps is slower by the restore
and needs the room `doc/storage.md#backup` names; a dump of another Zulip version, base OS or
Postgres major than the host's is refused by `fundament-zulip-load` with one line naming both sets of
values (move between releases by hand, as `ubuntu-26-04-server-joins-the-catalogue-beside-24-04`
says); after a restore the public name and the administrator's address are the model's, set on every
converge (`EXTERNAL_HOST`, `ZULIP_ADMINISTRATOR`), while the organisation's name and owner stay the
dump's; and every converge checks each filled bot slot against the server: a slot whose key the
restored server does not know (a bot made, or a key renewed, after the newest dump) fails the run
naming the slot, and the operator removes that slot's value and converges again, as
`doc/adr/chat-server-writes-its-bots-credentials.md` says. The backup unit of the chat host fails
until the restore point passed, naming the guard file: that is the intended signal.

| Who | Step |
|---|---|
| operator, a rebuilt chat host | converge it as for any host; where the run names a bot slot, remove that slot's value (`fundament secret`) and converge again |
| operator, a chat host moving to another Ubuntu release or Postgres major | restore by hand, as before; the converge refuses a dump of another release |

### The chat server's installer is checked against a sha256

`fundament.edge.zulip` fetches the installer tarball against a sha256: the role pins the one of its
default `zulip_version` (12.1), and a site that states another `zulip_version` states the digest
beside it as `fundament.edge.zulip.zulip_installer_sha256` (a host or class `params` value). Without
one the installer is fetched unchecked: the download task prints a warning line and `fundament check` lists
a finding ([the rule](#a-missing-checksum-loads-and-warns-a-wrong-one-stops)). The vendor
publishes no checksum or signature, so the pinned value is first-use trust: it is what the vendor's
archive and the release asset of its GitHub release both gave. What the installer fetches by itself
(apt packages, Python wheels, node) is the vendor's and is not pinned.

| Who | Step |
|---|---|
| operator | once, before the first real run of a chat server: download `zulip-server-12.1.tar.gz` from `https://download.zulip.com/server/`, run `sha256sum zulip-server-12.1.tar.gz` and compare it with `320a3a4126a1bdd1166d0f716c38f396bf7c9dcba1febcaba26d39b15afff229` |
| site, at a bump of `zulip_version` | `zulip_installer_sha256` with the new version's digest, from `sha256sum` of a download looked at |

### The mesh client's apt key is pinned

`mesh_peer` hands `apt_source` the sha256 of the vendor's repository key (`mesh_peer_key_sha256`),
so a key other than the pinned one is refused before it is written; before, the key was taken as
the URL served it. The value is first-use trust: taken from the role's URL on 2026-12-21
(fingerprint EFE3 7DF0 47DF 7CCD F1FC 54FA 83F7 9AD0 2977 8355), which signs the repository's
current `Release` and `InRelease`; the vendor states no fingerprint for its apt key (the one its
documentation states belongs to the rpm repository). A key the vendor rotates makes every mesh
peer's converge refuse until the input carries the new value or the product's next release moves the
default.

| Who | Step |
|---|---|
| operator | nothing, unless the site sets `mesh_peer_key_url` to a file that is not the vendor's byte for byte: then the sha256 of the text there as `mesh_peer_key_sha256` (a class or host `params` value), and when a release moves the product's default, that value is dropped again |

### The GPU driver's installer is checked against a sha256

`fundament.workstation.nvidia_desktop` downloads the vendor's `.run` installer against a sha256: the
role pins the one of its default `nvidia_desktop_driver_version` (580.178.04), the one the vendor
states beside the file. The download and its check now come before the purge of the distribution's
driver, so a refused file leaves the seat as it was. A site that states another version, or a
`nvidia_desktop_driver_url` that serves other bytes, states the digest as
`nvidia_desktop_driver_sha256`; without one the installer is fetched unchecked, with a warning line at
the download and a finding of `fundament check` (the vendor states the digest beside the file, in its
`.run.sha256sum`). `nvidia_desktop_driver_url` is checked as https at load, as
every URL option is.

| Who | Step |
|---|---|
| operator | nothing for the default driver |
| site, a class or host with another `nvidia_desktop_driver_version` or a `nvidia_desktop_driver_url` to other bytes | `nvidia_desktop_driver_sha256`: the digest the vendor states in `https://download.nvidia.com/XFree86/Linux-x86_64/<version>/NVIDIA-Linux-x86_64-<version>.run.sha256sum` |
| site, a `nvidia_desktop_driver_url` that starts with `http://` | an https URL: the load refuses the model otherwise |

### More URL options are checked as https at load

`step_ca_apt_uri`, `step_ca_apt_key_url`, `acme_issuer_client_repo` and `opnsense_bootstrap_url` are
named as URL options, so the load refuses a value that is not an https URL of the form
[model/roles.md](../model/roles.md#url-options) describes. Their defaults are the vendors' https
URLs and pass.

| Who | Step |
|---|---|
| site, a class or host that sets one of the four to an `http://` or other non-https value | an https URL |

### More fetched or key-carrying URLs are checked, and the appliance's bootstrap script is pinned

- `opnsense_bootstrap_url`'s default is the vendor's tag `26.7` (it was the `master` branch), and the
  role checks the script on the appliance against a sha256 before it runs: a script that is not the
  pinned one is removed and the play stops. The vendor states no digest and its tags are unsigned: the
  pin is first-use trust, the digest of the tag's file on 2026-12-21. A site that states another
  `opnsense_bootstrap_url` states `opnsense_bootstrap_sha256` beside it (`sha256sum` of a download looked
  at); without one the script is fetched unchecked and run as root: the run warns and `fundament check`
  lists a finding.
- `zulip_installer_url` is an https URL without the trailing slash (default
  `https://download.zulip.com/server`); the role appends `/zulip-server-<version>.tar.gz`, as before. The
  load checks it.
- `opnsense_bootstrap_firmware_mirror` and `opnsense_converge_firmware_mirror` are checked as https at
  load: the appliance's package manager reads the mirror with the subscription key.
- A cloud provider's `api_base` in `site.yml` must be an https URL (http only to a loopback address, for
  a test double): the load refuses another, as the account's token goes to it from the controller, the
  booking service and the zone host. The roles `ionos_dns_record` and `ionos_dns_zone`, which no model
  field feeds, refuse an API base that is not https (or loopback) in their first task, before a request.

| Who | Step |
|---|---|
| site, a class or host that states `opnsense_bootstrap_url` | `opnsense_bootstrap_sha256`, the digest of the script it serves |
| site, a class or host that states `zulip_installer_url` with a trailing slash | the same URL without the slash |
| site, a class or host that states either firmware mirror, or a provider's `api_base`, with `http://` | an https URL |

### A spoke's tunnel comes up where its hub's name does not answer yet

A tunnel peer dialled by name no longer has an `Endpoint` line in the tunnel's file: `wg-quick`
stopped the converge at "Enable and start each tunnel" where the name did not resolve (a zone whose
name servers changed hours ago). The tunnel now comes up without the endpoint, the role runs
`fundament-wg-reresolve` once, and where the name answers the endpoint is set at once; where it does
not, the converge says so and goes on, and `fundament-wg-reresolve.timer` sets the endpoint within a
minute of the name answering. A tunnel that restarts (a reboot, a changed file) is without the endpoint
for up to a minute where it had it from `wg-quick` before. Steps that need the hub through the tunnel
fail where the name does not answer: bring the name up first, or reach the hub by address
(`--at`). Nothing to do in the site.

### A command that opens the store, converges or plays refuses a tool another account can replace

On a controller account: `converge`, `play`, `secret`, `person`, `part`, `ssh`, `cp`, `ca list`,
`ca revoke`, `controller rename-site`, `controller import-known-hosts`, `adopt`, `boot` and
`iso build` now stop, before anything is read, where the `fundament` that runs (its command, its
interpreter or its code) lies in another account's home or in a directory another account can
write ([../adr/a-controller-runs-its-own-tool.md](../adr/a-controller-runs-its-own-tool.md)). The
trap is a `sudo -u <controller> -H -i` shell that kept the caller's `PATH`. Nothing changes in the
site. On the controller, set the account's own `PATH` as the first command of the shell
([new-controller.md](new-controller.md#the-accounts-own-path)) and check `command -v fundament`:
it names `~/.local/bin/fundament` of the controller's home. `fundament controller check` names the
tool in its line `tool fundament`, and `check`, `flows`, `query`, `doc` and `--version` still run.

### A person on a hosted directory has one address, `given.family`; the login is in none

The operator's direction of 2026-12-18: a person's address is `<given>.<family>@<base domain>` and
nothing else, so that logins do not become public
([../adr/hosted-directory-person-has-one-address.md](../adr/hosted-directory-person-has-one-address.md)).
The login stays the POSIX login on hosts (`ldap_client` now reads it from `posixUid`, because
Google's `uid` follows the address). The product renames no account and removes no alias: the
operator renames the existing accounts by hand at the provider. The onboarding creates a new user
at the one address, and stops, before any write and in the check run too, at an account that is
still `<login>@<base domain>` or still holds it as an alias. Only a site with a hosted-ldap
provider is concerned.

In the site, before the pin moves:

- `site.yml`: drop `name_alias` from the hosted-ldap provider (refused otherwise, with this note's
  words).
- `persons.yml`: drop every row's `alias`; a row's `mail` in the base domain that is
  `<login>@<base domain>` is refused (drop it), and one that is any address with another person's
  login as its local part is refused. A name that gives no clean address (a letter that does not
  decompose, such as an o with a stroke) is refused naming the row: state the address in full
  with `mail:`. Two persons of one name: one of them states `mail:`.
- A leaver's row stays (`enabled: false`, `left`): the provider knows the person by an address that
  derives from their names, and a row that is gone cannot be named by the offboarding.

For a site with accounts under the login address, in this order:

| Who | Step |
|---|---|
| operator | `fundament check`: no `model:` line left, each refusal above is one |
| operator | on the Mac, in the site's directory, once the pin is moved: converge ONE host of the directory clients first, `fundament converge --limit <that host>`, then `ssh <that host> getent passwd "$LOGNAME"`. It must print your own passwd line with your login. If it prints nothing, the provider does not serve the person's POSIX account: run their onboarding (the entry above, which sets `systemId`), ask again, and report it if it stays silent; `fundament converge` with the old pin restores the hosts where it cannot be repaired. The provider answers a search on `posixUid` (measured on one site, 2026-12-23); about 5 minutes |
| operator | `fundament converge` for the rest of the clients |
| operator | THEN, at the provider, by hand, for each person: rename the account to `<given>.<family>@<base domain>` in the admin console, and remove the alias `<login>@<base domain>` that Google keeps after a rename (the user, alternate email addresses; Google says up to 24 hours until it is gone). Before this step a rename would have changed a login on the hosts; after the two steps above it does not |
| operator | if the site states the rows' `mail:`, the rows' mail follows the new addresses |
| operator | for each person: `fundament play identity.onboard -e person=<login> --check`. It must print no stop. A stop `the account of <login> is still ...` is an account not renamed; a stop `still holds the alias` is an alias not removed (still within Google's 24 hours, or forgotten) |
| operator | after the rename: the check run acts through the delegation, so it showing no stop shows that the delegation still holds, also where the account the run acts as was renamed (its `admin_email` stays an alias of it). Then a login on a host with a key (`ssh <login>@<host>`), and the sign-in with the new address at the signer and at the chat |
| operator | chat and the dashboards made a user for the old address: before the person's first sign-in with the new one, in the chat server as its user `./manage.py change_user_email <old address> <new address>`; a dashboards user that stays under the old address is found by the offboarding by it |

Each person signs in with the new address from the rename on: the old one does not sign in. Their
VPN certificate names the old address until the next enrolment or renewal; `fundament converge` of
the signer's host writes the new address into its table.

The people actions (offboarding, status, the VPN groups) find an account by the new address, else
by `<login>@<base domain>`, until every account is renamed, so a leaver whose account is not renamed
is ended; the onboarding uses the same lookup only to stop. A later release deletes that lookup.

### A person's VPN certificate names exactly the identities the model asked for

The online signer issued a person's VPN certificate with no identity at all, and
`fundament person vpn-cert` died on it: `enrol.tpl` read the identities where the token does not
carry them (`step ca token --set-file` puts its data under the claim `user`). The template now
reads them there, renders no certificate for a token without a name, and `fundament-ca-sign` reads
what was issued and answers nothing where its names are not the asked ones. The controller refuses
a certificate without identities in its own words.

| Who | Step |
|---|---|
| operator, once per signer | converge the signer (`fundament converge --limit <signer host>`): it installs the new template and the new `fundament-ca-sign`; restart of step-ca is the converge's own |
| operator, a certificate issued before this repin | `fundament ca list --site <site> <login>` shows one with no names; `fundament ca revoke --site <site> <serial>` revokes it (it cannot open a tunnel: no segment's identity matches it) |
| operator, on a Mac controller | the product sets `OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES` for Ansible's runs: a worker that dies with "a worker was found in a dead state" in a task that makes HTTPS calls was the Objective-C runtime aborting a forked process. `no_proxy` is not set |

### On a hosted directory a group's number is the provider's; the site states none

The provider gives each group its POSIX number, and the hosts now take it as it is: the load
refuses a `gid` on a group of a hosted-ldap site, `ldap_client` renders the first of the provider's
`id_range` as SSSD's `min_id` and no `max_id`, and `id_range` means one thing, the uids onboarding
allocates and pins. The group report of the next converge (the lines `ldap_client group:`) says
where each admitted group's number lies: below `min_id` (SSSD ignores the group), inside the
uid range (taken, a user may hold the number) or above (admitted).

| Who | Step |
|---|---|
| site, `identity.yml` on a hosted directory | remove `gid` from every group; the load names each: `identity group <name>: a hosted directory's group has the provider's number and the product states none; remove its gid`. Keep it on a booking estate's group alone, outside `id_range` (the number is the booked nodes') |
| site, the provider | nothing: a group made there has its number; a group deleted and made again has a new one, and the files it owned are to be re-owned |
| site, a container that runs the directory client | `fundament check` lists an unprivileged one (`finding:` line, [../model/findings.md](../model/findings.md#finding-unprivileged-directory-client)): make it a virtual machine or privileged, take its client away, or state a gid `idmap` that covers the numbers. A virtual machine or privileged container is unaffected |
| site, an account the provider holds that onboarding never wrote | it now resolves on the hosts under the provider's own uid, and logs in only if it is in an admitted group |

### A Proxmox node resolves the names of its own guests whatever a failed lookup did before

On a node whose resolver file the product writes (a cloud hub among them) `getent` and every program
could answer a guest's private name with NXDOMAIN while the node's own Unbound held it: the provider's
Debian asks systemd-resolved, which had moved to a public server of the file after one failed lookup
and stayed there. The role that writes the file now stops and masks systemd-resolved where it is
installed. The responder's fetch of the signer's list by the signer's name is the first thing that showed
it (`no CRL from https://<signer name>/1.0/crl?pem: URLError: [Errno -2] Name or service not known`).

| Who | Step |
|---|---|
| operator, once per node | converge the node (`fundament converge --limit <node>`): the task `Take systemd-resolved out of the way of the file` is `changed` once; no step by hand before it. The converge that follows starts the responder where the signer serves its list |
| site | nothing: no model line changes |

### The Ubuntu purge list no longer removes the desktop's metapackages

On Ubuntu `base` no longer purges `whoopsie-preferences`, which the desktop's settings app
Depends on: a GNOME workstation's second and every later converge removed the desktop's
metapackages and `gnome_desktop` installed them again. `base` now pins every package of its purge
list out (`/etc/apt/preferences.d/fundament-purged`), so no install brings one back. A workstation
whose last run installed the desktop has its crash reporter, error tracker and firmware updater
purged by the first converge of this release (one change in `base`) and keeps its desktop. Nothing
is required of a site.

### The DCV bundle of Ubuntu 24.04 comes from the vendor

`dcv_server` took the 24.04 bundle from a third party's mirror with no checksum, and fetched
whatever a site's own `dcv_server_package_url` named the same way. Now the 24.04 row is the vendor's
own 2025.0 `ubuntu2404` bundle with the checksum the vendor publishes beside it, and an install
whose bundle has no sha256 (a site's own URL without `dcv_server_package_sha256`) fetches it unchecked,
with a warning line at the download and a finding of `fundament check`; a bundle that does not match
stops before anything of it is unpacked. An installed seat is
not reinstalled (the install is skipped where `nice-dcv-server` and `nice-xdcv` are there); a new
24.04 seat gets the vendor's file. A site that sets `dcv_server_package_url` states
`dcv_server_package_sha256` beside it (`sha256sum` of the file it looked at); one that sets neither
sees nothing. Without the digest the bundle is installed unchecked, as the warning says.

### Grafana sends no usage counters and checks for no updates

The server's configuration now sets `reporting_enabled`, `check_for_updates`,
`check_for_plugin_updates` and `feedback_links_enabled` to false: no usage counters go to the
vendor, the interface no longer asks it for a newer Grafana or newer plugins, and it shows no
feedback links. The first converge of this release rewrites the file and restarts Grafana once.
Nothing is required of a site.

### The Ubuntu autoinstall installs from the stated archive, not a country mirror

`geoip` is false in both autoinstall templates: a host installed after this release takes packages
from the primary archive the template states, no longer from the country mirror the installer
chose by the host's address. Nothing is required of a site; a host already installed is not touched.

### A rented VM that holds an attachment on a public segment is a finding

`fundament check` lists a `cloud_vm` with `network_managed: false` that holds an attachment on a
segment of role `public` ([the finding](../model/findings.md#finding-rented-vm-attachment)): the
provider's address is never a model value, and the placeholder reached the traffic selectors, the
hub's firewall and its guests' firewalls. Name the provider-assigned port in `default_route` and
drop the attachment and the segment. Nothing refuses; a site without the shape sees nothing.

### A host's firewall deletes the rules the role wrote and the model no longer states

`ufw_base` was additive: a flow the model dropped or narrowed left its rule on the host for good.
Now every rule the role writes carries the ufw comment `fundament:ufw_base:<hash of its words>`,
the stated rules are written first, and a rule that carries the mark and is not stated is deleted,
by `ufw delete`, after them. A rule without the mark is never deleted.

The first converge on this release finds only unmarked rules, because an older release wrote none:
each one the model still states is marked in place (ufw reports it updated, the run counts it as
changed, no rule is removed and none is missing at any moment), and nothing else is touched. What the
role then lists, in one line of its output, is every rule ufw holds that is not marked: an operator's
own, another role's, or one an older release wrote for a flow that has gone. It deletes none of them,
since the access of a host may hang on one: read the list, and `ufw delete <rule>` by hand for each
rule the model no longer states. A rule that was added by hand for a service the model does not state
stays, and is listed on every converge. `fundament converge --check` prints the rules to add or
mark, the marked rules it would delete and the unmarked ones; on the first converge it also lists the
rules the real run will mark, so the real run's list is the one to read.

A converge refuses before any change a host whose rules hold no NIC-wide port 22 rule, as before. It
does not compare the address the converge connects from with the rules it deletes: a site that drops
the admin source it is connecting from loses that rule in the same run.

| Who | Step |
|---|---|
| site, every host with `ufw_base` | after the first converge on this release, read the unmarked rules in its output and delete by hand the ones the model does not state |

## 0.8.0

### A short-lived cloud VM is born with a key the controller made

For a host with `presence: ephemeral` placed at Verda, `cloud.provision` now makes a throwaway
Ed25519 host key for each instance it creates, sends its private half in the order's inline
startup script (never stored in the project's script list, never printed), and carries the public
line for the host. The first converge of a re-created host presents exactly that key and needs no
`--rekey` and no out-of-band check; it installs the slot's key and the run after it drops the
line ([../cloud.md](../cloud.md#a-host-born-with-a-key-of-the-controllers-own)). Other hosts and
other providers are ordered as before. Nothing to do in the site; a hand step that did
`--rekey` for such a host after each re-creation, and its page's row that compared the key in the
provider's console, are deleted.

| Who | Step |
|---|---|
| operator | once, on a real instance, before relying on it: the hand try of [../cloud.md](../cloud.md#the-try-on-one-real-instance) (`verda_first_contact.py --host <the short-lived host>`, a dry run first, then the billable run of about 10 to 20 minutes, which orders one instance and deletes it) |

### A failed ticket sync alerts

On a realm member (class `directory-client`) the failed-unit alert now watches
`fundament-krb-sync.service` beside `sssd.service`: a crashed, mis-set or timed-out sync raises
`SystemdServiceFailed` after 15 minutes, where it was silent before. Nothing to do in the site;
converge the metrics server and the realm members to carry it. A site that turns the sync off
(`ticket_sync_enabled: false`) gets a held failed state reset on its next converge.

### A release is installed from its published wheels

A release has its wheels on GitHub under its tag, and a controller installs them there instead of
building from the tag. The site pins what makes them trustworthy: two lines of `site.yml` beside
`release`, both quoted, which the operator's release run prints at its end:

```yaml
release: "0.8.0"
release_sha256: "<the sha256 of the release's SHA256SUMS, 64 digits>"
release_source: "https://<the address under which the release tags hold their files>"
```

Nothing refuses a site without them, and a trial run that builds a state that is no release
states neither. A controller that installs the pinned release needs both: the install refuses a
SHA256SUMS that is not the pinned one, a file that does not match it and any file it does not
name ([install-release.md](install-release.md#install-the-published-release)). What a site does
once for 0.8.0:

| Who | Step |
|---|---|
| operator | after the release run: copy its two lines into `site.yml`, commit with the pin |
| operator | on a controller: the controller account's set-up with `--release`, `--checksum` and `--source` of the site ([new-controller.md](new-controller.md)), or `install_release.py` with the same three values; `fundament --version` then says `published wheels sha256:<release_sha256>` |
| operator | a trial of a state that is no release keeps `--trial <commit>`, which builds as before |
| the site's hand scripts | pass `--release`, `--checksum`, `--source` read from `site.yml` where they passed `--commit` of the pin; `--trial` where they ran a trial |

### The inventory pull trusts only the committed host key

The vulnerability scanner's pull of a host's package inventory no longer pins a key on first use
(`accept-new`). It is strict on the host's committed `public/host/<host>/ssh-host-key.pub`
(and its hop's), rendered into `/root/.ssh/known_hosts_inventory_pull` under the host's model
name and replaced on every converge of the scanner. A re-created host at the same address pulls
again once its converge has installed the slot key; nothing is removed by hand.

The pull's ssh also reads no `ssh_config` and no global known hosts (`-F none`), so a key in
`/etc/ssh/ssh_known_hosts` or an option from `/etc/ssh/ssh_config.d` of the scanner no longer
counts beside the committed half. The role pins `ssh-ed25519` halves only, the type the product
installs; a `release_source` with `user:token@` in it is refused by the load, and
`install_release.py` takes only `https` (plain `http` only to `127.0.0.1` or `localhost`).

| Who | Step |
|---|---|
| operator | for every host the scanner pulls and that has no half yet: `fundament secret init host/<host>/ssh-host-key`, commit the file. Until then the host is not pulled and the finding `inventory-unpulled` names it |
| operator | a re-created host still needs `converge --limit <host> --rekey <host>` after an out-of-band check of its first key ([../converge/index.md](../converge/index.md)); the pull needs nothing more |

### The mesh's management is converged from the model (`network.mesh_converge`)

`fundament play network.mesh_converge` writes the mesh provider's account from the model: the
groups, networks, routers, resources, policies and nameserver groups of the objects the product
marks as its own, as the plan of `--check` shows. Nothing is written until the operator runs it,
and a hand-made object is never written or deleted. It reads and writes with the token in
`site/provider/<mesh>/token` that `network.mesh_inventory` already reads
([converge-mesh.md](converge-mesh.md)).

The mesh as a flow source is now `{mesh: <provider>}` and the foreign row that stood for it is
deleted (the inventory no longer takes the rows that hold the account's range). A site with a
mesh changes:

| File or step | Change |
|---|---|
| `site.yml` `providers.<mesh>` | `prefix` (the account's range, as a row of `foreign` held it), `members` (the account's group of the operator's devices, which the policies and nameserver groups admit; a provider without it derives nothing) |
| `policy.yml` | each flow with `from: {foreign: <row>}` for the mesh states `from: {mesh: <provider>}`; the row is deleted |
| `services.yml` | a publication's `auth: {network: {foreign: [<row>]}}` for the mesh states `{network: {mesh: [<provider>]}}` |
| host firewalls | toward a segment its routing peers route, a rule from the mesh names the routing peers' addresses there (they masquerade); the converge shows the rules that change |
| `fundament play network.mesh_converge --check` | the plan; the first real run creates the derived objects beside the hand-made ones and takes none over |

### The mesh token goes to https only

A mesh provider whose `management` is not an `https` URL and that states no `api` is refused at
load: the API base derives from `management` and the admin token goes there, so it is never sent
in clear. State `api: https://...` (or an `https` `management`). A flow named `route-<segment>`
for a segment a routing peer of the mesh routes is refused too (rename the flow): its group
would be the routing peers' group. The converge now also refuses a routing peer that waits for
approval in the management, and a failed write no longer holds the deletes of policies and
nameserver groups.

### The appliance's WireGuard can be the model's

Nothing changes for a site that does not ask: `wireguard` is in no default of `opnsense_converge_areas`.
A site whose appliance states a `wireguard` interface and keeps its tunnel by hand in the GUI moves it
to the model in this order:

1. `fundament check`; the interface is named `wg<n>` (the device the appliance makes), each peer's host
   name holds only letters, digits, dot, dash and underscore, and `fundament secret slots` lists
   `host/<appliance>/wireguard-<interface>` (the slot the private key is read from; make it with
   `fundament secret init`, and commit the public half if the interface has none).
2. Name `wireguard` in the appliance's `opnsense_converge_areas` (`hosts/<appliance>.yml`, the list its
   `params` hold, `wireguard` added to the others) and run the converge with `--check`. It lists the
   hand-made instance and peers that hold a derived one's name, number or key; they are never taken over.
3. At a time the tunnel may be down: delete the hand-made instance and its peers in the GUI, then run the
   converge. It makes the peers, then the instance with its key from the slot, switches the service on and
   reconfigures once. A tunnel the model states and the box already holds is not rewritten by a later run
   that changes nothing; one that changes is named by `--check` and written only with
   `-e '{"opnsense_converge_tunnel_bounce": ["wg0"]}'` ([../network.md#the-appliances-wireguard](../network.md#the-appliances-wireguard)).
4. The peers' allowed addresses that were the operator's edit in the GUI are the model's now: what the
   appliance's entry for a peer states in `allowed`.

### A site role takes the model's addresses and prefixes by binding

A site role's option can be bound to a service's address as the host reaches it, to a segment's
prefix and to a host's address on a segment, on a managed host and on a play target. A site that
restates such a value as a class value (a proxy address, a bypass prefix, a time source) can drop
the class value, declare the option `bound` and name the key; nothing forces a site to.

| File or step | Change |
|---|---|
| the role's `meta/fundament.yml` | `bound: [<role>_service_<service>_address, <role>_segment_<segment>_prefix, <role>_host_<host>__<segment>_address]`, hyphens of a name written `_`; the option is declared in `argument_specs.yml` |
| `catalogue/profiles.yml`, the role's row | `bind: [site_services, site_segments, site_hosts]`, those the role takes |
| the class's `params` | the restated value is dropped |
| `fundament check` | a name that is no service, segment or host is a load problem: `the binding has no such key` |

A play target whose sudo sets `requiretty` takes `requiretty: true` in its `login`
(`hosts/<target>.yml`): the inner run of its site roles then does not pipeline, which the hand
change on the target replaced ([../model/site-roles.md](../model/site-roles.md#on-a-play-target)).
A login without it is as before.

### `person invite` refuses a backup target at an example host

An invitation for a person whose row states `mac_backup` is refused while the off-site provider
states a host under a documentation domain (`example.org`, `example.net`, `.test` and the like):
the person's `pledge` would keep that target and bind the backup key to it. State the provider's
real host in `site.yml` `providers.<name>.host` and its host key in `person_backups.host_key`
before the invite. A person without `mac_backup` is invited as before.

### A hosted-directory site may put its user machines on one shared client

A site on a hosted directory that does not want one Secure LDAP client per machine states
`shared_clients` on its hosted-ldap provider: a named client and the hosts that present it
together ([../model/people.md#a-shared-client](../model/people.md#a-shared-client)). A site that
states nothing changes nothing. A host on a shared client has no slot `host/<host>/ldap-client` any
more; one certificate on all of them means that a compromise needs a new one on all of them.

| File or step | Change |
|---|---|
| provider's console | one Secure LDAP client for the set, its certificate and key downloaded |
| `site.yml` | on the hosted-ldap provider, `shared_clients: {<name>: {hosts: [<host>, ...]}}`, every host named, none on two clients |
| `fundament check` | no `model:` line; a name that is no host, or a host that is parked, not converged or runs without the directory client, is a `model:` line naming it |
| `fundament secret slots` | `site/ldap-client/<name>` as a `stop` slot, and no `host/<host>/ldap-client` for a listed host |
| `fundament secret put site/ldap-client/<name> --from-file <file>` | the record `{certificate, key}` imported ([rotate-shared-ldap-client.md](rotate-shared-ldap-client.md) has the file's form) |
| `fundament secret check` | for each listed host that had a filled `host/<host>/ldap-client`, `orphan: points at ...`; `fundament secret rm host/<host>/ldap-client` removes each |
| `fundament converge` | each listed host takes the shared certificate and SSSD restarts once; the provider's console then deletes the host's old client |

### A site's own resolver on a managed host states a type flagged `resolver`

0.7.0 and 0.7.1 install Unbound (`fundament.network.unbound_resolver`, and `unbound_stub_zones`
where the site has zones) on every managed host that provides a service of type `dns`. A site that
runs another resolver there, installed by a role of its own, states a service type of its own with
`resolver: true` before it converges that host at a release from 0.7.0 on, and gives the service
that type: the product then installs no Unbound on it and the resolver contract holds as for `dns`.
A site that runs the product's resolver changes nothing.

| File or step | Change |
|---|---|
| `catalogue/service-types.yml` | a type of the site with `resolver: true`, endpoints on port 53 udp and tcp, `units`, and `suffixes` and `upstreams` params where the site sets them |
| `services.yml` | the resolver service's `type` is that type instead of `dns` |
| the site's resolver role | on its row, `bind: [site_names, site_zone_forwards]` where it answers the site's names and forwards zones ([../model/site-roles.md](../model/site-roles.md)) |
| `fundament check`, then `fundament flows` | no `unbound_resolver` on the host; the flows to port 53 as before |

### A site's domain is one entry

`base_domain` derives what is the domain spelled another way, and `fundament check` names a
stated value that equals its derivation as `redundant`. A site that writes nothing differently
sees only those lines; each is dropped or, where the value is meant to stay when the domain
changes, acknowledged. Nothing forces a site to drop them. A changed domain then is one edit in
`site.yml`, but for the pinned values and the role inputs the site words itself
([../model/names.md#one-domain](../model/names.md#one-domain)).

| File or step | Change |
|---|---|
| `site.yml` | `realm`, a `public-dns` provider's `zone`, a `hosted-ldap` provider's `users`, `groups` and `admin_email`, an `oidc-issuer`'s `admin_email` and `group_domain` are left out where they equal the derivation; each stays where it differs |
| `segments.yml` | a portal's `sso` states `port` (or nothing) in place of `origin` and `logout_return` where they are the portal's name over https and its logout path |
| `hosts/<proxy>.yml`, a class | `nginx_reverse_proxy_index_logout_url` is left out where it is the portal's logout return (a site with one portal now gets the link without stating it) |
| `persons.yml` | a `mail` that is `<login>@<base domain>` and that no delivery of the person's profile needs stated is left out |
| a hand script or page that writes the domain or a name out | `fundament query domain`, `realm`, `host HOST` or `service SERVICE` |
| `fundament check` | no `redundant` line |

### A new enrolment revokes the person's earlier VPN certificates

`fundament person enrol` of a person with a VPN certificate signs the new one and then revokes every
other certificate the online signer holds valid for that login, at the signer and on the appliances,
whose live tunnels of the person end. The product holds one enrolled machine per person (one block
of four keys), so a second certificate for the same login is the replaced machine's. Nothing in a
site's files changes. A site that has a person on two machines at once, the second by `fundament
person vpn-cert` or by an earlier enrolment, sees the first one's certificate revoked at the next
enrolment of that person and has the first machine's certificate signed again
([../network.md#a-persons-vpn-certificate-at-enrolment](../network.md#a-persons-vpn-certificate-at-enrolment)).

| File or step | Change |
|---|---|
| the signer's host | a converge brings `fundament-ca-revoke` with `--except`, which the enrolment uses |
| `fundament person enrol` | one more line, `revoked the earlier VPN certificates <serials>` or `no earlier VPN certificate was valid`; exit 1, with the serials to try again, where a revocation failed or the signer's journal does not show every certificate its key ever signed; on a new site the first enrolment of each person ends at `no earlier VPN certificate was valid`, exit 0 |
| the signer's host | the converge gives `fundament-ca-revoke` the moment the signer's key first lay on the host, from the store; a signer whose key predates that has none and answers as before until its journal reaches back the longest validity, unless it is minted anew ([below](#a-signer-key-made-before-this-release)) |
| a hand script that enrols a person and then revokes by hand | the revocation is done by enrol |

### A signer key made before this release

A key made by an earlier release has no `made` in the store, so the converge records no
hand-over for it: whether it lay on a signer's host long before cannot be read from the
certificate (its start is the day of the last renewal, later than the key's birth) or from the
store, and a guess would let a lost journal pass for a young one. So a signer whose key predates
this release answers `no recorded hand-over` at every enrolment and offboarding, exit 1, until
its journal reaches back the longest validity a person's certificate has (`vpn_days`).

A site whose signer has **issued nothing** (its host was never converged, or no person was
enrolled) ends that by minting the signer anew; nothing trusts the old key's certificates, since
there are none. No sitting is needed: the key may be made on the release day and the signer's
host converged days later, since the converge records the moment the key first lies on the host,
and a journal that starts then is whole. A site whose signer has issued
certificates mints no new key: the person's certificates are checked against the old key's
CRL, which nothing renews, so they would have to be issued again
([rotate-secret.md](rotate-secret.md#the-site-cas)); it waits until the journal reaches back.

On the Mac, in the site directory `<site dir>`, in this order:

1. `fundament secret --site <site dir> rm site/ca/intermediate`, the ref typed back.
2. `fundament play identity.ca_intermediate`: a new key, its certificate under the VPN CA
   (`site/ca/vpn` is not touched); expect `minted or renewed`.
3. Commit `public/site/ca/intermediate.pub`.
4. `fundament converge --limit <the ca service's host>`, then `fundament converge --limit <each
   host that holds a responder>` and `fundament play network.opnsense_converge -e
   fundament_firewall=<the appliance>`: they hold the signer's certificate, the responder as the
   authority it admits clients under and the signer's CRL, the appliance in its trust area. The
   root, `public/site/ca/vpn.pub`, is the same, so no person's profile and no host that trusts
   only the root changes.

Expect at the first enrolment of a person afterwards `no earlier VPN certificate was valid`
and exit 0, whenever step 4 ran. The moment is recorded by the converge that puts the key on
the host, or by a later one where that failed first and the unit has not run since the host
booted; a key whose converge failed before the record and whose unit then ran has none, and the
signer answers `no recorded hand-over` as one of an earlier release: mint it anew again. Not
verified: what an appliance does with an authority whose certificate was replaced under the same
name (read from the model, not run).

### The IKEv2 responder offers no `default` proposal set

The Linux responder (`ikev2_responder`) and the appliance's `ipsec` area stated no proposal, or
strongSwan's `default` after one, which on strongSwan 6.0.x still admits 3DES and SHA-1. Both now
state theirs: X25519 with AES-256-GCM, then MODP 2048 with AES-256 and SHA-256, which is what a
profile made before names or lets macOS offer. A client that connected through another suite of
the old `default` set no longer does; a Mac with a profile of today is not among them. No hybrid
(ML-KEM) proposal is offered yet: Debian 13's strongSwan 6.0.1 and OPNsense 26.1 take none, so the
VPN stays classical for the persons of every site until the OS carries one.

| Site | What changes at the repin |
|---|---|
| a site with a Linux responder on Debian 13 (a hub) | the next converge rewrites `fundament-ikev2.conf` and loads it; live tunnels stay until they end |
| a site with an OPNsense responder | `converge --check` shows `proposals` on each `IKEv2 <segment>` connection and `esp_proposals` on its child; the converge writes them and reconfigures IPsec |
| `services.yml` | the `ikev2` service may state `params: {key_exchange: required}`; the load refuses it where the responder cannot offer the hybrid, so a site states it once its responder can |
| `client_release` | `reads_key_exchange: true` where the pinned `pledge` reads the bundle's `vpn.key_exchange`; the pin and the statement move together, and a pin that does not read it gets a bundle without the member and, where the responder is hybrid, a finding |

Hand check, after the converge, on a Mac with a VPN profile made before the change: connect the
service; on the Linux responder `swanctl --list-sas` names `AES_CBC_256`, `PRF_HMAC_SHA2_256` and
`MODP_2048` for the IKE SA (on the appliance, the same in `swanctl --list-sas` at its console).
That the third proposal still admits the profiles of today is what this shows. Nothing ran on a
host for this change.

### A change of a site's base domain is moved by one command

A site whose `base_domain` changed from a release before, or changes it now, has on each
controller a store, converge settings and run state under the old key. Nothing moves them
unasked: every run, session and `secret` command is refused with exit 4 and the command, and
`fundament controller rename-site --check` shows what it would do. The site's own script for this
move (a hand script of the site) is deleted with the site's move to this release: the product
keeps no compatibility for it. On each controller, in the site directory, with the new domain in
`site.yml`:

| Command | Expect |
|---|---|
| `fundament controller rename-site --check` | the plan, no change |
| `fundament controller rename-site` | the items copied, proved, renamed into place; the old ones put aside as `<name>.moved`, with the `rm -r` line of each |
| `fundament controller check` | `ok:` for the store; a `finding: moved store:` per old item until it is removed |

A controller whose clone still carries the old name (the operator's own account) runs the same
command there. The old keychain items stay readable to an older commit; delete them in the
Passwords app by the service name. [change-base-domain.md](change-base-domain.md).

### The approval broker sends the revoked host certificates to its pledges

From the release where `client_release` may state `reads_tls_crl`. The site CA's list of the
revoked host certificates (`public/site/ca/revoked.txt`) reaches the approval broker's host as
`/etc/page/tls-crl.pem` and the broker's settings name it as `tls_crl`, so a pledge and a pact
refuse a service whose host certificate is on it. Nothing changes until the site states that its
pinned `pledge` reads it: an older pledge closes its connection on the list's message and an older
pact refuses a bundle with the member. Order: first pin a release of the approval tools built from
commit 1056218 or later (`pledge --version` names its commit; `git merge-base --is-ancestor
1056218 <commit>` exits 0) on the persons' machines and the agents' hosts, then state
`reads_tls_crl: true` and converge the broker's host.

| File or step | Change |
|---|---|
| `services.yml` | the approval broker's `client_release` states `reads_tls_crl: true`, with the pin that reads it |
| `fundament check` | while a host certificate is revoked and the pin is not stated to read the list: one `finding:` line naming the tag; it ends with the statement |
| `fundament converge` of the broker's host | `/etc/page/tls-crl.pem`, the setting `tls_crl`, one restart of the broker; the watch file lists the list |
| the metrics server | the rule `CrlExpiring`: a list of the NFS servers or the broker with under 21 days left |

[revoke-host-certificate.md](revoke-host-certificate.md).

### The guest fence leaves what the site did not fence

Nothing is asked of a site that fences nothing: its guests' NICs and guest firewall files stay
as the node holds them (the earlier release took `firewall=1` off every NIC the model did not
fence). Two things change for a site that fences guests or states `proxmox_firewall_take_over`:
a `proxmox_firewall_take_over` date now covers only what a file held up to the end of that day
(UTC), so a `cluster.fw`, `host.fw` or `<vmid>.fw` a hand or the GUI changed after it is refused
again until the date is renewed ([../virt.md#proxmox_firewall](../virt.md#proxmox_firewall)); and
a node with a fenced guest fails its run while `pve-firewall` is not active or `pve-firewall
compile` warns. The first converge after the repin shows both in its dry run.

### A host can prove a restic repository it does not own

Optional; a site that states nothing new gets nothing new on any host (its rendered files and the
slots each host may read are unchanged). An entry of `backups.yml` on the restic engine may carry
`cold_restore: {host, schedule, timeout, stale_after}` ([../storage.md#cold-restore](../storage.md#cold-restore)):
the named host gets the role `fundament.storage.restore_host`, a copy of the repository's key
and password (the store's `site/backup/<repository>/key` and `password`, no new slot), and a
monthly or otherwise scheduled job that restores a file out of the repository and reads it back.
The key is the writer's: say so in the site's own page where this host is not as trusted as the
entry's.

| File or step | Change |
|---|---|
| `backups.yml` | an entry's `cold_restore` block; nothing else is asked |
| `fundament converge` of the named host | restic, the files under `/etc/fundament/cold-restore`, `/etc/fundament/cold-restore.json`, the unit and timer `cold-restore-<entry>` |
| the metrics server | the rule `BackupColdRestoreFailed`, and the existing `backup` pack's stale rules for the new job |

### The signer's apt key is pinned

`step_ca` hands `apt_source` the sha256 of smallstep's repository key (`step_ca_apt_key_sha256`),
so a key other than the pinned one is refused before it is written; before, the key was taken as
the URL served it. The value is first-use trust: taken from the role's URL on 2026-12-17
(fingerprint 35BA A0B3 3E9E B396 F59C A838 C0BA 5CE6 DC63 15A3), not compared with a fingerprint
the vendor publishes. A key the vendor rotates makes the signer's converge refuse until the
input carries the new value: a site sets `step_ca_apt_key_sha256` in the host's role params, and
the product's next release moves the default.

| Who | Step |
|---|---|
| operator | nothing, unless the vendor has rotated the key: then the new sha256 of the text at `step_ca_apt_key_url` |

### The DCV license slots are text

`service/<license>/license-file` and `isv-settings` of a `dcv-license` service are slots of kind
`text`, no longer `blob`: the binding hands the role both as lookups, which refuse a blob, so a
converge of the license server stopped at its first task with "a blob is delivered with
`fundament.core.secret_file`, never returned". `fundament secret slots` shows the new kind. A site
that has imported the two files as blobs imports them again (`fundament secret put` takes the
slot's kind; remove the old ref first), then converges the host.

| Who | Step |
|---|---|
| operator | only where the two files were imported before this release: `fundament secret rm` and `fundament secret put` for each, then the converge |

### A person's Mac backup may go to an sftp-box provider

From the release where an off-site provider of kind `sftp-box` (a hosted storage box) may state
`person_backups` ([../model/storage.md#at-an-sftp-box](../model/storage.md#at-an-sftp-box)). A site
that backs up no Mac, or does at a `zfs-host`, sees no change. A site with a storage box:

| File or step | Change |
|---|---|
| `site.yml`, the box's provider | `person_backups: {path, host_key, fresh_within_hours, stale_after_hours}`; no `account`, `port` or `quota` (each is refused there: the box's own `port` is the target's, and a box has no quota per account) |
| `persons.yml`, the person | `mac_backup: {account: <the sub-account's name>}` once the provider made it, then the `key` as before; a person's or profile's `quotas.offsite` is refused for such a person |
| `fundament check` | a `finding:` line for a person whose `mac_backup` has no `account`; `person invite` refuses until it has |
| the provider, by hand | per person a sub-account and the key's line, once an automatic snapshot plan: [add-person.md#at-an-sftp-box-provider](add-person.md#at-an-sftp-box-provider) |
| a leaver | the holder's line names the account from the row, and the order: key first, then the directory read-only |

## 0.7.0

### A site pins the exact release

From the first release. `release` in `site.yml` is the version of a release, three numbers,
quoted, and nothing else; every release, a patch too, asks a site to move its pin.

| File or step | Change |
|---|---|
| `site.yml` | `release: "0.7.0"`: a major.minor or an unquoted number is refused at load, and the refusal says what to write |
| `fundament check` | no `release:` line once the installed tool is the tagged release; one names the pin, the installed version and commit and why they differ |
| a run on another fundament state, on purpose | `fundament --other-release <command> ...`, never a field of the site; it warns in its first and last line and in its record |

### A deleted cloud instance leaves no public name

`fundament play cloud.delete_cloud_vm -e host=<name>` also withdraws the host's dynamic public
names from the zone, and reads the zone's token slot for it: a site that has a `public-dns` provider
already holds that slot for `provision`. An instance deleted in the provider's console leaves its names
in the zone, pointing at an address the provider may give to another customer; run the play for that host
too (it finds no instance and withdraws the names). `fundament play` no longer probes the key of a host
that a play on the controller alone only names (`cloud.provision`, `cloud.delete_cloud_vm`), so these two
run for a host whose instance is gone.

| File or step | Change |
|---|---|
| a host whose instance was deleted in the provider's console | `fundament play cloud.delete_cloud_vm -e host=<name>` before its file is removed |

### A placement names ordered candidates

A cloud VM's `placement` may state `candidates`, an ordered list of `{instance_type, location}` rows,
first preferred, instead of `instance_type` and `location`; `provision` takes the first row the
provider has free (a capacity refusal moves on, any other error stops) and never orders outside
the rows. A site changes nothing it does not want: a placement with one type and one location behaves as
before. `fundament play cloud.provision -e host=<name> --check` names every row the order may take and
why each is taken or not; read it before the billable run. An existing instance stays where it is.
The order of the rows is the site's statement of where its data may lie, `location: auto` is not.

| File or step | Change |
|---|---|
| a host's file, `placement` | `candidates: [{instance_type: <type>, location: <region>}, ...]` in place of `instance_type` and `location`, not both |
| an `image: {template: <family>}` with candidates | every row names the one location the template volume is in |

## before 0.7.0

### A site states its default OS once

From the release where `site.yml` may state `default_os`
([../model/hosts.md#the-operating-system](../model/hosts.md#the-operating-system)). A site that
writes nothing sees no change, and nothing forces any of this. A site that wants it:

| File or step | Change |
|---|---|
| before the edit, `fundament doc` | keep the host pages: their `OS` rows are what must not change |
| `site.yml` | `default_os: <definition>`, the OS most managed hosts run |
| `hosts/<host>.yml` of a managed host that runs it | `os` may go |
| `hosts/<host>.yml` of any other host | keeps `os`: a managed host that differs, and every host without `managed`, which takes no default |
| `fundament check`, `fundament doc` | every host page's `OS` names the same definition as before; where the line went it adds that it is the site's default. A line deleted from a host that differs loads as the default's wherever a class and an image allow it: the page is where it shows, then the converge's OS gate |

### An external issuer's client ids lie in the store

From the release where the id of a client at an external issuer is imported beside its secret
([../model/idp.md#an-external-issuer](../model/idp.md#an-external-issuer)). A site whose
`site.yml` names a provider of type `oidc-issuer` changes this; a site with its own IdP nothing.
Until it has, `fundament check` lists the new slots' missing rows and a converge of a host with
such a sign-in stops at the secret gate.

| File or step | Change |
|---|---|
| `fundament clients` | per `gate` and `sso` client a line `id service/<service>/oidc-client-id` |
| at the issuer, for each such client | read the id it assigned. A client registered under the service's name, at an issuer that let the operator choose, keeps it |
| the store, for each such client | `fundament secret --site DIR put service/<service>/oidc-client-id --from-file FILE`, one line holding the id; delete the file, commit the site |
| the site's `secrets-sources.md` | a row per new slot: `service/<service>/oidc-client-id`, where the id is read |
| a `seat-manager` service | no client and no `service/<service>/oidc-client-secret` slot any more: drop its `secrets-sources.md` row, remove a stored value (`fundament secret rm`) and delete the client at the issuer. Its host stays refused; a `place` service can stand where it did ([below](#place-can-stand-where-the-seat-manager-did)) |
| a captive portal | nothing: id and secret are on the appliance, entered by hand |
| the converge | every host with a gate, the dashboards, the remote console, the chat server or the signer |

### A role holds groups

From the release where a role group's row may list `holds`
([../model/groups.md#what-a-role-holds](../model/groups.md#what-a-role-holds)). A site that writes
none gets two changes. `fundament check` names each entitlement in force that no role holds and
nobody is known to ([../model/findings.md#finding-entitlement-nobody-holds](../model/findings.md#finding-entitlement-nobody-holds)).
And on a directory site the converge of the directory server takes out of each sudo rule of the
model every role group of the model that the rule's grant does not name, one added by hand
included.

| File or step | Change |
|---|---|
| `identity.yml`, the role's row | `holds: [<groups of tier entitlement>]`: what every holder of the role has |
| `people.yml` | take those groups out of every profile with that role; the load refuses a profile that lists one |
| `identity.yml`, a local site | a `gid` for each held group where a person or account is in the role; a derived group takes a row of its own: `ent-<name>: {tier: entitlement, gid: <a free gid>}` |
| `persons.yml`, a local site | the held groups may leave the rows of the role's persons: the load derives them |
| `identity.yml`, a directory or hosted directory site | leave off `holds` a group a program reads as one name; the load says which |
| class and host values, the site's own roles | where one names a held group (`ssh_server_allow_groups`), name the role beside it |
| an application behind a sign-in that maps groups to rights of its own | map the role group too |
| `acknowledged.yml` | an entitlement given person by person on purpose: acknowledge its line with who is given it |
| the directory, before the converge | a role added by hand to a sudo rule of the model is removed: hold the rule's group instead, or give the role a rule of its own |
| the converge | the directory server and every host and service that reads the group; the broker's directory sync follows at its next run |
| the directory or the provider, once | memberships persons already have of their own stay, and a line dropped from `holds` ends nothing for them: remove those the role now says (`ipa group-remove-member <group> --users=<login>`, or the provider's console) |

The role inputs `ethercat_cap_group`, `workstation_network_group` and `ipa_cert_required_group`
are lists now, under the names with an `s`; they are bound, so no site value changes.

### The remote console installs a pinned MeshCentral release

From the release where the remote console's role installs MeshCentral from a lock
([../enroll.md#the-release](../enroll.md#the-release)). No site file changes. The next converge of
the console's host moves its Node to the 24 series (a host on 22 moves at that converge, the role
installs `nodejs=24.*`), installs MeshCentral 1.3.2 over whatever release
the host picked on the day of its first install, and restarts the service once; `meshcentral-data`
stays. In a scratch container an account made under 1.3.1 was still there after the converge; a
database with devices and a history was not tried.

| File or step | Change |
|---|---|
| `services.yml` or a class, a stated `meshcentral_node_series: node_20.x` or `node_22.x` | `node_20.x`: delete it, the run fails, the release needs Node 22.21.1 or later. `node_22.x` runs, but holds the host on 22, whose support ends 2027-04-30: delete it to follow the product |
| the console's host | reaches `deb.nodesource.com` and `registry.npmjs.org` at the converge, GitHub at the first start after it for the agent binaries |
| a module or an update made by hand under `/opt/meshcentral` | gone: the tree is the lock's, and the web interface no longer updates |

### An administrator of a service holds an entitlement

From the release where who administers `place`, the remote console and the approval broker holds an
entitlement of the type ([../model/groups.md#entitlements](../model/groups.md#entitlements)). The
params that named groups are gone, and a service that states one is refused at load with the
entitlement:

| Was, in `services.yml` | Entitlement | Group, unless mapped |
|---|---|---|
| `place`, `params.admin_groups` | `place-admin` | `ent-place-admin` |
| `remote-console`, `params.admin_groups` | `remote-console-admin` | `ent-remote-console-admin` |
| `approval-broker`, `params.administrators_group` | `approval-broker-admin` | `ent-approval-broker-admin` |

Each is in force wherever its type is, whether the site stated the param or not. The group has tier
`entitlement`: a mapping to a role group is refused. Several groups named before become the members
of the one.

| File or step | Change |
|---|---|
| `services.yml` | delete the param |
| `identity.yml`, to keep a group of tier `entitlement` the site has | `entitlements: {place-admin: {group: <the group>}}`, likewise the others. One group stands for one entitlement |
| `identity.yml`, where the administrators were a role group, or several groups | nothing on a directory or hosted directory site that takes the derived group. A group of the site's own name: `groups: {<name>: {tier: entitlement}}` and the mapping row |
| `identity.yml`, a local site | `groups: {ent-approval-broker-admin: {tier: entitlement, gid: <a free gid>}}`, likewise the others |
| `people.yml` | add the group to the profile of those who are to have it, so a new person gets it |
| `persons.yml`, a local site | add the group to the `groups` of every person of such a profile, and of every other person who is to have it |
| `services.yml`, the publication of `place` | may stop naming the administrators' group: the gate admits the entitlement's. Keep a group that is also a seat group or is to pass for another reason |
| the directory | the converge of the directory server creates a derived group, empty: add the members there (`ipa group-add-member <group> --users=<login>`). It renames and removes none |
| a hosted directory | make the group at the provider, and its members, before the converge: the broker's host cannot start its unit with a group it cannot resolve |
| the converge | the directory server and the IdP first, then the hosts of `place`, the remote console and the broker |

Without members nobody administers the service through a group. On a local site `fundament check`
says so for the broker's host, which reads the group there; `place` and the remote console read it
from the sign-in. A remote console that named no admin group now names one at its OIDC strategy: an
OIDC sign-in of an account outside the group takes site administration from it, also one given by hand
(read in MeshCentral's source, not tried; [../enroll.md#meshcentral](../enroll.md#meshcentral)).

### The chat server's backup holds files

From the release where the backup of a `zulip` host holds the dump unpacked
([../storage.md#backup](../storage.md#backup)). A site with a backup entry whose `source` is the
chat service:

| File or step | Change |
|---|---|
| `backups.yml`, the entry's `verify.list_command` | a command that reads a directory: `"pg_restore --list {path}/zulip-backup/database"`. One that reads the former file, such as `tar -tzf {path}`, fails the next restore test |
| the chat host's root filesystem | room for the database uncompressed beside the uploads and Zulip's archive; before the first run read the database's size on the host, as root: `su postgres -c 'psql -d zulip -Atc "select pg_size_pretty(pg_database_size(current_database()))"'`, and `df -h /var/lib` |
| the chat host | `fundament converge --site SITE --limit HOST`: it brings the dump and load programs and the backup program together |
| after the converge | operator, on the host as root: `fundament-backup run ENTRY`. `reprovision` restores the latest snapshot only, and one made before holds a single file the new load refuses |

A snapshot made before holds `/var/lib/fundament/dumps/ENTRY.dump`: the lines Zulip's backup printed,
then its tar.gz. No load of the product takes it, the earlier release's included.

### The site is named with --site

Every command that works on a site takes it as the option `--site DIR` and never as a
positional; the environment variable `FUNDAMENT_SITE_DIR` is gone. Inside the site directory
nothing names the site, as before: omitted, it is the nearest `site.yml` at or above the
working directory. A call in the old form (`fundament check <dir>`, `fundament secret <dir> list`,
`fundament part <dir>/<part> build`) is refused with exit 2 and runs on no site. What a site
changes:

| File or habit | Change |
|---|---|
| `Makefile` | take the release's: `fundament check --makefile-template > Makefile`; it names no site and has no `SITE` variable, so `make SITE=...` does nothing |
| step lists, handover pages, scripts, CI | drop the site where the command runs in the site directory; from elsewhere spell `--site DIR`; a part is `--site <site dir>/<part>` |
| `FUNDAMENT_SITE_DIR` | delete it from every shell profile and job: nothing reads it |

`fundament check` lists a `Makefile` that differs from the release's as a `layout:` line.

### A booking estate on a hosted directory

From the release where the booking service reads the estate's group over SSSD on a hosted
directory too ([../cloud.md#the-account-table-of-a-directory-site](../cloud.md#the-account-table-of-a-directory-site)),
the nodes of such an estate carry the group's accounts. The model files stay as they are.

- Every converged host of a hosted-ldap site: `sssd.conf` now states the entry cache timeout
  (`ldap_client_cache_timeout`, 600 seconds; SSSD's own default, in force until now, is 5400),
  so the next converge writes it and restarts SSSD.
- The booking host: converge it whole. It gets `sssd-dbus`, InfoPipe for the account
  `fundament-booking`, and a service that reads the group.
- At the provider: the estate's group, its members
  onboarded (POSIX account and key), and the booking host's LDAP client allowed to read user
  and group information for them.
- Offboard with the play. A suspension by hand at the provider leaves the person in the
  nodes' table until the person also leaves the estate's group.

### The export receiver is gone; the converge keeps the appliance's configuration

From the release where every converge of the appliance keeps its configuration in the secret
store ([../network.md#the-configuration-snapshot](../network.md#the-configuration-snapshot)),
the product has no role `fundament.network.opnsense_config_repo`, no class
`firewall-config-repo` and no slot `host/<fw>/config-push-key`. Every site with an appliance
sees:

- The line `slot host/<fw>/config-push-key (class firewall): nothing on this site reads it, ...`
  is gone; an acknowledged entry of that text shows as `no such finding any more`: delete it.
- A new slot, `host/<fw>/config-snapshot`, which the converge writes; nothing is imported.
- The appliance's API user needs the privilege "Diagnostics: Configuration History" unless it
  holds every privilege: the operator sets it on the box (System, Access) before the next run,
  else the run, `--check` included, stops at the snapshot. A run's first `--check` says
  `configuration snapshot before: host/<fw>/config-snapshot differs; a run would store it`.
- Every run now ends by asking the operator to push where the store clone holds commits its
  remote lacks ([../converge/index.md#the-end-of-run-check](../converge/index.md#the-end-of-run-check)).

A site that modelled the receiver removes, in its files (the load refuses the class and the
params by their old names):

| Where | Removed |
|---|---|
| `hosts/<receiver>.yml` or `classes.yml` | the class `firewall-config-repo` |
| the receiver's `params` | `fundament.network.opnsense_config_repo.opnsense_config_repo_dataset`, `_home`, and `_user`, `_shell` where set |
| `backups.yml`, `storage.yml` | what names the receiver's dataset, once its history is no longer wanted |
| `policy.yml` | the flow that admitted the appliance to the receiver's SSH for the push; then `fundament flows --site SITE --apply` |

A site that holds halves of the key, modelled receiver or not, drops them. The operator, on the
controller, in the site checkout:

| Command | Expect |
|---|---|
| `fundament secret exists host/<fw>/config-push-key` | exit 0: a value is stored; exit 3: none, and only a file `public/host/<fw>/config-push-key.pub`, where there is one, is removed with `git rm` |
| after exit 0: `fundament secret rm host/<fw>/config-push-key`, typing the ref back | `removed with its public file`, or `removed` |
| commit `public/`, then `fundament secret check` | no line names `config-push-key` |

By hand outside the model, since no converge removes anything:

- On the appliance: switch the os-git-backup plugin's push off (System, Configuration, Backups)
  and delete the private key entered there; the plugin may go (System, Firmware, Plugins).
- On a host that was the receiver, as root, HOME and DATASET being the two removed params:
  `userdel opnsense-git` (or the `_user` set), `git config --global --fixed-value --unset-all
  safe.directory HOME/config.git`, and `zfs destroy -r DATASET` only once the repository's history is
  no longer wanted: the store does not take it over.

### A host's directory entry holds its slot key alone

From the release where the directory's converge sets the SSH keys of its host entries
([../identity.md#freeipa_server](../identity.md#freeipa_server)), the first converge of a
directory server replaces the keys of each member's entry, and of its own, with the committed
half of the host's `ssh-host-key` slot. Realm machines refuse a member that does not present that
key yet: one whose half was committed after its last converge. Before the directory's converge,
converge each such host (`fundament converge --limit HOST`). A host without a committed half
(`fundament check` names it) keeps the keys its join published.

### A data volume is found by its label

From the release where an encrypted data volume is found by its LUKS2 label
([../linux.md#luks_volume](../linux.md#luks_volume)), a `storage.yml` volume of a container host
(`guest_volumes`) or a `zulip` host needs no `device`, and the finding `volume NAME: state its device; the chat
server does not probe for it` is gone; delete an acknowledged entry under that text.

A volume set up before carries no label. Per such volume, before the host's next converge:

| Where | Command | Expect |
|---|---|---|
| `storage.yml` states its `device` | none | the run opens that device as before |
| it states none, or its `device` is to go | operator, on the host as root: `cryptsetup status NAME` (the line `device:` names DEVICE; a volume that is not open: `blkid -t TYPE=crypto_LUKS` lists the candidates), then `cryptsetup config DEVICE --label NAME`, then `blkid --probe DEVICE` | `LABEL="NAME"` and `TYPE="crypto_LUKS"`; no data is touched |
| after that | delete `device` from the volume in `storage.yml`; `fundament converge --limit HOST --check` | the volume's `Find and open` task reports no change |

NAME is the volume's name in `storage.yml`. Without the label a converge of a host with no stated
`device` stops and lists the disks it saw; it formats nothing. A new volume is set up on the one
blank disk of the volume's `size` (GiB); a disk that carries a file system the provider made is
not blank.

### A delivered appliance takes its subscription key

From the release where the appliance's converge applies a delivered box's subscription key
([../network.md#the-subscription-key](../network.md#the-subscription-key)), a site with a
delivered firewall appliance sees:

- The line `slot host/<fw>/firmware-subscription (class firewall): nothing on this site reads
  it, ...` is gone; an acknowledged entry of that text shows as `no such finding any more`:
  delete it.
- A new line, `slot host/<fw>/firmware-subscription (class firewall): without a business key
  this delivered appliance runs the community firmware, ...`, until the host states
  `fundament.network.opnsense_converge.opnsense_converge_firmware_mirror`. Without a licence it
  stays open as the warning it is; a site that runs the community firmware for good acknowledges
  it with that reason.
- With a licence: the operator puts the key into the slot
  (`fundament secret put host/<fw>/firmware-subscription --from-file <file>`, one line),
  the site states the vendor's business mirror in `hosts/<fw>.yml`, then
  `fundament play network.opnsense_converge -e fundament_firewall=<fw> --check` says what
  would be written, and the confirmed run writes it. A delivered box that stated
  `opnsense_bootstrap_firmware_type` and `_mirror` states the converge's mirror instead: the
  bootstrap's switches do nothing on it. A key stored before is read as it stands.
- The slot is now of kind `text` (one line), not `blob`: the secret lookup returns no blob, so
  no run could read it.

Nothing here has been run against an appliance.

### A delivered appliance's root password is set from the store

From the release where the appliance's converge sets a delivered box's root password
([../network.md#the-root-password](../network.md#the-root-password)), **the next converge of a
delivered firewall appliance changes its root password** to what the new slot
`host/<fw>/root-password` holds, where root's hash on the box is not that password's. Every later
one compares the two and writes only where they differ, so a password set by hand is undone and a
converge that changes nothing adds no snapshot commit. A router VM (an appliance with a
`placement`) keeps `root-password-hash` and sees no change.

In the site, in the repin's commit:

| What `check` shows | Do |
|---|---|
| `slot host/<fw>/root-password-hash (class firewall): nothing on this site reads it, ...` is gone; an acknowledged entry of that text shows as `no such finding any more` | delete the entry |
| a row of the site's `secrets-sources.md` for `host/<fw>/root-password-hash` names no slot | rename it to `host/<fw>/root-password` and say where the password comes from |
| a `model:` line over a `secrets:` pointer or `shared_slots` entry that names `root-password-hash` for such a box | point `root-password` instead, at a value that is the password, or delete the pointer |

The hand check, by the operator, on the controller (any directory, `<site dir>` the site's
checkout) and in the box's web interface, `<fw>` the appliance's host name. `PLAY` stands for
`fundament play --site <site dir> network.opnsense_converge -e fundament_firewall=<fw>`, and
every real run of it takes `-e opnsense_converge_target_confirmed=<fw>` where the box is not
disposable:

| Step | Command or place | Expect |
|---|---|---|
| a way back | the box's web interface: System, Configuration, Backups, download; and know how to reach its console | a file kept off the box |
| the privileges | System, Access, Users: the API user holds "System: Access: Users" and "Diagnostics: Configuration History" | saved |
| root's SSH keys | System, Access, Users, `root`, "Authorized keys": every key root is to log in with, the controller's too where the run reaches the box over SSH | listed there; a key that stands only in root's `authorized_keys` file is removed by a write |
| the password | write it to a file as one line of printable ASCII, no space at either end, then `fundament secret --site <site dir> put host/<fw>/root-password --from-file <file>`; delete the file | stored |
| plan | `PLAY --check` | `root password: root's hash on the box is not that of slot host/<fw>/root-password; the slot's password is written, this --check writes nothing` (a box that already has this password: `... is that of slot ...; nothing is written`); a line `root password: ... Root is left as it is.` names what to fix |
| keep a session | log in to the web interface and leave it open | |
| first run | `PLAY` | the same line without `this --check writes nothing`; no failure; the task `Set root's password` changed |
| the login | in a private browser window log in as `root` with the new password; where root logs in at the console or over SSH by password, try that too | logged in; System, Access, Users shows root's groups as before |
| an unchanged password | `PLAY` again, nothing touched in between | `root password: root's hash on the box is that of slot host/<fw>/root-password; nothing is written`; `Set root's password` skipped; `configuration snapshot after: host/<fw>/config-snapshot unchanged`; no changed task, where nothing else of the model differs |
| a hand change | System, Access, Users, `root`: set another password, save; then `PLAY` | `... is not that of slot ...; the slot's password is written`; in a private window the slot's password logs in and the hand-set one does not |
| record | the property (an unchanged password is not written again, a changed one is reset), date, fundament commit, the box's release, the result; and any `which this run cannot verify` line verbatim | |
| the old value | `fundament secret --site <site dir> rm host/<fw>/root-password-hash`, once the password it was made from lies elsewhere or is known to be unneeded | removed |

A wrong value: put the right one (`fundament secret --site <site dir> put
host/<fw>/root-password --from-file <file> --replace`) and run the play again; the API pair does
not depend on root's password.

Nothing here has been run against an appliance.

### Every site has its own CA

From the release where every site has its own CA
([../adr/every-site-has-its-own-ca.md](../adr/every-site-has-its-own-ca.md)), `site.yml` holds
no `site_ca` (the load refuses it as an unknown key: delete the line), and every site derives
the two slots `site/ca/x509` and `site/ca/ssh`. `fundament secret slots` lists both; the
operator makes them once, on the controller in the site checkout (an agent never runs `init`):

| Command | Expect |
|---|---|
| `fundament secret init site/ca/x509` | `public file: .../public/site/ca/x509.pub` and `created`; on a site that had the CA, `site/ca/x509: exists; init is create-only`, nothing to do but commit the half if it is not |
| `fundament secret init site/ca/ssh` | the same for `public/site/ca/ssh.pub`, one `@cert-authority * <key>` line |
| `git -C <site checkout> add SITE/public/site/ca/x509.pub SITE/public/site/ca/ssh.pub`, then commit | `git status` clean |

Without the two `init`s the next converge's gate makes both slots and writes the halves, and the
run after it is refused until they are committed
([../converge/index.md#the-boundary](../converge/index.md#the-boundary)). `fundament check`
passes without them, but an appliance whose `opnsense_converge_areas` name `trust` (the default)
is refused its converge with the finding `host <box>: the trust area imports the site CA and
public/site/ca/x509.pub is missing; run the secret gate and commit the public half` until
`x509.pub` is committed; after that its run imports the site CA as an authority. A box that
keeps its own trust store and IPsec leaves `trust` and `ipsec` out of its areas.

At each host's next converge: `ssh_host_cert` on every converged host (an SSH host certificate
and an sshd drop-in, `sshd -t` checked), `host_tls` on the providers of `approval-broker` and
`player` (the host's TLS pair; the services take its key by systemd credential and no longer
read the hand-made files under `/etc/page/tls` and `/etc/player/tls`, which the operator
removes after hand check H10, [../model/approvals.md#hand-check-h10](../model/approvals.md#hand-check-h10)).
No converge is forced. The plain-NFS finding of a site without a directory now ends
`; xprtsec mtls closes it` on every site: acknowledged entries under the old text show as
`no such finding any more`, and the new lines are acknowledged again
([read-findings.md](read-findings.md)).

### A site's VPN gateway can be a Linux host

From this release a service of type `ikev2` may be provided by a managed Linux host, a cloud VM
([../adr/ikev2-responder-may-run-on-a-linux-host.md](../adr/ikev2-responder-may-run-on-a-linux-host.md),
[../network.md#the-ikev2-responder-of-a-linux-host](../network.md#the-ikev2-responder-of-a-linux-host)).
A site that keeps its appliance's responder changes nothing. A site that moves its gateway writes,
in one commit:

1. `hosts/<gateway>.yml`: an interface `{name: ipsec0, type: ipsec}` (no `key`), a public name
   (`names`, `public: true`, `vpn: true` if it has several), the class `cloud-hub` where it is the
   site's tunnel hub, or a host whose firewall leaves forwarding open;
2. `attachments/<segment>.yml` for each pool: the row at the segment's gateway index moves to
   `owner: <gateway>, interface: ipsec0`, and the pool segment loses `egress`, which a segment no
   appliance gateways does not state: what it reaches is its flows' (a flow `{from: <pool>, to:
   internet}` where it should);
3. `services.yml`: the `ikev2` service `provided_by: {host: <gateway>}`, on the segments the gateway
   is reached on;
4. `hosts/<fw>.yml`: the appliance's `ipsec0` interface goes, and `trust` and `ipsec` leave
   `opnsense_converge_areas` unless the appliance still terminates another pool. The appliance is
   then a spoke of the star that dials out: its WireGuard peer entry for the gateway (`allowed`)
   states what the gateway routes to it, and the gateway's for the appliance what lies behind it;
5. the gateway's `host_tls` certificate carries the public name from its next converge;
6. a gateway that is a cloud VM: its public name lies in the zone of the site's `public-dns` provider
   (the load refuses a responder whose name no record answers), and every WireGuard spoke of the star
   dials it by that name: `endpoint: {name: <name>}` on the peer row for the gateway, which replaces
   `endpoint: {segment}` (the appliance's own entry is what the operator enters in its GUI). A spoke
   dials the gateway by that name; `fundament-wg-reresolve.timer` sets the endpoint again within a
   minute where the name now answers with another address, so no restart is needed;
7. nothing for the way in when the responder is down: the product opens public SSH on a gateway host
   while strongSwan is not active ([../network.md#the-ikev2-responder-of-a-linux-host](../network.md#the-ikev2-responder-of-a-linux-host)).
   A `wg_fallback_ssh_peer` of the host's is no longer needed for that; a site that states one keeps
   a door that also opens on that peer's handshake;
8. a controller whose segment is a pool of the gateway: a flow that admits it to the gateway host itself,
   `{from: admin-sources, to: {service: sshd}}` or a flow to a segment the host holds an address on. The
   model derives none, and without one the pool reaches nothing on the host: the hub's firewall admits
   what the flows state from a pool to the host, for traffic out of the tunnel only, and the same
   address in clear is dropped there and in the forward chain;
9. a flow from a group of several pools counts for each pool it names: one flow, not one per pool, and
   the tunnel of each carries its destinations. A flow toward a host name (`{fqdn: ...}`) is the
   appliance's alone: the gateway host renders neither a forward row nor a selector for it, so a pool
   reaches that name only where a flow states its addresses (a `foreign` row, a segment).
10. the appliance that is a spoke now, in `hosts/<fw>.yml`: the `allowed` of its peer entry for the
   gateway names every segment behind the gateway that the site's flows state something from or to
   (each pool, the gateway's bridge, the booked nodes' tunnel); the tunnel segment itself may stay in
   the list and is ignored. `fundament flows` then shows the appliance's rules for a source in a pool on
   the tunnel segment's interface (`router <fw> ... in <tunnel segment>`) and the passes toward the
   bridge and the gateway's own tunnel address, and `fundament check` stops naming a host behind the
   gateway as one the vulnerability scanner has no path to; the scanner's pull of such a host and the
   derived flows it brings are in the lock. What no flow states renders nothing: a route admits
   nothing, and a flow derived from behind the gateway (a container shipping its logs) renders none
   on the appliance, so a site that wants one states it as a flow.

Persons' certificates stay valid: they name the segment and the VPN CA, neither of which moves.
Their profiles name the new server address and, as remote ID, the gateway's public name; the site
CA still signs the server's certificate. Converge the gateway, then run the first-VPN hand check
([../network.md#the-first-vpn-of-a-site](../network.md#the-first-vpn-of-a-site)) before the
appliance's area is removed.

### A site's cloud part can carry its own issuer and resolver

From this release the `acme-issuer` and the `dns` service may be provided by a managed Linux host:
a guest of an Incus host, a VM, a hub
([../edge.md#acme_issuer-acme_run_timer-acme_cert](../edge.md#acme_issuer-acme_run_timer-acme_cert),
[../network.md#the-resolver-of-a-linux-host](../network.md#the-resolver-of-a-linux-host)). A site that
keeps its issuer in a container of its Proxmox node and its resolver on the appliance changes
nothing, and its `fundament check` shows no new line. A site that moves them writes, in one commit:

1. **The issuer.** `services.yml`: the `acme-issuer` service `provided_by: {host: <host>}`. The host
   is a managed Linux host with no `presence: ephemeral` (it stays up and has its own timer); on an
   Incus host it is a container with an `incus-image` row in `virt.yml`. `storage.yml`: the dataset
   mount of the old issuer's store goes, a standalone issuer keeps `store` on its own disk. Every
   consumer is delivered by `push` from then on, a guest of the issuer's own host included
   (`share` is for a container of a Proxmox node and the guests beside it): each consumer needs
   the key `account/cert-push/ssh-key` in the store (`fundament secret init`) and the flow from the
   issuer to its ssh endpoint, which the model derives. The DNS credential is the issuer's slot
   `service/<issuer>/dns-env`, unchanged.
2. **The resolver.** `services.yml`: a `dns` service `provided_by: {host: <host>}` on the segments it
   is offered on (the tunnel segment, the pools the host ends), and `upstreams` for what the host
   itself asks. The segment of an Incus host's managed bridge needs no place there: its guests ask
   the bridge's dnsmasq, which asks the host. The flows from the offered segments to port 53 on the
   host are derived.
3. `fundament check`: the issuer's moved certificates read `delivery push`; a `finding:` line for
   a missing `cert-push` key names the slot.

No role removes what a role no longer runs: the old node keeps its `acme-run.timer`, which starts
a container id that is gone. On the Proxmox node, after the moved issuer has pushed to every
consumer: `systemctl disable --now acme-run.timer`, then delete `/etc/systemd/system/acme-run.service`,
`/etc/systemd/system/acme-run.timer` and `/usr/local/sbin/acme-run.sh`. Until the first push a
consumer serves the certificate it has.

### A pool reaches the resolver it is handed, and a cloud part resolves the site's names

From this release a gateway host that is the IKEv2 responder and a cloud VM with a Linux resolver
of the site work without a new word in the model
([../network.md#the-resolver-of-a-linux-host](../network.md#the-resolver-of-a-linux-host)). A site
with neither changes nothing. `fundament check` shows no new line; `fundament flows` shows no new
rule, since the flows were there and the roles now carry them out:

- `ikev2_responder` makes the `ipsec` interface of the gateway rows a dummy link with the host's
  address in each pool and writes each pool as the ranges around it. A client that held that
  address gets another when it connects again. The host must have no interface of that name.
- `cloud_hub_firewall` admits port 53 to the resolver's clients, the pools through their tunnel,
  and DHCP and DNS from the guests of the host's Incus bridge.
- `split_dns` is a new role in the plan of every cloud VM that provides a Linux resolver or is
  handed one ([which resolver the hosts of a cloud part
  ask](../network.md#which-resolver-the-hosts-of-a-cloud-part-ask)). It stops where
  `/etc/resolv.conf` is not systemd-resolved's stub or another global `DNS=` is set: remove a
  resolver drop-in made by hand first.
- Settings made by hand to work around this go before the converge: an address or a link of that
  interface's name, input rules for port 53 or the bridge, `dns.nameservers` or `raw.dnsmasq` on the
  bridge.

Converge the resolver's host first, then the other cloud VMs. Then, on each cloud VM and in a guest
of the Incus host, `getent hosts <a private name of the site>` answers its address, and a connected
VPN client resolves the same name.

### A spoke appliance passes only what crosses it, and a masqueraded scanner follows the route

No new word in the model. A site with neither an appliance that dials a hub nor a scanner behind
a gateway host's masquerade changes nothing. Where it has one, review these in `fundament flows`:

- **An appliance that dials a hub**
  ([../model/policy.md](../model/policy.md#the-appliances-own-inbound-set)). Its rules from the
  tunnel segment toward what lies behind the hub or the internet go, with the source NAT rows
  they brought, and the hosts there stop admitting the appliance's tunnel address where only
  such a rule did. A finding about a host port that admits that address for such a flow goes
  too. A flow from the appliance's own address on the tunnel is now `in out`.
- **A scanner behind a masquerade**, whose gateway host's default route is on a segment an
  appliance gateways. It now reaches what lies behind an appliance's WireGuard peer or on a
  tunnel one dials: the `no path` findings for such hosts go, and the lock gains a pull per host,
  on the appliance and on the host. A guest there that was pulled through its parent is now
  pulled directly, so the parent's pull flow to it goes.

Converge a pulled host, and the hub that forwards to it, and play the appliance, before the next
pull is expected to succeed; then converge the scanner.

### Who left is locked

From the release where a leaver's account is locked whoever made it
([../linux.md#who-left-is-locked](../linux.md#who-left-is-locked)), a converge of a site without a
directory locks the account of everyone who left on every converged host that has it under that
login and that uid, and takes it out of the role's groups. Run `fundament converge --check`
first: it names each account it would lock, with host, login, uid and the groups it leaves, and
changes nothing. Where a lock did not hold or cannot be told, the real run ends for that host and
names the account as `not known to be locked`
([offboard-person.md#an-account-not-known-to-be-locked](offboard-person.md#an-account-not-known-to-be-locked)).

### A part's slot list holds only what the part reads

From the release where a part no longer derives the slots of the site's alerting receivers and
providers that nothing in the part reads, `fundament secret slots` lists fewer slots for a
part: the `site/alerting/*` and `site/provider/*` slots leave its list, except those a host of
the part reads. Nothing is to be filled in the part's store for them, and a value already
there stays unread. A part whose twin runs the alerting service keeps the receivers' slots.
Run `fundament secret slots --site SITE/PART` before and after to compare.

### A person is in no identity group the model does not give

From the release where a user of the model is in exactly the identity groups the model gives
it ([../linux.md#local_accounts](../linux.md#local_accounts)), a converge of a site without a
directory takes each person and account of the model out of every identity group the model does
not give them, on every converged host, a group the host had before the role and nobody else
holds included. A sudo grant that names such a group no longer applies to them. Groups that are
no identity group (another role's, such as docker or kvm) are not touched. Run
`fundament converge --check` first: it names each membership it would remove as
`HOST: user LOGIN is not in group GROUP by the model, the real run takes it out`, and changes
nothing. Where a membership is wanted, the person's `groups` in `persons.yml` gives it before
the real run.

### A site goes by name and base domain

From the release where what a site keeps on a controller goes by its name and base domain
([../adr/store-goes-by-name-and-base-domain.md](../adr/store-goes-by-name-and-base-domain.md)), a
site set up before is refused with exit 4 until the operator has moved it, once per site and
controller: the store, the converge's settings, the run state with its run lock and the carried
`known_hosts`. `secret` is refused for the store alone, every run, session and
`import-known-hosts` for all three. The site's files do not change. Below, `KEY` is
`<site>.<base domain>`, `SECRETS` is `~/.config/fundament/secrets` and `STATE` is
`~/.local/state/fundament`. With no run, `fundament ssh` or `fundament cp` of the site open on the
controller:

| Command | Expect |
|---|---|
| `fundament controller check` | exit 1 and the findings `converge settings: run state KEY: ...` and `store: store KEY: ...`, each with the old paths and then its commands, one per line; nothing is moved. `a run or a session is open` instead and no command: [below](#a-run-that-is-open) |
| the printed commands, in their order, the converge's before the store's | no output; after each, `fundament controller check` prints what is left |
| `fundament controller check` | `ok: converge settings:` with the state at `STATE/KEY` or where the settings say, `ok: store clone:` (a keychain store: `ok: store keychain:`), and under `host trust` the hosts this controller carried a key for as `carried` |
| `fundament secret check` | what it listed before the repin |

Which commands are printed depends on what the controller has. For the converge:

| The controller has | Printed |
|---|---|
| `STATE/<site>`, and no `state` in the converge's settings | `mv STATE/<site> STATE/KEY` |
| `STATE/secrets/<site>`, the place of the state before it left `secrets`, and no `STATE/<site>` and no `state` | `mv STATE/secrets/<site> STATE/KEY` |
| `SECRETS/converge/<site>.toml` | `mv SECRETS/converge/<site>.toml SECRETS/converge/KEY.toml`; a `state` it names stays at its path. An `output` it names below `STATE/<site>` is named in a line of its own: correct it by hand |

For the store; the last command is the same in every row: it appends `[site] repository` to
`SECRETS/KEY.toml`, making the file where there is none.

| The controller has | Printed before the last command |
|---|---|
| `SECRETS/<site>`, no settings file | `mv SECRETS/<site> SECRETS/KEY` |
| `SECRETS/<site>` and `SECRETS/<site>.toml`, which names no `checkout` | `mv SECRETS/<site> SECRETS/KEY`, `mv SECRETS/<site>.toml SECRETS/KEY.toml` |
| `SECRETS/<site>.toml`, which names a `checkout` | `mv SECRETS/<site>.toml SECRETS/KEY.toml`; the checkout stays at the path the file names, `SECRETS/<site>` or a name of its own |
| `SECRETS/<site>.key` beside one of these | also `mv SECRETS/<site>.key SECRETS/KEY.key`; an exported key under another name is the operator's to rename, the product reads it nowhere |
| a store that is at its place already, with no repository recorded (a keychain, a second controller's clone) | nothing |

A path under the bare name may be another site's: that of a site of the same name in another
repository, or a checkout the settings file of another site names. The refusal cannot tell. Such a
path is not moved from here: run the other site's commands first. Only where the other site is to
keep it, for the store run here the last command alone, and for the converge make an empty
directory `STATE/KEY` (mode 700) or an empty file `SECRETS/converge/KEY.toml` (mode 600): this
site's own, with no carried host key. The wrong `mv` is undone by the reverse `mv`, before any
run. A checkout of a site of another name is refused afterwards by its sentinel, one of the same
name is not, and another site's `known_hosts` is not either.

What else to know:

- Where `STATE/secrets/<site>/known_hosts` exists and the state that was moved holds no
  `known_hosts`: `fundament controller import-known-hosts STATE/secrets/<site>/known_hosts`,
  after the moves and before a run; otherwise a host trusted only there is trusted on first use
  again. What is left under `STATE/secrets/<site>` is read by nothing.
- A site with no store yet has none to move: `init-store` makes it under the new name and records
  the repository.
- A keychain store reads the service `fundament/<site>.<base domain>` from then on, and the items
  of the old service are neither read nor moved.
- What names an old path outside the product (a backup's or a dotfile sync's exclusion) is the
  operator's to adapt. A release before knows the bare name only: going back to it takes the
  reverse `mv` of every one, or its next run starts with no carried host key.

#### A run that is open

The state never moves under a run, so a run lock or a session's that is held, or an agent that
answers on the socket of a run or session of the old state, is refused first, with exit 4 and no
command. Wait for it or stop it. An agent whose runner was killed answers too, and holds the key
for at most `agent_key_lifetime`: the `pkill -f` the line prints stops it. A socket that cannot be
told from an open run's (a sandboxed shell, a file that is none) is refused as well: run the check
in the operator's own shell; where no run is open, remove the socket the line names.

### The user guide gives a profile an ssh config

From the release where the user guide carries `ssh/<profile>.conf`
([publish-user-guide.md](publish-user-guide.md#what-a-profile-page-says)), nothing is asked of the
site's files. A site that gave its people an ssh file of its own with the jumps tells them, with the
new guide, to remove it: one that sorts before `<site>.conf` in `~/.ssh/config.d/`, or stands above
the `Include`, keeps its jump for every host both name, since ssh takes the first value for a
keyword. What else such a file set (an agent, a login name, hosts outside the site) it keeps in a
file that comes after the new one, or in `<site>/doc/users/clients.md`. The guide carries none for
an administrator's profile (`access: all`): `fundament doc --ssh-config PROFILE FILE` writes it.

### A value is read only when its commit holds it encrypted

From the release where the store reads a value only from a blob that was encrypted in the commit
([../secret-store/providers.md#what-a-read-checks](../secret-store/providers.md#what-a-read-checks)),
a site has nothing to do. The first run may refuse with exit 4, naming a ref and a commit: somebody
planted a value there, or it was committed past the filter long ago
([failed-converge.md#a-value-that-is-not-encrypted-in-the-commit](failed-converge.md#a-value-that-is-not-encrypted-in-the-commit));
`fundament secret check` names them before a run does. A read runs `git-crypt`, so it is on
the `PATH` of whoever reads, and a store with a named key has its `key_name` in the settings, which
only a write asked for until then.

### A slot exists only where something reads it

From the release where `fundament check` lists a slot nothing reads
([../model/findings.md#finding-slot-unread](../model/findings.md#finding-slot-unread)), a site
sees two things.

- **New lines `slot REF (...): nothing on this site reads it`.** Read each: bind a role that
  reads the ref (a site role names it under `secrets` in its `meta/fundament.yml`), drop what
  derives the slot, or acknowledge the line with its reason
  ([read-findings.md](read-findings.md)). A `stop` slot that is required still stops a converge
  that has no value for it. The last line of `fundament_cli/check.py` returns the usage code if
  a refusal stands, else exit 1 if there is any new or any acknowledged finding, else 0: an
  acknowledged line still ends `fundament check` with exit 1.
- **Stored values under rows that are gone.** The product no longer derives an ACME provider's
  `site/provider/<name>/account`, an offsite backup provider's `admin-key` (and its `probe-key`
  where the box is not of kind `zfs-host`), a mail receiver's `site/alerting/<name>/smtp`, the
  `site/alerting/<name>/bot` or `token` of a receiver that is not the first of its kind, and an
  external issuer's `site/relying-party/<name>/client-secret`. A value stored under one is no
  longer asked for, and `fundament secret check` lists it as `orphan: no slot derives it`.
  Nothing breaks. An orphan is removed (`fundament secret rm REF`) only once its value lies
  elsewhere or is known to be unneeded; the store may hold the only copy of it.
- A stored value the site still uses by hand keeps its slot where the product derives one (an
  appliance's WireGuard interface key, an external issuer's portal secret): acknowledge the finding line
  with that use as the reason.

### The mountstats collector follows the NFS mounts

From the release where the node exporter of a scraped host that mounts NFS runs the mountstats
collector by its binding ([../observability.md](../observability.md)), a site that gave
`--collector.mountstats` itself deletes it from every
`fundament.observability.node_exporter.node_exporter_extra_args` it sets, on a class in
`catalogue/profiles.yml`, a hardware or cpu row, or a host; the `--no-` form too. The load refuses
the value by name until it is gone: node_exporter refuses a flag given twice and does not start.
An option left empty by the deletion goes as well. At the next converge of each such host its
exporter restarts with the collector, and of the metrics host the alert
`NfsClientMountstatsMissing` is per client: it names a client that is up and reports no working
collector for an hour, and no longer fires where every client is off or mounts nothing.

### A type that keeps users says how a leaver is ended

From the release with `fundament person status`
([offboard-person.md](offboard-person.md#what-a-person-still-holds)), a service type of the
site's own `catalogue/service-types.yml` that keeps users (a `sso`, `own_auth`, `persons` or
`directory` block) carries one more line, and the load refuses the type without it:

```
service type <type>: keeps users (sso, own_auth) and does not say how a leaver's access there is
ended; add the line `leaver: {do: <the step a hand does>}`, or `leaver: {by: login|mail, ask:
<task file>}` where a task file of the product asks it (account, ca, dashboards, ...)
```

Add under the type, with the words of the step a hand does at that application:

```yaml
  leaver: {do: "delete the user in the application's admin page"}
```

A site's own type has no task file to ask it, so its line is a `do`. Nothing changes at a
converge; `fundament person status` then names the type in a row `not asked` with that step.

### An offboarding ends the IdP's and the directory's holders

From the release with `fundament person offboard`
([offboard-person.md](offboard-person.md#the-command)), two things reach a site:

- A converge of the IdP's host compares the federation's filter on locked directory entries
  (`(!(nsAccountLock=TRUE))`) with the other plain keys of the federation and pushes it where the
  realm lacks it, as a realm not made by the import did. The engine may refuse the write: the
  converge then fails, and the row `fundament person status` shows for the IdP says whether the
  filter is live. Run `fundament converge --check` first: the IdP's host shows a changed task.
- On a directory site the offboarding takes a person out of every group of their own but the
  directory's `ipausers`, the recovery group first, and prints them before it does. A group a
  leaver was in only for a right they had is gone with them; a group that was kept for them by hand
  is not. Nothing runs by itself: only the operator's `fundament person offboard` does.

### `place` can stand where the seat manager did

A new type, `place` ([../workstation.md#place](../workstation.md#place)): nothing changes for a site that
keeps its `seat-manager`, whose roles stay. At the next converge of every seat, `dcv_server` writes new
seat helpers: the server claim helper now follows the seat's login mode, so on a seat without a realm
(`gdm_autologin`) a manager's claim sets gdm's automatic login and restarts gdm where that changed, where
it cleared it before. A seat of a realm is as it was. On a documentation portal with a gate, the next
converge writes the gate's unit, which now names the `oauth2-proxy` release, and restarts it once.

A site that modelled the seat manager and moves its seats to `place` changes this; the two never manage
one seat, since the helpers admit one account:

| Was | Becomes |
|---|---|
| a `seat-manager` service, `params: {account, entitled_group, trusted_segments, shared_account}` | a `place` service, `params: {release, binding, accounts, sessions, token_ttl}` ([../workstation.md#how-a-site-models-it](../workstation.md#how-a-site-models-it)). Who may reserve a seat is its `dcv_server_seat_group`, no longer one group for all; a shared account is a name in `accounts` |
| published with `auth: none`, the program's own sign-in | published with `auth: {oidc: {groups}}`: every seat group; the administrators are those of `place-admin` ([above](#an-administrator-of-a-service-holds-an-entitlement)) |
| the seat manager's OIDC client at the site's IdP (callback `/auth/callback`) | the gate's client (callback `/oauth2/callback`), at the site's IdP or an external issuer |
| the identity account with `auth: [keytab]`, its slot `account/<account>/keytab` | drop both; `place-dcv` is a command account the type declares: `fundament secret init account/place-dcv/ssh-key`, commit the public half |
| the directory's sudo rule for that account (`identity.yml` grants) | drop it: the type's grant is the rule, on the seats |
| `seat_manager_checkout`, `seat_manager_dashboard_url_template`, git, Node and npm on the controller | drop them; the release and the binding's wheel are named by `release` and `binding` |
| slot `service/<service>/secret-key` | `service/<service>/cookie-secret` and `oidc-client-secret`, under the new service's name |
| flows to the seat manager's endpoint and from its host to the seats' `sshd` and the metrics server | the endpoint's flow names the new service; the one to the seats is derived (a `command-account` flow of `place-dcv`); the one to the metrics server stays the site's. `fundament flows --site DIR` shows the change, `--apply` rewrites the lock |
| `ssh_server_allow_groups` of a seat naming the manager's group | name `place-dcv` |

Before the converge: `fundament check --site DIR`. The converge: `fundament converge --site DIR --check`,
then the real run over the seats, the `place` host and the proxy in one run. Reservations are not carried
over. What nothing here does that the seat manager's site may rely on: whatever calls its verify or
test-token endpoints finds none. A reservation that ends or is handed over ends the former holder's
desktop; `release` and `binding` have to be of a procession whose `place` reconciles.

### The remote console reads a Google sign-in's own groups

From the release where the remote console's role patches MeshCentral
([../enroll.md#administrators-under-google](../enroll.md#administrators-under-google)). No site file
changes. The next converge of the console's host installs the package `patch`, builds the tree anew,
patches it and restarts the service once.

| File or step | Change |
|---|---|
| a stated `meshcentral_version` with `meshcentral_lock_dir` | the patch has to apply to that release, else the run fails and the old tree stays |
| at Google, with `groups_api: google` | allow what the section above lists, put the administrators into the group as direct members, then run its hand check; until the group reads, an OIDC sign-in takes site administration from the account, as before |

### The remote console asks for no customer id

From the release where the `oidc-issuer` provider has no field `customer_id`. The remote console's
google preset reads the signing person's own groups and nothing of MeshCentral reads the customer id
then (read in the locked 1.3.2 source, not tried against Google). No other part of the product read it.

| File or step | Change |
|---|---|
| `site.yml`, the `oidc-issuer` provider | delete `customer_id`; load refuses it as an unknown key |
| the converge of the console's host | writes the OIDC strategy's `custom` without the id, restarts the service once |

### Every home is a dataset

From the release where each home is a dataset of the homes parent
([../adr/each-home-is-a-dataset-of-the-homes-parent.md](../adr/each-home-is-a-dataset-of-the-homes-parent.md)).
A site without a `homes` block and without a share mounted at `/home` changes nothing.

| File or step | Change |
|---|---|
| `storage.yml`, the share mounted at `/home` | names the homes parent as its `dataset`; the load refuses one that does not |
| `storage.yml`, the parent's `mounts`, where the share's server is a container | one row `{host: <server>, path: <export>}`, none for a server that is the pool's host |
| `storage.yml`, the share | `export` is that path; no `crossmnt: false`; the export root is `root:root 0755` where the share states no `owner` |
| `persons.yml`, a hosted-ldap site | a row for everyone who gets a home or a scratch directory ([../model/people.md#a-hosted-directory](../model/people.md#a-hosted-directory)); with the first one, what `people.yml` requires once a person exists (`retention_days`, `recovery_max_hours`) and `mail` where a delivery of the profile addresses by it |
| `storage.yml`, a row of one home `<parent>/<login>` | no `quota`: the person's `quotas.home` or the parent's `homes.quota`. A row that only mounts the home below the parent's mount can go |
| `parts/<part>.yml`, a part that serves the homes | the parent's mount into its server in the part's `storage`; each login of `homes` has a home in the site, and needs no row to be received |
| `fundament check` | every quota of a home is a size such as `50G` |
| `fundament converge --check` | per pool host the homes it creates and the refquotas it raises or keeps; per container the mounts and their numbers |
| the converge | existing homes are found by name and left as they lie; a refquota is only raised; a home root still owns is given to its account |

Homes a site already has as datasets below the parent need no row. Three things stop the run, each
by name: a dataset of a home that is not mounted below the parent's mountpoint (state its row with
`properties.mountpoint`, or move it by hand); a container that holds homes at mount numbers below
any left for the parent's new mount (stop it, `pct set <vmid> -delete mp<n>` as named, converge
again); and a home mount already at another number than a row pins. A parent mount added above homes
a running container holds hides them until its next start: plan that converge as an outage of the
file server and restart it. A mount at another path than `<mount path>/<login>` is named and left.
An existing home with no refquota gets none: set it by hand with the command the run prints.

### A workstation's uplink leaves NetworkManager

From the release where the uplink of a host whose netplan the product writes is systemd-networkd's
([../network.md#interfaces](../network.md#interfaces)). No site file changes. The next converge of
each such host installs `systemd-resolved`, rewrites the netplan and applies it, the SSH session
surviving as at any netplan change. Run `fundament converge --check` first. Take one workstation with
its console at hand first and run
[the hand check](../network.md#hand-check-the-uplink-of-a-workstation) on it.

| What | Change |
|---|---|
| the network menu, programs that ask NetworkManager | the uplink is unmanaged: no wired connection to show, and with no other connection NetworkManager reports the machine disconnected |
| a VPN that is a NetworkManager plugin (OpenVPN, IPsec) | does not start over the uplink alone; over another port with a default route, its server gets the lookups of its search domains unless its connection asks for all |
| WireGuard, dummy and loopback connections of NetworkManager | do not come up, for anyone, saved ones included; `wg-quick` run by root is untouched |
| name servers of another port | asked for that port's search domains only |
| a mesh client's or VPN's resolver set to take every lookup | shares them with the uplink's server |
| `network-admin` | no longer the uplink, the host name or NetworkManager's global DNS; what it still reaches: [../network.md#what-network-admin-reaches](../network.md#what-network-admin-reaches) |
| a user without `network-admin` | asks an administrator's password for a connection of their own, joining a Wi-Fi, connecting or disconnecting a device, and switching networking off; `root` and holders are not asked |
| a saved netplan connection with a VLAN, a veth peer or a port list on the uplink | goes |
| the resolver | `systemd-resolved`; on Debian `/etc/resolv.conf` becomes its link |
| autoconfigured IPv6 address, DHCPv6 identity | may differ from before |
| a boot with the uplink's cable out | waits for networkd's wait-online |

### Nothing tagged or foreign leaves a workstation's uplink

From the release where `network_interfaces` loads an nftables filter on the egress of the ports a
workstation's uplink leaves by ([../network.md#interfaces](../network.md#interfaces)), and
`workstation_network` asks an administrator for `settings.modify.system` of everyone without
`network-admin`. No site file changes, with one exception: the uplink port needs a `mac` (the load
refuses a port that leases without one already; a static address on a flagged uplink did not need
one). Run `fundament converge --check` first. The hand check
([../network.md#hand-check-the-uplink-of-a-workstation](../network.md#hand-check-the-uplink-of-a-workstation),
steps 9 to 11) on one workstation with its console at hand covers what no test here could.

| What | Change |
|---|---|
| the next converge of each workstation | installs `nftables`, writes `/etc/fundament/uplink-egress.nft` and `fundament-uplink-egress.service`, and loads the filter before the netplan is applied |
| a frame leaving the uplink with a VLAN tag, or with a source MAC but the uplink's | dropped. LACP and LLDP of a bond's member pass |
| a VLAN or macvlan on top of the uplink, made through NetworkManager | can still be created, sends nothing |
| a VLAN or macvlan on a lab port | as before |
| a workstation whose kernel is older than 5.16 | the converge says so and loads nothing; Ubuntu 22.04 on its first kernel is one |
| a workstation whose model `mac` for the uplink differs from the port's | the converge refuses before the filter loads; correct the model |
| a port a pinned rename has not named yet | the filter loads at the boot that renames it |
| a member of `sudo` or `netdev` without `network-admin` | asks for an administrator's password to add or change a system connection (was: no password at the seat) |

### smartd stays on where no SMART warning reaches a receiver

From the release where `smart_exporter` switches smartd off only on a host a metrics server
scrapes, and only where the `smart` pack's alerts reach a receiver
([../observability.md#smart-warnings](../observability.md#smart-warnings)). No site file
changes. The pack gains alerts for the drive's overall health, pending and offline-uncorrectable
sectors, the error log, the NVMe critical warning, NVMe media errors and wear. The next converge
of each host of kind `machine` does one of two things:

| The host | The converge | Then |
|---|---|---|
| a `prometheus` provider of the site is not parked, the host provides `node-exporter`, the site has an `alerting` provider that is not parked, and observability.yml gives a chat receiver with a stream, or a digest receiver with a person who has a mail address, and the site states an `smtp-relay` provider | stops and disables smartd, as before | the `smart` pack is the warning, and sends it to that receiver |
| any other | enables and starts smartd, also where an earlier converge switched it off; says `Say that smartd stays` | smartd's mail is the warning |

What a site sees: a site with a metrics server, an alerting service and a receiver keeps smartd
off and gets the new alerts. A site with a metrics server but no alerting service or no
receiver, which had smartd off and nothing in its place for these warnings, gets smartd back.
A site without a metrics server is as before.

| What | Change |
|---|---|
| `fundament doc` | the page of each such host has a `SMART warnings` row, which says whether no metrics server reads the host or the alerts reach no receiver |
| the metrics server | `smartmon_error_log_count` is new in the exporter's file; the alerts `SmartHealthFailed`, `SmartPendingSectors`, `SmartOfflineUncorrectable`, `SmartErrorLogGrowing`, `SmartNvmeCriticalWarning`, `SmartNvmeMediaErrors` and `SmartNvmeWearHigh` are new, the last with the pack parameter `smart_nvme_percentage_used_warn` (default 90) |
| each such host, `command -v mail` | no `/usr/bin/mail` means smartd's warning stays in the journal; install `bsd-mailx` or `mailutils` and route root's mail, or accept that |
| `fundament converge --check` | smartd's units listed as changed on a host an earlier converge switched off |
| a host where smartd finds no disk to monitor | the converge fails at `Keep smartd on` on that host |

### An Incus container takes an image row of its own kind

From the release where an image row says which container manager boots it
([../model/virt.md](../model/virt.md)). A site with a container on a host of class `incus-host`
changes this; a site with Proxmox containers only changes nothing, and no existing guest is created
anew or changed, the image being read when a guest is made.

| File or step | Change |
|---|---|
| `virt.yml` | one row per `os` the site's Incus containers run, of kind `incus-image`, `source` an Incus image reference: `ubuntu-incus: {kind: incus-image, os: ubuntu-24.04-server, arch: amd64, source: "images:ubuntu/24.04", cloud_init: none}` |
| an Incus row that is a `template` today | its kind becomes `incus-image`; a `placement.image` or an OS key of its own that told it apart from the Proxmox row may go |
| `fundament check` | no `container <name>: ... no image of virt.yml has that os and kind incus-image` line. A parent that lists both container roles, or a container of a site's own OS family that states no `like`, is refused too |

The reference of an existing Incus container is not read back: which image it was made from is
not known to the product, so the row names the one the site means for a new container.

### A seat on Ubuntu 26.04 runs GNOME Flashback on LightDM

Proposed, built for the hand test ([../adr/ubuntu-26-04-seats-run-gnome-flashback-on-xorg.md](../adr/ubuntu-26-04-seats-run-gnome-flashback-on-xorg.md)),
not accepted until it has run on a workstation. A seat of Ubuntu 24.04 renders what it rendered: the same
`custom.conf`, `dcv.conf`, drop-ins and `fix_dcv.sh`, byte for byte. Two things change for it all the same:

| What | Change |
|---|---|
| `/etc/fundament/seat.conf` of a seat without a realm | `FUNDAMENT_LOGIN_MODE=autologin`, was `gdm_autologin`; any script of the site that reads the file reads the new word. The model's value is bound: no site file changes |
| the seat helpers | the next converge writes helpers that name the display manager from `seat.conf`; with none named they act on `gdm3`, as before |

A site that puts a seat on 26.04 changes this, and nothing of it before the seat is reinstalled:

| File or step | Change |
|---|---|
| `hosts/<seat>.yml` | `os: ubuntu-26.04-server`, the OS row the catalogue has |
| `dcv_server_package_url`, `_sha256` | none: the role takes the vendor's 2026.0 `ubuntu2604` bundle with its published checksum. A site that holds a local copy names it and its checksum for 26.04 apart from 24.04 |
| `services.yml`, a `place` service's `sessions` | `ubuntu-xorg` does not exist on 26.04: `gnome-flashback-metacity` for the seats of 26.04. A service whose seats are of both releases is two services, or names a session both have |
| a site's own roles that read `/etc/gdm3/custom.conf` or restart `gdm3` | the seat's display manager is `lightdm`: `/etc/lightdm/lightdm.conf` and `lightdm.service` |
| `fundament converge --check` | on the seat's first converge: LightDM installed and enabled, GDM stopped and disabled, `lightdm.conf` and the drop-ins written, DCV's 26.04 bundle installed, LightDM restarted once |

The first converge of a 26.04 seat ends the greeter session once: GDM is stopped before LightDM starts.
The seat's NVIDIA driver is the pinned one unless the hand test moves it
([../workstation.md#nvidia_desktop](../workstation.md#nvidia_desktop)); `desktop_kiosk`, `kde_desktop` and
`cloud_node_image` are not changed for 26.04 yet and keep their GDM and GNOME Shell settings.

### The online signer's programs are pinned

From the release where `step_ca` installs `step-ca` 0.30.2-1 and `step-cli` 0.31.0-1 and no longer
the repository's current release ([../identity.md#the-online-signer-step_ca](../identity.md#the-online-signer-step_ca)).
No site file changes. A host of the `ca` service that holds exactly these versions sees no change at
its next converge. A host that holds an older one is moved to them by the converge, and the signer
restarts once; its keys, certificates and `/var/lib/step-ca` stay. A host that holds a newer one
(the repository moved on before the release did) fails the install: state
`step_ca_version` or `step_ca_cli_version` as the newer version in a class or the host's `params`, or
downgrade by hand first (`apt-get install step-ca=0.30.2-1`), after a copy of `/var/lib/step-ca`.

### A host that is not installed yet stays in the model

From the release with `planned: true` in a host file ([../model/inventory.md#planned-hosts](../model/inventory.md#planned-hosts)).
A site that goes live in steps writes it on each host of a later step instead of parking it, and
removes it at the installation. A site that has nothing to install in steps writes nothing, and
the pin moves with no change here. What moves with the release at every site:

| File or step | Change |
|---|---|
| `hosts/<host>.yml`, `planned: true` | for each host the site does not install yet; the host keeps its services, flows and derived sets, and no run reaches it. A host that was `parked` only to stay out of a run is planned instead; the services its class provides and the flows from it then load as they do for any host. Remove the word to install |
| `fundament secret slots` | a limited converge no longer asks for every site-wide slot: it asks for the slots its hosts read and the automation key; a converge of every installed host still asks for all, less those only planned hosts read |
| `fundament check` | a line per kind for what an installed host would wait on from planned hosts. Leave it open: nothing is acknowledged for a step that is not done yet, and `check` stays red until the hosts are installed, as meant ([../model/findings.md#acknowledged-findings](../model/findings.md#acknowledged-findings)) |
| `fundament converge` | with no `--limit` and no `--no-hubs`: exactly the installed hosts |

### A tunnel is rendered from the model and its key slots

From the release where `fundament.network.wireguard` renders every wireguard interface of a managed host
([../network.md#tunnels](../network.md#tunnels)). It replaces `wireguard_spoke`: the operator's whole
wg-quick file in `host/<host>/wireguard-config` is gone, and so is the class `wireguard-spoke`. A site
with a wireguard interface on a managed host changes this; the appliance's own WireGuard stays the
operator's edit in the GUI.

| File or step | Change |
|---|---|
| `hosts/<host>.yml`, `classes` | drop `wireguard-spoke`; a tunnel needs no class (`wireguard-fallback` stays and no longer implies it). The load refuses the unknown class until it is gone |
| `hosts/<host>.yml`, a wireguard interface | a `peers` row for every peer it dials (`host`, `allowed`, `endpoint: {segment}` or, for a cloud VM peer, `endpoint: {name}`, `keepalive`) or a `listen_port`; an interface with neither is refused. A node tunnel's two rows (the estate's anchor and management host) take their peers from the estate |
| `fundament secret init host/<host>/wireguard-<interface>` | for each interface without a slot value; commit `public/host/<host>/wireguard-<interface>.pub`, of the appliance's interface too: a peer lists it by that key |
| a tunnel that runs today | `fundament secret put host/<host>/wireguard-<interface> --from-file <its private key>` instead of `init`, so the key and every peer's entry stay; the public half it writes is the one to commit |
| `host/<host>/wireguard-config` | no longer derived; `fundament secret rm` it once the converge has run |
| `fundament check` | no `slot host/<host>/wireguard-<interface> ... nothing on this site reads it` line for a managed host; the appliance's slot stays until its converge renders it. A missing public half is a refusal naming the file |
| `fundament converge --check` | `/etc/wireguard/<interface>.conf` changed on a host whose file was the operator's, and the tunnel restarted once. The file's `AllowedIPs` are what the model states: compare them with the old file's before the first run, a host reached only through the tunnel loses its run on a wrong one |

The AllowedIPs of a peer are its own tunnel address and the prefixes its `allowed` names, nothing else;
the old file's other entries are stated in `allowed` or they go. No `DNS=` line is written: a host keeps
the resolver its network gives it. `booking_tunnel_public_key` is still the site's value.

### A revocation list the daemon would ignore is refused

From the release where the converge of a gateway that takes the online signer's revocation list
(the appliance's area `trust`, a Linux responder) checks the list before it places it
([../network.md#the-ikev2-responder-of-a-linux-host](../network.md#the-ikev2-responder-of-a-linux-host)).
A site asks nothing of its files: the signer's certificate, `public/site/ca/intermediate.pub`, is
already committed where the signer's list is placed. A converge that fetches a list with no
authority key identifier, one the signer did not sign, or one that lapsed now ends with the reason
and places nothing, and so does `fundament ca revoke` for that gateway; before, the list was placed
and the daemon ignored it. Nothing in the files changes for a list that is good.

### A Linux IKEv2 responder runs only with a current revocation list

From the release where `fundament.network.ikev2_responder` keeps strongSwan down without a current
list of the online signer
([../network.md#the-revocation-list-of-a-linux-responder](../network.md#the-revocation-list-of-a-linux-responder)).
It concerns a site whose `ikev2` service a Linux host provides.

| File or step | Change |
|---|---|
| the model files | nothing |
| a value `ikev2_responder_revocation` at any level | drop it: the option is gone, and the connections say `ifuri` |
| a value `ikev2_responder_packages` | add `openssl` |
| `fundament converge --limit <gateway>` | a first converge passes before the signer serves a list and says that the responder admits nobody; the order is [first-install.md#a-gateway-on-a-linux-host](first-install.md#a-gateway-on-a-linux-host) |
| a gateway converged before | converge it before the next `fundament ca revoke`, which needs the new program on it; a converge or the timer stops a responder whose list is not current |
| the site's pages for its operator | a signer that is away longer than the list lives (`crl_hours`) now ends the VPN, where before every certificate got in again |

### A person's Mac backup is delivered by the site

From the release where an off-site provider of kind `zfs-host` may state `person_backups` and a
person's row `mac_backup` ([../model/storage.md#a-persons-mac-backup](../model/storage.md#a-persons-mac-backup)).
A site that backs up no Mac sees no change. A site that does:

| File or step | Change |
|---|---|
| `site.yml`, the provider | `person_backups`: `account` and `path` as functions of the login, `host_key` (the provider's key line, which the site records already as `known_hosts` of its repositories), the two freshness limits, and `quota` where one value serves every person |
| `persons.yml`, the person | `mac_backup: {}`, then `{key: "<line>"}` once the Mac's setup has shown the bound key |
| the pinned `pledge` | a release that reads the bundle's `backup` member; an older one refuses the whole bundle at setup, naming the unknown member. The invite says so each time it writes one |
| open invitations | made again: the invitation's record now says whether the bundle had `backup`, and `enrol` refuses a record made before |
| `fundament check` | one `finding:` line per person whose `mac_backup` has no `key` yet |
| the provider, by hand | the account per person: [add-person.md#the-account-at-the-provider](add-person.md#the-account-at-the-provider) |

### A controller reaches a gateway at its public side while its responder is down

From the release where the runner chooses the way to a cloud VM
([../converge/index.md#the-way-to-a-cloud-vm](../converge/index.md#the-way-to-a-cloud-vm)). It
concerns a site with a `cloud_vm`.

| File or step | Change |
|---|---|
| the model files | nothing where the gateway has a public name already; a cloud VM without one is reached off its tunnel only with `--at` |
| the gateway's `names` | one with `public: true`, the one the controller dials: the first such name of the host |
| `policy.lock` | where the `controller` is a pool a gateway ends, one implicit `jump-<gateway>-<host>` flow per host that lists it as a WireGuard peer: `fundament flows`, read the new lines, `fundament flows --apply`, commit |
| those peers, once | `fundament converge --limit <host>` while the tunnel or its public side still answers: their firewalls then admit the gateway's tunnel address to ssh. Not before that run is there a way through the gateway to them |
| the site's pages for its operator | the order of the first run and of a responder that is down ([first-install.md#a-site-that-starts-in-the-cloud](first-install.md#a-site-that-starts-in-the-cloud)); any word of `bootstrap: provider-address` and of a step the operator did by hand to reach these hosts goes |
| a program that read `fundament_bootstrap` from the inventory | read `fundament_public` and `fundament_behind` |

### A backup entry can be preserve's

From the release where a backup entry takes `engine: preserve`
([../storage.md#preserve](../storage.md#preserve)). A site that writes the word nowhere changes
nothing: its entries stay on `fundament-backup` and restic, with the same units and series. A site
that writes it:

| File or step | Change |
|---|---|
| `backups.yml`, a `zfs`, `service` or `tree` entry | `engine: preserve`; every entry of one repository, or none. For a repository restic wrote the word is the one-step switch of its writer ([0.9.0](#engine-preserve-takes-a-zfs-source-and-every-retention-rule), [../storage.md#a-repository-restic-wrote](../storage.md#a-repository-restic-wrote)) |
| `backups.yml` `preserve_release` | procession's x86_64 Linux archive, `url` (the release's asset, if the controller can fetch it without credentials) or `path` (downloaded onto the controller), and its line of the release's `SHA256SUMS`; a release whose `preserve` has its engine ([../storage.md#preserve](../storage.md#preserve)) and, for a `zfs` entry, reads the output of a real `zfs` (a release of procession that contains `f21ffbc9`, no tag yet, shown on a real ZFS to read the newest of 40 snapshots; not `8569ce705457`, see [../storage.md#a-zfs-source](../storage.md#a-zfs-source)). Without it the host does not converge |
| the host | glibc 2.41 or later (the archive is built on Debian 13), x86_64: the converge proves `preserve --version` and refuses an older one |
| `backups.yml`, that entry's `prune.keep` | no count of 0, `within` in restic's duration form: refused otherwise |
| `backups.yml`, a service entry with `verify` | `list_command` stated |
| the converge of such a host | it makes the entry's repository where there is none, a tree's too, so no `restic init` by hand; a fresh service restores or bootstraps there ([../storage.md#preserve](../storage.md#preserve)). A provider that cannot be reached fails it on a host new to the repository (a service without its guard file, a tree that never backed up) |
| an entry that already ran under `fundament-backup` on the host | nothing by hand: the converge moves the kit's ledger away with the kit's units |
| a `.backup_excludes` in a source's root | preserve reads it, in its own form ([../storage.md#a-backup_excludes-file](../storage.md#a-backup_excludes-file)) |
| the site's pages for its operator | `preserve snapshots` and `preserve restore` for these entries, no `mount`; a host whose entries are all preserve's has no `fundament-backup`, and one without a restic entry of the kit has no `restic` |

### A Mac's backup asks for a look at the pinned pledge

From the release where `fundament check` names the pinned `pledge` release for a Mac's backup
([../model/findings.md#finding-mac-backup-release](../model/findings.md#finding-mac-backup-release)).
A site without `mac_backup` on an enabled person sees no change. A site with one:

| File or step | Change |
|---|---|
| `fundament check` | one `finding:` line that names `client_release`'s tag |
| the pinned `pledge` | check that it is built from the approval tools' commit `352ee842` or later, as the finding's page says; where it is not, pin one that is before the next `person invite` |
| `acknowledged.yml` | once checked, the line with the release's commit as its reason; every new pin of `pledge` asks again |

### The issuer serves around what is not there, and a push arrives as the hub's address

From the release where the ACME issuer leaves out planned and parked consumers
([../edge.md#acme_issuer-acme_run_timer-acme_cert](../edge.md#acme_issuer-acme_run_timer-acme_cert)),
a run is asked for no `stop` value its hosts do not read
([../model/secrets.md#the-slots-of-a-run](../model/secrets.md#the-slots-of-a-run)) and the model
follows a masqueraded source into a WireGuard tunnel ([../model/policy.md#nat](../model/policy.md#nat)).
The model files need no change to load. What moves:

| File or step | Change |
|---|---|
| `fundament flows` | where a gateway host masquerades a segment and reaches a destination through a WireGuard peer, or is an Incus host with a default route, the destination admits the gateway's address on that interface instead of the guest's own; a destination with a further address the route does not cover keeps both |
| `policy.yml`, a site whose issuer sits behind a hub the appliance dials | the appliance derives no pass from behind the peer, so a push to a consumer behind the appliance needs a declared flow, `{from: {host: <issuer>}, to: {service: <sshd>, hosts: [<consumers>]}, action: allow}`; it renders from the hub's tunnel address, which every guest of that hub and the hub itself share |
| `acknowledged.yml` | an unread `stop` slot no host holds now says `no run asks for a value`: an entry with the old words matches nothing and is rewritten from `fundament check` |
| `fundament secret slots`, the store | nothing to remove: a slot no run asks for stays importable |
| `fundament converge --limit <issuer>` | run it after the pin: it leaves out planned and parked consumers by name and installs the timer; once a consumer is installed and loses the word, run it again |

### A hand script may run under any locale

From this release on a hand script may run the product's commands (`make install`,
`fundament converge`, `fundament play`) under any locale, `LC_ALL=C` included.

### The appliance translates only what the far side cannot route back

No new word in the model, and no file changes to load. Two corrections
([../model/policy.md#nat](../model/policy.md#nat),
[../model/operations.md#vulnerabilities](../model/operations.md#vulnerabilities)):

- A host behind a WireGuard peer of the appliance (a guest on a hub's bridge) no longer counts
  as a spoke of its own. What the peer's entry for the appliance routes back, and the
  appliance's own address on the tunnel, reach it untranslated: `fundament flows` shows fewer
  sources on `snat` lines, and hosts that stop admitting the appliance's tunnel address.
- The vulnerability scanner reaches one address behind an appliance's peer (`{host, segment}`):
  the `no path` finding for that host goes and the lock gains its pull.

A site with no `snat` line that changes has nothing to do for the first. Where one changes and
the appliance is installed, keep this order, since a translated source is refused by a host that
no longer admits the tunnel address:

| Step | Expect |
|---|---|
| on each peer behind which a changed destination lies: `ip route get <an address of a source that left a snat line>` | the route names the tunnel interface; where it does not, converge that peer first |
| `fundament play --site <site dir> network.opnsense_converge -e fundament_firewall=<fw> --check` | for each row no longer derived either a `takeover outbound` line (another row keeps its interface and source) or a `foreign, left alone: outbound` line (none does). The lines name interface and source, not the destination |
| the same without `--check`, with `-e opnsense_converge_takeover=true` where there are `takeover` lines, after reading that each is meant | the `takeover` rows are deleted |
| in the appliance's GUI, Firewall, NAT, Source NAT: delete each row of a `foreign, left alone: outbound` line that is the product's former row | a hand-made row of the site's own stays |
| converge the hosts the lock names, and the peer that forwards to them | their rules and `from=` lines lose the tunnel address |

Until the last step the hosts admit both, so the earlier steps close nothing.

### The fallback door stands before a firewall shuts public SSH

From the release where `fundament.network.wg_fallback_ssh` runs in phase `access`, before
`cloud_hub_firewall` and `ufw_base`, and takes its first tick in the converge
([first-install.md#a-converge-that-fails](first-install.md#a-converge-that-fails)). It concerns a
site with a Linux IKEv2 responder or the class `wireguard-fallback`. A site that has not made its
gateway yet changes nothing: its first converge is the new one.

| File or step | Change |
|---|---|
| the model files | nothing |
| a site profile row for `wg_fallback_ssh` | the load refuses it in `access` or later; the product's rows place the role, so drop the row |
| the next converge of a host with the door | installs the backend's package where it is missing and fails at the door where a way in is lost and the firewall takes no rule |
| the site's pages for its operator | a failed run is run again; what ends at the provider's console is [first-install.md#where-only-the-providers-console-helps](first-install.md#where-only-the-providers-console-helps), and any word that a first converge which stops part way leaves no way in goes |
| a cloud VM behind the gateway | nothing happens by itself; whether it gets [a door of its own](first-install.md#a-spokes-own-door) is the site's choice |

### The rotation pools' scrub alert reads the series' label

From the release where the `zfs-backup` rule pack tells a rotation pool by the `target` label of
its scrub series ([../observability.md#agreed-with-fundamentstorage](../observability.md#agreed-with-fundamentstorage)).
The dashboards drop their threshold colours in the same release; the alerts keep the thresholds.

| File or step | Change |
|---|---|
| `observability.yml`, `packs.zfs-backup.params` | delete `zfs_scrub_exclude_pool_regex`: the param is gone and the load refuses it as unknown |
| a pool that regex matched and no pool class holds | `ZfsScrubOverdue` watches it now, while it is imported |
| the converge | the backup host, then the metrics server and the dashboards' host |
| once per entry on a pool class that states a `check`, after the converge | with a drive of the class attached, as root on the backup host: `systemctl start --no-block backup-<entry>-check.service` (a scrub, which takes hours), or wait for its next scheduled run. Until one has run, series written before lack the label: `ZfsUsbScrubOverdue` sees none of that class's pools |

### A backup's prune, check and restore test raise an alert when they stop

From the release where the `backup` rule pack watches each entry's scheduled `prune`, `check` and
`verify` ([../observability.md#agreed-with-fundamentstorage](../observability.md#agreed-with-fundamentstorage)).
No file changes.

| File or step | Change |
|---|---|
| the converge | the metrics server |
| `BackupJobMetricsMissing`, from an hour after it | such a unit has never run on its host: a new entry, or a monthly or quarterly schedule not yet reached. As root on that host `systemctl start --no-block backup-<entry>-<verb>.service` (it does the job's real work: a `prune` deletes what `keep` no longer holds, a `check` reads from the target for hours), or leave it firing until the schedule |
| `BackupJobStale`, from an hour after it | the last run is older than the block's `stale_after`: the timer or the unit is what to look at (`systemctl list-timers 'backup-*'`) |

### A Mac's backup key comes in the enrolment request

From the release where `fundament person enrol` writes `mac_backup.key`
([../model/approvals.md#a-macs-backup-key](../model/approvals.md#a-macs-backup-key)). The model
files need no change; a `key` entered before stays. A site without `mac_backup` on an enabled
person sees no change. A site with one:

| File or step | Change |
|---|---|
| `fundament check` | the two `finding:` lines of a Mac's backup read anew: acknowledged entries of the old text are stale |
| the pinned `pledge` | one that sends `backup_key`: built from the approval tools' commit `352ee842` or later, as [the finding's page](../model/findings.md#finding-mac-backup-release) says how to tell |
| until the pinned `pledge` sends it | enrol nobody whose row has `mac_backup`; the rows stay, and each person sets up once, with the release that sends it. `fundament person enrol` refuses a request without the member, the four keys with it: `the request has no backup_key, and the bundle it answers has a backup member` |
| a person with `mac_backup` and no `key` who was enrolled before | once that release is pinned and installed: `person invite` them again, their setup, `person enrol` |
| a key line a person sends by hand | not entered any more |
| a `mac_backup.key` that is also an approval key | refused at load |

### A backup job that keeps failing stays alerted; no rules where no unit is

From the release where the `backup` rule pack has `BackupJobNoRecentSuccess`
([../observability.md#agreed-with-fundamentstorage](../observability.md#agreed-with-fundamentstorage)).
No file has to change; a site with a pool class reads the last two rows.

| File or step | Change |
|---|---|
| the converge | the metrics server |
| `BackupJobNoRecentSuccess`, from an hour after it | a `prune`, `check` or `verify` failed on its last run and none succeeded within its `stale_after`, however long ago systemd forgot it: `journalctl -u backup-<entry>-<verb>.service` on the backup host says why. It clears with a successful run of the unit (`systemctl start --no-block backup-<entry>-<verb>.service`, which does the job's real work), not with the program run by hand |
| `BackupPairStale`, `BackupPairNeverSucceeded`, `BackupPairMetricsMissing` of an entry on a host with `backup_writer: false`, or waiting for planned hosts | these resolve and do not return: that host installs no run unit, so nothing there is watched |
| a pool class (rotation drives): a scheduled `check` or `verify` with no drive of the class attached | the run fails. `SystemdServiceFailed` says so, a `check` also announces itself as failed (`BackupCheckCompleted`), and `BackupJobNoRecentSuccess` joins once the last success is older than the block's `stale_after` (where none ever succeeded: an hour after the first failed run). It stays until a run succeeds with a drive attached: the next scheduled one, or the unit started by hand |
| `backups.yml`, the `stale_after` of such a `check` or `verify` | cover the longest gap between two successful runs that the drives' rotation allows: more than n + 1 schedule periods, n the scheduled runs in a row that may find no drive, plus a day or two for how long a run takes. A monthly `check` that may miss one date: `65d`; a weekly `verify` that may miss one: `16d`. `BackupJobStale` reads the same value, so a timer that stopped is reported that much later. Then converge the metrics server |

### The controller check takes Homebrew's prefix as the accepted limit

From the release where `fundament controller check` has `limit:` lines
([../adr/controller-keeps-its-tools-under-homebrews-prefix.md](../adr/controller-keeps-its-tools-under-homebrews-prefix.md)).
No model file changes.

| File or step | Change |
|---|---|
| `fundament controller check` on a Mac whose tools are Homebrew's | what only administrator accounts can change under `/opt/homebrew` reads `limit:` where it read `finding:`, and a last line says what that means; the exit is 1 only for other findings |
| a line of the site's own pages or `decisions.md` that has the check end 1 for those programs, or plans tools of the controller account's own | say instead that the tools stay under `/opt/homebrew` and that a session of the operator's account that changes it reaches the store |
| the controller account | nothing to set up |

### A Linux IKEv2 responder starts first at a converge

From the release with `fundament person vpn-cert`
([first-install.md#a-site-that-starts-in-the-cloud](first-install.md#a-site-that-starts-in-the-cloud)).
No model file changes.

| File or step | Change |
|---|---|
| a gateway whose responder runs or has run (it holds a list of the signer) | nothing |
| a gateway of a site with a `ca` service that holds no list yet, from its next converge | `strongswan` stays disabled; the timer places the signer's list and starts nothing, and so does a start of the timer or its service by hand. The next `fundament converge --limit <gateway> --no-hubs` that finds a current list starts the responder |
| a script or page of the site that stops `fundament-ikev2-crl.timer` before the signer's first converge | remove the stop and the later start; the step that opens the VPN is that converge of the gateway |
| a script of the site that runs `network.vpn_sign` and reads the chain from `report.json` | `fundament person vpn-cert` |
| `fundament doc`, the handbook's playbooks | `network.vpn_client_cert` is listed where a segment takes certificates and the site has no `ca` service, and nowhere else |

### A directory site's new responder without a `ca` service waits for the realm CA

From the release whose `ikev2_responder` takes `ikev2_responder_hold`
([first-install.md#a-directory-server-and-no-ca-service](first-install.md#a-directory-server-and-no-ca-service)).
No model file changes.

| File or step | Change |
|---|---|
| a gateway converged before | nothing: its responder is not held back |
| a new gateway of a site with a directory server and no `ca` service, while `public/realm-ca.pem` is not committed | `strongswan` stays down and public SSH open; the next converge after the commit starts it |
| `fundament doc`, the handbook's playbooks | `network.vpn_groups` is listed where a directory or a hosted directory can answer, no longer on a local site |

### The installed tool runs the versions the tests ran

No new word in the model, and no file changes to load. `make install` takes the tool's public
Python packages at the versions of the commit's `uv.lock`, no longer the newest of the package
index, so a controller that holds newer ones goes back to the locked ones. An install from a
copied `dist/` passes `dist/constraints.txt`
([install-release.md](install-release.md#build-and-install)).

## Who does what

- **Agent:** adapts the files to what the check and the lock show, runs the commands above, commits;
  the operator's list: the release to install, new `stop` slots, the converge.
- **Operator:** installs the release from its published wheels
  ([install-release.md](install-release.md#install-the-published-release): `release`,
  `release_sha256` and `release_source` of `site.yml`), imports, then
  `fundament converge --check` and the real run.

What the product does not give: a generated changelog or a list of what changed between two
releases. The notes under [What a repin brings](#what-a-repin-brings), by release, are the
changelog a site reads; the lock and the findings are the only machine view of a repin.

## Concept page

[../converge/index.md#the-release-pin](../converge/index.md#the-release-pin);
the lock: [../model/policy.md#policylock](../model/policy.md#policylock).
