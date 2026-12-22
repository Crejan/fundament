# fundament.workstation

*Explanation.*

The roles of a person's machine and what serves it. Rows, phases, predicates and `after` reasons live in
`python/model/src/fundament_model/catalogue/profiles.yml`; options of each role in its
`meta/argument_specs.yml`. Kernel and boot line: [linux.md#boot](linux.md#boot).

| Class | Implies | What it adds |
|---|---|---|
| `workstation` | `directory-client` | `performance` (stock kernel only), `dkms_signing`, `app_updates` from linux; `realtime_limits`, `rt_tools`, `developer`, `user_proxy` |
| `desktop` | `workstation` | A seat: `seat_probe`, `gnome_desktop`, `kde_desktop`, `nvidia_desktop` (predicate `hardware_nvidia`), `workstation_tools`, `dcv_server`, `desktop_kiosk`, `dcv_exporter`. Ubuntu only |
| `realtime` | `workstation` | Headless, `kernel: {flavour: realtime}` and the shared tokens; `realtime_tuning`, `ethercat_cap` |
| `camera-host` | `managed` | `gige_camera`: a GigE Vision SDK's packages and the camera ports' tuning |
| `license-server` | `managed` | `dcv_license_server` |

`seat_manager` runs where a `seat-manager` service row says, `place` where a `place` service row
says, and `player` where a `player` service row says, each by no class of its own.

`workstation` admits `machine` and `vm`. `realtime` and `camera-host` admit `machine`.

## Order on a seat

`boot` (kernel) -> `seat_probe` -> `dkms_signing` -> the desktops -> `nvidia_desktop` (phase `os`) -> `identity_client`
(phase `identity`) -> `dcv_server` and `desktop_kiosk` (phase `service`) -> `dcv_exporter` (phase
`observe`). DCV before the home mount would also work, since nothing here needs the directory at install
time; the seat helpers need it at claim time.

## nvidia_desktop

The vendor's `.run` file, the open module, DKMS, signed with `/root/dkms-mok`; the NVENC and FBC session
limit patches, each marked once per driver version; nvtop; `prime-select` on a laptop, else `nvidia-xconfig`
into a temporary file copied over `xorg.conf` only on a difference.

The installer is refused unless it has the sha256 the role pins for the driver version or that `nvidia_desktop_driver_sha256` states; the check is the download's, before the distribution's driver is purged.

The source rebooted in this role; no role of the product does. While nouveau holds the GPU the role raises
the reboot flag and ends, and the converge after the reboot installs. A new driver raises the flag too; the
role returns to `graphical.target` itself. A driver change ends the console session: on a busy seat
([seat_probe](#seat_probe)) the role reports and ends before it, and the converge after the seat is free
changes it; `nvidia_desktop_seat_force` changes it anyway.

The handler that follows a change of `xorg.conf` or the EDID restarts the seat's display manager: `gdm3`, and
`lightdm` from Ubuntu 26.04 (proposed, [the record](adr/ubuntu-26-04-seats-run-gnome-flashback-on-xorg.md)),
which ends the console session as before. The pinned driver, 580.178.04, is kept on 26.04: Ubuntu's own
`nvidia-graphics-drivers-580` for 26.04 builds the same upstream version against its 7.0 kernel with no
kernel patch (its series holds a systemd patch only, read from the signed source package; the patches for
7.0 it needed at 580.126.09 were gone with 580.142). That is the archive's build of NVIDIA's source, not
the vendor's `.run` on a 26.04 kernel: whether the installer builds and loads, and whether the module fits
the 26.04 X server (video ABI 25), only the hand test shows ([step 0 and 1](adr/ubuntu-26-04-seats-run-gnome-flashback-on-xorg.md#the-hand-test-on-one-workstation)).
A driver that fails there moves to a newer version both pinned patch scripts list (today none above
580.178.04 of the 580 line), which `make vendor/nvidia-patch` brings.

The patch scripts are the upstream nvidia-patch project's, pinned in the role's
`files/nvidia-patch.lock.json`: repository, commit and the sha256 of each script, which a test holds
them to. `make vendor/nvidia-patch` names the newest upstream commit; `make vendor/nvidia-patch
COMMIT=<sha>` fetches both there, prints the diff and writes them with the pin (offline it changes
nothing). The driver versions the role accepts are the ones both pinned scripts list: its first task
refuses any other with that list. Each patch's marker carries the driver version, a digest of the
version's patch and the commit, so a new driver patches, a pin that changed this version's patch
rolls the library back and patches again, and any other pin update leaves the host alone.

CustomEDID only where every
output is a dummy plug: a bad plug advertises no 1080p, DCV's mode requests fail with BadMatch and the head
collapses to 1280x800.

## dcv_server

Installs the bundle when its packages are not all there (`nice-dcv-server` and `nice-xdcv` on 24.04,
`nice-dcv-server` on 26.04), so an installed host is never upgraded by a new URL. `dcv.conf` is edited in place, key by key (`community.general.ini_file`): the keys the role names are set,
and removed when an input no longer asks for one; every other key of the vendor's file stays.

Traps:

- `dcvserver` is `PartOf=` the display manager's unit (`gdm3`, `lightdm` from 26.04): a restart of it ends
  the console session (`custom.conf`, `lightdm.conf`, `xorg.conf`, an EDID rollout, the release helper).
  What heals uses `start`, never `restart`.
- A `dcv.conf` change restarts `dcvserver`, dropping every session and leaving the seat claimed and empty, as
  the source's did.
- An unresolvable license endpoint surfaces only at `dcv create-session`, as RLM -17, the code of a dead
  server: the role resolves it first and fails naming the record.
- Only a console session on the real Xorg gets NVENC and FBC; a virtual session encodes in software.
- A Kerberos home needs the password greeter: `dcv_server_login_mode` derives from realm membership. Users
  without a password need autologin, and `desktop_kiosk_lock_idle_seconds: 0`, or the screen locks with
  nothing to unlock it.
- QUIC's throughput is window over round-trip time: set `dcv_server_disable_quic` on a public path.

### On Ubuntu 26.04

Proposed, built for the hand test ([the record](adr/ubuntu-26-04-seats-run-gnome-flashback-on-xorg.md)).
The role follows the host's release; a 24.04 seat renders what it rendered.

- **The bundle follows the release.** `dcv_server_package_url` and `_sha256` empty take the release's row:
  on 24.04 the vendor's 2025.0 `ubuntu2404` bundle with the checksum the vendor publishes beside it; on 26.04 the vendor's
  2026.0 `ubuntu2604` bundle with the checksum the vendor publishes beside it (the `.sha256sum` of that
  file; the archive matched it when read on 2026-12-06, and neither it nor its packages are signed). A site that names a URL names its checksum, or the install stops
  before the download. The install check asks for what the release's bundle must leave installed.
- **The coupling follows the display manager.** The drop-ins sit on `lightdm.service` (X socket cleanup) and
  `dcvserver.service` (`lightdm-dependency.conf`, `PartOf=lightdm.service`), and a change of
  `/etc/lightdm/lightdm.conf.d/50-fundament-dcv.conf` restarts LightDM. The user list is `gnome_desktop`'s
  `lightdm.conf`, not this role's.
- **The `dcv` user gets the X server.** GDM's init hook did it on 24.04; LightDM has none, and the 26.04
  bundle grants nothing for any display manager (its postinst skips the grant installer there, and the
  installer is not shipped), so the drop-in names a `display-setup-script` that runs
  `xhost +SI:localuser:dcv` as root at each X server start (`x11-xserver-utils`). A failure goes to the journal and does not stop the greeter. `fix_dcv` stops and
  starts the seat's display manager.
- **What the bundle holds** (read as files on 2026-12-06): `nice-dcv-server`, the web viewer, the GNOME shell
  extension and the EnginFrame authenticator. No `nice-xdcv`, no `Xdcv`, no `nice-dcv-gl`: the session
  launcher's only virtual-session handler is Wayland, so the role installs no XFCE for virtual sessions
  there. Its postinst enables `dcvagentlauncher` as a user unit for every user manager
  (`graphical-session.target`); that unit starts the console session's agent. The launcher and the server
  name GDM's `org.gnome.DisplayManager` and its PAM service `gdm-ovirtcred` for the greeter's single sign-on. Nothing in the bundle writes
  into LightDM, SDDM or any X start-up file. The server states that Wayland console sessions are not supported.

Not verified (nothing of DCV or 26.04 ran): whether the console agent starts in the LightDM greeter's and in
Flashback's user manager (no GDM there to reach `graphical-session.target`; the hand test logs both),
whether the `dcv` user needs the server at all with the agent in the user's session (the script is then
redundant, not wrong), whether `dcvserver` follows a restart of LightDM, whether the server accepts the
site's license. The vendor's guide names LightDM as not supported for 22.04 and 24.04 and does not list it
for 26.04: a fault on such a seat may get no help from the vendor.

### The seat protocol, host half

`fundament-claim-seat` and `fundament-release-seat` for a logged-in user, `_fundament-claim-seat-helper` and
`_fundament-release-seat-helper` through sudo, identity from `$SUDO_UID`, no argv; `_fundament-server-claim-helper`
and `_fundament-server-release-helper` for a manager calling as `dcv_server_manager_account` (empty refuses
them). Shared: `/usr/local/lib/fundament/seat-lib.sh`, `/etc/fundament/seat.conf`, `/run/fundament/reservation.json`.
Both claim helpers follow the login mode: with `password_greeter` the user types their password at the
greeter; with `autologin` the claim sets the display manager's automatic login to the claimed account,
restarts it where that changed and waits up to 45 s for the desktop. The helpers act on the seat's display
manager, `gdm3` unless `/etc/fundament/seat.conf` names `FUNDAMENT_DISPLAY_MANAGER=lightdm` (written on
26.04 only): under GDM the automatic login is `AutomaticLogin` in `custom.conf`; under LightDM it is a
drop-in the helper writes whole and the release removes, `/etc/lightdm/lightdm.conf.d/60-fundament-autologin.conf`
(`autologin-user`, `autologin-user-timeout=0`, and `autologin-session` where the claim gave `--session`,
else LightDM takes the user's own from AccountsService). A claim's `--session` must be a file under
`/usr/share/xsessions` and is preselected through AccountsService as before; whether
`lightdm-gtk-greeter` preselects it when the name is typed is what the hand test shows. A release leaves the
greeter and no session.

The login mode was `gdm_autologin` and is `autologin`: it names no display manager. The value is bound, so
no site file holds it; what reads `/etc/fundament/seat.conf` outside the product reads the new word.

For [place](#place) the manager's account is local on the seats: the role makes it and writes its key to
`/etc/ssh/admin_keys/`, restricted to the sources place arrives from and forced to
`fundament-seat-command`, which runs the two server helpers through sudo and nothing else.

`fundament-token-verifier` listens on loopback and is what DCV asks: it accepts a token matching the reservation
while unexpired, and names the session's user. Its unit carries the kit build it runs on, so a new kit build
restarts it once. A seat is held until released; `expires` is the connect token's.
The manager is [seat_manager](#seat_manager) or [place](#place), never both for one seat.

## seat_probe

Whether the seat is in use, asked before something ends the console session: the module
`fundament.workstation.seat_probe` answers with a reason or nothing, and the role sets `seat_probe_seat` and
`seat_probe_blocks` (busy and not `seat_probe_force`) for the play that includes it. A desktop counts the
reservation in `/run/fundament/reservation.json` and a live DCV session of a real user (uid >= 1000). A cloud
node (`seat_probe_variant: cloud-node`, its class value) counts only the live session, since a reservation
never expires, and only once `/etc/cloud-node/personalized` exists, so a bake's own session never stops it.
Absent or unreadable machinery reads as idle; the probe never fails closed. It runs on Ansible's
interpreter, not the kit's: a baked node has no kit. Asked by `nvidia_desktop` before a driver change and by
`fundament.cloud.update_cloud_node` before and after the user layer and before each of its roles; as a row
first on a seat, it only reports.

## seat_manager

The seats' web front, on the provider of a `seat-manager` service; a row of the base profile,
phase `service`. The controller builds it from the site's checkout of the seat manager
(`fundament.workstation.seat_manager_build`, an action in the controller process: `make tar` with
`VITE_BASE_URL` and `VITE_GRAFANA_URL_TEMPLATE` in the environment), so what rolls out is the
checkout as it stands. The action returns a digest of the tarball's content (member names, modes,
contents; not the archive's bytes, which carry build times); the role deploys only when it differs
from the one in `current/.fundament-digest`, so an unchanged checkout reports no change and no
restart. `fundament-seat-manager-deploy` unpacks into `releases/<version>-<digest>`, runs `uv sync
--frozen` with the kit's uv, switches `current`, restarts and keeps three releases. The unit runs
the release's `.venv/bin/gunicorn`; `seat-manager-kinit.timer` renews the account's ticket from its
keytab every 8 h.

The binding takes the account, the entitlement group and the trusted segments from the service's
params, the OIDC client from the site's IdP (callback `/auth/callback` under the publication), the
metrics server's URL, and binds `dcv_server_manager_account` on every seat to the same account. It
signs in at the site's own IdP only: under an external issuer the type derives no client and no
client slot, and its host is refused ([model/idp.md#an-external-issuer](model/idp.md#an-external-issuer)).

Traps: the controller needs make, tar, git and Node with npm. The URL prefix and the dashboard
template are baked into the frontend at build time. The provider must be a realm member: the
ticket and the seats' GSSAPI logins need the realm's client. Without `shared_account` the
program's own default applies. It reads the metrics server's `http` endpoint and logs in at the
seats over SSH: on a host firewall both need a flow the site states. A check run builds nothing and
says so.

## place

procession's `place`, the register of the desktops and who holds them, on the provider of a `place`
service; a row of the base profile, phase `service`, Debian and Ubuntu, bound by `bind_place`. `place`
has no login of its own: it believes the person its gate names. It needs no realm and no IdP of the
site's: the gate signs in at whatever issuer the site's web services use.

The role installs:

- `place` and its unit from the `release` archive ([linux.md#release_archive](linux.md#release_archive));
  a drop-in points the unit at `/usr/local/bin/place`.
- The adapters' environment, `<kit prefix>/envs/place-adapters`: the host library's wheel beside the
  wheel of procession's Python binding (`p_ermit`), which the controller takes by `binding` (path or
  https url, and sha256, [core.md#controller_wheels](core.md#controller_wheels)). It becomes current only
  if the adapter loads there.
- The gate: nginx on the service's endpoint and `oauth2-proxy-place` on loopback. nginx sets
  `Remote-User`, `Remote-Groups`, `Remote-Name` (always empty) and `Remote-Email` on every request, so a
  caller's own never reach `place`. A request with `Authorization: Bearer place_...` passes without a
  session and with none of them: `place` judges the token.
- `/etc/p-lace.toml`, the key of the account `place-dcv` for `place`'s own user, the seats' pinned host
  keys and an `ssh_config.d` block for that user.
- The seats, imported from the model (`/etc/p-lace/import.json`, `place import --check`, then the
  import where that names a change).

**Login.** `place` and the seats name a person by the POSIX login. Where the issuer's token carries it,
the gate takes the claim `preferred_username`. With an external issuer without a groups claim
(`groups_api: google`) the token carries no login, and nginx derives it from the address: an address of a
`persons.yml` row gives that login; any other `<name>@<base domain>` gives `<name>` where that is a login
name; everything else gives none, and `place` answers 401. Groups are then the groups' addresses. The gate
asserts no display name.

**Seats.** The providers of `dcv` services, a booking estate's node class aside. The import makes one
resource per seat: the host's name as its id, its FQDN, `reserve_groups` the seat's
`dcv_server_seat_group`, `admin_groups` the group of the entitlement `place-admin` (on a directory
site with the roles that hold it), and the capability `dcv`.

**The dcv adapter** (`fundament_host.place_dcv`, beside [dcv_server](#dcv_server)) is the manager's part
of the seat protocol, one process per question:

| Verb | What it does |
|---|---|
| `describe` | the settings `host`, `sessions`, `accounts`; the actions `start`, `connect`, `stop`; asks to be reconciled after a release, an expiry too, and a hand-over |
| `status` | from the seat's metrics (`dcv_exporter`) in the site's metrics server, never from a shell: desktop running, whose, until when its link opens, and who holds the seat on the host; whether the resource differs from the register. A seat without metrics is unreachable, never free |
| `reconcile` | the server release helper where the seat's holder, by the same metrics, is a login `place` says the register had and no open reservation names any more; any other seat is left |
| `act start` | the server claim helper for the account chosen: the holder, or a name of the service's `accounts`, which the reservation then lists |
| `act connect` | the same claim again, which makes a new token; answers the viewer's URL |
| `act stop` | the server release helper: the console session ends, the reservation stays |

So a desktop ends with its reservation: a release, an expiry too, ends the desktop of its holder or
of a shared account it listed, unsaved work included. A hand-over ends the former holder's desktop, and
the new holder starts their own; the reservation keeps its sharees and listed accounts, so a desktop on
one of those stays. A login that an open reservation still names, as holder, sharee or account, keeps
its seat. A seat held by a login the register never named is drift: `place` shows it and nothing ends
it by itself. A release that does not get through (the seat or the metrics server not reached, the
helper refusing) shows the resource as differing from the register, with the reason, and is tried
again until the seat matches.

### How a site models it

```yaml
# services.yml
desktops:
  type: place
  provided_by: {host: portal}
  segments: [office]
  params:
    release: {url: "https://releases.example.org/place.tar.gz", sha256: "<64 hex digits>"}
    binding: {url: "https://releases.example.org/p_ermit-<version>-cp312-abi3-<platform>.whl",
              sha256: "<64 hex digits>"}
    sessions: [ubuntu-xorg]
  publish:
    - {names: [desktops], via: web, endpoint: http, auth: {oidc: {groups: [engineers]}}}
```

`sessions` names files under `/usr/share/xsessions` of the seats: `ubuntu-xorg` on 24.04,
`gnome-flashback-metacity` on 26.04 ([gnome_desktop on 26.04](#gnome_desktop-on-ubuntu-2604)); a service
whose seats are of both releases offers a name only one has to the other, which refuses the claim.

Beside it the site holds: a reverse proxy to publish through (`web` above), a `prometheus` service, a
`dcv` service on the seats, `dcv_server_seat_group` per seat class, a zoned segment under each seat (its
name is what `place` and the viewer reach), and the issuer's client for the service
(`https://<name>/oauth2/callback`; with an external issuer registered by hand). The publication names
every seat group. Who administers `place` and every desktop holds the entitlement `place-admin`
([model/groups.md#entitlements](model/groups.md#entitlements)), group `ent-place-admin` unless mapped,
or a role that [holds](model/groups.md#what-a-role-holds) it; the gate admits them without the
publication naming them. Slots, in the site directory:

| Slot | How |
|---|---|
| `account/place-dcv/ssh-key` | `fundament secret init account/place-dcv/ssh-key`, then commit `public/account/place-dcv/ssh-key.pub` |
| `service/<service>/cookie-secret` | `fundament secret init service/<service>/cookie-secret` |
| `service/<service>/oidc-client-id`, `oidc-client-secret` | with an external issuer, the id and the secret of the client registered there: `fundament secret put service/<service>/oidc-client-id --from-file FILE`, the same for the secret ([model/idp.md](model/idp.md#an-external-issuer)) |
| `site/provider/<issuer>/service-account` | with `groups_api: google`: the group lookup's service account key, with domain-wide delegation of the group read scope |

The model derives the flow from `place`'s host to each seat's `sshd` (a `command-account` flow of
`place-dcv`, [model/policy.md#implicit-flows](model/policy.md#implicit-flows)); `fundament flows` shows what
the lock gains. The flow from `place`'s host to the metrics server's `http` endpoint is the site's.

Traps:

- With `groups_api: google`, a person whose login differs from the local part of their primary address
  needs a `persons.yml` row with `mail`, or `place` knows them under the wrong name.
- `place` believes whoever reaches it on loopback: a local account on its host can name any person,
  administrators included. Run it on a host only administrators log in to.
- A seat whose class sets `ssh_server_allow_groups` has to name `place-dcv` there.
- Who holds a seat is read from the metrics, which lag the host by up to a scrape. A desktop claimed
  less than that before its reservation ends can be missed and then stands as drift; a seat just
  released can show as drift until the next scrape; and a retry after a release whose answer was lost
  can end the desktop of someone who claimed within that time.
- `release` and `binding` have to be of a procession whose `place` reconciles (the adapter verb
  `reconcile`): an older binding does not hand the adapter the register's last state.
- Users without a password log in to the desktop by autologin: set `desktop_kiosk_lock_idle_seconds: 0`.
- A new token acts for days with the groups last seen: a leaver's tokens are revoked by hand
  ([operate/offboard-person.md](operate/offboard-person.md#applications-with-a-session-of-their-own)).
- Not installed: `place host` on the seats (no notice on the desktop, no token on a seat, no PAM gate).
- Not run: no host, no DCV, no external issuer, no release of procession; `place` and the adapter
  have met only as built from procession's source, with stand-ins for the seat and the metrics server.

## player

p-layer on the provider of a `player` service: the root daemon `player serve` and the service
process `player service serve` beside it; a row of the base profile, phase `service`, Debian
only, bound by `bind_player` (the release, the host's model name, the URL agents reach it by, the listener, the broker's DNS
name and port, the approvals CA's and the host key's public halves, the TLS paths, and
`user_group`, the group of the entitlement `thread-scheduling-use` the type contributes,
[model/groups.md](model/groups.md#entitlements)). The release
comes through [linux.md#release_archive](linux.md#release_archive) and is refused without the
service's units or when `BUILD-INFO` does not list `player` with the feature `service`;
`bin/player` and the units are copied by content, `/etc/p-layer.toml` (`socket`,
`sample_interval`, `user_group` where set, and `change_socket_account` and `change_socket_group`
once the service half has made `player-svc` and the group `player-change`) is validated by
`player check`. The release is built from the tools' commit `cdf9039` or later: before either
settings file is written, its keys are checked against the release's `keys: player <path>` line
in `BUILD-INFO`, and a release without that line is refused
([model/approvals.md](model/approvals.md#which-commit-a-release-names)). The service half makes `player-svc` and `player-change`, writes the daemon's settings
again with the change socket's keys, refuses a host whose live host key is not the committed
half, writes `/etc/player.json` (with `url`, the service's `agent_url`, and `host_cert`, the host
certificate `fundament.linux.ssh_host_cert` writes, both or neither: both only where the host has
a DNS name and a certificate of its live key valid now; with them the service enters itself in
the broker's list, from a release built from the tools' commit `06cd3b1` or later), the CA's
public half and the drop-in that hands the service the
host's TLS key from the site CA by `LoadCredential=`, runs `player service setup --if-due`, and enables the service and its renewal
timer; its handler chain checks as `player-svc` in a transient unit given the same key,
restarts and waits for `player service status`.
The hardening drop-ins are not installed. Order of work, the converges and the hand check:
[model/approvals.md](model/approvals.md#the-player-role).

## dcv_license_server

RLM under its own account, `/opt/nice/rlm`, a unit in place of the vendor's init script. The license and the ISV
settings come from the service's slots; a change reloads in place, a restart only for the binary or the unit.

Traps: RLM binds to the NIC's MAC. A daemon on another MAC starts and refuses every checkout: write the signed MAC
on the host's port. Without an `ISV ... port=` in the license the vendor daemon takes a random port no flow can
name. The bundle is extracted only when the binary is absent; a version bump also removes the binary.

## dcv_exporter, user_proxy

Textfile collectors under `/etc/node_exporter/collectors/fast`, whose runner is `fundament.observability`'s. A
reservation's labels stay stable with empty strings; the proxy collector reads listening sockets, since a user's
configuration may sit where root cannot read, and emits 0, so "none" differs from "never ran".

## desktop_kiosk, gnome_desktop, kde_desktop

A single-user seat: no logout, no user switch, a lock on idle only, since the unlock is what re-authenticates and
mints a fresh ticket. GNOME Online Accounts loads no provider: it enrols a FILE ccache as an account and, once that
ticket expires, appends to it until sssd stops renewing. The dconf database compiles on every run, never by a handler
a failed run would lose. `custom.conf` is written whole with Wayland and autologin off.

### gnome_desktop on Ubuntu 26.04

Proposed, built for the hand test ([the record](adr/ubuntu-26-04-seats-run-gnome-flashback-on-xorg.md),
status `proposed`). Before 26.04 the role is as above. From 26.04 GNOME's own session has no Xorg
variant and GDM 50's greeter is Wayland only, while DCV's console session needs the real Xorg server.
The role installs GNOME Flashback (`gnome-session-flashback`, session `gnome-flashback-metacity`) beside
the profile's metapackage, LightDM with `lightdm-gtk-greeter`, and makes LightDM the display manager:
`/etc/X11/default-display-manager` names it, GDM is stopped and disabled (the metapackage keeps it
installed), `display-manager.service` is LightDM's.

`/etc/lightdm/lightdm.conf` is written whole: LightDM reads it after `lightdm.conf.d`, which is why it, not a
drop-in, wins over the packaged setting that hides the user list (the Ubuntu file shows it). It hides the
user list, offers a manual login, makes `gnome-flashback-metacity` the default session and sets
`sessions-directory` to the X session directories, so no Wayland session is offered at the greeter. A change
restarts LightDM, which ends the console session. The file holds no autologin: the seat helpers keep it in
a drop-in of their own ([dcv_server](#dcv_server)).

A site with seats of both releases behind one [place](#place) service: `ubuntu-xorg` does not exist on
26.04, and `gnome-flashback-metacity` exists on 24.04 only where a site installs that package. A session
name in `sessions` is a file under `/usr/share/xsessions` of every seat it is offered on; the seats of one
release get a service of their own, or a name both have.

Not verified (nothing of 26.04 ran): that Flashback starts, that the greeter offers the manual login the
file asks for, that LightDM reads the file after every drop-in as its documentation says. The hand test
settles them ([step 1 and 2](adr/ubuntu-26-04-seats-run-gnome-flashback-on-xorg.md#the-hand-test-on-one-workstation)).

## realtime_limits, rt_tools, realtime_tuning, ethercat_cap

`realtime_limits` turns RT throttling off and lets `perf` run without root, and removes the limits file for every login
an earlier release wrote; the RT limits are the entitlement `realtime-use`'s, contributed by the class `workstation` and
written for its group by `fundament.linux.group_limits` ([model/groups.md#limits](model/groups.md#limits)). `rt_tools` the
diagnostics. `realtime_tuning` is what the source's
realtime kernel role did beside the kernel: IRQs and workqueues pinned to the housekeeping CPUs at boot, watchdogs on
them, governor and cap, PL1 through RAPL, irqbalance off, low-latency ports, and sudo for `chrt`, `taskset` and,
before Ubuntu 26.04, `cset`. A host of 26.04 has no `cset`, neither the `cpuset` package nor the grant, since its
kernels lack the cgroup v1 `cpuset` the program needs: a script that calls `cset` fails there. Housekeeping is the
host's CPUs minus the isolated set, never declared. `ethercat_cap` gives the group of the class's entitlement `fieldbus-use`, and
on a directory site the roles that [hold](model/groups.md#what-a-role-holds) it, CAP_NET_RAW
through wrappers that work on a network mount, where `setcap` cannot, and the port tuning by sudo with the setters
spelled out.

## What a site provides

| Input | Set in | What it is |
|---|---|---|
| Class `desktop`, `realtime`, `license-server` | `hosts/<name>.yml` | What the host is for |
| Hardware row `gpu: {vendor: nvidia, driver: ...}` | `catalogue/hardware/` | Selects `nvidia_desktop` |
| `kernel.isolated_cpus` | CPU row or host | The set to isolate; follows the core count |
| `kernel.cmdline.add` | hardware, CPU, class, host | The site's own tokens, such as a `pstate` driver on a CPU row and `nomodeset` on a headless board |
| `dcv_server_seat_group` (str, required) | class | Who may claim a seat; in the directory, or local with `dcv_server_seat_sudoers` |
| `dcv_server_seat_sudoers` (bool, default false) | class | Local sudo rule for the helpers; a realm site keeps a directory rule instead |
| Directory sudo rule for the seat group | directory | Runs `/usr/local/sbin/_fundament-claim-seat-helper` and the release helper, without a password |
| Service of type `dcv` with `params: {license: <service>}` | `services.yml` | Provided by every host that runs `dcv_server` (its class or the host); names the seat's license service, empty only where the provider licenses DCV itself. A host that runs `dcv_server` and provides none is refused, since the product never guesses a licence. Flows to it give the viewers port 8443 tcp and udp |
| Service of type `dcv-license` | `services.yml` | The license server, with flows from the seats to `rlm` and `isv` |
| An FQDN for the license host, resolvable from the seats | `hosts/`, DNS | The endpoint is `<rlm>@<fqdn>`, so moving it is a DNS edit |
| Or a forward of the license service's `rlm` (and `isv`) through another host | `services.yml` | Where the license host has no FQDN (a hub's bridge): the endpoint is the forward's port at the via host's name on the forward's segment, its address where that segment has no zone; flows to the service reach the forward |
| A forward or flow from an estate's tunnel segment to the license service | `services.yml`, `policy.yml` | On the node class neither of the two above: the endpoint is the provider's address the tunnel's flows to the service route, the one a booked node reaches ([model/cloud.md](model/cloud.md#dcv-on-booked-nodes)) |
| Slots `service/<license>/license-file`, `isv-settings` | store; a second instance points at the first with `secrets:` | The signed license and `nice.set`, gate stop. The license's `HOST` port must be 5053 and its `ISV` port 5054, or the site overrides the endpoints |
| The licensed MAC on the license host's port | `hosts/<name>.yml` | RLM's host id; one MAC on two hosts is refused unless both NIC rows say `shared_mac: true` with a `why` and the hosts share no segment (two instances on separate L2 domains, [model/hosts.md](model/hosts.md#interfaces)) |
| `dcv_server_token_ttl` (int, default 28800) | class | Connect token lifetime, seconds |
| `dcv_server_idle_timeout` (int, default 1080) | class | Minutes before an idle client drops |
| `dcv_server_host_mode` (`fqdn`, `public_ip`) | class | What the connect URL names |
| `dcv_server_disable_quic` (bool, default false) | class | TCP only over a public path |
| `dcv_server_install_xfce` (bool, default true) | class | XFCE for virtual sessions, 24.04 only |
| `dcv_server_session_owner` (str, default empty) | host | A named console owner, sudo for `dcv` |
| Service of type `seat-manager` with `params: {account, entitled_group, trusted_segments, shared_account}` | `services.yml` | The seat manager's host, its account (an identity account with `auth: [keytab]` whose groups the seats' access admits), who may reserve, whose sources its verify endpoints trust; published through the proxy, which derives its OIDC client |
| Directory sudo rule for the seat manager's account | `identity.yml` grants | Runs `/usr/local/sbin/_fundament-server-claim-helper` and the release helper as root without a password, on the seats' class |
| Service of type `place` with `params: {release, binding, accounts, sessions, token_ttl}`, published with `auth: {oidc: {groups}}` | `services.yml` | [How a site models it](#how-a-site-models-it); instead of a seat manager, whose account, keytab, sudo rule and checkout it needs none of |
| Members of the entitlement `place-admin`'s group, `ent-place-admin`, or of a role that holds it | directory or `persons.yml` | Who administers `place` and every desktop; a site with a group of its own maps it in `identity.yml` |
| `seat_manager_checkout` (path, required) | host or class | The seat manager's checkout on the controller |
| `seat_manager_dashboard_url_template` (str, default empty) | host or class | A seat's dashboard link, `{instance}` and `{hostname}` substituted in the browser; empty hides it |
| `dcv_server_package_url`, `_sha256` (str, default empty) | class | A local copy of the bundle; empty takes the release's bundle: the vendor's with its published checksum on 24.04 (2025.0) and on 26.04 (2026.0); a URL of the site's own needs its checksum |
| `gnome_desktop_profile` (`full`, `minimal`), `gnome_desktop_chrome` (bool) | class | Desktop size, Chrome |
| `desktop_kiosk_lock_idle_seconds` (int, default 7200) | class | Idle lock; 0 without passwords |
| `nvidia_desktop_seat_force` (bool, default false) | host, for one converge | Change the driver on a busy seat |
| `nvidia_desktop_driver_version` (str) | class | Only a version both pinned patch scripts list; refused otherwise |
| `nvidia_desktop_driver_sha256` (str, default empty), `nvidia_desktop_driver_url` (https url) | class | The installer's sha256 where the role pins none (another version) or the file at the URL is not the vendor's; the download is checked against it before the distribution's driver is purged |
| `nvidia_desktop_prime`, `nvidia_desktop_customedid`, `_customedid_targets` | hardware row | A hybrid laptop; a bad dummy plug |
| `realtime_tuning_port_glob` (str, default empty) | class | The low-latency ports under `/sys/class/net`, such as `fb*` |
| `realtime_tuning_ring_size` (int, default 4096) | class | Ring of those ports |
| `realtime_tuning_max_freq` (str, default empty) | CPU row | cpufrequtils `MAX_SPEED`; a cap with thermal headroom |
| `realtime_tuning_power_limit_w` (int, default 0) | hardware row | PL1 where the firmware exposes none |
| Members of the entitlement `fieldbus-use`'s group, `ent-fieldbus-use`, or of a role that holds it | directory or `persons.yml` | Who gets the wrappers and the port setters; a site with a group of its own maps it in `identity.yml`, `entitlements: {fieldbus-use: {group: <its group>}}` ([model/groups.md](model/groups.md#entitlements)). The right lands on every host that runs the role, a site class that takes the profile `realtime` without the class included, once a host of the class `realtime` puts `fieldbus-use` in force; a site with no such host declares a site entitlement bringing `fieldbus-ports` to its class, or the binding refuses its hosts |
| `ethercat_cap_port_glob` (str, required) | class | A sudoers glob of the ports, such as `fb[0-9]` |

## Cloud nodes

The class `cloud-node` (`fundament.cloud`) runs `seat_probe`, `gnome_desktop`, `dcv_server`, `desktop_kiosk`, `developer` and
`workstation_tools`, the source image's list, with product class values: the minimal desktop, no idle lock, a day's
token, the public address, TCP only, the local sudo rule, no XFCE. It is no realm member, so the login mode derives as
`autologin`. A site sets `dcv_server_seat_group` and states a `dcv` service the class provides, whose `license`
names the license service the nodes reach ([model/cloud.md](model/cloud.md#dcv-on-booked-nodes)). No `nvidia_desktop`
(the driver comes with the provider's image), `dcv_exporter` or `user_proxy`, as in the source.

## Known gaps

- **The seat manager's sudo rule** is the site's: a grant in `identity.yml`, since the product cannot name the
  account. Without it the server helpers refuse through sudo, not through `seat.conf`. `place`'s account and
  its rule are the type's own.

## Not run on a host

No role here has run against a real host from the agent sandbox. Verification is the acceptance site.

## gige_camera

On a `camera-host`, after `network_interfaces` and `host_kit`: the vendor SDK's `.deb` files from
`gige_camera_packages` (`[{url, sha256}]`, checked by digest, installed by apt with their
dependencies; empty leaves the SDK to the operator), `net.core.rmem_max` and `rmem_default` (25 MB),
and `fundament-nic-tune.service`, a oneshot after the camera ports' devices that runs the kit's
`fundament-nic-tune` on `/etc/fundament/nic-tune.json`: `ethtool -C` to the coalescing floor,
`-G` to the hardware's ring maxima, RPS over every CPU. None of these survives a reboot, hence the unit.

What a site provides: `gige_camera_nics` per host (the ports a camera streams into, only them),
`gige_camera_packages` on its camera class, the ports' addresses and jumbo MTU in the host's
interfaces. A port absent at boot is skipped; a setting the driver refuses is logged, not fatal.

`fundament-ptp-offset`, linked into `/usr/local/sbin`, is the probe run by hand as root: each camera's
PTP offset and drift against the host's CLOCK_TAI, and the ports' ptp4l state, through the SDK sample
named by `gige_camera_events_sample`.

