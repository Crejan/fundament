# The disk_encryption role

`fundament.linux.disk_encryption` binds the root LUKS volume of an
encrypted host to its TPM with clevis, so it boots unattended, keeps one
slot that unseals, and reports the state as a gauge. Predicate
`encrypted_layout`; the last row of the base profile, phase `harden`,
after the kit ([index.md#order-and-why](index.md#order-and-why)). Roles
only: rotation of the passphrase and the rebind as an action wait for a
later theme ([../decisions/2026-10-28-base-roles.md#decisions](../decisions/2026-10-28-base-roles.md#decisions), C1).

Inputs: `meta/argument_specs.yml`; bound set and `per_host`:
`meta/fundament.yml`. Constants (`vars/main.yml`): `disk_encryption_pin`,
the one home of the PCR bank and set; packages per family; the unit, the
report path, the metric file name, the device pattern.

## What the binding emits

| Option | From |
|---|---|
| `disk_encryption_passphrase` | `Lookup("host/<host>/disk-passphrase")`, the host's own slot; the store follows a `shared_slots` or entity pointer ([../model/secrets.md#pointers](../model/secrets.md#pointers)). `no_log` |
| `disk_encryption_tpm` | the hardware row's `tpm` |
| `disk_encryption_kit_prefix`, `disk_encryption_textfile_dir` | the host's resolved `host_kit_prefix`, `host_kit_textfile_dir` |

`disk_encryption_force` (default false) is the one option a host sets
([below](#rebind)).

## Order of a converge

1. **Guard**: both paths canonical, a known family.
2. clevis and its initramfs hook.
3. `/dev/tpmrm0` against `disk_encryption_tpm`; a disagreement fails the
   host (fix the row, or enable the TPM in the firmware).
4. The unit `fundament-disk-unseal.service`, which runs the kit's unseal
   check ([../host/programs.md#fundament-disk-unseal](../host/programs.md#fundament-disk-unseal)).
   Check mode ends the role here: it starts no check and binds nothing.
5. **Check**: drop the previous report, start the unit (a oneshot blocks
   until done) and read its report. A failed check (the unit failed, or
   the report holds `error`) fails the host naming the device, before any
   bind: a failure read as "no slot" would add a keyslot on every
   converge. No LUKS device under `/`: reported, the role ends. LUKS
   devices beyond the root are reported as unmanaged; they stay
   passphrase-only. No TPM: reported, the role ends; the volume opens by
   passphrase at the console.
6. The report's device and slots are asserted to their patterns before
   they reach an argv.
7. **Bind**, when no slot unseals or on a rebind:
   - pipelining is asserted (below);
   - the passphrase is probed read-only (`cryptsetup open
     --test-passphrase`); a passphrase that opens no keyslot fails the
     host by name and changes nothing;
   - a tpm2 slot is bound with the product's pin;
   - the check runs again, and a new slot that does not unseal fails the
     host with the old slots still bound;
   - the bound PCR values are reported.
8. **Unbind**, when a slot is stale or on a rebind: stale slots, or on a
   rebind every slot found before the bind, and only while another slot
   unseals. There is never a moment without an automatic slot.
9. `tpm2-device=auto` is removed from `/etc/crypttab` in any position:
   systemd-cryptenroll's option competes with clevis for the unlock.

The handler rebuilds the initramfs once per play (`update-initramfs -u -k
all` or `dracut -f --regenerate-all`) and then refreshes the gauge.

## The passphrase path

The passphrase reaches `cryptsetup` and `clevis luks bind` on stdin, with
no trailing newline, and nothing else: never argv, never a message, never
a registered result; every task naming it has `no_log`. stdin reaches the
module only through pipelining; without it Ansible writes the module
arguments, the passphrase among them, to the host's temp directory. The
runner forces pipelining
([../converge/index.md#hermetic-ansible](../converge/index.md#hermetic-ansible)),
and the bind refuses to start unless `ansible_ssh_pipelining` is exactly
true, for a direct caller (decision 52). The variable is the authority
under the runner: a task sees no connection object, and the one
connection the runner allows, ssh, honours it. Checking the effective
setting needs an action plugin, as `secret_file` has
([../secret-store/ansible.md](../secret-store/ansible.md)).

A slot's key never travels through Ansible either: `clevis luks pass`
runs only inside the unseal program, never `clevis luks unlock -n` and
never in a task.

## Rebind

`disk_encryption_force: true` on a host binds a new slot, proves it, then
unbinds every old one and reports the PCR values: the path after a
firmware or Secure Boot change. It rebinds on every converge while set,
truthfully `changed` each time, so remove it after one run. A runner flag
for this belongs to the later actions theme.

## Gauge

`fundament_disk_unseal_state` and
`fundament_disk_unseal_checked_timestamp_seconds` in
`<textfile_dir>/fundament_disk_unseal.prom`, written at converge only;
meaning and states: [../host/programs.md#fundament-disk-unseal](../host/programs.md#fundament-disk-unseal).
The rule pack that reads it is observability's (rule id `disk-unseal` on
the `managed` class).
