# The unattended_updates role

`fundament.core.unattended_updates` runs the family's updater on security
origins in the site's windows, a restart pass after every transaction, and
the model's kernel hold. It reboots nothing. Phase `harden`, after the kit
(`after` on its row: the restart pass is a kit program,
[index.md#the-kit-and-its-consumers](index.md#the-kit-and-its-consumers)).

Inputs: `meta/argument_specs.yml` (defaults in `defaults/main.yml`); bound
set: `meta/fundament.yml`. Constants (`vars/main.yml`): the security
origins per distribution (never a vendor repository), the kernel meta
packages a hold pins, per family the packages, timers and windows, the
updater the pass follows and its source, the settings file and the pass
unit.

## What the binding emits

| Option | From |
|---|---|
| `unattended_updates_refresh`, `_install`, `_jitter` | `maintenance.yml` windows, else the option's argument-spec default read from the catalogue (one home of the default) |
| `unattended_updates_kernel_hold` | the host's `kernel_hold {series, reason}`, empty for none; series a dotted number, reason non-empty |
| `unattended_updates_kit_prefix` | the host's resolved `host_kit_prefix` |

`bindings.check_windows` checks each window against the subset of
systemd's calendar grammar it takes (optional days, optional `*-*-*`, a
daily time) and the jitter as a delay, and refuses, on a weekly timeline,
any install start inside a refresh's run (its start plus the jitter): a
refresh that crosses midnight is held against the next day's install and
the week's end wraps.
In the binding, not the role, because Python parses the times and Jinja
would not. The `apply` window is checked too, but bound by the reboot
actions that read it, not here. No apply window and no textfile
directory are bound: no task of the role reads them.

Plain options with mechanism defaults, set by class values:
`unattended_updates_enabled` (off switch: the refresh timer stays, the
install stops), `unattended_updates_exclude`,
`unattended_updates_stack_patterns` and `unattended_updates_stack_command`
(an argv, its first word a canonical absolute path, required with
patterns), `unattended_updates_stack_timeout`,
`unattended_updates_unit_timeout`.

## Order of a converge

1. **Guard**: a known family, the kit prefix canonical, the stack command
   and every pattern in grammar, timeouts positive, the series a dotted
   number.
2. **Updater**: apt: `unattended-upgrades` and needrestart;
   `update-notifier-common` only where it has a candidate (installing it
   unconditionally aborts a Debian host); `20auto-upgrades`; the drop-in
   `52fundament-unattended-upgrades`, which starts with `#clear` for the
   allowed origins and patterns and lists the security origins, no
   automatic reboot, unused kernels removed. The vendor's conffile stays
   untouched: editing it would hide the package's next defaults. dnf:
   `dnf-automatic` and `yum-utils`, `automatic.conf` on security updates,
   applied, never rebooting.
3. **Timers**: a drop-in per timer with an empty `OnCalendar=` first,
   resetting the vendor's list, then the window and
   `RandomizedDelaySec`; enabled per the switch.
4. **Restart pass**: the settings file
   (`/etc/fundament/restart-pass.json`, the program's schema,
   [../host/programs.md#fundament-restart-pass](../host/programs.md#fundament-restart-pass)),
   the oneshot `fundament-restart-pass.service` (`After=` the updater,
   `TimeoutStartSec` the stack bound plus a minute, `FUNDAMENT_UNIT=%n`),
   and a `Wants=` drop-in on the updater's service. Never
   `ExecStopPost=`, which would run inside the updater's stop timeout.
5. **Kernel hold**: on apt the installed kernel meta packages, matched by
   the patterns of `unattended_updates_kernel_meta` (HWE metas included,
   no release literal), are held while the model holds a series and
   released when it drops it, and the hold is reported. A kernel hold on
   dnf fails the host by name: this release holds kernels on apt only.

The pending-update collector is not started here
([../host/programs.md#fundament-updates-collect](../host/programs.md#fundament-updates-collect)).
