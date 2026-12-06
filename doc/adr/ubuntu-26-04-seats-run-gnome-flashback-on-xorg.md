---
id: ubuntu-26-04-seats-run-gnome-flashback-on-xorg
title: A seat on Ubuntu 26.04 is a console session on Xorg, GNOME Flashback on LightDM tried first
date: 2026-12-06
status: proposed
---

# A seat on Ubuntu 26.04 is a console session on Xorg, GNOME Flashback on LightDM tried first

## Context

[ubuntu-26-04-server-joins-the-catalogue-beside-24-04](ubuntu-26-04-server-joins-the-catalogue-beside-24-04.md)
leaves the seats to a record of their own. The operator's direction of 2026-12-06: "Q2 C, with
GNOME if at all possible: DCV needs X11 (the console session on the real Xorg server). The draft
reads that 26.04 ships no X11 session of GNOME or Ubuntu; check whether any GNOME session still
runs on Xorg there (GNOME Flashback in universe, for example), else take the X11 desktop from
universe closest to GNOME. The hand test on one workstation decides, as a script with one log, once
the 26.04 install is built."

The seat keeps its shape: a DCV console session on the real Xorg server, the claim and release
helpers, the token verifier, and the two login modes ([../workstation.md](../workstation.md)):
`password_greeter` for a realm member, who types the password at the greeter, and `gdm_autologin`
for everyone else.

### How the facts were read

