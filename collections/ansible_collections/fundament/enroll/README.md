# fundament.enroll

How a machine enters the fleet: the network boot service, the autoinstall, enrolment, the first BMC
setup and the out-of-band console. Depends on `fundament.core` and `fundament.linux`
(`disk_encryption`, `dkms_signing`). Mechanism, inputs and traps: `doc/enroll.md`. The ISO builder
is the package `python/iso` (`fundament iso`).

| Role | Row | |
|---|---|---|
| `pxe_server` | `base`, predicate `pxe_provider`, `service` | Proxy-DHCP, TFTP, HTTP, the menu, arm and disarm |
| `meshcentral` | `base`, predicate `remote_console_provider`, `service` | The AMT console |
| `bmc_setup` | `base`, predicate `bmc_redfish`, action row: the converge never runs it | First Redfish setup |

| Playbook | Variable | What it does |
|---|---|---|
| `pxe_install` | `host` | Arms a host: its next network boot installs and wipes the disk |
| `pxe_disarm` | `host` | Removes the armed files and the per-host user-data |
| `enroll` | `host` | Disarms, names interfaces, replaces the install passphrase, binds the TPM, queues the MOK |
| `bmc_setup` | `host` | Runs `bmc_setup` from the controller; the host needs no OS |

| Module | Called by |
|---|---|
| `bmc_account`, `bmc_bios` (with `module_utils/bmc_*.py`) | `bmc_setup`, on the controller |
