# fundament.linux

*Explanation.*

The host-side roles of a Linux host, their modules, and the kit and programs
they run on. Rows, phases, predicates, bindings and `after` reasons live in
`python/model/src/fundament_model/catalogue/profiles.yml` and nowhere else; the
mechanism of rows is [model/roles.md](model/roles.md). Options of each role:
`meta/argument_specs.yml`, `ansible-doc -t role`; bound options:
`meta/fundament.yml`; product constants: `vars/main.yml`, which outrank host
variables, so no site value replaces them.

| Role | Profile, row | Page section |
|---|---|---|
| `base` | `base`, every managed host, first | [base](#base) |
| `host_kit` | `base`, every managed host | [host_kit](#host_kit) |
| `boot` | `base`, predicate `own_kernel`, `os` | [boot](#boot) |
| `sshd` | `base`, every managed host, `access`, first | [sshd](#sshd) |
| `ssh_host_key` | `base`, predicate `host_key_half`, `os`, `access`, after `sshd` | [ssh_host_key](#ssh_host_key) |
| `admin_keys` | `base`, phase `access` | [admin_keys](#admin_keys) |
| `local_accounts` | `base`, predicate `local_accounts`, `identity` | [local_accounts](#local_accounts) |
| `ldap_client` | `base`, predicate `ldap_client`, `identity` | [ldap_client](#ldap_client) |
| `group_limits` | `base`, predicate `group_limits`, `os`, apt family | [group_limits](#group_limits) |
| `udev_rules` | `base`, `os` | [inputs](#the-ported-host-roles) |
| `ssh_server` | `base`, predicate `sshd_policy`, `harden`, after `admin_keys` | [inputs](#the-ported-host-roles) |
| `ufw_base` | `base`, predicate `host_firewall`, `harden` | [inputs](#the-ported-host-roles) |
| `monitored_job` | `base`, predicate `host_jobs`, `observe` | [inputs](#the-ported-host-roles) |
| `performance`, `dkms_signing`, `dkms_module`, `app_updates` | `workstation` (`performance` and `app_updates` also `cloud-node`) | [inputs](#the-ported-host-roles) |
| `unattended_updates` | `base`, phase `harden` | [unattended_updates](#unattended_updates) |
| `fail2ban` | `base`, predicate `ssh_beyond_segment`, `harden` | [fail2ban](#fail2ban) |
| `auditd` | `base`, predicate `kernel_audit`, `harden` | [auditd](#auditd) |
| `disk_encryption` | `base`, predicate `encrypted_layout`, last | [disk_encryption](#disk_encryption) |
| `ca_trust` | `base`, predicate `realm_ca_consumer`, `identity` | [ca_trust](#ca_trust) |
| `ssh_host_cert` | `base`, predicate `site_ca`, `harden`, after `ssh_server` | [ssh_host_cert](#ssh_host_cert) |
| `host_tls` | `base`, predicate `host_tls`, `identity` | [host_tls](#host_tls) |
| `identity_client` | `directory-client`, predicate `realm_member`, `identity` | [identity_client](#identity_client) |
| `login_gate` | `directory-client`, predicate `realm_member`, `identity` | [login_gate](#login_gate) |
| `ticket_sync` | `directory-client`, predicate `realm_member`, `service` | [ticket_sync](#ticket_sync) |
| `user_scratch` | `storage`, predicate `network_homes`, `storage` | [user_scratch](#user_scratch) |
| `site_role` | no row; `converge.yml` includes it for a site role | [site_role](#site_role) |
| `package_lists` | no row; every tier play of `converge.yml` and the `fundament play` playbooks that install include it | [package_lists](#package_lists) |
| `apt_source` | no row; every role that adds an apt repository includes it | [apt_source](#apt_source) |
| `resolver_file` | no row; every role that writes the resolver file includes it | [resolver_file](#resolver_file) |
| `release_archive` | no row; every role that installs from a release archive includes it | [release_archive](#release_archive) |

Common to all: every role runs in its host's tier play under the runner's include
loop ([converge/index.md#convergeyml](converge/index.md#convergeyml)); none reads
`fundament_*`, the model or another host's variables. Every role guards its inputs
at start with the model's grammar, for a caller that does not go through the model.
A binding that cannot derive an input emits a `Refusal`: the site loads, the line
is a finding, the runner refuses the host as a target
([model/inventory.md#refused-inputs](model/inventory.md#refused-inputs)).

Order in the base profile: `base` first (everything after may need the package
tools, the name and the time); `admin_keys` in `access`, before anything that could
lock the operator out; `fail2ban` in `harden`, since a jail installed before the
management path is final can ban the operator; `disk_encryption` last, since a
failed probe stops an otherwise converged host and its one initramfs rebuild follows
every earlier kernel or hook change. `sshd` opens `access`: a Debian sshd on `ssh.socket` moves
to `ssh.service` before any role reloads it. `ssh_host_key` follows on a host whose half is
committed, before every other role that touches sshd. A container gets every row of `base` whose
predicate holds for it: not `boot`, `auditd`, `disk_encryption` or `ufw_base` (the predicates
`own_kernel`, `kernel_audit`, `encrypted_layout` and `host_firewall` exclude a container; its
inbound firewall is written by its node). `fail2ban` follows the predicate `ssh_beyond_segment`. Order with a directory: `base` -> `host_kit` -> `admin_keys` ->
`identity_client` -> `login_gate` -> storage's mounts -> `ticket_sync` -> `harden`.

## base

Package prerequisites, on Ubuntu from 26.04 classic sudo, name, time zone, locale, time
sources, journal cap and, on a machine, masked sleep targets and e2scrub. Reboots nothing.

Inputs bound by `bind_base`: `base_host_name`, `base_fqdn` (`query.fqdn`, a realm member's or directory server's
`query.realm_name`), `base_realm` and `base_reenrol` (a member's realm and its host's
`realm.reenrol`: the static name is not written over a keytab holding another host
principal),
`base_hosts_address` (only where `base_hosts_loopback` is false),
`base_mirror_debian`, `base_mirror_rhel`, `base_timezone`, `base_locale`,
`base_time_servers` (without the host's own addresses), `base_time_upstream` and
`base_time_allow` (on an `ntp` provider), `base_machine`, `base_names_by_node` (a
container of a node that runs `lxc_container`), `base_container_guest` (the host's kind is
`container`: an LXC guest of a Proxmox node or an Incus guest). Class
values: `base_set_hostname`, `base_hosts_loopback`, `base_journal_cap`,
`base_packages_extra`, `base_apt_components_*`, `base_apt_pockets_*`.

Traps:

- needrestart's policy is set before the first package task; the first install
  would otherwise restart sshd under the run.
- From 26.04 Ubuntu makes `sudo` and `visudo` sudo-rs by alternative priority. Its `visudo`
  refuses `Defaults!<alias> !authenticate`, `log_output` and a command argument such as
  `eth* *`, and it matches arguments literally, so a rule with a glob it accepts never applies.
  base selects classic sudo (the `sudo` alternative on `/usr/bin/sudo.ws`) before any role
  writes a sudoers file, and `cloud_node_image` does for its bake; one grant means the same on
  every release. This lasts as long as Ubuntu ships `sudo.ws`. base's selection runs under
  every `--tags`, so a converge of some other role alone does not write its file under sudo-rs.
- `postfix` is never on the purge list: the hypervisor's manager needs an MTA.
- The purge list holds no package that a package installed by a product role Depends on
  (`whoopsie-preferences` is not on it: the desktop's settings app Depends on it, so purging it
  removed the desktop's metapackages at every converge from the second on). base pins every entry
  out in `/etc/apt/preferences.d/fundament-purged` (priority -1) before its first install, so no
  install, no unattended upgrade and no person brings one back. The cost: a package that Depends
  on an entry fails to install, by name; it is not reinstalled silently. Where the product ever
  needs such a package, the entry leaves the list
  ([adr](adr/the-ubuntu-purge-list-removes-nothing-a-product-role-installs-and-pins-its-entries-out.md)).
- Never `hostnamectl`: it hangs where `systemd-hostnamed` is masked. With an FQDN
  and `base_set_hostname`, `/etc/hostname` holds the FQDN; `hypervisor` sets
  `base_set_hostname: false`.
- The module `hosts_line` lists the FQDN first, then the short name, so `hostname
  -f` answers the FQDN and GSSAPI finds its keytab entry; it takes the names off
  every other line (the resolver takes the first line naming the host). With
  `base_hosts_loopback` false (`hypervisor`) the address is the model's: a cluster
  node's name on a loopback line breaks the cluster stack's lookup. No address
  derives: a `Refusal`, never a fallback to `127.0.1.1`.
- Where cloud-init is on the host, base places `/etc/cloud/cloud.cfg.d/zz-fundament-names.cfg`
  (`preserve_hostname: true`, `manage_etc_hosts: false`) before it writes the name, so a boot
  does not put the provider's metadata name back. cloud-init merges `cloud.cfg`, then that
  directory in the order of the names, then the instance's user-data and vendor-data over all of
  it: the file has the last name, and a file of the image that sorts after it or an instance
  setting that still manages the name is reported as a `WARNING:` naming the files (the module
  `cloud_init_names` reads cloud-init's own merge), never edited. A dry run does not read it.
- An LXC guest's name is its node's: `pct` rewrites `/etc/hostname` and its
  section of `/etc/hosts` from the guest's config at every start (`base_fqdn` and that
  hostname: a realm member's or directory server's realm name, else the FQDN), so with
  `base_names_by_node` base writes neither, nor any other hosts line (the node's
  `<address> <fqdn> <label>` is every name the model gives the guest), and says so in one
  line; `lxc_container` sets the hostname ([virt](virt.md#lxc_container)).
- e2scrub is masked where the root volume group has no free extent, since its reap
  then hangs every boot.
- chrony's unit drop-in restarts it whenever it stops: a clock past Kerberos
  tolerance takes identity and shares down. No model source: the distribution's
  stay, reported. Only this role writes a journald size.
- Where the model gives a source, base's drop-in says `authselectmode ignore`. In chrony's
  default mode an unauthenticated source counts only while an authenticated one can be
  selected and agrees, and Ubuntu 26.04 ships NTS pools: a host without a way to them would
  never synchronise to the model's server. NTS sources of the distribution then count like
  any other.
- A container guest shares its node's kernel clock and cannot set it: the kernel checks
  `CAP_SYS_TIME` in the initial user namespace, which no container holds. The node is the
  host that disciplines the clock. Debian 13's unit carries `ConditionCapability=CAP_SYS_TIME`
  and no container case of its own; in an unprivileged LXC guest the capability is in the
  container's bounding set (namespaced), so the condition holds, chronyd starts and exits
  on the clock it may not set. With `base_container_guest` base therefore runs chrony only
  where the guest serves time (`base_time_allow`, an `ntp` provider): with `-x`, added to
  the distribution's options file (`DAEMON_OPTS` in `/etc/default/chrony`, `OPTIONS` in
  `/etc/sysconfig/chronyd`), so it serves the node's clock and never sets it; its unit
  drop-in clears the capability condition, which `-x` does not need. Any other container
  guest has no chrony: base purges the one an earlier run installed, with the product's
  two drop-ins. A VM and a machine keep chrony disciplining their own clock. The
  failed-unit alert watches `chrony.service` only on an `ntp` provider, which keeps it
  running.

### Hand check: a container guest's clock

On a site with a container guest that provides no `ntp` service (guest A) and, where the site
has one, a container guest that provides it (guest B), both on a node with `lxc_container`,
after `fundament converge --limit <guest>` of each; nothing of this runs in CI.

- The time phase of each converge passes; a second converge reports no change in base's time
  tasks.
- On the node, as root: `pct exec <vmid of A> -- systemctl is-enabled chrony` prints
  `not-found` (or nothing, with the exit code 1: the unit file is gone after the purge), never
  `enabled`; `pct exec <vmid of A> -- dpkg -l chrony` lists no `ii` line.
- On the node: `pct exec <vmid of B> -- grep DAEMON_OPTS /etc/default/chrony` shows `-x`
  once; `pct exec <vmid of B> -- chronyc tracking` answers, with `Leap status` not
  `Not synchronised` once a source is reached, and `date` inside B and on the node agree.

Record: the property ("a container guest does not discipline the clock"), the date, the
commit, the node, the guests and their OS, the result.

### Mirror and sources

Without `site.mirrors` the role leaves the distribution's sources alone, unless its
own file (`base_apt_sources_file`) is left from an earlier mirror; then it renders
the file again with the distribution's archive, since the entries already left the
vendor's files. A RedHat-family mirror fails the host by name.

On the Debian family the module `apt_sources` reads through the distribution's own
libraries (python3-apt, python3-debian, apt packages since the module runs on the
system Python; a host that lacks them and cannot reach its archive needs them by
hand). `base_apt_sources.<distro>.archives` is the one home of "the distribution's
own archive", a set of URI patterns, because stock installers and cloud images name
country mirrors and cloud fronts. The role stops, naming file and URI, when a deb822
vendor file names a foreign archive (move that entry to its own file) or an entry
carries a suite that is no pocket of the release. It then renders one deb822 file:
main archive from the mirror, security archive from the distribution, both
`Signed-By` the archive keyring, so an http mirror is admitted. Only the
distribution's entries leave the vendor's files. Pockets and `deb-src` the host's
entries carried stay on every later run; a class value narrows one away only after
a hand edit of the file.

## host_kit

Gives a host one Python environment the product pins: an exact interpreter patch,
the host core library and the host programs, built from a lock under a local prefix.
A distribution upgrade cannot change what a program imports; an upgrade is built
beside the live environment, proved, then switched to; every host publishes which
build it runs.

Inputs: all optional, by level (class, hardware row or host): `host_kit_prefix`, `host_kit_uv_bin`
(default `/opt/fundament/bin/uv`: inside the kit's prefix, so no vendor's installer claims it; a
consumer takes it bound, and a person's `uv` on PATH is `developer`'s link to it),
`host_kit_textfile_dir` (canonical paths), `host_kit_uv_mirror`,
`host_kit_python_mirror` (https; a uv mirror reproduces upstream's layout
`<base>/<version>/uv-<triple>.tar.gz`), `host_kit_uv_extra_args` (an argv, never a
shell), `host_kit_keep_builds`, `host_kit_require_tls_trust` (bool, default false: the self-test fails when the
interpreter finds no trust anchors; a class or host value, nothing in the model sets it),
and the release pins `host_kit_uv_version`,
`host_kit_uv_sha256` (triple -> digest), `host_kit_uv_upstream` and
`host_kit_python_version`: params, so the vulnerability scan's binding reads them
([observability.md#vuln_scan](observability.md#vuln_scan)); they build paths, the URL and the
build id, and the role refuses a version that is not digits and dots or a digest that is not
64 hex digits. A host needs egress to the uv release host and the
managed-interpreter host unless mirrors name copies, and must be Linux on glibc on
an architecture of `host_kit_architectures`.

The host wheel under `files/wheels` is untracked: `make kit` builds it, and `make sync`,
`make test` and `make wheels` run it. A converge refuses a release without it, or without
`files/envs/core`, before any play (`release.kit_refusals`, exit 2), naming `make wheels`
for a source checkout and a broken wheel for an installed one.

Order: run once per host (`host_kit_converged`); normalise the prefix into
`host_kit_root` (two spellings of one directory would make the prune miss the live
build by string); refuse what cannot be built; install uv (a probe, then one block:
download, sha256, unpack as root, copy to `host_kit_uv_bin`, whose directory is created); build the core environment; publish the
build-info metric through `current`; prune the uv cache.

The environment routine (`tasks/env.yml`, also for a named service environment under
`<root>/envs/<name>`, with `host_kit_env_name`, `_manifest`, `_wheels`, `_check`):

1. List manifest and wheels with sha256 through `fundament.core.controller_files`
   ([core.md#controller_files](core.md#controller_files)).
2. Build id: sha1 over sorted `<name>:<sha256>` plus both pins. Names too, because
   `copy` never removes a file.
3. A build directory without `done` is removed and rebuilt.
4. Ship into `builds/<id>/`; `uv sync --locked --no-dev` with the managed interpreter
   only, under `umask 022`, then `uv pip install --no-deps --no-index` the wheels.
5. Run the check argv with the new build's binaries; a failure leaves the old
   environment live.
6. Touch `done`, switch `current`, prune: builds without `done`, and all but the
   newest `host_kit_keep_builds - 1` predecessors. Managed interpreters are never
   pruned, since predecessors link into them.

Layout: `<root>/{uv-<version>,bin/uv,python,cache,builds/<id>/{venv,wheels,done},current}`,
`<textfile_dir>/fundament_host_kit.prom`.

A consumer role: `after: [fundament.linux.host_kit]` on its row, never a meta
dependency (`include_role` would run it on every include); takes the kit's resolved
prefix and textfile directory as bound inputs; a unit runs
`ExecStart=<prefix>/current/venv/bin/<entry>` with `SyslogIdentifier=<entry>`; an
entered program (PAM hook, forced command) runs as
`<prefix>/current/venv/bin/python -I -m <module>`, since isolation must happen before
the first import. Nothing resolves at run time: no `uv run`, `pip` or fetch in a unit.

Rolling back by hand buys time only: the next converge switches back to the build
its inputs name. A lasting rollback changes the inputs.

### The library

`python/host`, `fundament_host`: standard library only. Primitives `process`, `query`,
`settings`, `log`, `syslogger`, `files`, `locks`, `metrics`, `http`, `server`; domain namespaces `zfs`,
`restic`, `backup`, `updates`, `disks`, `identity`; no primitive imports a domain.
Names resolve lazily, so a login hook loads no TLS; hence `fundament-host-selftest`
imports every module first. Fixed product names: `fundament_host.names`. API and
reasons: module docstrings. What it fixes:

- Deadlines are required (`run(timeout=)`, `tool(timeout=)`, `lock(wait_sec=)`). At
  the deadline a child's group is killed and reaped; one that will not die is abandoned
  with its pipes closed. `Result.timed_out` and `.started`, never the exit number, tell
  a timeout, a refused exec and a non-zero exit apart.
- `query`'s `default=` covers an answered failure only; a timeout or a child that never
  started always raises.
- Two configuration channels: `settings.env` and `settings.load_settings(path, schema)`.
  A schema default is harmless: a missing file switches the dangerous thing off.
- Files replaced atomically with an explicit mode; metrics are textfiles read back
  strictly; a lock is had or refused; secrets never on argv.
- A unit's program logs with `log.journal`, an entered one with `syslogger.syslog_journal`.
- `backup.ledger` keeps a freshness series per (source, target): a failed listing
  never deletes a series.

## boot

The one owner of what a host boots: the kernel packages, the boot command line, GRUB's menu settings
and the serial gettys. A host that does not own its kernel (a container, an appliance) has no row.
It reboots nothing.

Inputs bound by `bind_boot`: `boot_line`, `boot_machine`, `boot_consoles`, `boot_hypervisor`,
`boot_kernel`, `boot_isolated_cpus`, `boot_encrypted`, `boot_wol_interface`, `boot_wol_pinned`.
Class or hardware values: `boot_console_speed`, `boot_grub_gfxmode` (`1024x768`, so a
serial-over-LAN console stays legible; a board with a screen sets its own), `boot_grub_timeout`.

Wake-on-LAN is this role's, a board fact like the consoles: a hardware row's `wol: true` on a
machine sets it on the physical port under the default route's interface (a bridge's port, a
bond's first member, a vlan's parent; `bindings.wol_port`). Where the product pins that port
(`fundament.network.interface_pinning`'s `10-<port>.link`) the setting is a drop-in of that
file, `10-<port>.link.d/fundament-wol.conf` with `WakeOnLan=magic`, applied by udev with the
name; elsewhere the oneshot `fundament-wol.service`, bound to the port's device, runs
`ethtool -s <port> wol g`. The mechanism not chosen is removed, both where the row says nothing.
The BIOS switches a board needs for it are the row's `bios` and the operator's.

### The kernel block

A `kernel:` block on a level of the model; each field where it follows:

| Field | Hardware | CPU row | Class | Host | Rule |
|---|---|---|---|---|---|
| `flavour` | | | yes | yes | The highest level wins; two classes at one level disagreeing are refused; `none` clears, the kernel is left alone |
| `isolated_cpus` | | yes | | yes | Logical ids, the host's over its CPU's, a whole set, never merged; `none` clears. Inert on a CPU row under a flavour without isolation; refused on the host there. CPU 0 is refused |
| `cmdline: {add, remove}` | yes | yes | yes | yes | Merged, low to high: hardware, CPU, product class, site class, host |

A token is `key` or `key=value`; `-` and `_` in a key are equal. Two levels adding one key with
different values is refused: the higher level says `remove: [key]` and adds its own. These keys are
no level's: `console` (the board's `consoles`), `isolcpus`, `nohz_full`, `rcu_nocbs` (derived from
`isolated_cpus`), `quiet`, `rhgb` (they hide the passphrase prompt), `root`, `boot`, `rootflags`,
`initrd`, `BOOT_IMAGE`.

The line: `console=tty0`, then the hardware row's consoles in order (the last becomes
`/dev/console`), then `isolcpus=domain,managed_irq,<set> nohz_full=<set> rcu_nocbs=<set>`, then the
merge. `domain` is written out because any flag list drops the implicit default.

The flavours, per family, are product data: `catalogue/kernels.yml`, `generic`, `hwe`, `lowlatency`,
`realtime`, with their packages, the release pattern of a running kernel, and which meta packages
are theirs. On Ubuntu `hwe` has packages for 22.04, 24.04 and 26.04, `lowlatency` for 22.04 and
24.04 only (26.04 ships no such kernel); a host of a release a flavour does not name is refused at
load. The IOMMU tokens (`intel_iommu=on` or `amd_iommu=on` by the CPU's vendor, and `iommu=pt`) are not
part of the model's line: `fundament.virt.proxmox` adds them to the kernel command line of a node
with passthrough, from the CPU the host reports ([virt.md](virt.md#proxmox)). A site needs no
`cmdline.add` for them.

### How the line is written

| Host | The line | Applied by |
|---|---|---|
| RedHat family (untested) | `grubby --update-kernel=ALL`, read first since it always rewrites; `/etc/default/grub` for menu settings, never its `GRUB_CMDLINE_LINUX` or `GRUB_DEFAULT` | `grub2-mkconfig` on a setting |
| `/etc/kernel/proxmox-boot-uuids` present | `/etc/default/grub.d/zz-fundament.cfg` and `/etc/kernel/cmdline` | `proxmox-boot-tool refresh` |
| Otherwise `update-grub` present | The drop-in | `update-grub` |
| None, with something to write | The role fails, naming the host | |

Traps:

- `/etc/default/grub` is the package's; the drop-in is last by name, so it follows a cloud image's
  `50-` file. It appends to `GRUB_CMDLINE_LINUX`, since the recovery entry needs the consoles too.
- The boot tool chooses per ESP, so both files are written and the unused one is inert; writing one
  by a guess is a silent failure on a grub-on-ESP host.
- `GRUB_DEFAULT=0` on a machine, never on a hypervisor: `proxmox-boot-tool kernel pin` writes its own.
- `/etc/kernel/cmdline` and grubby's entries hold the installer's tokens, which the role keeps:
  `/var/lib/fundament/boot-line` records the keys it wrote, so only those leave when the model stops
  stating them. A lost record leaves a stale token, the safe side.
- A role adding its own token to `/etc/kernel/cmdline` keeps it: the merge only removes recorded keys.

### A kernel not wanted

Last in the role, three questions: does the running kernel match the flavour; is every token of the
line in `/proc/cmdline`; does the next boot take the flavour (Debian family: the newest of
`linux-version list`, since GRUB boots the newest whatever its flavour; RedHat: `grubby
--default-kernel`).

A reboot away raises `/var/run/reboot-required` and reports why, which `fundament_reboot_required`, its
alert and the reboot actions read unchanged. A next boot of another flavour fails the host: a reboot
would not help. Purge the newer kernel by hand. Only the other flavours' meta packages are removed, so
they stop bringing newer kernels; a versioned image never, because purging the running kernel's
modules breaks every module load until the next boot. A kernel signed under another certificate moves
PCR 7, so on an encrypted host the report says the first boot may stop at the passphrase prompt.

## admin_keys

Makes `/etc/ssh/admin_keys/%u` sshd's first key source and writes root's file: the
automation key the runner logs in with, then the break-glass keys of root persons, then
on a cluster member or a quorum device every member's cluster key
([virt.md](virt.md#proxmox_cluster)). Hosts are converged as root, so a wrong file locks the
run out.

Inputs bound by `bind_admin_keys`: `admin_keys_automation_key`
(`Site.automation_public`; a `Refusal` without it), `admin_keys_root_persons`,
`admin_keys_cluster_keys` (`Site.cluster_keys` of the host's cluster; a half the store has
not written is left out, the cluster role refuses the member), `admin_keys_home_fallback`
(false when `/home` is a share: a login cannot read its keys while the share is down; always
true on a host without the directory client), `admin_keys_grants` (`people.unrendered_grants`),
`admin_keys_no_directory_client`.

A host without the directory client
([model/people.md#a-host-without-the-directory-client](model/people.md#a-host-without-the-directory-client)):
root's file holds no person's key, sshd reads `/root/.ssh/authorized_keys` beside it, where
the site's administrator places root's keys by hand, and the role refuses the host while
`/etc/sssd/ldap/client.crt`, `client.key` or `/etc/ipa/default.conf` is there.

Grants: every grant the model places on a host is rendered there. `local_accounts` and
`ldap_client` write them on every host of their backend, the directory's sudo rules reach a
realm member and the directory's servers. A grant to an account the directory does not hold
(a command account such as `cert-push`, `people.local_grant`) is never a directory rule: IPA
cannot bind a user it lacks. That one, and every grant on a directory site's host outside the
realm (such as a cloud VM), this role writes, each as
`/etc/sudoers.d/fundament-grant-<name>`, checked by `visudo -cf`, and removes a file whose
grant went. A host that joins the realm gets an empty list, and its files go.

Traps:

- Root's file is exact: a removed person's key leaves with the next converge. Written
  to the literal path, since the role surface treats a template written to a computed
  path as apt text.
- `03-admin-keys.conf` wins only by sorting first; superseded drop-ins go only after
  it lands, then `sshd -T -C` checks the effective source for root and a probe login,
  so a `Match` block or an earlier file fails the role by name.
- The handler is `fundament.linux.sshd_service` ([sshd](#sshd)): it tests the whole
  configuration, then reloads, never restarts: under `force_handlers` a restart with a broken
  configuration stops sshd for good. Only a Debian sshd still on `ssh.socket` is restarted, once,
  after the test, to move it to `ssh.service`.

### Rotating the automation key

The slot is `pinned`: `put --replace` is refused, since a one-step replace leaves every
host trusting a key the runner no longer holds.

1. While the old key logs in, add the new public key to `/etc/ssh/admin_keys/root` on
   every host, by hand. No converge until step 3: root's file is exact.
2. Replace the stored key; between the two commands every target is refused:

   ```
   fundament secret rm site/automation-key
   fundament secret put site/automation-key --from-file NEWKEY
   ```

3. Commit `public/` to the site and converge: `admin_keys` writes the new key only.

## local_accounts

On a site without a directory (`people.backend` is `local`), each converged host's local
users, the identity groups they are in, and the host's sudo grants
([model/people.md#local-users](model/people.md#local-users),
[#grants](model/people.md#grants)). On a directory site the row does not run: the
directory answers, and `local_users` is empty there. After `admin_keys`, whose key source
the users' key files live in.

Inputs bound by `bind_local_accounts`: `local_accounts_users` (`local_users`: name, kind,
uid, groups, keys, shell, home; no keys for a person with `login: none`),
`local_accounts_groups` (the identity groups those users are in, name -> gid),
`local_accounts_grants` (`grants_on`), `local_accounts_passwords` (`local_passwords`: login ->
the lazy lookup of `person/<login>/password`, for the persons the host admits whose login
takes a password; `no_log` in the spec), `local_accounts_locked` (the other persons on the
host), `local_accounts_leavers` (`leavers`, [below](#who-left-is-locked)),
`local_accounts_identity_groups` (every identity group of the site, the same on every host).

What it renders, in order:

- Refuses, before any change and naming both, a model uid or gid the host holds under
  another name, and a model user or group the host holds at another id: `usermod -u` and
  `groupmod -g` re-own files, so an id is never changed in place.
- The identity groups and each user's private group (gid = uid) at the model's gids.
- The users with uid, private group, shell and, for an account, its declared home
  (`create_home: false`, never moved). A user that exists keeps its primary group, and
  the run names it where that is not the private one: `usermod -g` re-groups the files
  in the home, which fails on a share that squashes root. Memberships in the identity
  groups and the role's own groups are the model's: a user is taken out of each one the
  model does not give it, a group the host had before the role and nobody else holds
  included, so a grant that names the group no longer applies to it. The run and the dry
  run name each membership taken out, with host, user and group. Memberships in a group
  that is no identity group (docker, kvm, another role's) stay.
- An account's declared home is made, `0700` and owned by the account, only where the
  path does not exist; an existing home, a mount among them, is never re-owned or
  emptied. A person gets no home from the role: the model holds none.
- Each person in `local_accounts_passwords` gets the stored password at every converge, as
  its SHA-512 crypt hash (`update_password: always`): a change with `passwd` on the host
  is overwritten by the next run, and a new value in the store reaches every admitting host
  at its next run. Each person in `local_accounts_locked` gets `!` as the whole password
  field: no password matches, a hash set by hand is gone, and key login stays (sshd reads
  the field only without PAM, and the distributions run it with PAM). SSH takes no password
  either way (`ssh_server`), so a `login: password` person logs in at a console or desktop.
- Each user's keys exactly in `/etc/ssh/admin_keys/<user>` (`ansible.posix.authorized_key`,
  `exclusive`); no file for a user without keys or with `login: none`.
- The locks ([below](#who-left-is-locked)): account expired, key file removed, out of the
  role's groups, nothing deleted.
- The grants as `/etc/sudoers.d/fundament-grants`, validated by `visudo -cf` before it
  lands; `sudo` is installed for it; no grant, no file.
- `/var/lib/fundament/local-accounts.json` records the users and groups the role created
  and the users it locked. A recorded group the model no longer holds is left and named.

Traps:

- Keys live under `/etc/ssh/admin_keys`, not the home: a home on a share may be
  root-squashed or down, and where `/home` is a share it is the only source sshd reads.
  Where `admin_keys` keeps the home fallback, a `~/.ssh/authorized_keys` the role did not
  write still admits its keys; the site removes it.
- A grant's `options` become `Defaults!<alias>` on its commands: sudoers has no
  per-rule defaults, so a second rule over the same command shares them.
- A dry run on a fresh host names the groups it would create, but the user task lists
  only groups the host already has: the user module refuses a group not yet there.
- Samba's password database stays with the role that serves it; this role sets the login
  password only.
- The hash is `fundament.core.sha512_crypt` ([core.md#sha512_crypt](core.md#sha512_crypt)),
  not ansible-core's `password_hash`, which picks libxcrypt or passlib by what the controller
  has and writes the same value differently with each. A source checkout without passlib
  stops at the task "Refuse a controller without the hash filter's library", before any
  password task; an installed release carries it.

### Who left is locked

`local_accounts_leavers` (`people.leavers`) is everyone who left the site, login and uid: the
disabled rows of `persons.yml` and the `retired_uids` of `people.yml`. Every host gets the
same list, whatever its access admits, and the role runs on every converged host of a local
site, the one whose last user left included. A parked host is not converged: nothing is
locked there.

- **Login and uid both match:** the account is locked, whoever created it. So is a user the
  role created that the model no longer holds, as the record knows it. The run and the dry
  run name each, with host, uid and the groups it leaves; an account the model holds again
  is unlocked and back in the model's groups.
- **The groups it leaves** are the role's: the identity groups, the groups of the users on
  this host, those the record holds and those a grant on this host names. Its primary group
  and every other group stay. A primary group, also one a grant names, is therefore left to
  the expiry alone.
- **A lock that did not hold** is never called one: after it the role reads login and expiry
  of the host's shadow lines (the hashes stay on the host). No shadow line, no expiry there,
  or a file that cannot be read: the run names host, login and reason and ends for that host,
  after the record, which does not hold the account as locked. A dry run names an account
  without a shadow line, or a file it cannot read, and goes on.
- **Only one of the two matches** (the login under another uid, the uid under another login):
  the role changes nothing, and the run ends for that host and names the account, in the dry
  run too. One of the two is wrong and only a human knows which
  ([operate/offboard-person.md#a-login-or-uid-that-does-not-match](operate/offboard-person.md#a-login-or-uid-that-does-not-match)).
- **Never locked as a leaver:** root, a uid below `entities.FIRST_ID`, an account of
  `identity.yml` or a catalogue entry, an enabled person. The load refuses a row that would
  name one ([model/people.md#retired-ids](model/people.md#retired-ids)); the role refuses a
  leaver below that uid, or one that is its own user, before any change.
- **Not seen:** an account the role did not create, whose row was deleted without being
  disabled or retired, is to the role one the model never named, and stays as it is.

### The password stays on the controller

The inventory holds the lookup expression, never the value, and Ansible templates on the
controller: the lookup `fundament.core.secret` reads the value there, and the filter
`fundament.core.sha512_crypt(login)` turns it into the SHA-512 crypt hash there, in the same
controller process as the lookup, inside the templating of the user task's arguments, so the
module that runs on the host gets the hash only. The argument spec marks
`local_accounts_passwords` `no_log` (the controller-side validation masks it), the user task
that sets the hash has `no_log: true` and the lookup refuses to run under `ANSIBLE_DEBUG`, so
neither the value nor the hash reaches the output, the report or `log_path`. Removing that
`no_log`, printing the input in a `debug` task, running under `ANSIBLE_DEBUG`, or computing
the hash in a task that runs on the host (a `command` running `openssl passwd` or `mkpasswd`
with the value as an argument or on stdin) would put the value or the hash in a log or on the
host.

The same value and login give the same string on every controller, so a second run reports
no change, whichever controller ran the first.

### Hand check: a local person's password

On a site without a directory, with a host that admits a person whose `login` is
`key+password` (person A) and a person whose `login` is `key` (person B), both in a group with
a grant that has no `!authenticate`; nothing of this runs in CI.

On the controller, in the site checkout:

- `fundament secret get person/<A>/password --to-file <file>`: the value to type below;
  remove the file after the check.
- `fundament converge --limit <host>` twice. Expect the task "Set the password of each
  admitted person from its slot" `changed` in the first run (or `ok` if set before) and `ok`
  in the second, with the item shown as censored; the recap of the second run has
  `changed=0` for this role.
- `grep -c -F -f <file> <output>/<run-id>/*` over both runs' `ansible.log`, `play.json`,
  `report.json` and `report.txt` ([converge/index.md#the-run-directory](converge/index.md#the-run-directory)):
  expect 0 for each file; then the same with a file holding the hash's last 16 characters as
  read on the host below.

On the host, as root:

- `getent shadow <A> | cut -d: -f2 | cut -c1-3` prints `$6$`;
  `getent shadow <B> | cut -d: -f2` prints `!`.
- At the console (or the desktop greeter), log in as A with the value: expect a shell. Then
  `sudo -l` asks for the password and accepts it.
- From another machine, `ssh -o PubkeyAuthentication=no -o PreferredAuthentications=password
  <A>@<host>`: expect `Permission denied (publickey)`; the password is never offered.
- `ssh <B>@<host>` with B's key: expect a shell; B's password field stays locked.

Record: the property ("a local person's password is set from the store and only its hash
reaches the host"), the date, the commit, the host and its OS, the result.

## group_limits

The resource limits the entitlements in force on a host bring to their groups
([model/groups.md#limits](model/groups.md#limits)). The row runs where the predicate
`group_limits` holds: a `limits` effect lands on the host. It is restricted to the apt family;
on another family the load refuses the row like every other `os` row, and a site takes it on
with `also_runs`.

Input bound by `bind_group_limits`: `group_limits_groups`, one row per group, `{group,
rtprio?, nice?, memlock?}`, the stated limits only; on a directory or hosted directory site also
a row for each role that [holds](model/groups.md#what-a-role-holds) an entitlement's group. The role writes
`/etc/security/limits.d/90-fundament-groups.conf`, one `@<group> - <limit> <value>` line per
limit (`-`: soft and hard alike), and removes the file when the list is empty.

The group resolves through NSS on every backend: a local group, or SSSD's view of the
directory or the provider. pam_limits matches a user's primary group, the group's member list
and, where getgrouplist is available, the supplementary groups NSS returns
([linux-pam `pam_modutil_ingroup.c`](https://github.com/linux-pam/linux-pam/blob/master/libpam/pam_modutil_ingroup.c)).

Traps:

- pam_limits applies the limits when a PAM session opens, to that session's processes: an
  ssh login (Debian's and Ubuntu's `/etc/pam.d/sshd` has `session required pam_limits.so`,
  [openssh-server.sshd.pam.in](https://salsa.debian.org/ssh-team/openssh/-/blob/master/debian/openssh-server.sshd.pam.in)),
  `login`, `su`. A running session keeps its limits until the next login.
- The systemd user manager opens its own PAM session: Debian (bookworm and later) and Ubuntu
  (noble) ship `/etc/pam.d/systemd-user` with `session required pam_limits.so`
  ([Debian](https://salsa.debian.org/systemd-team/systemd/-/blob/debian/bookworm/debian/extra/pam.d/systemd-user),
  [Ubuntu](https://git.launchpad.net/ubuntu/+source/systemd/tree/debian/extra/pam.d/systemd-user?h=ubuntu/noble)),
  so `user@<uid>.service` starts under the group's limits, and a user unit cannot raise a
  limit above the user manager's own (systemd.exec(5), `LimitCPU=`). The user manager lives
  across logins: it takes a change at its next start, after the user's last session ended.
- A system unit opens no PAM session (no `PAMName=`): the limits file does not reach it. Its
  limits are `LimitRTPRIO=`, `LimitMEMLOCK=`, `LimitNICE=` in the unit, else
  `DefaultLimit*=` of systemd-system.conf(5). The role writes no unit setting.
- A host that loses its last limits effect no longer runs the row, and its file stays until
  a run with an empty list removes it.
- In an unprivileged container no process may raise a hard limit over the container's own:
  setrlimit raises a hard limit only with CAP_SYS_RESOURCE in the initial user namespace.
  `fundament check` reports a limits effect on an unprivileged container. A privileged
  container, a VM and a machine are not checked.

## unattended_updates

The family's updater on security origins in the site's windows, a restart pass after
every transaction, and the model's kernel hold. Reboots nothing.

Inputs bound by `bind_unattended_updates`: `unattended_updates_refresh`, `_install`,
`_jitter` (`maintenance.yml`, else the role's default), `unattended_updates_kernel_hold`
(`{series, reason}`), `unattended_updates_kit_prefix`. `bindings.check_windows` refuses,
on a weekly timeline, an install start inside a refresh's run. Class values:
`unattended_updates_enabled`, `_origins`, `_exclude`, `_stack_patterns` with
`_stack_command`, `_stack_timeout`, `_unit_timeout`.

Traps:

- No fallback to another distribution's origins: they match nothing, and the host looks
  patched and is not. A Debian-family derivative outside the role's table needs
  `unattended_updates_origins` as a class value, else the host fails by name.
- A vendor repository whose updates arrive unattended is named in `unattended_updates_extra_origins`, added
  to the table's origins: the class `cloud-hub` names Proxmox's (its repository has no security-only
  suite, and Debian's security builds never replace the packages it overlays). Nothing reboots the
  host: a new kernel waits for a reboot a person starts.
- `unattended_updates_exclude` only adds to the floor (dbus, systemd's units, auditd, lxcfs,
  the updaters, the pass): restarting those takes the host or the run with it.
- The vendor's conffile stays untouched; the drop-in starts with `#clear`. A timer's
  drop-in starts with an empty `OnCalendar=`, resetting the vendor's list.
- The pass is a oneshot `After=` the updater with a `Wants=` drop-in, never
  `ExecStopPost=`, which would run inside the updater's stop timeout.
- A kernel hold holds every installed `linux-image-<flavour>` without an ABI version,
  its `linux-<flavour>` and headers, and `unattended_updates_kernel_extra`, on apt only;
  a series set with nothing to hold fails the role.

Programs: `fundament-restart-pass` asks `needs-restarting -s` or needrestart's batch
mode, skips floor, excluded and inactive units, restarts `stack` as one through
`stack_command` and the rest singly; exit 1 when a restart failed. `fundament-updates-collect`
writes `fundament_updates_pending`, `fundament_security_updates_pending`,
`fundament_reboot_required` and `fundament_last_package_transaction_timestamp`,
cache-only and lock-free; `-1` is undetermined, never `0`; security by origin field only.
The role runs no unit for the collector: the `managed` class contributes it to `node_exporter`'s slow
collector tier.

## fail2ban

A jail on sshd where sshd is reached from beyond the host's segments. Both families;
on RedHat the site enables EPEL.

Inputs: `fail2ban_ignore` (bound, `policy.admin_sources`), class values
`fail2ban_bantime`, `_findtime`, `_maxretry`, `_banaction`.

Trap: the controller's reach counts as beyond the segment, so most hosts get the jail,
and the ignore list protects the controller only when `admin-sources` includes its
source. A ban action installs its firewall: without it the jail bans nothing.

## auditd

The audit daemon with the product's rules, on hosts that own their kernel's audit
subsystem (never a container or an appliance). No binding.

Inputs: `auditd_immutable` (default false; with it `-e 2`, so rule changes wait for a
boot), `auditd_max_log_file`, `auditd_num_logs`.

Traps: only existing paths are rendered as watches, since a watch on a missing path can
fail the whole rule load. The handler restarts through `service auditd restart`: the
unit refuses a manual stop, so `systemctl restart` fails.

## disk_encryption

Binds the root LUKS volume of an encrypted host to its TPM with clevis, keeps one slot
that unseals, reports the state as a gauge.

Installs `clevis`, `clevis-luks`, `clevis-tpm2` (the Debian family; the RedHat family has none) and the clevis package of the host's initramfs:
`clevis-initramfs`, and from Ubuntu 26.04, whose initramfs is dracut, `clevis-dracut`
(`clevis-initramfs` would replace dracut with `initramfs-tools`). dracut brings its own
`update-initramfs`, so the rebuild is the same command. Not run on 26.04: the
[install hand check](enroll.md#hand-check-install-ubuntu-2604-by-network-and-by-medium) covers the
unlock.

Inputs bound by `bind_disk_encryption`: `disk_encryption_passphrase` (a lookup of
`host/<host>/disk-passphrase`, `no_log`), `disk_encryption_tpm` (the hardware row),
`disk_encryption_kit_prefix`, `disk_encryption_textfile_dir`,
`disk_encryption_install_passphrase` (the boot service's, on a machine). The `enroll` action
sets `disk_encryption_replace_install`, which changes the install passphrase to the host's
unless the host's already opens. Per host:
`disk_encryption_force` binds a new slot, proves it, unbinds every old one and reports
the PCR values, the path after a firmware or Secure Boot change; it rebinds every run
while set, so remove it after one.

Traps:

- A failed check fails the host before any bind: read as "no slot" it would add a keyslot
  every converge. `fundament-disk-unseal` reads as unbound only a LUKS2 header with no
  clevis token.
- The bind: pipelining asserted, passphrase probed read-only, slot bound, check again.
  A new slot that does not unseal fails with the old still bound; unbinding happens only
  while another slot unseals.
- The passphrase reaches `cryptsetup` and `clevis luks bind` on stdin, never argv; stdin
  reaches a module only through pipelining, without which Ansible writes the arguments
  to the host's temp directory. Hence the assert.
- `clevis luks pass` prints a disk key, so it runs only inside the unseal program, never
  in a task, whose result would travel to the controller.
- `tpm2-device=auto` is removed from `/etc/crypttab`: it competes with clevis.
- A site's existing hosts: import the passphrase before the first converge; a generated
  one opens nothing. A wrong one stops the role at its probe and changes nothing.

The program writes a report and the gauges `fundament_disk_unseal_state` and
`fundament_disk_unseal_checked_timestamp_seconds`, at converge only.

## luks_volume

The module `fundament.linux.luks_volume` finds, sets up and opens an encrypted data volume of
`storage.yml`, for `fundament.virt.guest_volumes` and `fundament.edge.zulip`.

- The volume's name is its LUKS2 label. A block device that carries the label is the volume,
  whatever disk or id the provider gives it: a clone or a restored snapshot keeps the label. Two
  such devices stop the run.
- While no device carries the label, the volume is set up on the one blank whole disk whose size
  differs from `size` (GiB) by less than one: `cryptsetup luksFormat` with the label, the open,
  one `mkfs.ext4`. None, or more than one, stops the run, and the message lists the disks it saw.
  Two new volumes of one size on a host need a `device` each, or attaching one at a time.
- Blank is no file system, partition table or other signature (`blkid --probe`), no partition or
  holder and not read-only, so the root disk is never taken. A disk with a signature is never
  formatted.
- A stated `device` replaces the search: that disk is set up when blank. A LUKS container without
  a label on it is opened as it is. Once a device carries the label it is used, and a `device`
  that names another one is a warning.
- Nothing is formatted where the name is already open or stands in `/etc/crypttab`.
- A volume set up without a label, with no `device` stated, stops the run until a hand labels
  it: `cryptsetup config <device> --label <name>` (writes the header; no data is touched).
- `/etc/crypttab` names the volume by its LUKS UUID, which a clone keeps.

Not run on a host. Not verified: whether udev makes `/dev/disk/by-label/` for a LUKS2 label
(nothing here reads it; `blkid --probe` reads the device).

## ca_trust

Makes the realm CA a trust anchor on a host outside the realm that talks TLS to the
directory, and restarts what reads the store. Realm members get the same certificates
from the join.

Inputs bound by `bind_ca_trust`: `ca_trust_certificates` (`people.realm_ca`; a `Refusal`
without the file), `ca_trust_restart_units` (the `realm_ca.restart` units of the types
the host provides).

Traps: the module `ca_anchors` writes one file per certificate, since `c_rehash` skips a
bundle. It puts `/var/lib/fundament/ca-trust.pending` down before any change, and the
store is rebuilt and units restarted inline while the marker exists: an interrupted run
loses queued handlers, and the next, seeing unchanged anchors, would never rebuild.

## ldap_client

On a hosted-ldap site ([model/people.md#a-hosted-directory](model/people.md#a-hosted-directory)),
every converged host but one [without the directory client](model/people.md#a-host-without-the-directory-client)
reads users, groups and keys live from the provider's LDAP through
SSSD, the login from `posixUid` (the POSIX username; Google's `uid` is the local part of the primary
address, so a renamed address would rename the login). The provider serves a POSIX account by name and number only where the onboarding wrote it with a `systemId`; a person onboarded by an earlier release resolves by no login until `identity.onboard` runs for them, and the role asks for no person's login, so `getent passwd <login>` on the host is the check. After `admin_keys`, whose key source sshd still reads first.

Inputs bound by `bind_ldap_client`: `ldap_client_uri`, `ldap_client_search_base` (the
bases' common suffix), `ldap_client_user_base`, `ldap_client_group_base`,
`ldap_client_min_id` and `ldap_client_uid_last` (the provider's `id_range`: its `first` is SSSD's `min_id`, and `last` is read by the group report alone; no `max_id` is set), `ldap_client_tls` (the
slot `host/<host>/ldap-client`, or the shared client's `site/ldap-client/<name>` the host is listed on), `ldap_client_access_groups` (`people.admitted`: the
groups of the host's classes and `all`), `ldap_client_grants` (`grants_on`),
`ldap_client_infopipe_readers` (the `infopipe_readers` of the host's service types: the
booking service), `ldap_client_mkhomedir` (false where a class of the host mounts a share
at `/home` or under it). Class or host: `ldap_client_offline_days` (default 30, 0 forever),
`ldap_client_cache_timeout` (default 600 seconds, how long SSSD answers from its cache).

What it renders, in order:

- Refuses another family than Debian, a URI that is not `ldaps://`, a first uid below
  1000 and a slot that is no PEM pair.
- `sssd`, `sssd-ldap`, `sssd-tools`, `libpam-sss`, `libnss-sss`, `ldap-utils`; the certificate and key
  under `/etc/sssd/ldap`, readable by the user SSSD runs as.
- `/etc/sssd/sssd.conf`, owned as [the release's SSSD wants it](#sssd-files-by-release),
  checked by `sssctl config-check` before it lands: the LDAP id
  and auth providers over LDAPS with the client certificate, the server verified against
  the distribution's CA bundle, `rfc2307bis` with the matching rule in chain, the
  provider's `sshPublicKey`, `min_id` (and no `max_id`: a group's number is the provider's), `auto_private_groups` (gid = uid),
  `override_homedir /home/%u`, cached credentials expiring after the offline days. Access
  is `simple` over the admitted groups, or `deny` without any. With InfoPipe readers also
  `sssd-dbus`, the readers as system users, the mail as an extra attribute, the `ifp`
  section admitting root and them, and `sssd-ifp.service`.
- The responder sockets and SSSD (restart on a changed configuration or certificate),
  the unit drop-in that waits for the network and restarts SSSD. `sssd-pam-priv.socket`
  is skipped with a note where the package ships none, as in `identity_client`.
- `/run/sshd` before the drop-ins are validated: `sshd -t` fails without it.
- `sss` after `files` for passwd, group and shadow in `nsswitch.conf`.
- `pam-auth-update` with `sss`, `mkhomedir` and the product's local-accounts profile, then
  a check of `common-session`: GDM and sshd share the stack. Where `/home` is a share,
  `mkhomedir` is disabled instead: root is squashed there, and a home made at login belongs
  to nobody.
- sshd: `AuthorizedKeysCommand sss_ssh_authorizedkeys` as `nobody`, and none for root; sshd
  takes the drop-ins through `fundament.linux.sshd_service` ([sshd](#sshd)).
- The grants as `/etc/sudoers.d/fundament-grants`, validated by `visudo -cf`.
- A probe of SSSD's online state, reported and never fatal: the cache keeps the host usable.
- The group report, after the probe, reported and never fatal. For every group the host
  admits or a grant names, one line starting `ldap_client group:` says whether the host knows
  it (`getent group`; an unknown group admits no account here, and SSSD ignores a group whose
  number lies below `min_id` without a word), what the directory holds of it
  (`ldapsearch` with the client certificate and no simple bind, the way the provider's testing
  page reads: its `gidNumber`, or that it gave none or no entry) and where that number lies
  (below `min_id`: ignored; inside the uid range: taken, a user may hold it; above: admitted). One more line says whether a search by the first
  number found is answered, with one entry or none. The directory offline, no permission to read
  groups, or no `ldapsearch` yet in a dry run before the install is one line each. It runs in a
  dry run of an installed host and reads only. The numbers of a later run are the ones to
  compare with the first.

Traps:

- The vendor's sssd example sets `ldap_tls_reqcert = never`; the role verifies the server.
- A second converge of a 26.04 member is a
  [hand check](#hand-check-a-second-converge-of-a-2604-directory-member).
- `simple` access with no group admits everyone, so an empty list renders `deny`.
- The provider's client needs "verify user credentials", "read user information" and
  "read group information" for every unit it serves; a change there takes up to a day.
- A group without a POSIX gid is skipped by SSSD: a grant's group needs one at the
  provider, which gives its groups a number itself; the model states none. In an unprivileged
  container that number is not mapped and a login whose groups include it fails
  ([../model/findings.md](model/findings.md#finding-unprivileged-directory-client)). The provider's `homeDirectory` default is no per-user path, hence the override.
- `sshPublicKey` is set through the vendor's admin API, not the console.
- Offline login works only for a user who signed in once while the directory answered.
- Root never asks SSSD: a hung responder would outlast `LoginGraceTime`.
- A suspended user is still found by LDAP search, with nothing that says suspended, and a
  key login asks for no password: what ends it is losing the admitted group or the key,
  which offboarding does before it suspends.

## identity_client

Joins a realm member and puts SSSD, PAM, krb5 and sshd in place around the join. Every
step before the SSSD plumbing is about the join: a host whose name, principal or join is
wrong stops there. The rows carry `os` (the apt families); a realm member on a family
the rows do not admit is refused at load.

Inputs bound by `bind_identity_client`: `identity_client_realm`, `_domain`, `_base_domain`, `_servers`,
`_fqdn` (the realm name, a `Refusal` without one), `_reenrol` (the host's `realm.reenrol`),
`_join_slot` (the ref as plain text), `_ca`,
`_renew_lifetime`, `_canonical_domains`, `_ifp_uids`, `_mkhomedir`, `_addresses`. Class
values: the SSSD timings `identity_client_cache_timeout`, `_refresh_interval`,
`_renew_interval`.

Order: guard; packages; the keytab: host principals none of which is the model's are a
refusal naming both, unless `_reenrol`; `hostname -f` equals the FQDN (base's hosts line
owns the name); state from the keytab and `/etc/ipa/default.conf`; uninstall on drift (a
configuration without the model's principal, a half-failed enrolment, a re-enrolment); CA file; join when not enrolled; keytab
assertion; keytab proof; PAM stacks; SSSD drop-in; nsswitch; banner; SSH client drop-in;
`sssd.conf`; SSSD and sockets; ccache contract; keys drop-ins.

Traps:

- **The join** runs behind the pipelining assert under `no_log`, through module
  `ipa_join`, once, never retried: one-time-password mode, `--ca-cert-file`, `--no-ntp`;
  no `--hostname`, `--principal`, `--force-join`, `--mkhomedir`. Success is a ticket from
  the new keytab, not the installer's exit code. The password is looked up only in the
  join task: argument validation templates every option at role entry, so a bound lookup
  would read the slot every run of a joined host.
- **Keytab proof** every run: `krb5_host_ticket` takes a ticket from the keytab. A refused
  key fails naming the way out (below); no KDC answering and a clock skew are their own
  messages and need no re-arm. Another host principal beside the model's is reported and
  left; the role never unenrols a host whose principal is in its keytab.
- **PAM** through `pam-auth-update`: the profile `fundament-localuser` puts a jump directly
  before the sss profile's `pam_sss` session line, interactive-only, since in
  `common-session-noninteractive` no `pam_sss` follows and the jump would skip the next
  module for every local account. The jumps keep local accounts off SSSD: a stopped SSSD
  leaves its socket file behind and `pam_sss` answers an error, never `user_unknown`.
  `pam-auth-update` leaves a locally modified stack alone, so the check fails naming
  `pam-auth-update --force`.
- **`sssd.conf`** is written whole, checked first with `sssctl config-check -c`, and is the
  product's: a local edit is overwritten. No `services` line, beside which the
  socket-activated responders refuse to start. `krb5_realm` comes from the input: the model
  lets the realm differ from the upper-case domain. SSSD restarts inline, not by handler.
  Its owner and mode follow [the release](#sssd-files-by-release).
  A `conf.d` snippet overrides the file, so the earlier one goes first. InfoPipe does not start
  over a login of `_ifp_uids` that does not exist, so the role creates the missing ones as system
  users before it writes the file; a host with such a reader serves it `nsAccountLock` beside the
  address. `sssd-pam-priv.socket`
  is skipped with a note where the package ships none, as in `ldap_client`.
- **ccache**: template and path are constants, since the NFS GSS upcall fixes them. The KCM
  drop-in sssd ships is overwritten with an inert body (a removed conffile comes back).
  `krb5_ccache_guard` holds `10-ccache-path` as the one setter, because MIT keeps the first
  value across included files.
- **Keys**: `03-fundament-root-keys.conf` sets `AuthorizedKeysCommand none` for root alone,
  so root's login never waits on a hung responder; everyone else takes SSSD's command. The
  effective check runs `sshd -T -C` from loopback and every own address, since another
  drop-in's `Match Address` can differ by source. sshd takes them through
  `fundament.linux.sshd_service` ([sshd](#sshd)).
- **SSH client drop-in** `50-fundament-identity.conf`, the only one the product writes:
  GSSAPI with delegation for `Host *.<domain>` and, where the realm's domain is another one,
  `*.<base domain>` (a member named on a segment's zone lies there), `CanonicalizeHostname always` (`yes` is
  skipped under the installer's `ProxyCommand`). No `ForwardAgent`.
- One dependency on SSSD remains for local accounts: `group: files sss` asks it for
  supplementary groups.

Modules: `krb5_keytab` (opens the keytab itself, following no link, and hands the
descriptor to `klist -k`), `krb5_host_ticket`, `ipa_join`, `krb5_ccache_guard`, with
`module_utils/krb5_host.py`.

### Arming and re-arming a host entry

The client never binds itself and never reads the realm admin's password. The entry must
exist and be armed with the host's one-time password, the slot `host/<h>/join-password`,
minted by phase 0 of the first converge that targets the host. `fundament.identity.freeipa_server`
does both at every converge of the directory, and binds the host into its hostgroups, so the
directory converges before its members. An entry without a keytab is armed again. After a lost
keytab or a refused key:
`ipa host-disable FQDN`, arm again, then on the host

```
ipa-client-install --uninstall --unattended
```

and converge, which joins. An already enrolled host skips the join. A site without a
directory (`backend: local`) runs no identity row, and no join slot derives.

### SSSD files by release

`ldap_client` and `identity_client` write SSSD's files as the release's SSSD takes them and its
unit leaves them at every start; written otherwise, each converge reports them changed and
restarts SSSD. The `sssd` user exists on every release below, so it decides nothing.

| Release | SSSD | Runs as, and its unit at every start | `sssd.conf` | `ldap/client.key`, `client.crt` |
|---|---|---|---|---|
| Ubuntu 26.04 | 2.12 | `sssd`; gives `/etc/sssd` to `root:sssd`, group-readable | `root:sssd` 0640 | `root:sssd` 0640 |
| Debian 13 | 2.10 | `root`; gives `/etc/sssd` to `root:root`, group-readable | `root:root` 0640 | `root:root` 0640 |
| Ubuntu 22.04 and 24.04, Debian 12 | 2.6 to 2.9 | `root`; leaves the files. 2.9 refuses an `sssd.conf` that is not `root:root` 0600 | `root:root` 0600 | `root:root` 0640 |

Read in the packages' units and, for 2.9, 2.10 and 2.12, in the sources' permission check; no
SSSD of these releases was run.

### Hand check: a second converge of a 26.04 directory member

Property `a_second_converge_changes_nothing`, for an `ubuntu-26.04-server` host that is a
directory member (a realm member, or an `ldap_client` host of a hosted directory); nothing of
this runs in CI. It holds for the commit it was run at. In the site checkout on the controller,
with `H` the host:

1. `fundament converge --limit H`: the recap of `H` shows `failed=0`.
2. On `H` as root: `systemctl show -p ActiveEnterTimestampMonotonic sssd.service`; note the
   number.
3. `fundament converge --limit H` again: the recap of `H` shows `changed=0` and `failed=0`.
4. On `H` as root, the command of step 2: the same number, SSSD was not restarted.
5. On `H` as root: `stat -c '%U:%G %a %n' /etc/sssd/sssd.conf` prints `root:sssd 640`; on an
   `ldap_client` host the same for `/etc/sssd/ldap/client.key`.
   `readlink -f /usr/sbin/visudo` prints `/usr/sbin/visudo.ws`, and `sudo -l -U <a login a
   grant names>` lists the grant.

Record: the property, the date, the commit, the host, its OS and backend, the result.

## login_gate

Asks a person logging in over SSH for a key and the directory password, or a delegated
ticket, and skips the password while the ticket comes from a recent authentication. Root,
the host's command accounts and the unattended accounts log in by key alone.

Inputs bound by `bind_login_gate`: `login_gate_realm`, `_max_authtime_age`
(`reauth_after`, else `max_life`), `_renewable_lifetime`, `_pubkey_only` (derived, root
first), `_kit_prefix`, `_addresses`. Class value: `login_gate_enabled`.

Order, enabled: guard; settings; then in a block `05-` is staged under a name sshd's glob
does not read, checked against a probe configuration (`sshd -T -C` for every exempt login
and the probe, from loopback and each own address), the reload marker put down, the checked
file renamed into place. `rescue`: the PAM line out, `05-` removed, the role fails naming
the likely cause. Then test and reload, inline, through `fundament.linux.sshd_service`
([sshd](#sshd)); last the PAM line
`auth [success=done default=ignore] pam_exec.so quiet <prefix>/current/venv/bin/python -I -m fundament_host.identity.gate`
before `@include common-auth`. Then a previous gate goes: the files of the
product's list (`05-ipa-mfa.conf`, `/usr/local/sbin/pam-check-tgt.py`, `.sh`, the PAM block
marked `pam-check-tgt`) and the site's `login_gate_previous_dropins`, `_files`,
`_pam_markers`: its marked block and any `pam_exec` line running one of its files leave
`/etc/pam.d/sshd` first, then its drop-ins with `sshd -t` and a reload, then its files. A
dry run lists both gates and what goes. Disabled: PAM line first, then the drop-in; a
previous gate is left alone.

Traps:

- The reload marker `/var/lib/fundament/login-gate.reload-pending`: a run that wrote `05-`
  and stopped before its reload would leave the running sshd on the old drop-in, and the
  next run, finding `05-` unchanged, would not reload. A leftover marker means the last run
  did not reload.
- An sshd before OpenSSH 8.9 mis-scopes a `Match` in an included file: the effective check
  runs on the host's own sshd and the rescue removes `05-`; the host keeps the join without
  a gate.
- No handler for the reload: the gate's success would stand for the password until a queued
  handler ran. The task is `fundament.linux.sshd_service`, which tests the configuration
  first; a Debian sshd still on `ssh.socket` is moved to `ssh.service` there instead of reloaded.
- The PAM control makes every failure, a missing kit included, only add a prompt: the gate
  can refuse a shortcut, never a login.

The program `fundament_host.identity.gate` reads the canonical ccache itself, no child. The
login time is the earlier of `authtime` and `renew_till - renewable_lifetime`, so a KDC
granting a longer window never makes an old login recent. Exit 0 only for a login younger
than the age. A cache the user does not own or another may write declines, and so does a
cache the share record holds: a ticket from the shared copy is never the user's own
authentication. Not a defence against a process already running as the user.

## ticket_sync

A timer running `fundament-krb-sync` and a session hook that starts it at once when a login
brings a fresh ticket. SSSD renews only tickets it minted; a ticket delegated by `ssh -K` or
from `kinit` is renewed by nothing else, and a `krb5p` home or an onward hop fails once it
lapses.

Inputs bound by `bind_ticket_sync`: `ticket_sync_realm`, `_min_uid`, `_share` (a `/home`
share with `sec` `krb5i` or `krb5p`), `_kit_prefix`. Class values: `ticket_sync_enabled`,
`_share_enabled` (off where internal hosts are not reached through a bastion: a password typed
at any internal login would spare the bastion's prompt), `_renew`, `_sweep`, `_renew_before`,
`_interval`, `_margin`, `_share_timeout`, `_start_timeout`.

Traps:

- The unit has no `PrivateTmp`: the ccaches are the host's `/tmp`.
- The hook is a `pam-auth-update` profile, additional, interactive-only, priority 0, so it
  sorts last; it exits 0 always. Disabled: the hook out first, or a login starts a unit
  about to go.
- Plain `krb5` authenticates the mount but not the data, so such a home shares no ticket.
- The class `directory-client` watches the unit (`SystemdServiceFailed`): a crash, a settings
  error or the start timeout, not a user whose renewal failed (those are journal lines only), and
  not a timer that stopped. The unit is a oneshot: `inactive` between runs, `failed` until the
  next run succeeds. Disabled, the role resets a held `failed`.

The program's root pass, one per tick: removes a `krb5cc_<uid>` name the uid does not own
(a user cannot replace another owner's file in sticky `/tmp`); renews each ticket of the
user's principal in place, bounded per uid; runs the user step once per uid as that user
(the first timeout is taken as the home server hanging, the rest run without `--share`);
sweeps expired delegated ccaches no process names. It never touches anything under a home:
root is squashed there. Every child goes through `process.run` with a deadline.

The user step picks the freshest ticket of the principal, highest `(authtime, renew_till,
endtime)`, writes it into older local ccaches, then with `--share` the same with
`.fundament-krb-sync/tgt` in the passwd home, on NFS only. A write replaces a live ticket only
with one ranking higher that lives past the next tick plus `margin`, never crosses principals,
and is an exclusive create plus rename, so every `KRB5CCNAME` stays valid.

The reader `ccache` is the product's own: `klist` never prints `authtime`, which a renewal
leaves alone, and no Linux wheel of the MIT bindings exists for the kit.

The share record, one file per uid under `/var/lib/fundament/krb-sync`, is how the gate
refuses a share-sourced ticket: a `pending` line while a step runs and the sha256 of each
canonical content a step wrote. A record that cannot be written means the step does not run;
a leftover `pending` marks the canonical share-sourced; a renewal carries the record. A record
that is a link, not root's or malformed makes the gate refuse every cache of the uid until an
operator removed it (`KRB-SYNC-RECORD-UNREADABLE`).

## user_scratch

A per-user scratch tree `/var/tmp/<user>` on the local disk, and the session's cache
variables pointed into it, so a network home carries the user's data only: the same path on
every host, unshared, not backed up, swept by the stock tmpfiles rule for `/var/tmp` and made
again at the next session.

Predicate `network_homes`: a converged host that mounts a share at `/home` or below it
(`home_mounts`, the same query that turns off `identity_client`'s home creation) which
another host serves. A host whose homes are its own disk, or a share's own server, gets
nothing. No binding: the inputs are mechanism. `user_scratch_environment` maps each variable
to a path below the tree (default `XDG_CACHE_HOME`, `XDG_STATE_HOME`, `CARGO_HOME`, `GOPATH`,
`GOCACHE`, `PYTHONUSERBASE`, `npm_config_cache`, `VSCODE_AGENT_FOLDER`; `XDG_CONFIG_HOME`
and `XDG_DATA_HOME` stay in the home, they follow the user); `user_scratch_path_variables`
whose `bin` a login shell appends to PATH. An empty environment makes the tree's root alone:
the cloud node bake includes the role so (`doc/cloud.md`).

The hook, `/usr/local/sbin/fundament-user-scratch`, runs as root at session open
(`pam_exec`, `type=open_session`) with the environment's paths as arguments, so the tree and
the variables never drift; `pam_env` reads `/etc/security/fundament-user-scratch.conf`
(`DEFAULT=/var/tmp/@{PAM_USER}/<path>`). Both lines are the pam-auth-update profile
`fundament-user-scratch`, additional, interactive-only, priority 0; the role refuses a stack
that does not hold exactly those lines.

A site with a scratch area on the NAS ([storage.md#nfs_scratch](storage.md#nfs_scratch)) keeps
this local tree for what is per host and sets `user_scratch_environment` to taste; which tool
state goes to the NAS is the site's configuration.

Traps:

- `/var/tmp` is 1777: anyone can create `<victim>` before the victim's first login, or plant a
  symlink, and the month-long sweep reopens that window. The hook opens every component with
  `O_NOFOLLOW` through a directory descriptor, chowns only what it created, renames anything
  of the wrong type, owner or a group/other-writable mode into
  `/var/lib/fundament-user-scratch/stale` (root-only, outside `/var/tmp`, kept a week by its
  tmpfiles rule) and logs it to the auth facility; an owner's own open directory is tightened
  to 0700.
- The hook is on the distribution's python3, never the kit: the variables point at the tree
  whether or not the hook ran, and an environment under the kit is one more thing that can be
  absent at login. Both lines are `optional`: a missing interpreter never refuses a login.
- Not covered: tools that hard-code `~/.cache` or `~/.cargo` and ignore the variables, and a
  desktop editor's derived state under `~/.config`. No variable reaches those; a site that
  wants them local links them per user itself, as the user, inside the tree.

## sshd

sshd in the form Debian's package installs: `ssh.service` enabled and running, `ssh.socket`
disabled and stopped. One mechanism, the module `fundament.linux.sshd_service`, makes sshd load a
changed configuration for every role: the handlers of `ssh_host_key`, `admin_keys`, `ldap_client`,
`identity_client`, `ssh_server`, `ssh_host_cert` and `fundament.observability.pull_source`, and the inline steps of `login_gate` and
`fundament.cloud.cloud_node_image`. A module and not a shared tasks file: ansible-core refuses
`include_role` as a handler. The row `fundament.linux.sshd` (phase `access`, first) runs it with
`reload: false`, so a host's first converge fixes the form even when no configuration changes.

What the module does, in order:

- `/usr/sbin/sshd -t`. A configuration it refuses fails the task; nothing is stopped, moved or
  reloaded, so a broken file never takes the listener.
- On Debian, where `ssh.socket` is enabled or active: `systemctl disable --now ssh.socket`,
  `systemctl enable ssh.service`, `systemctl restart ssh.service`. The service then binds port 22
  itself. Open sessions stay (`KillMode=process`), the run's own master connection among them.
  The task reports changed and warns `sshd moved from socket activation (ssh.socket) to
  ssh.service`. A step that fails puts the socket back (`enable --now`) and fails the task; a
  socket active again after the move fails it naming the socket.
- Otherwise, with `reload: true`, `systemctl reload-or-restart` on `ssh.service` (Debian, Ubuntu)
  or `sshd.service` (RHEL family): a reload, or a start of a stopped service.
- A dry run reads the socket's state and reports what the real run does (the move as a warning
  `check mode: the real run moves sshd ...`); it tests and changes nothing.

Why: where `ssh.socket` (`Accept=no`) is on, systemd hands its listening socket to `ssh.service`.
A reload sends SIGHUP; openssh 10.0 re-executes itself, finds no socket (`fatal: Cannot bind any
address`), exits 255, and the unit does not restart on 255 (Debian bug 1128329). Debian's package
enables only `ssh.service`; a container from the Proxmox Debian 13 template also has `ssh.socket`
enabled by the distribution presets.

Families: the row runs on every managed host of `base` and moves only a Debian host. Ubuntu's
package runs sshd on `ssh.socket` by design (22.10 and later) and keeps it; its sshd is reloaded
as before. The RHEL family's `sshd.socket` (`Accept=yes`, `Conflicts=sshd.service`) is off in its
presets and is not read.

Traps: a unit or drop-in that requires `ssh.socket` (an upgraded Ubuntu's `00-socket.conf` is
one) brings the socket back with the service; on Debian the module then fails rather than report a
move that did not hold. `sshd -t` needs `/run/sshd`, which only a started sshd creates: the row
creates it, for a container reached through its node whose socket never started the service.

### Hand check: sshd on its service

Prepared, run by the operator on a real site, recorded with property, date, commit,
environment and result (valid for that commit only). The property:
`sshd_runs_as_the_service_never_on_the_socket`. From the site checkout:

1. A Debian 13 container `S` created from the Proxmox template, not yet converged, its half
   committed. On `S` (`pct exec <vmid> -- ...` on its node): `systemctl is-enabled ssh.socket`
   prints `enabled`.
2. `fundament converge --limit S`. Expect the task `Move sshd off systemd's socket to its
   service` changed, with the warning `sshd moved from socket activation (ssh.socket) to
   ssh.service`, every handler `...: check and reload sshd` ok or changed, and no failed or
   unreachable host.
3. On `S`: `systemctl is-enabled ssh.socket` prints `disabled`, `systemctl is-active ssh.socket`
   prints `inactive`, `systemctl is-enabled ssh.service` prints `enabled`, and `ss -ltnp 'sport =
   :22'` lists port 22 owned by `sshd` alone (`users:(("sshd",...))`, no `systemd`).
4. On the controller: `ssh-keyscan -t ed25519 S | ssh-keygen -lf -` and `ssh-keygen -lf
   public/host/S/ssh-host-key.pub` print the same SHA256: the listener presents the slot key.
5. `fundament converge --limit S` again: the move task ok, unchanged, and no failed task.

## ssh_host_key

The host presents the key of its slot `host/<host>/ssh-host-key`, so the committed public half
that the run's known hosts, a cluster's known_hosts and the broker's site file pin is true by
construction. Binding `bind_ssh_host_key`: the slot ref (a pointer resolved) and the committed
half, refused while it is missing or not Ed25519.

- The private half goes to `/etc/ssh/ssh_host_ed25519_key` (root, 0600) through
  `fundament.core.secret_file`, the one task that holds it: the action compares a keyed digest
  under a fresh nonce, writes only on a difference and returns no content, so no task, log or
  diff shows the key.
- The `.pub` beside it is written from the bound half.
- When the key changed, `/etc/ssh/ssh_host_ed25519_key-cert.pub` is removed: it names the old
  key, and `ssh_host_cert` (phase `harden`, same run) then signs the new one.
- The drop-in `02-host-key.conf` holds the one `HostKey`, validated with `sshd -t -f`;
  `sshd -T` must then list this key only, else the role fails naming the others.
- sshd loads the key by handler, `fundament.linux.sshd_service` ([sshd](#sshd)): a full
  `sshd -t`, then a reload, which re-executes the listener. The listener holds the host keys in
  memory and hands them to every session, so the new key counts only after it. Open sessions
  stay, the run's own master connection among them (`ControlPersist`); a new connection
  verifies against the seed, which holds the half.
- A dry run reports the pending switch (`host key switch pending`) and skips the validation.
- On a directory site the role publishes nothing: the directory's converge sets the host's entry
  to the half ([identity.md#freeipa_server](identity.md#freeipa_server)).

From no half to delivered: `fundament check` prints a host without a committed half
([model/findings.md#finding-host-key-half-missing](model/findings.md#finding-host-key-half-missing)).
`fundament secret init host/<host>/ssh-host-key` writes
`public/host/<host>/ssh-host-key.pub` into the checkout (a converge targeting the host does
the same in its secret gate, unless a refused input stops the run first); when init says the
ref exists, the store holds the key without its half: `fundament secret rm
host/<host>/ssh-host-key`, then init. Commit the file. The next converge of the host reads
`carried-pre-delivery`, installs the key, and the run after reads `half`.

Families: the row runs on `debian`, `ubuntu` and `rhel` (Debian 12+, Ubuntu 22.04+, RHEL 9,
whose stock `sshd_config` includes `sshd_config.d`); a host of another family, whose `like` is none of them either,
is refused at load by the row's `os` list. The role refuses a stock file without that
`Include` before the key moves.

What is decided: every managed host with a committed half switches to its slot's key at its next
converge; a guest whose live key was adopted into its slot (`put --from-file`) keeps it, and the
role changes nothing there; key files of other types stay on the host.

At birth, only a container gets the key: when its node's run creates it and the site holds its
committed half, `lxc_container` or `incus_container` places the slot key in it through the node
([virt.md#lxc_container](virt.md#lxc_container)), so its first contact reads `half` and this role
finds the key in place. The node only reads that key: its run never makes it, so the half is made
and committed before the node's run (`fundament secret init host/<guest>/ssh-host-key`). A
VM, a machine and a PXE install are born with their own key and keep the first-use or `--rekey`
path: they switch at their first converge with a committed half, and a reinstall costs one
out-of-band fingerprint check and one `--rekey` run.

Traps: Ed25519 only. The host's RSA and ECDSA key files stay on disk untouched; sshd no longer
presents them, so a client pinned on one of those lines sees a changed key, and everyone who
reached the host by hand sees its key change once. A host reinstalled presents a key that is
neither its half nor its carried line: [converge/index.md#host-keys](converge/index.md#host-keys)
(`--rekey`).

### Hand check

Prepared, run by the operator on a real site, recorded with property, date, commit,
environment and result (valid for that commit only). From the site checkout:

1. One existing managed guest with a committed half, `G`:
   `fundament converge --limit G`. Expect the report line `host key accepted for G: the
   line carried for it (its pre-delivery key; ...)` and `host key delivery pending ...: G`, the
   task `Install the host key from its slot` changed, and no unreachable host after it.
2. On `G` (console or ssh): `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`; on the
   controller: `ssh-keygen -lf public/host/G/ssh-host-key.pub`. Expect the same SHA256.
3. `fundament converge --limit G` again. Expect `host key accepted for G: its public half`,
   no change in `ssh_host_key`, and no line for `G` left in `<state>/known_hosts`.
4. Reinstall `G` the way the site installs it. `fundament converge --limit G`: expect exit 3,
   `G presented SHA256:...`. Check that fingerprint on the console, then
   `fundament converge --limit G --rekey G`: expect `host key accepted for G: the key it
   presented, for this run only (--rekey)`, exit 0; then step 3 again.
5. A host `C` converged after step 1's switch: `ssh-keygen -Lf
   /etc/ssh/ssh_host_ed25519_key-cert.pub` on `C` names the new key's fingerprint
   (`ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`), issued in the same run.
6. The guest of the `player` service: its converge passes `Refuse a host whose live host key is
   not the committed half` with no import before it.
7. A container born with its slot key: a new container guest `N` of a Proxmox node `P`, absent
   on `P`, that the controller reaches by ssh (not through `pct`), with no line for `N` in
   `<state>/known_hosts`. `fundament secret init host/N/ssh-host-key`, commit
   `public/host/N/ssh-host-key.pub`, then `fundament converge --limit P`: expect the task
   `Give N its slot's host key at birth` to run (`Push the slot key into N` changed) and no
   `fundament-ct-key.*` directory left under `/run` on `P`. On `P`: `pct exec <vmid of N> --
   ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub`; on the controller: `ssh-keygen -lf
   public/host/N/ssh-host-key.pub`. Expect the same SHA256. Then `fundament converge --limit
   N`: expect `host key accepted for N: its public half` (no `refused`, no `--rekey`), and in
   `ssh_host_key` no change to `Install the host key from its slot`.
8. A guest before its switch whose `ssh.socket` was enabled: [sshd's hand check](#hand-check-sshd-on-its-service).

## ssh_host_cert

Every converged host's ed25519 host key in a site's load (predicate `site_ca`; a part of a
site has no CA, [model/part.md#no-ca](model/part.md#no-ca)), signed by the site's SSH CA on the
controller (`fundament.core.site_ca_sign`), installed as `/etc/ssh/ssh_host_ed25519_key-cert.pub`, and the
drop-in `10-host-certificate.conf` naming it.
Principals: the model name and every name resolving to the host, no BMC name, and the host's
public names after them (`bindings.ca_names`). A client appends `public/site/ca/ssh.pub`, the line
`@cert-authority * <key>`, to its `known_hosts`, narrowing the pattern if it wants; the
converge's own host key pinning is unchanged.

Traps: renewal only at converge, within `ssh_host_cert_renew_days`; a lapsed certificate, or a
name the client typed that is no principal, falls back to the plain host key. The drop-in is
validated with `sshd -t` after the certificate is written; sshd loads both through
`fundament.linux.sshd_service` ([sshd](#sshd)).

## host_tls

A host's TLS certificate for its own DNS name from the site's authority, for every service on the
host that listens with TLS and every client that must verify it. Turned on by the class
`tls-host` (per host: give the host the class; per class: a site class implies it), on every
end of an `xprtsec` share, whose tlshd presents it ([storage.md#nfs_tls](storage.md#nfs_tls)),
and on every provider of an approval service, whose unit takes the key by systemd
`LoadCredential=` ([model/approvals.md#tls-from-the-site-ca](model/approvals.md#tls-from-the-site-ca)),
and on an IKEv2 responder, whose server certificate it is.
Predicate `host_tls`, binding `bind_host_tls`.

| File | Owner, mode | What |
|---|---|---|
| `/etc/fundament/tls/host.key` | `root:<host_tls_group>` 0640 | P-256, made on the host, never leaves it |
| `/etc/fundament/tls/host.pem` | `root:root` 0644 | the certificate, server and client usage, subject the host's DNS name |
| `/etc/fundament/tls/ca.pem` | `root:root` 0644 | the site root alone (`public/site/ca/x509.pub`), what a client verifies the host's listeners by |

On an NFS end, tlshd would take the system trust store in place of a missing `ca.pem`, so its
unit sees no such store and does not start without the file
([storage.md#nfs_tls](storage.md#nfs_tls)).

The certificate is signed on the controller (`fundament.core.site_ca_sign`) and signed again
by a converge within `host_tls_renew_days`; no host renews without one. `fundament-cert-expiry`
watches it and alerts at 21 and 7 days ([observability.md](observability.md)), since a service
does not judge its own certificate's dates.

A service reads the pair as files, its account a member of `host_tls_group` (default
`fundament-tls`, a system group the role makes; the service's role adds the account), or takes it
by systemd `LoadCredential=`, which copies the key at the unit's start. A service that re-reads
the files on its own needs nothing on renewal. One that reads them only at start, or takes the
key as a credential, is restarted on a new pair: `tlshd.service` on an NFS end by this role's
handler (`host_tls_reload`, `systemctl try-restart`); a unit whose role checks its files before
every restart, `page.service` and `p-layer-agents.service` on an approval service's provider, by
that role, which later in the run finds the pair newer than the unit's start and notifies its own
chain, so the unit restarts once and never onto files the check refuses
([model/approvals.md#tls-from-the-site-ca](model/approvals.md#tls-from-the-site-ca)).

Refusals, not half values: `host_tls_names` on a `tls-host` or an approval service's provider
without a DNS name (an NFS end without one keeps its model name as subject).

Traps: a converge that `--tags` limits to this role renews the pair and leaves a unit another
role restarts on the old one until a run includes that role.

## package_lists

The apt package lists, refreshed before the first role of a run in a check run too: the one thing
a check run changes on a host
([adr/check-run-refreshes-the-package-lists-and-nothing-else.md](adr/check-run-refreshes-the-package-lists-and-nothing-else.md),
[converge/index.md#the-package-lists](converge/index.md#the-package-lists)). The module
`apt_lists` runs `apt-get update --error-on=any` where the host holds no list or its last
successful refresh is older than an hour, and writes apt's `update-success-stamp` after one that
succeeded. Not `ansible.builtin.apt`: it installs `python3-apt` where that is missing, and a
refresh that leaves one source unreached would pass for done. A failed update leaves the lists
directory new, so only the stamp, never the directory's age, says a refresh succeeded. Proxmox's
enterprise archive (`https://enterprise.proxmox.com/`), which a fresh node has enabled and
refuses, is a warning, not a failure. Changed where a list differs afterwards; a check run
reports it unchanged and says it refreshed. No input. No role that runs before
`proxmox` asks apt for the lists itself: the play's refresh serves them, and a role's own
`update_cache` fails a fresh Proxmox node's first converge on the enterprise archive that `proxmox`
has yet to disable. Later roles may pass `cache_valid_time`, which the play's refresh already
satisfies. The one exception is `base`, whose sources changed and whose lists are therefore stale: it
refreshes through `apt_lists` with `max_age: 0`, which tolerates that archive.

## apt_source

One mechanism for every product apt repository: a role that adds one includes
`fundament.linux.apt_source` with the repository (`apt_source_name`, `_uris`, `_suites`,
`_components`, `_architectures`, and `_key_url` or a packaged `_keyring`; `_key_sha256` pins the key's text: a different key is refused before it is written, and without it the run warns that the key is fetched unchecked). It reads
`/etc/apt/sources.list` and every `.list` and `.sources` under `sources.list.d` in both formats
(`apt_sources`, states `plan` and `claim`), matching by URI and suite, never by file name:

1. An entry it cannot drop alone (a link, a deb822 stanza that also names another URI or suite)
   with another `Signed-By` than the product's is refused, naming both files, before anything is
   written; with the same key it is kept and reported (apt warns about the duplicate).
2. `<name>.sources` is written with `deb822_repository`, the key under `/etc/apt/keyrings`.
3. Then every other file holding only the repository is removed, its line is commented out or its
   stanza set `Enabled: no` in a file holding others (`sources.list` is edited, never removed),
   and a keyring only a removed file named goes, unless a package owns it.

The dry run reports every file (`--diff` shows the text) and installs nothing; on a host without
python3-debian and python3-apt it says the real run installs them first. The cache refreshes when
anything changed; `apt_source_changed` is the caller's guard for its install. The key is fetched as
text (`uri`, in a dry run too) and written with `copy`, which compares it: `get_url` in check mode
sends a HEAD only and reported a changed key, and so a cache refresh, on every converged host. Callers: `mesh_peer`,
`proxmox` (pve and ceph; the free sources, or the enterprise ones where the host states a subscription),
`proxmox_install`, `incus_host`, `step_ca`, `grafana`, `loki`, `promtail`, `meshcentral`, `developer`, `gnome_desktop`. `base` keeps its own
path through the same module (`inspect`, `convert`): the distribution's sources are matched by
archive pattern, since a mirror replaces the URI.

## release_archive

One checksummed release archive on the host, for a role that installs from one: the caller
includes `fundament.linux.release_archive` with `release_archive_release` (exactly one of a
controller `path` and an https `url`, and the `sha256`) and the members it takes
(`release_archive_members`). It refuses a malformed release, copies or fetches the archive into
`/usr/local/lib/releases` (`release_archive_root`), checks the sha256 on the host, unpacks it once into the directory named
like the archive (`BUILD-INFO` marks it unpacked) and refuses an archive without the members.
`tasks_from: refuse` is the shape check alone, for a caller that refuses before anything else.
It sets `release_archive_new` and `release_archive_unpacked`; the caller copies from that
directory with its own handlers and guards those copies in check mode while the archive is new.
Two roles on one host taking one archive share the copy and the unpack. With
`release_archive_via_controller` the host never opens the `url`: the controller fetches it
([core.md#controller_release](core.md#controller_release)), only where the host lacks the
pinned archive, and the host takes a copy. Callers: `approval_broker`, `porter`, `player`, `place`,
`vuln_scan`, and `backup` (through the controller).

## resolver_file

The host's `/etc/resolv.conf` from the model: `resolver_file_servers` and `_search`,
one template. Included by `fundament.virt.proxmox` where the node's resolver owner is the product,
and by `fundament.network.mesh_peer` after the client's DNS switch, whose `netbird down` puts the
pre-mesh file back; the two writes render the same bytes, so a run ends with the model's file
and the next changes nothing. Where `systemd-resolved` is installed the role stops and masks it,
so glibc asks the file's servers in order (resolved keeps one server of a file until it fails and
would answer a private name with the public NXDOMAIN); a host that routes by domain through
resolved (`split_dns`) never includes this role. Where the host's resolver is the mesh nobody
includes it (`resolver_owner`).

## site_role

Stages one site role on its host and starts `ansible-playbook -c local` there, with the host's
own `ansible-core`, so the role's Jinja and modules run on the host, never in the controller
process that holds the store. What a site role may hold:
[model/site-roles.md](model/site-roles.md). No profile names this role and the load refuses a
row that does. Its inputs are bound to the outer loop's `fundament_row`, never `item`, so a
looped task here or in any role cannot shadow them.

Inputs: `site_role_name`, `site_role_source`, `site_role_params` (from `converge.yml`),
`site_role_stage`, `site_role_log` (role defaults), `site_role_target` (empty; set by the
playbook `linux.site_roles`).

With `site_role_target` the host is a play target's carrier and the inner run reaches the
target over ssh ([model/site-roles.md#on-a-play-target](model/site-roles.md#on-a-play-target)):
after the params the stage gets the carrier key (`fundament.core.secret_file`, 0600 root), the
target's host-key lines (`known_hosts`, the lines of the runner's seed file for the target), an
`ssh_config` (`HostName`, `User`, `HostKeyAlias`, the staged key, `IdentityAgent none`,
`ForwardAgent no`, strict on the staged lines) and `connection.yml` (the become password where the
login asks for one, through `fundament.core.site_params`). `ansible.cfg` adds `ssh_args = -F
<stage>/ssh_config`, pipelining (off where the login says `requiretty: true`) and `become` as
the login says; the inner run is `-i "<target>,"
-c ssh -e @params.yml -e @connection.yml`.

Order: assert the source's shape (an empty source would make the copy walk the controller
from `/`); install `ansible-core`, without recommends; a fresh stage, 0700; copy the one role
with `decrypt: false`, its params through `fundament.core.site_params`, which resolves its
secrets ([model/site-roles.md#values-from-the-model](model/site-roles.md#values-from-the-model));
`ansible.cfg` and `play.yml` from product templates; touch
the log 0600; the inner run with `-i "<host>,"`, `-c local`, `-e @params.yml`, `--check` under
the outer check mode; in `always`, the stage removed.

Traps:

- The inner configuration is for reproducibility, no boundary, the role being root on its host:
  `collections_path` a directory that never exists, `ansible.builtin` only.
- Params: `targets.write_site_params` writes one top-level variable per option; strings carry
  `!unsafe` recursively, while ints, bools and nulls stay plain, because `ansible-core` before
  2.19 turns an int under the tag into a string, which argument specs refuse.
- `changed` comes from the `changed=` count after the last `PLAY RECAP`, never a search of the
  output: a role can print `changed=1`.
- Under the outer run's diff mode (every converge, a play with `--check` or `--diff`) the inner
  configuration sets `[diff] always`, and the converge's output shows the inner run's changed,
  failed and `debug` tasks with their differences
  ([converge/index.md#the-output](converge/index.md#the-output)). Not for a role with a secret
  option: no test holds a site role's tasks to `no_log`, so no difference is computed, no inner
  `debug` task is shown, and the inner play's line says
  `no diff and no debug task shown since it takes secrets`. A role that reads a secret on its
  host and writes or prints it marks that task `no_log`: its difference or message reaches the
  controller's terminal and `ansible.log`.
- A site role can replace the host's Python, so later product tasks on that host return what it
  chooses. The child's setting keeps a forged fact from outranking an inventory variable.
- `--tags` selects the role whole; no tags go to the inner run. A `hub_only` host runs no site role.
- `site_role_log` grows without rotation; a site rotates it from a role of its own.
- In check mode with the package missing the role reports `not evaluated` and stops.
- On a play target: Python on the target, the carrier's `ansible-core` for the target's
  modules; pipelining fails where the target's sudo sets `requiretty`, so the target's `login`
  says `requiretty: true` and the inner run does not pipeline for it: ssh then takes a tty
  (`use_tty`, on by default) and each task leaves its module and arguments in the login user's
  temporary directory for its length
  ([model/site-roles.md#on-a-play-target](model/site-roles.md#on-a-play-target)).

## What a site provides

- `public/site/automation-key.pub`, committed: `fundament secret init site/automation-key` or
  the import of the key the hosts trust writes it. Without it every target is refused.
- `site.yml`: `timezone`, `locale`, `mirrors` per family.
- `public/site/ca/ssh.pub` and `x509.pub`, the site CA's halves, committed after the gate or
  `fundament secret init` wrote them: every host's SSH host certificate is the site CA's.
- An `ntp` service the hosts reach, with `upstream` on its providers.
- `maintenance.yml` windows; `kernel_hold` on a host whose board needs it.
- The `admin-sources` group in `policy.yml`, including the controller's source.
- Persons with `root` and their keys. Hardware rows: `consoles`, `tpm`, `wol`.
- `kernel:` blocks where a host's kernel or line differs from the distribution's ([boot](#boot)).
- A class with `encrypted` and its `disk-passphrase` slot; `shared_slots` for one fleet value.
- On a class whose `base_hosts_loopback` is false: each host's attachment on its cluster's link
  segment or a zoned segment.
- On a directory site: the realm in `identity.yml`; `public/realm-ca.pem`, committed; a realm name
  for every realm member and directory server, derived or a host's `realm: {name}`, and
  `realm: {reenrol: true}` where a host is to be enrolled anew under the model's name; access rules naming every member's class; accounts
  flagged `unattended` for directory accounts a program logs in with by key; for a shared ticket,
  a share at `/home` with `sec` `krb5i` or `krb5p`.
- On hosts already managed: import the key root trusts and the disk passphrase before the first
  converge, and commit the public file:

  ```
  fundament secret put site/automation-key --from-file KEYFILE
  fundament secret put site/disk-passphrase --from-file PASSFILE
  ```

  A per-host value goes to `host/<host>/disk-passphrase`. The key must be an unencrypted OpenSSH
  private key.

### The ported host roles

One row per input a site sets; the role default applies where a row is left unset.

| Input | Set in | What it is |
|---|---|---|
| Flows to each host's ssh service and other ports | `policy.yml` `flows` | `ufw_base_rules` derives from them (bound). `ufw_base` refuses to enable without a NIC-wide port 22 rule or an all-ports rule, and deletes the rules it marked that the flows no longer state (its README) |
| `ufw_base_enabled` (bool, default true) | class or host | Enable the firewall; false applies the rules and leaves it off, and the load reports each class or host that sets it (doc/model/policy.md, The firewall on the endpoints) |
| Group `ssh-forwarding-open` | `policy.yml` `groups` | Segments whose sessions keep `-R`; absent, no host writes the Match block |
| Group `ssh-forwarding-closed` | `policy.yml` `groups` | Segments or hosts negated out of the open set; hosts of class `bastion` are negated without being listed |
| Class `bastion` on the jump hosts | `hosts/<name>.yml` | Their addresses become `ssh_server_boundary_sources` (bound), pinned to one session |
| `ssh_server_max_sessions` (int, default 1) | class (`managed` for the fleet) | Global MaxSessions |
| `ssh_server_x11_forwarding` (bool, default false) | class | Hands X11 back to the open sources |
| `ssh_server_boundary_extra` (list, default empty) | class | Match Address terms pinned to one session beyond the bastions |
| `ssh_server_allow_groups` (list, default empty) | host | sshd AllowGroups, a backstop under the directory's access rules; must hold `root` |
| Jobs | `jobs.yml` | `monitored_job_jobs` derives from them (bound); the row runs where a host has a job |
| `app_updates_enabled` (bool, default true) | class or host | Install the update timer |
| `udev_rules_files` (map, default empty) | class or hardware row | Rule file name to its content; no file ships with the product |
| `base_packages_extra` (list, default empty) | class | Packages beside `base`'s CLI set; the product adds none. A package that exists in one family only is the site's to leave out of a class that has hosts of the other |
| Slots `host/<host>/dkms-mok-key`, `dkms-mok-cert` (class `workstation`) | store, `shared_slots` to one site value; a class's `shared_slots` gives its hosts another, as [hosts without the directory client](model/secrets.md#pointers) take | The MOK private key and certificate, both PEM; gate stop, so a workstation's converge stops until they exist. Convert a DER certificate first: `openssl x509 -inform DER -in <file> -outform PEM` |
| Slot `host/<host>/mok-enroll-password` (class `workstation`) | store | MokManager's one-time password, read by `mok_enroll`; generated per host unless `shared_slots` points it at one value |
| `dkms_signing_enroll` (bool, default true) | hardware row | Import the key at enrolment |
| `modules` and `dkms_module_packages` (map, default empty) | hardware row, `modules` and `params` | Per out-of-tree module the board needs, its DKMS package `{dkms, version, url, sha256, blacklist}`; `dkms_module` runs where `modules` is set (predicate `hardware_module`, class `workstation`) and installs each listed module's package after its digest check, then blacklists the in-tree driver; a listed module without a package row is a finding at load on the host |
| `login_gate_previous_dropins`, `_files`, `_pam_markers` (lists, default empty) | class | What a previous gate of the site installed beyond the product's list (`05-ipa-mfa.conf`, `pam-check-tgt.py` and `.sh`, the `pam-check-tgt` marked block): its settings file, another checker; removed once this gate is in place |
