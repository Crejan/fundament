# gige_camera

The host side of a GigE Vision camera rig: the vendor SDK's packages (by URL and digest), the UDP
receive buffers, and a oneshot running the kit's `fundament-nic-tune` that sets minimal
coalescing, maximal rings and RPS on the camera ports after they come up. Runs on the
`camera-host` class.

Inputs: bound `gige_camera_kit_prefix`; `gige_camera_nics` (per host: the ports that carry a
camera, only them); `gige_camera_packages` (`[{url, sha256}]`, a class value; empty leaves the SDK
to the operator); the buffer sizes, the three tuning switches, `gige_camera_install_avahi_autoipd`, `gige_camera_events_sample`.

Also `fundament-ptp-offset`, linked into `/usr/local/sbin`: a probe run by hand as root (no timer)
that measures each camera's PTP offset and drift against the host's CLOCK_TAI and reads the ports'
ptp4l state.

Traps: `coalesce_usecs: 0` leaves the driver's default; a port absent at boot is skipped, and a
setting the driver refuses is logged, not fatal; the ports' addresses and jumbo MTU are the host's
interfaces, not this role's. The probe needs the SDK sample on the caller's PATH (`-c`, or the
input) and linuxptp's `pmc`; exit 2 is a camera without master time, 1 an unhealthy host side, 3
nothing measurable; `--host-only` leaves the cameras closed.
