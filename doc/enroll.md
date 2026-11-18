# fundament.enroll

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

The order of a machine's life: `bmc_setup`, `pxe_install`, a one-time network boot, the unattended
install, `enroll`, a reboot through MokManager where it applies, the converge.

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
refuses a host whose `os` is not the medium's, and a host with no MAC. A disarm that removes nothing
logs nothing.

The medium: the one `Image` row of `kind: iso` whose `os` is of family `ubuntu`, `version` set. A
machine's medium follows its `os`. The hypervisor entry: the one iso row whose OS has the variant
`proxmox` (the product's `debian-13-proxmox`); without one the entry is left out. Two rows of one kind fail
the binding. A VM of that `os` then has two candidate images and must name its own in the placement.

The autoinstall: `templates/user-data.j2` (bare metal: GPT, ESP, `/boot`, LUKS, one LVM volume) and
`user-data-vm.j2` (ESP and ext4), the profile `pxe` (reboots, `boot-order --required`) or `usb` (prints
the MACs, powers off). `files/install_finish.py` runs inside the target: `tpm-bind` and `boot-order`.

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
- **The full-VG layout starves e2scrub;** `base` masks it (see [linux.md](linux.md#base)).
- **The hypervisor ISO is keyed on the file,** so a new version keeps the old kernel until the file goes;
  the Ubuntu path has a stamp per release and room for one ISO. Proxmox and memtest do not boot under
  Secure Boot; their labels say so. The legacy BIOS iPXE menu has no armed state.

## The image builder

`fundament iso build [--site DIR] [--layout bare-metal|vm] [--keyboard us]`, also `fundament-iso`
(the site as every verb takes it, [converge/index.md#the-commands](converge/index.md#the-commands)): the
medium's ISO (cached in `FUNDAMENT_ISO_DIR`, default `~/Downloads`, sha256 checked where the row has
one) with a `nocloud` directory and a patched `grub.cfg`, every boot structure kept by xorriso's replay,
into `FUNDAMENT_ISO_OUTPUT` (default `custom-iso` under the former). It renders the role's templates
through `release.collection_root()`, and never prints the user-data. `fundament iso usb [ISO]` writes a
built image to a removable drive after a typed `YES`. Needs `xorriso` on the controller.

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

Under an external issuer with `groups_api: google`, the OIDC strategy takes the `google` preset with the
workspace's `customer_id` and the admin groups by mail ([model/idp.md#an-external-issuer](model/idp.md#an-external-issuer)).

The console of machines with AMT, on the provider of a `remote-console` service. Node from NodeSource
(the key armored, under `signed-by`), MeshCentral from npm under `/opt/meshcentral`, once; an upgrade is by
hand. It runs as root, for 443 and the ACME key; separating it is largely symbolic for a tool with
root-equivalent control over the hardware.

Inputs bound by `bind_meshcentral`: `meshcentral_hostname` (the publication's canonical name, else the
host's), `meshcentral_acme`, `meshcentral_oidc_*`.

Traps:

- **Local accounts stay on beside OIDC:** the break-glass while the IdP is down.
- **The certificate files arrive from the edge collection's delivery;** the role only links them under
  the names MeshCentral hardcodes, so `tls: acme` needs that delivery on the host.
- **The type's `sso` block needs a publication where the site has an IdP:** the derived client's redirect
  comes from it.

## enroll

Order and why: disarm first, so a host that installed cannot install again whatever fails after; the
package cache (a fresh install's is stale); interface names; `disk_encryption` with
`disk_encryption_replace_install`, which changes the install passphrase to the host's unless the host's
already opens, then binds; `dkms_signing` with the enrolment password. A role runs only where the host
has its row. The report names the slot of the MOK password, never its value; a tagged-`never` reboot
follows.

A machine may read `service/<pxe>/install-passphrase`, the one slot of another entity in its scope: it
was handed that passphrase at install (`secret_slots._host_slots`).

## What a site provides

| What | Where | For |
|---|---|---|
| A service of type `pxe`, `provided_by` a host, on the booting `segments` | `services.yml` | `pxe_server`, `type_pxe` |
| `unknown_default` (`local`, `rescue`), `coverage_exempt` (host names) | that service's `params` | The menu's default; each exemption is a decision |
| An `Image` of `kind: iso`, `os` of family ubuntu, `source`, `version`, `sha256`, `arch`, `cloud_init: none` | `virt.yml` | The installer |
| Optional: the same with `os: debian-13-proxmox` | `virt.yml` | The hypervisor installer entry |
| `os` on each machine; `interfaces` with `mac`; `uplink: true` where the uplink is not on a booting segment | `hosts/<host>.yml` | The boot set, the arm |
| `consoles` on the hardware row | `catalogue/hardware/` | The menu's and installer's consoles |
| `timezone`, `locale` | `site.yml` | The installed system |
| `public/site/automation-key.pub`, committed | the site | Root's and the live login's key |
| `service/<pxe>/install-root-hash` (kind hash, imported) | the store | Console access of the installed host |
| `service/<pxe>/install-passphrase` | the store, generated | The install's disk key |
| `host/<host>/disk-passphrase`, `host/<host>/mok-enroll-password` | the store | What `enroll` puts in place |
| `bmc: {protocol: redfish}` on the hardware row; an attachment on the interface `bmc` | catalogue, `attachments/` | `bmc_setup` |
| `host/<host>/bmc-login` (record `user`, `password`, imported) | the store | The factory login |
| `host/<host>/bmc-admin-password`, or `shared_slots: {bmc-admin-password: site/...}` | the store, `site.yml` | One administrator password per host or per site |
| `bmc_setup_attributes*`, `bmc_setup_power_restore_policy`, `bmc_setup_admin_password_name` | hardware row, class params, host params | The BIOS, in the vendor's registry names |
| A service of type `remote-console`, `tls`, `admin_groups`; a publication where the site has an IdP | `services.yml` | `meshcentral` |
| `meshcentral_title`, `pxe_server_keyboard`, `pxe_server_rescue_user`, `pxe_server_grub_timeout` | class params | Optional, with defaults |

The model's `bios` keys on a hardware row and a host (`secure_boot`, `power_on_ac`) are not read here:
they have no mapping to a vendor's registry yet, so the BIOS comes from the attribute maps.
