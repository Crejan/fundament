# The unattended_updates role

`fundament.linux.unattended_updates` runs the family's updater on security
origins in the site's windows, a restart pass after every transaction, and
the model's kernel hold. It reboots nothing. Phase `harden`, after the kit
(`after` on its row: the restart pass is a kit program,
[index.md#the-kit-and-its-consumers](index.md#the-kit-and-its-consumers)).

Inputs: `meta/argument_specs.yml` (defaults in `defaults/main.yml`); bound
set: `meta/fundament.yml`. Constants (`vars/main.yml`): the security
origins per distribution (`unattended_updates_security_origins`, never a
vendor repository), the kernel meta
packages a hold pins, the restart floor, per family the packages, timers and windows, the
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
install stops), `unattended_updates_origins`
([Security origins](#security-origins)), `unattended_updates_exclude` (below),
`unattended_updates_stack_patterns` and `unattended_updates_stack_command`
(an argv, its first word a canonical absolute path, required with
patterns), `unattended_updates_stack_timeout`,
`unattended_updates_unit_timeout`.

`unattended_updates_exclude` defaults to `[]` and only adds: the settings
file's `exclude` is `unattended_updates_exclude_floor` plus the site's
patterns, and no value removes a floor unit. The floor is the units whose
restart takes the host or the run with it (dbus, systemd's units, auditd,
the updaters, the pass itself); the program holds the same floor for a
settings file without it
([../host/programs.md#fundament-restart-pass](../host/programs.md#fundament-restart-pass)).
A class list that repeats floor patterns still works.

## Security origins

`52fundament-unattended-upgrades` lists `unattended_updates_origins` when set,
else the row of `unattended_updates_security_origins` for the distribution. There
is no fallback to another distribution's row: its origins match nothing on the
host, which then looks patched and is not. On the Debian family a distribution the
table does not hold, with the option empty, fails the host naming the distribution,
the table's keys and the option, before any package task.

So a Debian-family derivative in a site's table needs the option, a class value
with the Origins-Pattern entries only the site can give; its entry in
`catalogue/os.yml` does not suffice
([../model/catalogue.md#what-a-site-adds](../model/catalogue.md#what-a-site-adds)),
and `like` supplies no origins. An entry is printable with no double quote, since
it lands in a quoted apt string. The table is not named like the option because
role variables outrank host variables, and the option would never take.

## Order of a converge

1. **Guard**: a known family, the kit prefix canonical, the stack command
   and every pattern in grammar, timeouts positive integers in digits
   ([../model/roles.md#integer-options](../model/roles.md#integer-options)),
   the series a dotted number, each origin in grammar; on the Debian family a
   distribution with origins ([Security origins](#security-origins)).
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
5. **Kernel hold** ([below](#the-kernel-hold)).

The pending-update collector is not started here
([../host/programs.md#fundament-updates-collect](../host/programs.md#fundament-updates-collect)).

## The kernel hold

On apt the role holds the installed kernel meta packages while the model
holds a series and releases them when it drops it. The set:

- every installed package matching `unattended_updates_kernel_image`:
  `linux-image-<flavour>` without an ABI version in its name, whatever the
  flavour (realtime, cloud, virtual, lowlatency, provider, HWE and edge
  kernels);
- for each, its `linux-<flavour>` and `linux-headers-<flavour>` where
  installed;
- `unattended_updates_kernel_extra` where installed: the hypervisor's own
  kernel meta.

Generic rather than per distribution, so no flavour is missed silently
and no release literal ages in the role. With a series set and nothing in
the set, the role fails naming the series: a hold that holds nothing
would report the series held while the next upgrade replaces the kernel.
The report names the packages held and the running kernel. A kernel hold
on dnf fails the host by name: this release holds kernels on apt only.
