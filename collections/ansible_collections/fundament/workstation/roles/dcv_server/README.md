# dcv_server

NICE DCV on a machine with a GPU: the package, `dcv.conf`, the loopback token verifier, the host
half of the seat protocol (`fundament-claim-seat`, `fundament-release-seat` and their helpers),
`fix_dcv`, the coupling with the display manager (gdm3; lightdm from Ubuntu 26.04).

Inputs: bound `dcv_server_license_endpoint`, `_login_mode`, `_kit_prefix`, `_manager_account`, `_manager_key`, `_manager_from`, `_manager_expiry_days`; a site sets
`dcv_server_seat_group`, and where it differs `_token_ttl`, `_host_mode`, `_disable_quic`,
`_seat_sudoers`, `_install_xfce`, `_session_owner`; for a local copy of the bundle `_package_url` and
`_sha256`, empty taking the release's own (the vendor's own bundle with its published checksum; a site's own URL without a checksum is fetched unchecked: the download warns and `fundament check` lists a finding; a bundle that does not match stops the install before anything of it is unpacked). The license endpoint comes from the `dcv` service
the host provides: a host that runs the role and provides none is refused, and `license: ""` is the
site's statement that the provider licenses DCV itself. On a node class it is the address the
booked nodes' tunnel routes.

Traps: `dcvserver` is `PartOf=` the display manager's unit: any restart of it ends the console session,
so what heals uses `start`, never `restart`. On 26.04 the `dcv` user gets the X server from a LightDM
display setup script (the bundle grants nothing), the vendor lists neither LightDM nor a console
session there, and the bundle's greeter and sign-on code is GDM's. No XFCE there: the bundle has no `Xdcv`. A `dcv.conf` change restarts `dcvserver` and drops every session, and no
gate stands before it. `dcv.conf` is edited in place: the keys the role names are set (and removed when an input no
longer asks for one), every other key the vendor's file holds stays. A seat is held until released; `expires` is the
connect token's only. A Kerberos home needs the password greeter; users without a password need
autologin and the idle lock off (`desktop_kiosk`). The verifier runs from a file, not an entry point. A new kit build changes the verifier's unit and restarts it once.
