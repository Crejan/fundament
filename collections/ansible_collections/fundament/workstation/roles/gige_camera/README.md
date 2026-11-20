# gige_camera

The host side of a GigE Vision camera rig: the vendor SDK's packages (by URL and digest), the UDP
receive buffers, and a oneshot running the kit's `fundament-nic-tune` that sets minimal
coalescing, maximal rings and RPS on the camera ports after they come up. Runs on the
`camera-host` class.

Inputs: bound `gige_camera_kit_prefix`; `gige_camera_nics` (per host: the ports that carry a
camera, only them); `gige_camera_packages` (`[{url, sha256}]`, a class value; empty leaves the SDK
to the operator); the buffer sizes, the three tuning switches, `gige_camera_install_avahi_autoipd`.

Traps: `coalesce_usecs: 0` leaves the driver's default; a port absent at boot is skipped, and a
setting the driver refuses is logged, not fatal; the ports' addresses and jumbo MTU are the host's
interfaces, not this role's.
