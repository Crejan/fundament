# dcv_server

NICE DCV on a machine with a GPU: the package, `dcv.conf`, the loopback token verifier, the host
half of the seat protocol (`fundament-claim-seat`, `fundament-release-seat` and their helpers),
`fix_dcv`, the coupling with gdm.

Inputs: bound `dcv_server_license_endpoint`, `_login_mode`, `_kit_prefix`, `_manager_account`, `_manager_key`, `_manager_from`, `_manager_expiry_days`; a site sets
`dcv_server_seat_group`, and where it differs `_token_ttl`, `_host_mode`, `_disable_quic`,
`_seat_sudoers`, `_install_xfce`, `_session_owner`. The license endpoint comes from the `dcv` service
the host provides: a host that runs the role and provides none is refused, and `license: ""` is the
site's statement that the provider licenses DCV itself. On a node class it is the address the
booked nodes' tunnel routes.

Traps: `dcvserver` is `PartOf=gdm3`: any gdm restart ends the console session, so what heals uses
`start`, never `restart`. A `dcv.conf` change restarts `dcvserver` and drops every session, and no
gate stands before it. `dcv.conf` is written whole. A seat is held until released; `expires` is the
connect token's only. A Kerberos home needs the password greeter; users without a password need
autologin and the idle lock off (`desktop_kiosk`). The verifier runs from a file, not an entry point.