On 2026-12-06. The tree was read at commit 964e8f15; what landed up to 227cdaa5 touches no seat
role. Nothing of Ubuntu 26.04 ran: no system, no X server, no display manager, no desktop. When the
record was drafted no DCV package had been read; on the same day the vendor's bundle was
([what the bundle holds](#what-the-20260-bundle-holds)).

| Mark | Source |
|---|---|
| I | package indexes of `resolute` (dated 2026-04-23), `resolute-updates` (2026-12-05 16:56 UTC) and `resolute-security` (2026-12-05 04:55 UTC) from `archive.ubuntu.com`, each `InRelease` verified with `gpgv` against the Ubuntu archive keyring, each index against its checksum there |
| C | `Contents-amd64` of the same suites |
| P | files of a binary or source package downloaded from the archive and checked against the index |
| T | the role, page or code of this tree |
| V | Amazon DCV's guide, the page linked |
| B | a file of the vendor's `ubuntu2604` bundle of 2026.0, read in a scratch directory (unpacked with `tar` and `dpkg-deb`, nothing run, nothing installed, removed afterwards). The archive's sha256 matched the vendor's `.sha256sum`, both fetched from the vendor's CDN; neither the archive nor the four packages carry a signature (no `_gpgorigin` member, no detached file), so the checksum guards the transfer and not the origin |

### Desktops that give a session on Xorg

26.04 ships no X11 session of GNOME or Ubuntu: `gnome.desktop`, `ubuntu.desktop` and
`gnome-classic.desktop` are under `/usr/share/wayland-sessions` only [C]. The desktops asked about,
every one of them in `universe` [I], in the order of closeness to GNOME. The order is a judgement:
how much of GNOME's own session, settings and configuration a seat keeps.

| # | Desktop, version | Session file under `/usr/share/xsessions` and what it starts | Display server | Closeness |
|---|---|---|---|---|
| 1 | GNOME Flashback 3.58 (`gnome-session-flashback`, `gnome-flashback` 3.58.0, `metacity` 3.58.1, `gnome-panel` 3.58.1) | `gnome-flashback-metacity.desktop` (also `-compiz`): `/usr/libexec/gnome-flashback-metacity`, which runs `gnome-session --session=gnome-flashback-metacity` | Xorg | is GNOME: its session manager, settings daemon, applications and dconf keys; a panel and Metacity instead of GNOME Shell, so no shell extensions |
| 2 | Cinnamon 6.4.13 | `cinnamon.desktop`, `cinnamon2d.desktop`: `cinnamon-session-cinnamon` (a Wayland session ships beside them) | Xorg | a fork of GNOME 3's shell, window manager and daemons, with settings schemas and a screen saver of its own |
| - | Budgie 10.10.2 | none: `budgie-desktop.desktop` is a Wayland session (`startbudgielabwc`) | Wayland only | out |
| 3 | MATE 1.26 | `mate.desktop`: `mate-session` | Xorg | continues GNOME 2; schemas of its own |
| 4 | Xfce 4.20 | `xfce.desktop`: `startxfce4` (a Wayland session ships beside it) | Xorg | GTK, not derived from GNOME |
| 5 | Plasma 6.6 (`plasma-session-x11` 6.6.7, `kwin-x11` 6.6.4) | `plasmax11.desktop`: `/usr/bin/startplasma-x11` | Xorg | Qt; the product's second desktop already |

Sources: C for the files, P for what they start. Unity (`unity-session` 49.4, on Cinnamon's session
manager) has an X session too and was not asked about.

### GNOME Flashback, by its own files

| Fact | Source |
|---|---|
| `gnome-session` 50 "Dropped support for running X11 sessions", with every unit file specific to a display server; its generic targets are Wayland's | P (`NEWS`) |
| `gnome-session-common` 50.1 still ships `gnome-session-x11-services.target` and `-ready.target`, and the session leader starts `gnome-session@<name>.target` for a session of either type | P |
| Flashback 3.58.0 says "Fix session starting with GNOME 49". Its drop-ins for `gnome-session@gnome-flashback-metacity.target` require `gnome-session-x11-services-ready.target` and its own target and want the XSettings daemon, Metacity and the panel | P |
| `gnome-settings-daemon` 50 still ships `gsd-xsettings`; every unit the drop-ins require is in a package the session package depends on | P, I |
| `gnome-session-flashback` depends on `xserver-xorg`; its direct dependencies name neither `gdm3` nor `gnome-shell` | I |
| Its screen lock reads `org.gnome.desktop.lockdown` `disable-lock-screen` and `disable-user-switching`, and `org.gnome.desktop.screensaver` `lock-enabled`, `lock-delay` and `user-switch-enabled`; neither `org.gnome.shell` nor `ubuntu-lock-on-suspend`. It authenticates through PAM service `gnome-flashback`, which includes `common-auth` | P |

So by its files the session is made for Xorg and was adapted to the `gnome-session` that dropped
X11. Whether it starts is what a workstation shows. It rests on X11 parts that GNOME's own session
no longer uses; 26.04 stays on these series, a later release may not carry it.

### Display managers

| | GDM 50.3 (`main`) | LightDM 1.32 (`universe`) | SDDM 0.21 (`universe`) |
|---|---|---|---|
| Greeter | Wayland only | on the system's Xorg server | on the system's Xorg server by default (`DisplayServer=x11`) |
| An X11 session | on an Xorg server of its own, run for the user (`gdm-x-session`), where GDM is built with X11 support (Ubuntu's is) and `XorgEnable` is not false | on the greeter's server (`xserver-share`, default true) | on the greeter's server |
| What upstream removed | the system-wide Xserver and XDMCP; the `WaylandEnable` key is gone | - | - |
| Automatic login | `AutomaticLoginEnable`, `AutomaticLogin` | `autologin-user`; the session is `autologin-session`, else the user's from AccountsService | an `Autologin` section naming user and session |
| A session preselected for a user | AccountsService, as the claim helper writes it | `lightdm-gtk-greeter` 2.0.9 takes the user's AccountsService session when the name is chosen or entered | the greeter preselects the session of the last login on the machine, from its own state file |
| Other | - | Debian's PAM files include `common-auth`; Ubuntu patches `lightdm.conf` to show the user list, and that file is read after `lightdm.conf.d`; offers Wayland sessions too unless `sessions-directory` leaves them out | a Qt 6 stack |

Sources: P (`NEWS`, source and packaged configuration), I.

What that means for the product's seat:

- The role's `custom.conf` and the claim helper write `WaylandEnable=false`, which GDM 50 does not
  read [T, P].
- `password_greeter` cannot work with GDM 50: the claim creates the console session while the
  greeter is on the screen, DCV's console session needs X11, and the greeter is Wayland. Without a
  password at the greeter a realm member gets no ticket, and an automatic login of such a user
  cannot use a home mounted with Kerberos [T, the server claim helper].
- `gdm_autologin` under GDM 50 into an X11 session may work, on the per-user server. Between claims
  the screen is a Wayland greeter. Not known.
- By their sources, under LightDM both login modes keep their shape. Under SDDM they do too, but a
  claim's `--session` needs another way to preselect.

### What Amazon DCV's guide lists

| Page | What it says |
|---|---|
| [install index](https://docs.aws.amazon.com/dcv/latest/adminguide/setting-up-installing-linux.html) | Ubuntu 22.04 and 24.04 under X11, 26.04 under Wayland |
| [X11 prerequisites](https://docs.aws.amazon.com/dcv/latest/adminguide/setting-up-installing-linux-x11-prerequisites.html) | for Ubuntu 22.04/24.04: "The default desktop environment for Ubuntu 22.04/24.04 is GNOME and the default desktop manager is GDM. LightDM isn't supported with Amazon DCV." No reason is given; SDDM is not named. A console session needs a configured, running X server (`graphical.target`); with GDM, Wayland is to be disabled; with an NVIDIA GPU, `nvidia-xconfig --preserve-busid --enable-all-gpus` |
| [X11 checks after the install](https://docs.aws.amazon.com/dcv/latest/adminguide/setting-up-installing-linux-x11-post-installation-checks.html) | the `dcv` user must have access to the X server: `xhost` lists `SI:localuser:dcv` |
| [sessions](https://docs.aws.amazon.com/dcv/latest/adminguide/managing-sessions-intro.html) | console sessions on Linux with X11 only, one per server, created by root, not beside virtual sessions |
| [release notes](https://docs.aws.amazon.com/dcv/latest/adminguide/doc-history-release-notes.html) | 2026.0 adds 26.04 as virtual Wayland sessions. 2020.1: the console session's agent "is now started as part of the desktop session to better support newer display managers, such as GDM3". 2017.1, for Ubuntu 18.04, had required LightDM or another display manager than GDM for console sessions |
| [Xdcv with console sessions](https://docs.aws.amazon.com/dcv/latest/adminguide/xdcv-console-sessions.html) | for hosts without a GPU only; one instruction names "LightDM or SDDM" as other display managers |
| [Wayland prerequisites](https://docs.aws.amazon.com/dcv/latest/adminguide/setting-up-installing-linux-wayland-prerequisites.html) and [Wayland install](https://docs.aws.amazon.com/dcv/latest/adminguide/setting-up-installing-linux-wayland-installation.html) | 26.04: GNOME and GDM, virtual sessions only; the `ubuntu2604` bundle of 2026.0 with server, web viewer and an optional shell extension. No `nice-xdcv` is named for it |

Not listed for 26.04: a console session, X11, GNOME Flashback or another desktop, a display manager
besides GDM. Not readable from the guide: whether the `ubuntu2604` server does a console session on
Xorg at all, whether the `ubuntu2404` packages install on 26.04, and how DCV's packages give the
`dcv` user access to the X server under a display manager other than GDM. The bundle answers the last
one, and part of the first.

### What the 2026.0 bundle holds

All from B.

| Question | Answer |
|---|---|
| Packages | `nice-dcv-server` 2026.0.25174, `nice-dcv-web-viewer`, `nice-dcv-gnome-shell-extension` 2026.0.81 (depends on `gnome-shell`), `nice-dcv-simple-external-authenticator` (the EnginFrame integration; no postinst, its unit is not enabled). No `nice-xdcv`, no `nice-dcv-gl`, no `Xdcv` anywhere in the files |
| Does it ship `nice-xdcv`? | No. The role's 26.04 row asks for `nice-dcv-server` alone, which is right |
| Do the packages give the `dcv` user the X server? | No, under no display manager. The server's postinst and prerm run the vendor's `dcvxgrantaccessinstaller` only where `VERSION_ID` is below 26, and the bundle does not ship that program. No `xhost`, `xauth` or Xorg snippet in any package. The LightDM display-setup script stays the one thing that grants it. Whether the console session needs the grant is open: the agent starts in the user's own session (below) |
| What hooks into a display manager? | Nothing writes into LightDM, SDDM, GDM or an X start-up file. The server's postinst on 26 enables `dcvagentlauncher.service` globally for every user manager (`WantedBy=graphical-session.target`, runs `dcvxdgagentlauncher`); that launcher starts the agent of a console session in the account's own session and reads the active logind session's class (greeter or user). What is GDM's alone: the launcher's calls on `org.gnome.DisplayManager`, the server's PAM service `gdm-ovirtcred` for the greeter's sign-on (`EnforceGdmAuthentication`), and the shell extension with its `gdm` dconf database |
| Console sessions on X | The server contains an NvFBC reader that says it works for a console session, and the line "Wayland console sessions are not supported". The session launcher has one virtual-session handler, Wayland; `dcvsessionstarter` still names `/usr/bin/Xdcv`, which is absent. So a console session can only be the real Xorg one, as this record assumes, and a virtual session cannot be X |
| Dependencies | libraries only (`libgtk-4-1`, `libei1`, `libpipewire-0.3-0t64`, `libx11-6` and the like); no display manager, no X server, no desktop. Suggests `v4l2loopback-dkms` |

What it leaves open for the hand test: whether the console agent starts in the LightDM greeter. Under
GDM the greeter is a GNOME session that reaches `graphical-session.target`; `lightdm-gtk-greeter` is
not known to. If the unit does not run there, DCV has no agent at the greeter and step 3's first
question ("you see the greeter") differs; the user's own session, under Flashback, is the same
question for `gnome-session`. The script logs the unit's state in every user manager for this.

### Xorg and the NVIDIA module

| Package | 26.04 | Component |
|---|---|---|
| `xserver-xorg-core`, `xserver-common` | 21.1.22-1ubuntu1.3, video ABI 25 | `main` |
| `xserver-xorg`, `xorg`, `xserver-xorg-legacy`, `xserver-xorg-input-libinput` | `xorg` 7.7+26ubuntu1, `libinput` driver 1.5.0 | `universe` |
| `xserver-xorg-video-nvidia-580`, `-595` | 580.196.07, 595.112.07; their dependencies accept video ABI 25 | `restricted` |

All from I. The archive ships the server and an NVIDIA X module that fits it. The product installs
NVIDIA's own installer, pinned to 580.178.04, which brings its module: whether that one builds
against kernel 7.0 and loads into this server is not known.

### What is bound to GDM or to 24.04 in the product

All from T.

| Place | What |
|---|---|
| `gnome_desktop` | installs the `ubuntu-desktop` metapackage and GDM, purges LightDM, writes `/etc/gdm3/custom.conf` and the default display manager |
| `dcv_server`: install | the default bundle is a 2025.0 `ubuntu2404` one; the install is skipped only when `nice-dcv-server` and `nice-xdcv` are both installed |
| `dcv_server`: coupling | drop-ins on `gdm3.service` and `dcvserver.service`, handlers, the hidden user list in the greeter's defaults, `fix_dcv.sh` |
| `dcv_server`: seat helpers | the seat library edits GDM's `custom.conf` for automatic login; claim and release start and restart `gdm3`. A claim's `--session` must be a file under `/usr/share/xsessions` and is preselected through AccountsService |
| `nvidia_desktop` | a handler restarts `gdm3` |
| `kde_desktop` | installs `kde-plasma-desktop`, whose first choice of session on 26.04 is Wayland (`plasma-session-wayland` or `plasma-session-x11`) [I] |
| `desktop_kiosk` | switches online accounts off through `whitelisted-providers`, which GNOME Online Accounts 3.58 no longer reads; 3.58 reads switches per provider and feature from `/etc/goa.conf` [P] |
| `cloud_node_image` | the depersonalize program edits GDM's `custom.conf` |
| `place` and its documentation | the session names offered are files under `/usr/share/xsessions`; the example is `ubuntu-xorg`, which 26.04 does not have |

## Decision

Proposed, not decided. Nothing is built.

1. A 26.04 seat keeps the console session on the system's Xorg server. 24.04 seats stay as they
   are; the roles branch on the host's release, and no profile row is chosen by it.
2. The first candidate is GNOME Flashback with Metacity (`gnome-flashback-metacity`). It is the one
   GNOME session left on Xorg, and the kiosk's lock keys are the ones it reads.
3. Its display manager is LightDM with `lightdm-gtk-greeter`. It keeps greeter and session on the
   one system server, which is what a console session captures, and both login modes with it; the
   claim's preselection carries over. Chosen on 2026-12-06 ([below](#the-display-manager)).
4. A 26.04 seat offers X sessions only. A Wayland session chosen at the greeter would leave the
   console session with nothing it can show.
5. The application set stays: the profile's `ubuntu-desktop` metapackage is still installed, and
   GDM with it, neither the default display manager nor running.
6. What comes next depends on what fails ([the hand test](#the-hand-test-on-one-workstation)): a
   desktop that does not hold is replaced by Cinnamon on the same display manager; a display manager
   under which DCV does not work, by SDDM under the same desktop. Nothing is built for a fallback
   before it is needed.

### The display manager

The vendor's supported display manager cannot give the 26.04 seat its password greeter.

| Option | Consequence |
|---|---|
| A. LightDM, or SDDM if it fails | both login modes stay. A console session on 26.04 is outside the guide already; LightDM is in addition named as not supported (for 22.04/24.04) and SDDM is not listed, so the vendor may refuse help with a fault on such a seat |
| B. GDM only | the vendor's display manager. Automatic login only: a realm member types no password, gets no ticket and cannot use a home mounted with Kerberos; `password_greeter` ends on 26.04 and nothing replaces it yet |
| C. The seats stay on 24.04 | nothing to build; they mount no NFS share over TLS until they move |

Chosen on 2026-12-06: A, LightDM, SDDM if it fails. The mayor chose it on the merits, under the
operator's standing word to choose the best-suited option and say which, and reported it to the
operator. B takes away what the site's realm members have today. C is what the operator decided
against: their direction of 2026-12-06 has the 26.04 seat built for the hand test. The record
stays proposed; the hand test decides, and what it shows turns it into the accepted record or into
another candidate.

## Consequences

### The build

For option A and the first candidate. Units 1 to 4 and the 26.04 install path of the other record
come before the hand test, 5 to 7 after it. Each brings its pages along.

| # | Unit | Done when |
|---|---|---|
| 1 | `gnome_desktop` on 26.04: the profile's metapackage, `gnome-session-flashback`, `lightdm` and `lightdm-gtk-greeter` as default display manager, no purge of LightDM; user list hidden in a way that wins over the packaged `lightdm.conf`; `sessions-directory` without Wayland sessions | a converge of a 26.04 seat leaves LightDM as `display-manager.service`, offers `gnome-flashback-metacity` and no Wayland session, and a second run changes nothing |
| 2 | `dcv_server` install and coupling on 26.04: bundle and checksum by release (`ubuntu2604` until the hand test says otherwise), the install check asks for what that bundle ships; drop-ins, handlers, user list and `fix_dcv.sh` follow the display manager; the `dcv` user's access to the X server, which DCV's packages do not grant (done: the display-setup script) | DCV installs, a second converge reinstalls nothing, `dcvserver` follows a restart of the display manager, `xhost` lists the `dcv` user |
| 3 | Seat helpers on 26.04: automatic login, start, restart and release through LightDM; the login mode `gdm_autologin` gets a name that fits both releases | claim and release work in both login modes, a claim's `--session` is preselected at the greeter, and a release leaves the greeter and no session |
| 4 | `nvidia_desktop`: the handler restarts the seat's display manager; the pinned driver moves if it does not build or load | the driver builds against 7.0 and Xorg runs with its module |
| 5 | `desktop_kiosk` on 26.04: online accounts off through `/etc/goa.conf`; the lock settings under Flashback | the lock settings take effect in the session, and no online account gives a seat user mail, calendar or files |
| 6 | `kde_desktop` on 26.04: `plasma-session-x11` and `kwin-x11` | a seat with Plasma offers `plasmax11` |
| 7 | `cloud_node_image` on 26.04: depersonalize for the seat's display manager; the provider's image | an image built from a 26.04 base boots to the greeter with nothing of the builder in it |

A site with seats of both releases behind one `place` service: `ubuntu-xorg` does not exist on
26.04, and `gnome-flashback-metacity` exists on 24.04 only where that package is installed. The
`place` page says so with unit 1.

### The hand test on one workstation

A script of the site, written once the install path and units 1 to 4 exist, run on one workstation
with the seat's GPU. In order; a step that fails stops the run.

| Step | Must show | If it fails, next |
|---|---|---|
| 0. Install | the pinned NVIDIA driver builds against 7.0 and loads; the `ubuntu2604` DCV bundle installs; the server accepts the site's licence | driver: another pin. Bundle: the `ubuntu2404` one |
| 1. Xorg | after a boot LightDM is the display manager, an Xorg server runs on `:0` with the NVIDIA module, the greeter is a session of type `x11` | SDDM |
| 2. Desktop | a login at the local greeter into `gnome-flashback-metacity` gives an `x11` session with Metacity, panel and Flashback running; OpenGL renders on the NVIDIA GPU; lock and unlock work | Cinnamon on the same display manager; after it MATE, Xfce, Plasma |
| 3. Console session | `dcv create-session --type=console` succeeds; the `dcv` user has access to `:0`; `dcvagentlauncher` is active in the user manager of the greeter's account and of the user's (the log shows it in every snapshot); a client sees the greeter, logs in through it, sees the desktop, and after a logout the greeter again | the other bundle if not yet tried; then SDDM; and as a control GDM 50 with automatic login into the same session, which tells whether the fault is the display manager's |
| 4. Capture and encoding | while a client is connected the server captures the frames from the GPU and encodes with NVENC, as its log and `nvidia-smi` show; a GPU program renders in the session | as step 3 |
| 5. Claim and release | `password_greeter`: a claim with `--session`, the greeter preselects it, the login yields a ticket; a second user's claim is refused; a release ends desktop and DCV session. The same with automatic login, and once more after a reboot. The local screen is blank while a client is connected and locked after it leaves | a fault of the helpers is mended; under SDDM the preselection is built first |
| 6. NFS home over TLS | the realm user's home is mounted with `xprtsec=mtls` and the site's security flavour; the session starts on it and writes into it | not a question of the desktop: mended in storage |
| 7. The site's applications | to be filled in by the site: at least a GPU program of its own and the camera SDK's viewer | the site's judgement, whether the next desktop is tried |

Sources cannot judge a site's applications: whether they run, render and capture on this desktop,
this driver and this kernel only step 7 shows.

If neither bundle gives a console session under any of the display managers, no desktop helps: the
test stops and the seats' question goes back to the operator.

The one log, one file for the whole run, each step under its own heading with its verdict:

- the product's commit, the date, `os-release`, the kernel;
- the versions of the X server, the display manager and greeter, the desktop packages,
  `gnome-session`, `gnome-settings-daemon`, the DCV packages and the NVIDIA driver; the bundle's URL
  and checksum;
- the journal of the boot for the display manager and `dcvserver` and of the user's session units;
  the display manager's logs, `Xorg.0.log`, DCV's server and agent logs;
- after each step `loginctl` sessions with their types, `dcv list-sessions`, the `dcv` user's entry
  in `xhost`; at step 2 `glxinfo -B`; at step 4 `nvidia-smi` with a client connected; at step 6
  `findmnt` of the home;
- what the helpers printed, and the answers of the person at the screen and at the client;
- no secret: connect tokens are cut out of every line, no key or ticket cache is copied.

### Not verified

- Nothing ran. That Flashback starts, that LightDM or SDDM work with DCV, that DCV does a console
  session on 26.04 at all, NVENC and frame capture, the NVIDIA installer on kernel 7.0.
- DCV's packages: whether 2026.0 needs another licence than the site holds; whether the console
  agent starts in the greeter and in the Flashback session (the bundle's files say how it is
  started, not that it is).
- GNOME Online Accounts under `/etc/goa.conf`: whether it also keeps an account from being added.
- The cloud provider's 26.04 image.
- The site's applications.
