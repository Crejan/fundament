# fundament.enroll

*Explanation.*

How a machine enters the fleet: the network boot service, the autoinstall, enrolment, the first BMC
setup and the out-of-band console. Rows, phases and predicates live in
`python/model/src/fundament_model/catalogue/profiles.yml`; the derivations in
`python/model/src/fundament_model/netboot.py`. Options of each role: `meta/argument_specs.yml`;
bound options: `meta/fundament.yml`. The image builder is the package `python/iso`.

| Role | Profile, row | Page section |
|---|---|---|
| `pxe_server` | `base`, predicate `pxe_provider`, `service` | [pxe_server](#pxe_server) |
| `meshcentral` | `base`, predicate `remote_console_provider`, `service` | [meshcentral](#meshcentral) |
| `bmc_setup` | `base`, predicate `bmc_redfish`, action row | [bmc_setup](#bmc_setup) |

| Playbook (`fundament.enroll.<name>`) | Variable | Runs on | What it does |
|---|---|---|---|
| `pxe_install` | `host` | `type_pxe` | Arms a host: its next network boot installs and wipes the disk |
| `pxe_disarm` | `host` | `type_pxe` | Removes its armed files and its per-host user-data |
| `enroll` | `host` | `type_pxe`, then the host | Disarms, names interfaces, replaces the install passphrase, binds the TPM, queues the MOK |
| `bmc_setup` | `host` | the host, every task delegated to the controller | First Redfish setup; the host needs no OS |

The order of a machine's life: `fundament discover`, `names`, `adopt`, the DHCP step,
`bmc_setup`, `pxe_install`, `fundament boot --to pxe`, the unattended install, `enroll`, a reboot
through MokManager where it applies, the converge ([The chain](#the-chain)).

The group `type_<service type>` holds a type's providers, so an action reaches the boot service
without naming it. An action row ([model/roles.md](model/roles.md#action-rows)) gives a role its
inputs on a host without the converge ever running it.

## pxe_server

dnsmasq in proxy mode beside the network's real DHCP server, its TFTP, nginx on the `http` endpoint.
The tree is `/srv/pxe`, literal: nothing about a site lives in a path.

The GRUB menu has three states by MAC, in this order: armed (a sourced `armed/<mac>.cfg`, which ends
in `boot`), known (exits to the firmware after `pxe_server_known_exit_seconds`, ESC for the menu),
unknown (the menu, then `unknown_default`). `main.yml` and `arm.yml` render the same menu from the
same bound known set, so arming a new host needs no converge of the boot service.

The boot set of a machine (`netboot.boot_set`): the interface flagged `uplink`, else the one attached
on a segment of the `pxe` service, with a bond's members; on a hypervisor also every OS port in use,
or every port where `network_managed` is false; never the BMC's. Lower case, in interface order. One
MAC on two hosts fails the binding, naming both.

Arm and disarm run on the boot service (`pxe_server_target`), with the provider's own inputs. An arm
refuses a host whose `os` no medium installs, a medium the boot service does not hold yet (converge
it first), and a host with no MAC. A disarm that removes nothing logs nothing.

The media: the `Image` rows of `kind: iso` whose `os` is of family `ubuntu`, `version` set, one per
release of that OS (`release`, as `26.04`); two rows of one release fail the binding, naming both. A
machine's medium is the row of its own `os`, so a site installs 24.04 and 26.04 machines beside each
other. The boot service holds each medium as `ubuntu-<version>-live-server-amd64.iso` and its kernel,
initrd and generic autoinstall under `<release>/`; the menu has an autoinstall and an interactive
entry of each, and the armed file of a host names its release's. Rescue and wipe boot the newest
release. The hypervisor entry: the one iso row whose OS has the variant `proxmox` (the product's
`debian-13-proxmox`); without one the entry is left out. Two of those fail the binding. A VM of an
`os` then has two candidate images and must name its own in the placement.

The autoinstall: `templates/user-data.j2` (bare metal: GPT, ESP, `/boot`, LUKS, one LVM volume) and
`user-data-vm.j2` (ESP and ext4), the profile `pxe` (reboots, `boot-order --required`) or `usb` (prints
the MACs, powers off). `files/install_finish.py` runs inside the target: `tpm-bind` and `boot-order`.
The templates take the medium's release (`ubuntu_release`): from 26.04 the install names
`clevis-dracut` and leaves out the `initramfs-tools` setting, as
[disk_encryption](linux.md#disk_encryption) does at enrolment.

Traps:

- **Proxy mode answers only an arch with a `pxe-service` line,** with no log line otherwise: x64 UEFI
  firmware sends 7 or 9, so both have one. A bare `dhcp-boot` is ignored on the proxy path.
- **HTTP Boot needs `HTTPClient` in the vendor list and option 60 echoed back.**
- **A client behind a relay never reaches the proxy.** The DHCP service of a booting segment must carry
  next-server and the boot file (`boot_files` of the `pxe` type); client-id matching off, or one MAC
  with several client-ids holds its reservation hostage. That is the DHCP converge's, not this role's.
- **`[ -f ]` on an HTTP path is false in GRUB,** so the armed file is sourced unconditionally; a
  missing one costs an error line. A CIDR in GRUB's HTTP host fails every fetch, so the address is bare.
- **A known host must never land in rescue:** `unknown_default: rescue` refuses to render while a machine
  has no known MAC and no `coverage_exempt` row. A hypervisor with an unmanaged network still needs its
  MACs recorded.
- **Every board's UART is on the menu,** derived from the hardware rows in use: GRUB drives only the
  units it is told, and the last `console=` is `/dev/console`. The LUKS prompt appears only there.
- **An armed host wipes its disk at every network boot until enrolment.** The installed host boots its
  disk first and `enroll` disarms as its first step. Under PXE `boot-order` is mandatory: a host that
  boots the network first installs again, and the TPM would unseal for whatever answered DHCP.
- **The per-host user-data holds the install passphrase and the root hash,** readable on the segment
  by anyone who knows its path until disarm: the installer cannot authenticate. Listing off, the
  directory deleted at disarm, the passphrase replaced at enrolment, no diff, no log. Accepted.
- **curtin's own bootloader install creates the `\EFI\ubuntu` entry** (`grub_device: true`); the
  late-command's `grub-install` uses `--no-nvram`. The install passphrase passes on the helper's command
  line inside the installer: weak, temporary, replaced.
- **The bare-metal user-data wipes the largest disk,** `match: {size: largest}` with
  `wipe: superblock-recursive`, and the VM layout does the same: on a host whose data disk is larger
  than its system disk that is the data disk. Look at `lsblk` in rescue before arming such a host, and
  detach or save the data first. Any release.
- **From 26.04 the initramfs is dracut's.** `clevis-initramfs` would replace it with `initramfs-tools`,
  so the user-data names `clevis-dracut`; `update-initramfs -u -k all` is dracut's own program of that
  name. Not run on a 26.04 system: the [hand check](#hand-check-install-ubuntu-2604-by-network-and-by-medium)
  settles the unlock.
- **memtest86+ 8 (26.04) ships one image,** `/boot/mt86+x64`, an EFI application that also boots as a
  Linux image. The role serves it under both names the menus use; before 8 the package has one file
  per firmware.
- **`ds=nocloud-net` is deprecated from cloud-init 24.1,** logs a notice and is still read by 26.2
  (measured); 22.04's live system needs it, so the menus keep it.
- **Armed files of the single-medium layout no longer boot:** they name `/ubuntu/vmlinuz`. A converge
  of the boot service removes that layout's files, the generic user-data with the passphrase among
  them; arm the host again.
- **The full-VG layout starves e2scrub;** `base` masks it (see [linux.md](linux.md#base)).
- **The hypervisor ISO is keyed on the file,** so a new version keeps the old kernel until the file goes;
  the Ubuntu path has a stamp per point release in each release's directory and room for every
  medium it serves (about 3 GB each). The ISO of a point release no row names goes before the new
  one arrives. Proxmox and memtest do not boot under Secure Boot; their labels say so. The legacy BIOS
  iPXE menu has no armed state.

## The image builder

`fundament iso build [--site DIR] [--layout bare-metal|vm] [--keyboard us] [--release 26.04]`, also `fundament-iso` in a
checkout's environment (the tool `make install` installs has `fundament iso` only; the site as every
verb takes it, [converge/index.md#the-commands](converge/index.md#the-commands)): the medium's ISO
(cached in `FUNDAMENT_ISO_DIR`, default `~/Downloads`, sha256 checked where the row has one) with a `nocloud` directory and a patched `grub.cfg`, every boot structure kept by xorriso's replay,
into `FUNDAMENT_ISO_OUTPUT` (default `custom-iso` under the former). It renders the role's templates
through `release.collection_root()`, and never prints the user-data. `fundament iso usb [ISO]` writes a
built image to a removable drive after a typed `YES`. Needs `xorriso` on the controller.

`--release` names the medium by its release. Without it the site's only medium is taken, else the
one of `default_os`; with several and no default the build stops and names the releases. The image
carries its OS in its name, `<site>-<os>-autoinstall.iso` (layout `vm`: `<site>-<os>-autoinstall-vm.iso`). `fundament adopt` takes the same medium
for a new host's `os` where `--os` is not given.

## Hand check: install Ubuntu 26.04 by network and by medium

*How-to.* The property: a machine with a TPM and Secure Boot installs Ubuntu 26.04 unattended, by
network and by medium, boots from disk through shim and GRUB, and unlocks its root volume through
dracut and clevis without anyone typing the passphrase. Nothing here ran on a 26.04 system before; the
install path was checked only against the archive's packages and a stand-in ISO. Write down the
date, the product release, the machine and each result below.

Before, from the site directory on the controller:

1. The site's `virt.yml` has the 26.04 row beside the others, and the machine's host file says
   `os: ubuntu-26.04-server` (or the site's `default_os` does):

   ```yaml
   images:
     ubuntu-installer-26:
       kind: iso
       os: ubuntu-26.04-server
       arch: amd64
       source: https://releases.ubuntu.com/26.04/ubuntu-26.04.1-live-server-amd64.iso
       version: "26.04.1"
       sha256: "<the ISO's line in SHA256SUMS beside it>"
       cloud_init: none
   ```

   Take the point release and the checksum from `https://releases.ubuntu.com/26.04/SHA256SUMS` and
   check that file against `SHA256SUMS.gpg` with the Ubuntu archive keyring; the directory keeps only
   the current point releases. The image is about 2.9 GB.
2. `fundament converge --limit <boot service host>`. Expect: no failure; under `/srv/pxe/http/ubuntu`
   of that host the ISO, `26.04/vmlinuz`, `26.04/initrd` and `26.04/.extracted-26.04.1`, and room left
   on its disk.

By network, on a machine with a TPM 2.0, Secure Boot on and a console (BMC or screen):

3. `fundament play enroll.pxe_install -e host=<host>`. Expect: `<host> is armed on <its MACs>`.
4. `fundament boot <host> --to pxe` (or a one-time network boot at the console). Expect: shim and GRUB
   load with Secure Boot on; the console says `<host> is armed: Ubuntu 26.04 autoinstall`; the kernel
   loads the ISO into memory (the machine needs room for about 3 GB beyond the installer); the install
   runs with no question and the machine restarts by itself. If GRUB prints an error for the kernel,
   the boot service was not converged in step 2.
5. The first boot from disk. Expect: the disk is first in the boot order and the root volume unlocks
   without a prompt. A prompt for the LUKS passphrase means the install-time TPM binding did not take;
   type the install passphrase (`fundament secret get service/<pxe service>/install-passphrase
   --print` on the controller) and note it as the result of this step, `enroll` binds next.
6. `fundament play enroll.enroll -e host=<host>`, then the reboot it asks for (the MOK screen where
   it names one). Expect: the report names the bound PCR values; the next boot unlocks without a prompt.
7. On the host, as root. Expect, line by line:

   | Command | Expect |
   |---|---|
   | `. /etc/os-release; echo $VERSION_ID` | `26.04` |
   | `mokutil --sb-state` | `SecureBoot enabled` |
   | `dpkg -l dracut clevis-dracut initramfs-tools \| grep ^ii` | `dracut` and `clevis-dracut`; no `initramfs-tools` |
   | `lsinitrd /boot/initrd.img-$(uname -r) \| grep -E 'clevis\|tpm2_unseal'` | clevis's files and `tpm2_unseal` inside the image |
   | `clevis luks list -d $(blkid -t TYPE=crypto_LUKS -o device \| head -1)` | a `tpm2` slot with `"pcr_bank":"sha256","pcr_ids":"0,2,7"` |
   | `efibootmgr -v` | `BootOrder` starts with the `ubuntu` entry, a network entry follows |
8. `fundament converge --limit <host>` twice. Expect: the first finishes, the second changes nothing.

By medium, on the same or a second machine:

9. `fundament iso build --release 26.04`. Expect: `[+] <dir>/<site>-ubuntu-26.04-server-autoinstall.iso`.
   `fundament iso usb` writes it to a stick after the typed `YES`.
10. Boot the machine from the stick (UEFI, Secure Boot on). Expect: GRUB starts the entry `Autoinstall
    Ubuntu Server` after one second; the install runs with no question; the console prints
    `MAC ADDRESSES` and the machine powers off after 30 seconds. Remove the stick, power on.
    Expect step 5, then add the printed MACs to the host's interfaces and go on with step 6.

A VM, with no TPM: `fundament iso build --layout vm --release 26.04`, the ISO as the VM's CD with the
serial console on `ttyS0` (the menu appears there). Expect: the install runs, the VM powers off;
start it again and `fundament converge --limit <vm>` finishes, a second run changing nothing.

Where an install stops, the logs are on the installer's system under `/var/log/installer/`
(`autoinstall-user-data`, `subiquity-server-debug.log`, `curtin-install.log`); take them with the
result. What this does not cover: the seats and the realtime kernel, which have their own checks.

## bmc_setup

Runs on the controller; the only delegation in the product's roles, by exception in `rolesurface`. The
login moves to the host's administrator password (the desired one is tried first, so a done host costs
one login), the BIOS gets its administrator password, its attributes and the power restore policy.
Reboots nothing; check mode changes nothing and reports the working login.

Inputs bound by `bind_bmc_setup`: `bmc_setup_address` (the attachment on the interface `bmc`),
`bmc_setup_login`, `bmc_setup_admin_password`. By level: `bmc_setup_attributes_fleet` (class),
`bmc_setup_attributes` (hardware row), `bmc_setup_attributes_class` (class),
`bmc_setup_attributes_host` (per host), combined in that order; `bmc_setup_power_restore_policy`,
`bmc_setup_admin_password_name`.

Traps:

- **The login record is the operator's import and never rewritten** (a `stop` slot): the administrator
  password is tried first, the record's only while that fails.
- **Bios answers PATCH with 405 on AMI firmware;** the writable object is `Bios/SD`, absent on a fresh BMC,
  so the first PATCH carries `If-None-Match` with the Bios ETag, later ones `If-Match` with SD's.
- **Not idempotent before the reboot:** the Bios object reports old values and SD carries none, so a
  rerun stages them again and reports a change. Harmless; do not fix it into a false no-change.
- **Every value is checked against the registry before anything is written,** the password included.
  Registry names are a vendor's dialect: they belong on the board's row, and a wrong one stops the run.
  Some menus are not in the registry at all and stay console steps.
- **The BIOS administrator password cannot be read back:** empty old password first, then old = new.
  Both refused means another password is set. Check mode cannot tell.
- **PowerRestorePolicy needs the system ETag as it is after the other writes.** Whether it wins over the
  BIOS's own AC-loss item is untested until a pulled-cord test.

## meshcentral

Its site administrators are the holders of the entitlement `remote-console-admin`
([model/groups.md#entitlements](model/groups.md#entitlements)), group `ent-remote-console-admin` unless
mapped, or of a role that [holds](model/groups.md#what-a-role-holds) it, promoted at an OIDC login. Under an external issuer with `groups_api: google`, the OIDC strategy
takes the `google` preset and that group by mail
([model/idp.md#an-external-issuer](model/idp.md#an-external-issuer),
[administrators under Google](#administrators-under-google)).

The console of machines with AMT, on the provider of a `remote-console` service. Node from NodeSource
(`meshcentral_node_series`, `node_24.x`; the key armored, under `signed-by`), MeshCentral from npm under
`/opt/meshcentral`. It runs as root, for 443 and the ACME key; separating it is largely symbolic for a
tool with root-equivalent control over the hardware.

Inputs bound by `bind_meshcentral`: `meshcentral_hostname` (the publication's canonical name, else the
host's), `meshcentral_acme` (true for a `share` delivery only), `meshcentral_oidc_*`.

### The release

`meshcentral_version` names the release, and `package.json` with `package-lock.json` fix every package
of its tree: MeshCentral, its dependencies, and `openid-client`, `passport` and `connect-flash`, which
MeshCentral would otherwise fetch itself at the first start with OIDC. The converge runs `npm ci` on
that lock, with `--engine-strict`, no optional packages and no install scripts, and applies the
product's patch to it (`files/meshcentral-google-groups.patch`,
[administrators under Google](#administrators-under-google)), so every host gets the same tree on
every day.

- **A changed lock or patch is installed by the next converge,** newer or older, and the service
  restarts, as the IdP does for a changed `keycloak_version`. The data under `meshcentral-data` stays.
  The tree is built under `/opt/meshcentral/build` and swapped in whole.
- **Another release needs both inputs:** `meshcentral_version` and `meshcentral_lock_dir`, a directory
  on the controller holding the two files; a version the lock does not name is refused before anything
  changes. To make them, copy the role's `files/package.json`, set the versions (the modules and their
  versions are those the release's `meshcentral.js` lists for a start), and run
  `npm install --package-lock-only --omit=optional --ignore-scripts` in the directory. Read the
  group handling again, which the traps below rest on.
- **The patch must apply to the release,** without fuzz, whether the site signs in at Google or not.
  Otherwise the run fails at the patch and the tree the service runs from stays; take
  `meshcentral_version` and `meshcentral_lock_dir` back, or wait for a product release whose patch
  fits.
- **A Node the tree does not fit fails the run.** 1.3.2 needs 22.21.1 or later. The role moves a host
  to the major version of `meshcentral_node_series` and leaves a minor version that is already
  installed; one that is too old is upgraded by hand. `npm ci` refuses before it touches the tree.
- **A `npm ci` that fails later, for example without the registry, leaves the old tree in place;**
  the next converge builds again.

Traps:

- **The service runs with `--npmpath /bin/false`:** MeshCentral neither fetches a module it misses
  (it logs `Unable to install required modules` and exits) nor updates itself from its web interface
  (`Update failed`, and it starts again as it was). A setting that needs another module needs that
  module in the lock.
- **The agent binaries are not in the npm package:** at its first start MeshCentral downloads them from
  GitHub releases into `meshcentral-data` (106 MiB at 1.3.2), checked against the sizes and SHA384 in
  the release; a file still missing is tried again until it is there. After that first start the
  service asks GitHub for nothing: the role sets `agentDownloads.checkIntervalHours` to 0, so GitHub's
  release list is never queried, and `agentDownloads.fetchReleases` to false, so no newer agent
  release is copied. Newer agents come with a new locked release. Copies a host fetched without these
  settings stay under `meshcentral-data/agentbuilds`, not served.
- **Local accounts stay on beside OIDC:** the break-glass while the IdP is down.
- **Under the site's own IdP the groups scope is `openid`:** MeshCentral otherwise asks for a scope
  `groups`, which the IdP refuses; the claim comes from the client's mapper.
- **An OIDC sign-in without the admin group takes site administration from that account,** also one
  given by hand; local accounts are not touched. Under `groups_api: google` a sign-in whose group
  read fails counts as without it, until a sign-in reads the groups again.
- **The certificate files arrive from the edge collection's delivery;** a `share` is linked under the
  names MeshCentral hardcodes; a `push` or `tls: internal-ca` is written there by `cert_receive`, from
  the `remote-console` type's `certificate` block, and restarts `meshcentral.service`.
- **The type's `sso` block needs a publication where the site has an IdP:** the derived client's redirect
  comes from it.

### Administrators under Google

MeshCentral 1.3.2 as released takes, under its `google` preset, the display names of all the
customer's groups as the signing person's groups, so no group address matches. The product's patch
asks Cloud Identity `memberships.searchDirectGroups` with the person's token for the groups their
address is a member of, and takes each group's address. `files/upstream/google-groups.diff` and the
description beside it are the same change against MeshCentral's source.

The site's administrator allows at Google, by hand:

| At Google | Why |
|---|---|
| the Cloud Identity API enabled on the project of the remote console's OAuth client | the call is refused with 403 without it |
| the scope `https://www.googleapis.com/auth/cloud-identity.groups.readonly` for that client, beside `openid profile email`; where the workspace limits which apps reach Google APIs, the client trusted for it | MeshCentral asks for it at sign-in |
| each administrator a **direct** member of `ent-remote-console-admin` (or the mapped group), or of the group of a role that holds it | nesting at Google is not followed |
| in those groups' settings, the members may view the group's members | Google leaves a group whose memberships the person may not view out of the answer, without an error |

Not verified: the call has not run against Google. Google's reference states no edition for
`searchDirectGroups` (`searchTransitiveGroups` is limited to some), and does not say whether a
person's own token may search that person's memberships, with these settings or at all. The check
below answers it for a site.

**Hand check at the first install**, after the converge of the console's host:

1. On the console's host, as root: `journalctl -u meshcentral -f`.
2. In a private browser window open the console's name, choose the OIDC sign-in and sign in as a
   direct member of the admin group. Expect: the tabs `My Users` and `My Server`; no journal line
   with `OIDC: GROUPS:`.
3. In another private window sign in as an account of the domain that is in no administrators' group.
   Expect: signed in, neither tab. For an account in no group at all the journal says
   `No groups returned from API`.

A member without the tabs: a journal line `Bad response code from API, statusCode: 403` carries
Google's reason (the API not enabled, the caller not permitted). Without such a line the person is no
direct member, or may not view the group's members.

## enroll

Order and why: disarm first, so a host that installed cannot install again whatever fails after; the
package cache (a fresh install's is stale); interface names; `disk_encryption` with
`disk_encryption_replace_install`, which changes the install passphrase to the host's unless the host's
already opens, then binds; `dkms_signing` with the enrolment password. A role runs only where the host
has its row. The report names the slot of the MOK password, never its value; a tagged-`never` reboot
follows.

A machine may read `service/<pxe>/install-passphrase`, the one slot of another entity in its scope: it
was handed that passphrase at install (`secret_slots._host_slots`).

## Intake

A new machine on the wire becomes a host in the model without typing a MAC. The package is
`python/intake` (`fundament_intake`); its commands are `fundament names|discover|adopt|boot`, and `fundament flows`, which keeps
the site's `policy.lock` ([model/policy.md#policylock](model/policy.md#policylock)) and its
`policy.proposed.yml`, and moves proposed rows into `policy.yml` with `--accept`
([model/policy.md#proposed-rows](model/policy.md#proposed-rows)).

### The chain

1. Cable the uplink and the BMC to a segment of role `internal` or `management` (a BMC may sit on
   either), power on. The BMC draws a pool lease by itself.
2. `fundament discover`: the unreserved leases on those segments, each probed from the DHCP
   provider: `bmc` (Redfish answers), `bmc?` (only SSH on a lease younger than three minutes: a
   BMC starts SSH first), `os`, `unknown`.
3. `fundament names` shows the pools; `adopt` takes the default pool's first free name unless
   given `--name` or `--pool`.
4. `fundament adopt --class <class>` plans; `--apply` writes the host file, its two attachment
   rows, the BMC login record, and the factory list without the carton. Commit the site and the
   store.
5. The DHCP step: `fundament play network.opnsense_converge -e fundament_firewall=<provider>
   -e opnsense_converge_owner=<host>`, `--check` first: the converge narrowed to the host's own
   reservations and names, by the same uuids the full run derives, so the full run later finds
   them as its own. Done when `discover` no longer lists the machine.
6. `fundament play enroll.bmc_setup -e host=<host>`, then `enroll.pxe_install`.
7. `fundament boot <host> --to pxe`: one network boot; the BIOS settings apply at this reboot.
8. The unattended install; `fundament play enroll.enroll -e host=<host>`.
9. `fundament converge --limit <host>`; a limited run does not reach the monitoring hub, so
   the hub converges after.

A board without Redfish adoption (no BMC, no `onboard_nics`): network-boot it, the empty disk
falls through to the menu or rescue, read `ip -br link` and the board serial there, write the host
file and the rows by hand, and continue at step 5. `tests/intake/test_chain.py` walks steps 2 to 7
against the fixture with stand-ins.

### Names

`names.yml`: `pools` (ordered), `default`, `retired` with where each machine went
([../model/README.md#namesyml](../model/README.md#namesyml)). A host file is in use, `parked: true`
parked, an entry of `retired` retired; none of them is free. `fundament names` reports per pool;
`names next [--pool]`, `names check NAME` (exit 1 with the reason), `names park HOST` (sets
`parked`), `names retire NAME --went-to TEXT` (a name whose host file is gone). Park and retire
are plans, written with `--apply`. The retired table has one home, this file.

`names departed NAME [--from REV]` is a read-only plan for a host that is no longer in the model:
it loads the site at `REV` of its git repository (default `HEAD`, right while the removal is not
yet committed; after the commit name the one before it), loads the site as it is now, and lists
what the former model derived for other holders and the current one no longer does, item by item
([operate/replace-host.md](operate/replace-host.md#what-a-departed-host-leaves-behind)): where it
lies, whether a product command or a hand step removes it, with the exact command. It reads the
model only: it contacts no host and does not check that an item is still there. Nothing but the
site's git history and the store's refs says what a host had once it is gone from the model, so
a name not in `REV` is refused. Any other change between the two models shows as a leftover too.

### Discover

The lease source is the searched segments' one DHCP provider, chosen by its class
(`fundament_intake.leases.DRIVERS`: `firewall` is OPNsense's Kea), reached over SSH at `--via`, else
at the provider's name in the model, through the operator's own SSH configuration. One multiplexed
session prints the lease action's JSON, the lease CSVs and Kea's `<dhcp4>` block only. Leases come
from the JSON where it yields any, else from the CSV, through one liveness filter (the last record
per address, state 0, a lifetime, not expired, a MAC); the source is reported. A lease is located by
the model's segments and pools; `reserved` against the provider's reservations and the model's
leasing rows, `known` when the MAC is a model interface, `reserved-elsewhere` when the MAC is
reserved at another address.

### Adopt

1. `--class` before any BMC is touched. The BMC: `--bmc`, else the one unreserved candidate whose
   Redfish root answers, waiting while the lease is younger than the BMC's boot time; several stop.
   A MAC that is a host's `bmc` interface is adopted already: nothing is planned.
2. The carton: the factory login of `--serial` first and alone, else every entry of
   `site/bmc/factory` whose serial no host carries, sorted, two seconds apart. A non-401 stops;
   three 401s in a row stop before the BMC locks the account; two working logins stop.
3. A facts record (every Redfish answer, the lockout policy, `ipmitool fru print`, where the carton
   serial appears) goes to a 0600 file in the temp directory whatever happens.
4. The hardware row: its `manufacturer` the system's (case and spacing aside, where the BMC reports
   one), its `model` text in the system's or a chassis's model; among those, the one whose CPU
   row's `model` the BMC reports, else the one row without a CPU. Anything else stops,
   `unknown-board` or `cpu-variant` with the candidate rows: a host on the wrong row converges
   green on defaults.
5. Interfaces: each `onboard_nics` port at the BMC's MAC plus its offset, placed where an
   `Onboard_*` interface reports it, else a commented TODO with the expected MAC; an `Onboard_*`
   port the row does not name stops. Every other reported port is `<--addin-prefix><n>` (default
   `port`), numbered after the onboard ones, in (card, port) order, described by card, port and
   PCI address. The BMC's port is the interface `bmc`, last.
6. The rows: the uplink (`uplink: true` in `onboard_nics`, else the first) on the OS segment
   (`--segment`, else the one searched segment a boot service serves, else the one internal) at
   the lowest index no row, reservation or lease holds, outside a device's pool; the BMC at its
   lease's index. Without the uplink's MAC its row is a comment: a leased row needs a MAC.
7. The plan loads the site with the change in a scratch copy laid out as in its repository (the
   shared roles `site_roles` names beside it, its parts in it), so it loads as in place; nothing
   of the site is written before `--apply`. It derives the host's DHCP items
   through the network binding; `--apply` writes the files first, then `host/<host>/bmc-login`
   (`user`, `password`, `serial`) and the factory list without the carton (comments kept).

### Boot

`fundament boot HOST --to pxe|bios|shell [--list]`: Redfish through the enroll collection's client,
the administrator password first, then the login record. `pxe` sets BootNext on the IPv4 PXE entry
whose device path carries the host's first boot MAC (`netboot.boot_set`), else the generic one-time
override; then `On` when off, `ForceRestart` when on. When Redfish fails, `ipmitool` with the
password in `IPMI_PASSWORD`; IPMI has no UEFI shell. An AMT host has no BMC row and is refused.

### For a front end

All logic is the library: typed results, `IntakeError` with a stable `code`
(`fundament_intake.errors`), progress as `Event`s through an `emit` callable, no prompt, print or
exit. A model write is a `Plan` (the files' old and new text, the secret moves without values, the
derived data, the next steps), applied by `apply_plan`, which refuses a file changed since the plan.
Entry points: `names.report`, `names.next_name`, `names.check`, `names.plan_park`,
`names.plan_retire`, `discover.lease_source`, `discover.discover`, `adopt.adopt` (its `Deps` take
the lease source, the factory reader, the store check and the Redfish connector), `apply_plan`,
`boot.boot`. Every command has `--json`: events and the result as JSON lines on stdout, an error as
`{"error": code, "message", "notes"}`; exit 0, 1 refused, 2 usage or a site that does not load.

Traps:

- **The appliance's full config export carries private keys**: discovery extracts the `<dhcp4>`
  block on the box and copies nothing else.
- **A BMC answers SSH about three minutes before Redfish**, and Redfish on 443 wins over SSH: a BMC
  with SSH would read as an OS. Lease age counts from the last renewal.
- **Lease hostnames are client-chosen**: control characters are replaced; an address is re-parsed as
  IPv4 before it enters the probe script.
- **SSH's ControlPath fails over about 104 bytes**: the control directory sits under `/tmp`.
- **The carton serial need not be anywhere in the BMC**: identification is by the working login.
  `$expand` is ignored, and an interface does not link back to its PCIe device.
- **The add-in card differs per unit of one board**: no host is a template for another.
- **Removing a host leaves its items on the appliance**: the converge never deletes what it no
  longer derives.

## What a site provides

| What | Where | For |
|---|---|---|
| A service of type `pxe`, `provided_by` a host, on the booting `segments` | `services.yml` | `pxe_server`, `type_pxe` |
| `unknown_default` (`local`, `rescue`), `coverage_exempt` (host names) | that service's `params` | The menu's default; each exemption is a decision |
| An `Image` of `kind: iso`, `os` of family ubuntu, `source`, `version`, `sha256`, `arch`, `cloud_init: none`, one per Ubuntu release the site installs | `virt.yml` | The installers |
| Optional: the same with `os: debian-13-proxmox` | `virt.yml` | The hypervisor installer entry |
| each machine's OS (`os`, or the site's `default_os`); `interfaces` with `mac`; `uplink: true` where the uplink is not on a booting segment | `hosts/<host>.yml` | The boot set, the arm |
| `consoles` on the hardware row | `catalogue/hardware/` | The menu's and installer's consoles |
| `timezone`, `locale` | `site.yml` | The installed system |
| `public/site/automation-key.pub`, committed | the site | Root's and the live login's key |
| `service/<pxe>/install-root-hash` (kind hash, imported) | the store | Console access of the installed host |
| `service/<pxe>/install-passphrase` | the store, generated | The install's disk key |
| `host/<host>/disk-passphrase`, `host/<host>/mok-enroll-password` | the store | What `enroll` puts in place |
| `bmc: {protocol: redfish}` on the hardware row; an attachment on the interface `bmc` | catalogue, `attachments/` | `bmc_setup` |
| `host/<host>/bmc-login` (record `user`, `password`, imported; `adopt` adds `serial`) | the store | The factory login |
| `site/bmc/factory` (text: `<carton serial>: {user, password}` per carton, imported) | the store | `adopt`'s identification |
| `names.yml` | the site | Name pools, retired names |
| `onboard_nics`, `bmc.serial_field` on the hardware row; `model` as the BMC reports it; a CPU row whose `model` the BMC reports | catalogue | `adopt` |
| A DHCP provider of a known kind (class `firewall`) on the `internal` and `management` segments, reachable over SSH | `services.yml`, the operator's SSH configuration | `discover`, `adopt` |
| `host/<host>/bmc-admin-password`, or `shared_slots: {bmc-admin-password: site/...}` | the store, `site.yml` | One administrator password per host or per site |
| `bmc_setup_attributes*`, `bmc_setup_power_restore_policy`, `bmc_setup_admin_password_name` | hardware row, class params, host params | The BIOS, in the vendor's registry names |
| A service of type `remote-console`, `tls`; a publication where the site has an IdP | `services.yml` | `meshcentral` |
| Members of the entitlement `remote-console-admin`'s group, `ent-remote-console-admin` | directory or `persons.yml` | Who is site administrator of the console |
| `meshcentral_title`, `pxe_server_keyboard`, `pxe_server_rescue_user`, `pxe_server_grub_timeout` | class params | Optional, with defaults |

The model's `bios` keys on a hardware row and a host (`secure_boot`, `power_on_ac`) are not read here:
they have no mapping to a vendor's registry yet, so the BIOS comes from the attribute maps.
