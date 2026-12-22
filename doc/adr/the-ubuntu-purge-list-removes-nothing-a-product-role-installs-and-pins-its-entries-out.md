---
id: the-ubuntu-purge-list-removes-nothing-a-product-role-installs-and-pins-its-entries-out
title: The Ubuntu purge list removes nothing a product role installs, and base pins its entries out
date: 2026-12-21
status: accepted
---

# The Ubuntu purge list removes nothing a product role installs, and base pins its entries out

Accepted by the operator on 2026-12-22.

## Context

`base` purges a list of Ubuntu installer baggage on every Ubuntu run (`base_remove_ubuntu`, a product
constant, one list for every class). The list came from the port's answer that the product removes
installer baggage per family, with both halves of every pair on it, because purging the crash
reporter alone left its preferences package behind and the settings app kept a page that asked for
an administrator's password for nothing.

On a GNOME workstation that list loops. `whoopsie-preferences` is on it, and `gnome-control-center`
Depends on it; both `ubuntu-desktop` metapackages Depend on `gnome-control-center`. So from the second
converge on, `base` removes `gnome-control-center` and both metapackages with it, and `gnome_desktop`
installs the metapackage again with its Recommends, which brings `apport`, `whoopsie` and `fwupd`
back. Two tasks report `changed` on every run, and between them the desktop's metapackages are
gone. On Ubuntu 26.04 `gnome-shell` itself Depends on `gnome-control-center`, so the same purge would
also take `gdm3` and `gnome-session` (read from the archive indexes, not shown on a machine).

Every other entry (`apport`, `whoopsie`, `fwupd`, `modemmanager`, `multipath-tools`) is only a
Recommends of what a product role installs, or of nothing a role installs. They come back only
when a role installs a package that Recommends them (a second change in the second converge, not a
loop).

## Decision

1. `whoopsie-preferences` leaves `base_remove_ubuntu`, for every class. The list stays one product
   constant. What the list is: a package and the packages that exist only for it, never a package
   that a package installed by a product role Depends on.
2. On Ubuntu, `base` writes `/etc/apt/preferences.d/fundament-purged` before its first package task:
   one stanza per entry of `base_remove_ubuntu`, `Pin: release *`, `Pin-Priority: -1`. The purge stays
   where it is. `gnome_desktop` is unchanged and keeps its metapackage. Nothing then installs an
   entry again: not a role, not an unattended upgrade, not a person at the seat.
3. What the pin costs: a package that Depends on an entry cannot be installed, and its install fails
   at that point, by name (`apport-gtk : Depends: apport ... but it is not installable`). That is the
   visible failure the product prefers to a silent reinstall. Where a role ever needs such a package,
   the entry leaves the list, and the record of that change says why.

### Options not taken

- **B. Keep every package installed, mask its units and timers, set its configuration to off.**
  Second converge: zero. The updates keep shipping and updating them, and a package update can reset
  a configuration file; `base` holds more state (units, `/etc/default/apport`, the error tracker's
  settings); root can unmask.
- **C. No metapackage; the product names the desktop's packages.** On 24.04 the second converge is
  zero after one purge. The product then follows Ubuntu's desktop set by hand, and it fails on
  26.04, where `gnome-shell` needs `gnome-control-center` and so `whoopsie-preferences`.
- **D. The purge list by class.** Zero on a seat. A class value can be overridden by a site's class,
  and it is not needed: the one conflicting entry is harmless everywhere (it is installed only by
  desktop packages: `apport-gtk`, `gnome-control-center`, `activity-log-manager`).

### What was read where

Ubuntu's archive indexes (`main` and `universe`, amd64) of `noble`, `noble-updates`, `resolute` (26.04)
and `jammy-updates`, fetched 2026-12-21; each `Packages.xz` matched the SHA256 its `InRelease` names,
the `InRelease` signature was not verified there (no Ubuntu keyring on the guest). Not read
anywhere: that a seat sends nothing with `whoopsie-preferences` present and `whoopsie` absent (inferred
from the package relations).

### What was shown on a machine

Ubuntu 24.04.5, UEFI machine of the trial tool, the workstation of a site copy, product at the commit
of this change, `--other-release`. Every converge stops at the same task, the vendor GPU driver
download of `nvidia_desktop`, which the machine cannot show (no GPU, the host is not on the allow
list); the roles before it ran.

- **A fresh machine, two runs.** Run 1 (record `20261221T175425Z-e3c3`, ok 211, changed 65, failed 1):
  the pin file is written by the task before the first package task of `base` (file at 17:54:56 UTC,
  first apt transaction of the run at 17:55:08 UTC). Installed afterwards: `ubuntu-desktop`,
  `ubuntu-desktop-minimal`, `gnome-control-center`, `whoopsie-preferences`. Not installed (`dpkg-query`):
  `apport`, `apport-gtk`, `whoopsie`, `fwupd`, `modemmanager`; `multipath-tools` is unknown to dpkg.
  Run 2 at the same commit (`20261221T184504Z-ea13`, ok 191, changed 0, failed 1): `base`'s pin and
  purge tasks and `gnome_desktop`'s install task report ok; no task of any role reports changed.
- **What a person sees.** `apt-get -s install apport` and `... whoopsie fwupd`: no installation
  candidate (`apt-cache policy` lists every version of the entries at -1). `apt-get -s install
  apport-gtk` fails naming `apport`. `apt-get -s dist-upgrade` (35 upgrades pending) and
  `unattended-upgrade --dry-run -d` name none of the five; neither installs anything.
- **A host that ran the old form.** The old form of `base` (the tree of `agent/main` before this
  change) on a fresh machine (`20261221T190715Z-7dd1`, ok 210, changed 64, failed 1) left all of
  `ubuntu-desktop`, `gnome-control-center`, `whoopsie-preferences`, `apport`, `whoopsie`, `fwupd`
  and `modemmanager` installed. One run of the new form over it (`20261221T202106Z-db3e`, ok 189,
  changed 3, failed 1): `base` writes the pin and purges `modemmanager apport whoopsie fwupd`
  (apt takes `apport-gtk` and `apport-core-dump-handler` with them), and the third change is the
  package lists' hourly refresh; `ubuntu-desktop`, `ubuntu-desktop-minimal`, `gnome-control-center`
  and `whoopsie-preferences` stay, and `gnome_desktop` reports ok. The next run
  (`20261221T202852Z-0e95`, ok 189, changed 0, failed 1): none.

Not shown: Ubuntu 26.04; the settings page of a seat after the change; a reboot of the converged
machine (the pin is a file; the machine's own reboot problem is the trial's, see the tool's README).

## Consequences

- A workstation's second and later converge changes nothing in `base` or `gnome_desktop`. A host that
  ran the old form needs no hand step; its first run of the new form purges what the metapackage's
  Recommends brought and keeps the desktop.
- The settings app keeps its error-reporting page, which does nothing without `whoopsie`: the
  cosmetic cost the port's trap 3 wanted to avoid. Getting a purged package back takes root and
  removing the pin, and the next converge restores both.
- The port's statement that listing both halves of every pair is the guard of trap 3 does not hold
  for `whoopsie-preferences`: it removes the settings app on every seat. That text belongs to the
  operator and is not changed here.
- No test is added: a test against a hand-written dependency list would model nothing of the
  archive. The evidence is the run above.
